# SPDX-License-Identifier: GPL-3.0-or-later
"""End-to-end tests for the PRF profile stage on the synthetic SMT case."""

from __future__ import annotations

import sys
from datetime import UTC, datetime
from importlib import import_module
from pathlib import Path
from typing import Any

import numpy as np
import pytest

from d3dplot import __version__
from d3dplot.analyses.profile import process as profile_process
from d3dplot.analyses.profile import stage as profile_stage
from d3dplot.analyses.profile.config import ProfileConfig
from d3dplot.analyses.profile.limits import time_window_mask
from d3dplot.analyses.profile.stage import (
    ProfileStageError,
    _check_figure_folders_are_unique,
    _limit_rows,
    _paired_limits,
    profile_selections,
)
from d3dplot.config.project import ProjectConfig
from d3dplot.execution.diagnostics import DiagnosticLog
from d3dplot.execution.project_runner import (
    ProfilePlotResult,
    plot_profile_analyses,
    run_project,
)
from d3dplot.store import OutputLayout


def _profile_config(**options: Any) -> ProfileConfig:
    return ProfileConfig.model_validate(
        {
            "analysis": "profile",
            "lines": [{"name": "section", "file": "section.pli"}],
            **options,
        }
    )


@pytest.mark.unit
def test_profile_selections_keep_a_non_sediment_variable_whole() -> None:
    selections = profile_selections(_profile_config(variables=["water_level"]))

    assert len(selections) == 1
    assert selections[0].variable == "water_level"
    assert selections[0].fractions is None
    assert selections[0].sum_fractions is False


@pytest.mark.unit
def test_profile_selections_split_explicit_fractions_into_one_series_each() -> None:
    selections = profile_selections(
        _profile_config(variables=["layer_fraction"], fractions=[1, 3])
    )

    assert [selection.fractions for selection in selections] == [(1,), (3,)]
    assert all(selection.sum_fractions for selection in selections)


@pytest.mark.unit
def test_profile_selections_sum_explicit_fractions_into_one_selection() -> None:
    selections = profile_selections(
        _profile_config(
            variables=["layer_fraction"], fractions=[1, 3], sum_fractions=True
        )
    )

    assert len(selections) == 1
    assert selections[0].fractions == (1, 3)
    assert selections[0].sum_fractions is True


@pytest.mark.unit
def test_profile_selections_reject_unsummed_fractions_of_a_sediment_variable() -> None:
    with pytest.raises(ProfileStageError, match="sediment fractions"):
        profile_selections(_profile_config(variables=["layer_fraction"]))


@pytest.mark.unit
@pytest.mark.parametrize(
    ("second_line", "collides"), [("section", True), ("other", False)]
)
def test_profile_analyses_writing_the_same_figure_folders_are_rejected(
    tmp_path: Path,
    second_line: str,
    collides: bool,
) -> None:
    project = ProjectConfig.model_validate(
        {
            "simulations": [{"path": str(tmp_path / "r001"), "label": "r001"}],
            "output": {"root": str(tmp_path / "output")},
            "analyses": [
                {
                    "analysis": "profile",
                    "variables": ["water_level"],
                    "lines": [{"name": "section", "file": "a.pli"}],
                },
                {
                    "analysis": "profile",
                    "variables": ["water_level"],
                    "lines": [{"name": second_line, "file": "b.pli"}],
                },
            ],
        }
    )
    analysis = project.analyses[1]
    assert isinstance(analysis, ProfileConfig)

    def check() -> None:
        _check_figure_folders_are_unique(
            project, analysis, 1, profile_selections(analysis)
        )

    if collides:
        with pytest.raises(ProfileStageError, match="same folders"):
            check()
    else:
        check()


@pytest.mark.unit
def test_profile_selections_reject_fractions_for_a_non_sediment_variable() -> None:
    with pytest.raises(ProfileStageError, match="no sediment fraction dimension"):
        profile_selections(_profile_config(variables=["water_level"], fractions=[1]))


@pytest.mark.unit
@pytest.mark.parametrize("options", [{"fractions": [1]}, {"sum_fractions": True}])
def test_profile_selections_reject_fraction_operations_on_grain_size(
    options: dict[str, Any],
) -> None:
    with pytest.raises(ProfileStageError, match="V-VAR-003"):
        profile_selections(_profile_config(variables=["d50"], **options))


@pytest.mark.unit
def test_limit_rows_use_automatic_limits_for_a_missing_comparison() -> None:
    configured = {
        "mean_grain_size_arithmetic": {"difference_time": [[None, None], [-0.03, 0.03]]}
    }

    assert _limit_rows(
        configured, "mean_grain_size_arithmetic", "value", option="variable_limits"
    ) == [None]
    assert _limit_rows(
        configured, "bed_level", "difference_time", option="variable_limits"
    ) == [None]
    assert _limit_rows(
        configured,
        "mean_grain_size_arithmetic",
        "difference_time",
        option="variable_limits",
    ) == [
        (None, None),
        (-0.03, 0.03),
    ]


@pytest.mark.unit
def test_limit_rows_accept_null_rows_as_automatic_limits() -> None:
    configured = {"v": {"difference_time": [None, [-0.03, 0.03]]}}

    assert _limit_rows(
        configured, "v", "difference_time", option="variable_limits"
    ) == [
        None,
        (-0.03, 0.03),
    ]


@pytest.mark.unit
def test_paired_limits_broadcast_one_row_and_reject_mismatched_counts() -> None:
    assert _paired_limits([(0.0, 6.0)], [None, (-1.0, 1.0)]) == [
        ((0.0, 6.0), None),
        ((0.0, 6.0), (-1.0, 1.0)),
    ]
    with pytest.raises(ProfileStageError, match="same number of rows"):
        _paired_limits([None, None, None], [None, None])


@pytest.mark.unit
def test_time_window_mask_is_inclusive_and_allows_open_ends() -> None:
    times = [datetime(2021, 1, day, tzinfo=UTC) for day in (1, 2, 3, 4)]
    seconds = np.asarray([time.timestamp() for time in times])

    assert time_window_mask(
        seconds, (datetime(2021, 1, 2, tzinfo=UTC), None)
    ).tolist() == [
        False,
        True,
        True,
        True,
    ]
    assert time_window_mask(seconds, (None, times[1])).tolist() == [
        True,
        True,
        False,
        False,
    ]
    assert time_window_mask(seconds, None).all()


def _synthetic_centreline_pli(tmp_path: Path) -> Path:
    """Write a cross-section .pli that crosses the synthetic channel at mid-length."""
    tools_directory = str(
        Path(__file__).resolve().parents[1] / "tools" / "synthetic_smt"
    )
    if tools_directory not in sys.path:
        sys.path.insert(0, tools_directory)

    mesh = import_module("mesh")
    params = import_module("params")

    centreline = mesh.make_centreline(params.Params())
    x, y = centreline.xy(5_000.0, np.array([-300.0, 300.0]))
    path = tmp_path / "section.pli"
    lines = [
        "section",
        "   2   2",
        f"  {x[0]:.3f}  {y[0]:.3f}",
        f"  {x[1]:.3f}  {y[1]:.3f}",
    ]
    path.write_text("\n".join(lines) + "\n", encoding="utf-8")
    return path


def _project(
    synthetic_case: Path,
    output_root: Path,
    pli_path: Path,
    analysis: dict[str, Any],
) -> ProjectConfig:
    return ProjectConfig.model_validate(
        {
            "simulations": [
                {
                    "path": str(synthetic_case / "simulations" / "r001"),
                    "label": "r001",
                }
            ],
            "output": {"root": str(output_root)},
            "execution": {"executor": "serial"},
            "analyses": [
                {
                    "analysis": "profile",
                    "variables": ["water_level"],
                    "lines": [{"name": "section", "file": str(pli_path)}],
                    **analysis,
                }
            ],
        }
    )


def _plot_profiles(project: ProjectConfig) -> ProfilePlotResult:
    layouts = [
        OutputLayout.for_simulation(simulation, project.output)
        for simulation in project.simulations
    ]
    with DiagnosticLog.for_project(
        layouts,
        tool_version=__version__,
        command_line=("pytest",),
        forbidden_roots=project.output.forbidden_roots,
    ) as diagnostics:
        return plot_profile_analyses(project, diagnostics=diagnostics)


@pytest.mark.integration
def test_profile_process_writes_caches_without_figures(
    synthetic_case: Path,
    tmp_path: Path,
) -> None:
    pli_path = _synthetic_centreline_pli(tmp_path)
    output_root = tmp_path / "output"
    project = _project(synthetic_case, output_root, pli_path, {"views": ["profile"]})

    result = run_project(project, executor="serial")

    assert result.failed_simulations == ()
    assert result.output_paths == ()
    assert list(output_root.rglob("*.png")) == []
    diagnostic_paths = tuple((output_root / "d3dplot" / "logs").glob("d3dplot_*.dia"))
    assert len(diagnostic_paths) == 1
    diagnostic_text = diagnostic_paths[0].read_text(encoding="utf-8")
    assert diagnostic_text.count("Model physical constants for r001:") == 1
    assert "g=9.813 m/s^2; rho=1000 kg/m^3" in diagnostic_text


@pytest.mark.integration
def test_profile_plot_renders_figures_from_the_process_caches(
    synthetic_case: Path,
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    pli_path = _synthetic_centreline_pli(tmp_path)
    project = _project(
        synthetic_case,
        tmp_path / "output",
        pli_path,
        {"views": ["profile"]},
    )
    run_project(project, executor="serial")

    def fail_on_sub_run_read(*args: object, **kwargs: object) -> None:
        raise AssertionError("the plot stage should read the profile caches only")

    monkeypatch.setattr(profile_process, "read_profile_values", fail_on_sub_run_read)
    result = _plot_profiles(project)

    figures = [path for path in result.output_paths if path.suffix == ".png"]
    assert figures, "the plot stage should render at least one figure"
    assert all(path.is_file() for path in result.output_paths)
    assert all(
        path.parts[path.parts.index("figures") + 1] == project.series
        for path in figures
    )
    assert all(
        path.parts[path.parts.index("figures") + 2] == "profile" for path in figures
    )


@pytest.mark.integration
def test_profile_distance_limits_set_the_distance_axis(
    synthetic_case: Path,
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    pli_path = _synthetic_centreline_pli(tmp_path)
    project = _project(
        synthetic_case,
        tmp_path / "output",
        pli_path,
        {"views": ["profile"], "figure": {"distance_limits": [[0, 100]]}},
    )
    run_project(project, executor="serial")

    create_line_view = profile_stage.LineView.create
    x_limits_seen: list[object] = []

    def record_x_limits(*args: Any, **kwargs: Any) -> Any:
        x_limits_seen.append(kwargs["x_limits"])
        return create_line_view(*args, **kwargs)

    monkeypatch.setattr(profile_stage.LineView, "create", record_x_limits)
    result = _plot_profiles(project)

    assert any(path.suffix == ".png" for path in result.output_paths)
    assert x_limits_seen
    assert all(tuple(limit) == (0, 100) for limit in x_limits_seen)


@pytest.mark.integration
def test_profile_bed_level_shows_the_channel_and_space_time_view(
    synthetic_case: Path,
    tmp_path: Path,
) -> None:
    pli_path = _synthetic_centreline_pli(tmp_path)
    project = _project(
        synthetic_case,
        tmp_path / "output",
        pli_path,
        {"variables": ["bed_level"], "views": ["profile", "space_time"]},
    )

    run_result = run_project(project, executor="serial")
    result = _plot_profiles(project)

    assert run_result.failed_simulations == ()
    profile_figures = [
        path
        for path in result.output_paths
        if path.parent.name == "value" and path.suffix == ".png"
    ]
    space_time_figures = [
        path
        for path in result.output_paths
        if "space_time" in path.parts and path.suffix == ".png"
    ]
    assert profile_figures
    assert all(path.parent.parent.name == "section" for path in profile_figures)
    assert len(space_time_figures) == 1
    assert all(path.is_file() for path in result.output_paths)


@pytest.mark.integration
def test_profile_section_renders_three_dimensional_fm_layers(
    synthetic_case: Path,
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    pli_path = _synthetic_centreline_pli(tmp_path)
    project = ProjectConfig.model_validate(
        {
            "simulations": [
                {
                    "path": str(synthetic_case / "simulations" / "fm_3d"),
                    "label": "fm_3d",
                }
            ],
            "output": {"root": str(tmp_path / "output")},
            "execution": {"executor": "serial"},
            "analyses": [
                {
                    "analysis": "profile",
                    "variables": ["mesh2d_sa1"],
                    "lines": [{"name": "section", "file": str(pli_path)}],
                    "views": ["section"],
                    "vertical": "all",
                    "times": {"at": {"indices": [1, 2]}},
                }
            ],
        }
    )
    section_data: list[tuple[np.ndarray, np.ndarray]] = []
    original_create = profile_stage.SectionView.create

    def record_section(*args: Any, **kwargs: Any) -> Any:
        section_data.append((args[2].copy(), args[3].copy()))
        return original_create(*args, **kwargs)

    monkeypatch.setattr(profile_stage.SectionView, "create", record_section)
    run_result = run_project(project, executor="serial")
    result = _plot_profiles(project)

    assert run_result.failed_simulations == ()
    assert result.output_paths
    assert all(path.is_file() for path in result.output_paths)
    assert section_data
    interfaces, values = section_data[0]
    assert values.ndim == 2 and values.shape[1] == 2
    assert interfaces.shape == (values.shape[0], 3)
    np.testing.assert_allclose(values, np.tile([1.80655, 3.6131], (len(values), 1)))
    np.testing.assert_allclose(
        interfaces[:, 1], (interfaces[:, 0] + interfaces[:, 2]) / 2, atol=1e-6
    )


@pytest.mark.integration
def test_second_profile_plot_with_replot_never_reuses_figures(
    synthetic_case: Path,
    tmp_path: Path,
) -> None:
    pli_path = _synthetic_centreline_pli(tmp_path)
    output_root = tmp_path / "output"
    project = _project(
        synthetic_case,
        output_root,
        pli_path,
        {"views": ["profile"], "replot": "never"},
    )

    run_project(project, executor="serial")
    first = _plot_profiles(project)
    second_run = run_project(project, executor="serial")
    second = _plot_profiles(project)

    assert first.output_paths
    assert second_run.failed_simulations == ()
    assert second_run.output_paths == ()
    assert second.output_paths == ()
    assert set(second.reused_paths) == set(first.output_paths)


@pytest.mark.integration
def test_profile_differences_compare_times_and_the_reference_simulation(
    synthetic_case: Path,
    tmp_path: Path,
) -> None:
    pli_path = _synthetic_centreline_pli(tmp_path)
    project = ProjectConfig.model_validate(
        {
            "simulations": [
                {
                    "path": str(synthetic_case / "simulations" / "r001"),
                    "label": "r001",
                    "output_dir": str(tmp_path / "output" / "r001"),
                },
                {
                    "path": str(synthetic_case / "simulations" / "r002"),
                    "label": "r002",
                    "output_dir": str(tmp_path / "output" / "r002"),
                },
            ],
            "execution": {"executor": "serial"},
            "analyses": [
                {
                    "analysis": "profile",
                    "variables": ["water_level"],
                    "lines": [{"name": "section", "file": str(pli_path)}],
                    "views": ["profile"],
                    "comparisons": [
                        "value",
                        "difference_time",
                        "difference_simulation",
                    ],
                }
            ],
        }
    )

    run_result = run_project(project, executor="serial")
    result = _plot_profiles(project)

    assert run_result.failed_simulations == ()
    figures = [str(path) for path in result.output_paths if path.suffix == ".png"]
    assert any("difference_time" in path for path in figures)
    difference_simulation = [
        path for path in figures if "difference_simulation" in path
    ]
    assert difference_simulation
    reference_root = tmp_path / "output" / "r001"
    assert all(
        Path(path).is_relative_to(reference_root) and "r002_vs_r001" in path
        for path in difference_simulation
    )


@pytest.mark.unit
@pytest.mark.parametrize(
    ("views", "accepted"),
    [(["profile"], True), (["section"], True), (["space_time"], False)],
)
def test_profile_movie_needs_a_profile_or_section_view(
    views: list[str], accepted: bool
) -> None:
    options = {
        "variables": ["water_level"],
        "views": views,
        "movie": {"total_duration_s": 4.0},
    }
    if accepted:
        assert _profile_config(**options).movie is not None
    else:
        with pytest.raises(ValueError, match="needs the 'profile' or 'section' view"):
            _profile_config(**options)


@pytest.mark.integration
def test_profile_movie_encodes_each_figure_folder_and_reuses_it(
    synthetic_case: Path,
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    pli_path = _synthetic_centreline_pli(tmp_path)
    project = _project(
        synthetic_case,
        tmp_path / "output",
        pli_path,
        {"views": ["profile"], "replot": "never", "movie": {"total_duration_s": 4.0}},
    )
    run_project(project, executor="serial")
    encoded: dict[Path, tuple[tuple[Path, ...], float]] = {}
    fingerprints: dict[Path, str] = {}

    def record_movie(
        frames: tuple[Path, ...],
        output_path: Path,
        duration_s: float,
        fingerprint: str,
        guard: object,
    ) -> bool:
        if fingerprints.get(output_path) == fingerprint:
            return True
        fingerprints[output_path] = fingerprint
        encoded[output_path] = (tuple(frames), duration_s)
        return False

    monkeypatch.setattr(profile_stage, "write_mp4", record_movie)
    first = _plot_profiles(project)
    second = _plot_profiles(project)

    assert first.movie_paths
    assert set(first.movie_paths) == set(encoded)
    for movie_path in first.movie_paths:
        frames, duration_s = encoded[movie_path]
        assert movie_path.name == "movie.mp4"
        assert set(frames) == set(movie_path.parent.glob("*.png"))
        assert duration_s == pytest.approx(4.0 / len(frames))
    assert second.movie_paths == ()
    assert set(second.reused_movie_paths) == set(first.movie_paths)
