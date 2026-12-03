# SPDX-License-Identifier: GPL-3.0-or-later
"""Figure styling and shared map-view configuration."""

from __future__ import annotations

from datetime import UTC, date, datetime
from pathlib import Path
from typing import Any, Literal, TypeAlias

from pydantic import (
    Field,
    PositiveFloat,
    PositiveInt,
    ValidationInfo,
    field_validator,
    model_validator,
)

from d3dplot.config.base import ConfigModel, reject_unimplemented_fields

AxisLimit: TypeAlias = tuple[float | None, float | None]
AxisLimits: TypeAlias = list[AxisLimit] | dict[str, dict[str, list[AxisLimit]]]
ColorLimitSet: TypeAlias = AxisLimit | None
ColorLimits: TypeAlias = dict[str, dict[str, list[ColorLimitSet]]]
TimeLimit: TypeAlias = tuple[datetime | None, datetime | None]
Extent: TypeAlias = tuple[float, float, float, float]

_RENAMED_LIMIT_OPTIONS: dict[str, str] = {
    "x_limits": (
        "figure.x_limits was renamed: use figure.distance_limits "
        "(distance or river-km axes) (D143)"
    ),
    "y_limits": (
        "figure.y_limits was renamed: use figure.variable_limits "
        "(line and space-time views) or figure.elevation_limits "
        "(section views) (D143)"
    ),
    "color_limits": (
        "figure.color_limits was renamed: use figure.variable_limits "
        "(colour scale of maps, sections and space-time views) (D143)"
    ),
}


class TimeLimitError(ValueError):
    """A time_limits row that is naive or whose start is not before its end."""


def _default_formats() -> list[Literal["png"]]:
    return ["png"]


class DaysSinceColorLimits(ConfigModel):
    """Set automatic limits from a date-relative time window."""

    days_since: date = Field(description="Date from which limits are calculated.")


ColorLimitsMode: TypeAlias = Literal["fixed"] | DaysSinceColorLimits


class ExtentsAlongRiverKmConfig(ConfigModel):
    """Generate map windows around points in a river-km file."""

    file: Path = Field(description="River-km file containing window centres.")
    window_x_m: PositiveFloat = Field(
        description="Half-width of each window in metres."
    )
    window_y_m: PositiveFloat = Field(
        description="Half-height of each window in metres."
    )


class RiverKmLabelsConfig(ConfigModel):
    """Draw river-km labels from a river-km file."""

    file: Path = Field(description="River-km file containing label locations.")
    color: str = Field(default="cyan", description="Text color for river-km labels.")


class BackgroundTilesConfig(ConfigModel):
    """Configure an optional background-tile provider."""

    provider: str = Field(
        default="Esri.WorldImagery",
        description="Contextily provider name.",
    )


class MapViewConfig(ConfigModel):
    """Map settings shared by map2d and river-km diagnostic figures."""

    variable_limits: ColorLimits | None = Field(
        default=None,
        description=(
            "Per-variable and per-comparison colour-limit sets; null is automatic."
        ),
    )
    variable_limits_mode: ColorLimitsMode = Field(
        default="fixed",
        description="Use fixed limits or calculate them relative to a date.",
    )
    colormap: str | dict[str, str] | None = Field(
        default=None,
        description=(
            "Matplotlib colormap name, optionally keyed by variable; null picks "
            "the convention colormap for the comparison (plotting/colormaps.py)."
        ),
    )
    render: Literal["polygons", "raster", "auto"] = Field(
        default="auto",
        description="Map drawing method; auto selects raster mode for dense views.",
    )
    aspect: Literal["equal", "auto"] = Field(
        default="auto",
        description="Map axes aspect ratio.",
    )
    extents: list[Extent] | None = Field(
        default=None,
        description="Explicit [xmin, xmax, ymin, ymax] windows; null means full model.",
    )
    extents_along_river_km: ExtentsAlongRiverKmConfig | None = Field(
        default=None,
        description="Windows centred on points from a river-km file.",
    )
    river_km_labels: RiverKmLabelsConfig | None = Field(
        default=None,
        description="River-km labels, using a file independent of the window file.",
    )
    land_boundaries: list[Path] = Field(
        default_factory=list,
        description="Land-boundary inputs in .ldb format.",
    )
    background_tiles: BackgroundTilesConfig | Literal[False] = Field(
        default=False,
        description="Optional background tiles, or false to disable them.",
    )
    fixed_weirs: Literal["none", "input", "snapped"] = Field(
        default="none",
        description="Not implemented in v1; setting it is rejected.",
    )
    fixed_weirs_color: str = Field(
        default="black",
        description="Color used for fixed-weir overlays.",
    )

    @model_validator(mode="after")
    def reject_unimplemented(self) -> MapViewConfig:
        reject_unimplemented_fields(self, ["fixed_weirs"])
        return self

    @field_validator("extents")
    @classmethod
    def validate_extents(cls, value: list[Extent] | None) -> list[Extent] | None:
        if value is None:
            return None
        for xmin, xmax, ymin, ymax in value:
            if xmin >= xmax or ymin >= ymax:
                raise ValueError("each extent must have increasing x and y bounds")
        return value


class FigureConfig(ConfigModel):
    """Global or analysis-level figure style and line-plot settings."""

    font_size: PositiveFloat = Field(
        default=10.0,
        description="Base font size in points.",
    )
    font_family: str = Field(
        default="DejaVu Sans",
        description="Matplotlib font family.",
    )
    size_cm: tuple[PositiveFloat, PositiveFloat] = Field(
        default=(16.0, 10.0),
        description="Figure width and height in centimetres.",
    )
    dpi: PositiveInt = Field(
        default=150, description="Output resolution in dots per inch."
    )
    time_format: str = Field(
        default="yyyy-mm-dd HH:MM",
        description=(
            "Time format used in figure titles. Supports yyyy, mm, dd, HH, "
            "MM, ss tokens or Python strftime directives."
        ),
    )
    formats: list[Literal["png"]] = Field(
        default_factory=_default_formats,
        min_length=1,
        description="Output formats supported by the v1 writer registry.",
    )
    hooks_mode: Literal["per_image", "rebuild"] = Field(
        default="rebuild",
        description="Rebuild hooked figures by default; per_image snapshots changes.",
    )
    variable_limits: ColorLimits | list[ColorLimitSet] | None = Field(
        default=None,
        description=(
            "Limits of the plotted variable: the vertical axis of line views and the "
            "colour scale of maps, section and space-time views. One set per figure, "
            "or per variable and comparison; null is automatic."
        ),
    )
    elevation_limits: AxisLimits | None = Field(
        default=None,
        description="Elevation-axis limits of section views, one pair per figure.",
    )
    distance_limits: AxisLimits | None = Field(
        default=None,
        description="Distance or river-km axis limits, one pair per figure.",
    )
    time_limits: list[TimeLimit] | None = Field(
        default=None,
        description=(
            "Display windows [start, end] on time axes, one figure per row; "
            "UTC-aware ISO datetimes, null for an open end."
        ),
    )
    show_initial: bool = Field(
        default=False,
        description="Whether profile plots include the initial time.",
    )
    staircase: bool = Field(
        default=False,
        description="Draw line plots as staircases.",
    )
    markers: bool = Field(default=False, description="Draw markers on line plots.")
    x_reversed: bool = Field(default=False, description="Reverse the line-plot x-axis.")
    legend_labels: dict[str, str] = Field(
        default_factory=dict,
        description="User-provided replacements for legend labels.",
    )
    display_name: str | None = Field(
        default=None,
        description="Not implemented in v1; setting it is rejected.",
    )
    display_scale: float = Field(
        default=1.0,
        description="Scale factor applied to displayed values.",
    )

    @model_validator(mode="before")
    @classmethod
    def reject_renamed_limit_options(cls, data: Any) -> Any:
        if isinstance(data, dict):
            for old_name, message in _RENAMED_LIMIT_OPTIONS.items():
                if old_name in data:
                    raise ValueError(message)
        return data

    @model_validator(mode="after")
    def reject_unimplemented(self) -> FigureConfig:
        reject_unimplemented_fields(self, ["display_name"])
        return self

    @field_validator("time_limits")
    @classmethod
    def validate_time_limits(
        cls, value: list[TimeLimit] | None
    ) -> list[TimeLimit] | None:
        """Store bounds in UTC; naive or inverted windows cannot be displayed."""
        if value is None:
            return None
        rows: list[TimeLimit] = []
        for start, end in value:
            for bound in (start, end):
                if bound is not None and bound.utcoffset() is None:
                    raise TimeLimitError(
                        "time_limits datetimes must be timezone-aware, for example "
                        "2021-01-01T00:00:00+00:00."
                    )
            if start is not None and end is not None and start >= end:
                raise TimeLimitError("each time_limits row must have start before end.")
            rows.append(
                (
                    None if start is None else start.astimezone(UTC),
                    None if end is None else end.astimezone(UTC),
                )
            )
        return rows

    @field_validator(
        "variable_limits", "distance_limits", "elevation_limits", "time_limits"
    )
    @classmethod
    def reject_empty_limit_rows(cls, value: object, info: ValidationInfo) -> object:
        """An empty row list would silently produce no figures."""
        if isinstance(value, list) and not value:
            raise ValueError(
                f"{info.field_name} must have at least one row; "
                "use null for automatic limits."
            )
        if isinstance(value, dict):
            for variable, comparisons in value.items():
                for comparison, rows in comparisons.items():
                    if not rows:
                        raise ValueError(
                            f"{info.field_name}.{variable}.{comparison} must have at "
                            "least one row; use null for automatic limits."
                        )
        return value
