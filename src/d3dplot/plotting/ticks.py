# SPDX-License-Identifier: GPL-3.0-or-later
"""Automatic tick labels: plain numbers, or exponential notation for large ticks."""

from __future__ import annotations

from importlib import import_module
from typing import Any

from matplotlib.ticker import Formatter, ScalarFormatter

np: Any = import_module("numpy")

EXPONENTIAL_TICK_THRESHOLD = 1e4


class AutoTickFormatter(Formatter):
    """Plain labels, or Matlab-style exponential labels (``5e+04``, ``1.5e+05``).

    Matplotlib calls ``set_locs`` before every draw, so the notation follows the
    tick range on each redraw. Exponential is used when the largest absolute tick
    reaches ``EXPONENTIAL_TICK_THRESHOLD``; plain labels are matplotlib's default.
    """

    def __init__(self) -> None:
        self._plain = ScalarFormatter()
        self._exponential = False
        self._decimals = 0

    def set_axis(self, axis: Any) -> None:
        super().set_axis(axis)
        self._plain.set_axis(axis)

    def set_locs(self, locs: Any) -> None:
        values = np.asarray(locs, dtype=np.float64)
        values = values[np.isfinite(values)]
        self._plain.set_locs(locs)
        self._exponential = bool(
            values.size and np.max(np.abs(values)) >= EXPONENTIAL_TICK_THRESHOLD
        )
        self._decimals = _mantissa_decimals(values) if self._exponential else 0

    def __call__(self, x: float, pos: int | None = None) -> str:
        if not self._exponential:
            return self._plain(x, pos)
        return _exponential_label(x, self._decimals)


def _mantissa_decimals(values: Any) -> int:
    """Return the mantissa decimals that keep neighbouring ticks distinct."""
    unique = np.unique(values)
    if unique.size < 2:
        return 0
    step = float(np.min(np.diff(unique)))
    largest = float(np.max(np.abs(unique)))
    if step <= 0.0 or largest == 0.0:
        return 0
    return max(0, int(np.floor(np.log10(largest))) - int(np.floor(np.log10(step))))


def _exponential_label(value: float, decimals: int) -> str:
    if value == 0.0:
        return "0"
    mantissa, exponent = f"{value:.{decimals}e}".split("e")
    if "." in mantissa:
        mantissa = mantissa.rstrip("0").rstrip(".")
    return f"{mantissa}e{exponent}"
