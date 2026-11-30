# SPDX-License-Identifier: GPL-3.0-or-later
"""Inspect model-output topology and cache checked face merge plans."""

from __future__ import annotations

import os
import re
from collections import Counter
from collections.abc import Callable, Mapping, Sequence
from concurrent.futures import ThreadPoolExecutor, as_completed
from contextlib import AbstractContextManager, redirect_stdout
from dataclasses import dataclass
from datetime import UTC, datetime, timezone
from hashlib import blake2b
from importlib import import_module
from io import StringIO
from numbers import Integral, Real
from pathlib import Path
from time import perf_counter
from time import time as wall_clock_seconds
from typing import Any, Literal, Protocol, TypeAlias, cast

from d3dplot import __version__
from d3dplot.config.selections import IndicesSelection, TimesConfig
from d3dplot.simulation.d3d4 import write_topology
from d3dplot.simulation.discover import (
    _MAX_DISCOVERY_WORKERS,
    _MIN_SUBRUNS_FOR_PARALLEL,
    Simulation,
)
from d3dplot.simulation.partitions import _NETCDF4_READ_LOCK
from d3dplot.simulation.status import finished_output_time
from d3dplot.simulation.subrun import SubRun
from d3dplot.simulation.time_axis import TimeAxis, TimeEntry
from d3dplot.simulation.time_utils import (
    cf_time_units_with_origin,
    decode_cf_time,
    offset_text,
    time_unit_seconds,
    timezone_from_cf_units,
    timezone_from_hours,
    timezone_from_offset,
)
from d3dplot.store import (
    CACHE_SCHEMA_VERSION,
    OutputLayout,
    OutputWriteError,
    OutputWriteGuard,
    atomic_path,
    fingerprint_artifact,
    fingerprint_small_input,
    initialize_output_root,
)
from d3dplot.validate.report import ValidationIssue, ValidationReport

_PARTITION_NAME = re.compile(r"(.+)_(\d{4})(_map\.nc)", flags=re.IGNORECASE)
_TIME_TOLERANCE_S = 1.0
_COORDINATE_TOLERANCE_M = 0.001
_CACHE_SCHEMA_VERSION = CACHE_SCHEMA_VERSION
_ALGORITHM_VERSION = "4"
_FACE_DOMAIN = "mesh2d_flowelem_domain"
_FACE_GLOBALNR = "mesh2d_flowelem_globalnr"
_FACE_NODES = "mesh2d_face_nodes"
_EDGE_NODES = "mesh2d_edge_nodes"
_TIME = "time"
_MORPH_TIME = "morft"

# NumPy stubs require Python 3.12; the package still supports Python 3.11.
_Array: TypeAlias = Any
_PartitionBed: TypeAlias = tuple[_Array, _Array, bool]
_BedCache: TypeAlias = dict[tuple[int, int], dict[int, _PartitionBed | None]]
_XarrayDataset: TypeAlias = Any
_XarrayDataArray: TypeAlias = Any
np: Any = import_module("numpy")
xr: Any = import_module("xarray")


class _NetCDFVariable(Protocol):
    dimensions: tuple[str, ...]
    shape: tuple[int, ...]

    def __getitem__(self, key: object) -> object: ...

    def ncattrs(self) -> list[str]: ...

    def getncattr(self, name: str) -> object: ...


class _NetCDFDimension(Protocol):
    def __len__(self) -> int: ...


class _NetCDFDataset(Protocol):
    variables: Mapping[str, _NetCDFVariable]
    dimensions: Mapping[str, _NetCDFDimension]

    def ncattrs(self) -> list[str]: ...

    def getncattr(self, name: str) -> object: ...


class _NetCDF4Module(Protocol):
    def Dataset(
        self,
        path: Path,
        *,
        mode: Literal["r"],
    ) -> AbstractContextManager[_NetCDFDataset]: ...


class _HashDigest(Protocol):
    def update(self, data: bytes, /) -> None: ...


class _KDTree(Protocol):
    def query(
        self,
        x: _Array,
        *,
        k: int,
        distance_upper_bound: float,
        workers: int,
    ) -> tuple[_Array, _Array]: ...


class _Grid(Protocol):
    name: str
    face_dimension: str
    edge_dimension: str
    n_face: int
    n_edge: int
    crs: object

    @property
    def node_coordinates(self) -> _Array: ...

    @property
    def face_coordinates(self) -> _Array: ...

    @property
    def face_node_connectivity(self) -> _Array: ...

    @property
    def face_edge_connectivity(self) -> _Array: ...

    @property
    def edge_node_connectivity(self) -> _Array: ...

    @property
    def edge_length(self) -> _Array: ...

    def set_crs(
        self,
        crs: str | None = None,
        epsg: int | None = None,
        allow_override: bool = False,
    ) -> None: ...

    def to_dataset(self) -> _XarrayDataset: ...


class _UgridDataset(Protocol):
    obj: _XarrayDataset
    grid: _Grid

    def close(self) -> None: ...


class _OpenPartitionedDataset(Protocol):
    def __call__(
        self,
        file_nc: str,
        **kwargs: object,
    ) -> _UgridDataset: ...


class _ScipySpatialModule(Protocol):
    def cKDTree(self, data: _Array) -> _KDTree: ...


class _DfmToolsModule(Protocol):
    open_partitioned_dataset: _OpenPartitionedDataset


@dataclass(frozen=True, slots=True)
class InspectionResult:
    """Paths and summary for one successfully inspected simulation."""

    merge_plan_path: Path
    times_path: Path
    grid_paths: tuple[Path, ...]
    reference_subrun: int
    cache_reused: bool
    duration_seconds: float


@dataclass(frozen=True, slots=True)
class _SubRunInspection:
    """Bounded metadata retained after scanning one sub-run's partitions."""

    signatures: tuple[str, ...]
    owned_counts: tuple[int, ...]
    has_globalnr: bool
    time_consistent: bool
    corrupt_partitions: tuple[tuple[int, tuple[int, ...]], ...]
    time_series: _NumericSeries | None
    morph_time_series: _NumericSeries | None


@dataclass(frozen=True, slots=True)
class _MergePlan:
    """Face and edge ownership and placement for one simulation grid."""

    matching: str
    grid_file: str
    n_faces: int
    n_edges: int
    partition_offset: _Array
    partition_n_owned: _Array
    owned_local: _Array
    global_pos: _Array
    edge_partition_offset: _Array
    edge_partition_n_owned: _Array
    edge_owned_local: _Array
    edge_global_pos: _Array
    edge_orientation: _Array


@dataclass(frozen=True, slots=True)
class _IntegerArray:
    values: _Array
    mask: _Array


@dataclass(frozen=True, slots=True)
class _NumericSeries:
    values: _Array
    mask: _Array
    units: str | None
    calendar: str | None


@dataclass(frozen=True, slots=True)
class _TimeRecord:
    subrun: int
    local_index: int
    time: datetime
    morph_time: datetime | None
    corrupt_partitions: tuple[int, ...]


@dataclass(frozen=True, slots=True)
class _TimeAxisCache:
    records: tuple[_TimeRecord, ...]
    source_utc_offset: str
    partition_count: int
    morphology_available: bool


class _InspectionFailure(Exception):
    def __init__(self, issue: ValidationIssue) -> None:
        super().__init__(issue.message)
        self.issue = issue


def _topology_file_inputs(subrun: SubRun) -> tuple[Path, ...]:
    """Small D3D4 topology files; FM map output is not fingerprinted (D127)."""
    if subrun.d3d4_run is not None:
        return (subrun.d3d4_run.def_path, subrun.d3d4_run.data_path)
    return ()


def inspect_simulation(
    simulation: Simulation,
    layout: OutputLayout,
    *,
    crs: str | None = None,
    time_zone: str | None = None,
    check_boundary_duplicates: bool = True,
    check_corrupt_partitions: bool = False,
    forbidden_roots: Sequence[str | Path] = (),
    time_selections: Sequence[tuple[TimesConfig, Literal["first", "last"]]]
    | None = None,
    on_corrupt_output: Literal["mask", "error", "skip"] = "mask",
    log: Callable[[str], None] | None = None,
) -> tuple[InspectionResult | None, ValidationReport]:
    """Build or reuse the grid and time caches for a discovered simulation."""
    started = perf_counter()
    inspected_at_utc = wall_clock_seconds()
    progress: Callable[[str], None] = log or (lambda _message: None)
    issues: list[ValidationIssue] = []
    if not simulation.subruns:
        issues.append(
            _issue(
                "V-OUT-001",
                "error",
                simulation.root,
                "The simulation has no discovered sub-runs.",
                "Provide a simulation with readable model-output sub-runs.",
            )
        )
        return None, ValidationReport(tuple(issues))

    reference = simulation.subruns[0]
    reference_subrun = reference.index
    progress(
        f"Inspection started: {len(simulation.subruns)} sub-runs, "
        f"{reference.partition_count} partitions in the reference sub-run "
        f"{reference_subrun}."
    )
    merge_plan_path = layout.cache / "merge_plan.nc"
    times_path = layout.cache / "times.nc"
    grid_paths = (layout.cache / _grid_file_name(),)
    progress(
        "Fingerprinting the reference MDU and the inspection parameters "
        "(map output is not fingerprinted, D127)."
    )
    try:
        topology_fingerprints = {
            subrun.index: [
                fingerprint_small_input(path) for path in _topology_file_inputs(subrun)
            ]
            for subrun in simulation.subruns
        }
    except (OSError, RuntimeError, ValueError) as error:
        issues.append(
            _issue(
                "V-OUT-002",
                "error",
                simulation.root,
                f"Could not fingerprint topology files: {error}",
                "Check that every D3D4 topology file is readable.",
            )
        )
        return None, ValidationReport(tuple(issues))

    try:
        reference_mdu_fingerprint = fingerprint_small_input(reference.mdu.mdu_path)
    except (OSError, RuntimeError, ValueError) as error:
        issues.append(
            _issue(
                "V-MDU-001",
                "error",
                reference.mdu.mdu_path,
                f"Could not fingerprint reference MDU: {error}",
                "Check that the reference MDU is readable.",
            )
        )
        return None, ValidationReport(tuple(issues))

    input_count = sum(len(values) for values in topology_fingerprints.values()) + 1
    progress(
        f"Fingerprinted {input_count} inputs (reference MDU and topology files) at "
        f"{perf_counter() - started:.1f} s."
    )
    grid_fingerprint = fingerprint_artifact(
        kind="inspect_grid",
        schema_version=_CACHE_SCHEMA_VERSION,
        tool_version=__version__,
        algorithm_version=_ALGORITHM_VERSION,
        parameters={
            "crs": crs,
            "grid_strategy": "first_subrun",
            "reference_subrun": reference_subrun,
            "partition_count": reference.partition_count,
        },
        inputs=[*topology_fingerprints[reference_subrun], reference_mdu_fingerprint],
    )
    time_fingerprint = fingerprint_artifact(
        kind="inspect_time",
        schema_version=_CACHE_SCHEMA_VERSION,
        tool_version=__version__,
        algorithm_version=_ALGORITHM_VERSION,
        parameters={
            "time_zone": time_zone,
            "check_boundary_duplicates": check_boundary_duplicates,
            "check_corrupt_partitions": check_corrupt_partitions,
            "reference_subrun": reference_subrun,
            "partition_count": reference.partition_count,
            "subruns": [subrun.index for subrun in simulation.subruns],
            # Selections shape the cache only when every partition is read (D128).
            "time_selections": (
                [
                    {
                        "times": times.model_dump(mode="json"),
                        "duplicate_morphological_times": duplicate_policy,
                    }
                    for times, duplicate_policy in time_selections
                ]
                if check_corrupt_partitions and time_selections is not None
                else None
            ),
            "on_corrupt_output": on_corrupt_output,
        },
        inputs=[
            *(
                fingerprint
                for values in topology_fingerprints.values()
                for fingerprint in values
            ),
            reference_mdu_fingerprint,
        ],
    )

    progress(f"Initialising the inspection output root {layout.root}.")
    try:
        guard = initialize_output_root(
            layout,
            tool_version=__version__,
            forbidden_roots=forbidden_roots,
        )
    except (OSError, OutputWriteError, ValueError) as error:
        issues.append(
            _issue(
                "V-OUT-041",
                "error",
                layout.root,
                f"Could not initialize the inspection output root: {error}",
                "Choose a new or empty writable output root outside forbidden roots.",
            )
        )
        return None, ValidationReport(tuple(issues))

    for subrun in simulation.subruns:
        if subrun.d3d4_run is None:
            continue
        topology = subrun.map_files[0]
        if topology.exists():
            continue
        progress(
            f"Writing the D3D4 topology cache of sub-run {subrun.index}: {topology}."
        )
        try:
            write_topology(subrun.d3d4_run, subrun.mdu, topology, guard)
        except OutputWriteError as error:
            issues.append(
                _issue(
                    "V-OUT-041",
                    "error",
                    topology,
                    f"Could not write the D3D4 mesh cache: {error}",
                    "Choose a writable output root outside forbidden roots.",
                )
            )
            return None, ValidationReport(tuple(issues))
        except (KeyError, OSError, ValueError) as error:
            issues.append(
                _issue(
                    "V-OUT-002",
                    "error",
                    subrun.d3d4_run.data_path,
                    f"Could not build the D3D4 mesh cache: {error}",
                    "Check that the trim-<name>.def and trim-<name>.dat files "
                    "are readable and complete.",
                )
            )
            return None, ValidationReport(tuple(issues))

    progress(f"Checking the inspection cache in {layout.cache}.")
    try:
        grid_reused, grid_problem = _cache_is_current(
            (merge_plan_path, *grid_paths),
            grid_fingerprint,
            guard,
        )
        time_reused, time_problem = _cache_is_current(
            (times_path,),
            time_fingerprint,
            guard,
        )
    except OutputWriteError as error:
        issues.append(
            _issue(
                "V-OUT-041",
                "error",
                layout.cache,
                f"Could not access the inspection cache: {error}",
                "Choose a writable output root outside forbidden roots.",
            )
        )
        return None, ValidationReport(tuple(issues))

    for cache_problem, problem_path in (
        (grid_problem, merge_plan_path),
        (time_problem, times_path),
    ):
        if cache_problem is None:
            continue
        issues.append(
            ValidationIssue(
                code="V-OUT-025",
                level="warning",
                location=str(problem_path),
                message=(
                    "An incomplete or unreadable inspection cache will be rebuilt: "
                    f"{cache_problem}"
                ),
                hint="The generated cache is safe to remove and will be recreated.",
            )
        )

    if time_reused:
        stale_reason = _time_cache_stale_reason(
            times_path,
            simulation.subruns,
            guard,
            time_selections=time_selections,
            time_zone=time_zone,
            on_corrupt_output=on_corrupt_output,
        )
        if stale_reason is not None:
            progress(f"Rebuilding the time cache: {stale_reason}.")
            time_reused = False

    if grid_reused and time_reused:
        progress(
            f"Reusing the current inspection cache in {layout.cache} "
            f"(fingerprint match, {perf_counter() - started:.1f} s)."
        )
        return (
            InspectionResult(
                merge_plan_path=merge_plan_path,
                times_path=times_path,
                grid_paths=grid_paths,
                reference_subrun=reference_subrun,
                cache_reused=True,
                duration_seconds=perf_counter() - started,
            ),
            ValidationReport(tuple(issues)),
        )
    if grid_reused:
        progress(
            f"Reusing the grid and merge-plan caches {merge_plan_path} and "
            f"{grid_paths[0]} (fingerprint match, D127)."
        )
    else:
        progress(
            "Building the grid and merge-plan caches: missing, or their inputs or "
            "parameters changed."
        )
    if time_reused:
        progress(f"Reusing the time-quality cache {times_path} (fingerprint match).")
    else:
        progress("Building the time-quality cache from the model output.")

    bed_cache: _BedCache | None = {} if check_boundary_duplicates else None
    if grid_reused and not check_corrupt_partitions:
        progress(
            "Reading the time of the first partition of the reference sub-run "
            f"{reference_subrun} (the grid is reused, so topology is not read)."
        )
        reference_metadata, reference_issues = _inspect_subrun_time_candidate(
            reference,
            bed_cache=bed_cache,
            check_mdu_time_bounds=True,
        )
    else:
        progress(
            "Reading the model output of the reference sub-run "
            f"{reference_subrun} ({reference.partition_count} partitions)."
        )
        reference_metadata, reference_issues = _inspect_subrun_metadata(
            reference,
            check_corrupt_partitions=check_corrupt_partitions,
            log=progress,
        )
    progress(
        f"Reference sub-run read at {perf_counter() - started:.1f} s; "
        "reading time metadata of the other sub-runs."
    )
    issues.extend(reference_issues)
    if reference_metadata is None:
        return None, ValidationReport(tuple(issues))

    if not time_reused:
        (
            subrun_metadata,
            time_metadata_issues,
            fully_inspected_subruns,
        ) = _inspect_time_metadata_for_selection(
            simulation,
            reference_metadata,
            time_zone=time_zone,
            time_selections=time_selections,
            on_corrupt_output=on_corrupt_output,
            check_corrupt_partitions=check_corrupt_partitions,
            bed_cache=bed_cache,
            log=progress,
        )
        issues.extend(time_metadata_issues)
        if subrun_metadata is None or _has_errors(issues):
            return None, ValidationReport(tuple(issues))

        progress(
            f"Building the time axis from {len(subrun_metadata)} sub-runs at "
            f"{perf_counter() - started:.1f} s."
        )
        time_cache, time_issues = _prepare_time_axis(
            simulation,
            subrun_metadata,
            time_zone=time_zone,
            check_boundary_duplicates=check_boundary_duplicates,
            # Without corrupt-partition checks every boundary uses the candidate times.
            boundary_subruns=(
                fully_inspected_subruns if check_corrupt_partitions else None
            ),
            bed_cache=bed_cache,
            log=progress,
        )
        issues.extend(time_issues)
        if _has_errors(issues):
            return None, ValidationReport(tuple(issues))
        progress("Time axis built and checked.")

    plan: _MergePlan | None = None
    if not grid_reused:
        if not reference_metadata.has_globalnr:
            issues.append(
                ValidationIssue(
                    code="V-OUT-023",
                    level="warning",
                    location=str(reference.folder),
                    message=(
                        "Global face numbers are absent; face centres will be "
                        "matched to the merged grid within 1 mm."
                    ),
                    hint=(
                        "Use unique face centres in every partition; ambiguous "
                        "or missing coordinate matches are errors."
                    ),
                )
            )
        progress(
            "Building the merged grid from the reference sub-run at "
            f"{perf_counter() - started:.1f} s."
        )
        ugrid: _UgridDataset | None = None
        try:
            progress(f"Opening the merged grid of sub-run {reference_subrun}.")
            ugrid = _open_merged_dataset(reference)
            plan, grid_dataset = _build_merge_plan(
                reference,
                reference_metadata,
                grid_paths[0].name,
                ugrid,
                crs,
                grid_fingerprint,
                grid_paths[0],
                log=progress,
            )
            progress(f"Writing the grid cache {grid_paths[0]}.")
            try:
                _write_netcdf(grid_paths[0], grid_dataset, guard)
            except (
                OSError,
                OutputWriteError,
                RuntimeError,
                TypeError,
                ValueError,
            ) as error:
                issues.append(
                    _issue(
                        "V-OUT-041",
                        "error",
                        grid_paths[0],
                        f"Could not serialize the grid cache: {error}",
                        "Check the output filesystem and available disk space.",
                    )
                )
                return None, ValidationReport(tuple(issues))
        except _InspectionFailure as error:
            issues.append(error.issue)
            return None, ValidationReport(tuple(issues))
        except OutputWriteError as error:
            issues.append(
                _issue(
                    "V-OUT-041",
                    "error",
                    grid_paths[0],
                    f"Could not write the grid cache: {error}",
                    "Choose a new or empty writable output root outside "
                    "forbidden roots.",
                )
            )
            return None, ValidationReport(tuple(issues))
        except (
            EOFError,
            IndexError,
            OSError,
            RuntimeError,
            TypeError,
            ValueError,
        ) as error:
            issues.append(
                _issue(
                    _map_read_error_code(error),
                    "error",
                    reference.folder,
                    f"Could not build the merged grid: {error}",
                    "Restore the reference sub-run's readable map output and topology.",
                )
            )
            return None, ValidationReport(tuple(issues))
        finally:
            if ugrid is not None:
                ugrid.close()

    if plan is not None:
        progress(
            f"Writing the merge-plan cache {merge_plan_path} at "
            f"{perf_counter() - started:.1f} s."
        )
        try:
            merge_plan_dataset = _merge_plan_dataset(
                simulation,
                reference_metadata,
                plan,
                reference_subrun,
                grid_fingerprint,
            )
            _write_netcdf(merge_plan_path, merge_plan_dataset, guard)
        except _InspectionFailure as error:
            issues.append(error.issue)
            return None, ValidationReport(tuple(issues))
        except OutputWriteError as error:
            issues.append(
                _issue(
                    "V-OUT-041",
                    "error",
                    merge_plan_path,
                    f"Could not write the merge-plan cache: {error}",
                    "Choose a writable output root outside forbidden roots.",
                )
            )
            return None, ValidationReport(tuple(issues))
        except (OSError, RuntimeError, TypeError, ValueError) as error:
            issues.append(
                _issue(
                    "V-OUT-041",
                    "error",
                    merge_plan_path,
                    f"Could not serialize the merge-plan cache: {error}",
                    "Check the output filesystem and available disk space.",
                )
            )
            return None, ValidationReport(tuple(issues))

    if not time_reused and time_cache is not None:
        progress(f"Writing the time-quality cache {times_path}.")
        try:
            _write_netcdf(
                times_path,
                _time_axis_dataset(time_cache, time_fingerprint, inspected_at_utc),
                guard,
            )
        except OutputWriteError as error:
            issues.append(
                _issue(
                    "V-OUT-041",
                    "error",
                    times_path,
                    f"Could not write the time-quality cache: {error}",
                    "Choose a writable output root outside forbidden roots.",
                )
            )
            return None, ValidationReport(tuple(issues))
        except (OSError, RuntimeError, TypeError, ValueError) as error:
            issues.append(
                _issue(
                    "V-OUT-041",
                    "error",
                    times_path,
                    f"Could not serialize the time-quality cache: {error}",
                    "Check the output filesystem and available disk space.",
                )
            )
            return None, ValidationReport(tuple(issues))

    progress(
        f"Inspection caches written; finished at {perf_counter() - started:.1f} s."
    )
    return (
        InspectionResult(
            merge_plan_path=merge_plan_path,
            times_path=times_path,
            grid_paths=grid_paths,
            reference_subrun=reference_subrun,
            cache_reused=False,
            duration_seconds=perf_counter() - started,
        ),
        ValidationReport(tuple(issues)),
    )


def _progress_share(done: int, total: int) -> str:
    return f"{done} of {total}, {100 * done / total:.0f}%"


def _inspect_time_metadata_for_selection(
    simulation: Simulation,
    reference_metadata: _SubRunInspection,
    *,
    time_zone: str | None,
    time_selections: Sequence[tuple[TimesConfig, Literal["first", "last"]]] | None,
    on_corrupt_output: Literal["mask", "error", "skip"],
    check_corrupt_partitions: bool = False,
    bed_cache: _BedCache | None = None,
    log: Callable[[str], None] | None = None,
) -> tuple[
    list[_SubRunInspection] | None,
    tuple[ValidationIssue, ...],
    frozenset[int],
]:
    subruns = simulation.subruns[1:]
    progress: Callable[[str], None] = log or (lambda _message: None)
    metadata_by_index = {simulation.subruns[0].index: reference_metadata}
    fully_inspected = {simulation.subruns[0].index}
    issues: list[ValidationIssue] = []

    if not check_corrupt_partitions:
        progress(
            "Reading the time of the first partition of "
            f"{len(subruns)} sub-runs (corrupt-partition checks are off)."
        )
        for position, subrun in enumerate(subruns, start=1):
            progress(
                f"Reading the time of sub-run {subrun.index}: "
                f"{_progress_share(position, len(subruns))}."
            )
            candidate, candidate_issues = _inspect_subrun_time_candidate(
                subrun,
                bed_cache=bed_cache,
            )
            issues.extend(candidate_issues)
            if candidate is None:
                progress(f"Time of sub-run {subrun.index} could not be read.")
                return None, tuple(issues), frozenset(fully_inspected)
            metadata_by_index[subrun.index] = candidate
        ordered = [metadata_by_index[subrun.index] for subrun in simulation.subruns]
        return ordered, tuple(issues), frozenset(fully_inspected)

    def inspect_full(indices: set[int]) -> None:
        targets = tuple(
            subrun
            for subrun in subruns
            if subrun.index in indices and subrun.index not in fully_inspected
        )
        if targets:
            progress(
                "Reading time metadata of sub-runs "
                f"{[subrun.index for subrun in targets]}."
            )
        candidates = {
            subrun.index: metadata_by_index[subrun.index]
            for subrun in targets
            if subrun.index in metadata_by_index
        }
        for subrun, (metadata, subrun_issues) in zip(
            targets,
            _inspect_subruns_time_metadata(
                targets,
                candidates=candidates,
                log=progress,
            ),
            strict=True,
        ):
            fully_inspected.add(subrun.index)
            issues.extend(subrun_issues)
            if metadata is not None:
                metadata_by_index[subrun.index] = metadata

    if not time_selections:
        inspect_full({subrun.index for subrun in subruns})
    else:
        progress(
            "Reading time candidates of "
            f"{len(subruns)} sub-runs to select the output times."
        )
        suspect_subruns: set[int] = set()
        for subrun in subruns:
            candidate, _ = _inspect_subrun_time_candidate(subrun)
            if candidate is None or candidate.corrupt_partitions:
                suspect_subruns.add(subrun.index)
            else:
                metadata_by_index[subrun.index] = candidate
        progress(
            f"{len(suspect_subruns)} sub-runs need full time metadata "
            "(unreadable or corrupt candidates)."
        )
        inspect_full(suspect_subruns)

        while len(metadata_by_index) == len(simulation.subruns):
            candidate_cache, candidate_issues = _prepare_time_axis(
                simulation,
                [metadata_by_index[subrun.index] for subrun in simulation.subruns],
                time_zone=time_zone,
                check_boundary_duplicates=False,
                boundary_subruns=frozenset(),
            )
            selected = (
                None
                if _has_errors(candidate_issues)
                else _selected_subrun_indices(
                    candidate_cache,
                    time_selections or (),
                    on_corrupt_output=on_corrupt_output,
                )
            )
            if selected is None:
                progress(
                    "The time selection cannot be resolved from the candidates; "
                    "reading full time metadata of all sub-runs."
                )
                inspect_full({subrun.index for subrun in subruns})
                break

            required = set(selected)
            for position, subrun in enumerate(simulation.subruns):
                if subrun.index not in selected:
                    continue
                if position > 0:
                    required.add(simulation.subruns[position - 1].index)
                if position + 1 < len(simulation.subruns):
                    required.add(simulation.subruns[position + 1].index)
            pending = required - fully_inspected
            if not pending:
                break
            progress(
                "Selected sub-runs and their neighbours need full time metadata: "
                f"{len(pending)} more sub-runs."
            )
            inspect_full(pending)

    if len(metadata_by_index) != len(simulation.subruns):
        return None, tuple(issues), frozenset(fully_inspected)
    ordered = [metadata_by_index[subrun.index] for subrun in simulation.subruns]
    return ordered, tuple(issues), frozenset(fully_inspected)


def _inspect_subruns_time_metadata(
    subruns: Sequence[SubRun],
    *,
    candidates: Mapping[int, _SubRunInspection] | None = None,
    log: Callable[[str], None] | None = None,
) -> tuple[tuple[_SubRunInspection | None, tuple[ValidationIssue, ...]], ...]:
    progress: Callable[[str], None] = log or (lambda _message: None)
    total = len(subruns)

    def inspect(
        subrun: SubRun,
    ) -> tuple[_SubRunInspection | None, tuple[ValidationIssue, ...]]:
        candidate = None if candidates is None else candidates.get(subrun.index)
        if candidate is None:
            return _inspect_subrun_time_metadata(subrun)
        return _inspect_subrun_time_metadata(
            subrun,
            candidate=candidate,
        )

    if total < _MIN_SUBRUNS_FOR_PARALLEL:
        results: list[tuple[_SubRunInspection | None, tuple[ValidationIssue, ...]]] = []
        for subrun in subruns:
            results.append(inspect(subrun))
            progress(
                f"Time metadata of sub-run {subrun.index} read "
                f"({len(results)} of {total})."
            )
        return tuple(results)

    worker_count = min(_MAX_DISCOVERY_WORKERS, total)
    results_by_position: dict[
        int, tuple[_SubRunInspection | None, tuple[ValidationIssue, ...]]
    ] = {}
    with ThreadPoolExecutor(
        max_workers=worker_count,
        thread_name_prefix="d3dplot-time-scan",
    ) as executor:
        positions = {
            executor.submit(inspect, subrun): position
            for position, subrun in enumerate(subruns)
        }
        for done, future in enumerate(as_completed(positions), start=1):
            position = positions[future]
            results_by_position[position] = future.result()
            progress(
                f"Time metadata of sub-run {subruns[position].index} read "
                f"({done} of {total})."
            )
    return tuple(results_by_position[position] for position in range(total))


def _inspect_subrun_time_candidate(
    subrun: SubRun,
    *,
    bed_cache: _BedCache | None = None,
    check_mdu_time_bounds: bool = False,
) -> tuple[_SubRunInspection | None, tuple[ValidationIssue, ...]]:
    netcdf4 = _netcdf4_module()
    path = subrun.map_files[0]
    try:
        with _NETCDF4_READ_LOCK, netcdf4.Dataset(path, mode="r") as dataset:
            time_series = _read_numeric_series(dataset, _TIME)
            morph_time_series = _read_numeric_series(dataset, _MORPH_TIME)
            if bed_cache is not None and time_series is not None:
                _prefetch_boundary_beds(dataset, subrun, time_series, bed_cache)
    except (
        EOFError,
        IndexError,
        OSError,
        RuntimeError,
        TypeError,
        ValueError,
    ) as error:
        return None, (
            _issue(
                _map_read_error_code(error),
                "error",
                path,
                f"Candidate map-time metadata could not be read: {error}",
                "Restore or regenerate this D-Flow FM map output.",
            ),
        )
    if time_series is None:
        return None, (
            _issue(
                "V-OUT-002",
                "error",
                path,
                "Required map-time variable 'time' is missing.",
                "Restore a complete D-Flow FM map file.",
            ),
        )

    return _finish_subrun_metadata(
        subrun,
        signatures=(),
        owned_counts=(),
        has_globalnr=False,
        times=(time_series,) * subrun.partition_count,
        morph_times=(morph_time_series,) * subrun.partition_count,
        issues=[],
        check_mdu_time_bounds=check_mdu_time_bounds,
    )


def _inspect_subrun_time_metadata(
    subrun: SubRun,
    *,
    candidate: _SubRunInspection | None = None,
) -> tuple[_SubRunInspection | None, tuple[ValidationIssue, ...]]:
    """Read only time metadata from one non-reference sub-run."""
    netcdf4 = _netcdf4_module()
    issues: list[ValidationIssue] = []
    times = [candidate.time_series] if candidate is not None else []
    morph_times = [candidate.morph_time_series] if candidate is not None else []

    paths = subrun.map_files[1:] if candidate is not None else subrun.map_files
    for path in paths:
        try:
            with _NETCDF4_READ_LOCK, netcdf4.Dataset(path, mode="r") as dataset:
                time_series = _read_numeric_series(dataset, _TIME)
                if time_series is None:
                    issues.append(
                        _issue(
                            "V-OUT-002",
                            "error",
                            path,
                            "Required map-time variable 'time' is missing.",
                            "Restore a complete D-Flow FM map file.",
                        )
                    )
                times.append(time_series)
                morph_times.append(_read_numeric_series(dataset, _MORPH_TIME))
        except (
            EOFError,
            IndexError,
            OSError,
            RuntimeError,
            TypeError,
            ValueError,
        ) as error:
            issues.append(
                _issue(
                    _map_read_error_code(error),
                    "error",
                    path,
                    f"Map time metadata could not be read: {error}",
                    "Restore or regenerate this D-Flow FM map output.",
                )
            )
            times.append(None)
            morph_times.append(None)

    return _finish_subrun_metadata(
        subrun,
        signatures=(),
        owned_counts=(),
        has_globalnr=False,
        times=times,
        morph_times=morph_times,
        issues=issues,
        check_mdu_time_bounds=False,
    )


def _inspect_subrun_metadata(
    subrun: SubRun,
    *,
    check_corrupt_partitions: bool = True,
    log: Callable[[str], None] | None = None,
) -> tuple[_SubRunInspection | None, tuple[ValidationIssue, ...]]:
    progress: Callable[[str], None] = log or (lambda _message: None)
    netcdf4 = _netcdf4_module()
    issues: list[ValidationIssue] = []
    signatures: list[str] = []
    owned_counts: list[int] = []
    domain_values: set[int] = set()
    global_numbers: list[_Array] = []
    globalnr_presence: list[bool] = []
    times: list[_NumericSeries | None] = []
    morph_times: list[_NumericSeries | None] = []
    first_time_pair: tuple[_NumericSeries | None, _NumericSeries | None] = (
        None,
        None,
    )

    for partition, path in enumerate(subrun.map_files):
        progress(
            f"Reading partition {partition + 1} of {len(subrun.map_files)} "
            f"in sub-run {subrun.index}: {path.name}."
        )
        if subrun.partitioned:
            match = _PARTITION_NAME.fullmatch(path.name)
            if match is None or int(match.group(2)) != partition:
                issues.append(
                    _issue(
                        "V-OUT-022",
                        "error",
                        path,
                        (
                            "Partition file number does not match expected "
                            f"partition {partition}."
                        ),
                        "Use consecutive map-file numbers starting at 0000.",
                    )
                )

        try:
            with _NETCDF4_READ_LOCK, netcdf4.Dataset(path, mode="r") as dataset:
                face_dimension = dataset.dimensions.get("mesh2d_nFaces")
                if face_dimension is None:
                    raise ValueError("required dimension 'mesh2d_nFaces' is missing")
                n_faces = len(face_dimension)
                if n_faces <= 0:
                    raise ValueError("dimension 'mesh2d_nFaces' is empty")

                edge_dimension = dataset.dimensions.get("mesh2d_nEdges")
                if edge_dimension is None:
                    raise ValueError("required dimension 'mesh2d_nEdges' is missing")
                n_edges = len(edge_dimension)
                if n_edges <= 0:
                    raise ValueError("dimension 'mesh2d_nEdges' is empty")

                domain = _read_integer_variable(dataset, _FACE_DOMAIN)
                globalnr = _read_integer_variable(dataset, _FACE_GLOBALNR)
                face_nodes = _read_integer_variable(dataset, _FACE_NODES)
                edge_nodes = _read_integer_variable(dataset, _EDGE_NODES)
                if face_nodes is None:
                    issues.append(
                        _issue(
                            "V-OUT-002",
                            "error",
                            path,
                            f"Required topology variable {_FACE_NODES!r} is missing.",
                            "Restore a complete D-Flow FM map file.",
                        )
                    )
                    continue
                if face_nodes.values.ndim != 2 or face_nodes.values.shape[0] != n_faces:
                    issues.append(
                        _issue(
                            "V-OUT-002",
                            "error",
                            path,
                            (
                                f"Topology variable {_FACE_NODES!r} does not "
                                "match the face dimension."
                            ),
                            "Restore a complete D-Flow FM map file.",
                        )
                    )
                    continue

                if edge_nodes is None:
                    issues.append(
                        _issue(
                            "V-OUT-002",
                            "error",
                            path,
                            f"Required topology variable {_EDGE_NODES!r} is missing.",
                            "Restore edge-node connectivity in the map file.",
                        )
                    )
                    continue
                if (
                    edge_nodes.values.ndim != 2
                    or edge_nodes.values.shape != (n_edges, 2)
                    or edge_nodes.mask.any()
                ):
                    issues.append(
                        _issue(
                            "V-OUT-002",
                            "error",
                            path,
                            (
                                f"Topology variable {_EDGE_NODES!r} does not "
                                "match the edge dimension."
                            ),
                            "Restore valid endpoints for every mesh edge.",
                        )
                    )
                    continue

                signature = _topology_signature(
                    n_faces,
                    n_edges,
                    domain,
                    globalnr,
                    face_nodes,
                    edge_nodes,
                )
                signatures.append(signature)

                if subrun.partitioned:
                    if domain is None:
                        issues.append(
                            _issue(
                                "V-OUT-022",
                                "error",
                                path,
                                f"Partitioned map file is missing {_FACE_DOMAIN!r}.",
                                (
                                    "Restore the domain-number variable in every "
                                    "partition."
                                ),
                            )
                        )
                        owned_counts.append(0)
                    elif (
                        domain.values.ndim != 1
                        or domain.values.size != n_faces
                        or domain.mask.any()
                    ):
                        issues.append(
                            _issue(
                                "V-OUT-022",
                                "error",
                                path,
                                (
                                    f"Partition ownership in {_FACE_DOMAIN!r} is "
                                    "masked or has an invalid shape."
                                ),
                                "Restore valid domain numbers for every face.",
                            )
                        )
                        owned_counts.append(0)
                    else:
                        domain_for_faces = domain.values
                        domain_values.update(
                            int(value) for value in np.unique(domain_for_faces)
                        )
                        owned = np.flatnonzero(domain_for_faces == partition)
                        if owned.size == 0:
                            issues.append(
                                _issue(
                                    "V-OUT-022",
                                    "error",
                                    path,
                                    f"Partition {partition} owns no faces.",
                                    "Restore consistent D-Flow FM domain numbers.",
                                )
                            )
                        owned_counts.append(int(owned.size))
                else:
                    owned = np.arange(n_faces, dtype=np.int64)
                    owned_counts.append(n_faces)
                    if domain is not None and (
                        domain.values.ndim != 1
                        or domain.values.size != n_faces
                        or domain.mask.any()
                        or np.any(domain.values != 0)
                    ):
                        issues.append(
                            _issue(
                                "V-OUT-022",
                                "error",
                                path,
                                (
                                    "An unpartitioned map file has inconsistent "
                                    "domain numbers."
                                ),
                                (
                                    "Use zero domain numbers or omit the "
                                    "partition-domain variable."
                                ),
                            )
                        )

                if globalnr is not None and owned_counts[-1] > 0:
                    if (
                        globalnr.values.ndim != 1
                        or globalnr.values.size != n_faces
                        or globalnr.mask[owned].any()
                    ):
                        issues.append(
                            _issue(
                                "V-OUT-022",
                                "error",
                                path,
                                (
                                    f"Owned-face values in {_FACE_GLOBALNR!r} are "
                                    "masked or have an invalid shape."
                                ),
                                (
                                    "Restore valid global face numbers for every "
                                    "owned face."
                                ),
                            )
                        )
                    else:
                        global_numbers.append(globalnr.values[owned])
                globalnr_presence.append(globalnr is not None)

                if check_corrupt_partitions or partition == 0:
                    time_series = _read_numeric_series(dataset, _TIME)
                    if time_series is None:
                        issues.append(
                            _issue(
                                "V-OUT-002",
                                "error",
                                path,
                                "Required map-time variable 'time' is missing.",
                                "Restore a complete D-Flow FM map file.",
                            )
                        )
                    morph_series = _read_numeric_series(dataset, _MORPH_TIME)
                    if partition == 0:
                        first_time_pair = (time_series, morph_series)
                else:
                    time_series, morph_series = first_time_pair
                times.append(time_series)
                morph_times.append(morph_series)
        except (
            EOFError,
            IndexError,
            OSError,
            RuntimeError,
            TypeError,
            ValueError,
        ) as error:
            issues.append(
                _issue(
                    _map_read_error_code(error),
                    "error",
                    path,
                    f"Map topology metadata could not be read: {error}",
                    "Restore or regenerate this D-Flow FM map output.",
                )
            )

    if len(signatures) != subrun.partition_count:
        return None, tuple(issues)

    if subrun.partitioned and domain_values != set(range(subrun.partition_count)):
        issues.append(
            _issue(
                "V-OUT-022",
                "error",
                subrun.folder,
                (
                    "Domain numbers across partition files do not equal the "
                    "partition numbers."
                ),
                "Restore domain values that match file numbers 0 through N-1.",
            )
        )

    any_globalnr = any(globalnr_presence)
    all_globalnr = bool(globalnr_presence) and all(globalnr_presence)
    if any_globalnr and not all_globalnr:
        issues.append(
            _issue(
                "V-OUT-022",
                "error",
                subrun.folder,
                "The global-face-number variable is present in only some partitions.",
                (
                    "Restore the variable in every partition or omit it from "
                    "every partition."
                ),
            )
        )
    if all_globalnr:
        owned_globalnr = (
            np.concatenate(global_numbers)
            if global_numbers
            else np.empty(0, dtype=np.int64)
        )
        expected = np.arange(1, owned_globalnr.size + 1, dtype=np.int64)
        if (
            owned_globalnr.size == 0
            or np.any(owned_globalnr < 1)
            or np.unique(owned_globalnr).size != owned_globalnr.size
            or not np.array_equal(np.sort(owned_globalnr), expected)
        ):
            issues.append(
                _issue(
                    "V-OUT-022",
                    "error",
                    subrun.folder,
                    (
                        "Owned global face numbers are not unique and complete "
                        "from 1 through n_faces."
                    ),
                    "Restore 1-based global numbering for all owned faces.",
                )
            )

    if any(issue.level == "error" for issue in issues):
        return (
            _SubRunInspection(
                signatures=tuple(signatures),
                owned_counts=tuple(owned_counts),
                has_globalnr=all_globalnr,
                time_consistent=False,
                corrupt_partitions=(),
                time_series=None,
                morph_time_series=None,
            ),
            tuple(issues),
        )

    return _finish_subrun_metadata(
        subrun,
        signatures=tuple(signatures),
        owned_counts=tuple(owned_counts),
        has_globalnr=all_globalnr,
        times=times,
        morph_times=morph_times,
        issues=issues,
    )


def _finish_subrun_metadata(
    subrun: SubRun,
    *,
    signatures: Sequence[str],
    owned_counts: Sequence[int],
    has_globalnr: bool,
    times: Sequence[_NumericSeries | None],
    morph_times: Sequence[_NumericSeries | None],
    issues: list[ValidationIssue],
    check_mdu_time_bounds: bool = True,
) -> tuple[_SubRunInspection | None, tuple[ValidationIssue, ...]]:
    if (
        len(signatures) not in {0, subrun.partition_count}
        or len(times) != subrun.partition_count
        or len(morph_times) != subrun.partition_count
    ):
        return None, tuple(issues)

    if any(issue.level == "error" for issue in issues):
        return None, tuple(issues)

    (
        corrupt_map_indices,
        time_available,
        reference_times,
        reference_morph_times,
    ) = _inconsistent_map_times(
        times,
        morph_times,
        subrun,
        check_mdu_time_bounds=check_mdu_time_bounds,
    )
    if corrupt_map_indices:
        description = "; ".join(
            f"partition {partition}: map indices {', '.join(map(str, indices))}"
            for partition, indices in sorted(corrupt_map_indices.items())
        )
        issues.append(
            ValidationIssue(
                code="V-OUT-030",
                level="warning",
                location=str(subrun.folder),
                message=f"Inconsistent or corrupt time/morft values ({description}).",
                hint=(
                    "The affected partition and time are retained in the time "
                    "cache for the configured corrupt-output policy."
                ),
            )
        )

    return (
        _SubRunInspection(
            signatures=tuple(signatures),
            owned_counts=tuple(owned_counts),
            has_globalnr=has_globalnr,
            time_consistent=time_available and not corrupt_map_indices,
            corrupt_partitions=tuple(
                (partition, tuple(indices))
                for partition, indices in sorted(corrupt_map_indices.items())
            ),
            time_series=reference_times,
            morph_time_series=reference_morph_times,
        ),
        tuple(issues),
    )


def _inconsistent_map_times(
    times: Sequence[_NumericSeries | None],
    morph_times: Sequence[_NumericSeries | None],
    subrun: SubRun,
    *,
    check_mdu_time_bounds: bool = True,
) -> tuple[
    dict[int, set[int]],
    bool,
    _NumericSeries | None,
    _NumericSeries | None,
]:
    corrupt: dict[int, set[int]] = {}
    time_present = all(series is not None for series in times)
    if not time_present:
        return corrupt, False, None, None

    numeric_times = cast(tuple[_NumericSeries, ...], tuple(times))
    if check_mdu_time_bounds:
        _mark_mdu_time_bounds(numeric_times, subrun, corrupt)
    reference_times, time_ok = _mark_inconsistent_series(numeric_times, corrupt)

    present_morph = [series is not None for series in morph_times]
    if any(present_morph) and not all(present_morph):
        expected_length = max(
            (series.values.size for series in morph_times if series is not None),
            default=0,
        )
        for partition, present in enumerate(present_morph):
            if not present:
                corrupt.setdefault(partition, set()).update(range(expected_length))
        morph_ok = False
        reference_morph_times = None
    elif all(present_morph):
        reference_morph_times, morph_ok = _mark_inconsistent_series(
            cast(tuple[_NumericSeries, ...], tuple(morph_times)),
            corrupt,
        )
    else:
        morph_ok = True
        reference_morph_times = None

    return (
        corrupt,
        time_ok and morph_ok,
        reference_times,
        reference_morph_times,
    )


def _mark_inconsistent_series(
    series: tuple[_NumericSeries, ...],
    corrupt: dict[int, set[int]],
) -> tuple[_NumericSeries, bool]:
    lengths = [item.values.size for item in series]
    most_common_length, length_count = Counter(lengths).most_common(1)[0]
    reference_length = max(lengths, default=0)
    if length_count <= len(series) // 2:
        for partition in range(len(series)):
            corrupt.setdefault(partition, set()).update(range(reference_length))
        reference_values = np.full(reference_length, np.nan, dtype=np.float64)
        return (
            _NumericSeries(
                values=reference_values,
                mask=np.ones(reference_length, dtype=np.bool_),
                units=None,
                calendar=None,
            ),
            False,
        )

    for partition, length in enumerate(lengths):
        if length != most_common_length:
            corrupt.setdefault(partition, set()).update(
                range(max(length, most_common_length))
            )

    unit_counts = Counter((item.units, item.calendar) for item in series)
    (common_unit, common_calendar), unit_count = unit_counts.most_common(1)[0]
    if unit_count <= len(series) // 2:
        for partition in range(len(series)):
            corrupt.setdefault(partition, set()).update(range(most_common_length))
        reference_values = np.full(most_common_length, np.nan, dtype=np.float64)
        return (
            _NumericSeries(
                values=reference_values,
                mask=np.ones(most_common_length, dtype=np.bool_),
                units=None,
                calendar=None,
            ),
            False,
        )
    for partition, item in enumerate(series):
        if (item.units, item.calendar) != (common_unit, common_calendar):
            corrupt.setdefault(partition, set()).update(range(item.values.size))

    values = np.full((len(series), most_common_length), np.nan, dtype=np.float64)
    for partition, item in enumerate(series):
        length = min(item.values.size, most_common_length)
        values[partition, :length] = item.values[:length]
        values[partition, :length][item.mask[:length]] = np.nan

    reference_values = np.full(most_common_length, np.nan, dtype=np.float64)
    majority_available = True
    for index in range(most_common_length):
        column = values[:, index]
        finite = np.isfinite(column)
        for partition in range(len(series)):
            if index in corrupt.get(partition, set()):
                finite[partition] = False
        if not finite.any():
            majority_available = False
            for partition in range(len(series)):
                corrupt.setdefault(partition, set()).add(index)
            continue

        median = float(np.median(column[finite]))
        within_tolerance = finite & (np.abs(column - median) <= _TIME_TOLERANCE_S)
        if int(within_tolerance.sum()) <= len(series) // 2:
            majority_available = False
            for partition in range(len(series)):
                corrupt.setdefault(partition, set()).add(index)
            continue
        reference_values[index] = float(np.median(column[within_tolerance]))
        for partition, is_consistent in enumerate(within_tolerance):
            if not is_consistent:
                corrupt.setdefault(partition, set()).add(index)

    return (
        _NumericSeries(
            values=reference_values,
            mask=~np.isfinite(reference_values),
            units=common_unit,
            calendar=common_calendar,
        ),
        majority_available,
    )


def _mark_mdu_time_bounds(
    series: tuple[_NumericSeries, ...],
    subrun: SubRun,
    corrupt: dict[int, set[int]],
) -> None:
    start = _numeric_time_bound(subrun.mdu.tstart)
    stop = _numeric_time_bound(subrun.mdu.tstop)
    if start is None and stop is None:
        return
    mdu_seconds_per_unit = time_unit_seconds(subrun.mdu.tunit)
    if mdu_seconds_per_unit is None:
        return
    start_seconds = start * mdu_seconds_per_unit if start is not None else None
    stop_seconds = stop * mdu_seconds_per_unit if stop is not None else None
    for partition, item in enumerate(series):
        map_seconds_per_unit = time_unit_seconds(item.units)
        if map_seconds_per_unit is None:
            continue
        values = item.values * map_seconds_per_unit
        outside = np.zeros(values.shape, dtype=np.bool_)
        if start_seconds is not None:
            outside |= values < start_seconds - _TIME_TOLERANCE_S
        if stop_seconds is not None:
            outside |= values > stop_seconds + _TIME_TOLERANCE_S
        outside |= item.mask | ~np.isfinite(values)
        invalid_indices = np.flatnonzero(outside)
        if invalid_indices.size:
            corrupt.setdefault(partition, set()).update(
                int(index) for index in invalid_indices
            )


def _numeric_time_bound(value: float | str) -> float | None:
    if isinstance(value, str):
        try:
            parsed = float(value)
        except ValueError:
            return None
    else:
        parsed = float(value)
    return parsed if np.isfinite(parsed) else None


def _selected_subrun_indices(
    cache: _TimeAxisCache,
    selections: Sequence[tuple[TimesConfig, Literal["first", "last"]]],
    *,
    on_corrupt_output: Literal["mask", "error", "skip"],
) -> set[int] | None:
    if not selections:
        return None
    axis = TimeAxis(
        entries=tuple(
            TimeEntry(
                time_index=index,
                subrun=record.subrun,
                local_index=record.local_index,
                time=record.time,
                morph_time=record.morph_time,
                corrupt_partitions=record.corrupt_partitions,
            )
            for index, record in enumerate(cache.records)
        ),
        source_utc_offset=cache.source_utc_offset,
        morphology_available=cache.morphology_available,
    )
    selected_subruns: set[int] = set()
    for times, duplicate_policy in selections:
        result = axis.select(
            times,
            naive_time_zone=cache.source_utc_offset,
            duplicate_morphological_times=duplicate_policy,
            on_corrupt_output=on_corrupt_output,
        )
        if not result.is_valid or not result.entries:
            return None
        selected_subruns.update(entry.subrun for entry in result.entries)
    return selected_subruns


def _prepare_time_axis(
    simulation: Simulation,
    subrun_metadata: Sequence[_SubRunInspection],
    *,
    time_zone: str | None,
    check_boundary_duplicates: bool,
    boundary_subruns: frozenset[int] | None = None,
    bed_cache: _BedCache | None = None,
    log: Callable[[str], None] | None = None,
) -> tuple[_TimeAxisCache, tuple[ValidationIssue, ...]]:
    progress: Callable[[str], None] = log or (lambda _message: None)
    issues: list[ValidationIssue] = []
    records_by_subrun: dict[int, list[_TimeRecord]] = {}
    timezone_conflicts: dict[str, set[int]] = {}
    source_utc_offset: str | None = None

    for subrun, metadata in zip(simulation.subruns, subrun_metadata, strict=True):
        time_series = metadata.time_series
        if time_series is None:
            records_by_subrun[subrun.index] = []
            continue

        zone, conflicts, config_issue = _time_zone_for_subrun(
            subrun,
            time_series.units,
            time_zone,
        )
        if config_issue is not None:
            issues.append(config_issue)
        for conflict in conflicts:
            timezone_conflicts.setdefault(conflict, set()).add(subrun.index)
        if source_utc_offset is None:
            source_utc_offset = offset_text(zone)
        elif offset_text(zone) != source_utc_offset:
            timezone_conflicts.setdefault(
                (
                    f"sub-run {subrun.index} uses {offset_text(zone)} while "
                    f"the simulation source offset is {source_utc_offset}"
                ),
                set(),
            ).add(subrun.index)

        if not time_series.units:
            issues.append(
                _issue(
                    "V-OUT-002",
                    "error",
                    subrun.folder,
                    "Map-time variable 'time' has no CF time units.",
                    "Provide units such as 'seconds since 2021-01-01 00:00:00 +01:00'.",
                )
            )
            records_by_subrun[subrun.index] = []
            continue

        corrupt_by_partition: dict[int, set[int]] = {}
        for partition, indices in metadata.corrupt_partitions:
            corrupt_by_partition[partition] = set(indices)

        calendar = time_series.calendar or "standard"
        offset_hours = _timezone_hours(zone)
        try:
            map_origin = decode_cf_time(
                0.0,
                time_series.units,
                calendar,
                offset_hours,
            )
            refdate_text = str(subrun.mdu.refdate)
            refdate = datetime.strptime(refdate_text, "%Y%m%d").date()
        except (TypeError, ValueError):
            map_origin = None
            refdate = None
        if map_origin is not None and refdate is not None:
            if map_origin.date() != refdate:
                issues.append(
                    _issue(
                        "V-MDU-002",
                        "warning",
                        subrun.mdu.mdu_path,
                        (
                            f"MDU RefDate {refdate.isoformat()} differs from the "
                            f"map time-units origin {map_origin.date().isoformat()}."
                        ),
                        "Confirm that the map time origin is intentional.",
                    )
                )
        decoded_times: list[datetime | None] = []
        decode_error: str | None = None
        for local_index, value in enumerate(time_series.values):
            if (
                local_index >= time_series.mask.size
                or bool(time_series.mask[local_index])
                or not np.isfinite(value)
            ):
                decoded_times.append(None)
                continue
            try:
                decoded = decode_cf_time(
                    float(value),
                    time_series.units,
                    calendar,
                    offset_hours,
                )
            except ValueError as error:
                decode_error = str(error)
                decoded = None
            if decoded is None and decode_error is None:
                decode_error = (
                    f"Unsupported or invalid CF time units/calendar "
                    f"({time_series.units!r}, {calendar!r})."
                )
            decoded_times.append(decoded)

        if decode_error is not None:
            issues.append(
                _issue(
                    "V-OUT-002",
                    "error",
                    subrun.folder,
                    f"Map-time values could not be decoded: {decode_error}",
                    "Use a supported CF time unit and Gregorian calendar.",
                )
            )

        morph_series = metadata.morph_time_series
        raw_morph_units = (
            morph_series.units
            if morph_series is not None and morph_series.units
            else time_series.units
        )
        morph_units = (
            cf_time_units_with_origin(
                raw_morph_units,
                time_series.units,
            )
            or raw_morph_units
        )
        morph_calendar = (
            morph_series.calendar
            if morph_series is not None and morph_series.calendar
            else calendar
        )
        decoded_morph_times: list[datetime | None] = []
        morph_decode_error: str | None = None
        if morph_series is not None:
            explicit_morph_zone = timezone_from_cf_units(morph_units)
            if explicit_morph_zone is not None and offset_text(
                explicit_morph_zone
            ) != offset_text(zone):
                timezone_conflicts.setdefault(
                    (
                        "morphological time units use "
                        f"{offset_text(explicit_morph_zone)} while hydrodynamic "
                        f"time uses {offset_text(zone)}"
                    ),
                    set(),
                ).add(subrun.index)

            for local_index, value in enumerate(morph_series.values):
                if (
                    local_index >= morph_series.mask.size
                    or bool(morph_series.mask[local_index])
                    or not np.isfinite(value)
                ):
                    decoded_morph_times.append(None)
                    continue
                try:
                    decoded = decode_cf_time(
                        float(value),
                        morph_units,
                        morph_calendar,
                        offset_hours,
                    )
                except ValueError as error:
                    morph_decode_error = str(error)
                    decoded = None
                if decoded is None and morph_decode_error is None:
                    morph_decode_error = (
                        "Morphological time has unsupported or invalid CF "
                        f"units/calendar ({morph_units!r}, {morph_calendar!r})."
                    )
                decoded_morph_times.append(decoded)

        if morph_decode_error is not None:
            issues.append(
                _issue(
                    "V-OUT-002",
                    "error",
                    subrun.folder,
                    morph_decode_error,
                    "Use supported CF time units and a Gregorian calendar for morft.",
                )
            )

        subrun_records: list[_TimeRecord] = []
        for local_index, decoded_time in enumerate(decoded_times):
            if decoded_time is None:
                continue
            morph_time = (
                decoded_morph_times[local_index]
                if local_index < len(decoded_morph_times)
                else None
            )
            corrupt_partitions = tuple(
                partition
                for partition, indices in sorted(corrupt_by_partition.items())
                if local_index in indices
            )
            subrun_records.append(
                _TimeRecord(
                    subrun=subrun.index,
                    local_index=local_index,
                    time=decoded_time,
                    morph_time=morph_time,
                    corrupt_partitions=corrupt_partitions,
                )
            )
        records_by_subrun[subrun.index] = subrun_records

    if source_utc_offset is None:
        source_utc_offset = "+00:00"

    for conflict, affected_subruns in sorted(timezone_conflicts.items()):
        subruns_text = ", ".join(str(index) for index in sorted(affected_subruns))
        issues.append(
            ValidationIssue(
                code="V-TIME-002",
                level="warning",
                location=str(simulation.root),
                message=(
                    f"Time-zone offsets conflict in sub-run(s) {subruns_text}: "
                    f"{conflict}."
                ),
                hint=(
                    "Map time units take precedence, followed by an explicit MDU "
                    "Tzone and the configured project time_zone."
                ),
            )
        )

    records: list[_TimeRecord] = []
    metadata_by_index = {
        subrun.index: metadata
        for subrun, metadata in zip(simulation.subruns, subrun_metadata, strict=True)
    }
    dropped: set[tuple[int, int]] = set()
    bed_cache = {} if bed_cache is None else bed_cache
    boundary_count = len(simulation.subruns) - 1
    for position, (previous, following) in enumerate(
        zip(simulation.subruns, simulation.subruns[1:], strict=False),
        start=1,
    ):
        progress(
            "Checking the restart boundary into sub-run "
            f"{following.index}: {_progress_share(position, boundary_count)}."
        )
        previous_series = metadata_by_index[previous.index].time_series
        following_series = metadata_by_index[following.index].time_series
        if previous_series is None or following_series is None:
            continue
        previous_index = previous_series.values.size - 1
        previous_record = next(
            (
                record
                for record in records_by_subrun.get(previous.index, ())
                if record.local_index == previous_index
            ),
            None,
        )
        following_record = next(
            (
                record
                for record in records_by_subrun.get(following.index, ())
                if record.local_index == 0
            ),
            None,
        )
        if previous_record is None or following_record is None:
            continue
        if abs((previous_record.time - following_record.time).total_seconds()) > 1:
            continue

        boundary_selected = boundary_subruns is None or (
            previous.index in boundary_subruns and following.index in boundary_subruns
        )
        previous_morph = previous_record.morph_time
        following_morph = following_record.morph_time
        if boundary_selected and (
            (previous_morph is None) != (following_morph is None)
            or (
                previous_morph is not None
                and following_morph is not None
                and abs((previous_morph - following_morph).total_seconds()) > 1
            )
        ):
            issues.append(
                ValidationIssue(
                    code="V-OUT-032",
                    level="error",
                    location=str(simulation.root),
                    message=(
                        f"Restart boundary between sub-runs {previous.index} and "
                        f"{following.index} duplicates hydrodynamic time "
                        f"{previous_record.time.isoformat()} but has different "
                        "morphological times."
                    ),
                    hint=(
                        "Restore matching morft values at the shared restart boundary."
                    ),
                )
            )

        if check_boundary_duplicates and boundary_selected:
            for cached_key in [key for key in bed_cache if key[0] < previous.index]:
                del bed_cache[cached_key]
            comparison_error: str | None = None
            try:
                comparison = _compare_boundary_bed_levels(
                    previous,
                    following,
                    previous_record,
                    following_record,
                    metadata_by_index[previous.index],
                    metadata_by_index[following.index],
                    bed_cache,
                )
            except (
                EOFError,
                IndexError,
                OSError,
                RuntimeError,
                TypeError,
                ValueError,
            ) as error:
                comparison_error = str(error)
                comparison = None
            if comparison is not True:
                detail = (
                    "bed-level values differ"
                    if comparison is False
                    else (
                        f"bed-level values could not be compared: {comparison_error}"
                        if comparison_error is not None
                        else "bed-level values could not be compared"
                    )
                )
                issues.append(
                    ValidationIssue(
                        code="V-OUT-033",
                        level="warning",
                        location=str(simulation.root),
                        message=(
                            f"Restart boundary between sub-runs {previous.index} "
                            f"and {following.index} duplicates hydrodynamic time "
                            f"{previous_record.time.isoformat()}, but {detail} in "
                            "the reference partition."
                        ),
                        hint=(
                            "Check the bed level in the lowest-numbered partition "
                            "that is healthy at both boundary outputs."
                        ),
                    )
                )
        dropped.add((following.index, following_record.local_index))

    for subrun in simulation.subruns:
        records.extend(
            record
            for record in records_by_subrun.get(subrun.index, ())
            if (record.subrun, record.local_index) not in dropped
        )
    records.sort(key=lambda record: (record.time, record.subrun, record.local_index))
    return (
        _TimeAxisCache(
            records=tuple(records),
            source_utc_offset=source_utc_offset,
            partition_count=simulation.subruns[0].partition_count,
            morphology_available=any(
                metadata.morph_time_series is not None for metadata in subrun_metadata
            ),
        ),
        tuple(issues),
    )


def _time_zone_for_subrun(
    subrun: SubRun,
    units: str | None,
    configured_time_zone: str | None,
) -> tuple[timezone, tuple[str, ...], ValidationIssue | None]:
    map_zone = timezone_from_cf_units(units)
    configuration_issue: ValidationIssue | None = None
    configured_zone: timezone | None = None
    mdu_zone: timezone | None
    if configured_time_zone is not None:
        try:
            configured_zone = timezone_from_offset(configured_time_zone)
        except ValueError as error:
            configuration_issue = _issue(
                "V-CFG-001",
                "error",
                subrun.folder,
                f"Invalid project time_zone: {error}",
                "Use a fixed offset such as '+01:00' or '-05:00'.",
            )

    try:
        mdu_zone = timezone_from_hours(subrun.mdu.tzone)
    except ValueError:
        mdu_zone = None

    selected_zone: timezone | None
    if map_zone is not None:
        selected_zone = map_zone
    elif subrun.mdu.tzone_explicit and mdu_zone is not None:
        selected_zone = mdu_zone
    elif configured_zone is not None:
        selected_zone = configured_zone
    else:
        selected_zone = mdu_zone

    conflicts: list[str] = []
    if selected_zone is None:
        selected_zone = UTC
        conflicts.append("No model time-zone offset is available; using UTC")
    selected_text = offset_text(selected_zone) if selected_zone else None
    if map_zone is not None and subrun.mdu.tzone_explicit and mdu_zone is not None:
        if offset_text(map_zone) != offset_text(mdu_zone):
            conflicts.append(
                f"map units use {offset_text(map_zone)} while MDU Tzone uses "
                f"{offset_text(mdu_zone)}; using {offset_text(map_zone)}"
            )
    if configured_zone is not None and selected_text is not None:
        if offset_text(configured_zone) != selected_text:
            conflicts.append(
                f"configured time_zone is {offset_text(configured_zone)} while "
                f"the selected model offset is {selected_text}; using "
                f"{selected_text}"
            )
    if mdu_zone is None and map_zone is not None:
        conflicts.append("MDU Tzone is invalid; using the offset from map units")
    elif mdu_zone is None and configured_zone is not None:
        conflicts.append("MDU Tzone is invalid; using configured time_zone")

    return selected_zone, tuple(conflicts), configuration_issue


def _compare_boundary_bed_levels(
    previous: SubRun,
    following: SubRun,
    previous_record: _TimeRecord,
    following_record: _TimeRecord,
    previous_metadata: _SubRunInspection,
    following_metadata: _SubRunInspection,
    bed_cache: _BedCache,
) -> bool | None:
    corrupt_previous = set(previous_record.corrupt_partitions)
    corrupt_following = set(following_record.corrupt_partitions)
    for partition in range(previous.partition_count):
        if partition in corrupt_previous or partition in corrupt_following:
            continue
        previous_values = _cached_reference_bed(
            bed_cache,
            previous,
            partition,
            previous_record.local_index,
            _last_time_index(previous_metadata),
        )
        following_values = _cached_reference_bed(
            bed_cache,
            following,
            partition,
            following_record.local_index,
            _last_time_index(following_metadata),
        )
        if previous_values is None or following_values is None:
            continue
        left_keys, left_values, left_global = previous_values
        right_keys, right_values, right_global = following_values
        if left_global != right_global:
            continue
        common, left_positions, right_positions = np.intersect1d(
            left_keys,
            right_keys,
            assume_unique=True,
            return_indices=True,
        )
        if common.size == 0:
            continue
        if (
            not left_global
            and not right_global
            and not _same_partition_topology(
                previous,
                following,
                partition,
                previous_metadata,
                following_metadata,
            )
        ):
            continue
        left_aligned = left_values[left_positions]
        right_aligned = right_values[right_positions]
        finite = np.isfinite(left_aligned) & np.isfinite(right_aligned)
        if not finite.any():
            continue
        return bool(np.array_equal(left_aligned[finite], right_aligned[finite]))
    return None


def _same_partition_topology(
    previous: SubRun,
    following: SubRun,
    partition: int,
    previous_metadata: _SubRunInspection,
    following_metadata: _SubRunInspection,
) -> bool:
    if partition < len(previous_metadata.signatures) and partition < len(
        following_metadata.signatures
    ):
        return (
            previous_metadata.signatures[partition]
            == following_metadata.signatures[partition]
        )
    previous_signature = _read_partition_topology_signature(
        previous.map_files[partition]
    )
    following_signature = _read_partition_topology_signature(
        following.map_files[partition]
    )
    return previous_signature is not None and previous_signature == following_signature


def _read_partition_topology_signature(path: Path) -> str | None:
    netcdf4 = _netcdf4_module()
    try:
        with _NETCDF4_READ_LOCK, netcdf4.Dataset(path, mode="r") as dataset:
            face_dimension = dataset.dimensions.get("mesh2d_nFaces")
            edge_dimension = dataset.dimensions.get("mesh2d_nEdges")
            if face_dimension is None or edge_dimension is None:
                return None
            face_nodes = _read_integer_variable(dataset, _FACE_NODES)
            edge_nodes = _read_integer_variable(dataset, _EDGE_NODES)
            if face_nodes is None or edge_nodes is None:
                return None
            return _topology_signature(
                len(face_dimension),
                len(edge_dimension),
                _read_integer_variable(dataset, _FACE_DOMAIN),
                _read_integer_variable(dataset, _FACE_GLOBALNR),
                face_nodes,
                edge_nodes,
            )
    except (
        EOFError,
        IndexError,
        OSError,
        RuntimeError,
        TypeError,
        ValueError,
    ):
        return None


def _last_time_index(metadata: _SubRunInspection) -> int:
    if metadata.time_series is None:
        return 0
    return int(metadata.time_series.values.size) - 1


def _cached_reference_bed(
    bed_cache: _BedCache,
    subrun: SubRun,
    partition: int,
    local_index: int,
    last_index: int,
) -> _PartitionBed | None:
    """Return a partition's bed at one index, opening the partition at most once.

    The boundary check needs the first index of a sub-run (as the following
    side) and its last index (as the previous side), so both are read together.
    """
    key = (subrun.index, partition)
    beds = bed_cache.get(key, {})
    if local_index not in beds:
        wanted = sorted({0, last_index, local_index})
        beds = {**beds, **_read_reference_partition_beds(subrun, partition, wanted)}
        bed_cache[key] = beds
    return beds[local_index]


def _prefetch_boundary_beds(
    dataset: Any,
    subrun: SubRun,
    time_series: _NumericSeries,
    bed_cache: _BedCache,
) -> None:
    """Read partition 0's bed at the sub-run's first and last time from the open file.

    Only the first and last index are read, because those are the only indices
    the restart-boundary check uses. Failures are left to the boundary check,
    which reports them as before.
    """
    last_index = int(time_series.values.size) - 1
    try:
        beds = _partition_beds_from_dataset(dataset, 0, sorted({0, last_index}))
    except (
        EOFError,
        IndexError,
        OSError,
        RuntimeError,
        TypeError,
        ValueError,
    ):
        return
    bed_cache[(subrun.index, 0)] = beds


def _read_reference_partition_beds(
    subrun: SubRun,
    partition: int,
    local_indices: Sequence[int],
) -> dict[int, _PartitionBed | None]:
    path = subrun.map_files[partition]
    netcdf4 = _netcdf4_module()
    with _NETCDF4_READ_LOCK, netcdf4.Dataset(path, mode="r") as dataset:
        return _partition_beds_from_dataset(dataset, partition, local_indices)


def _partition_beds_from_dataset(
    dataset: Any,
    partition: int,
    local_indices: Sequence[int],
) -> dict[int, _PartitionBed | None]:
    unavailable: dict[int, _PartitionBed | None] = dict.fromkeys(local_indices)
    variable = next(
        (
            dataset.variables[name]
            for name in ("mesh2d_mor_bl", "mesh2d_flowelem_bl")
            if name in dataset.variables
        ),
        None,
    )
    if variable is None or "mesh2d_nFaces" not in variable.dimensions:
        return unavailable

    dimensions = variable.dimensions
    remaining_dimensions = tuple(
        dimension for dimension in dimensions if dimension != "time"
    )
    if remaining_dimensions != ("mesh2d_nFaces",):
        return unavailable

    domain = _read_integer_variable(dataset, _FACE_DOMAIN)
    if domain is None:
        face_count = variable.shape[dimensions.index("mesh2d_nFaces")]
        local_faces = np.arange(face_count, dtype=np.int64)
    else:
        local_faces = np.flatnonzero(~domain.mask & (domain.values == partition))
    if local_faces.size == 0:
        return unavailable

    globalnr = _read_integer_variable(dataset, _FACE_GLOBALNR)
    if globalnr is not None:
        if globalnr.mask[local_faces].any():
            return unavailable
        keys = globalnr.values[local_faces]
        has_global_ids = True
    else:
        keys = local_faces
        has_global_ids = False

    beds: dict[int, _PartitionBed | None] = {}
    for local_index in local_indices:
        if "time" in dimensions:
            if local_index >= variable.shape[dimensions.index("time")]:
                beds[local_index] = None
                continue
            indexer = tuple(
                local_index if dimension == "time" else slice(None)
                for dimension in dimensions
            )
        else:
            indexer = tuple(slice(None) for _ in dimensions)
        raw_values = np.ma.asarray(variable[indexer])
        values = np.asarray(raw_values.data, dtype=np.float64)
        values[np.ma.getmaskarray(raw_values)] = np.nan
        beds[local_index] = (keys, values[local_faces], has_global_ids)
    return beds


def _time_axis_dataset(
    cache: _TimeAxisCache,
    fingerprint: str,
    inspected_at_utc: float,
) -> _XarrayDataset:
    times = np.asarray(
        [_seconds_since_epoch(record.time) for record in cache.records],
        dtype=np.float64,
    )
    morph_times = np.asarray(
        [
            _seconds_since_epoch(record.morph_time)
            if record.morph_time is not None
            else np.nan
            for record in cache.records
        ],
        dtype=np.float64,
    )
    subruns = np.asarray([record.subrun for record in cache.records], dtype=np.int32)
    local_indices = np.asarray(
        [record.local_index for record in cache.records],
        dtype=np.int32,
    )
    corrupt = np.zeros(
        (len(cache.records), cache.partition_count),
        dtype=np.int8,
    )
    for time_index, record in enumerate(cache.records):
        for partition in record.corrupt_partitions:
            corrupt[time_index, partition] = 1

    dataset = xr.Dataset(
        data_vars={
            "subrun": (("time",), subruns),
            "local_index": (("time",), local_indices),
            "morph_time": (("time",), morph_times),
            "corrupt_partition": (("time", "partition"), corrupt),
        },
        coords={
            "time": (("time",), times),
            "partition": np.arange(cache.partition_count, dtype=np.int32),
        },
        attrs={
            "source_utc_offset": cache.source_utc_offset,
            "morphology_available": int(cache.morphology_available),
            "d3dplot_fingerprint": fingerprint,
            "d3dplot_inspected_utc": inspected_at_utc,
            "d3dplot_parameters": '{"kind": "time_axis"}',
            "d3dplot_version": __version__,
            "d3dplot_cache_schema": _CACHE_SCHEMA_VERSION,
        },
    )
    time_attributes = {
        "standard_name": "time",
        "units": "seconds since 1970-01-01 00:00:00",
        "calendar": "proleptic_gregorian",
        "source_utc_offset": cache.source_utc_offset,
    }
    dataset["time"].attrs.update(time_attributes)
    dataset["morph_time"].attrs.update(
        {
            "standard_name": "time",
            "units": time_attributes["units"],
            "calendar": time_attributes["calendar"],
            "source_utc_offset": cache.source_utc_offset,
        }
    )
    dataset["corrupt_partition"].attrs["flag_values"] = np.asarray(
        [0, 1],
        dtype=np.int8,
    )
    dataset["corrupt_partition"].attrs["flag_meanings"] = "usable corrupt"
    return dataset


def _seconds_since_epoch(value: datetime) -> float:
    delta = value.astimezone(UTC) - datetime(1970, 1, 1, tzinfo=UTC)
    return delta.total_seconds()


def _timezone_hours(zone: timezone) -> float:
    offset = zone.utcoffset(None)
    if offset is None:
        raise ValueError("A fixed timezone offset is required.")
    return offset.total_seconds() / 3600


def _read_integer_variable(
    dataset: _NetCDFDataset,
    name: str,
) -> _IntegerArray | None:
    variable = dataset.variables.get(name)
    if variable is None:
        return None
    raw = np.ma.asarray(variable[...])
    if not np.issubdtype(raw.dtype, np.integer):
        raise ValueError(f"topology variable {name!r} must contain integers")
    values = np.asarray(raw.data, dtype=np.int64)
    mask = np.asarray(np.ma.getmaskarray(raw), dtype=np.bool_)
    return _IntegerArray(values=values, mask=mask)


def _read_numeric_series(
    dataset: _NetCDFDataset,
    name: str,
) -> _NumericSeries | None:
    variable = dataset.variables.get(name)
    if variable is None:
        return None
    raw = np.ma.asarray(variable[...])
    if not np.issubdtype(raw.dtype, np.number):
        raise ValueError(f"time variable {name!r} must contain numeric values")
    if raw.ndim != 1:
        raise ValueError(f"time variable {name!r} must be one-dimensional")
    values = np.asarray(raw.data, dtype=np.float64)
    mask = np.asarray(np.ma.getmaskarray(raw), dtype=np.bool_)
    return _NumericSeries(
        values=values,
        mask=mask,
        units=_attribute_text(variable, "units"),
        calendar=_attribute_text(variable, "calendar"),
    )


def _topology_signature(
    n_faces: int,
    n_edges: int,
    domain: _IntegerArray | None,
    globalnr: _IntegerArray | None,
    face_nodes: _IntegerArray,
    edge_nodes: _IntegerArray,
) -> str:
    digest = blake2b(digest_size=32)
    digest.update(b"mesh2d_nFaces\0")
    digest.update(int(n_faces).to_bytes(8, byteorder="little", signed=False))
    digest.update(b"mesh2d_nEdges\0")
    digest.update(int(n_edges).to_bytes(8, byteorder="little", signed=False))
    _hash_integer_array(digest, _FACE_DOMAIN, domain)
    _hash_integer_array(digest, _FACE_GLOBALNR, globalnr)
    _hash_integer_array(digest, _FACE_NODES, face_nodes)
    _hash_integer_array(digest, _EDGE_NODES, edge_nodes)
    return digest.hexdigest()


def _hash_integer_array(
    digest: _HashDigest,
    name: str,
    array: _IntegerArray | None,
) -> None:
    digest.update(name.encode("utf-8") + b"\0")
    if array is None:
        digest.update(b"missing\0")
        return
    digest.update(b"present\0")
    shape = np.asarray(array.values.shape, dtype="<u8")
    digest.update(shape.tobytes())
    digest.update(np.ascontiguousarray(array.values, dtype="<i8").tobytes())
    digest.update(np.ascontiguousarray(array.mask, dtype=np.uint8).tobytes())


def _build_merge_plan(
    subrun: SubRun,
    metadata: _SubRunInspection,
    grid_file: str,
    ugrid: _UgridDataset,
    crs: str | None,
    fingerprint: str,
    grid_path: Path,
    *,
    log: Callable[[str], None] | None = None,
) -> tuple[_MergePlan, _XarrayDataset]:
    progress: Callable[[str], None] = log or (lambda _message: None)
    grid = ugrid.grid
    merged_dataset = ugrid.obj
    n_faces = int(grid.n_face)
    if n_faces <= 0:
        raise _failure(
            "V-OUT-020",
            grid_path,
            "The merged grid has no faces.",
            "Restore a valid two-dimensional UGRID mesh in the map files.",
        )

    local_faces: list[_Array] = []
    local_global_numbers: list[_Array] = []
    local_centres: list[_Array] = []
    local_edges: list[_Array] = []
    edge_global_positions: list[_Array] = []
    edge_orientations: list[_Array] = []
    for partition, path in enumerate(subrun.map_files):
        progress(
            f"Mapping partition {partition + 1} of {len(subrun.map_files)} "
            f"in sub-run {subrun.index}: faces and edges."
        )
        try:
            with (
                _NETCDF4_READ_LOCK,
                _netcdf4_module().Dataset(
                    path,
                    mode="r",
                ) as dataset,
            ):
                face_dimension = dataset.dimensions.get("mesh2d_nFaces")
                if face_dimension is None:
                    raise ValueError("required dimension 'mesh2d_nFaces' is missing")
                local_n_faces = len(face_dimension)
                domain = _read_integer_variable(dataset, _FACE_DOMAIN)
                if subrun.partitioned:
                    if domain is None or domain.values.shape != (local_n_faces,):
                        raise _failure(
                            "V-OUT-022",
                            path,
                            f"Could not read valid ownership from {_FACE_DOMAIN!r}.",
                            "Restore valid domain numbers for every partition face.",
                        )
                    owned = np.flatnonzero(domain.values == partition).astype(
                        np.int64,
                        copy=False,
                    )
                else:
                    owned = np.arange(local_n_faces, dtype=np.int64)
                local_faces.append(owned)

                if metadata.has_globalnr:
                    globalnr = _read_integer_variable(dataset, _FACE_GLOBALNR)
                    if globalnr is None or globalnr.values.shape != (local_n_faces,):
                        raise _failure(
                            "V-OUT-022",
                            path,
                            f"Could not read valid values from {_FACE_GLOBALNR!r}.",
                            "Restore global face numbers for every partition face.",
                        )
                    local_global_numbers.append(globalnr.values[owned])

                if not metadata.has_globalnr:
                    local_centres.append(
                        _read_face_centres(
                            dataset,
                            local_n_faces,
                            owned,
                            path,
                        )
                    )

                edge_owned, edge_positions, edge_signs = _partition_edge_mapping(
                    dataset,
                    partition,
                    subrun.partitioned,
                    grid,
                    path,
                )
                local_edges.append(edge_owned)
                edge_global_positions.append(edge_positions)
                edge_orientations.append(edge_signs)
        except _InspectionFailure:
            raise
        except (
            EOFError,
            IndexError,
            OSError,
            RuntimeError,
            TypeError,
            ValueError,
        ) as error:
            raise _failure(
                _map_read_error_code(error),
                path,
                (
                    "Could not read face or edge identity for merge-plan "
                    f"construction: {error}"
                ),
                "Restore or regenerate this D-Flow FM map output.",
            ) from error

    if metadata.has_globalnr:
        progress("Matching partition faces to the merged grid by global face number.")
        merged_globalnr = _array_as_integer(
            merged_dataset.get(_FACE_GLOBALNR),
            _FACE_GLOBALNR,
            grid_path,
        )
        if merged_globalnr.shape != (n_faces,):
            raise _failure(
                "V-OUT-020",
                grid_path,
                "Merged global face numbers do not match the merged face dimension.",
                "Restore consistent global numbering in every map partition.",
            )
        expected_numbers = np.arange(1, n_faces + 1, dtype=np.int64)
        if not np.array_equal(np.sort(merged_globalnr), expected_numbers):
            raise _failure(
                "V-OUT-020",
                grid_path,
                (
                    "Merged global face numbers are not unique and complete "
                    "from 1 through n_faces."
                ),
                "Restore consistent global numbering in every map partition.",
            )
        position_by_number = np.full(n_faces + 1, -1, dtype=np.int64)
        position_by_number[merged_globalnr] = np.arange(n_faces, dtype=np.int64)
        global_positions = [
            position_by_number[numbers] for numbers in local_global_numbers
        ]
        matching = "globalnr"
    else:
        progress(
            "Matching partition faces to the merged grid by face centre within 1 mm."
        )
        merged_centres = _merged_face_centres(
            merged_dataset,
            n_faces,
            grid_path,
        )
        spatial = cast(_ScipySpatialModule, import_module("scipy.spatial"))
        tree = spatial.cKDTree(merged_centres)
        global_positions = []
        for path, centres in zip(subrun.map_files, local_centres, strict=True):
            distances, candidates = tree.query(
                centres,
                k=2,
                distance_upper_bound=_COORDINATE_TOLERANCE_M,
                workers=1,
            )
            distances = np.asarray(distances, dtype=np.float64)
            candidates = np.asarray(candidates, dtype=np.int64)
            if distances.ndim == 1:
                distances = distances.reshape((-1, 2))
                candidates = candidates.reshape((-1, 2))
            missing = distances[:, 0] > _COORDINATE_TOLERANCE_M
            ambiguous = distances[:, 1] <= _COORDINATE_TOLERANCE_M
            if missing.any() or ambiguous.any():
                raise _failure(
                    "V-OUT-020",
                    path,
                    (
                        "Coordinate-based face matching is not one-to-one "
                        f"({int(missing.sum())} missing, "
                        f"{int(ambiguous.sum())} ambiguous)."
                    ),
                    "Restore unique face centres within 1 mm of the merged grid.",
                )
            global_positions.append(candidates[:, 0])
        matching = "coordinates"

    progress("Checking that faces and edges are covered exactly once.")
    partition_n_owned = np.asarray(
        [faces.size for faces in local_faces],
        dtype=np.int64,
    )
    partition_offset = np.zeros(len(local_faces), dtype=np.int64)
    if len(local_faces) > 1:
        partition_offset[1:] = np.cumsum(partition_n_owned[:-1])
    owned_local = (
        np.concatenate(local_faces).astype(np.int64, copy=False)
        if local_faces
        else np.empty(0, dtype=np.int64)
    )
    global_pos = (
        np.concatenate(global_positions).astype(np.int64, copy=False)
        if global_positions
        else np.empty(0, dtype=np.int64)
    )
    if (
        owned_local.size != n_faces
        or global_pos.size != n_faces
        or np.any(global_pos < 0)
        or np.any(global_pos >= n_faces)
    ):
        raise _failure(
            "V-OUT-020",
            grid_path,
            "Owned partition faces do not have a valid one-to-one merged-grid mapping.",
            "Restore consistent face ownership and global numbering or coordinates.",
        )
    coverage = np.bincount(global_pos, minlength=n_faces)
    if coverage.size != n_faces or not np.all(coverage == 1):
        missing = int(np.count_nonzero(coverage == 0))
        duplicated = int(np.count_nonzero(coverage > 1))
        raise _failure(
            "V-OUT-020",
            grid_path,
            (
                "Merge plan does not cover every merged face exactly once "
                f"({missing} missing, {duplicated} duplicated)."
            ),
            "Restore consistent partition ownership and face identity.",
        )

    edge_partition_n_owned = np.asarray(
        [edges.size for edges in local_edges],
        dtype=np.int64,
    )
    edge_partition_offset = np.zeros(len(local_edges), dtype=np.int64)
    if len(local_edges) > 1:
        edge_partition_offset[1:] = np.cumsum(edge_partition_n_owned[:-1])
    edge_owned_local = np.concatenate(local_edges).astype(np.int64, copy=False)
    edge_global_pos = np.concatenate(edge_global_positions).astype(
        np.int64,
        copy=False,
    )
    edge_orientation = np.concatenate(edge_orientations).astype(
        np.int8,
        copy=False,
    )
    n_edges = int(grid.n_edge)
    if (
        edge_owned_local.size != n_edges
        or edge_global_pos.size != n_edges
        or edge_orientation.size != n_edges
        or np.any(edge_global_pos < 0)
        or np.any(edge_global_pos >= n_edges)
        or np.any((edge_orientation != 1) & (edge_orientation != -1))
    ):
        raise _failure(
            "V-OUT-020",
            grid_path,
            "Owned partition edges do not have a valid one-to-one merged-grid mapping.",
            "Restore valid edge ownership and endpoint coordinates.",
        )
    edge_coverage = np.bincount(edge_global_pos, minlength=n_edges)
    if edge_coverage.size != n_edges or not np.all(edge_coverage == 1):
        missing = int(np.count_nonzero(edge_coverage == 0))
        duplicated = int(np.count_nonzero(edge_coverage > 1))
        raise _failure(
            "V-OUT-020",
            grid_path,
            (
                "Edge merge plan does not cover every merged edge exactly once "
                f"({missing} missing, {duplicated} duplicated)."
            ),
            "Restore complete edge connectivity and deterministic ownership.",
        )

    progress("Building the merged grid dataset.")
    grid_dataset = _grid_dataset(ugrid, crs, fingerprint, grid_file)
    plan = _MergePlan(
        matching=matching,
        grid_file=grid_file,
        n_faces=n_faces,
        n_edges=n_edges,
        partition_offset=partition_offset,
        partition_n_owned=partition_n_owned,
        owned_local=owned_local,
        global_pos=global_pos,
        edge_partition_offset=edge_partition_offset,
        edge_partition_n_owned=edge_partition_n_owned,
        edge_owned_local=edge_owned_local,
        edge_global_pos=edge_global_pos,
        edge_orientation=edge_orientation,
    )
    return plan, grid_dataset


def _partition_edge_mapping(
    dataset: _NetCDFDataset,
    partition: int,
    partitioned: bool,
    grid: _Grid,
    location: Path,
) -> tuple[_Array, _Array, _Array]:
    edge_dimension = dataset.dimensions.get("mesh2d_nEdges")
    face_dimension = dataset.dimensions.get("mesh2d_nFaces")
    node_dimension = dataset.dimensions.get("mesh2d_nNodes")
    if edge_dimension is None or face_dimension is None or node_dimension is None:
        raise _failure(
            "V-OUT-002",
            location,
            "Mesh edge, face, or node dimension is missing.",
            "Restore complete UGRID dimensions in the map file.",
        )

    n_edges = len(edge_dimension)
    n_faces = len(face_dimension)
    n_nodes = len(node_dimension)
    edge_nodes = _read_connectivity(
        dataset,
        _EDGE_NODES,
        (n_edges, 2),
        location,
    )
    face_nodes = _read_connectivity(
        dataset,
        _FACE_NODES,
        (n_faces, None),
        location,
    )
    if (
        np.any(edge_nodes < 0)
        or np.any(edge_nodes >= n_nodes)
        or np.any(face_nodes[face_nodes >= 0] >= n_nodes)
    ):
        raise _failure(
            "V-OUT-002",
            location,
            "Face or edge connectivity references an invalid local node.",
            "Restore valid UGRID node indices in the map file.",
        )
    local_node_coordinates = _read_node_coordinates(dataset, n_nodes, location)
    global_node_coordinates = np.asarray(grid.node_coordinates, dtype=np.float64)
    global_edge_nodes = np.asarray(grid.edge_node_connectivity, dtype=np.int64)
    if (
        global_node_coordinates.ndim != 2
        or global_node_coordinates.shape[1] != 2
        or not np.isfinite(global_node_coordinates).all()
        or global_edge_nodes.shape != (int(grid.n_edge), 2)
        or np.any(global_edge_nodes < 0)
        or np.any(global_edge_nodes >= global_node_coordinates.shape[0])
    ):
        raise _failure(
            "V-OUT-020",
            location,
            "Merged-grid node or edge topology is invalid.",
            "Restore a valid two-dimensional UGRID mesh.",
        )

    spatial = cast(_ScipySpatialModule, import_module("scipy.spatial"))
    node_tree = spatial.cKDTree(global_node_coordinates)
    distances, node_candidates = node_tree.query(
        local_node_coordinates,
        k=2,
        distance_upper_bound=_COORDINATE_TOLERANCE_M,
        workers=1,
    )
    distances = np.asarray(distances, dtype=np.float64)
    node_candidates = np.asarray(node_candidates, dtype=np.int64)
    if distances.ndim != 2 or distances.shape[1] != 2:
        raise _failure(
            "V-OUT-020",
            location,
            "Could not match local mesh nodes to the merged grid.",
            "Restore unique node coordinates within 1 mm of the merged grid.",
        )
    missing_nodes = distances[:, 0] > _COORDINATE_TOLERANCE_M
    ambiguous_nodes = distances[:, 1] <= _COORDINATE_TOLERANCE_M
    duplicate_nodes = np.unique(node_candidates[:, 0]).size != node_candidates.shape[0]
    if missing_nodes.any() or ambiguous_nodes.any() or duplicate_nodes:
        raise _failure(
            "V-OUT-020",
            location,
            (
                "Coordinate-based node matching is not one-to-one "
                f"({int(missing_nodes.sum())} missing, "
                f"{int(ambiguous_nodes.sum())} ambiguous, "
                f"{int(duplicate_nodes)} duplicate mappings)."
            ),
            "Restore unique partition node coordinates within 1 mm of the merged grid.",
        )
    global_node_for_local = node_candidates[:, 0]

    global_edge_for_nodes: dict[tuple[int, int], int] = {}
    for edge_index, endpoints in enumerate(global_edge_nodes):
        key = _edge_key(int(endpoints[0]), int(endpoints[1]))
        if key[0] == key[1] or key in global_edge_for_nodes:
            raise _failure(
                "V-OUT-020",
                location,
                "Merged-grid edge endpoint pairs are not unique.",
                "Restore valid edge-node connectivity in the merged grid.",
            )
        global_edge_for_nodes[key] = edge_index

    local_edge_for_nodes: dict[tuple[int, int], int] = {}
    for edge_index, endpoints in enumerate(edge_nodes):
        key = _edge_key(int(endpoints[0]), int(endpoints[1]))
        if key[0] == key[1] or key in local_edge_for_nodes:
            raise _failure(
                "V-OUT-020",
                location,
                "Partition edge endpoint pairs are not unique.",
                "Restore valid edge-node connectivity in the map file.",
            )
        local_edge_for_nodes[key] = edge_index

    adjacent_faces: list[list[int]] = [[] for _ in range(n_edges)]
    for face_index, nodes in enumerate(face_nodes):
        valid_nodes = nodes[nodes >= 0]
        if valid_nodes.size < 3:
            raise _failure(
                "V-OUT-020",
                location,
                f"Face {face_index} has fewer than three valid nodes.",
                "Restore valid face-node connectivity in the map file.",
            )
        for slot in range(valid_nodes.size):
            key = _edge_key(
                int(valid_nodes[slot]),
                int(valid_nodes[(slot + 1) % valid_nodes.size]),
            )
            local_edge_index = local_edge_for_nodes.get(key)
            if local_edge_index is None:
                raise _failure(
                    "V-OUT-020",
                    location,
                    f"Face {face_index} references an unknown mesh edge.",
                    "Restore consistent face-node and edge-node connectivity.",
                )
            adjacent_faces[local_edge_index].append(face_index)

    for edge_index, faces in enumerate(adjacent_faces):
        if len(faces) not in {1, 2}:
            raise _failure(
                "V-OUT-020",
                location,
                (
                    f"Edge {edge_index} is adjacent to {len(faces)} faces; "
                    "expected one or two."
                ),
                "Restore valid two-dimensional mesh connectivity.",
            )

    if partitioned:
        domain = _read_integer_variable(dataset, _FACE_DOMAIN)
        if domain is None or domain.values.shape != (n_faces,) or domain.mask.any():
            raise _failure(
                "V-OUT-022",
                location,
                "Valid face-domain ownership is required to select owned edges.",
                "Restore domain numbers for every partition face.",
            )
        edge_owner = np.asarray(
            [
                min(int(domain.values[face]) for face in faces)
                for faces in adjacent_faces
            ],
            dtype=np.int64,
        )
        owned_local = np.flatnonzero(edge_owner == partition).astype(
            np.int64,
            copy=False,
        )
    else:
        owned_local = np.arange(n_edges, dtype=np.int64)

    if owned_local.size == 0:
        raise _failure(
            "V-OUT-020",
            location,
            f"Partition {partition} owns no mesh edges.",
            "Restore complete edge ownership across the partitioned grid.",
        )

    global_positions = np.empty(owned_local.size, dtype=np.int64)
    orientation = np.empty(owned_local.size, dtype=np.int8)
    for position, local_index in enumerate(owned_local):
        local_endpoints = global_node_for_local[edge_nodes[local_index]]
        key = _edge_key(int(local_endpoints[0]), int(local_endpoints[1]))
        global_index = global_edge_for_nodes.get(key)
        if global_index is None:
            raise _failure(
                "V-OUT-020",
                location,
                f"Partition edge {int(local_index)} is absent from the merged grid.",
                "Restore complete edge connectivity in every partition.",
            )
        global_positions[position] = global_index
        global_endpoints = global_edge_nodes[global_index]
        orientation[position] = (
            1 if np.array_equal(local_endpoints, global_endpoints) else -1
        )

    return owned_local, global_positions, orientation


def _edge_key(first: int, second: int) -> tuple[int, int]:
    return (first, second) if first < second else (second, first)


def _read_connectivity(
    dataset: _NetCDFDataset,
    name: str,
    expected_shape: tuple[int, int | None],
    location: Path,
) -> _Array:
    variable = dataset.variables.get(name)
    if variable is None:
        raise _failure(
            "V-OUT-002",
            location,
            f"Required topology variable {name!r} is missing.",
            "Restore complete edge and face connectivity in the map file.",
        )
    raw = np.ma.asarray(variable[...])
    if not np.issubdtype(raw.dtype, np.integer):
        raise _failure(
            "V-OUT-002",
            location,
            f"Topology variable {name!r} must contain integers.",
            "Restore valid UGRID connectivity arrays.",
        )
    if (
        raw.ndim != 2
        or raw.shape[0] != expected_shape[0]
        or (expected_shape[1] is not None and raw.shape[1] != expected_shape[1])
    ):
        raise _failure(
            "V-OUT-002",
            location,
            f"Topology variable {name!r} has an invalid shape.",
            "Restore valid UGRID connectivity arrays.",
        )
    start_index_text = _attribute_text(variable, "start_index")
    try:
        start_index = 0 if start_index_text is None else int(start_index_text)
    except ValueError as error:
        raise _failure(
            "V-OUT-002",
            location,
            f"Topology variable {name!r} has an invalid start_index.",
            "Restore valid UGRID connectivity metadata.",
        ) from error
    values = np.asarray(raw.data, dtype=np.int64) - start_index
    mask = np.asarray(np.ma.getmaskarray(raw), dtype=np.bool_)
    values[mask] = -1
    if np.any(values[~mask] < 0):
        raise _failure(
            "V-OUT-002",
            location,
            f"Topology variable {name!r} contains invalid node indices.",
            "Restore valid UGRID connectivity arrays.",
        )
    return values


def _read_node_coordinates(
    dataset: _NetCDFDataset,
    n_nodes: int,
    location: Path,
) -> _Array:
    coordinates: list[_Array] = []
    for name in ("mesh2d_node_x", "mesh2d_node_y"):
        variable = dataset.variables.get(name)
        if variable is None:
            raise _failure(
                "V-OUT-002",
                location,
                f"Required node-coordinate variable {name!r} is missing.",
                "Restore node coordinates in the map file.",
            )
        raw = np.ma.asarray(variable[...])
        values = np.asarray(raw.data, dtype=np.float64)
        if (
            raw.ndim != 1
            or values.size != n_nodes
            or np.ma.getmaskarray(raw).any()
            or not np.isfinite(values).all()
        ):
            raise _failure(
                "V-OUT-002",
                location,
                f"Node-coordinate variable {name!r} has invalid values.",
                "Restore finite coordinates for every mesh node.",
            )
        coordinates.append(values)
    return np.column_stack(coordinates)


def _read_face_centres(
    dataset: _NetCDFDataset,
    n_faces: int,
    owned: _Array,
    path: Path,
) -> _Array:
    x_variable = dataset.variables.get("mesh2d_face_x")
    y_variable = dataset.variables.get("mesh2d_face_y")
    if x_variable is None or y_variable is None:
        raise _failure(
            "V-OUT-020",
            path,
            "Coordinate-based matching requires mesh2d_face_x and mesh2d_face_y.",
            "Restore valid face-centre coordinates in every map file.",
        )
    centres = _combine_face_centres(
        x_variable[...],
        y_variable[...],
        n_faces,
        path,
    )
    return centres[owned]


def _merged_face_centres(
    dataset: _XarrayDataset,
    n_faces: int,
    path: Path,
) -> _Array:
    x_variable = dataset.get("mesh2d_face_x")
    y_variable = dataset.get("mesh2d_face_y")
    if x_variable is None or y_variable is None:
        raise _failure(
            "V-OUT-020",
            path,
            "Merged face-centre coordinates are missing.",
            "Restore valid face-centre coordinates in the merged grid.",
        )
    return _combine_face_centres(
        x_variable.values,
        y_variable.values,
        n_faces,
        path,
    )


def _combine_face_centres(
    x_values: object,
    y_values: object,
    n_faces: int,
    path: Path,
) -> _Array:
    x_raw = np.ma.asarray(x_values)
    y_raw = np.ma.asarray(y_values)
    if (
        x_raw.shape != (n_faces,)
        or y_raw.shape != (n_faces,)
        or np.ma.getmaskarray(x_raw).any()
        or np.ma.getmaskarray(y_raw).any()
    ):
        raise _failure(
            "V-OUT-020",
            path,
            "Coordinate-based matching found masked or invalid face centres.",
            "Restore finite face-centre coordinates for every face.",
        )
    centres = np.column_stack(
        (
            np.asarray(x_raw.data, dtype=np.float64),
            np.asarray(y_raw.data, dtype=np.float64),
        )
    )
    if not np.isfinite(centres).all():
        raise _failure(
            "V-OUT-020",
            path,
            "Coordinate-based matching found non-finite face centres.",
            "Restore finite face-centre coordinates for every face.",
        )
    return centres


def _grid_dataset(
    ugrid: _UgridDataset,
    crs: str | None,
    fingerprint: str,
    grid_file: str,
) -> _XarrayDataset:
    grid = ugrid.grid
    current_crs = grid.crs
    if crs is not None and _is_epsg_zero(current_crs):
        grid.set_crs(crs=crs, allow_override=True)
    effective_crs = (
        crs
        if crs is not None and _is_epsg_zero(current_crs)
        else _crs_label(current_crs)
    )
    result = grid.to_dataset()

    for name in ("mesh2d_flowelem_ba", "mesh2d_face_x", "mesh2d_face_y"):
        variable = ugrid.obj.get(name)
        if variable is None:
            if name == "mesh2d_flowelem_ba":
                raise _failure(
                    "V-OUT-002",
                    grid_file,
                    f"Required face-area variable {name!r} is missing.",
                    "Restore face areas in the map files.",
                )
            centres = np.asarray(grid.face_coordinates, dtype=np.float64)
            coordinate_index = 0 if name.endswith("_x") else 1
            result[name] = xr.DataArray(
                centres[:, coordinate_index],
                dims=(grid.face_dimension,),
            )
        else:
            result[name] = variable.copy(deep=True)

    face_nodes = np.asarray(grid.face_node_connectivity, dtype=np.int64)
    face_edges = np.asarray(grid.face_edge_connectivity, dtype=np.int64)
    edge_nodes = np.asarray(grid.edge_node_connectivity, dtype=np.int64)
    if face_nodes.shape != face_edges.shape:
        raise _failure(
            "V-OUT-020",
            grid_file,
            "Face-node and face-edge connectivity have different shapes.",
            "Restore a valid UGRID topology in the map files.",
        )
    face_edge_sign = _face_edge_sign(face_nodes, face_edges, edge_nodes, grid_file)
    max_edges_dimension = "max_edges"
    result["face_edges"] = xr.DataArray(
        face_edges.astype(np.int32, copy=False),
        dims=(grid.face_dimension, max_edges_dimension),
    )
    result["face_edge_sign"] = xr.DataArray(
        face_edge_sign,
        dims=(grid.face_dimension, max_edges_dimension),
    )
    result["edge_length"] = xr.DataArray(
        np.asarray(grid.edge_length, dtype=np.float64),
        dims=(grid.edge_dimension,),
        attrs={"units": "m"},
    )
    result.attrs.update(
        {
            "crs": effective_crs,
            "d3dplot_fingerprint": fingerprint,
            "d3dplot_parameters": f'{{"grid_file": "{grid_file}"}}',
            "d3dplot_version": __version__,
            "d3dplot_cache_schema": _CACHE_SCHEMA_VERSION,
        }
    )
    return result


def _face_edge_sign(
    face_nodes: _Array,
    face_edges: _Array,
    edge_nodes: _Array,
    location: str | Path,
) -> _Array:
    signs = np.zeros(face_edges.shape, dtype=np.int8)
    for face_index, nodes in enumerate(face_nodes):
        valid_slots = np.flatnonzero(nodes >= 0)
        n_nodes = valid_slots.size
        if n_nodes < 3:
            raise _failure(
                "V-OUT-020",
                location,
                f"Face {face_index} has fewer than three valid nodes.",
                "Restore a valid UGRID face-node connectivity array.",
            )
        for slot in range(n_nodes):
            edge_slot = int(valid_slots[slot])
            edge_index = int(face_edges[face_index, edge_slot])
            if edge_index < 0 or edge_index >= edge_nodes.shape[0]:
                raise _failure(
                    "V-OUT-020",
                    location,
                    f"Face {face_index} has an invalid edge index.",
                    "Restore a valid UGRID face-edge connectivity array.",
                )
            start_node = int(nodes[valid_slots[slot]])
            end_node = int(nodes[valid_slots[(slot + 1) % n_nodes]])
            edge_start, edge_end = (int(value) for value in edge_nodes[edge_index])
            if (edge_start, edge_end) == (start_node, end_node):
                signs[face_index, edge_slot] = 1
            elif (edge_start, edge_end) == (end_node, start_node):
                signs[face_index, edge_slot] = -1
            else:
                raise _failure(
                    "V-OUT-020",
                    location,
                    (
                        f"Face {face_index} edge {edge_index} does not agree "
                        "with its face-node connectivity."
                    ),
                    "Restore a valid UGRID edge orientation.",
                )
    return signs


def _merge_plan_dataset(
    simulation: Simulation,
    reference_metadata: _SubRunInspection,
    plan: _MergePlan,
    reference_subrun: int,
    fingerprint: str,
) -> _XarrayDataset:
    n_partitions = simulation.subruns[0].partition_count
    reference_signatures = tuple(reference_metadata.signatures)
    if len(reference_signatures) != n_partitions:
        raise _failure(
            "V-OUT-020",
            simulation.root,
            "The reference sub-run has no complete topology signature.",
            "Restore valid topology metadata in the first sub-run.",
        )
    signatures = np.asarray(reference_signatures, dtype=str)

    dataset = xr.Dataset(
        data_vars={
            "partition_offset": (("partition",), plan.partition_offset),
            "partition_n_owned": (("partition",), plan.partition_n_owned),
            "owned_local": (("owned_face",), plan.owned_local),
            "global_pos": (("owned_face",), plan.global_pos),
            "edge_partition_offset": (
                ("partition",),
                plan.edge_partition_offset,
            ),
            "edge_partition_n_owned": (
                ("partition",),
                plan.edge_partition_n_owned,
            ),
            "edge_owned_local": (("owned_edge",), plan.edge_owned_local),
            "edge_global_pos": (("owned_edge",), plan.edge_global_pos),
            "edge_orientation": (("owned_edge",), plan.edge_orientation),
            "signature": (("partition",), signatures),
        },
        coords={
            "partition": np.arange(n_partitions, dtype=np.int32),
            "owned_face": np.arange(plan.n_faces, dtype=np.int64),
            "owned_edge": np.arange(plan.n_edges, dtype=np.int64),
        },
        attrs={
            "n_faces": plan.n_faces,
            "n_edges": plan.n_edges,
            "reference_subrun": reference_subrun,
            "matching": plan.matching,
            "grid_file": plan.grid_file,
            "topology_strategy": "first_subrun",
            "d3dplot_fingerprint": fingerprint,
            "d3dplot_parameters": '{"kind": "merge_plan"}',
            "d3dplot_version": __version__,
            "d3dplot_cache_schema": _CACHE_SCHEMA_VERSION,
        },
    )
    return dataset


def _cache_is_current(
    cache_paths: Sequence[Path],
    fingerprint: str,
    guard: OutputWriteGuard,
) -> tuple[bool, str | None]:
    existing = tuple(path.exists() for path in cache_paths)
    if not any(existing):
        return False, None
    if not all(existing):
        return False, "one or more cache files are missing"

    for path in cache_paths:
        target = guard.validate_target(path)
        try:
            with (
                _NETCDF4_READ_LOCK,
                _netcdf4_module().Dataset(
                    target,
                    mode="r",
                ) as dataset,
            ):
                cached_fingerprint = _attribute_text(dataset, "d3dplot_fingerprint")
                schema = dataset.getncattr("d3dplot_cache_schema")
        except (
            EOFError,
            IndexError,
            OSError,
            RuntimeError,
            TypeError,
            ValueError,
        ) as error:
            return False, f"{path.name} could not be read ({error})"
        if not isinstance(schema, Integral):
            return False, f"{path.name} has an invalid cache-schema attribute"
        cache_schema = int(schema)
        if cached_fingerprint != fingerprint or cache_schema != _CACHE_SCHEMA_VERSION:
            return False, None
    return True, None


def _time_cache_stale_reason(
    times_path: Path,
    subruns: Sequence[SubRun],
    guard: OutputWriteGuard,
    *,
    time_selections: Sequence[tuple[TimesConfig, Literal["first", "last"]]] | None,
    time_zone: str | None,
    on_corrupt_output: Literal["mask", "error", "skip"],
) -> str | None:
    """Return why the time cache must be rebuilt, or ``None`` when it is current.

    A finished simulation's time cache is current when it was written after the
    last partition ``.dia`` file was written (D127). A running simulation uses
    the rule of ``_running_time_cache_stale_reason`` (D128). Map files are not
    compared.
    """
    try:
        finished_at = finished_output_time(
            map_file for subrun in subruns for map_file in subrun.map_files
        )
    except OSError as error:
        return f"the simulation output could not be checked ({error})"
    if finished_at is None:
        return _running_time_cache_stale_reason(
            times_path,
            time_selections,
            time_zone=time_zone,
            on_corrupt_output=on_corrupt_output,
            guard=guard,
        )
    try:
        with (
            _NETCDF4_READ_LOCK,
            _netcdf4_module().Dataset(
                guard.validate_target(times_path),
                mode="r",
            ) as dataset,
        ):
            inspected_raw = dataset.getncattr("d3dplot_inspected_utc")
    except (
        AttributeError,
        EOFError,
        IndexError,
        OSError,
        OutputWriteError,
        RuntimeError,
        TypeError,
        ValueError,
    ) as error:
        return f"the time cache could not be read ({error})"
    if not isinstance(inspected_raw, Real):
        return "the time cache has no inspection time"
    if float(inspected_raw) <= finished_at.timestamp():
        return "the simulation output was written after the time cache"
    return None


def _running_time_cache_stale_reason(
    times_path: Path,
    time_selections: Sequence[tuple[TimesConfig, Literal["first", "last"]]] | None,
    *,
    time_zone: str | None,
    on_corrupt_output: Literal["mask", "error", "skip"],
    guard: OutputWriteGuard,
) -> str | None:
    """Return why a running simulation's time cache must be rebuilt, or ``None``.

    The cache holds the outputs written up to its build. It is reused only when
    every requested selection resolves from it. All times, the last time, and
    Inf entries need outputs that may have been written since, so they always
    rebuild (D128). Rewriting an existing time record is not considered.
    """
    if not time_selections:
        return "the simulation is not finished and all times are requested"
    for times, _ in time_selections:
        if isinstance(times.at, str) or (
            isinstance(times.at, IndicesSelection) and times.at.include_last
        ):
            return (
                "the simulation is not finished and all or the last time is requested"
            )
    try:
        axis = TimeAxis.from_cache(guard.validate_target(times_path))
    except (OSError, OutputWriteError, ValueError) as error:
        return f"the time cache could not be read ({error})"
    for times, duplicate_policy in time_selections:
        result = axis.select(
            times,
            naive_time_zone=time_zone,
            duplicate_morphological_times=duplicate_policy,
            on_corrupt_output=on_corrupt_output,
        )
        if not result.is_valid or not result.entries:
            return "a requested time is not in the time cache"
        if not all(
            axis.covers(requested_time, times.axis)
            for requested_time in result.requested_times
        ):
            return "a requested time is not in the time cache"
    return None


def _write_netcdf(
    path: Path,
    dataset: _XarrayDataset,
    guard: OutputWriteGuard,
) -> None:
    with atomic_path(path, guard) as temporary:
        dataset.to_netcdf(
            temporary,
            engine="netcdf4",
            format="NETCDF4",
        )


def _open_merged_dataset(subrun: SubRun) -> _UgridDataset:
    module = cast(_DfmToolsModule, import_module("dfm_tools.xugrid_helpers"))
    open_dataset = module.open_partitioned_dataset
    pattern = _partition_glob(subrun)
    with redirect_stdout(StringIO()):
        return open_dataset(
            pattern,
            drop_variables=["time", "morft"],
            decode_times=False,
        )


def _partition_glob(subrun: SubRun) -> str:
    if not subrun.partitioned:
        return str(subrun.map_files[0])
    first_file = subrun.map_files[0]
    match = _PARTITION_NAME.fullmatch(first_file.name)
    if match is None:
        raise ValueError(f"Unexpected partition map-file name: {first_file.name}")
    prefix = match.group(1)
    suffix = match.group(3)
    return str(first_file.parent / f"{prefix}_????{suffix}")


def _array_as_integer(
    variable: _XarrayDataArray | None,
    name: str,
    location: str | Path,
) -> _Array:
    if variable is None:
        raise _failure(
            "V-OUT-020",
            location,
            f"Merged grid is missing {name!r}.",
            "Restore global face numbers in every map partition.",
        )
    raw = np.ma.asarray(variable.values)
    if (
        not np.issubdtype(raw.dtype, np.number)
        or np.ma.getmaskarray(raw).any()
        or not np.isfinite(np.asarray(raw.data, dtype=np.float64)).all()
    ):
        raise _failure(
            "V-OUT-020",
            location,
            f"Merged variable {name!r} contains invalid values.",
            "Restore valid global face numbers in every map partition.",
        )
    values = np.asarray(raw.data, dtype=np.float64)
    if np.any(values != np.floor(values)):
        raise _failure(
            "V-OUT-020",
            location,
            f"Merged variable {name!r} contains non-integer values.",
            "Restore valid global face numbers in every map partition.",
        )
    return values.astype(np.int64)


def _grid_file_name() -> str:
    return "grid.nc"


def _netcdf4_module() -> _NetCDF4Module:
    os.environ.setdefault("HDF5_USE_FILE_LOCKING", "FALSE")
    return cast(_NetCDF4Module, import_module("netCDF4"))


def _attribute_text(
    target: _NetCDFDataset | _NetCDFVariable,
    name: str,
) -> str | None:
    available = {attribute.casefold(): attribute for attribute in target.ncattrs()}
    actual_name = available.get(name.casefold())
    if actual_name is None:
        return None
    value = target.getncattr(actual_name)
    if isinstance(value, bytes):
        return value.decode("utf-8", errors="replace").strip()
    return str(value).strip()


def _is_epsg_zero(crs: object) -> bool:
    code = getattr(crs, "EPSG_code", None)
    if code is not None and str(code).strip().casefold() == "epsg:0":
        return True
    to_epsg = getattr(crs, "to_epsg", None)
    return callable(to_epsg) and to_epsg() == 0


def _crs_label(crs: object) -> str:
    if crs is None:
        return ""
    code = getattr(crs, "EPSG_code", None)
    if code is not None:
        return str(code)
    to_string = getattr(crs, "to_string", None)
    if callable(to_string):
        return str(to_string())
    return str(crs)


def _issue(
    code: str,
    level: Literal["error", "warning"],
    location: str | Path,
    message: str,
    hint: str,
) -> ValidationIssue:
    return ValidationIssue(
        code=code,
        level=level,
        location=str(location),
        message=message,
        hint=hint,
    )


def _map_read_error_code(error: BaseException) -> str:
    return "V-OUT-001" if isinstance(error, FileNotFoundError) else "V-OUT-002"


def _failure(
    code: str,
    location: str | Path,
    message: str,
    hint: str,
) -> _InspectionFailure:
    return _InspectionFailure(
        ValidationIssue(
            code=code,
            level="error",
            location=str(location),
            message=message,
            hint=hint,
        )
    )


def _has_errors(issues: Sequence[ValidationIssue]) -> bool:
    return any(issue.level == "error" for issue in issues)
