# SPDX-License-Identifier: GPL-3.0-or-later
"""Project-level configuration models."""

from __future__ import annotations

import os
import re
from collections.abc import Mapping
from pathlib import Path, PureWindowsPath
from typing import Literal, TypeAlias

from pydantic import (
    Field,
    PositiveInt,
    SerializeAsAny,
    StrictInt,
    StrictStr,
    field_validator,
)

from d3dplot.analyses.registry import analysis_config_model
from d3dplot.config.analysis import AnalysisConfigBase, ProcessingPolicy
from d3dplot.config.base import ConfigModel, FixedUTCOffset
from d3dplot.config.figure import FigureConfig
from d3dplot.config.hooks import FigureHooks, HookEntry
from d3dplot.config.status import StatusConfig
from d3dplot.paths import resolve_path_preserving_drive

AnalysisConfig: TypeAlias = SerializeAsAny[AnalysisConfigBase]


class SimulationConfig(ConfigModel):
    """One model simulation and its optional output-directory override."""

    path: Path = Field(
        description="Simulation folder containing model inputs and outputs."
    )
    label: str = Field(
        min_length=1, description="Unique project label for this simulation."
    )
    output_dir: Path | None = Field(
        default=None,
        description="Optional base directory for this simulation's d3dplot output.",
    )


class OutputConfig(ConfigModel):
    """Project output root, forbidden roots, and cache precision."""

    root: Path | None = Field(
        default=None,
        description=(
            "Optional base directory; generated output is written to root/d3dplot."
        ),
    )
    forbidden_roots: list[Path] = Field(
        default_factory=list,
        description="Directories that generated output must never be placed inside.",
    )
    dtype: Literal["float32", "float64"] = Field(
        default="float32",
        description="Floating-point type used for cached values.",
    )


class PathsConfig(ConfigModel):
    """Cross-platform path mappings applied to configured paths."""

    mappings: dict[str, str] = Field(
        default_factory=lambda: {"p:\\": "/p/"},
        description="Case-insensitive path prefixes mapped between operating systems.",
    )

    def resolve_path(
        self,
        value: str | Path,
        *,
        base_dir: str | Path | None = None,
    ) -> Path:
        """Resolve a configured path, applying mappings for the other OS."""
        raw_path = str(value)
        if not raw_path:
            raise ValueError("configured path must not be empty")

        windows_drive = PureWindowsPath(raw_path).drive
        mappings = list(self.mappings.items())
        if os.name == "nt":
            mappings = [(target, source) for source, target in mappings]

        normalized_path = raw_path.replace("\\", "/")
        case_insensitive = os.name == "nt" or bool(windows_drive)
        for source, target in sorted(
            mappings,
            key=lambda pair: len(pair[0]),
            reverse=True,
        ):
            normalized_source = source.replace("\\", "/")
            if not normalized_source.endswith("/"):
                normalized_source += "/"
            source_key = (
                normalized_source.casefold() if case_insensitive else normalized_source
            )
            path_key = (
                normalized_path.casefold() if case_insensitive else normalized_path
            )
            if not path_key.startswith(source_key):
                continue
            suffix = normalized_path[len(normalized_source) :]
            target_path = Path(target).expanduser()
            suffix_parts = tuple(part for part in suffix.split("/") if part)
            return resolve_path_preserving_drive(
                target_path.joinpath(*suffix_parts),
            )

        if windows_drive and os.name != "nt":
            raise ValueError(f"Windows path {raw_path!r} has no matching path mapping")
        path = Path(raw_path).expanduser()
        if not path.is_absolute():
            path = Path(base_dir).expanduser() / path if base_dir is not None else path
        return resolve_path_preserving_drive(path)


class SlurmConfig(ConfigModel):
    """SLURM job-script defaults."""

    nodes: PositiveInt = Field(default=1, description="Number of SLURM nodes.")
    tasks_per_node: PositiveInt = Field(default=4, description="Tasks per node.")
    partition: str = Field(default="4vcpu", description="SLURM partition name.")
    time_limit: str = Field(default="12:00:00", description="SLURM wall-clock limit.")
    job_name: str | None = Field(
        default=None,
        description="Optional job name; otherwise derived from the stage.",
    )


class ExecutionConfig(ConfigModel):
    """Task executor and parallel-work settings."""

    executor: Literal["serial", "processes", "slurm"] = Field(
        default="processes",
        description="Execution backend.",
    )
    workers: PositiveInt | None = Field(
        default=None,
        description="Worker count; null selects a value from available resources.",
    )
    shard: str | None = Field(
        default=None,
        description="Optional zero-based shard in the form index/count.",
    )
    process_block_times: PositiveInt = Field(
        default=50,
        description="Maximum model output times processed in one task block.",
    )
    slurm: SlurmConfig = Field(
        default_factory=SlurmConfig,
        description="SLURM job-script defaults.",
    )

    @field_validator("shard")
    @classmethod
    def validate_shard(cls, value: str | None) -> str | None:
        if value is None:
            return None

        match = re.fullmatch(r"(0|[1-9]\d*)/([1-9]\d*)", value)
        if match is None:
            raise ValueError("shard must use the form index/count")
        index, count = (int(part) for part in match.groups())
        if index >= count:
            raise ValueError("shard index must be less than its count")
        return value


class LabelsConfig(ConfigModel):
    """Label dictionaries and vertical-datum settings."""

    vertical_datum: str = Field(
        default="+NAP",
        description="Vertical datum shown in figure labels.",
    )
    extra_dictionaries: list[Path] = Field(
        default_factory=list,
        description="Additional translation dictionaries.",
    )


class ProjectConfig(ConfigModel):
    """Validated project settings shared by analyses and output stages."""

    simulations: list[SimulationConfig] = Field(
        min_length=1,
        description="Model simulations included in this project.",
    )
    reference_simulation: StrictStr | StrictInt = Field(
        default=0,
        description=(
            "Reference simulation label or zero-based index; defaults to the first."
        ),
    )
    crs: str | None = Field(
        default=None,
        description="Coordinate reference system used when model files have no CRS.",
    )
    time_zone: FixedUTCOffset | None = Field(
        default=None,
        description="Fixed UTC offset used when model time units do not provide one.",
    )
    language: Literal["en", "nl", "es"] = Field(
        default="en",
        description="Language used for generated figure labels.",
    )
    series: str = Field(
        default="01",
        description="Figure-series subfolder name.",
    )
    output: OutputConfig = Field(
        default_factory=OutputConfig,
        description="Output location and cache settings.",
    )
    status: StatusConfig = Field(
        default_factory=StatusConfig,
        description="Policies used when detecting simulation status.",
    )
    paths: PathsConfig = Field(
        default_factory=PathsConfig,
        description="Cross-platform path mappings.",
    )
    execution: ExecutionConfig = Field(
        default_factory=ExecutionConfig,
        description="Executor and parallel-work settings.",
    )
    labels: LabelsConfig = Field(
        default_factory=LabelsConfig,
        description="Label dictionaries and vertical datum.",
    )
    figure: FigureConfig = Field(
        default_factory=FigureConfig,
        description="Default figure style inherited by analyses.",
    )
    hooks: list[HookEntry] = Field(
        default_factory=list,
        description="Importable module:function hooks applied to every figure.",
    )
    tiles_cache_dir: Path | None = Field(
        default=None,
        description="Optional persistent cache directory for background tiles.",
    )
    reprocess: ProcessingPolicy = Field(
        default="if_changed",
        description="Policy for reusing or rebuilding cached analysis data.",
    )
    replot: ProcessingPolicy = Field(
        default="if_changed",
        description="Policy for reusing or rebuilding figures.",
    )
    on_corrupt_output: Literal["mask", "error", "skip"] = Field(
        default="mask",
        description="Handling of corrupt model output.",
    )
    check_boundary_duplicates: bool = Field(
        default=True,
        description=("Compare bed levels at duplicate SMT restart-boundary outputs."),
    )
    check_corrupt_partitions: bool = Field(
        default=False,
        description=(
            "Open every partition of every sub-run during inspection to detect "
            "corrupt time or morphological-time values. Slow on large simulations; "
            "when false, the time axis is built from the first partition of each "
            "sub-run."
        ),
    )
    check_map_headers: bool = Field(
        default=False,
        description=(
            "Open every discovered map file briefly during discovery to verify "
            "its NetCDF header."
        ),
    )
    analyses: list[AnalysisConfig] = Field(
        min_length=1,
        description="Registered analysis configurations.",
    )

    @field_validator("analyses", mode="before")
    @classmethod
    def parse_analysis_configs(cls, value: object) -> object:
        """Validate each analysis with its registered config model."""
        if not isinstance(value, (list, tuple)):
            return value

        parsed: list[object] = []
        for item in value:
            if isinstance(item, AnalysisConfigBase):
                config_model = analysis_config_model(item.analysis)
                if not isinstance(item, config_model):
                    raise ValueError(
                        f"Analysis {item.analysis!r} must use {config_model.__name__}."
                    )
                parsed.append(item)
                continue
            if isinstance(item, Mapping):
                name = item.get("analysis")
                if isinstance(name, str):
                    config_model = analysis_config_model(name)
                    parsed.append(config_model.model_validate(item))
                    continue
            parsed.append(item)
        return parsed

    def effective_figure(self, analysis: AnalysisConfigBase) -> FigureConfig:
        """Merge an analysis's explicit figure fields over project defaults."""
        analysis_values = analysis.model_dump(mode="python", exclude_unset=True)
        figure_override = analysis_values.get("figure", {})
        figure_values = self.figure.model_dump(mode="python")
        if isinstance(figure_override, dict):
            figure_values.update(figure_override)
        return FigureConfig.model_validate(figure_values)

    def effective_hooks(self, analysis: AnalysisConfigBase) -> list[HookEntry]:
        """Combine project and analysis hooks using the lower-level replacement rule."""
        if analysis.hooks_replace:
            return list(analysis.hooks)
        return [*self.hooks, *analysis.hooks]

    def effective_figure_hooks(self, analysis: AnalysisConfigBase) -> FigureHooks:
        """Resolve the hooks of every view: shared hooks, then each view's own."""
        shared = tuple(self.effective_hooks(analysis))
        by_view: dict[str, tuple[HookEntry, ...]] = {}
        for view, view_config in analysis.view_hooks.items():
            if view_config.hooks_replace:
                by_view[view] = tuple(view_config.hooks)
            else:
                by_view[view] = (*shared, *view_config.hooks)
        return FigureHooks(shared=shared, by_view=by_view)

    def effective_reprocess(self, analysis: AnalysisConfigBase) -> ProcessingPolicy:
        """Resolve an analysis-level reprocess override against the project default."""
        return analysis.reprocess or self.reprocess

    def effective_replot(self, analysis: AnalysisConfigBase) -> ProcessingPolicy:
        """Resolve an analysis-level replot override against the project default."""
        return analysis.replot or self.replot
