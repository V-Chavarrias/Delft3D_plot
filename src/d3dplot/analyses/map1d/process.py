# SPDX-License-Identifier: GPL-3.0-or-later
"""map1d branch-chain geometry and quantity reading."""

from __future__ import annotations

from collections.abc import Callable, Sequence
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta
from pathlib import Path
from typing import Any, TypeVar

import netCDF4
import numpy as np

from d3dplot.river_km.file import read_river_km_points
from d3dplot.simulation.map_reader import MapReadResult
from d3dplot.simulation.time_axis import TimeEntry
from d3dplot.simulation.time_utils import format_hydrodynamic_timestamp
from d3dplot.store import (
    CACHE_SCHEMA_VERSION,
    OutputLayout,
    OutputWriteGuard,
    atomic_path,
    fingerprint_artifact,
    fingerprint_small_input,
)
from d3dplot.store.paths import (
    OutputArea,
    build_output_path,
    build_quantity_output_path,
)
from d3dplot.variables.context import QuantityContext
from d3dplot.variables.engine import QuantityEngine, QuantityTimeSession
from d3dplot.variables.registry import (
    VariableSpec,
    get_variable_spec,
)


class Map1DProcessError(ValueError):
    """A map1d grid or quantity cannot be processed."""


_MAP1D_CACHE_ALGORITHM_VERSION = "3"
_T = TypeVar("_T")


@dataclass(frozen=True, slots=True)
class Map1DChain:
    """Ordered one-dimensional coordinates and source indices for one branch chain."""

    name: str
    branch_ids: tuple[str, ...]
    indices: np.ndarray
    offsets_m: np.ndarray
    x: np.ndarray
    y: np.ndarray
    location: str


@dataclass(frozen=True, slots=True)
class Map1DGrid:
    """Static network and mesh metadata from a D-Flow FM 1D map file."""

    branch_ids: tuple[str, ...]
    branch_lengths_m: np.ndarray
    node_branch: np.ndarray
    node_offset_m: np.ndarray
    node_x: np.ndarray
    node_y: np.ndarray
    edge_branch: np.ndarray
    edge_offset_m: np.ndarray
    edge_x: np.ndarray
    edge_y: np.ndarray

    @classmethod
    def from_map(cls, path: str | Path) -> Map1DGrid:
        """Read static 1D network metadata without loading time-varying fields."""
        try:
            with netCDF4.Dataset(path, mode="r") as dataset:
                required = {
                    "network1d_branch_id",
                    "network1d_edge_length",
                    "mesh1d_node_branch",
                    "mesh1d_node_offset",
                    "mesh1d_node_x",
                    "mesh1d_node_y",
                    "mesh1d_edge_branch",
                    "mesh1d_edge_offset",
                    "mesh1d_edge_x",
                    "mesh1d_edge_y",
                }
                missing = required.difference(dataset.variables)
                if missing:
                    raise Map1DProcessError(
                        "map1d map is missing variable(s): "
                        + ", ".join(sorted(missing))
                    )
                branch_ids = _decode_strings(
                    dataset.variables["network1d_branch_id"][:]
                )
                edge_lengths = np.asarray(
                    dataset.variables["network1d_edge_length"][:],
                    dtype=np.float64,
                )
                node_branch = np.asarray(
                    dataset.variables["mesh1d_node_branch"][:], dtype=np.int64
                )
                node_offset = np.asarray(
                    dataset.variables["mesh1d_node_offset"][:], dtype=np.float64
                )
                node_x = np.asarray(
                    dataset.variables["mesh1d_node_x"][:], dtype=np.float64
                )
                node_y = np.asarray(
                    dataset.variables["mesh1d_node_y"][:], dtype=np.float64
                )
                edge_branch = np.asarray(
                    dataset.variables["mesh1d_edge_branch"][:], dtype=np.int64
                )
                edge_offset = np.asarray(
                    dataset.variables["mesh1d_edge_offset"][:], dtype=np.float64
                )
                edge_x = np.asarray(
                    dataset.variables["mesh1d_edge_x"][:], dtype=np.float64
                )
                edge_y = np.asarray(
                    dataset.variables["mesh1d_edge_y"][:], dtype=np.float64
                )
        except Map1DProcessError:
            raise
        except (OSError, RuntimeError, TypeError, ValueError) as error:
            raise Map1DProcessError(
                f"Could not read map1d map {path}: {error}"
            ) from error

        if not branch_ids or any(not value for value in branch_ids):
            raise Map1DProcessError(
                "map1d map contains an empty network branch identifier."
            )
        if edge_lengths.ndim != 1 or edge_lengths.size != len(branch_ids):
            raise Map1DProcessError(
                "map1d branch lengths do not match branch identifiers."
            )
        _validate_geometry_arrays(
            node_branch,
            node_offset,
            node_x,
            node_y,
            len(branch_ids),
            "node",
        )
        _validate_geometry_arrays(
            edge_branch,
            edge_offset,
            edge_x,
            edge_y,
            len(branch_ids),
            "edge",
        )
        return cls(
            branch_ids=branch_ids,
            branch_lengths_m=edge_lengths,
            node_branch=node_branch,
            node_offset_m=node_offset,
            node_x=node_x,
            node_y=node_y,
            edge_branch=edge_branch,
            edge_offset_m=edge_offset,
            edge_x=edge_x,
            edge_y=edge_y,
        )

    def chain(
        self,
        name: str,
        branches: tuple[str, ...] | list[str],
        *,
        location: str = "node",
    ) -> Map1DChain:
        """Build an ordered chain from network branch identifiers."""
        if location not in {"node", "edge"}:
            raise Map1DProcessError(f"Unsupported map1d location: {location!r}.")
        requested = tuple(branches)
        if not requested or any(not branch.strip() for branch in requested):
            raise Map1DProcessError("map1d branch chains must not be empty.")
        lookup = {
            branch.casefold(): index for index, branch in enumerate(self.branch_ids)
        }
        try:
            branch_indices = tuple(lookup[branch.casefold()] for branch in requested)
        except KeyError as error:
            raise Map1DProcessError(
                f"Unknown map1d network branch {error.args[0]!r}; "
                f"available branches: {', '.join(self.branch_ids)}."
            ) from error

        if location == "node":
            branch_values = self.node_branch
            offsets = self.node_offset_m
            x_values = self.node_x
            y_values = self.node_y
        else:
            branch_values = self.edge_branch
            offsets = self.edge_offset_m
            x_values = self.edge_x
            y_values = self.edge_y

        selected_indices: list[int] = []
        selected_offsets: list[float] = []
        selected_x: list[float] = []
        selected_y: list[float] = []
        cumulative = 0.0
        for branch_index in branch_indices:
            local = np.flatnonzero(branch_values == branch_index)
            local = local[np.argsort(offsets[local], kind="stable")]
            if local.size == 0:
                raise Map1DProcessError(
                    f"map1d branch {self.branch_ids[branch_index]!r} has no "
                    f"{location}s."
                )
            selected_indices.extend(int(value) for value in local)
            selected_offsets.extend(
                float(value) for value in offsets[local] + cumulative
            )
            selected_x.extend(float(value) for value in x_values[local])
            selected_y.extend(float(value) for value in y_values[local])
            cumulative += float(self.branch_lengths_m[branch_index])

        indices = np.asarray(selected_indices, dtype=np.int64)
        offsets_array = np.asarray(selected_offsets, dtype=np.float64)
        keep = np.r_[True, np.diff(offsets_array) > 0]
        return Map1DChain(
            name=name,
            branch_ids=requested,
            indices=indices[keep],
            offsets_m=offsets_array[keep],
            x=np.asarray(selected_x, dtype=np.float64)[keep],
            y=np.asarray(selected_y, dtype=np.float64)[keep],
            location=location,
        )


_NETWORK_DIMENSIONS = ("mesh1d_nNodes", "mesh1d_nEdges")


def _network_axis(name: str, dimensions: tuple[str, ...], ndim: int) -> int:
    """Return the axis that indexes network nodes or edges, after time selection."""
    if ndim == 1:
        return 0
    for axis, dimension in enumerate(dimensions):
        if dimension in _NETWORK_DIMENSIONS:
            return axis
    raise Map1DProcessError(
        f"map1d quantity {name!r} has no network dimension to select chain points."
    )


@dataclass(frozen=True, slots=True)
class Map1DMapSession:
    """Read one selected time from a 1D map while reusing its open dataset."""

    dataset: Any
    time_index: int
    indices: np.ndarray | None = None
    subrun_index: int = 0

    def has_variable(self, spec: VariableSpec) -> bool:
        """Return whether a candidate for the quantity exists in this map."""
        return any(
            candidate in self.dataset.variables for candidate in spec.netcdf_candidates
        )

    def selected_candidate(self, spec: VariableSpec) -> str | None:
        """Return the candidate the reader would choose."""
        return next(
            (name for name in spec.netcdf_candidates if name in self.dataset.variables),
            None,
        )

    def read(
        self,
        spec: VariableSpec,
        *,
        local_index: int,
        corrupt_partitions: Sequence[int] = (),
    ) -> MapReadResult:
        """Read a raw one-dimensional quantity at the selected time."""
        del local_index, corrupt_partitions
        candidate = next(
            (name for name in spec.netcdf_candidates if name in self.dataset.variables),
            None,
        )
        if candidate is None:
            raise Map1DProcessError(
                f"Quantity {spec.name!r} is not available in the map1d map."
            )
        variable = self.dataset.variables[candidate]
        dimensions = tuple(variable.dimensions)
        if "time" in dimensions:
            time_axis = dimensions.index("time")
            index: list[slice | int] = [slice(None)] * len(dimensions)
            index[time_axis] = self.time_index
            values = np.asarray(variable[tuple(index)], dtype=np.float64)
        else:
            values = np.asarray(variable[:], dtype=np.float64)
        if self.indices is not None and values.ndim > 0:
            spatial_dimensions = tuple(name for name in dimensions if name != "time")
            axis = _network_axis(spec.name, spatial_dimensions, values.ndim)
            if np.any(self.indices < 0) or np.any(self.indices >= values.shape[axis]):
                raise Map1DProcessError(
                    f"map1d source indices exceed {spec.name!r} values."
                )
            values = np.take(values, self.indices, axis=axis)
        return MapReadResult(values=values, edge_orientation=None, issues=())


def _read_map1d_series(
    path: str | Path,
    chain: Map1DChain,
    time_indices: tuple[int, ...],
    *,
    context: QuantityContext | None,
    extract: Callable[[QuantityTimeSession], _T],
) -> list[_T]:
    """Evaluate one extraction on the quantity engine for each selected map time."""
    if not time_indices:
        raise Map1DProcessError("map1d quantity reading needs at least one time index.")
    engine = QuantityEngine(load_plugins=False)
    results: list[_T] = []
    with netCDF4.Dataset(path, mode="r") as dataset:
        for time_index in time_indices:
            session = Map1DMapSession(
                dataset,
                time_index=time_index,
                indices=chain.indices,
            )
            entry = TimeEntry(
                time_index=time_index,
                subrun=0,
                local_index=time_index,
                time=datetime(1970, 1, 1, tzinfo=UTC) + timedelta(seconds=time_index),
                morph_time=None,
                corrupt_partitions=(),
            )
            quantity = engine.at_time(session, entry, context or QuantityContext())
            results.append(extract(quantity))
    return results


def read_map1d_quantity_series(
    path: str | Path,
    variable: str,
    chain: Map1DChain,
    time_indices: tuple[int, ...],
    *,
    context: QuantityContext | None = None,
) -> np.ndarray:
    """Read one flat quantity along a chain for selected map-time indices."""
    values = _read_map1d_series(
        path,
        chain,
        time_indices,
        context=context,
        extract=lambda quantity: np.asarray(quantity.get(variable), dtype=np.float64),
    )
    result = np.stack(values, axis=0)
    if result.ndim != 2 or result.shape[1] != chain.indices.size:
        raise Map1DProcessError(
            f"map1d quantity {variable!r} did not return one value per chain point."
        )
    return result


def read_map1d_section_series(
    path: str | Path,
    variable: str,
    chain: Map1DChain,
    time_indices: tuple[int, ...],
    *,
    context: QuantityContext | None = None,
) -> tuple[np.ndarray, np.ndarray]:
    """Read a bed-layer quantity and the bed-layer interfaces along a chain.

    Returns values with shape (times, points, layers) and interfaces with shape
    (times, points, layers + 1), where layer 0 is the top layer.
    """
    pairs = _read_map1d_series(
        path,
        chain,
        time_indices,
        context=context,
        extract=lambda quantity: (
            np.asarray(quantity.get(variable), dtype=np.float64),
            np.asarray(quantity.bed_layer_interfaces(), dtype=np.float64),
        ),
    )
    values = np.stack([pair[0] for pair in pairs], axis=0)
    interfaces = np.stack([pair[1] for pair in pairs], axis=0)
    if values.ndim != 3 or values.shape[1] != chain.indices.size:
        raise Map1DProcessError(
            f"map1d quantity {variable!r} is not a bed-layer quantity along the chain."
        )
    expected = (len(time_indices), chain.indices.size, values.shape[2] + 1)
    if interfaces.shape != expected:
        raise Map1DProcessError(
            f"map1d bed-layer interfaces have shape {interfaces.shape}, "
            f"expected {expected}."
        )
    return values, interfaces


def read_map1d_river_km_coordinates(
    chain: Map1DChain,
    path: str | Path,
    *,
    tolerance_m: float,
) -> np.ndarray:
    """Map chain coordinates to nearest river-km points."""
    points = read_river_km_points(path)
    branch_names = {branch.casefold() for branch in chain.branch_ids}
    filtered = tuple(
        point for point in points if point.branch.casefold() in branch_names
    )
    candidates = filtered or points
    coordinates = np.asarray([(point.x, point.y) for point in candidates])
    chain_coordinates = np.column_stack((chain.x, chain.y))
    distances = np.sqrt(
        np.sum(
            (chain_coordinates[:, np.newaxis, :] - coordinates[np.newaxis, :, :]) ** 2,
            axis=2,
        )
    )
    nearest = np.argmin(distances, axis=1)
    nearest_distances = distances[np.arange(chain_coordinates.shape[0]), nearest]
    if np.any(nearest_distances > tolerance_m):
        maximum = float(np.max(nearest_distances))
        raise Map1DProcessError(
            f"map1d chain {chain.name!r} has coordinates farther than "
            f"{tolerance_m:g} m from the river-km file (maximum {maximum:g} m)."
        )
    return np.asarray([candidates[index].km for index in nearest], dtype=np.float64)


def map1d_input_fingerprint(
    *,
    map_path: Path,
    mdu_path: Path | None,
    sediment_path: Path | None = None,
) -> str:
    """Identify a 1D map and the model inputs used for derived quantities."""
    inputs = []
    for path in (mdu_path, sediment_path):
        if path is not None:
            inputs.append(fingerprint_small_input(path))
    return fingerprint_artifact(
        kind="map1d_input",
        schema_version=CACHE_SCHEMA_VERSION,
        tool_version="d3dplot",
        algorithm_version=_MAP1D_CACHE_ALGORITHM_VERSION,
        parameters={"map_path": map_path.as_posix()},
        inputs=inputs,
    )


def map1d_cache_fingerprint(
    *,
    input_fingerprint: str,
    variable: str,
    chain: Map1DChain,
    time: datetime,
    kind: str = "map1d",
) -> str:
    """Build the identity of one persisted map1d time slice."""
    return fingerprint_artifact(
        kind=kind,
        schema_version=CACHE_SCHEMA_VERSION,
        tool_version="d3dplot",
        algorithm_version=_MAP1D_CACHE_ALGORITHM_VERSION,
        parameters={
            "variable": get_variable_spec(variable).name,
            "quantity_version": get_variable_spec(variable).version,
            "chain": chain.name,
            "branch_ids": list(chain.branch_ids),
            "location": chain.location,
        },
        inputs=[input_fingerprint],
        time=time.isoformat(),
    )


def map1d_cache_path(
    layout: OutputLayout,
    *,
    variable: str,
    chain_name: str,
    time: datetime,
) -> Path:
    """Return one guarded per-time map1d cache path."""
    filename = format_hydrodynamic_timestamp(time)
    return build_quantity_output_path(
        layout,
        OutputArea.CACHE_DATA,
        variable,
        prefix=("map1d",),
        suffix=(chain_name,),
        filename=f"{filename}.nc",
    )


def write_map1d_cache(
    path: Path,
    guard: OutputWriteGuard,
    *,
    values: np.ndarray,
    chain: Map1DChain,
    variable: str,
    time: datetime,
    fingerprint: str,
) -> None:
    """Write one atomic, fingerprinted map1d time slice (geometry is per chain)."""
    data = np.asarray(values, dtype=np.float64)
    if data.ndim != 1 or data.size != chain.indices.size:
        raise Map1DProcessError("map1d cache values must match the chain coordinates.")
    with atomic_path(path, guard) as temporary:
        with netCDF4.Dataset(temporary, mode="w", format="NETCDF4") as dataset:
            dataset.createDimension("point", data.size)
            values_variable = dataset.createVariable("values", "f8", ("point",))
            values_variable[:] = data
            dataset.setncattr("d3dplot_fingerprint", fingerprint)
            dataset.setncattr("variable", variable)
            dataset.setncattr("chain", chain.name)
            dataset.setncattr("time", time.isoformat())
            dataset.setncattr("location", chain.location)


def read_map1d_cache(
    path: Path,
    *,
    expected_fingerprint: str,
    expected_size: int,
) -> np.ndarray:
    """Read and verify one persisted map1d time slice."""
    try:
        with netCDF4.Dataset(path, mode="r") as dataset:
            if dataset.getncattr("d3dplot_fingerprint") != expected_fingerprint:
                raise Map1DProcessError(f"map1d cache fingerprint changed: {path}.")
            values = np.asarray(dataset.variables["values"][:], dtype=np.float64)
    except Map1DProcessError:
        raise
    except (KeyError, OSError, RuntimeError, TypeError, ValueError) as error:
        raise Map1DProcessError(
            f"Could not read map1d cache {path}: {error}"
        ) from error
    if values.shape != (expected_size,):
        raise Map1DProcessError(f"map1d cache has invalid point count: {path}.")
    return values


def map1d_section_cache_path(
    layout: OutputLayout,
    *,
    variable: str,
    chain_name: str,
    time: datetime,
) -> Path:
    """Return one guarded per-time cache path of a layered map1d slice."""
    filename = format_hydrodynamic_timestamp(time)
    return build_quantity_output_path(
        layout,
        OutputArea.CACHE_DATA,
        variable,
        prefix=("map1d-section",),
        suffix=(chain_name,),
        filename=f"{filename}.nc",
    )


def map1d_section_interfaces_cache_path(
    layout: OutputLayout,
    *,
    chain_name: str,
    time: datetime,
) -> Path:
    """Return one guarded per-time cache path of the bed-layer interfaces of a chain.

    The interfaces depend on the bed level and layer thickness only, so every
    layered variable of the chain shares the file.
    """
    filename = format_hydrodynamic_timestamp(time)
    return build_output_path(
        layout,
        OutputArea.CACHE_DATA,
        "map1d-section-interfaces",
        chain_name,
        f"{filename}.nc",
    )


def map1d_section_interfaces_fingerprint(
    *,
    input_fingerprint: str,
    chain: Map1DChain,
    time: datetime,
) -> str:
    """Build the identity of one persisted bed-layer interface slice of a chain."""
    return fingerprint_artifact(
        kind="map1d_section_interfaces",
        schema_version=CACHE_SCHEMA_VERSION,
        tool_version="d3dplot",
        algorithm_version=_MAP1D_CACHE_ALGORITHM_VERSION,
        parameters={
            "chain": chain.name,
            "branch_ids": list(chain.branch_ids),
            "location": chain.location,
        },
        inputs=[input_fingerprint],
        time=time.isoformat(),
    )


def write_map1d_section_cache(
    path: Path,
    guard: OutputWriteGuard,
    *,
    values: np.ndarray,
    chain: Map1DChain,
    variable: str,
    time: datetime,
    fingerprint: str,
) -> None:
    """Write one atomic, fingerprinted layered map1d time slice of values.

    Values have shape (points, layers).
    """
    layer_values = np.asarray(values, dtype=np.float64)
    if layer_values.ndim != 2 or layer_values.shape[0] != chain.indices.size:
        raise Map1DProcessError("map1d section cache values must match the chain.")
    points, layers = layer_values.shape
    with atomic_path(path, guard) as temporary:
        with netCDF4.Dataset(temporary, mode="w", format="NETCDF4") as dataset:
            dataset.createDimension("point", points)
            dataset.createDimension("layer", layers)
            values_variable = dataset.createVariable("values", "f8", ("point", "layer"))
            values_variable[:] = layer_values
            dataset.setncattr("d3dplot_fingerprint", fingerprint)
            dataset.setncattr("variable", variable)
            dataset.setncattr("chain", chain.name)
            dataset.setncattr("time", time.isoformat())
            dataset.setncattr("location", chain.location)


def write_map1d_section_interfaces_cache(
    path: Path,
    guard: OutputWriteGuard,
    *,
    interfaces: np.ndarray,
    chain: Map1DChain,
    time: datetime,
    fingerprint: str,
) -> None:
    """Write one atomic, fingerprinted bed-layer interface slice of a chain.

    Interfaces have shape (points, layers + 1), with layer 0 at the top.
    """
    layer_interfaces = np.asarray(interfaces, dtype=np.float64)
    if layer_interfaces.ndim != 2 or layer_interfaces.shape[0] != chain.indices.size:
        raise Map1DProcessError("map1d section interfaces must match the chain.")
    points, levels = layer_interfaces.shape
    with atomic_path(path, guard) as temporary:
        with netCDF4.Dataset(temporary, mode="w", format="NETCDF4") as dataset:
            dataset.createDimension("point", points)
            dataset.createDimension("interface", levels)
            interfaces_variable = dataset.createVariable(
                "interfaces", "f8", ("point", "interface")
            )
            interfaces_variable[:] = layer_interfaces
            dataset.setncattr("d3dplot_fingerprint", fingerprint)
            dataset.setncattr("chain", chain.name)
            dataset.setncattr("time", time.isoformat())
            dataset.setncattr("location", chain.location)


def _read_fingerprinted_array(
    path: Path,
    *,
    name: str,
    expected_fingerprint: str,
    label: str,
) -> np.ndarray:
    try:
        with netCDF4.Dataset(path, mode="r") as dataset:
            if dataset.getncattr("d3dplot_fingerprint") != expected_fingerprint:
                raise Map1DProcessError(f"{label} fingerprint changed: {path}.")
            return np.asarray(dataset.variables[name][:], dtype=np.float64)
    except Map1DProcessError:
        raise
    except (KeyError, OSError, RuntimeError, TypeError, ValueError) as error:
        raise Map1DProcessError(f"Could not read {label} {path}: {error}") from error


def read_map1d_section_cache(
    path: Path,
    *,
    expected_fingerprint: str,
    expected_points: int,
) -> np.ndarray:
    """Read and verify one persisted layered map1d time slice of values."""
    values = _read_fingerprinted_array(
        path,
        name="values",
        expected_fingerprint=expected_fingerprint,
        label="map1d section cache",
    )
    if values.ndim != 2 or values.shape[0] != expected_points:
        raise Map1DProcessError(f"map1d section cache has invalid point count: {path}.")
    return values


def read_map1d_section_interfaces_cache(
    path: Path,
    *,
    expected_fingerprint: str,
    expected_points: int,
) -> np.ndarray:
    """Read and verify one persisted bed-layer interface slice of a chain."""
    interfaces = _read_fingerprinted_array(
        path,
        name="interfaces",
        expected_fingerprint=expected_fingerprint,
        label="map1d section interfaces cache",
    )
    if interfaces.ndim != 2 or interfaces.shape[0] != expected_points:
        raise Map1DProcessError(
            f"map1d section interfaces cache has invalid point count: {path}."
        )
    return interfaces


def map1d_geometry_fingerprint(
    *,
    input_fingerprint: str,
    chain_name: str,
    branch_ids: tuple[str, ...],
    location: str,
) -> str:
    """Identify one chain's coordinates, which depend only on the map and selection."""
    return fingerprint_artifact(
        kind="map1d_geometry",
        schema_version=CACHE_SCHEMA_VERSION,
        tool_version="d3dplot",
        algorithm_version=_MAP1D_CACHE_ALGORITHM_VERSION,
        parameters={
            "chain": chain_name,
            "branch_ids": list(branch_ids),
            "location": location,
        },
        inputs=[input_fingerprint],
    )


def map1d_geometry_cache_path(layout: OutputLayout, chain_name: str) -> Path:
    """Return the guarded geometry-cache path of one chain (one file per chain)."""
    return layout.cache_geometry / f"map1d_chain_{chain_name}.nc"


def write_map1d_geometry_cache(
    path: Path,
    guard: OutputWriteGuard,
    chain: Map1DChain,
    *,
    fingerprint: str,
) -> None:
    """Write one atomic, fingerprinted chain geometry (indices, offsets, x, y)."""
    with atomic_path(path, guard) as temporary:
        with netCDF4.Dataset(temporary, mode="w", format="NETCDF4") as dataset:
            dataset.createDimension("point", chain.indices.size)
            index_variable = dataset.createVariable("index", "i8", ("point",))
            index_variable[:] = chain.indices
            for name, array in (
                ("offset_m", chain.offsets_m),
                ("x", chain.x),
                ("y", chain.y),
            ):
                variable_object = dataset.createVariable(name, "f8", ("point",))
                variable_object[:] = array
            dataset.setncattr("d3dplot_fingerprint", fingerprint)
            dataset.setncattr("chain", chain.name)
            dataset.setncattr("location", chain.location)


def read_map1d_geometry_cache(
    path: Path,
    *,
    expected_fingerprint: str,
    name: str,
    branch_ids: tuple[str, ...],
    location: str,
) -> Map1DChain:
    """Read and verify one persisted chain geometry."""
    try:
        with netCDF4.Dataset(path, mode="r") as dataset:
            if dataset.getncattr("d3dplot_fingerprint") != expected_fingerprint:
                raise Map1DProcessError(f"map1d geometry fingerprint changed: {path}.")
            indices = np.asarray(dataset.variables["index"][:], dtype=np.int64)
            offsets = np.asarray(dataset.variables["offset_m"][:], dtype=np.float64)
            x_values = np.asarray(dataset.variables["x"][:], dtype=np.float64)
            y_values = np.asarray(dataset.variables["y"][:], dtype=np.float64)
    except Map1DProcessError:
        raise
    except (KeyError, OSError, RuntimeError, TypeError, ValueError) as error:
        raise Map1DProcessError(
            f"Could not read map1d geometry {path}: {error}"
        ) from error
    shapes = {indices.shape, offsets.shape, x_values.shape, y_values.shape}
    if len(shapes) != 1 or indices.ndim != 1:
        raise Map1DProcessError(f"map1d geometry has inconsistent shapes: {path}.")
    return Map1DChain(
        name=name,
        branch_ids=branch_ids,
        indices=indices,
        offsets_m=offsets,
        x=x_values,
        y=y_values,
        location=location,
    )


def cached_map1d_chain(
    grid: Map1DGrid,
    layout: OutputLayout,
    guard: OutputWriteGuard,
    *,
    input_fingerprint: str,
    name: str,
    branches: Sequence[str],
    location: str,
    reuse: bool,
) -> Map1DChain:
    """Return one chain from the geometry cache, building and storing it on a miss."""
    requested = tuple(branches)
    fingerprint = map1d_geometry_fingerprint(
        input_fingerprint=input_fingerprint,
        chain_name=name,
        branch_ids=requested,
        location=location,
    )
    path = map1d_geometry_cache_path(layout, name)
    if reuse and path.is_file():
        try:
            return read_map1d_geometry_cache(
                path,
                expected_fingerprint=fingerprint,
                name=name,
                branch_ids=requested,
                location=location,
            )
        except Map1DProcessError:
            pass
    chain = grid.chain(name, requested, location=location)
    write_map1d_geometry_cache(path, guard, chain, fingerprint=fingerprint)
    return chain


def _decode_strings(values: Any) -> tuple[str, ...]:
    array = np.asarray(values)
    if array.ndim == 1:
        return tuple(_decode_scalar(value) for value in array)
    return tuple(
        "".join(_decode_scalar(value) for value in row).strip() for row in array
    )


def _decode_scalar(value: Any) -> str:
    if isinstance(value, bytes):
        return value.decode("utf-8", errors="replace")
    if isinstance(value, np.bytes_):
        return bytes(value).decode("utf-8", errors="replace")
    return str(value)


def _validate_geometry_arrays(
    branch: np.ndarray,
    offsets: np.ndarray,
    x_values: np.ndarray,
    y_values: np.ndarray,
    branch_count: int,
    location: str,
) -> None:
    if not (branch.ndim == offsets.ndim == x_values.ndim == y_values.ndim == 1) or not (
        branch.size == offsets.size == x_values.size == y_values.size
    ):
        raise Map1DProcessError(
            f"map1d {location} geometry arrays have inconsistent shapes."
        )
    if np.any((branch < 0) | (branch >= branch_count)):
        raise Map1DProcessError(
            f"map1d {location} geometry contains an unknown branch."
        )
    if (
        not np.isfinite(offsets).all()
        or not np.isfinite(x_values).all()
        or not np.isfinite(y_values).all()
    ):
        raise Map1DProcessError(
            f"map1d {location} geometry contains non-finite values."
        )
