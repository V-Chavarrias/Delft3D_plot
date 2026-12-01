# SPDX-License-Identifier: GPL-3.0-or-later
"""The gallery examples in docs/examples/gallery stay valid for the config models."""

import importlib.util
from pathlib import Path

import pytest

from d3dplot.config.io import load_config

GALLERY_DIR = Path(__file__).resolve().parents[1] / "docs" / "examples" / "gallery"
BUILD_GALLERY = (
    Path(__file__).resolve().parents[1] / "tools" / "synthetic_smt" / "build_gallery.py"
)


@pytest.mark.parametrize(
    "example", sorted(GALLERY_DIR.glob("*.yml")), ids=lambda p: p.name
)
def test_gallery_example_loads(example: Path) -> None:
    load_config(example)


def test_representative_figures_keeps_last_figure_per_folder(tmp_path: Path) -> None:
    spec = importlib.util.spec_from_file_location("build_gallery", BUILD_GALLERY)
    assert spec is not None and spec.loader is not None
    build_gallery = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(build_gallery)

    for name in ["view_a/t0001.png", "view_a/t0002.png", "view_b/t0001.png"]:
        target = tmp_path / name
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_bytes(b"")

    kept = build_gallery._representative_figures(tmp_path)

    assert kept == [
        tmp_path / "view_a" / "t0002.png",
        tmp_path / "view_b" / "t0001.png",
    ]
