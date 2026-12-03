# SPDX-License-Identifier: GPL-3.0-or-later
"""Axis and colour limit rows of profile figures, shared by rendering and validation."""

from __future__ import annotations

from datetime import datetime
from typing import Any, TypeAlias, TypeVar

import numpy as np

# (lower, upper) limits; None for a bound means automatic.
LimitRow: TypeAlias = tuple[float | None, float | None] | None
# (start, end) display window in UTC; None for an open end.
TimeWindow: TypeAlias = tuple[datetime | None, datetime | None]

_First = TypeVar("_First")
_Second = TypeVar("_Second")


def limit_rows(
    configured: object,
    variable: str,
    comparison: str,
    *,
    option: str,
) -> list[LimitRow]:
    """Resolve limit rows for one variable and comparison; one figure per row.

    A null row means automatic limits. A variable or comparison missing from the
    dictionary form also means automatic limits.
    """
    if configured is None:
        return [None]
    if isinstance(configured, list):
        return _limit_pairs(configured)
    if isinstance(configured, dict):
        variable_limits = configured.get(variable)
        if variable_limits is None:
            return [None]
        if isinstance(variable_limits, dict):
            comparison_limits = variable_limits.get(comparison)
            if comparison_limits is None:
                return [None]
            if isinstance(comparison_limits, list) and comparison_limits:
                return _limit_pairs(comparison_limits)
    raise ValueError(
        f"Unsupported {option} for variable {variable!r} and comparison {comparison!r}."
    )


def paired_limits(
    first_rows: list[_First],
    second_rows: list[_Second],
    *,
    names: tuple[str, str] = ("elevation_limits", "variable_limits"),
) -> list[tuple[_First, _Second]]:
    """Pair two lists of limit rows; one row applies to every figure."""
    if len(first_rows) == 1:
        first_rows = first_rows * len(second_rows)
    if len(second_rows) == 1:
        second_rows = second_rows * len(first_rows)
    if len(first_rows) != len(second_rows):
        raise ValueError(
            f"{names[0]} and {names[1]} need the same number of rows, or one row "
            "for every figure; got "
            f"{len(first_rows)} and {len(second_rows)}."
        )
    return list(zip(first_rows, second_rows, strict=True))


def time_window_rows(configured: list[TimeWindow] | None) -> list[TimeWindow | None]:
    """Return the display windows, one figure per window; None means the full span."""
    if configured is None:
        return [None]
    return list(configured)


def time_window_mask(seconds: np.ndarray, window: TimeWindow | None) -> np.ndarray:
    """Return which UTC epoch-second times fall inside a window (ends inclusive)."""
    mask = np.ones(seconds.shape, dtype=bool)
    if window is None:
        return mask
    start, end = window
    if start is not None:
        mask &= seconds >= start.timestamp()
    if end is not None:
        mask &= seconds <= end.timestamp()
    return mask


def _limit_pairs(rows: list[Any]) -> list[LimitRow]:
    return [None if row is None else (row[0], row[1]) for row in rows]
