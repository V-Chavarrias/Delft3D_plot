# SPDX-License-Identifier: GPL-3.0-or-later
"""PRF stage: sample quantities along polylines and render profile views."""

from __future__ import annotations

from collections.abc import Callable, Mapping, Sequence
from dataclasses import dataclass, replace
from datetime import datetime, tzinfo
from hashlib import blake2b
from itertools import groupby
from pathlib import Path
from typing import Any, TypeAlias

import numpy as np
from matplotlib import dates as mdates
from matplotlib.axes import Axes
from matplotlib.figure import Figure
from pyproj import CRS
from pyproj.exceptions import CRSError

from d3dplot import __version__
from d3dplot.analyses.profile.config import ProfileConfig, ProfileLineConfig
from d3dplot.analyses.profile.limits import (
    LimitRow,
    TimeWindow,
    limit_rows,
    paired_limits,
    time_window_mask,
    time_window_rows,
)
from d3dplot.analyses.profile.process import (
    ProfileLine,
    ProfileProcessError,
    ProfileSelection,
    ProfileTimeReader,
    prepare_profile_line,
    profile_interfaces_at_time,
    profile_values_at_time,
    select_polyline,
)
from d3dplot.config.figure import FigureConfig
from d3dplot.config.project import ProjectConfig, SimulationConfig
from d3dplot.config.selections import (
    DepthAverageSelection,
    ElevationSelection,
    LayersSelection,
)
from d3dplot.config.selections import VerticalSelection as VerticalConfig
from d3dplot.execution.cache import CacheFingerprintReadError, read_cache_fingerprints
from d3dplot.paths import resolve_path_preserving_drive
from d3dplot.plotting.colormaps import resolve_colormap, uses_symmetric_limits
from d3dplot.plotting.figure_names import (
    axis_label,
    comparison_label_kind,
    difference_subject,
    figure_file_path,
)
from d3dplot.plotting.finalize import FigureContext, close_figure, finalize_figure
from d3dplot.plotting.movies import MovieWriterError, write_mp4
from d3dplot.plotting.time import format_time_label
from d3dplot.plotting.views.line import LineView
from d3dplot.plotting.views.section import SectionView
from d3dplot.plotting.views.space_time import SpaceTimeView
from d3dplot.plotting.writers import get_figure_writer
from d3dplot.simulation.discover import Simulation
from d3dplot.simulation.inspection import InspectionResult
from d3dplot.simulation.map_reader import MapReader, MapReaderError
from d3dplot.simulation.subrun import SubRun
from d3dplot.simulation.time_axis import TimeAxis, TimeEntry
from d3dplot.simulation.time_utils import figure_timezone
from d3dplot.store import (
    CACHE_SCHEMA_VERSION,
    OutputLayout,
    OutputWriteGuard,
    canonical_json,
    fingerprint_artifact,
    fingerprint_small_input,
)
from d3dplot.variables.context import QuantityContext, QuantityRequest
from d3dplot.variables.engine import (
    QuantityEngine,
    QuantityEngineError,
    grain_size_selection_issue,
)
from d3dplot.variables.geometry import GridGeometry
from d3dplot.variables.line_crossings_cache import (
    LineInputError,
    Polyline,
    read_line_topology,
    read_pli_polylines,
)
from d3dplot.variables.line_sampling import LineTopology
from d3dplot.variables.registry import UnknownVariableError, get_variable_spec

DiagnosticSink = Callable[[str], None]

_PROFILE_INPUT_ALGORITHM_VERSION = "1"
_PROFILE_MOVIE_ALGORITHM_VERSION = "1"
_MOVIE_FILE_NAME = "movie.mp4"


def _has_bed_layers(variable: str) -> bool:
    """Return whether a variable is stored per sediment bed layer."""
    return "nBedLayers" in get_variable_spec(variable).extra_dims


# Keyed by (line name, selection index, time index of the simulation).
ProfileValues: TypeAlias = dict[tuple[str, int, int], np.ndarray]


class ProfileStageError(ValueError):
    """A PRF analysis cannot be processed or rendered for one simulation."""


@dataclass(frozen=True, slots=True)
class ProfileReference:
    """Reference samples for difference_simulation, paired with the own times."""

    values: ProfileValues
    time_indices: Mapping[int, int]
    """Maps each own time index to the reference time index it is compared with."""
    source_utc_offset: str
    layout: OutputLayout
    """Output tree of the reference simulation, where difference figures go."""
    guard: OutputWriteGuard
    simulation_label: str


@dataclass(frozen=True, slots=True)
class ProfileStageResult:
    """Figures and movies written and reused by the PRF stage for one simulation."""

    output_paths: tuple[Path, ...] = ()
    reused_paths: tuple[Path, ...] = ()
    movie_paths: tuple[Path, ...] = ()
    reused_movie_paths: tuple[Path, ...] = ()


@dataclass(frozen=True, slots=True)
class _MovieFrame:
    time: datetime
    path: Path
    input_fingerprint: str


@dataclass(slots=True)
class _MovieGroup:
    """Frames of one movie, all in one figure folder (one line, selection and view)."""

    name: str
    guard: OutputWriteGuard
    frames: list[_MovieFrame]


def _movie_config_hash(project: ProjectConfig, analysis: ProfileConfig) -> str:
    """Return a hash of the settings that shape a movie's frames.

    Figure fingerprints do not cover the style, so a movie is also keyed by the
    whole configuration to avoid reusing a movie after a style change.
    """
    payload = canonical_json(
        {
            "project": project.model_dump(mode="json"),
            "analysis": analysis.model_dump(mode="json"),
        }
    )
    return blake2b(payload.encode(), digest_size=16).hexdigest()


def profile_selections(analysis: ProfileConfig) -> tuple[ProfileSelection, ...]:
    """Expand configured variables, vertical and fractions into sampling selections.

    An explicit fraction list without sum_fractions gives one selection per
    fraction, each summed over that single fraction, so every series is one-dimensional.
    """
    vertical = _vertical_fields(analysis.vertical)
    selections: list[ProfileSelection] = []
    for name in analysis.variables:
        try:
            spec = get_variable_spec(name)
        except UnknownVariableError as error:
            raise ProfileStageError(str(error)) from error
        issue = grain_size_selection_issue(
            spec,
            QuantityRequest(
                name,
                fractions=(
                    None
                    if isinstance(analysis.fractions, str)
                    else tuple(analysis.fractions)
                ),
                sum_fractions=analysis.sum_fractions,
            ),
            location=name,
        )
        if issue is not None:
            raise ProfileStageError(f"{issue.code}: {issue.message}")
        if not isinstance(analysis.fractions, str) and "nSedTot" not in spec.extra_dims:
            raise ProfileStageError(
                f"PRF variable {name!r} has no sediment fraction dimension; remove "
                "its fractions."
            )
        if isinstance(analysis.fractions, str):
            if "nSedTot" in spec.extra_dims and not analysis.sum_fractions:
                raise ProfileStageError(
                    f"PRF variable {name!r} has sediment fractions; give explicit "
                    "fractions or set sum_fractions: true."
                )
            selections.append(
                ProfileSelection(
                    variable=name,
                    fractions=None,
                    sum_fractions=analysis.sum_fractions,
                    **vertical,
                )
            )
        elif analysis.sum_fractions:
            selections.append(
                ProfileSelection(
                    variable=name,
                    fractions=tuple(analysis.fractions),
                    sum_fractions=True,
                    **vertical,
                )
            )
        else:
            selections.extend(
                ProfileSelection(
                    variable=name,
                    fractions=(index,),
                    sum_fractions=True,
                    **vertical,
                )
                for index in analysis.fractions
            )
    return tuple(selections)


def _figure_folder_keys(
    analysis: ProfileConfig,
    selections: Sequence[ProfileSelection],
) -> set[tuple[str, str, str | None, str, str | None]]:
    """Return the (variable, line, selection, view, comparison) folder keys."""
    keys: set[tuple[str, str, str | None, str, str | None]] = set()
    for selection in selections:
        variable = get_variable_spec(selection.variable).name
        folder = selection.folder_label()
        for line in analysis.lines:
            for view in analysis.views:
                comparisons: Sequence[str | None] = (
                    [None] if view == "space_time" else analysis.comparisons
                )
                for comparison in comparisons:
                    keys.add((variable, line.name.casefold(), folder, view, comparison))
    return keys


def _check_figure_folders_are_unique(
    project: ProjectConfig,
    analysis: ProfileConfig,
    analysis_index: int,
    selections: Sequence[ProfileSelection],
) -> None:
    """Reject profile analyses that would write their figures to the same folders.

    Figures are not numbered per analysis, so two analyses with the same variable,
    line, selection and view would overwrite each other's figures.
    """
    keys = _figure_folder_keys(analysis, selections)
    for index, other in enumerate(project.analyses):
        if index == analysis_index or not isinstance(other, ProfileConfig):
            continue
        shared = keys & _figure_folder_keys(other, profile_selections(other))
        if shared:
            variable, line, *_ = min(shared, key=str)
            raise ProfileStageError(
                f"Profile analyses {analysis_index} and {index} would write figures "
                f"to the same folders (variable {variable!r}, line {line!r}). Give one "
                "of the lines another name or combine the analyses."
            )


def _vertical_fields(vertical: VerticalConfig) -> dict[str, Any]:
    """Map a configured vertical selection to ProfileSelection fields."""
    if isinstance(vertical, str):
        return {"vertical": vertical}
    if isinstance(vertical, LayersSelection):
        return {"vertical": "all", "layers": tuple(vertical.layers)}
    if isinstance(vertical, DepthAverageSelection):
        return {
            "vertical": "depth_average",
            "z_range": vertical.depth_average.z_range,
        }
    if isinstance(vertical, ElevationSelection):
        return {"vertical": "elevation", "elevation": float(vertical.elevation)}
    raise ProfileStageError("Unsupported PRF vertical selection.")


def process_profile_analysis(
    project: ProjectConfig,
    simulation_config: SimulationConfig,
    simulation: Simulation,
    inspection: InspectionResult,
    analysis: ProfileConfig,
    analysis_index: int,
    entries: Sequence[TimeEntry],
    layout: OutputLayout,
    guard: OutputWriteGuard,
    *,
    render_figures: bool,
    diagnostic: DiagnosticSink | None = None,
    reference: ProfileReference | None = None,
    capture: ProfileValues | None = None,
) -> ProfileStageResult:
    """Build PRF profile caches for the selected times and optionally render figures.

    Entries are visited in time order, and each sub-run's output is opened once.
    ``capture`` receives the sampled values; ``reference`` supplies the values
    for difference_simulation.
    """
    selections = profile_selections(analysis)
    _check_figure_folders_are_unique(project, analysis, analysis_index, selections)
    own_offset = TimeAxis.from_cache(inspection.times_path).source_utc_offset
    run = _ProfileRun(
        project,
        simulation_config,
        analysis,
        analysis_index,
        selections,
        layout,
        guard,
        render_figures=render_figures,
        diagnostic=diagnostic,
        reference=reference,
        capture=capture,
        own_offset=own_offset,
    )
    try:
        run.process(simulation, inspection, entries)
    except (
        CacheFingerprintReadError,
        CRSError,
        LineInputError,
        MapReaderError,
        ProfileProcessError,
        QuantityEngineError,
    ) as error:
        raise ProfileStageError(str(error)) from error
    finally:
        run.close()
    return run.result()


class _ProfileRun:
    """State of one PRF run for one simulation: lines, fingerprints and figures."""

    def __init__(
        self,
        project: ProjectConfig,
        simulation_config: SimulationConfig,
        analysis: ProfileConfig,
        analysis_index: int,
        selections: tuple[ProfileSelection, ...],
        layout: OutputLayout,
        guard: OutputWriteGuard,
        *,
        render_figures: bool,
        diagnostic: DiagnosticSink | None,
        reference: ProfileReference | None,
        capture: ProfileValues | None,
        own_offset: str,
    ) -> None:
        self._project = project
        self._simulation_label = simulation_config.label
        self._own_offset = own_offset
        self._analysis = analysis
        self._analysis_index = analysis_index
        self._selections = selections
        self._layout = layout
        self._guard = guard
        self._render = render_figures
        self._diagnostic = diagnostic
        self._reference = reference
        self._capture = capture
        self._style = project.effective_figure(analysis)
        self._hooks = project.effective_figure_hooks(analysis)
        self._replot = project.effective_replot(analysis)
        self._is_geographic = _is_geographic(project.crs)
        self._polylines: dict[Path, tuple[Polyline, ...]] = {}
        self._topology: dict[int, LineTopology] = {}
        self._geometry: dict[int, GridGeometry] = {}
        self._lines: dict[tuple[int, str], ProfileLine] = {}
        self._input_fingerprints: dict[int, str] = {}
        self._baselines: dict[tuple[str, int], tuple[int, np.ndarray]] = {}
        self._line_views: dict[tuple[str, int, str, int], LineView] = {}
        self._section_views: dict[tuple[str, int, str, int], SectionView] = {}
        self._space_time_values: dict[tuple[str, int], dict[datetime, np.ndarray]] = {}
        self._space_time_lines: dict[tuple[str, int], ProfileLine] = {}
        self._outputs: list[Path] = []
        self._reused: list[Path] = []
        self._movie_groups: dict[Path, _MovieGroup] = {}
        self._movies: list[Path] = []
        self._reused_movies: list[Path] = []

    def result(self) -> ProfileStageResult:
        return ProfileStageResult(
            tuple(self._outputs),
            tuple(self._reused),
            tuple(self._movies),
            tuple(self._reused_movies),
        )

    def close(self) -> None:
        for line_view in self._line_views.values():
            close_figure(line_view.figure)
        for section_view in self._section_views.values():
            close_figure(section_view.figure)
        self._line_views.clear()
        self._section_views.clear()

    def process(
        self,
        simulation: Simulation,
        inspection: InspectionResult,
        entries: Sequence[TimeEntry],
    ) -> None:
        reader = MapReader(
            simulation,
            inspection.merge_plan_path,
            on_corrupt_output=self._project.on_corrupt_output,
        )
        engine = QuantityEngine()
        subruns = {subrun.index: subrun for subrun in simulation.subruns}
        ordered = _processing_order(entries)
        for subrun_index, group in groupby(ordered, key=lambda entry: entry.subrun):
            group_entries = tuple(group)
            plan_index = reader.plan_index(subrun_index)
            subrun = subruns[subrun_index]
            grid_path = self._grid_path(inspection, plan_index)
            input_fingerprint = self._input_fingerprint(
                inspection, subrun, plan_index, grid_path
            )
            lines = [
                self._line(inspection, plan_index, line_config)
                for line_config in self._analysis.lines
            ]
            base_context = QuantityContext.from_model_input(
                subrun.model_input,
                grid_geometry=self._grid_geometry(plan_index, grid_path),
            )
            with reader.session(subrun_index) as map_session:
                for entry in group_entries:
                    time_reader = ProfileTimeReader(
                        engine,
                        map_session,
                        entry,
                        replace(base_context, current_time=entry.time),
                    )
                    for line in lines:
                        self._process_line_time(
                            time_reader, line, input_fingerprint, entry
                        )
        if self._render:
            self._finish_space_time()
            self._encode_movies()

    def _process_line_time(
        self,
        time_reader: ProfileTimeReader,
        line: ProfileLine,
        input_fingerprint: str,
        entry: TimeEntry,
    ) -> None:
        values_by_selection = [
            profile_values_at_time(
                reader=time_reader,
                line=line,
                selection=selection,
                layout=self._layout,
                guard=self._guard,
                input_fingerprint=input_fingerprint,
                diagnostic=self._diagnostic,
            )
            for selection in self._selections
        ]
        if self._capture is not None:
            for index, values in enumerate(values_by_selection):
                self._capture[(line.name, index, entry.time_index)] = values
        interfaces_by_stack: dict[bool, np.ndarray] = {}
        if "section" in self._analysis.views:
            for bed_layers in {
                _has_bed_layers(selection.variable) for selection in self._selections
            }:
                interfaces_by_stack[bed_layers] = profile_interfaces_at_time(
                    reader=time_reader,
                    line=line,
                    layout=self._layout,
                    guard=self._guard,
                    input_fingerprint=input_fingerprint,
                    bed_layers=bed_layers,
                    diagnostic=self._diagnostic,
                )
        if not self._render:
            return
        for index, (selection, values) in enumerate(
            zip(self._selections, values_by_selection, strict=True)
        ):
            interfaces = interfaces_by_stack.get(_has_bed_layers(selection.variable))
            for comparison in self._analysis.comparisons:
                if "profile" in self._analysis.views:
                    self._render_profile(
                        entry,
                        line,
                        index,
                        selection,
                        values,
                        comparison,
                        input_fingerprint,
                    )
                if "section" in self._analysis.views and interfaces is not None:
                    self._render_section(
                        entry,
                        line,
                        index,
                        selection,
                        values,
                        interfaces,
                        comparison,
                        input_fingerprint,
                    )
            if "space_time" in self._analysis.views:
                key = (line.name, index)
                known = self._space_time_lines.setdefault(key, line)
                if known is not line and known.n_crossings != line.n_crossings:
                    raise ProfileStageError(
                        f"PRF line {line.name!r} has different crossings in different "
                        "merge plans; space-time views need one plan per line."
                    )
                self._space_time_values.setdefault(key, {})[entry.time] = (
                    _one_dimensional(values, line, selection)
                )

    def _plotted_values(
        self,
        entry: TimeEntry,
        line: ProfileLine,
        index: int,
        values: np.ndarray,
        comparison: str,
    ) -> np.ndarray | None:
        """Return the values to plot for one comparison, or None to skip them."""
        baseline_index, baseline = self._baselines.setdefault(
            (line.name, index), (entry.time_index, values)
        )
        if entry.time_index == baseline_index and not self._style.show_initial:
            return None
        return self._comparison_values(
            comparison, line, index, entry, values, baseline_index, baseline
        )

    def _render_profile(
        self,
        entry: TimeEntry,
        line: ProfileLine,
        index: int,
        selection: ProfileSelection,
        values: np.ndarray,
        comparison: str,
        input_fingerprint: str,
    ) -> None:
        data = self._plotted_values(entry, line, index, values, comparison)
        if data is None:
            return
        series, labels = _series(data, selection)
        title = self._time_label(entry, comparison)
        y_label = self._label(
            get_variable_spec(selection.variable).label_key,
            kind=comparison_label_kind(comparison),
        )
        distance_rows = _limit_rows(
            self._style.distance_limits,
            selection.variable,
            comparison,
            option="distance_limits",
        )
        variable_rows = _limit_rows(
            self._style.variable_limits,
            selection.variable,
            comparison,
            option="variable_limits",
        )
        figure_limits = _paired_limits(
            distance_rows,
            variable_rows,
            names=("distance_limits", "variable_limits"),
        )
        for row, (distance_limits, variable_limits) in enumerate(figure_limits):
            tail = (
                [comparison] if len(figure_limits) == 1 else [comparison, f"l{row + 1}"]
            )
            path = self._figure_path(
                line, index, selection, entry.time, tail, comparison
            )
            self._record_frame(
                path,
                entry,
                input_fingerprint,
                view_name="profile",
                variable=selection.variable,
                line=line,
                index=index,
                comparison=comparison,
                tail=tail,
            )
            if self._reuse(path):
                continue
            key = (line.name, index, comparison, row)
            view = self._line_views.get(key)
            if view is None:
                view = LineView.create(
                    line.distance_m,
                    series,
                    labels,
                    display="lines",
                    figure_config=self._style,
                    x_label="Distance along line [m]",
                    y_label=y_label,
                    title=title,
                    show_legend=len(labels) > 1,
                    x_limits=distance_limits,
                    y_limits=variable_limits,
                    grid=True,
                )
                self._line_views[key] = view
            else:
                view.update(line.distance_m, series, title=title)
            self._finish(
                view.figure,
                view.axes,
                path,
                selection.variable,
                "profile",
                entry.time,
                input_fingerprint,
                comparison=comparison,
                close=False,
            )

    def _comparison_values(
        self,
        comparison: str,
        line: ProfileLine,
        index: int,
        entry: TimeEntry,
        values: np.ndarray,
        baseline_index: int,
        baseline: np.ndarray,
    ) -> np.ndarray | None:
        """Return the plotted values for one comparison, or None if not plotted."""
        if comparison == "value":
            return values
        if comparison == "difference_time":
            if entry.time_index == baseline_index and (
                not self._analysis.include_initial_time_difference
            ):
                return None
            return values.astype(np.float64) - baseline.astype(np.float64)
        if comparison == "difference_simulation":
            if self._reference is None:
                return None
            reference_index = self._reference.time_indices.get(entry.time_index)
            if reference_index is None:
                return None
            reference_values = self._reference.values.get(
                (line.name, index, reference_index)
            )
            if reference_values is None or reference_values.shape != values.shape:
                raise ProfileStageError(
                    f"Reference PRF values for line {line.name!r} are missing or do "
                    "not match this simulation's shape; check that both simulations "
                    "have the same lines and selections."
                )
            return values.astype(np.float64) - reference_values.astype(np.float64)
        raise ProfileStageError(f"Unsupported PRF comparison {comparison!r}.")

    def _render_section(
        self,
        entry: TimeEntry,
        line: ProfileLine,
        index: int,
        selection: ProfileSelection,
        values: np.ndarray,
        interfaces: np.ndarray,
        comparison: str,
        input_fingerprint: str,
    ) -> None:
        if values.ndim != 2:
            raise ProfileStageError(
                f"PRF section view needs layer-resolved values; {selection.variable!r} "
                "gave one value per crossing."
            )
        data = self._plotted_values(entry, line, index, values, comparison)
        if data is None:
            return
        distance_rows = _limit_rows(
            self._style.distance_limits,
            selection.variable,
            comparison,
            option="distance_limits",
        )
        elevation_rows = _limit_rows(
            self._style.elevation_limits,
            selection.variable,
            comparison,
            option="elevation_limits",
        )
        colour_rows = _limit_rows(
            self._style.variable_limits,
            selection.variable,
            comparison,
            option="variable_limits",
        )
        title = self._time_label(entry, comparison)
        colorbar_label = self._label(
            get_variable_spec(selection.variable).label_key,
            kind=comparison_label_kind(comparison),
        )
        figure_limits = _paired_limits(
            distance_rows,
            _paired_limits(elevation_rows, colour_rows),
            names=("distance_limits", "elevation_limits and variable_limits"),
        )
        for row, (distance_limits, (elevation_limits, colour_limits)) in enumerate(
            figure_limits
        ):
            tail = ["section", comparison]
            if len(figure_limits) > 1:
                tail.append(f"l{row + 1}")
            path = self._figure_path(
                line, index, selection, entry.time, tail, comparison
            )
            self._record_frame(
                path,
                entry,
                input_fingerprint,
                view_name="section",
                variable=selection.variable,
                line=line,
                index=index,
                comparison=comparison,
                tail=tail,
            )
            if self._reuse(path):
                continue
            key = (line.name, index, comparison, row)
            view = self._section_views.get(key)
            if view is None:
                crossings = line.plan.crossings
                view = SectionView.create(
                    crossings.distance_start_m,
                    crossings.distance_stop_m,
                    interfaces,
                    data,
                    colormap=resolve_colormap(comparison),
                    colorbar_label=colorbar_label,
                    x_label="Distance along line [m]",
                    y_label=self._label("elevation"),
                    title=title,
                    limits=colour_limits,
                    y_limits=elevation_limits,
                    grid=True,
                    symmetric=uses_symmetric_limits(comparison),
                    x_limits=distance_limits,
                )
                self._section_views[key] = view
            else:
                view.update(
                    interfaces,
                    data,
                    title=title,
                    limits=colour_limits,
                    y_limits=elevation_limits,
                )
            self._finish(
                view.figure,
                view.axes,
                path,
                selection.variable,
                "section",
                entry.time,
                input_fingerprint,
                comparison=comparison,
                close=False,
            )

    def _finish_space_time(self) -> None:
        for (line_name, index), by_time in self._space_time_values.items():
            line = self._space_time_lines[(line_name, index)]
            selection = self._selections[index]
            rows = _space_time_rows(self._style, selection.variable)
            for row, (window, distance_limits, colour_limits) in enumerate(rows):
                tail = ["space_time"]
                if len(rows) > 1:
                    tail.append(f"l{row + 1}")
                path = self._figure_path(line, index, selection, None, tail, "value")
                if self._reuse(path):
                    continue
                times = sorted(by_time)
                seconds = np.asarray(
                    [time.timestamp() for time in times], dtype=np.float64
                )
                mask = time_window_mask(seconds, window)
                window_times = [
                    time for time, keep in zip(times, mask, strict=True) if keep
                ]
                if len(window_times) < 2:
                    if window is None:
                        raise ProfileStageError(
                            "PRF space-time views need at least two times for "
                            "every line."
                        )
                    self._note(
                        f"Skipped {path.name}: fewer than two times for line "
                        f"{line.name!r} inside time_limits row {row + 1}."
                    )
                    continue
                data = np.vstack([by_time[time] for time in window_times])
                time_centres = np.asarray(
                    [mdates.date2num(time) for time in window_times],  # type: ignore[no-untyped-call]
                    dtype=np.float64,
                )
                view = SpaceTimeView.create(
                    _centre_edges(line.distance_m),
                    _centre_edges(time_centres),
                    data,
                    figure_config=self._style,
                    colormap=resolve_colormap("value"),
                    colorbar_label=self._label(
                        get_variable_spec(selection.variable).label_key
                    ),
                    x_label="Distance along line [m]",
                    y_label="Time",
                    title="",
                    limits=colour_limits,
                    x_limits=distance_limits,
                )
                locator = mdates.AutoDateLocator()  # type: ignore[no-untyped-call]
                view.axes.yaxis.set_major_locator(locator)
                view.axes.yaxis.set_major_formatter(
                    mdates.ConciseDateFormatter(locator)  # type: ignore[no-untyped-call]
                )
                self._finish(
                    view.figure,
                    view.axes,
                    path,
                    selection.variable,
                    "space_time",
                    window_times[-1],
                    self._combined_input_fingerprint(),
                    close=True,
                )

    def _record_frame(
        self,
        path: Path,
        entry: TimeEntry,
        input_fingerprint: str,
        *,
        view_name: str,
        variable: str,
        line: ProfileLine,
        index: int,
        comparison: str,
        tail: Sequence[str],
    ) -> None:
        """Add a plotted figure to the movie of its figure folder, if movies are on.

        Frames are grouped by folder, so each line, selection, comparison and
        row limit gets its own movie next to its figures.
        """
        if self._analysis.movie is None:
            return
        group = self._movie_groups.get(path.parent)
        if group is None:
            group = _MovieGroup(
                name=f"{view_name}|{variable}|{line.name}|{index}|{'/'.join(tail)}",
                guard=self._figure_target(comparison)[1],
                frames=[],
            )
            self._movie_groups[path.parent] = group
        group.frames.append(_MovieFrame(entry.time, path, input_fingerprint))

    def _encode_movies(self) -> None:
        movie = self._analysis.movie
        if movie is None:
            return
        config_hash = _movie_config_hash(self._project, self._analysis)
        for folder, group in self._movie_groups.items():
            frames = sorted(group.frames, key=lambda frame: frame.time)
            duration_s = movie.frame_duration_s(len(frames))
            fingerprint = fingerprint_artifact(
                kind="profile_movie",
                schema_version=CACHE_SCHEMA_VERSION,
                tool_version=__version__,
                algorithm_version=_PROFILE_MOVIE_ALGORITHM_VERSION,
                parameters={
                    "group": group.name,
                    "simulation": self._simulation_label,
                    "duration_s": duration_s,
                    "config": config_hash,
                },
                inputs=tuple(
                    f"{frame.time.isoformat()}|{frame.path.name}|{frame.input_fingerprint}"
                    for frame in frames
                ),
            )
            movie_path = folder / _MOVIE_FILE_NAME
            try:
                was_reused = write_mp4(
                    tuple(frame.path for frame in frames),
                    movie_path,
                    duration_s,
                    fingerprint,
                    group.guard,
                )
            except MovieWriterError as error:
                raise ProfileStageError(f"{error.code}: {error}") from error
            if was_reused:
                self._reused_movies.append(movie_path)
                self._note(f"Reused movie {movie_path}.")
            else:
                self._movies.append(movie_path)
                self._note(f"Saved movie {movie_path}.")

    def _note(self, message: str) -> None:
        if self._diagnostic is not None:
            self._diagnostic(message)

    def _finish(
        self,
        figure: Figure,
        axes: Axes,
        path: Path,
        variable: str,
        view_name: str,
        time: datetime,
        input_fingerprint: str,
        *,
        close: bool,
        comparison: str = "value",
    ) -> None:
        context = FigureContext(
            analysis="profile",
            view=view_name,
            comparison=comparison,
            variable=variable,
            simulation=self._simulation_label,
            time=time,
            extent=(
                float(axes.get_xlim()[0]),
                float(axes.get_xlim()[1]),
                float(axes.get_ylim()[0]),
                float(axes.get_ylim()[1]),
            ),
            axes={"model": axes},
            data={},
            labels={"variable": variable},
            language=self._project.language,
            output_path=path,
        )
        finalize_figure(
            figure,
            context,
            self._style,
            self._hooks,
            get_figure_writer("png"),
            metadata={"input_fingerprint": input_fingerprint},
            guard=self._figure_target(comparison)[1],
            close=close,
        )
        self._outputs.append(path)

    def _reuse(self, path: Path) -> bool:
        if path.exists() and self._replot == "never":
            self._reused.append(path)
            return True
        return False

    def _figure_target(
        self, comparison: str
    ) -> tuple[OutputLayout, OutputWriteGuard, str]:
        """Return the output layout, guard and simulation folder for one comparison.

        Simulation differences go to the reference simulation's tree, under
        ``<source>_vs_<reference>``, as map2d does.
        """
        if comparison != "difference_simulation" or self._reference is None:
            return self._layout, self._guard, self._simulation_label
        return (
            self._reference.layout,
            self._reference.guard,
            difference_subject(
                self._simulation_label, self._reference.simulation_label
            ),
        )

    def _zone(self, comparison: str) -> tzinfo:
        """Return the display zone of a figure for one comparison."""
        compares_simulations = comparison == "difference_simulation"
        return figure_timezone(
            own_offset=self._own_offset,
            reference_offset=(
                self._reference.source_utc_offset
                if self._reference is not None
                else self._own_offset
            ),
            explicit_time_zone=(
                None
                if self._project.time_zone is None
                else str(self._project.time_zone)
            ),
            compares_simulations=compares_simulations,
        )

    def _time_label(self, entry: TimeEntry, comparison: str) -> str:
        return format_time_label(
            entry.time.astimezone(self._zone(comparison)), self._style.time_format
        )

    def _label(self, label_key: str, *, kind: str = "value") -> str:
        return axis_label(
            label_key,
            self._project.language,
            datum=self._project.labels.vertical_datum,
            extra_dictionaries=self._project.labels.extra_dictionaries,
            kind=kind,
        )

    def _figure_path(
        self,
        line: ProfileLine,
        index: int,
        selection: ProfileSelection,
        time: datetime | None,
        tail: Sequence[str],
        comparison: str,
    ) -> Path:
        selection_folder = selection.folder_label()
        folders = [
            line.name,
            *([] if selection_folder is None else [selection_folder]),
            *tail,
        ]
        layout, _, simulation_folder = self._figure_target(comparison)
        return figure_file_path(
            layout,
            prefix=(
                self._project.series,
                "profile",
                simulation_folder,
            ),
            variable=get_variable_spec(selection.variable).name,
            folders=folders,
            time=time,
            zone=self._zone(comparison),
        )

    def _combined_input_fingerprint(self) -> str:
        return ";".join(sorted(set(self._input_fingerprints.values())))

    def _grid_path(self, inspection: InspectionResult, plan_index: int) -> Path:
        if plan_index >= len(inspection.grid_paths):
            raise ProfileStageError(
                f"No inspected grid exists for merge plan {plan_index}; run "
                "inspection again."
            )
        return Path(inspection.grid_paths[plan_index])

    def _grid_geometry(self, plan_index: int, grid_path: Path) -> GridGeometry:
        geometry = self._geometry.get(plan_index)
        if geometry is None:
            geometry = GridGeometry.from_path(grid_path)
            self._geometry[plan_index] = geometry
        return geometry

    def _line(
        self,
        inspection: InspectionResult,
        plan_index: int,
        config: ProfileLineConfig,
    ) -> ProfileLine:
        key = (plan_index, config.name)
        line = self._lines.get(key)
        if line is not None:
            return line
        topology = self._topology.get(plan_index)
        if topology is None:
            topology = read_line_topology(
                self._grid_path(inspection, plan_index),
                is_geographic=self._is_geographic,
            )
            self._topology[plan_index] = topology
        polyline_xy: np.ndarray
        if config.coordinates is not None:
            polyline_xy = np.asarray(config.coordinates, dtype=np.float64)
        elif config.file is not None:
            polylines = self._polylines.get(config.file)
            if polylines is None:
                polylines = read_pli_polylines(config.file)
                self._polylines[config.file] = polylines
            polyline_xy = select_polyline(
                polylines,
                line_name=config.name,
                polyline_name=config.polyline,
            ).xy
        else:
            raise ProfileStageError(
                f"Profile line {config.name!r} has neither file nor coordinates."
            )
        line = prepare_profile_line(
            config.name,
            polyline_xy,
            topology,
            self._layout,
            self._guard,
            diagnostic=self._diagnostic,
        )
        self._lines[key] = line
        return line

    def _input_fingerprint(
        self,
        inspection: InspectionResult,
        subrun: SubRun,
        plan_index: int,
        grid_path: Path,
    ) -> str:
        cached = self._input_fingerprints.get(subrun.index)
        if cached is not None:
            return cached
        inputs: list[str] = []
        inputs.extend(
            fingerprint_small_input(path)
            for path in (
                subrun.mdu.mdu_path,
                subrun.mdu.mor_file,
                subrun.mdu.sed_file,
            )
            if path is not None
        )
        cache_paths = (inspection.merge_plan_path, grid_path, inspection.times_path)
        cache_fingerprints = read_cache_fingerprints(cache_paths)
        for path in cache_paths:
            value = cache_fingerprints[resolve_path_preserving_drive(path)]
            if value is None:
                raise ProfileStageError(
                    f"Inspected cache input {path} has no fingerprint; run inspection "
                    "again."
                )
            inputs.append(value)
        fingerprint = fingerprint_artifact(
            kind="profile_inputs",
            schema_version=CACHE_SCHEMA_VERSION,
            tool_version="d3dplot",
            algorithm_version=_PROFILE_INPUT_ALGORITHM_VERSION,
            parameters={"plan_index": plan_index},
            inputs=inputs,
        )
        self._input_fingerprints[subrun.index] = fingerprint
        return fingerprint


def _is_geographic(crs: str | None) -> bool:
    if crs is None:
        return False
    return bool(CRS.from_user_input(crs).is_geographic)


def _series(
    values: np.ndarray,
    selection: ProfileSelection,
) -> tuple[np.ndarray, tuple[str, ...]]:
    """Return (series, points) data and one label per series."""
    if values.ndim == 1:
        return values[np.newaxis, :], (selection.variable,)
    columns = values.reshape(values.shape[0], -1).T
    labels = tuple(
        f"{selection.variable} layer {k + 1}" for k in range(columns.shape[0])
    )
    return columns, labels


def _processing_order(entries: Sequence[TimeEntry]) -> list[TimeEntry]:
    """Visit sub-runs contiguously, starting with the one holding the earliest time.

    The earliest entry is then processed first, so it can serve as the
    difference_time baseline for every later entry.
    """
    if not entries:
        return []
    first_subrun = min(entries, key=lambda entry: entry.time).subrun
    return sorted(
        entries,
        key=lambda entry: (entry.subrun != first_subrun, entry.subrun, entry.time),
    )


def _limit_rows(
    configured: object,
    variable: str,
    comparison: str,
    *,
    option: str,
) -> list[LimitRow]:
    try:
        return limit_rows(configured, variable, comparison, option=option)
    except ValueError as error:
        raise ProfileStageError(str(error)) from error


def _paired_limits(
    first_rows: list[Any],
    second_rows: list[Any],
    *,
    names: tuple[str, str] = ("elevation_limits", "variable_limits"),
) -> list[tuple[Any, Any]]:
    try:
        return paired_limits(first_rows, second_rows, names=names)
    except ValueError as error:
        raise ProfileStageError(str(error)) from error


def _space_time_rows(
    style: FigureConfig, variable: str
) -> list[tuple[TimeWindow | None, LimitRow, LimitRow]]:
    distance_rows = _limit_rows(
        style.distance_limits, variable, "value", option="distance_limits"
    )
    colour_rows = _limit_rows(
        style.variable_limits, variable, "value", option="variable_limits"
    )
    distance_and_colour = _paired_limits(
        distance_rows,
        colour_rows,
        names=("distance_limits", "variable_limits"),
    )
    pairs = _paired_limits(
        time_window_rows(style.time_limits),
        distance_and_colour,
        names=("time_limits", "distance_limits and variable_limits"),
    )
    return [(window, distance, colour) for window, (distance, colour) in pairs]


def _one_dimensional(
    values: np.ndarray,
    line: ProfileLine,
    selection: ProfileSelection,
) -> np.ndarray:
    if values.ndim != 1:
        raise ProfileStageError(
            f"PRF space-time view needs one value per crossing; {selection.variable!r} "
            f"on line {line.name!r} is layer-resolved. Use top, bottom, "
            "depth_average or elevation."
        )
    return values


def _centre_edges(values: np.ndarray) -> np.ndarray:
    centres = np.asarray(values, dtype=np.float64)
    if centres.ndim != 1 or centres.size < 2 or np.any(np.diff(centres) <= 0):
        raise ProfileStageError("PRF centre coordinates must be strictly increasing.")
    inner = (centres[:-1] + centres[1:]) / 2.0
    return np.concatenate(
        (
            [centres[0] - (inner[0] - centres[0])],
            inner,
            [centres[-1] + (centres[-1] - inner[-1])],
        )
    )


__all__ = [
    "ProfileStageError",
    "ProfileStageResult",
    "process_profile_analysis",
    "profile_selections",
]
