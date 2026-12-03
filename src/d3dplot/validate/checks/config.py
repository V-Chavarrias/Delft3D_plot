# SPDX-License-Identifier: GPL-3.0-or-later
"""Static project-configuration validation checks."""

from __future__ import annotations

import os
from pathlib import Path
from typing import Any

from pydantic import ValidationError
from pydantic_core import ErrorDetails

from d3dplot.analyses.his.config import HisConfig
from d3dplot.analyses.map1d.config import Map1DConfig
from d3dplot.analyses.profile.config import ProfileConfig
from d3dplot.analyses.profile.limits import (
    LimitRow,
    limit_rows,
    paired_limits,
    time_window_rows,
)
from d3dplot.analyses.river_km_statistics.config import RiverKmStatisticsConfig
from d3dplot.config.figure import FigureConfig, TimeLimitError
from d3dplot.config.project import ProjectConfig
from d3dplot.store.guard import OutputWriteGuard
from d3dplot.store.layout import OUTPUT_MARKER_NAME, resolve_output_root
from d3dplot.validate.report import ValidationIssue, ValidationReport

_ANALYSIS_DISCRIMINATOR_VALUES = {"map2d", "river_km_statistics"}


def validate_config(data: object) -> tuple[ProjectConfig | None, ValidationReport]:
    """Validate raw configuration data and collect schema and static issues."""
    try:
        config = ProjectConfig.model_validate(data)
    except ValidationError as error:
        issues = tuple(_schema_issue(detail, data=data) for detail in error.errors())
        return None, ValidationReport(issues)

    return config, validate_project_config(config)


def _schema_issue(detail: ErrorDetails, *, data: object) -> ValidationIssue:
    if isinstance(detail.get("ctx", {}).get("error"), TimeLimitError):
        return ValidationIssue(
            code="V-CFG-007",
            level="error",
            location=_format_location(detail["loc"], data=data),
            message=detail["msg"],
            hint=(
                "Use timezone-aware ISO datetimes with start before end, or null for "
                "an open end."
            ),
        )
    return ValidationIssue(
        code="V-CFG-001",
        level="error",
        location=_format_location(detail["loc"], data=data),
        message=detail["msg"],
        hint="Correct the value at this location or remove unsupported fields.",
    )


def validate_project_config(config: ProjectConfig) -> ValidationReport:
    """Run static checks that require a structurally valid project config."""
    issues: list[ValidationIssue] = []
    _check_reference_simulation(config, issues)
    _check_simulation_labels_and_output_roots(config, issues)
    _check_limit_rows(config, issues)
    _check_limit_coverage(config, issues)
    _check_grain_size_fraction_selections(config, issues)
    return ValidationReport(tuple(issues))


def _check_grain_size_fraction_selections(
    config: ProjectConfig, issues: list[ValidationIssue]
) -> None:
    from d3dplot.analyses.map2d.config import Map2DConfig
    from d3dplot.analyses.river_km_statistics.config import RiverKmStatisticsConfig
    from d3dplot.variables.context import QuantityRequest
    from d3dplot.variables.engine import grain_size_selection_issue
    from d3dplot.variables.registry import UnknownVariableError, get_variable_spec

    for index, analysis in enumerate(config.analyses):
        if not isinstance(
            analysis, (Map2DConfig, RiverKmStatisticsConfig, ProfileConfig)
        ):
            continue
        fractions = (
            None if isinstance(analysis.fractions, str) else tuple(analysis.fractions)
        )
        for variable in analysis.variables:
            try:
                spec = get_variable_spec(variable)
            except UnknownVariableError:
                continue
            issue = grain_size_selection_issue(
                spec,
                QuantityRequest(
                    variable,
                    fractions=fractions,
                    sum_fractions=analysis.sum_fractions,
                ),
                location=f"analyses[{index}].variables",
            )
            if issue is not None:
                issues.append(issue)


def _format_location(
    parts: tuple[str | int, ...],
    *,
    data: object = None,
) -> str:
    if not parts:
        return "$"

    if (
        isinstance(data, dict)
        and len(parts) == 2
        and parts[0] == "analyses"
        and isinstance(parts[1], str)
        and isinstance(data.get("analyses"), list)
    ):
        matching_indices = tuple(
            index
            for index, analysis in enumerate(data["analyses"])
            if isinstance(analysis, dict) and parts[1] in analysis
        )
        if len(matching_indices) == 1:
            parts = ("analyses", matching_indices[0], parts[1])

    location = ""
    for index, part in enumerate(parts):
        if (
            index >= 2
            and parts[index - 2] == "analyses"
            and isinstance(parts[index - 1], int)
            and isinstance(part, str)
            and part in _ANALYSIS_DISCRIMINATOR_VALUES
        ):
            continue
        if isinstance(part, int):
            location += f"[{part}]"
        else:
            if location:
                location += "."
            location += part
    return location


def _check_reference_simulation(
    config: ProjectConfig,
    issues: list[ValidationIssue],
) -> None:
    reference = config.reference_simulation
    if isinstance(reference, int):
        if 0 <= reference < len(config.simulations):
            return
        message = (
            f"Reference simulation index {reference} is outside the configured "
            f"range 0..{len(config.simulations) - 1}."
        )
    else:
        if any(simulation.label == reference for simulation in config.simulations):
            return
        message = f"Reference simulation label {reference!r} was not found."

    issues.append(
        ValidationIssue(
            code="V-CFG-002",
            level="error",
            location="reference_simulation",
            message=message,
            hint="Use a configured simulation label or a valid zero-based index.",
        )
    )


def _check_simulation_labels_and_output_roots(
    config: ProjectConfig,
    issues: list[ValidationIssue],
) -> None:
    seen_labels: dict[str, int] = {}
    seen_roots: dict[str, tuple[int, str]] = {}

    for index, simulation in enumerate(config.simulations):
        previous_label = seen_labels.get(simulation.label)
        if previous_label is not None:
            issues.append(
                ValidationIssue(
                    code="V-CFG-003",
                    level="error",
                    location=f"simulations[{index}].label",
                    message=(
                        f"Simulation label {simulation.label!r} duplicates "
                        f"simulations[{previous_label}].label."
                    ),
                    hint="Give every simulation a unique label.",
                )
            )
        else:
            seen_labels[simulation.label] = index

        try:
            output_root = resolve_output_root(
                simulation.path,
                simulation.label,
                project_output_root=config.output.root,
                simulation_output_dir=simulation.output_dir,
            )
        except (OSError, RuntimeError, ValueError) as error:
            _append_output_root_issue(
                config,
                index,
                f"Could not resolve the output root: {error}",
                issues,
            )
            continue
        output_key = os.path.normcase(str(output_root))
        previous_root = seen_roots.get(output_key)
        if previous_root is not None:
            previous_index, previous_name = previous_root
            issues.append(
                ValidationIssue(
                    code="V-CFG-003",
                    level="error",
                    location=f"simulations[{index}]",
                    message=(
                        f"Resolved output root {str(output_root)!r} is also used by "
                        f"simulations[{previous_index}] ({previous_name!r})."
                    ),
                    hint=(
                        "Assign a distinct simulations[*].output_dir to each "
                        "simulation, or omit output.root."
                    ),
                )
            )
        else:
            seen_roots[output_key] = (index, simulation.label)

        problem = _output_root_problem(config, output_root)
        if problem is not None:
            _append_output_root_issue(config, index, problem, issues)


def _output_root_problem(
    config: ProjectConfig,
    output_root: Path,
) -> str | None:
    try:
        guard = OutputWriteGuard(output_root, config.output.forbidden_roots)
        guard.validate_root_location()
    except RuntimeError as error:
        return str(error)

    if output_root.exists():
        if not output_root.is_dir():
            return f"Output root is not a directory: {output_root}"
        marker = output_root / OUTPUT_MARKER_NAME
        if marker.is_symlink():
            return f"Output marker cannot be a symlink: {marker}"
        if marker.exists() and not marker.is_file():
            return f"Output marker is not a regular file: {marker}"
        try:
            if not marker.exists() and any(output_root.iterdir()):
                return f"Refusing non-empty unmarked output root: {output_root}"
        except OSError as error:
            return f"Could not inspect output root {output_root}: {error}"
        writable_location = output_root
    else:
        writable_location = output_root.parent
        while not writable_location.exists():
            parent = writable_location.parent
            if parent == writable_location:
                break
            writable_location = parent
        if not writable_location.is_dir():
            return f"No existing directory can contain output root {output_root}."

    if not os.access(writable_location, os.W_OK):
        return f"Output root is not writable: {output_root}"
    return None


def _append_output_root_issue(
    config: ProjectConfig,
    index: int,
    message: str,
    issues: list[ValidationIssue],
) -> None:
    simulation = config.simulations[index]
    if simulation.output_dir is not None:
        location = f"simulations[{index}].output_dir"
    elif config.output.root is not None:
        location = "output.root"
    else:
        location = f"simulations[{index}].path"
    issues.append(
        ValidationIssue(
            code="V-OUT-041",
            level="error",
            location=location,
            message=message,
            hint=(
                "Choose a writable output location outside output.forbidden_roots "
                "and use a new or empty d3dplot folder."
            ),
        )
    )


_PAIRING_HINT = "Use one row for every figure, or one row per figure in both options."
_RIVER_KM_DISTANCE_VIEWS = frozenset({"profile", "profile_all_times", "space_time"})


class _LimitRowPairing:
    """Pairs limit rows as the figures pair them and reports mismatches per code."""

    def __init__(self, location: str) -> None:
        self._location = location
        self._mismatches: dict[tuple[str, str, str, int, int], list[str]] = {}

    def rows(
        self, configured: object, option: str, variable: str, comparison: str
    ) -> list[LimitRow]:
        return limit_rows(configured, variable, comparison, option=option)

    def pair(
        self,
        code: str,
        first_name: str,
        first_rows: list[Any],
        second_name: str,
        second_rows: list[Any],
        label: str,
    ) -> list[tuple[Any, Any]] | None:
        try:
            return paired_limits(
                first_rows, second_rows, names=(first_name, second_name)
            )
        except ValueError:
            key = (code, first_name, second_name, len(first_rows), len(second_rows))
            self._mismatches.setdefault(key, []).append(label)
            return None

    def report(self, issues: list[ValidationIssue]) -> None:
        for (
            code,
            first_name,
            second_name,
            first_count,
            second_count,
        ), labels in self._mismatches.items():
            issues.append(
                ValidationIssue(
                    code=code,
                    level="error",
                    location=self._location,
                    message=(
                        f"{first_name} has {first_count} row(s) and {second_name} has "
                        f"{second_count} row(s) for {', '.join(labels)}; they need the "
                        "same number of rows, or one row."
                    ),
                    hint=_PAIRING_HINT,
                )
            )


def _check_limit_rows(
    config: ProjectConfig,
    issues: list[ValidationIssue],
) -> None:
    """Limit rows must pair as the figures pair them (V-CFG-004, -005 and -008)."""
    for index, analysis in enumerate(config.analyses):
        location = f"analyses[{index}].figure"
        figure = config.effective_figure(analysis)
        pairing = _LimitRowPairing(location=location)
        try:
            if isinstance(analysis, ProfileConfig):
                _pair_profile_rows(analysis, figure, pairing)
            elif isinstance(analysis, HisConfig):
                _pair_his_rows(analysis, figure, pairing)
            elif isinstance(analysis, Map1DConfig):
                _pair_map1d_rows(analysis, figure, pairing)
            elif isinstance(analysis, RiverKmStatisticsConfig):
                _pair_river_km_rows(analysis, figure, pairing)
        except ValueError as error:
            issues.append(
                ValidationIssue(
                    code="V-CFG-004",
                    level="error",
                    location=location,
                    message=str(error),
                    hint=(
                        "Use a list of rows, or a dictionary keyed by variable "
                        "and comparison."
                    ),
                )
            )
        pairing.report(issues)


def _pair_distance_colour(
    pairing: _LimitRowPairing,
    figure: FigureConfig,
    variable: str,
    comparison: str,
    label: str,
) -> list[tuple[Any, Any]] | None:
    """Distance rows pair with variable rows: the x axis and colour of a view."""
    distance_rows = pairing.rows(
        figure.distance_limits, "distance_limits", variable, comparison
    )
    colour_rows = pairing.rows(
        figure.variable_limits, "variable_limits", variable, comparison
    )
    return pairing.pair(
        "V-CFG-004",
        "distance_limits",
        distance_rows,
        "variable_limits",
        colour_rows,
        label,
    )


def _pair_space_time(
    pairing: _LimitRowPairing,
    figure: FigureConfig,
    variable: str,
    label: str,
) -> None:
    """Time windows pair with the distance and colour rows, one figure each (D144)."""
    pairs = _pair_distance_colour(pairing, figure, variable, "value", label)
    _pair_time_windows(
        pairing,
        figure,
        pairs,
        "distance_limits and variable_limits",
        label,
    )


def _pair_time_windows(
    pairing: _LimitRowPairing,
    figure: FigureConfig,
    rows: list[Any] | None,
    second_name: str,
    label: str,
) -> None:
    if rows is None:
        return
    pairing.pair(
        "V-CFG-008",
        "time_limits",
        time_window_rows(figure.time_limits),
        second_name,
        rows,
        label,
    )


def _pair_profile_rows(
    analysis: ProfileConfig,
    figure: FigureConfig,
    pairing: _LimitRowPairing,
) -> None:
    for variable in analysis.variables:
        for comparison in analysis.comparisons:
            label = f"{variable} ({comparison})"
            if "profile" in analysis.views:
                _pair_distance_colour(
                    pairing, figure, variable, comparison, f"profile {label}"
                )
            if "section" in analysis.views:
                _pair_profile_section(
                    pairing, figure, variable, comparison, f"section {label}"
                )
        if "space_time" in analysis.views:
            _pair_space_time(pairing, figure, variable, f"space_time {variable}")


def _pair_profile_section(
    pairing: _LimitRowPairing,
    figure: FigureConfig,
    variable: str,
    comparison: str,
    label: str,
) -> None:
    """Section figures pair elevation with colour rows, then distance with them."""
    elevation_rows = pairing.rows(
        figure.elevation_limits, "elevation_limits", variable, comparison
    )
    colour_rows = pairing.rows(
        figure.variable_limits, "variable_limits", variable, comparison
    )
    elevation_colour = pairing.pair(
        "V-CFG-005",
        "elevation_limits",
        elevation_rows,
        "variable_limits",
        colour_rows,
        label,
    )
    if elevation_colour is None:
        return
    distance_rows = pairing.rows(
        figure.distance_limits, "distance_limits", variable, comparison
    )
    pairing.pair(
        "V-CFG-004",
        "distance_limits",
        distance_rows,
        "elevation_limits and variable_limits",
        elevation_colour,
        label,
    )


def _pair_his_rows(
    analysis: HisConfig,
    figure: FigureConfig,
    pairing: _LimitRowPairing,
) -> None:
    for variable in analysis.variables:
        if "line" in analysis.views:
            for comparison in analysis.comparisons:
                colour_rows = pairing.rows(
                    figure.variable_limits, "variable_limits", variable, comparison
                )
                _pair_time_windows(
                    pairing,
                    figure,
                    colour_rows,
                    "variable_limits",
                    f"line {variable} ({comparison})",
                )
        if "x_t" in analysis.views:
            _pair_space_time(pairing, figure, variable, f"x_t {variable}")


def _pair_map1d_rows(
    analysis: Map1DConfig,
    figure: FigureConfig,
    pairing: _LimitRowPairing,
) -> None:
    for variable in analysis.variables:
        for comparison in analysis.comparisons:
            label = f"{variable} ({comparison})"
            pairs = _pair_distance_colour(pairing, figure, variable, comparison, label)
            if pairs is None:
                continue
            if "section" in analysis.views:
                elevation_rows = pairing.rows(
                    figure.elevation_limits, "elevation_limits", variable, comparison
                )
                pairing.pair(
                    "V-CFG-005",
                    "elevation_limits",
                    elevation_rows,
                    "distance_limits and variable_limits",
                    pairs,
                    f"section {label}",
                )
            if "space_time" in analysis.views:
                _pair_time_windows(
                    pairing,
                    figure,
                    pairs,
                    "distance_limits and variable_limits",
                    f"space_time {label}",
                )


def _pair_river_km_rows(
    analysis: RiverKmStatisticsConfig,
    figure: FigureConfig,
    pairing: _LimitRowPairing,
) -> None:
    if not _RIVER_KM_DISTANCE_VIEWS.intersection(analysis.views):
        return
    for variable in analysis.variables:
        for comparison in analysis.comparisons:
            _pair_distance_colour(
                pairing, figure, variable, comparison, f"{variable} ({comparison})"
            )


def _check_limit_coverage(
    config: ProjectConfig,
    issues: list[ValidationIssue],
) -> None:
    """Dictionary-form limits without an entry use automatic limits; say so."""
    for index, analysis in enumerate(config.analyses):
        if not isinstance(analysis, ProfileConfig):
            continue
        figure = config.effective_figure(analysis)
        options: list[tuple[str, object]] = []
        if {"profile", "section"} & set(analysis.views):
            options.append(("variable_limits", figure.variable_limits))
        if "section" in analysis.views:
            options.append(("elevation_limits", figure.elevation_limits))
        for option, configured in options:
            if not isinstance(configured, dict):
                continue
            missing: list[str] = []
            for variable in analysis.variables:
                variable_limits = configured.get(variable)
                if variable_limits is None:
                    missing.append(variable)
                    continue
                missing.extend(
                    f"{variable} ({comparison})"
                    for comparison in analysis.comparisons
                    if comparison not in variable_limits
                )
            if missing:
                issues.append(
                    ValidationIssue(
                        code="V-CFG-006",
                        level="warning",
                        location=f"analyses[{index}].figure.{option}",
                        message=(
                            f"{option} has no entry for {', '.join(missing)}; "
                            "automatic limits are used for them."
                        ),
                        hint=(
                            "Add the missing variable and comparison, or use a flat "
                            "list to apply the same rows to every variable."
                        ),
                    )
                )
