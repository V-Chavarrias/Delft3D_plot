# SPDX-License-Identifier: GPL-3.0-or-later
"""Tests for figure hooks: finalisation, view scoping and the shipped helpers."""

from __future__ import annotations

from datetime import UTC, datetime
from pathlib import Path

import pytest
from matplotlib.backends.backend_agg import FigureCanvasAgg
from matplotlib.figure import Figure

from d3dplot.config.figure import FigureConfig
from d3dplot.config.hooks import FigureHooks, HookConfig
from d3dplot.hooks import add_polylines, legend_horizontal
from d3dplot.plotting.finalize import FigureContext, finalize_figure, load_hook
from d3dplot.plotting.writers import get_figure_writer
from d3dplot.store import OutputLayout, initialize_output_root


def annotate(figure: Figure, context: FigureContext, *, text: str) -> None:
    """Module-level hook with an option, so it can be referenced by import path."""
    del context
    figure.text(0.5, 0.5, text)


def _context(output_path: Path, view: str, axes: dict[str, object]) -> FigureContext:
    return FigureContext(
        analysis="map1d",
        view=view,
        comparison="value",
        variable="h",
        simulation="run",
        time=datetime(2020, 1, 1, tzinfo=UTC),
        extent=(0.0, 1.0, 0.0, 1.0),
        axes=axes,  # type: ignore[arg-type]
        data={},
        labels={},
        language="en",
        output_path=output_path,
    )


def test_finalize_binds_hook_options_and_runs_hooks_of_its_view_only(
    tmp_path: Path,
) -> None:
    layout = OutputLayout(tmp_path / "d3dplot")
    guard = initialize_output_root(layout, tool_version="test")
    hooks = FigureHooks(
        by_view={
            "profile": (
                HookConfig(hook=f"{__name__}:annotate", options={"text": "profile"}),
            ),
        },
    )

    texts: dict[str, list[str]] = {}
    for view in ("profile", "space_time"):
        figure = Figure()
        output = layout.root / f"{view}.png"
        finalize_figure(
            figure,
            _context(output, view, {}),
            FigureConfig(),
            hooks,
            get_figure_writer("png"),
            metadata={},
            guard=guard,
            close=False,
        )
        assert output.is_file()
        texts[view] = [text.get_text() for text in figure.texts]

    assert texts == {"profile": ["profile"], "space_time": []}


def test_finalize_runs_hook_from_a_python_file_without_packaging(
    tmp_path: Path,
) -> None:
    script = tmp_path / "my_plot_script.py"
    script.write_text(
        "def mark(figure, context, *, text):\n    figure.text(0.5, 0.5, text)\n",
        encoding="utf-8",
    )
    layout = OutputLayout(tmp_path / "d3dplot")
    guard = initialize_output_root(layout, tool_version="test")
    hook = HookConfig(hook=f"{script}:mark", options={"text": "from file"})
    figure = Figure()
    finalize_figure(
        figure,
        _context(layout.root / "file.png", "line", {}),
        FigureConfig(),
        FigureHooks(shared=(hook,)),
        get_figure_writer("png"),
        metadata={},
        guard=guard,
        close=False,
    )
    assert [text.get_text() for text in figure.texts] == ["from file"]


def test_load_hook_reports_a_missing_hook_file(tmp_path: Path) -> None:
    with pytest.raises(ImportError, match="does not exist"):
        load_hook(f"{tmp_path / 'missing.py'}:mark")


def test_add_polylines_draws_on_model_axes_and_keeps_limits(tmp_path: Path) -> None:
    path = tmp_path / "axis.pli"
    path.write_text(
        "river_axis\n3 2\n0.0 0.0\n1.0 0.5\n2.0 1.0\n",
        encoding="utf-8",
    )
    figure = Figure()
    axes = figure.add_subplot()
    axes.plot([0.0, 10.0], [0.0, 10.0])
    axes.set_xlim(0.0, 10.0)
    axes.set_ylim(0.0, 10.0)

    add_polylines(
        figure,
        _context(tmp_path / "figure.png", "map", {"model": axes}),
        path=str(path),
        color="red",
        linewidth=2.0,
    )

    assert len(axes.lines) == 2
    assert axes.lines[1].get_color() == "red"
    assert axes.get_xlim() == (0.0, 10.0)
    assert axes.get_ylim() == (0.0, 10.0)


def test_add_polylines_needs_model_axes(tmp_path: Path) -> None:
    path = tmp_path / "axis.pli"
    path.write_text("river_axis\n2 2\n0.0 0.0\n1.0 1.0\n", encoding="utf-8")
    figure = Figure()
    colorbar = figure.add_subplot()

    with pytest.raises(ValueError, match="'model' axes"):
        add_polylines(
            figure,
            _context(tmp_path / "figure.png", "section", {"colorbar": colorbar}),
            path=str(path),
        )


def test_legend_horizontal_moves_legend_below_the_axes(tmp_path: Path) -> None:
    figure = Figure()
    FigureCanvasAgg(figure)
    axes = figure.add_subplot()
    for label in ("one", "two", "three"):
        axes.plot([0.0, 1.0], [0.0, 1.0], label=label)
    axes.legend(title="Stations")

    legend_horizontal(
        figure, _context(tmp_path / "figure.png", "line", {"model": axes})
    )

    legend = axes.get_legend()
    assert [text.get_text() for text in legend.get_texts()] == ["one", "two", "three"]
    assert legend.get_title().get_text() == "Stations"
    figure.canvas.draw()
    assert legend.get_window_extent().y1 < axes.get_window_extent().y0
