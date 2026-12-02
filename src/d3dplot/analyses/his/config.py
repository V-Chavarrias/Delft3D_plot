# SPDX-License-Identifier: GPL-3.0-or-later
"""Configuration model for the HIS station time-series analysis (D132)."""

from __future__ import annotations

from datetime import timedelta
from pathlib import Path
from typing import Literal, TypeAlias

from pydantic import Field, StrictInt, field_validator, model_validator

from d3dplot.config.analysis import AnalysisConfigBase
from d3dplot.config.base import ConfigModel, Duration, FixedUTCOffset
from d3dplot.config.selections import LayersSelection

HisView: TypeAlias = Literal["line", "all_stations", "convergence", "x_t"]
HisFilter: TypeAlias = Literal["none", "godin"]

_SUPPORTED_COMPARISONS = frozenset({"value", "difference_simulation"})


class HisMeasurementsConfig(ConfigModel):
    """Measured station series overlaid on the value and all-stations figures."""

    catalogue: Path = Field(
        description=(
            "CSV catalogue with columns station, variable, file, factor and optional "
            "layer. Each file has time and value columns. Relative paths are resolved "
            "from the working directory, as for map measurements."
        ),
    )
    time_zone: FixedUTCOffset | None = Field(
        default=None,
        description=(
            "Offset for naive measurement times, for example '+01:00'. Defaults to "
            "the project's time_zone, then UTC."
        ),
    )


class HisConfig(AnalysisConfigBase):
    """Station time series of D-Flow FM HIS output and D3D4 trih files."""

    analysis: Literal["his"] = Field(
        default="his",
        description="Discriminator identifying the HIS analysis.",
    )
    locations: Literal["all"] | list[StrictInt | str] = Field(
        default_factory=list,
        description=(
            "Locations to plot: 'all', or a list of exact names or, for stations, "
            "one-based indices. A location can be an observation station, a "
            "structure, a cross-section or a lateral of a Flow FM HIS file. Names "
            "must be unique across kinds."
        ),
    )
    variables: list[str] = Field(
        default_factory=list,
        description=(
            "Variables to plot for each location, for example water_level, "
            "discharge, crest_level or gate_height. A named location without a "
            "requested variable is an error; with 'all', the location is skipped "
            "and the .dia file notes it. Stations: water_level, water_depth, "
            "salinity, velocity_magnitude (FM); cross-sections: discharge, area, "
            "velocity; structures: discharge and crest_level, plus gate_height "
            "(general_structure) or flow_through_height (gategen); laterals: "
            "prescribed_discharge, realized_discharge."
        ),
    )
    views: list[HisView] = Field(
        default=["line"],
        min_length=1,
        description=(
            "HIS views to generate. 'line' draws one figure per location, variable "
            "and comparison, with one line per simulation. 'all_stations' draws one "
            "figure per simulation and variable with one line per station. "
            "'convergence' draws the standard deviation of each station's raw values "
            "over the last convergence_time, one line per simulation, in the "
            "reference simulation folder. 'x_t' draws a river-km by time colour "
            "figure per simulation and variable, using river_km_file. Structures, "
            "cross-sections and laterals use the 'line' view only."
        ),
    )
    vertical: Literal["all"] | LayersSelection = Field(
        default="all",
        description=(
            "'all' or 'layers: [...]'. Layers are one-based and counted from the "
            "bottom of the stored layer axis. A variable with one layer has layer 1 "
            "only."
        ),
    )
    filter: HisFilter = Field(
        default="none",
        description=(
            "'godin' applies the Godin tidal filter (24 h, 24 h, 25 h running means) "
            "to values before plotting. Filtered lines are drawn over the raw lines."
        ),
    )
    measurements: HisMeasurementsConfig | None = Field(
        default=None,
        description="Measured station series to overlay in black.",
    )
    convergence_time: Duration = Field(
        default=timedelta(hours=1),
        description=(
            "Window before each simulation's final time over which the standard "
            "deviation of the raw station values is taken for the convergence view."
        ),
    )
    river_km_file: Path | None = Field(
        default=None,
        description=(
            "River-km point file. Each station takes the river km of its nearest "
            "point for the x_t view. Required when x_t is in views; the accuracy is "
            "that of the file's point spacing. Relative paths are resolved from the "
            "working directory."
        ),
    )

    @field_validator("locations")
    @classmethod
    def validate_locations(
        cls, value: Literal["all"] | list[StrictInt | str]
    ) -> Literal["all"] | list[StrictInt | str]:
        if isinstance(value, str):
            return value
        locations: list[StrictInt | str] = []
        for location in value:
            if isinstance(location, int):
                if location < 1:
                    raise ValueError("Station indices are one-based and at least 1.")
                locations.append(location)
            else:
                name = location.strip()
                if not name:
                    raise ValueError("Location names must be non-empty.")
                locations.append(name)
        if len(set(locations)) != len(locations):
            raise ValueError("Locations must be unique.")
        return locations

    @field_validator("variables")
    @classmethod
    def validate_variables(cls, value: list[str]) -> list[str]:
        names = [name.strip() for name in value]
        if any(not name for name in names):
            raise ValueError("Variable names must be non-empty.")
        if len(set(names)) != len(names):
            raise ValueError("Variables must be unique.")
        return names

    @model_validator(mode="after")
    def validate_his_options(self) -> HisConfig:
        if not self.locations:
            raise ValueError("HIS needs locations.")
        if not self.variables:
            raise ValueError("HIS needs variables.")
        unsupported = [
            comparison
            for comparison in self.comparisons
            if comparison not in _SUPPORTED_COMPARISONS
        ]
        if unsupported:
            raise ValueError(
                "HIS analysis supports the 'value' and 'difference_simulation' "
                f"comparisons; got {unsupported}."
            )
        if self.time_matching != "reference":
            raise ValueError(
                "HIS analysis compares simulations on the reference times only; "
                "time_matching: own is not supported."
            )
        if self.times.at != "all":
            raise ValueError("HIS analysis supports times.at: all only.")
        if self.fractions != "all":
            raise ValueError("HIS analysis does not support fractions.")
        if self.sum_fractions:
            raise ValueError("HIS analysis does not support sum_fractions.")
        if "x_t" in self.views and self.river_km_file is None:
            raise ValueError("The HIS x_t view needs river_km_file.")
        if "convergence" in self.views and self.convergence_time <= timedelta(0):
            raise ValueError("HIS convergence_time must be positive.")
        return self
