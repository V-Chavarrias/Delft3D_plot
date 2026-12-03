# SPDX-License-Identifier: GPL-3.0-or-later
"""Tests for the shared river-kilometre line and space-time views."""

from __future__ import annotations

from datetime import UTC, datetime, timedelta

import matplotlib.pyplot as plt
import numpy as np
import pytest
import xugrid as xu
from matplotlib import dates as mdates
from matplotlib.figure import Figure

from d3dplot.config.figure import FigureConfig, MapViewConfig
from d3dplot.plotting.colormaps import resolve_colormap, uses_symmetric_limits
from d3dplot.plotting.views.extents import ExtentWindow, valid_face_nodes
from d3dplot.plotting.views.line import LineView
from d3dplot.plotting.views.map import MapView, _resolved_limits
from d3dplot.plotting.views.space_time import SpaceTimeView


@pytest.mark.unit
@pytest.mark.parametrize("render", ["polygons", "raster"])
def test_map_automatic_limits_follow_visible_faces_on_create_and_update(
    render: str,
) -> None:
    grid = xu.Ugrid2d(
        node_x=np.array([0, 1, 2, 3, 0, 1, 2, 3], dtype=float),
        node_y=np.array([0, 0, 0, 0, 1, 1, 1, 1], dtype=float),
        fill_value=-1,
        face_node_connectivity=np.array([[0, 1, 5, 4], [1, 2, 6, 5], [2, 3, 7, 6]]),
    )
    window = ExtentWindow(0, "zoom", (0.0, 2.0, 0.0, 1.0), np.array([0, 1]), "fp")
    messages: list[str] = []
    view = MapView.create(
        grid,
        window,
        np.array([1.0, 2.0, 1000.0]),
        map_config=MapViewConfig(render=render),
        figure_config=FigureConfig(),
        colormap="viridis",
        colorbar_label="value",
        diagnostic=messages.append,
    )

    assert view.mappable.get_clim() == pytest.approx((1.0, 2.0))
    view.update(np.array([3.0, 4.0, -1000.0]))
    assert view.mappable.get_clim() == pytest.approx((3.0, 4.0))
    view.update(np.array([1.0, 2.0, 1000.0]), limits=(5.0, None))
    assert view.mappable.get_clim()[0] == 5.0
    assert view.mappable.get_clim()[1] > 5.0
    view.figure.canvas.draw()
    assert view.mappable.get_clim()[0] == 5.0
    view.update(np.array([1.0, 2.0, 1000.0]), limits=(None, -5.0))
    assert view.mappable.get_clim()[0] < -5.0
    assert view.mappable.get_clim()[1] == -5.0
    view.figure.canvas.draw()
    assert view.mappable.get_clim()[1] == -5.0
    assert "Adjusted automatic map color upper limit" in messages[0]
    assert "Adjusted automatic map color lower limit" in messages[1]
    plt.close(view.figure)


@pytest.mark.unit
@pytest.mark.parametrize(
    ("values", "limits", "bound_index", "bound"),
    [
        ([1.0, 2.0], (5.0, None), 0, 5.0),
        ([1.0, 2.0], (None, -5.0), 1, -5.0),
        ([5.0], (5.0, None), 0, 5.0),
        ([np.nan], (5.0, None), 0, 5.0),
        ([np.nan], (None, -5.0), 1, -5.0),
    ],
)
def test_map_one_sided_limits_preserve_configured_bound(
    values: list[float],
    limits: tuple[float | None, float | None],
    bound_index: int,
    bound: float,
) -> None:
    resolved = _resolved_limits(np.asarray(values), limits)

    assert resolved[0] < resolved[1]
    assert resolved[bound_index] == bound


def test_symmetric_limits_centre_automatic_bounds_on_zero() -> None:
    values = np.array([-2.0, 0.5, np.nan, 1.0])

    assert _resolved_limits(values, None, symmetric=True) == (-2.0, 2.0)
    assert _resolved_limits(values, (None, None), symmetric=True) == (-2.0, 2.0)
    assert _resolved_limits(values, None) == (-2.0, 1.0)
    assert _resolved_limits(values, (-1.5, None), symmetric=True) == (-1.5, 1.0)
    assert _resolved_limits(values, (None, 5.0), symmetric=True) == (-2.0, 5.0)


def test_symmetric_limits_apply_to_difference_comparisons_only() -> None:
    for comparison in (
        "difference_time",
        "difference_simulation",
        "difference_simulation_time",
        "difference_simulation_relative",
    ):
        assert uses_symmetric_limits(comparison)
    assert not uses_symmetric_limits("value")


def test_face_connectivity_masks_normalized_and_declared_padding() -> None:
    connectivity = np.array([[0, 1, 2, -1], [1, 2, 3, -999]])

    np.testing.assert_array_equal(
        valid_face_nodes(connectivity, fill_value=-999),
        [[True, True, True, False], [True, True, True, False]],
    )
    with pytest.raises(ValueError, match="invalid node indices"):
        valid_face_nodes(np.array([[0, 1, 2, -2]]), fill_value=-999)


def test_line_view_updates_lines_without_replacing_artists() -> None:
    view = LineView.create(
        np.array([1.0, 2.0, 3.0]),
        np.array([[2.0, 3.0, 4.0], [4.0, 3.0, 2.0]]),
        ("one", "two"),
        display="lines",
        figure_config=FigureConfig(),
        x_label="km",
        y_label="value",
        title="initial",
    )
    original_artists = view.artists

    view.update(
        np.array([1.0, 2.0, 3.0]),
        np.array([[3.0, 4.0, 5.0], [5.0, 4.0, 3.0]]),
        title="updated",
    )

    assert view.artists is original_artists
    assert np.array_equal(view.artists[0].get_ydata(), [3.0, 4.0, 5.0])
    assert view.axes.get_title() == "updated"
    plt.close(view.figure)


def test_line_view_grid_is_opt_in() -> None:
    kwargs = {
        "x": np.array([1.0, 2.0]),
        "values": np.array([[1.0, 2.0]]),
        "labels": ("one",),
        "display": "lines",
        "figure_config": FigureConfig(),
        "x_label": "km",
        "y_label": "value",
        "title": "grid",
    }
    default_view = LineView.create(**kwargs)
    gridded_view = LineView.create(**kwargs, grid=True)

    assert not default_view.axes.xaxis.get_gridlines()[0].get_visible()
    assert gridded_view.axes.xaxis.get_gridlines()[0].get_visible()
    assert gridded_view.axes.yaxis.get_gridlines()[0].get_visible()
    plt.close(default_view.figure)
    plt.close(gridded_view.figure)


def test_line_view_stacked_area_updates_component_vertices() -> None:
    view = LineView.create(
        np.array([1.0, 2.0]),
        np.array([[1.0, 2.0], [3.0, 4.0], [2.0, 1.0]]),
        ("sand", "silt", "clay"),
        display="stacked_area",
        figure_config=FigureConfig(),
        x_label="km",
        y_label="value",
        title="fractions",
    )

    view.update(
        np.array([1.0, 2.0]),
        np.array([[2.0, 3.0], [1.0, 2.0], [4.0, 3.0]]),
    )

    assert len(view.artists) == 3
    vertices = view.artists[-1].get_paths()[0].vertices
    assert vertices[:, 1].max() == pytest.approx(8.0)
    plt.close(view.figure)


def test_space_time_view_uses_kilometre_and_time_edges() -> None:
    first = datetime(2024, 1, 1, tzinfo=UTC)
    times = np.array(
        [
            first.timestamp(),
            (first + timedelta(days=1)).timestamp(),
            (first + timedelta(days=3)).timestamp(),
        ]
    )
    view = SpaceTimeView.create(
        np.array([1.0, 2.0, 3.0]),
        times,
        np.array([[1.0, 2.0], [3.0, 4.0]]),
        figure_config=FigureConfig(),
        colormap="viridis",
        colorbar_label="value",
        x_label="km",
        y_label="time",
        title="space-time",
    )

    assert view.mesh.get_array().shape == (2, 2)
    assert np.array_equal(view.x_edges, [1.0, 2.0, 3.0])
    view.update(np.array([[4.0, 3.0], [2.0, 1.0]]))
    assert np.array_equal(view.mesh.get_array(), [4.0, 3.0, 2.0, 1.0])
    plt.close(view.figure)


def test_space_time_view_applies_river_km_x_limits_with_open_bound() -> None:
    first = datetime(2024, 1, 1, tzinfo=UTC)
    times = np.array(
        [
            first.timestamp(),
            (first + timedelta(days=1)).timestamp(),
            (first + timedelta(days=3)).timestamp(),
        ]
    )
    view = SpaceTimeView.create(
        np.array([1.0, 2.0, 3.0]),
        times,
        np.array([[1.0, 2.0], [3.0, 4.0]]),
        figure_config=FigureConfig(),
        colormap="viridis",
        colorbar_label="value",
        x_label="km",
        y_label="time",
        title="space-time",
        x_limits=(1.5, None),
    )
    try:
        left, right = view.axes.get_xlim()
        assert left == pytest.approx(1.5)
        assert right == pytest.approx(3.0)
    finally:
        plt.close(view.figure)


@pytest.mark.mpl
@pytest.mark.mpl_image_compare
def test_stacked_fraction_profile_image_baseline() -> Figure:
    view = LineView.create(
        np.array([10.0, 10.25, 10.75, 11.0]),
        np.array(
            [
                [0.11, 0.12, 0.13, 0.14],
                [0.25, 0.21, 0.19, 0.18],
                [0.07, 0.08, 0.09, 0.08],
            ]
        ),
        ("fine sand", "medium sand", "coarse sand"),
        display="stacked_area",
        figure_config=FigureConfig(),
        x_label="River kilometre [km]",
        y_label="Layer fraction [-]",
        title="Sediment fractions by river kilometre",
    )
    return view.figure


@pytest.mark.mpl
@pytest.mark.mpl_image_compare
def test_space_time_profile_image_baseline() -> Figure:
    start = datetime(2024, 1, 1, tzinfo=UTC)
    time_centres = np.asarray(
        [mdates.date2num(start + timedelta(days=offset)) for offset in (0, 1, 3)],
        dtype=np.float64,
    )
    time_steps = np.diff(time_centres)
    time_edges = np.concatenate(
        (
            [time_centres[0] - time_steps[0] / 2],
            (time_centres[:-1] + time_centres[1:]) / 2,
            [time_centres[-1] + time_steps[-1] / 2],
        )
    )
    view = SpaceTimeView.create(
        np.array([10.0, 10.25, 10.75, 11.0]),
        time_edges,
        np.array(
            [
                [1.2, 1.4, 1.5],
                [1.3, 1.6, 1.7],
                [1.1, 1.5, 1.8],
            ]
        ),
        figure_config=FigureConfig(),
        colormap="viridis",
        colorbar_label="Mean bed level [m]",
        x_label="River kilometre [km]",
        y_label="Time",
        title="Mean bed level by river kilometre",
        limits=(1.0, 2.0),
    )
    view.axes.yaxis.set_major_formatter(mdates.DateFormatter("%Y-%m-%d", tz=UTC))
    view.figure.tight_layout()
    return view.figure


@pytest.mark.unit
def test_resolve_colormap_honours_explicit_configuration_then_convention() -> None:
    assert resolve_colormap("value", "viridis", "bed_level") == "viridis"
    assert resolve_colormap("value", {"Bed_Level": "magma"}, "bed_level") == "magma"
    assert resolve_colormap("difference_time", {"other": "magma"}, "bed_level") == (
        "RdYlBu"
    )
    assert resolve_colormap("difference_simulation_relative") == "RdYlGn"


def test_plot_views_reject_incompatible_shapes() -> None:
    with pytest.raises(ValueError, match="shape"):
        LineView.create(
            np.array([1.0, 2.0]),
            np.array([[1.0, 2.0, 3.0]]),
            ("one",),
            display="lines",
            figure_config=FigureConfig(),
            x_label="km",
            y_label="value",
            title="invalid",
        )

    with pytest.raises(ValueError, match="shape"):
        SpaceTimeView.create(
            np.array([1.0, 2.0, 3.0]),
            np.array([0.0, 1.0]),
            np.ones((1, 1)),
            figure_config=FigureConfig(),
            colormap="viridis",
            colorbar_label="value",
            x_label="km",
            y_label="time",
            title="invalid",
        )
