# SPDX-License-Identifier: GPL-3.0-or-later
"""Figure hook configuration (plan §7.21)."""

from __future__ import annotations

from collections.abc import Mapping
from dataclasses import dataclass, field
from typing import Any, TypeAlias

from pydantic import Field

from d3dplot.config.base import ConfigModel


class HookConfig(ConfigModel):
    """An importable hook with keyword options bound when the figure is drawn."""

    hook: str = Field(
        min_length=1,
        description=(
            "Figure hook as 'module:function' (importable) or "
            "'path/to/file.py:function' (a script file, no packaging needed)."
        ),
    )
    options: dict[str, Any] = Field(
        default_factory=dict,
        description="Keyword arguments bound to the hook.",
    )


HookEntry: TypeAlias = str | HookConfig


class ViewHookConfig(ConfigModel):
    """Hooks that apply to one view of an analysis."""

    hooks: list[HookEntry] = Field(
        default_factory=list,
        description="Hooks for this view only, after the project and analysis hooks.",
    )
    hooks_replace: bool = Field(
        default=False,
        description="Replace the project and analysis hooks for this view.",
    )


@dataclass(frozen=True, slots=True)
class FigureHooks:
    """The hooks of one analysis, with the view-level combinations resolved."""

    shared: tuple[HookEntry, ...] = ()
    by_view: Mapping[str, tuple[HookEntry, ...]] = field(default_factory=dict)

    def for_view(self, view: str) -> tuple[HookEntry, ...]:
        """Return the hooks that run for one figure view."""
        return self.by_view.get(view, self.shared)

    def all_entries(self) -> tuple[HookEntry, ...]:
        """Return every distinct hook entry, in configuration order."""
        entries: list[HookEntry] = list(self.shared)
        for view_entries in self.by_view.values():
            for entry in view_entries:
                if entry not in entries:
                    entries.append(entry)
        return tuple(entries)

    def __bool__(self) -> bool:
        """True when any hook is configured, as for the list this replaces."""
        return bool(self.all_entries())
