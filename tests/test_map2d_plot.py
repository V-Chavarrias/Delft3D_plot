# SPDX-License-Identifier: GPL-3.0-or-later
"""Tests for cache-only map2d plotting."""

from __future__ import annotations

from datetime import UTC, datetime, timedelta
from pathlib import Path
from typing import Any

import netCDF4
import numpy as np
import pytest
import rasterio
import xarray as xr
import xugrid as xu
from matplotlib.quiver import Quiver
from PIL import Image
from rasterio.transform import from_origin

from _input_snapshot import assert_inputs_unchanged, snapshot_inputs
from d3dplot import __version__
from d3dplot.analyses.map2d import plot as map2d_plot
from d3dplot.analyses.map2d.config import Map2DConfig
from d3dplot.analyses.map2d.plot import (
    Map2DPlotError,
    Map2DPlotFrame,
    Map2DPlotSource,
    _colormap_for,
    _figure_path,
    _mask_values_outside_range,
    _movie_path,
    _read_frame,
    _velocity_components,
    _velocity_reference_speed,
    _velocity_scale,
    plot_map2d_group,
)
from d3dplot.config.analysis import Comparison
from d3dplot.config.project import ProjectConfig
from d3dplot.config.selections import TimesConfig
from d3dplot.execution.project_runner import _quantity_requests
from d3dplot.plotting.views.decorations import _clip_line
from d3dplot.store import (
    OutputLayout,
    OutputWriteGuard,
    atomic_path,
    initialize_output_root,
)

_HOOK_LINE_COUNTS: list[int] = []
_HOOK_VALUES: list[tuple[float, ...]] = []
_HOOK_LIMITS: list[tuple[float, float]] = []
_HOOK_AXES_COUNTS: list[int] = []
_HOOK_MAPPABLE_ZORDERS: list[float] = []
_HOOK_RIVER_LABELS: list[tuple[str, ...]] = []
_HOOK_MAP_TEXTS: list[tuple[str, ...]] = []
_HOOK_MEASUREMENT_AXES: list[bool] = []
_HOOK_SHARED_MEASUREMENT_LIMITS: list[tuple[float, float, float, float] | None] = []
_HOOK_MAP_APPEARANCES: list[tuple[str, str]] = []
_HOOK_QUIVERS: list[tuple[float, tuple[float, ...], tuple[float, ...]]] = []
_HOOK_FAILURE_FIGURES: list[Any] = []


def _fail_first_plot_hook(figure: Any, context: Any) -> None:
    _HOOK_FAILURE_FIGURES.append(figure)
    if len(_HOOK_FAILURE_FIGURES) == 1:
        raise RuntimeError("intentional hook failure")


@pytest.mark.unit
def test_mask_values_outside_range_sets_nan_and_counts_without_mutating_input() -> None:
    values = np.array([0.5, 1.0, 2.0, 3.0, np.nan])
    masked, count = _mask_values_outside_range(values, (1.0, 2.5))
    np.testing.assert_array_equal(masked[:2], [np.nan, 1.0])
    np.testing.assert_array_equal(masked[2:4], [2.0, np.nan])
    assert np.isnan(masked[4])
    assert count == 2
    assert values[0] == 0.5
    open_ended, open_count = _mask_values_outside_range(values, (None, 2.0))
    assert open_count == 1
    np.testing.assert_array_equal(open_ended[1:3], [1.0, 2.0])


@pytest.mark.unit
@pytest.mark.parametrize(
    ("variable", "canonical_name"),
    (("h", "water_depth"), ("bed_level", "bed_level")),
)
def test_map2d_figure_and_movie_paths_use_canonical_names(
    tmp_path: Path,
    variable: str,
    canonical_name: str,
) -> None:
    layout = OutputLayout(tmp_path / "output")
    timestamp = datetime(2021, 1, 1, tzinfo=UTC)
    figure_path = _figure_path(
        layout,
        "series",
        "simulation",
        variable,
        "value",
        timestamp,
        UTC,
        0,
        0,
    )
    movie_path = _movie_path(
        layout,
        "series",
        "simulation",
        variable,
        "value",
        0,
        0,
    )

    assert figure_path.parent.name == "c1"
    assert figure_path.parents[1].name == "value"
    assert figure_path.parents[2].name == "simulation"
    assert figure_path.parents[3].name == canonical_name
    assert figure_path.name == "20210101T000000.000000_e1.png"
    assert movie_path.parent.name == "c1"
    assert movie_path.parents[3].name == canonical_name
    assert movie_path.name == "movie_e1.mp4"


def _capture_plot_state(figure: Any, context: Any) -> None:
    axes = context.axes["model"]
    values = np.asarray(context.data["values"], dtype=np.float64)
    mappable = axes.collections[0] if axes.collections else axes.images[0]
    _HOOK_LINE_COUNTS.append(len(axes.lines) + 1)
    _HOOK_AXES_COUNTS.append(len(figure.axes))
    _HOOK_VALUES.append(tuple(float(value) for value in values))
    _HOOK_LIMITS.append(tuple(float(value) for value in mappable.get_clim()))
    _HOOK_MAPPABLE_ZORDERS.append(float(mappable.get_zorder()))
    mappable.set_zorder(10.0)
    axes.plot([0.0, 1.0], [0.0, 1.0], color="red")
    axes.set_title("Hook title")
    figure.add_axes([0.01, 0.01, 0.01, 0.01])


def _capture_map_texts(figure: Any, context: Any) -> None:
    axes = context.axes["model"]
    _HOOK_RIVER_LABELS.append(tuple(point.label for point in context.data["river_km"]))
    _HOOK_MAP_TEXTS.append(tuple(text.get_text() for text in axes.texts))


def _capture_measurement_axes(figure: Any, context: Any) -> None:
    has_measurements = "measurements" in context.axes
    _HOOK_MEASUREMENT_AXES.append(has_measurements)
    if not has_measurements:
        _HOOK_SHARED_MEASUREMENT_LIMITS.append(None)
        return
    model_axes = context.axes["model"]
    measurement_axes = context.axes["measurements"]
    model_mappable = (
        model_axes.collections[0] if model_axes.collections else model_axes.images[0]
    )
    measurement_mappable = (
        measurement_axes.collections[0]
        if measurement_axes.collections
        else measurement_axes.images[0]
    )
    model_limits = model_mappable.get_clim()
    measurement_limits = measurement_mappable.get_clim()
    _HOOK_SHARED_MEASUREMENT_LIMITS.append(
        (
            float(model_limits[0]),
            float(model_limits[1]),
            float(measurement_limits[0]),
            float(measurement_limits[1]),
        )
    )


def _capture_map_appearance(figure: Any, context: Any) -> None:
    axes = context.axes["model"]
    mappable = axes.collections[0] if axes.collections else axes.images[0]
    _HOOK_MAP_APPEARANCES.append(
        (mappable.get_cmap().name, context.axes["colorbar"].get_ylabel())
    )


def _capture_quiver(figure: Any, context: Any) -> None:
    axes = context.axes["model"]
    for artist in axes.collections:
        if isinstance(artist, Quiver):
            hidden = np.broadcast_to(
                np.asarray(artist.Umask, dtype=bool), artist.U.shape
            )
            _HOOK_QUIVERS.append(
                (
                    float(artist.scale),
                    tuple(np.where(hidden, np.nan, artist.U).tolist()),
                    tuple(np.where(hidden, np.nan, artist.V).tolist()),
                )
            )


def _project_and_source(
    tmp_path: Path,
    *,
    values: tuple[tuple[float, ...], ...],
    variable: str = "water_depth",
    render: str = "polygons",
    map_overrides: dict[str, Any] | None = None,
    figure_overrides: dict[str, Any] | None = None,
    project_overrides: dict[str, Any] | None = None,
    measurement_overrides: dict[str, Any] | None = None,
    movie_overrides: dict[str, Any] | None = None,
    hooks: list[str] | None = None,
    with_hook: bool = False,
    grid_faces: int = 2,
    velocity: tuple[tuple[tuple[float, ...], tuple[float, ...]], ...] | None = None,
) -> tuple[ProjectConfig, Map2DConfig, Map2DPlotSource]:
    layout = OutputLayout(tmp_path / "output")
    guard = initialize_output_root(
        layout,
        tool_version=__version__,
        forbidden_roots=(),
    )
    grid_path = _write_grid(layout, guard, grid_faces, "grid.nc")
    frames = tuple(
        Map2DPlotFrame(
            match_key=f"time-{index}",
            time=datetime(2021, 1, index + 1, tzinfo=UTC),
            path=_write_frame(layout, guard, index, frame_values, variable=variable),
            vector_paths=(
                None
                if velocity is None
                else _write_velocity_frame(layout, guard, index, velocity[index])
            ),
        )
        for index, frame_values in enumerate(values)
    )
    map_config: dict[str, Any] = {"render": render}
    if map_overrides is not None:
        map_config.update(map_overrides)
    analysis_config: dict[str, Any] = {
        "analysis": "map2d",
        "variables": [variable],
        "map": map_config,
    }
    if measurement_overrides is not None:
        analysis_config["measurements"] = measurement_overrides
    if movie_overrides is not None:
        analysis_config["movie"] = movie_overrides
    if figure_overrides is not None:
        analysis_config["figure"] = figure_overrides
    project_data: dict[str, Any] = {
        "simulations": [{"path": str(tmp_path), "label": "current"}],
        "output": {"root": str(layout.root)},
        "analyses": [analysis_config],
        "figure": {"size_cm": [8.0, 5.0], "dpi": 80},
    }
    if with_hook:
        project_data["hooks"] = [f"{__name__}:_capture_plot_state"]
    if hooks is not None:
        project_data["hooks"] = hooks
    if project_overrides is not None:
        project_data.update(project_overrides)
    project = ProjectConfig.model_validate(project_data)
    analysis = project.analyses[0]
    assert isinstance(analysis, Map2DConfig)
    source = Map2DPlotSource(
        label="current",
        layout=layout,
        guard=guard,
        grid_path=grid_path,
        frames=frames,
    )
    return project, analysis, source


def _write_grid(
    layout: OutputLayout,
    guard: OutputWriteGuard,
    n_faces: int,
    filename: str,
) -> Path:
    node_x = np.array([0.0, 1.0, 1.0, 0.0, 2.0, 2.0])[: 4 if n_faces == 1 else 6]
    node_y = np.array([0.0, 0.0, 1.0, 1.0, 0.0, 1.0])[: 4 if n_faces == 1 else 6]
    faces = np.array([[0, 1, 2, 3], [1, 4, 5, 2]], dtype=np.int64)[:n_faces]
    grid = xu.Ugrid2d(
        node_x=node_x,
        node_y=node_y,
        fill_value=-1,
        face_node_connectivity=faces,
    )
    dataset = xu.UgridDataset(
        xr.Dataset(attrs={"d3dplot_fingerprint": f"grid-{filename}"}),
        grid,
    )
    path = layout.cache_geometry / filename
    with atomic_path(path, guard) as temporary:
        dataset.ugrid.to_netcdf(temporary)
    dataset.close()
    return path


def _write_frame(
    layout: OutputLayout,
    guard: OutputWriteGuard,
    index: int,
    values: tuple[float, ...],
    *,
    variable: str = "water_depth",
    suffix: str = "",
) -> Path:
    path = layout.cache_data / "plot-fixtures" / f"frame-{index}{suffix}.nc"
    with atomic_path(path, guard) as temporary:
        with netCDF4.Dataset(temporary, mode="w") as dataset:
            dataset.createDimension("face", len(values))
            stored = dataset.createVariable("values", "f8", ("face",))
            stored[:] = values
            dataset.d3dplot_fingerprint = f"frame-{index}{suffix}-fingerprint"
            dataset.variable = variable
    return path


def _write_velocity_frame(
    layout: OutputLayout,
    guard: OutputWriteGuard,
    index: int,
    components: tuple[tuple[float, ...], tuple[float, ...]],
) -> tuple[Path, Path]:
    u_values, v_values = components
    return (
        _write_frame(
            layout,
            guard,
            index,
            u_values,
            variable="mesh2d_ucx",
            suffix="-ucx",
        ),
        _write_frame(
            layout,
            guard,
            index,
            v_values,
            variable="mesh2d_ucy",
            suffix="-ucy",
        ),
    )


def _write_ldb(path: Path) -> Path:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(
        "L001\n     2     2\n       -1.000        0.500\n        3.000        0.500\n",
        encoding="utf-8",
    )
    return path


def _pixels(path: Path) -> np.ndarray:
    with Image.open(path) as image:
        return np.asarray(image.convert("RGBA")).copy()


@pytest.mark.unit
def test_time_difference_appearance_uses_label_key_and_invalidates_cached_colormap(
    tmp_path: Path,
) -> None:
    _HOOK_MAP_APPEARANCES.clear()
    hooks = [f"{__name__}:_capture_map_appearance"]
    values = ((1.0, 2.0), (3.0, 4.0), (5.0, 6.0))
    project, analysis, source = _project_and_source(
        tmp_path,
        values=values,
        variable="bed_level",
        map_overrides={"colormap": "viridis"},
        hooks=hooks,
    )
    explicitly_configured = plot_map2d_group(
        project,
        analysis,
        source,
        "bed_level",
        "difference_time",
    )
    assert explicitly_configured.output_paths
    assert set(_HOOK_MAP_APPEARANCES) == {
        ("viridis", "difference in bed elevation [m]")
    }

    default_analysis_data = analysis.model_dump(mode="python")
    default_analysis_data["map"] = {"render": analysis.map.render}
    default_analysis = Map2DConfig.model_validate(default_analysis_data)
    default_project = project.model_copy(update={"analyses": [default_analysis]})
    _HOOK_MAP_APPEARANCES.clear()
    default_colormap = plot_map2d_group(
        default_project,
        default_analysis,
        source,
        "bed_level",
        "difference_time",
    )

    assert default_colormap.output_paths == explicitly_configured.output_paths
    assert default_colormap.reused_paths == ()
    assert set(_HOOK_MAP_APPEARANCES) == {("RdYlBu", "difference in bed elevation [m]")}


@pytest.mark.unit
@pytest.mark.parametrize(
    ("comparison", "expected"),
    [
        ("value", "turbo"),
        ("difference_time", "RdYlBu"),
        ("difference_simulation", "RdYlGn"),
        ("difference_simulation_time", "RdYlGn"),
        ("difference_simulation_relative", "RdYlGn"),
    ],
)
def test_default_colormap_depends_on_comparison(
    comparison: Comparison, expected: str
) -> None:
    analysis = Map2DConfig.model_validate(
        {"analysis": "map2d", "variables": ["bed_level"]}
    )
    assert _colormap_for(analysis, "bed_level", comparison) == expected


@pytest.mark.unit
@pytest.mark.parametrize("render", ["polygons", "raster"])
def test_plot_map2d_is_pixel_identical_when_fresh(
    tmp_path: Path,
    render: str,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    project, analysis, source = _project_and_source(
        tmp_path,
        values=((1.0, 2.0), (3.0, 4.0)),
        render=render,
    )
    created_views = 0
    create_view = map2d_plot.MapView.create

    def create_fresh_view(*args: Any, **kwargs: Any) -> Any:
        nonlocal created_views
        created_views += 1
        return create_view(*args, **kwargs)

    monkeypatch.setattr(map2d_plot.MapView, "create", create_fresh_view)
    first = plot_map2d_group(
        project,
        analysis,
        source,
        "water_depth",
        "value",
        fresh_figures=True,
    )
    assert created_views == len(first.output_paths)
    first_pixels = {path: _pixels(path) for path in first.output_paths}
    second = plot_map2d_group(
        project,
        analysis,
        source,
        "water_depth",
        "value",
        fresh_figures=True,
    )
    assert created_views == len(first.output_paths) + len(second.output_paths)
    assert second.output_paths == first.output_paths
    for path in second.output_paths:
        with Image.open(path) as image:
            np.testing.assert_array_equal(
                np.asarray(image.convert("RGBA")),
                first_pixels[path],
            )
            assert image.info["figure_fingerprint"]


@pytest.mark.unit
def test_plot_map2d_reuses_one_template_per_extent_across_frames(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    project, analysis, source = _project_and_source(
        tmp_path,
        values=((1.0, 2.0), (3.0, 4.0)),
        map_overrides={
            "extents": [
                (0.0, 1.0, 0.0, 1.0),
                (1.0, 2.0, 0.0, 1.0),
            ],
        },
    )
    created_views = 0
    create_view = map2d_plot.MapView.create

    def count_views(*args: Any, **kwargs: Any) -> Any:
        nonlocal created_views
        created_views += 1
        return create_view(*args, **kwargs)

    monkeypatch.setattr(map2d_plot.MapView, "create", count_views)
    result = plot_map2d_group(project, analysis, source, "water_depth", "value")

    extent_count = len(result.output_paths) // len(source.frames)
    assert len(result.output_paths) == 6
    assert extent_count == 3
    assert created_views == extent_count


@pytest.mark.unit
def test_plot_map2d_can_limit_plotting_to_one_extent(tmp_path: Path) -> None:
    project, analysis, source = _project_and_source(
        tmp_path,
        values=((1.0, 2.0), (3.0, 4.0)),
        map_overrides={
            "extents": [
                (0.0, 1.0, 0.0, 1.0),
                (1.0, 2.0, 0.0, 1.0),
            ],
        },
    )

    result = plot_map2d_group(
        project,
        analysis,
        source,
        "water_depth",
        "value",
        only_extent_index=1,
    )

    assert len(result.output_paths) == len(source.frames)
    assert all(path.name.endswith("_e2.png") for path in result.output_paths)


@pytest.mark.unit
def test_plot_map2d_rebuilds_figures_from_the_previous_limits_algorithm(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    project, analysis, source = _project_and_source(
        tmp_path,
        values=((1.0, 2.0),),
        map_overrides={
            "variable_limits": {"water_depth": {"value": [[5.0, None]]}},
        },
    )
    fingerprint = map2d_plot.fingerprint_artifact

    def previous_algorithm(**kwargs: Any) -> str:
        if kwargs.get("algorithm_version") == "map2d-plot-5":
            kwargs["algorithm_version"] = "map2d-plot-4"
        return fingerprint(**kwargs)

    monkeypatch.setattr(map2d_plot, "fingerprint_artifact", previous_algorithm)
    old = plot_map2d_group(project, analysis, source, "water_depth", "value")
    monkeypatch.setattr(map2d_plot, "fingerprint_artifact", fingerprint)
    rebuilt = plot_map2d_group(project, analysis, source, "water_depth", "value")
    reused = plot_map2d_group(project, analysis, source, "water_depth", "value")

    assert old.output_paths
    assert rebuilt.output_paths == old.output_paths
    assert reused.reused_paths == rebuilt.output_paths
    assert any(
        "Adjusted automatic map color upper limit" in m for m in rebuilt.messages
    )


@pytest.mark.unit
def test_plot_map2d_masks_values_outside_mask_range_and_reports_count(
    tmp_path: Path,
) -> None:
    project, analysis, source = _project_and_source(
        tmp_path,
        values=((1.0, 2.0), (3.0, 4.0)),
    )
    analysis.mask_range["water_depth"] = (1.5, 3.5)
    result = plot_map2d_group(
        project,
        analysis,
        source,
        "water_depth",
        "value",
        fresh_figures=True,
    )
    assert len(result.output_paths) == 2
    masked_messages = [
        message
        for message in result.messages
        if "Masked 1 values of 'water_depth'" in message
    ]
    assert len(masked_messages) == 2


@pytest.mark.unit
def test_map2d_cache_reader_accepts_an_alias_of_the_stored_variable(
    tmp_path: Path,
) -> None:
    layout = OutputLayout(tmp_path / "output")
    guard = initialize_output_root(layout, tool_version=__version__, forbidden_roots=())
    path = _write_frame(layout, guard, 0, (1.0, 2.0), variable="water_depth")
    frame = Map2DPlotFrame(
        match_key="time-0",
        time=datetime(2021, 1, 1, tzinfo=UTC),
        path=path,
        vector_paths=None,
    )

    values, _ = _read_frame(frame, "wd")

    np.testing.assert_array_equal(values, np.array([1.0, 2.0]))


def test_velocity_helpers_keep_reference_speed_at_arrow_length() -> None:
    assert _velocity_reference_speed(
        np.array([3.0, np.nan]), np.array([4.0, 0.0])
    ) == pytest.approx(5.0)
    assert _velocity_scale("scaled", 5.0, 0.5) == pytest.approx(10.0)
    assert _velocity_scale("scaled", 0.0, 0.5) == pytest.approx(2.0)
    assert _velocity_scale("normalized", 5.0, 0.5) == pytest.approx(2.0)


@pytest.mark.unit
def test_velocity_components_normalize_and_hide_still_water() -> None:
    u_arrows, v_arrows = _velocity_components(
        np.array([3.0, 0.0]), np.array([4.0, 0.0]), "normalized"
    )
    assert u_arrows[0] == pytest.approx(0.6)
    assert v_arrows[0] == pytest.approx(0.8)
    assert np.isnan(u_arrows[1]) and np.isnan(v_arrows[1])
    scaled_u, scaled_v = _velocity_components(
        np.array([3.0, 0.0]), np.array([4.0, 0.0]), "scaled"
    )
    np.testing.assert_array_equal(scaled_u, [3.0, 0.0])
    np.testing.assert_array_equal(scaled_v, [4.0, 0.0])


@pytest.mark.unit
def test_velocity_components_are_requested_only_for_vector_overlays() -> None:
    analysis = Map2DConfig.model_validate(
        {"analysis": "map2d", "variables": ["water_depth"]}
    )
    assert [request.requested_name for request in _quantity_requests(analysis)] == [
        "water_depth"
    ]
    analysis.velocity_vectors = "normalized"
    assert [request.requested_name for request in _quantity_requests(analysis)] == [
        "water_depth",
        "mesh2d_ucx",
        "mesh2d_ucy",
    ]


@pytest.mark.unit
def test_plot_map2d_scaled_velocity_arrows_use_one_fixed_scale(tmp_path: Path) -> None:
    _HOOK_QUIVERS.clear()
    project, analysis, source = _project_and_source(
        tmp_path,
        values=((1.0, 2.0), (1.0, 2.0)),
        hooks=[f"{__name__}:_capture_quiver"],
        velocity=(
            ((3.0, 0.0), (4.0, 0.0)),
            ((6.0, 0.0), (8.0, 0.0)),
        ),
    )
    analysis.velocity_vectors = "scaled"
    result = plot_map2d_group(
        project,
        analysis,
        source,
        "water_depth",
        "value",
        fresh_figures=True,
    )
    assert len(result.output_paths) == 2
    assert len(_HOOK_QUIVERS) == 2
    first_scale, first_u, first_v = _HOOK_QUIVERS[0]
    second_scale, second_u, second_v = _HOOK_QUIVERS[1]
    assert second_scale == pytest.approx(first_scale)
    np.testing.assert_allclose(first_u, [3.0, 0.0])
    np.testing.assert_allclose(first_v, [4.0, 0.0])
    first_lengths = np.hypot(first_u, first_v) / first_scale
    second_lengths = np.hypot(second_u, second_v) / second_scale
    np.testing.assert_allclose(second_lengths, 2.0 * first_lengths)


@pytest.mark.unit
def test_plot_map2d_normalized_velocity_arrows_show_direction_only(
    tmp_path: Path,
) -> None:
    _HOOK_QUIVERS.clear()
    project, analysis, source = _project_and_source(
        tmp_path,
        values=((1.0, 2.0),),
        hooks=[f"{__name__}:_capture_quiver"],
        velocity=(((3.0, 0.0), (4.0, 0.0)),),
    )
    analysis.velocity_vectors = "normalized"
    plot_map2d_group(
        project,
        analysis,
        source,
        "water_depth",
        "value",
        fresh_figures=True,
    )
    assert len(_HOOK_QUIVERS) == 1
    _, u_arrows, v_arrows = _HOOK_QUIVERS[0]
    assert np.hypot(u_arrows[0], v_arrows[0]) == pytest.approx(1.0)
    assert np.isnan(u_arrows[1]) and np.isnan(v_arrows[1])


@pytest.mark.unit
def test_plot_map2d_uses_effective_figure_settings_and_rebuilds_for_hooks(
    tmp_path: Path,
) -> None:
    _HOOK_LINE_COUNTS.clear()
    _HOOK_VALUES.clear()
    _HOOK_LIMITS.clear()
    _HOOK_AXES_COUNTS.clear()
    _HOOK_MAPPABLE_ZORDERS.clear()
    project, analysis, source = _project_and_source(
        tmp_path,
        values=((1.0, 2.0), (3.0, 4.0), (5.0, 6.0)),
        map_overrides={
            "extents": [(0.1, 0.9, 0.1, 0.9)],
            "variable_limits_mode": {"days_since": "2021-01-01"},
        },
        figure_overrides={"display_scale": 2.0},
        with_hook=True,
    )
    assert project.effective_figure(analysis).hooks_mode == "rebuild"

    result = plot_map2d_group(
        project,
        analysis,
        source,
        "water_depth",
        "difference_time",
        fresh_figures=True,
    )
    assert len(result.output_paths) == 4
    assert _HOOK_LINE_COUNTS == [1, 1, 1, 1]
    assert _HOOK_AXES_COUNTS == [2, 2, 2, 2]
    assert _HOOK_VALUES == [(4.0, 4.0), (8.0, 8.0), (4.0, 4.0), (8.0, 8.0)]
    assert _HOOK_LIMITS == [(0.0, 2.0), (0.0, 4.0), (0.0, 2.0), (0.0, 4.0)]
    assert _HOOK_MAPPABLE_ZORDERS == [1.0, 1.0, 1.0, 1.0]
    extent_cache_times = {
        path: path.stat().st_mtime_ns
        for path in source.layout.cache_geometry.glob("extent_*.nc")
    }
    assert len(extent_cache_times) == 2

    first_run_pixels = {path: _pixels(path) for path in result.output_paths}
    second = plot_map2d_group(
        project,
        analysis,
        source,
        "water_depth",
        "difference_time",
        fresh_figures=True,
    )
    for path in second.output_paths:
        with Image.open(path) as image:
            np.testing.assert_array_equal(
                np.asarray(image.convert("RGBA")),
                first_run_pixels[path],
            )
    assert {
        path: path.stat().st_mtime_ns for path in extent_cache_times
    } == extent_cache_times
    cached = plot_map2d_group(
        project,
        analysis,
        source,
        "water_depth",
        "difference_time",
    )
    assert set(cached.reused_paths) == set(result.output_paths)

    with netCDF4.Dataset(source.frames[0].path, mode="a") as baseline:
        baseline.variables["values"][:] = [2.0, 3.0]
        baseline.d3dplot_fingerprint = "updated-baseline-fingerprint"
    rebuilt = plot_map2d_group(
        project,
        analysis,
        source,
        "water_depth",
        "difference_time",
    )
    assert rebuilt.reused_paths == ()
    assert len(rebuilt.output_paths) == 4


@pytest.mark.unit
def test_failing_map2d_hook_skips_figure_rebuilds_and_continues(
    tmp_path: Path,
) -> None:
    _HOOK_FAILURE_FIGURES.clear()
    project, analysis, source = _project_and_source(
        tmp_path,
        values=((1.0, 2.0), (3.0, 4.0)),
        figure_overrides={"hooks_mode": "per_image"},
        movie_overrides={"duration_s": 0.5},
        hooks=[f"{__name__}:_fail_first_plot_hook"],
    )
    messages: list[str] = []

    result = plot_map2d_group(
        project,
        analysis,
        source,
        "water_depth",
        "value",
        diagnostic=messages.append,
    )

    assert len(result.output_paths) == 1
    assert result.output_paths[0].name.startswith("20210102")
    assert _HOOK_FAILURE_FIGURES[0] is not _HOOK_FAILURE_FIGURES[1]
    assert result.movie_paths == ()
    assert any(
        "ERROR: V-HOOK-001" in message
        and "intentional hook failure" in message
        and "Traceback" in message
        for message in messages
    )
    assert any("Movie omitted" in message for message in messages)


@pytest.mark.unit
def test_map2d_labels_are_built_once_per_group(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    project, analysis, source = _project_and_source(
        tmp_path,
        values=((1.0, 2.0), (3.0, 4.0), (5.0, 6.0)),
    )
    original_label = map2d_plot.label
    label_calls = 0

    def count_label_calls(*args: Any, **kwargs: Any) -> Any:
        nonlocal label_calls
        label_calls += 1
        return original_label(*args, **kwargs)

    monkeypatch.setattr(map2d_plot, "label", count_label_calls)

    result = plot_map2d_group(
        project,
        analysis,
        source,
        "water_depth",
        "value",
    )

    assert len(result.output_paths) == 3
    assert label_calls == 5


@pytest.mark.unit
def test_plot_map2d_regrids_simulation_time_difference(
    tmp_path: Path,
) -> None:
    project, analysis, source = _project_and_source(
        tmp_path,
        values=((2.0, 4.0), (3.0, 4.0)),
        grid_faces=2,
        with_hook=True,
    )
    reference_grid = _write_grid(source.layout, source.guard, 1, "reference-grid.nc")
    reference_frames = tuple(
        Map2DPlotFrame(
            match_key=frame.match_key,
            time=frame.time,
            path=_write_frame(
                source.layout,
                source.guard,
                index + 10,
                (1.0,),
            ),
        )
        for index, frame in enumerate(source.frames)
    )
    reference = Map2DPlotSource(
        label="reference",
        layout=source.layout,
        guard=source.guard,
        grid_path=reference_grid,
        frames=reference_frames,
    )
    _HOOK_VALUES.clear()

    result = plot_map2d_group(
        project,
        analysis,
        source,
        "water_depth",
        "difference_simulation_time",
        reference=reference,
        fresh_figures=True,
    )
    assert len(result.output_paths) == 1
    assert _HOOK_VALUES == [(1.0,)]
    reused_regridder = plot_map2d_group(
        project,
        analysis,
        source,
        "water_depth",
        "difference_simulation_time",
        reference=reference,
        fresh_figures=True,
    )
    assert reused_regridder.output_paths == result.output_paths
    assert _HOOK_VALUES[-1] == (1.0,)


@pytest.mark.unit
def test_plot_map2d_matches_reference_times_and_uses_first_matched_baseline(
    tmp_path: Path,
) -> None:
    project, analysis, source = _project_and_source(
        tmp_path,
        values=((9.0, 9.0), (2.0, 2.0), (5.0, 5.0)),
        with_hook=True,
    )
    analysis = analysis.model_copy(
        update={
            "time_matching": "reference",
            "times": TimesConfig(
                at="all",
                tolerance=timedelta(seconds=2),
            ),
        }
    )
    reference_frames = tuple(
        Map2DPlotFrame(
            match_key=f"reference-{index}",
            time=source.frames[index + 1].time + timedelta(seconds=1),
            path=_write_frame(
                source.layout,
                source.guard,
                index + 10,
                values,
            ),
        )
        for index, values in enumerate(((1.0, 1.0), (3.0, 3.0)))
    )
    reference = Map2DPlotSource(
        label="reference",
        layout=source.layout,
        guard=source.guard,
        grid_path=source.grid_path,
        frames=reference_frames,
        model_time_zone="+00:00",
    )
    _HOOK_VALUES.clear()

    result = plot_map2d_group(
        project,
        analysis,
        source,
        "water_depth",
        "difference_simulation_time",
        reference=reference,
        fresh_figures=True,
    )

    assert len(result.output_paths) == 1
    assert _HOOK_VALUES == [(1.0, 1.0)]
    assert any(
        "Unpaired output(s) from 'current'" in message
        and "2021-01-01T00:00:00+00:00" in message
        for message in result.messages
    )


@pytest.mark.unit
def test_plot_map2d_reports_empty_extents_and_invalid_face_count(
    tmp_path: Path,
) -> None:
    project, analysis, source = _project_and_source(
        tmp_path / "empty-extent",
        values=((1.0, 2.0),),
        map_overrides={"extents": [(3.0, 4.0, 3.0, 4.0)]},
    )
    messages: list[str] = []
    result = plot_map2d_group(
        project,
        analysis,
        source,
        "water_depth",
        "value",
        diagnostic=messages.append,
    )
    assert len(result.output_paths) == 1
    assert any("V-PLOT-001" in message for message in messages)

    project, analysis, source = _project_and_source(
        tmp_path / "invalid-cache",
        values=((1.0,),),
    )
    with pytest.raises(Map2DPlotError) as error:
        plot_map2d_group(
            project,
            analysis,
            source,
            "water_depth",
            "value",
        )
    assert error.value.code == "V-PLOT-002"


@pytest.mark.unit
def test_map2d_land_and_independent_river_km_overlays_are_cached_and_read_only(
    tmp_path: Path,
) -> None:
    land_path = _write_ldb(tmp_path / "inputs" / "boundary.ldb")
    labels_path = tmp_path / "inputs" / "labels.csv"
    labels_path.write_text(
        "x,y,label,km\n1.0,0.5,13.00_LABEL,13.000\n10.0,10.0,99.00_OUTSIDE,99.000\n",
        encoding="utf-8",
    )
    windows_path = tmp_path / "inputs" / "windows.csv"
    windows_path.write_text(
        "x,y,label,km\n1.0,0.5,12.00_WINDOW,12.000\n",
        encoding="utf-8",
    )
    inputs = (land_path, labels_path, windows_path)
    input_snapshot = snapshot_inputs(inputs)
    _HOOK_RIVER_LABELS.clear()
    _HOOK_MAP_TEXTS.clear()

    project, analysis, source = _project_and_source(
        tmp_path,
        values=((1.0, 2.0),),
        map_overrides={
            "land_boundaries": [land_path],
            "river_km_labels": {"file": labels_path, "color": "magenta"},
            "extents_along_river_km": {
                "file": windows_path,
                "window_x_m": 0.5,
                "window_y_m": 0.5,
            },
        },
        hooks=[f"{__name__}:_capture_map_texts"],
    )
    diagnostics: list[str] = []
    first = plot_map2d_group(
        project,
        analysis,
        source,
        "water_depth",
        "value",
        diagnostic=diagnostics.append,
    )

    cache_files = tuple(source.layout.cache_inputs.glob("ldb_*.nc"))
    assert len(first.output_paths) == 2
    assert len(cache_files) == 1
    assert "Cached land boundary boundary.ldb." in diagnostics
    assert _HOOK_RIVER_LABELS == [("13.00_LABEL",), ("13.00_LABEL",)]
    assert all("12.00_WINDOW" not in texts for texts in _HOOK_MAP_TEXTS)
    cache_mtime = cache_files[0].stat().st_mtime_ns

    diagnostics.clear()
    second = plot_map2d_group(
        project,
        analysis,
        source,
        "water_depth",
        "value",
        diagnostic=diagnostics.append,
    )
    assert set(second.reused_paths) == set(first.output_paths)
    assert "Reused land-boundary cache for boundary.ldb." in diagnostics
    assert cache_files[0].stat().st_mtime_ns == cache_mtime
    assert_inputs_unchanged(input_snapshot, inputs)

    segments = _clip_line(
        np.array([-1.0, 2.0]),
        np.array([0.5, 0.5]),
        (0.0, 1.0, 0.0, 1.0),
    )
    assert len(segments) == 1
    np.testing.assert_allclose(segments[0], [[0.0, 0.5], [1.0, 0.5]])


@pytest.mark.unit
def test_map2d_tiles_use_persistent_cache_without_attribution_text(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    tile_module = pytest.importorskip("contextily.tile")
    calls: list[str] = []

    def fake_fetch(tile_url: str, *args: Any, **kwargs: Any) -> np.ndarray:
        calls.append(tile_url)
        return np.full((256, 256, 3), 127, dtype=np.uint8)

    monkeypatch.setattr(tile_module, "_fetch_tile", fake_fetch)
    tile_cache = tmp_path / "tile-cache"
    project, analysis, source = _project_and_source(
        tmp_path / "plot",
        values=((1.0, 2.0),),
        map_overrides={"background_tiles": {"provider": "Esri.WorldImagery"}},
        project_overrides={
            "crs": "EPSG:3857",
            "tiles_cache_dir": tile_cache,
        },
        hooks=[f"{__name__}:_capture_map_texts"],
    )
    _HOOK_MAP_TEXTS.clear()
    diagnostics: list[str] = []
    first = plot_map2d_group(
        project,
        analysis,
        source,
        "water_depth",
        "value",
        diagnostic=diagnostics.append,
    )
    first_fetch_count = len(calls)

    assert first.output_paths
    assert first_fetch_count > 0
    assert any(tile_cache.rglob("output.pkl"))
    assert not any("Esri" in text for texts in _HOOK_MAP_TEXTS for text in texts)

    second = plot_map2d_group(
        project,
        analysis,
        source,
        "water_depth",
        "value",
    )
    assert set(second.reused_paths) == set(first.output_paths)
    assert len(calls) == first_fetch_count


@pytest.mark.unit
def test_map2d_tiles_report_offline_fallback_and_missing_optional_dependency(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    tile_module = pytest.importorskip("contextily.tile")
    requests = pytest.importorskip("requests")

    def offline_fetch(*args: Any, **kwargs: Any) -> np.ndarray:
        raise requests.exceptions.ConnectionError("offline test")

    monkeypatch.setattr(tile_module, "_fetch_tile", offline_fetch)
    project, analysis, source = _project_and_source(
        tmp_path / "offline",
        values=((1.0, 2.0),),
        map_overrides={"background_tiles": {}},
        project_overrides={
            "crs": "EPSG:3857",
            "tiles_cache_dir": tmp_path / "offline-cache",
        },
    )
    diagnostics: list[str] = []
    result = plot_map2d_group(
        project,
        analysis,
        source,
        "water_depth",
        "value",
        diagnostic=diagnostics.append,
    )
    assert result.output_paths
    assert any("V-ENV-002" in message for message in diagnostics)

    from d3dplot.plotting.views import decorations

    original_import = decorations.import_module

    def without_contextily(name: str) -> Any:
        if name == "contextily":
            raise ImportError("contextily intentionally hidden in test")
        return original_import(name)

    monkeypatch.setattr(decorations, "import_module", without_contextily)
    project, analysis, source = _project_and_source(
        tmp_path / "missing-extra",
        values=((1.0, 2.0),),
        map_overrides={"background_tiles": {}},
        project_overrides={"crs": "EPSG:3857"},
    )
    with pytest.raises(Map2DPlotError) as error:
        plot_map2d_group(
            project,
            analysis,
            source,
            "water_depth",
            "value",
        )
    assert error.value.code == "V-ENV-001"


@pytest.mark.unit
def test_map2d_invalid_overlay_inputs_have_stable_validation_codes(
    tmp_path: Path,
) -> None:
    project, analysis, source = _project_and_source(
        tmp_path / "invalid-land",
        values=((1.0, 2.0),),
        map_overrides={"land_boundaries": [tmp_path / "missing.ldb"]},
    )
    with pytest.raises(Map2DPlotError) as error:
        plot_map2d_group(project, analysis, source, "water_depth", "value")
    assert error.value.code == "V-LDB-001"

    invalid_labels = tmp_path / "invalid-labels.csv"
    invalid_labels.write_text("invalid\n", encoding="utf-8")
    project, analysis, source = _project_and_source(
        tmp_path / "invalid-river-km",
        values=((1.0, 2.0),),
        map_overrides={"river_km_labels": {"file": invalid_labels}},
    )
    with pytest.raises(Map2DPlotError) as error:
        plot_map2d_group(project, analysis, source, "water_depth", "value")
    assert error.value.code == "V-RKM-001"


@pytest.mark.unit
def test_map2d_rejects_non_face_variables_and_missing_reference(
    tmp_path: Path,
) -> None:
    project, analysis, source = _project_and_source(
        tmp_path / "edge-variable",
        values=((1.0, 2.0),),
        variable="mesh2d_u1",
    )
    with pytest.raises(Map2DPlotError) as error:
        plot_map2d_group(project, analysis, source, "mesh2d_u1", "value")
    assert error.value.code == "V-PLOT-003"

    project, analysis, source = _project_and_source(
        tmp_path / "missing-reference",
        values=((1.0, 2.0),),
    )
    with pytest.raises(Map2DPlotError) as error:
        plot_map2d_group(
            project,
            analysis,
            source,
            "water_depth",
            "difference_simulation",
        )
    assert error.value.code == "V-PLOT-003"


@pytest.mark.unit
def test_map2d_invalid_figure_hook_has_stable_validation_code(
    tmp_path: Path,
) -> None:
    for index, hook in enumerate(
        ("hook_without_separator", "d3dplot_missing_module_for_test:hook")
    ):
        project, analysis, source = _project_and_source(
            tmp_path / f"invalid-hook-{index}",
            values=((1.0, 2.0),),
            hooks=[hook],
        )
        with pytest.raises(Map2DPlotError) as error:
            plot_map2d_group(project, analysis, source, "water_depth", "value")
        assert error.value.code == "V-HOOK-001"


@pytest.mark.unit
def test_measurement_panel_is_hook_visible_and_omitted_for_simulation_differences(
    tmp_path: Path,
) -> None:
    _HOOK_MEASUREMENT_AXES.clear()
    _HOOK_SHARED_MEASUREMENT_LIMITS.clear()
    measurement_dir = tmp_path / "measurement-input"
    measurement_dir.mkdir()
    raster_path = measurement_dir / "measurements.tif"
    with rasterio.open(
        raster_path,
        "w",
        driver="GTiff",
        height=1,
        width=2,
        count=1,
        dtype="float32",
        crs="EPSG:28992",
        transform=from_origin(0.0, 1.0, 1.0, 1.0),
        nodata=-9999.0,
    ) as dataset:
        dataset.write(np.array([[4.0, 8.0]], dtype=np.float32), 1)
    catalogue = measurement_dir / "measurements.csv"
    catalogue.write_text(
        "time,file,factor\n2021-01-01T00:00:00Z,measurements.tif,1\n",
        encoding="utf-8",
    )
    project, analysis, source = _project_and_source(
        tmp_path / "plot",
        values=((1.0, 2.0), (3.0, 4.0)),
        project_overrides={"crs": "EPSG:28992"},
        measurement_overrides={
            "water_depth": {
                "catalogue": catalogue,
                "time_tolerance": "2 days",
                "spatial_margin_m": 0,
                "variable_limits_from_measurements": True,
            }
        },
        hooks=[f"{__name__}:_capture_measurement_axes"],
    )

    measured = plot_map2d_group(
        project,
        analysis,
        source,
        "water_depth",
        "value",
        fresh_figures=True,
    )
    assert len(measured.output_paths) == 2
    assert _HOOK_MEASUREMENT_AXES == [True, True]
    assert _HOOK_SHARED_MEASUREMENT_LIMITS == [
        (4.0, 8.0, 4.0, 8.0),
        (4.0, 8.0, 4.0, 8.0),
    ]
    first_pixels = {path: _pixels(path) for path in measured.output_paths}
    measured_again = plot_map2d_group(
        project,
        analysis,
        source,
        "water_depth",
        "value",
        fresh_figures=True,
    )
    assert measured_again.output_paths == measured.output_paths
    for path in measured_again.output_paths:
        np.testing.assert_array_equal(_pixels(path), first_pixels[path])

    simulation_difference = plot_map2d_group(
        project,
        analysis,
        source,
        "water_depth",
        "difference_simulation",
        reference=source,
        fresh_figures=True,
    )
    assert len(simulation_difference.output_paths) == 2
    assert _HOOK_MEASUREMENT_AXES == [True, True, True, True, False, False]
    assert _HOOK_SHARED_MEASUREMENT_LIMITS[-2:] == [None, None]
    assert any(
        "omitted for simulation comparison" in message
        for message in (simulation_difference.messages)
    )


@pytest.mark.unit
def test_plot_map2d_writes_movie_from_all_group_frames(
    tmp_path: Path,
) -> None:
    pytest.importorskip("imageio")
    pytest.importorskip("imageio_ffmpeg")
    project, analysis, source = _project_and_source(
        tmp_path,
        values=((1.0, 2.0), (3.0, 4.0)),
        movie_overrides={"duration_s": 0.5},
    )

    result = plot_map2d_group(
        project,
        analysis,
        source,
        "water_depth",
        "value",
        fresh_figures=True,
    )

    assert len(result.output_paths) == 2
    assert len(result.movie_paths) == 1
    assert result.movie_paths[0].is_file()
    assert result.movie_paths[0].with_suffix(".mp4.json").is_file()
    assert any("Saved movie" in message for message in result.messages)
    import imageio.v2 as imageio

    with imageio.get_reader(result.movie_paths[0]) as reader:
        assert reader.count_frames() == 2
    reused = plot_map2d_group(
        project,
        analysis,
        source,
        "water_depth",
        "value",
    )
    assert reused.reused_movie_paths == result.movie_paths
