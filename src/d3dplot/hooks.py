# SPDX-License-Identifier: GPL-3.0-or-later
"""Generic figure hooks shipped with d3dplot (plan §7.21).

Use them as ``d3dplot.hooks:<name>`` in ``hooks``, ``view_hooks`` or as the ``hook``
of an entry with ``options``. Each hook is called as ``hook(figure, context)``.
"""

from __future__ import annotations

from pathlib import Path

from matplotlib.figure import Figure
from matplotlib.layout_engine import ConstrainedLayoutEngine

from d3dplot.model_input.polyline import read_polyline_file
from d3dplot.plotting.finalize import FigureContext


def legend_horizontal(figure: Figure, context: FigureContext) -> None:
    """Move every axes legend below its axes, with all entries in one row."""
    del context
    for axes in figure.axes:
        legend = axes.get_legend()
        if legend is None:
            continue
        handles = [handle for handle in legend.legend_handles if handle is not None]
        labels = [text.get_text() for text in legend.get_texts()]
        if not labels:
            continue
        title = legend.get_title().get_text() or None
        frame_on = legend.get_frame_on()
        legend.remove()
        axes.legend(
            handles,
            labels,
            title=title,
            loc="upper center",
            bbox_to_anchor=(0.5, -0.12),
            ncol=len(labels),
            frameon=frame_on,
        )
    # A tight layout was computed before the legends moved, so refit it.
    if not isinstance(figure.get_layout_engine(), ConstrainedLayoutEngine):
        figure.tight_layout()


def add_polylines(
    figure: Figure,
    context: FigureContext,
    *,
    path: str,
    color: str = "black",
    linewidth: float = 1.0,
    linestyle: str = "-",
) -> None:
    """Draw every polyline of a ``.pli``, ``.pliz``, ``.pol`` or ``.ldb`` file.

    The lines are drawn on the ``"model"`` axes in model coordinates, and the view
    limits are kept so the lines do not change the extent of the figure.
    """
    del figure
    axes = context.axes.get("model")
    if axes is None:
        raise ValueError(
            f"add_polylines needs the 'model' axes, but view {context.view!r} "
            "does not provide them."
        )
    xlim, ylim = axes.get_xlim(), axes.get_ylim()
    for polyline in read_polyline_file(Path(path)):
        axes.plot(
            polyline.xy[:, 0],
            polyline.xy[:, 1],
            color=color,
            linewidth=linewidth,
            linestyle=linestyle,
        )
    axes.set_xlim(xlim)
    axes.set_ylim(ylim)
