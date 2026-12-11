# SPDX-License-Identifier: GPL-3.0-or-later
"""map1d plotting stage for one-dimensional D-Flow FM map files."""

from __future__ import annotations

from collections.abc import Callable, Sequence
from dataclasses import dataclass
from datetime import datetime, tzinfo
from pathlib import Path
from urllib.parse import quote

import netCDF4
import numpy as np
from matplotlib.axes import Axes
from matplotlib.figure import Figure

from d3dplot import __version__
from d3dplot.analyses.map1d.config import Map1DConfig
from d3dplot.analyses.map1d.plot import (
    comparison_values,
    create_all_times_view,
    create_profile_view,
    create_section_view,
    create_space_time_view,
)
from d3dplot.analyses.map1d.process import (
    Map1DChain,
    Map1DGrid,
    Map1DProcessError,
    cached_map1d_chain,
    map1d_cache_fingerprint,
    map1d_cache_path,
    map1d_input_fingerprint,
    map1d_section_cache_path,
    map1d_section_interfaces_cache_path,
    map1d_section_interfaces_fingerprint,
    read_map1d_cache,
    read_map1d_quantity_series,
    read_map1d_river_km_coordinates,
    read_map1d_section_cache,
    read_map1d_section_interfaces_cache,
    read_map1d_section_series,
    write_map1d_cache,
    write_map1d_section_cache,
    write_map1d_section_interfaces_cache,
)
from d3dplot.analyses.profile.limits import (
    LimitRow,
    TimeWindow,
    limit_rows,
    paired_limits,
    time_window_mask,
    time_window_rows,
)
from d3dplot.analyses.river_km_statistics.measurements import (
    ProfileMeasurement,
    load_profile_measurements,
    match_profile_measurement,
)
from d3dplot.config.figure import FigureConfig
from d3dplot.config.project import ProjectConfig, SimulationConfig
from d3dplot.model_input import read_model_input
from d3dplot.plotting.colormaps import resolve_colormap, uses_symmetric_limits
from d3dplot.plotting.figure_names import (
    axis_label,
    comparison_label_kind,
    difference_subject,
    figure_file_path,
)
from d3dplot.plotting.finalize import (
    FigureContext,
    HookSet,
    close_figure,
    finalize_figure,
)
from d3dplot.plotting.time import format_time_label
from d3dplot.plotting.views.section import SectionView
from d3dplot.plotting.writers import get_figure_writer
from d3dplot.simulation.discover import SimulationKind, discover_simulation
from d3dplot.simulation.time_utils import (
    decode_cf_time,
    figure_timezone,
    offset_text,
    timezone_from_cf_units,
)
from d3dplot.store import (
    OutputLayout,
    OutputWriteGuard,
    initialize_output_root,
)
from d3dplot.variables.context import (
    QuantityContext,
    format_physical_constants,
)
from d3dplot.variables.registry import UnknownVariableError, get_variable_spec

DiagnosticSink = Callable[[str], None]


@dataclass(frozen=True, slots=True)
class Map1DStageResult:
    """Figures and processed quantity caches produced by the map1d stage."""

    output_paths: tuple[Path, ...]
    reused_paths: tuple[Path, ...]
    messages: tuple[str, ...]
    cache_paths: tuple[Path, ...] = ()
    reused_cache_paths: tuple[Path, ...] = ()


def plot_map1d_stage(
    project: ProjectConfig,
    *,
    analysis_name: str | None = None,
    simulation_label: str | None = None,
    diagnostic: DiagnosticSink | None = None,
) -> Map1DStageResult:
    """Render configured map1d views from one-dimensional map output."""
    return _run_map1d_stage(
        project,
        analysis_name=analysis_name,
        simulation_label=simulation_label,
        diagnostic=diagnostic,
        render_figures=True,
        report_model_constants=True,
    )


def process_map1d_stage(
    project: ProjectConfig,
    *,
    analysis_name: str | None = None,
    simulation_label: str | None = None,
    diagnostic: DiagnosticSink | None = None,
    report_model_constants: bool = True,
) -> Map1DStageResult:
    """Build configured map1d quantity caches without rendering figures."""
    return _run_map1d_stage(
        project,
        analysis_name=analysis_name,
        simulation_label=simulation_label,
        diagnostic=diagnostic,
        render_figures=False,
        report_model_constants=report_model_constants,
    )


def _run_map1d_stage(
    project: ProjectConfig,
    *,
    analysis_name: str | None,
    simulation_label: str | None,
    diagnostic: DiagnosticSink | None,
    render_figures: bool,
    report_model_constants: bool,
) -> Map1DStageResult:
    outputs: list[Path] = []
    reused: list[Path] = []
    messages: list[str] = []
    cache_paths: list[Path] = []
    reused_cache_paths: list[Path] = []
    reported_constants: set[str] = set()
    for configured in project.analyses:
        if not isinstance(configured, Map1DConfig):
            continue
        if analysis_name is not None and analysis_name != configured.analysis:
            continue
        for simulation in project.simulations:
            if simulation_label is not None and simulation.label != simulation_label:
                continue
            result = _plot_analysis(
                project,
                simulation,
                configured,
                diagnostic=diagnostic,
                render_figures=render_figures,
                report_model_constants=(
                    report_model_constants
                    and simulation.label not in reported_constants
                ),
            )
            if report_model_constants:
                reported_constants.add(simulation.label)
            outputs.extend(result.output_paths)
            reused.extend(result.reused_paths)
            messages.extend(result.messages)
            cache_paths.extend(result.cache_paths)
            reused_cache_paths.extend(result.reused_cache_paths)
    return Map1DStageResult(
        tuple(outputs),
        tuple(reused),
        tuple(messages),
        tuple(cache_paths),
        tuple(reused_cache_paths),
    )


def _plot_analysis(
    project: ProjectConfig,
    simulation: SimulationConfig,
    analysis: Map1DConfig,
    *,
    diagnostic: DiagnosticSink | None,
    render_figures: bool,
    report_model_constants: bool,
) -> Map1DStageResult:
    map_path, mdu_path, fallback_message = _map_path_for_simulation(simulation)
    model_input = read_model_input(mdu_path) if mdu_path is not None else None
    quantity_context = (
        QuantityContext.from_model_input(model_input)
        if model_input is not None
        else QuantityContext()
    )
    sediment_path = model_input.mdu.sed_file if model_input is not None else None
    grid = Map1DGrid.from_map(map_path)
    times = _read_times(map_path)
    indices = _select_time_indices(times, analysis)
    selected_times = tuple(times[index] for index in indices)
    layout = OutputLayout.for_simulation(simulation, project.output)
    guard = initialize_output_root(
        layout,
        tool_version=__version__,
        forbidden_roots=project.output.forbidden_roots,
    )
    style = project.effective_figure(analysis)
    hooks = project.effective_figure_hooks(analysis)
    input_fingerprint = map1d_input_fingerprint(
        map_path=map_path,
        mdu_path=mdu_path,
        sediment_path=sediment_path,
    )
    fingerprint = input_fingerprint
    reference = _reference_simulation(project) if render_figures else simulation
    outputs: list[Path] = []
    reused: list[Path] = []
    messages: list[str] = []
    cache_paths: list[Path] = []
    reused_cache_paths: list[Path] = []
    if fallback_message is not None:
        messages.append(fallback_message)
    if report_model_constants and diagnostic is not None:
        diagnostic(
            f"Model physical constants for {simulation.label}: "
            f"{format_physical_constants(quantity_context)}."
        )
    measurements: dict[str, ProfileMeasurement] = {}
    if render_figures:
        for measurement_variable, settings in analysis.measurements.items():
            loaded = load_profile_measurements(
                settings.file,
                [measurement_variable],
                time_zone=(
                    settings.time_zone
                    or (
                        str(project.time_zone)
                        if project.time_zone is not None
                        else None
                    )
                ),
                layout=layout,
                guard=guard,
                diagnostic=messages.append,
                skip_missing=analysis.on_missing_input == "skip",
            )
            measurements.update(loaded)

    for variable in analysis.variables:
        location = _location_for_variable(map_path, variable)
        for chain, chain_name, chain_title in zip(
            (
                cached_map1d_chain(
                    grid,
                    layout,
                    guard,
                    input_fingerprint=input_fingerprint,
                    name=name,
                    branches=branches,
                    location=location,
                    reuse=project.effective_reprocess(analysis) != "always",
                )
                for name, branches in zip(
                    analysis.branch_names,
                    analysis.branches,
                    strict=True,
                )
            ),
            analysis.branch_names,
            analysis.branch_titles or analysis.branch_names,
            strict=True,
        ):
            x_values = None
            x_label = "Distance [m]"
            if analysis.river_km is not None and render_figures:
                x_values = read_map1d_river_km_coordinates(
                    chain,
                    analysis.river_km.file,
                    tolerance_m=analysis.river_km.tolerance_m,
                )
                x_label = "River km"
            if _is_layered_variable(variable):
                if "section" in analysis.views:
                    values, interfaces, section_paths, from_cache = (
                        _read_or_process_section_series(
                            map_path,
                            layout,
                            guard,
                            variable,
                            chain,
                            indices,
                            selected_times,
                            input_fingerprint,
                            project.effective_reprocess(analysis),
                            quantity_context,
                        )
                    )
                    cache_label = "Reused" if from_cache else "Built"
                    messages.append(
                        f"{cache_label} map1d section cache: {variable}/{chain.name}."
                    )
                    (reused_cache_paths if from_cache else cache_paths).extend(
                        section_paths
                    )
                    if render_figures:
                        _render_section_chain(
                            project=project,
                            analysis=analysis,
                            simulation=simulation,
                            map_path=map_path,
                            variable=variable,
                            chain=chain,
                            chain_name=chain_name,
                            chain_title=chain_title,
                            values=values,
                            interfaces=interfaces,
                            selected_times=selected_times,
                            x_values=x_values,
                            x_label=x_label,
                            layout=layout,
                            guard=guard,
                            fingerprint=fingerprint,
                            hooks=hooks,
                            messages=messages,
                            outputs=outputs,
                            reused=reused,
                        )
                else:
                    messages.append(
                        f"map1d skipped {simulation.label}/{chain_name}/{variable}: "
                        "layered variables are rendered only in the section view."
                    )
                    if diagnostic is not None:
                        diagnostic(messages[-1])
                continue
            flat_views = tuple(view for view in analysis.views if view != "section")
            if not flat_views:
                messages.append(
                    f"map1d skipped {simulation.label}/{chain_name}/{variable}: "
                    "the section view needs a layered variable."
                )
                if diagnostic is not None:
                    diagnostic(messages[-1])
                continue
            values, cache_message = _read_or_process_series(
                map_path,
                layout,
                guard,
                variable,
                chain,
                indices,
                selected_times,
                input_fingerprint,
                project.effective_reprocess(analysis),
                quantity_context,
            )
            if cache_message is not None:
                messages.append(cache_message)
            time_cache_paths = tuple(
                map1d_cache_path(
                    layout,
                    variable=variable,
                    chain_name=chain.name,
                    time=time,
                )
                for time in selected_times
            )
            if cache_message is not None and cache_message.startswith(
                "Reused map1d cache:"
            ):
                reused_cache_paths.extend(time_cache_paths)
            else:
                cache_paths.extend(time_cache_paths)
            if not render_figures:
                messages.append(
                    f"map1d processed {simulation.label}/{chain_name}/{variable}."
                )
                if diagnostic is not None:
                    diagnostic(messages[-1])
                continue
            reference_values: np.ndarray | None = None
            difference_target: tuple[OutputLayout, OutputWriteGuard] | None = None
            if any(
                comparison
                in {
                    "difference_simulation",
                    "difference_simulation_time",
                    "difference_simulation_relative",
                }
                for comparison in analysis.comparisons
            ):
                if simulation.label == reference.label:
                    if not analysis.include_reference_in_differences:
                        continue
                    reference_values = values
                    difference_target = (layout, guard)
                else:
                    reference_path, reference_mdu, reference_fallback = (
                        _map_path_for_simulation(reference)
                    )
                    reference_model_input = (
                        read_model_input(reference_mdu)
                        if reference_mdu is not None
                        else None
                    )
                    reference_context = (
                        QuantityContext.from_model_input(reference_model_input)
                        if reference_model_input is not None
                        else QuantityContext()
                    )
                    if reference_fallback is not None:
                        messages.append(reference_fallback)
                    reference_grid = Map1DGrid.from_map(reference_path)
                    reference_times = _read_times(reference_path)
                    reference_indices = _match_time_indices(
                        selected_times,
                        reference_times,
                    )
                    reference_location = _location_for_variable(
                        reference_path,
                        variable,
                    )
                    reference_chain = reference_grid.chain(
                        chain_name,
                        analysis.branches[analysis.branch_names.index(chain_name)],
                        location=reference_location,
                    )
                    if not np.allclose(
                        chain.offsets_m,
                        reference_chain.offsets_m,
                        equal_nan=False,
                    ):
                        raise Map1DProcessError(
                            f"map1d comparison chain coordinates differ for "
                            f"{chain_name!r}."
                        )
                    reference_layout = OutputLayout.for_simulation(
                        reference,
                        project.output,
                    )
                    reference_guard = initialize_output_root(
                        reference_layout,
                        tool_version=__version__,
                        forbidden_roots=project.output.forbidden_roots,
                    )
                    reference_values, reference_message = _read_or_process_series(
                        reference_path,
                        reference_layout,
                        reference_guard,
                        variable,
                        reference_chain,
                        reference_indices,
                        selected_times,
                        map1d_input_fingerprint(
                            map_path=reference_path,
                            mdu_path=reference_mdu,
                            sediment_path=(
                                reference_model_input.mdu.sed_file
                                if reference_model_input is not None
                                else None
                            ),
                        ),
                        project.reprocess,
                        reference_context,
                    )
                    difference_target = (reference_layout, reference_guard)
                    if reference_message is not None:
                        messages.append(reference_message)
            own_offset = _display_offset(map_path, simulation.label, messages)
            reference_offset = (
                own_offset
                if reference.label == simulation.label
                else _display_offset(
                    _map_path_for_simulation(reference)[0], reference.label, messages
                )
            )
            explicit_time_zone = (
                None if project.time_zone is None else str(project.time_zone)
            )
            for comparison in analysis.comparisons:
                if comparison not in {
                    "value",
                    "difference_time",
                    "difference_simulation",
                    "difference_simulation_time",
                    "difference_simulation_relative",
                }:
                    continue
                compared = comparison_values(
                    values,
                    comparison,
                    reference_values=reference_values,
                    reference_initial_values=(
                        None if reference_values is None else reference_values[0]
                    ),
                )
                limit_pairs = _axis_limit_pairs(style, variable, comparison)
                zone = figure_timezone(
                    own_offset=own_offset,
                    reference_offset=reference_offset,
                    explicit_time_zone=explicit_time_zone,
                    compares_simulations=comparison.startswith("difference_simulation"),
                )
                display_times = tuple(time.astimezone(zone) for time in selected_times)
                output_layout, output_guard, output_subject = (
                    layout,
                    guard,
                    simulation.label,
                )
                if comparison.startswith("difference_simulation"):
                    if difference_target is None:
                        raise AssertionError(
                            "Simulation comparisons require a reference simulation."
                        )
                    output_layout, output_guard = difference_target
                    output_subject = difference_subject(
                        simulation.label, reference.label
                    )
                pair_views = tuple(view for view in flat_views if view != "space_time")
                if pair_views:
                    for limit_index, (distance_limits, variable_limits) in enumerate(
                        limit_pairs
                    ):
                        _render_map1d_views(
                            project=project,
                            analysis=analysis,
                            simulation=simulation,
                            variable=variable,
                            chain=chain,
                            chain_name=chain_name,
                            chain_title=chain_title,
                            selected_times=display_times,
                            zone=zone,
                            compared=compared,
                            comparison=comparison,
                            view_names=pair_views,
                            x_values=x_values,
                            x_label=x_label,
                            distance_limits=distance_limits,
                            variable_limits=variable_limits,
                            limit_folder=(
                                None if len(limit_pairs) == 1 else f"l{limit_index + 1}"
                            ),
                            measurements=measurements,
                            layout=output_layout,
                            guard=output_guard,
                            output_subject=output_subject,
                            fingerprint=fingerprint,
                            hooks=hooks,
                            outputs=outputs,
                            reused=reused,
                        )
                if "space_time" in flat_views:
                    space_time_rows = _space_time_triples(
                        time_window_rows(style.time_limits), limit_pairs
                    )
                    for row_index, (
                        window,
                        distance_limits,
                        variable_limits,
                    ) in enumerate(space_time_rows):
                        _render_map1d_space_time(
                            project=project,
                            analysis=analysis,
                            simulation=simulation,
                            variable=variable,
                            chain=chain,
                            chain_name=chain_name,
                            chain_title=chain_title,
                            selected_times=display_times,
                            zone=zone,
                            compared=compared,
                            comparison=comparison,
                            x_values=x_values,
                            x_label=x_label,
                            window=window,
                            distance_limits=distance_limits,
                            variable_limits=variable_limits,
                            limit_folder=(
                                None
                                if len(space_time_rows) == 1
                                else f"l{row_index + 1}"
                            ),
                            layout=output_layout,
                            guard=output_guard,
                            output_subject=output_subject,
                            fingerprint=fingerprint,
                            hooks=hooks,
                            outputs=outputs,
                            reused=reused,
                            messages=messages,
                            diagnostic=diagnostic,
                        )
            messages.append(
                f"map1d processed {simulation.label}/{chain_name}/{variable}."
            )
            if diagnostic is not None:
                diagnostic(messages[-1])
    return Map1DStageResult(
        tuple(outputs),
        tuple(reused),
        tuple(messages),
        tuple(cache_paths),
        tuple(reused_cache_paths),
    )


def _render_map1d_views(
    *,
    project: ProjectConfig,
    analysis: Map1DConfig,
    simulation: SimulationConfig,
    variable: str,
    chain: Map1DChain,
    chain_name: str,
    chain_title: str,
    selected_times: tuple[datetime, ...],
    zone: tzinfo,
    compared: np.ndarray,
    comparison: str,
    view_names: Sequence[str],
    x_values: np.ndarray | None,
    x_label: str,
    distance_limits: tuple[float | None, float | None] | None,
    variable_limits: tuple[float | None, float | None] | None,
    limit_folder: str | None,
    measurements: dict[str, ProfileMeasurement],
    layout: OutputLayout,
    guard: OutputWriteGuard,
    output_subject: str,
    fingerprint: str,
    hooks: HookSet,
    outputs: list[Path],
    reused: list[Path],
) -> None:
    value_label = axis_label(
        get_variable_spec(variable).label_key,
        project.language,
        datum=project.labels.vertical_datum,
        extra_dictionaries=project.labels.extra_dictionaries,
        kind=comparison_label_kind(comparison),
    )
    for view_name in view_names:
        if view_name == "profile":
            for time, row in zip(selected_times, compared, strict=True):
                output_path = _figure_path(
                    layout,
                    output_subject,
                    variable,
                    chain_name,
                    view_name,
                    comparison,
                    time,
                    zone=zone,
                    limit_folder=limit_folder,
                )
                if output_path.exists() and project.replot == "never":
                    reused.append(output_path)
                    continue
                time_label = format_time_label(
                    time,
                    project.effective_figure(analysis).time_format,
                )
                view = create_profile_view(
                    chain,
                    row,
                    variable=variable,
                    figure_config=project.effective_figure(analysis),
                    title=f"{chain_title} - {time_label}",
                    x_label=x_label,
                    y_label=value_label,
                    x_limits=distance_limits,
                    y_limits=variable_limits,
                    x_values=x_values,
                )
                measurement = measurements.get(variable.casefold())
                if measurement is not None and x_values is not None:
                    match = match_profile_measurement(
                        measurement,
                        "val_mean",
                        time,
                        analysis.measurements_time_tolerance,
                    )
                    if match is not None:
                        view.add_overlay(match.river_km, match.values, "Measurements")
                _finalize(
                    view.figure,
                    view.axes,
                    project,
                    analysis,
                    simulation,
                    variable,
                    comparison,
                    view_name,
                    time,
                    output_path,
                    fingerprint,
                    guard,
                    hooks,
                )
                outputs.append(output_path)
        elif view_name == "all_times":
            output_path = _figure_path(
                layout,
                output_subject,
                variable,
                chain_name,
                view_name,
                comparison,
                None,
                zone=zone,
                limit_folder=limit_folder,
            )
            if output_path.exists() and project.replot == "never":
                reused.append(output_path)
                continue
            all_times_view = create_all_times_view(
                chain,
                compared,
                selected_times,
                figure_config=project.effective_figure(analysis),
                title=chain_title,
                x_label=x_label,
                y_label=value_label,
                x_limits=distance_limits,
                y_limits=variable_limits,
                x_values=x_values,
            )
            _finalize(
                all_times_view.figure,
                all_times_view.axes,
                project,
                analysis,
                simulation,
                variable,
                comparison,
                view_name,
                selected_times[0],
                output_path,
                fingerprint,
                guard,
                hooks,
            )
            outputs.append(output_path)


def _space_time_triples(
    time_windows: list[TimeWindow | None],
    limit_pairs: tuple[
        tuple[
            tuple[float | None, float | None] | None,
            tuple[float | None, float | None] | None,
        ],
        ...,
    ],
) -> list[
    tuple[
        TimeWindow | None,
        tuple[float | None, float | None] | None,
        tuple[float | None, float | None] | None,
    ]
]:
    """Zip time windows with (distance, variable) rows, one space-time figure each."""
    try:
        pairs = paired_limits(
            time_windows,
            list(limit_pairs),
            names=("time_limits", "distance_limits and variable_limits"),
        )
    except ValueError as error:
        raise Map1DProcessError(str(error)) from error
    return [(window, distance, variable) for window, (distance, variable) in pairs]


def _render_map1d_space_time(
    *,
    project: ProjectConfig,
    analysis: Map1DConfig,
    simulation: SimulationConfig,
    variable: str,
    chain: Map1DChain,
    chain_name: str,
    chain_title: str,
    selected_times: tuple[datetime, ...],
    zone: tzinfo,
    compared: np.ndarray,
    comparison: str,
    x_values: np.ndarray | None,
    x_label: str,
    window: TimeWindow | None,
    distance_limits: tuple[float | None, float | None] | None,
    variable_limits: tuple[float | None, float | None] | None,
    limit_folder: str | None,
    layout: OutputLayout,
    guard: OutputWriteGuard,
    output_subject: str,
    fingerprint: str,
    hooks: HookSet,
    outputs: list[Path],
    reused: list[Path],
    messages: list[str],
    diagnostic: DiagnosticSink | None,
) -> None:
    """Draw one space-time view for a display window; too few times in it is skipped."""
    value_label = axis_label(
        get_variable_spec(variable).label_key,
        project.language,
        datum=project.labels.vertical_datum,
        extra_dictionaries=project.labels.extra_dictionaries,
        kind=comparison_label_kind(comparison),
    )
    selected_seconds = np.asarray(
        [time.timestamp() for time in selected_times], dtype=np.float64
    )
    mask = time_window_mask(selected_seconds, window)
    window_times = tuple(
        time for time, keep in zip(selected_times, mask, strict=True) if keep
    )
    if len(window_times) < 2:
        if window is None:
            raise Map1DProcessError(
                "map1d space_time views need at least two times for "
                f"{simulation.label}/{chain_name}/{variable}."
            )
        note = (
            f"Skipped map1d space_time for {simulation.label}/{chain_name}/{variable}/"
            f"{comparison}: fewer than two times inside time_limits {window}."
        )
        messages.append(note)
        if diagnostic is not None:
            diagnostic(note)
        return
    output_path = _figure_path(
        layout,
        output_subject,
        variable,
        chain_name,
        "space_time",
        comparison,
        None,
        zone=zone,
        limit_folder=limit_folder,
    )
    if output_path.exists() and project.replot == "never":
        reused.append(output_path)
        return
    space_time_view = create_space_time_view(
        chain,
        compared[mask],
        window_times,
        figure_config=project.effective_figure(analysis),
        colormap=resolve_colormap(comparison),
        colorbar_label=value_label,
        title=chain_title,
        x_label=x_label,
        limits=variable_limits,
        x_limits=distance_limits,
        x_values=x_values,
        symmetric=uses_symmetric_limits(comparison),
    )
    _finalize(
        space_time_view.figure,
        space_time_view.axes,
        project,
        analysis,
        simulation,
        variable,
        comparison,
        "space_time",
        window_times[0],
        output_path,
        fingerprint,
        guard,
        hooks,
    )
    outputs.append(output_path)


def _is_layered_variable(variable: str) -> bool:
    try:
        return "nBedLayers" in get_variable_spec(variable).extra_dims
    except UnknownVariableError:
        return False


def _render_section_chain(
    *,
    project: ProjectConfig,
    analysis: Map1DConfig,
    simulation: SimulationConfig,
    map_path: Path,
    variable: str,
    chain: Map1DChain,
    chain_name: str,
    chain_title: str,
    values: np.ndarray,
    interfaces: np.ndarray,
    selected_times: tuple[datetime, ...],
    x_values: np.ndarray | None,
    x_label: str,
    layout: OutputLayout,
    guard: OutputWriteGuard,
    fingerprint: str,
    hooks: HookSet,
    messages: list[str],
    outputs: list[Path],
    reused: list[Path],
) -> None:
    """Render the section view of one layered variable along one chain."""
    own_offset = _display_offset(map_path, simulation.label, messages)
    zone = figure_timezone(
        own_offset=own_offset,
        reference_offset=own_offset,
        explicit_time_zone=(
            None if project.time_zone is None else str(project.time_zone)
        ),
        compares_simulations=False,
    )
    display_times = tuple(time.astimezone(zone) for time in selected_times)
    for comparison in analysis.comparisons:
        _render_section_views(
            project=project,
            analysis=analysis,
            simulation=simulation,
            variable=variable,
            chain=chain,
            chain_name=chain_name,
            chain_title=chain_title,
            times=display_times,
            zone=zone,
            compared=comparison_values(values, comparison),
            interfaces=interfaces,
            comparison=comparison,
            x_values=x_values,
            x_label=x_label,
            layout=layout,
            guard=guard,
            fingerprint=fingerprint,
            hooks=hooks,
            outputs=outputs,
            reused=reused,
        )


def _render_section_views(
    *,
    project: ProjectConfig,
    analysis: Map1DConfig,
    simulation: SimulationConfig,
    variable: str,
    chain: Map1DChain,
    chain_name: str,
    chain_title: str,
    times: tuple[datetime, ...],
    zone: tzinfo,
    compared: np.ndarray,
    interfaces: np.ndarray,
    comparison: str,
    x_values: np.ndarray | None,
    x_label: str,
    layout: OutputLayout,
    guard: OutputWriteGuard,
    fingerprint: str,
    hooks: HookSet,
    outputs: list[Path],
    reused: list[Path],
) -> None:
    """Draw one section view per limit row and update it for every time."""
    style = project.effective_figure(analysis)
    try:
        figure_limits = [
            (elevation, distance, colour)
            for elevation, (distance, colour) in paired_limits(
                limit_rows(
                    style.elevation_limits,
                    variable,
                    comparison,
                    option="elevation_limits",
                ),
                list(_axis_limit_pairs(style, variable, comparison)),
                names=("elevation_limits", "distance_limits and variable_limits"),
            )
        ]
    except ValueError as error:
        raise Map1DProcessError(str(error)) from error
    value_label = axis_label(
        get_variable_spec(variable).label_key,
        project.language,
        datum=project.labels.vertical_datum,
        extra_dictionaries=project.labels.extra_dictionaries,
        kind=comparison_label_kind(comparison),
    )
    elevation_label = axis_label(
        "elevation",
        project.language,
        datum=project.labels.vertical_datum,
        extra_dictionaries=project.labels.extra_dictionaries,
    )
    colormap = resolve_colormap(comparison)
    views: dict[int, SectionView] = {}
    try:
        for row, (elevation_limits, distance_limits, colour_limits) in enumerate(
            figure_limits
        ):
            limit_folder = None if len(figure_limits) == 1 else f"l{row + 1}"
            for index, time in enumerate(times):
                output_path = _figure_path(
                    layout,
                    simulation.label,
                    variable,
                    chain_name,
                    "section",
                    comparison,
                    time,
                    zone=zone,
                    limit_folder=limit_folder,
                )
                if output_path.exists() and project.replot == "never":
                    reused.append(output_path)
                    continue
                title = f"{chain_title} - {format_time_label(time, style.time_format)}"
                view = views.get(row)
                if view is None:
                    view = create_section_view(
                        chain,
                        interfaces[index],
                        compared[index],
                        colormap=colormap,
                        colorbar_label=value_label,
                        x_label=x_label,
                        y_label=elevation_label,
                        title=title,
                        limits=colour_limits,
                        y_limits=elevation_limits,
                        x_limits=distance_limits,
                        x_values=x_values,
                        symmetric=uses_symmetric_limits(comparison),
                    )
                    views[row] = view
                else:
                    view.update(
                        interfaces[index],
                        compared[index],
                        title=title,
                        limits=colour_limits,
                        y_limits=elevation_limits,
                    )
                _finalize(
                    view.figure,
                    view.axes,
                    project,
                    analysis,
                    simulation,
                    variable,
                    comparison,
                    "section",
                    time,
                    output_path,
                    fingerprint,
                    guard,
                    hooks,
                    close=False,
                )
                outputs.append(output_path)
    finally:
        for view in views.values():
            close_figure(view.figure)


def _read_or_process_series(
    map_path: Path,
    layout: OutputLayout,
    guard: OutputWriteGuard,
    variable: str,
    chain: Map1DChain,
    indices: tuple[int, ...],
    times: tuple[datetime, ...],
    input_fingerprint: str,
    policy: str,
    context: QuantityContext,
) -> tuple[np.ndarray, str | None]:
    cache_paths = tuple(
        map1d_cache_path(
            layout,
            variable=variable,
            chain_name=chain.name,
            time=time,
        )
        for time in times
    )
    expected = tuple(
        map1d_cache_fingerprint(
            input_fingerprint=input_fingerprint,
            variable=variable,
            chain=chain,
            time=time,
        )
        for time in times
    )
    if _may_reuse_cache(policy, cache_paths, f"{variable}/{chain.name}"):
        try:
            values = np.stack(
                tuple(
                    read_map1d_cache(
                        path,
                        expected_fingerprint=fingerprint,
                        expected_size=chain.indices.size,
                    )
                    for path, fingerprint in zip(cache_paths, expected, strict=True)
                ),
                axis=0,
            )
            return values, f"Reused map1d cache: {variable}/{chain.name}."
        except Map1DProcessError:
            pass

    values = read_map1d_quantity_series(
        map_path,
        variable,
        chain,
        indices,
        context=context,
    )
    for row, path, time, fingerprint in zip(
        values,
        cache_paths,
        times,
        expected,
        strict=True,
    ):
        write_map1d_cache(
            path,
            guard,
            values=row,
            chain=chain,
            variable=variable,
            time=time,
            fingerprint=fingerprint,
        )
    return values, f"Built map1d cache: {variable}/{chain.name}."


def _may_reuse_cache(policy: str, cache_paths: tuple[Path, ...], label: str) -> bool:
    """Return whether existing caches may be reused under the reprocess policy."""
    if policy not in {"if_changed", "never", "always"}:
        raise Map1DProcessError(f"Unsupported map1d reprocess policy: {policy!r}.")
    cache_exists = all(path.is_file() for path in cache_paths)
    if policy == "never" and not cache_exists:
        raise Map1DProcessError(
            f"map1d cache is incomplete for {label} and reprocess is 'never'."
        )
    return cache_exists and policy != "always"


def _read_or_process_section_series(
    map_path: Path,
    layout: OutputLayout,
    guard: OutputWriteGuard,
    variable: str,
    chain: Map1DChain,
    indices: tuple[int, ...],
    times: tuple[datetime, ...],
    input_fingerprint: str,
    policy: str,
    context: QuantityContext,
) -> tuple[np.ndarray, np.ndarray, tuple[Path, ...], bool]:
    """Return layered values and interfaces for a chain, reusing caches when allowed.

    Values are cached per variable and the interfaces per chain, so layered
    variables of one chain share their interface files. The last element is True
    when every time slice came from the cache.
    """
    value_paths = tuple(
        map1d_section_cache_path(
            layout,
            variable=variable,
            chain_name=chain.name,
            time=time,
        )
        for time in times
    )
    value_fingerprints = tuple(
        map1d_cache_fingerprint(
            input_fingerprint=input_fingerprint,
            variable=variable,
            chain=chain,
            time=time,
            kind="map1d_section",
        )
        for time in times
    )
    interface_paths = tuple(
        map1d_section_interfaces_cache_path(
            layout,
            chain_name=chain.name,
            time=time,
        )
        for time in times
    )
    interface_fingerprints = tuple(
        map1d_section_interfaces_fingerprint(
            input_fingerprint=input_fingerprint,
            chain=chain,
            time=time,
        )
        for time in times
    )
    cache_paths = value_paths + interface_paths
    if _may_reuse_cache(policy, cache_paths, f"{variable}/{chain.name}"):
        try:
            values = np.stack(
                tuple(
                    read_map1d_section_cache(
                        path,
                        expected_fingerprint=fingerprint,
                        expected_points=chain.indices.size,
                    )
                    for path, fingerprint in zip(
                        value_paths, value_fingerprints, strict=True
                    )
                ),
                axis=0,
            )
            interfaces = np.stack(
                tuple(
                    read_map1d_section_interfaces_cache(
                        path,
                        expected_fingerprint=fingerprint,
                        expected_points=chain.indices.size,
                    )
                    for path, fingerprint in zip(
                        interface_paths, interface_fingerprints, strict=True
                    )
                ),
                axis=0,
            )
            if interfaces.shape[2] != values.shape[2] + 1:
                raise Map1DProcessError(
                    f"map1d section caches disagree on layers: {variable}/{chain.name}."
                )
            return values, interfaces, cache_paths, True
        except (Map1DProcessError, ValueError):
            pass

    values, interfaces = read_map1d_section_series(
        map_path,
        variable,
        chain,
        indices,
        context=context,
    )
    for (
        time_values,
        time_interfaces,
        value_path,
        value_fingerprint,
        interface_path,
        interface_fingerprint,
        time,
    ) in zip(
        values,
        interfaces,
        value_paths,
        value_fingerprints,
        interface_paths,
        interface_fingerprints,
        times,
        strict=True,
    ):
        write_map1d_section_cache(
            value_path,
            guard,
            values=time_values,
            chain=chain,
            variable=variable,
            time=time,
            fingerprint=value_fingerprint,
        )
        write_map1d_section_interfaces_cache(
            interface_path,
            guard,
            interfaces=time_interfaces,
            chain=chain,
            time=time,
            fingerprint=interface_fingerprint,
        )
    return values, interfaces, cache_paths, False


def _read_times(path: Path) -> tuple[datetime, ...]:
    with netCDF4.Dataset(path, mode="r") as dataset:
        if "time" not in dataset.variables:
            raise Map1DProcessError(f"map1d map has no time variable: {path}.")
        variable = dataset.variables["time"]
        units = str(getattr(variable, "units", ""))
        calendar = str(getattr(variable, "calendar", "standard"))
        values = np.asarray(variable[:], dtype=np.float64)
    decoded = tuple(decode_cf_time(value, units, calendar, 0.0) for value in values)
    if any(value is None for value in decoded):
        raise Map1DProcessError(f"map1d map contains undecodable time values: {path}.")
    return tuple(value for value in decoded if value is not None)


def _display_offset(path: Path, label: str, messages: list[str]) -> str:
    """Return a map's UTC offset; without units offset, warn and use UTC."""
    with netCDF4.Dataset(path, mode="r") as dataset:
        units = str(getattr(dataset.variables["time"], "units", ""))
    zone = timezone_from_cf_units(units)
    if zone is None:
        messages.append(
            f"map1d {label}: the time units of {path} have no UTC offset; "
            "figures use UTC."
        )
        return "+00:00"
    return offset_text(zone)


def _map_path_for_simulation(
    simulation: SimulationConfig,
) -> tuple[Path, Path | None, str | None]:
    """Resolve the single 1D map and its MDU, with an explicit discovery fallback."""
    discovered, report = discover_simulation(simulation.path)
    if discovered is not None and discovered.kind is SimulationKind.D3D4:
        raise Map1DProcessError(
            "map1d supports D-Flow FM simulations only; "
            f"{simulation.label!r} is a D3D4 run."
        )
    map_owner: dict[Path, Path | None] = {}
    if discovered is not None and report.is_valid:
        map_owner = {
            path: subrun.mdu.mdu_path
            for subrun in discovered.subruns
            for path in subrun.map_files
        }
        map_files = tuple(map_owner)
        fallback_message = None
    else:
        map_files = tuple(sorted(simulation.path.rglob("*_map.nc")))
        fallback_message = (
            "map1d used the single discovered map file because general simulation "
            "discovery reported model-input issues: "
            + "; ".join(issue.code for issue in report.issues)
        )
    if len(map_files) != 1:
        raise Map1DProcessError(
            "map1d currently requires exactly one unpartitioned map file; "
            f"found {len(map_files)} for {simulation.label!r}."
        )
    return map_files[0], map_owner.get(map_files[0]), fallback_message


def _reference_simulation(project: ProjectConfig) -> SimulationConfig:
    reference = project.reference_simulation
    if isinstance(reference, str):
        for simulation in project.simulations:
            if simulation.label == reference:
                return simulation
        raise Map1DProcessError(f"Unknown reference simulation {reference!r}.")
    try:
        return project.simulations[reference]
    except IndexError as error:
        raise Map1DProcessError(
            f"Reference simulation index {reference} is outside the configured list."
        ) from error


def _axis_limit_pairs(
    style: FigureConfig,
    variable: str,
    comparison: str,
) -> tuple[tuple[LimitRow, LimitRow], ...]:
    """Pair distance and variable rows, one figure each; a single row broadcasts."""
    try:
        return tuple(
            paired_limits(
                limit_rows(
                    style.distance_limits,
                    variable,
                    comparison,
                    option="distance_limits",
                ),
                limit_rows(
                    style.variable_limits,
                    variable,
                    comparison,
                    option="variable_limits",
                ),
                names=("distance_limits", "variable_limits"),
            )
        )
    except ValueError as error:
        raise Map1DProcessError(str(error)) from error


def _match_time_indices(
    requested: tuple[datetime, ...],
    candidates: tuple[datetime, ...],
) -> tuple[int, ...]:
    if not candidates:
        raise Map1DProcessError("Reference map1d simulation has no time outputs.")
    indices = tuple(
        min(
            range(len(candidates)),
            key=lambda index: abs(candidates[index] - requested_time),
        )
        for requested_time in requested
    )
    return indices


def _select_time_indices(
    times: tuple[datetime, ...],
    analysis: Map1DConfig,
) -> tuple[int, ...]:
    selected = analysis.times.at
    if selected == "all":
        return tuple(range(len(times)))
    if selected == "last":
        return (len(times) - 1,)
    if hasattr(selected, "indices"):
        indices = tuple(index - 1 for index in selected.indices)
        if any(index < 0 or index >= len(times) for index in indices):
            raise Map1DProcessError(
                "map1d time index is outside the available outputs."
            )
        return indices
    if isinstance(selected, list):
        result: list[int] = []
        for requested in selected:
            if not isinstance(requested, datetime):
                raise Map1DProcessError(
                    "map1d explicit time selection must use datetimes or indices."
                )
            result.append(
                min(range(len(times)), key=lambda index: abs(times[index] - requested))
            )
        return tuple(dict.fromkeys(result))
    raise Map1DProcessError("map1d time range selection is not implemented yet.")


def _location_for_variable(path: Path, variable: str) -> str:
    try:
        candidates = get_variable_spec(variable).netcdf_candidates
    except UnknownVariableError:
        candidates = (variable,)
    with netCDF4.Dataset(path, mode="r") as dataset:
        edge_candidates = {
            "mesh1d_q1",
            "mesh1d_q1_main",
            "mesh1d_mor_width_u",
            "mesh1d_sbn",
            "mesh1d_sbt",
        }
        if any(
            candidate in edge_candidates and candidate in dataset.variables
            for candidate in candidates
        ):
            return "edge"
    return "node"


def _figure_path(
    layout: OutputLayout,
    simulation_folder: str,
    variable: str,
    chain_name: str,
    view: str,
    comparison: str,
    time: datetime | None,
    *,
    zone: tzinfo,
    limit_folder: str | None = None,
) -> Path:
    folders = [chain_name, quote(comparison, safe="-_."), quote(view, safe="-_.")]
    if limit_folder is not None:
        folders.append(limit_folder)
    return figure_file_path(
        layout,
        prefix=("map1d", simulation_folder),
        variable=variable,
        folders=folders,
        time=time,
        zone=zone,
    )


def _finalize(
    figure: Figure,
    axes: Axes,
    project: ProjectConfig,
    analysis: Map1DConfig,
    simulation: SimulationConfig,
    variable: str,
    comparison: str,
    view_name: str,
    time: datetime,
    output_path: Path,
    fingerprint: str,
    guard: OutputWriteGuard,
    hooks: HookSet,
    close: bool = True,
) -> None:
    context = FigureContext(
        analysis="map1d",
        view=view_name,
        comparison=comparison,
        variable=variable,
        simulation=simulation.label,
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
        language=project.language,
        output_path=output_path,
    )
    finalize_figure(
        figure,
        context,
        project.effective_figure(analysis),
        hooks,
        get_figure_writer("png"),
        metadata={"figure_fingerprint": fingerprint},
        guard=guard,
        close=close,
    )
