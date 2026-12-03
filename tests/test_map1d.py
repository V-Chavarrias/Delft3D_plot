# SPDX-License-Identifier: GPL-3.0-or-later
"""Tests for map1d branch-chain geometry and raw reads."""

from __future__ import annotations

from dataclasses import replace
from datetime import UTC, datetime
from pathlib import Path

import matplotlib.pyplot as plt
import netCDF4
import numpy as np
import pytest
from pydantic import ValidationError

import d3dplot.analyses.map1d.process as map1d_process
import d3dplot.analyses.map1d.stage as map1d_stage
from d3dplot.analyses.map1d.config import Map1DConfig
from d3dplot.analyses.map1d.plot import (
    comparison_values,
    create_all_times_view,
    create_profile_view,
    create_section_view,
    create_space_time_view,
)
from d3dplot.analyses.map1d.process import (
    Map1DChain,
    Map1DGrid,
    Map1DMapSession,
    Map1DProcessError,
    cached_map1d_chain,
    map1d_cache_fingerprint,
    map1d_cache_path,
    map1d_input_fingerprint,
    map1d_section_cache_path,
    map1d_section_interfaces_cache_path,
    read_map1d_cache,
    read_map1d_geometry_cache,
    read_map1d_quantity_series,
    read_map1d_river_km_coordinates,
    read_map1d_section_cache,
    read_map1d_section_interfaces_cache,
    read_map1d_section_series,
    write_map1d_cache,
    write_map1d_section_cache,
    write_map1d_section_interfaces_cache,
)
from d3dplot.analyses.map1d.stage import (
    _axis_limit_pairs,
    _display_offset,
    _figure_path,
    plot_map1d_stage,
    process_map1d_stage,
)
from d3dplot.config import load_config
from d3dplot.config.figure import FigureConfig
from d3dplot.config.project import OutputConfig, ProjectConfig, SimulationConfig
from d3dplot.simulation.time_utils import format_hydrodynamic_timestamp
from d3dplot.store import OutputLayout, initialize_output_root
from d3dplot.variables.context import QuantityContext
from d3dplot.variables.registry import get_variable_spec


def _write_map1d_map(path: Path) -> None:
    with netCDF4.Dataset(path, mode="w") as dataset:
        dataset.createDimension("branch", 2)
        dataset.createDimension("branch_name", 8)
        dataset.createDimension("node", 5)
        dataset.createDimension("edge", 3)
        dataset.createDimension("time", 2)
        time = dataset.createVariable("time", "f8", ("time",))
        time.units = "seconds since 2021-01-01 00:00:00 +00:00"
        time.calendar = "standard"
        time[:] = [0.0, 3600.0]
        branch_id = dataset.createVariable(
            "network1d_branch_id", "S1", ("branch", "branch_name")
        )
        branch_id[:] = np.asarray(
            [
                [b"A", b"", b"", b"", b"", b"", b"", b""],
                [b"B", b"", b"", b"", b"", b"", b"", b""],
            ],
            dtype="S1",
        )
        lengths = dataset.createVariable("network1d_edge_length", "f8", ("branch",))
        lengths[:] = [20.0, 30.0]
        for name, values in {
            "mesh1d_node_branch": ("i4", [0, 0, 0, 1, 1]),
            "mesh1d_node_offset": ("f8", [0.0, 10.0, 20.0, 0.0, 15.0]),
            "mesh1d_node_x": ("f8", [0.0, 10.0, 20.0, 20.0, 35.0]),
            "mesh1d_node_y": ("f8", [0.0, 0.0, 0.0, 0.0, 0.0]),
            "mesh1d_edge_branch": ("i4", [0, 0, 1]),
            "mesh1d_edge_offset": ("f8", [5.0, 15.0, 7.5]),
            "mesh1d_edge_x": ("f8", [5.0, 15.0, 27.5]),
            "mesh1d_edge_y": ("f8", [0.0, 0.0, 0.0]),
        }.items():
            dimension = "node" if "node" in name else "edge"
            variable = dataset.createVariable(name, values[0], (dimension,))
            variable[:] = values[1]
        depth = dataset.createVariable("mesh1d_waterdepth", "f8", ("time", "node"))
        depth[:] = [[1, 2, 3, 4, 5], [6, 7, 8, 9, 10]]
        velocity = dataset.createVariable("mesh1d_ucmag", "f8", ("time", "node"))
        velocity[:] = [[2, 4, 6, 8, 10], [2, 4, 6, 8, 10]]
        bed_level = dataset.createVariable("mesh1d_flowelem_bl", "f8", ("node",))
        bed_level[:] = [100, 101, 102, 103, 104]
        discharge = dataset.createVariable("mesh1d_q1", "f8", ("time", "edge"))
        discharge[:] = [[10, 20, 30], [40, 50, 60]]


@pytest.mark.unit
def test_map1d_branch_chain_preserves_order_and_offsets(tmp_path: Path) -> None:
    path = tmp_path / "map1d_map.nc"
    _write_map1d_map(path)

    grid = Map1DGrid.from_map(path)
    chain = grid.chain("ab", ["A", "B"])

    np.testing.assert_array_equal(chain.indices, [0, 1, 2, 4])
    np.testing.assert_allclose(chain.offsets_m, [0, 10, 20, 35])
    np.testing.assert_allclose(chain.x, [0, 10, 20, 35])


@pytest.mark.unit
def test_map1d_map_session_reads_alias_quantity_at_time(tmp_path: Path) -> None:
    path = tmp_path / "map1d_map.nc"
    _write_map1d_map(path)

    with netCDF4.Dataset(path, mode="r") as dataset:
        session = Map1DMapSession(
            dataset,
            time_index=1,
            indices=np.asarray([0, 2, 4], dtype=np.int64),
        )
        result = session.read(
            get_variable_spec("h"),
            local_index=1,
        )

    np.testing.assert_allclose(result.values, [6, 8, 10])


@pytest.mark.unit
def test_map1d_bed_level_reads_morphological_bed_over_static_bed(
    tmp_path: Path,
) -> None:
    path = tmp_path / "map1d_map.nc"
    _write_map1d_map(path)
    with netCDF4.Dataset(path, mode="a") as dataset:
        morphological_bed = dataset.createVariable(
            "mesh1d_mor_bl", "f8", ("time", "node")
        )
        morphological_bed[:] = [[100, 101, 102, 103, 104], [90, 91, 92, 93, 94]]

    with netCDF4.Dataset(path, mode="r") as dataset:
        session = Map1DMapSession(
            dataset,
            time_index=1,
            indices=np.asarray([0, 2, 4], dtype=np.int64),
        )
        result = session.read(get_variable_spec("bed_level"), local_index=1)

    np.testing.assert_allclose(result.values, [90, 92, 94])


@pytest.mark.unit
def test_map1d_quantity_series_uses_quantity_engine(tmp_path: Path) -> None:
    path = tmp_path / "map1d_map.nc"
    _write_map1d_map(path)
    grid = Map1DGrid.from_map(path)
    chain = grid.chain("a", ["A"])

    values = read_map1d_quantity_series(path, "h", chain, (0, 1))

    np.testing.assert_allclose(values, [[1, 2, 3], [6, 7, 8]])


@pytest.mark.unit
def test_map1d_derived_quantity_uses_model_gravity(tmp_path: Path) -> None:
    path = tmp_path / "map1d_map.nc"
    _write_map1d_map(path)
    chain = Map1DGrid.from_map(path).chain("a", ["A"])

    values = read_map1d_quantity_series(
        path,
        "Fr",
        chain,
        (0,),
        context=QuantityContext(gravity_m_s2=4.0),
    )

    np.testing.assert_allclose(values, [[1.0, np.sqrt(2.0), np.sqrt(3.0)]])


@pytest.mark.unit
def test_map1d_input_fingerprint_includes_sediment_file(tmp_path: Path) -> None:
    map_path = tmp_path / "map1d_map.nc"
    _write_map1d_map(map_path)
    mdu_path = tmp_path / "run.mdu"
    mdu_path.write_text("[physics]\nAg = 9.81\n", encoding="utf-8")
    sediment_path = tmp_path / "run.sed"
    sediment_path.write_text("[Sediment]\nRhoSol = 2600\n", encoding="utf-8")
    original = map1d_input_fingerprint(
        map_path=map_path,
        mdu_path=mdu_path,
        sediment_path=sediment_path,
    )

    sediment_path.write_text("[Sediment]\nRhoSol = 2700\n", encoding="utf-8")

    assert (
        map1d_input_fingerprint(
            map_path=map_path,
            mdu_path=mdu_path,
            sediment_path=sediment_path,
        )
        != original
    )


@pytest.mark.unit
def test_map1d_stage_loads_physical_constants_from_model_input(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    simulation_path = tmp_path / "simulation"
    simulation_path.mkdir()
    map_path = simulation_path / "flow1d_map.nc"
    _write_map1d_map(map_path)
    mdu_path = simulation_path / "run.mdu"
    mdu_path.write_text(
        "[sediment]\nSedFile = run.sed\n[physics]\nAg = 4\nRhomean = 997\n",
        encoding="utf-8",
    )
    (simulation_path / "run.sed").write_text(
        "[Sediment]\nSedDia = 0.001\nRhoSol = 2600\n",
        encoding="utf-8",
    )
    monkeypatch.setattr(
        map1d_stage,
        "_map_path_for_simulation",
        lambda simulation: (map_path, mdu_path, None),
    )
    contexts: list[QuantityContext] = []
    read_series = map1d_stage.read_map1d_quantity_series

    def capture_context(
        path: str | Path,
        variable: str,
        chain: Map1DChain,
        time_indices: tuple[int, ...],
        *,
        context: QuantityContext | None = None,
    ) -> np.ndarray:
        assert context is not None
        contexts.append(context)
        return read_series(
            path,
            variable,
            chain,
            time_indices,
            context=context,
        )

    monkeypatch.setattr(map1d_stage, "read_map1d_quantity_series", capture_context)
    project = ProjectConfig(
        simulations=[SimulationConfig(path=simulation_path, label="run")],
        analyses=[
            Map1DConfig(
                variables=["h"],
                branches=[["A"]],
                branch_names=["a"],
                views=["profile"],
            )
        ],
        output=OutputConfig(root=tmp_path / "generated"),
    )

    process_map1d_stage(project)

    assert len(contexts) == 1
    assert contexts[0].gravity_m_s2 == 4.0
    assert contexts[0].water_density_kg_m3 == 997.0
    assert contexts[0].sediment_densities_kg_m3 == (2600.0,)


@pytest.mark.unit
def test_map1d_quantity_series_reads_raw_edge_variable(tmp_path: Path) -> None:
    path = tmp_path / "map1d_map.nc"
    _write_map1d_map(path)
    grid = Map1DGrid.from_map(path)
    chain = grid.chain("a", ["A"], location="edge")

    values = read_map1d_quantity_series(path, "mesh1d_q1", chain, (0, 1))

    np.testing.assert_allclose(values, [[10, 20], [40, 50]])


@pytest.mark.unit
def test_map1d_quantity_series_reads_bed_level_over_time(tmp_path: Path) -> None:
    path = tmp_path / "map1d_map.nc"
    _write_map1d_map(path)
    grid = Map1DGrid.from_map(path)
    chain = grid.chain("a", ["A"])

    values = read_map1d_quantity_series(path, "bed_level", chain, (0, 1))

    np.testing.assert_allclose(values, [[100, 101, 102], [100, 101, 102]])


@pytest.mark.unit
def test_map1d_river_km_coordinates_use_nearest_branch_points(tmp_path: Path) -> None:
    path = tmp_path / "river_km.csv"
    path.write_text(
        "x,y,label,km\n0,0,river_A,10\n10,0,river_A,11\n20,0,river_A,12\n",
        encoding="utf-8",
    )
    map_path = tmp_path / "map1d_map.nc"
    _write_map1d_map(map_path)
    chain = Map1DGrid.from_map(map_path).chain("a", ["A"])

    coordinates = read_map1d_river_km_coordinates(
        chain,
        path,
        tolerance_m=0.1,
    )

    np.testing.assert_allclose(coordinates, [10, 11, 12])


@pytest.mark.unit
def test_map1d_yaml_testcase_loads() -> None:
    config = load_config(Path(__file__).parents[1] / "examples" / "map1d.yml")

    analysis = config.analyses[0]
    assert analysis.analysis == "map1d"
    assert analysis.variables == ["h", "bed_level"]
    assert analysis.views == ["space_time"]


@pytest.mark.unit
@pytest.mark.parametrize(
    ("variable", "canonical_name"),
    (("h", "water_depth"), ("bed_level", "bed_level")),
)
def test_map1d_output_paths_use_canonical_variable_names(
    tmp_path: Path,
    variable: str,
    canonical_name: str,
) -> None:
    layout = OutputLayout(tmp_path / "output")
    simulation = SimulationConfig(path=tmp_path, label="RTC")
    time = datetime(2021, 1, 1, tzinfo=UTC)

    figure_path = _figure_path(
        layout,
        simulation.label,
        variable,
        "w",
        "space_time",
        "value",
        time,
        zone=UTC,
    )
    cache_path = map1d_cache_path(
        layout,
        variable=variable,
        chain_name="w",
        time=time,
    )

    assert figure_path.parents[3].name == canonical_name
    assert figure_path.name == "20210101T000000.000000.png"
    assert cache_path.parent.parent.name == canonical_name


@pytest.mark.unit
def test_map1d_limit_set_gets_its_own_folder(tmp_path: Path) -> None:
    layout = OutputLayout(tmp_path / "output")
    simulation = SimulationConfig(path=tmp_path, label="RTC")
    time = datetime(2021, 1, 1, tzinfo=UTC)

    figure_path = _figure_path(
        layout,
        simulation.label,
        "water_level",
        "w",
        "profile",
        "value",
        time,
        zone=UTC,
        limit_folder="l2",
    )

    assert figure_path.parent.name == "l2"
    assert figure_path.parent.parent.name == "profile"
    assert figure_path.parents[2].name == "value"
    assert figure_path.name == "20210101T000000.000000.png"


@pytest.mark.unit
def test_map1d_over_all_times_figure_is_named_all_times(tmp_path: Path) -> None:
    layout = OutputLayout(tmp_path / "output")
    simulation = SimulationConfig(path=tmp_path, label="RTC")

    figure_path = _figure_path(
        layout,
        simulation.label,
        "water_level",
        "w",
        "space_time",
        "value",
        None,
        zone=UTC,
    )

    assert figure_path.parent.name == "space_time"
    assert figure_path.name == "all_times.png"


@pytest.mark.unit
@pytest.mark.parametrize(
    ("units", "expected_offset", "expects_warning"),
    [
        ("seconds since 2002-01-01 00:00:00 +01:00", "+01:00", False),
        ("seconds since 2002-01-01 00:00:00", "+00:00", True),
    ],
)
def test_map1d_display_offset_follows_the_map_time_units(
    tmp_path: Path,
    units: str,
    expected_offset: str,
    expects_warning: bool,
) -> None:
    path = tmp_path / "map.nc"
    with netCDF4.Dataset(path, mode="w") as dataset:
        dataset.createDimension("time", 1)
        time = dataset.createVariable("time", "f8", ("time",))
        time.units = units
        time[:] = [3592.0]

    messages: list[str] = []
    assert _display_offset(path, "RTC", messages) == expected_offset
    assert bool(messages) is expects_warning


@pytest.mark.unit
def test_map1d_axis_limit_sets_are_pairwise() -> None:
    limits = _axis_limit_pairs(
        FigureConfig(
            distance_limits=[(0, 10), (20, 30)],
            variable_limits=[(-1, 1), (-2, 2)],
        ),
        "bed_level",
        "value",
    )

    assert limits == (((0, 10), (-1, 1)), ((20, 30), (-2, 2)))


@pytest.mark.unit
def test_cache_timestamp_format_always_writes_the_fraction() -> None:
    assert (
        format_hydrodynamic_timestamp(datetime(2021, 1, 1, tzinfo=UTC))
        == "20210101T000000.000000"
    )
    assert (
        format_hydrodynamic_timestamp(datetime(2021, 1, 1, 0, 0, 0, 418435, tzinfo=UTC))
        == "20210101T000000.418435"
    )


@pytest.mark.unit
def test_map1d_plot_views_use_shared_templates(tmp_path: Path) -> None:
    path = tmp_path / "map1d_map.nc"
    _write_map1d_map(path)
    grid = Map1DGrid.from_map(path)
    chain = grid.chain("a", ["A"])
    values = np.asarray([[1, 2, 3], [4, 5, 6]], dtype=np.float64)
    times = (
        datetime(2021, 1, 1, tzinfo=UTC),
        datetime(2021, 1, 2, tzinfo=UTC),
    )
    style = FigureConfig()

    profile = create_profile_view(
        chain, values, variable="h", figure_config=style, title="h"
    )
    all_times = create_all_times_view(
        chain, values, times, figure_config=style, title="h"
    )
    space_time = create_space_time_view(
        chain,
        values,
        times,
        figure_config=style,
        colormap="turbo",
        title="h",
    )

    profile.update(chain.offsets_m, values[1], title="updated")
    profile.add_overlay(chain.offsets_m, values[0], "Measurements")
    assert len(profile.axes.lines) == 2
    assert len(all_times.artists) == 2
    assert space_time.mesh.get_array().size == len(chain.indices) * len(times)
    assert space_time.axes.yaxis.get_major_formatter().__class__.__name__ == (
        "ConciseDateFormatter"
    )
    np.testing.assert_allclose(
        comparison_values(values, "difference_time"),
        [[0, 0, 0], [3, 3, 3]],
    )
    reference = values - 1
    np.testing.assert_allclose(
        comparison_values(values, "difference_simulation", reference_values=reference),
        np.ones_like(values),
    )
    np.testing.assert_allclose(
        comparison_values(
            values,
            "difference_simulation_time",
            reference_values=reference,
        ),
        np.zeros_like(values),
    )
    relative = comparison_values(
        values,
        "difference_simulation_relative",
        reference_values=reference,
    )
    assert np.isnan(relative[0, 0])
    np.testing.assert_allclose(relative[1:], 100.0 / reference[1:])


@pytest.mark.unit
def test_map1d_cache_changes_with_quantity_version(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    path = tmp_path / "map1d_map.nc"
    _write_map1d_map(path)
    chain = Map1DGrid.from_map(path).chain("a", ["A"])
    args = {
        "input_fingerprint": "input",
        "variable": "specific_discharge",
        "chain": chain,
        "time": datetime(2021, 1, 1, tzinfo=UTC),
    }
    original = map1d_cache_fingerprint(**args)
    monkeypatch.setattr(
        map1d_process,
        "get_variable_spec",
        lambda name: replace(get_variable_spec(name), version="next"),
    )

    assert map1d_cache_fingerprint(**args) != original


@pytest.mark.unit
def test_map1d_cache_round_trip_is_guarded(tmp_path: Path) -> None:
    path = tmp_path / "map1d_map.nc"
    _write_map1d_map(path)
    grid = Map1DGrid.from_map(path)
    chain = grid.chain("a", ["A"])
    layout = OutputLayout(tmp_path / "output")
    guard = initialize_output_root(layout, tool_version="test", forbidden_roots=())
    cache_path = map1d_cache_path(
        layout,
        variable="h",
        chain_name=chain.name,
        time=datetime(2021, 1, 1, tzinfo=UTC),
    )
    time = datetime(2021, 1, 1, tzinfo=UTC)
    assert map1d_cache_fingerprint(
        input_fingerprint="input",
        variable="h",
        chain=chain,
        time=time,
    ) == map1d_cache_fingerprint(
        input_fingerprint="input",
        variable="water_depth",
        chain=chain,
        time=time,
    )
    write_map1d_cache(
        cache_path,
        guard,
        values=np.asarray([1.0, 2.0, 3.0]),
        chain=chain,
        variable="h",
        time=time,
        fingerprint="fingerprint",
    )

    values = read_map1d_cache(
        cache_path,
        expected_fingerprint="fingerprint",
        expected_size=3,
    )

    np.testing.assert_allclose(values, [1.0, 2.0, 3.0])


def test_map1d_geometry_cache_is_reused_and_guarded(tmp_path: Path) -> None:
    path = tmp_path / "map1d_map.nc"
    _write_map1d_map(path)
    grid = Map1DGrid.from_map(path)
    layout = OutputLayout(tmp_path / "output")
    guard = initialize_output_root(layout, tool_version="test", forbidden_roots=())
    cache_kwargs = {
        "input_fingerprint": "input",
        "name": "a",
        "branches": ["A"],
        "location": "node",
    }
    built = cached_map1d_chain(grid, layout, guard, reuse=True, **cache_kwargs)
    cache_files = list(layout.cache_geometry.glob("map1d_chain_*.nc"))
    assert [path.name for path in cache_files] == ["map1d_chain_a.nc"]

    reused = cached_map1d_chain(grid, layout, guard, reuse=True, **cache_kwargs)

    np.testing.assert_array_equal(reused.indices, built.indices)
    np.testing.assert_allclose(reused.offsets_m, built.offsets_m)
    np.testing.assert_allclose(reused.x, built.x)
    np.testing.assert_allclose(reused.y, built.y)
    rebuilt_kwargs = {**cache_kwargs, "input_fingerprint": "changed"}
    cached_map1d_chain(grid, layout, guard, reuse=True, **rebuilt_kwargs)
    assert [path.name for path in layout.cache_geometry.glob("map1d_chain_*.nc")] == [
        "map1d_chain_a.nc"
    ]
    with pytest.raises(Map1DProcessError):
        read_map1d_geometry_cache(
            cache_files[0],
            expected_fingerprint="other",
            name="a",
            branch_ids=("A",),
            location="node",
        )


@pytest.mark.integration
def test_map1d_process_stage_writes_caches_and_plot_stage_reuses_them(
    tmp_path: Path,
) -> None:
    simulation_path = tmp_path / "simulation"
    simulation_path.mkdir()
    _write_map1d_map(simulation_path / "flow1d_map.nc")
    analysis = Map1DConfig(
        variables=["h"],
        branches=[["A"]],
        branch_names=["a"],
        views=["profile"],
    )
    project = ProjectConfig(
        simulations=[SimulationConfig(path=simulation_path, label="run")],
        analyses=[analysis],
        output=OutputConfig(root=tmp_path / "generated"),
    )

    processed = process_map1d_stage(project)

    assert processed.output_paths == ()
    assert len(processed.cache_paths) == 2
    assert all(path.is_file() for path in processed.cache_paths)

    plotted = plot_map1d_stage(project)

    assert len(plotted.output_paths) == 2
    assert all(path.is_file() for path in plotted.output_paths)
    assert plotted.reused_cache_paths == processed.cache_paths


def _add_bed_layers(path: Path) -> None:
    with netCDF4.Dataset(path, mode="a") as dataset:
        dataset.createDimension("mesh1d_nNodes", 5)
        dataset.createDimension("nBedLayers", 3)
        dataset.createDimension("nSedTot", 2)
        thickness = dataset.createVariable(
            "mesh1d_thlyr", "f8", ("time", "mesh1d_nNodes", "nBedLayers")
        )
        thickness[:] = np.broadcast_to([0.5, 1.0, 1.5], (2, 5, 3))
        fraction = dataset.createVariable(
            "mesh1d_lyrfrac",
            "f8",
            ("time", "mesh1d_nNodes", "nBedLayers", "nSedTot"),
        )
        fraction[:] = np.broadcast_to([1.0, 2.0], (2, 5, 3, 2))
        bed = dataset.createVariable("mesh1d_mor_bl", "f8", ("time", "node"))
        bed[:] = np.broadcast_to([100.0, 101.0, 102.0, 103.0, 104.0], (2, 5))


@pytest.mark.unit
def test_map1d_section_series_stacks_bed_layers_from_bed_level(tmp_path: Path) -> None:
    path = tmp_path / "map1d_map.nc"
    _write_map1d_map(path)
    _add_bed_layers(path)
    chain = Map1DGrid.from_map(path).chain("a", ["A"])

    values, interfaces = read_map1d_section_series(
        path, "layer_thickness", chain, (0, 1)
    )

    assert values.shape == (2, 3, 3)
    assert interfaces.shape == (2, 3, 4)
    np.testing.assert_allclose(values[0], np.tile([0.5, 1.0, 1.5], (3, 1)))
    expected = np.asarray([100.0, 101.0, 102.0])[:, np.newaxis] - np.asarray(
        [0.0, 0.5, 1.5, 3.0]
    )
    np.testing.assert_allclose(interfaces[0], expected)
    np.testing.assert_allclose(interfaces[1], expected)


@pytest.mark.unit
def test_map1d_section_cache_round_trip_is_guarded(tmp_path: Path) -> None:
    path = tmp_path / "map1d_map.nc"
    _write_map1d_map(path)
    chain = Map1DGrid.from_map(path).chain("a", ["A"])
    layout = OutputLayout(tmp_path / "output")
    guard = initialize_output_root(layout, tool_version="test", forbidden_roots=())
    time = datetime(2021, 1, 1, tzinfo=UTC)
    value_path = map1d_section_cache_path(
        layout,
        variable="layer_thickness",
        chain_name=chain.name,
        time=time,
    )
    interface_path = map1d_section_interfaces_cache_path(
        layout,
        chain_name=chain.name,
        time=time,
    )
    values = np.ones((3, 3))
    interfaces = np.tile([3.0, 2.0, 1.0, 0.0], (3, 1))
    with pytest.raises(Map1DProcessError):
        write_map1d_section_cache(
            value_path,
            guard,
            values=np.ones((2, 3)),
            chain=chain,
            variable="layer_thickness",
            time=time,
            fingerprint="fingerprint",
        )
    write_map1d_section_cache(
        value_path,
        guard,
        values=values,
        chain=chain,
        variable="layer_thickness",
        time=time,
        fingerprint="fingerprint",
    )
    write_map1d_section_interfaces_cache(
        interface_path,
        guard,
        interfaces=interfaces,
        chain=chain,
        time=time,
        fingerprint="fingerprint",
    )

    loaded_values = read_map1d_section_cache(
        value_path,
        expected_fingerprint="fingerprint",
        expected_points=3,
    )
    loaded_interfaces = read_map1d_section_interfaces_cache(
        interface_path,
        expected_fingerprint="fingerprint",
        expected_points=3,
    )

    np.testing.assert_allclose(loaded_values, values)
    np.testing.assert_allclose(loaded_interfaces, interfaces)
    with pytest.raises(Map1DProcessError):
        read_map1d_section_interfaces_cache(
            interface_path,
            expected_fingerprint="other",
            expected_points=3,
        )


@pytest.mark.unit
def test_map1d_section_view_uses_compact_distance_ticks(tmp_path: Path) -> None:
    path = tmp_path / "map1d_map.nc"
    _write_map1d_map(path)
    _add_bed_layers(path)
    chain = Map1DGrid.from_map(path).chain("a", ["A"])
    crossings = chain.indices.size
    view = create_section_view(
        chain,
        np.tile([100.0, 99.0, 98.0, 97.0], (crossings, 1)),
        np.ones((crossings, 3)),
        colormap="viridis",
        colorbar_label="value",
        x_label="Distance [m]",
        y_label="elevation [m]",
        title="test",
        x_values=np.asarray([0.0, 150000.0, 300000.0]),
    )
    try:
        view.figure.canvas.draw()
        formatter = view.axes.xaxis.get_major_formatter()
        assert formatter.format_data(300000.0) == "3e+05"
        assert formatter.format_data(50000.0) == "5e+04"
    finally:
        plt.close(view.figure)


@pytest.mark.unit
def test_map1d_session_slices_network_axis_of_layered_fractions(tmp_path: Path) -> None:
    path = tmp_path / "map1d_map.nc"
    _write_map1d_map(path)
    _add_bed_layers(path)

    with netCDF4.Dataset(path, mode="r") as dataset:
        session = Map1DMapSession(
            dataset,
            time_index=1,
            indices=np.asarray([0, 2, 4], dtype=np.int64),
        )
        result = session.read(get_variable_spec("layer_fraction"), local_index=1)

    assert result.values.shape == (3, 3, 2)
    np.testing.assert_allclose(result.values[..., 0], 1.0)
    np.testing.assert_allclose(result.values[..., 1], 2.0)


@pytest.mark.unit
@pytest.mark.parametrize(
    "options",
    [
        {"comparisons": ["difference_simulation"]},
        {"vertical": "top"},
    ],
)
def test_map1d_section_view_rejects_unsupported_options(
    options: dict[str, object],
) -> None:
    with pytest.raises(ValidationError):
        Map1DConfig(
            branches=[["A"]],
            branch_names=["a"],
            views=["section"],
            **options,
        )


@pytest.mark.integration
def test_map1d_section_view_draws_bed_layers_and_skips_flat_views(
    tmp_path: Path,
) -> None:
    simulation_path = tmp_path / "simulation"
    simulation_path.mkdir()
    map_path = simulation_path / "flow1d_map.nc"
    _write_map1d_map(map_path)
    _add_bed_layers(map_path)
    analysis = Map1DConfig(
        variables=["layer_thickness", "h"],
        branches=[["A"]],
        branch_names=["a"],
        views=["section"],
    )
    project = ProjectConfig(
        simulations=[SimulationConfig(path=simulation_path, label="run")],
        analyses=[analysis],
        output=OutputConfig(root=tmp_path / "generated"),
    )

    plotted = plot_map1d_stage(project)

    assert len(plotted.output_paths) == 2
    assert all(path.is_file() for path in plotted.output_paths)
    assert all("section" in path.parts for path in plotted.output_paths)
    assert any(
        message.startswith("map1d skipped run/a/h:") for message in plotted.messages
    )


@pytest.mark.integration
def test_map1d_section_process_writes_caches_and_plot_stage_reuses_them(
    tmp_path: Path,
) -> None:
    simulation_path = tmp_path / "simulation"
    simulation_path.mkdir()
    map_path = simulation_path / "flow1d_map.nc"
    _write_map1d_map(map_path)
    _add_bed_layers(map_path)
    analysis = Map1DConfig(
        variables=["layer_thickness"],
        branches=[["A"]],
        branch_names=["a"],
        views=["section"],
    )
    project = ProjectConfig(
        simulations=[SimulationConfig(path=simulation_path, label="run")],
        analyses=[analysis],
        output=OutputConfig(root=tmp_path / "generated"),
    )

    processed = process_map1d_stage(project)

    assert processed.output_paths == ()
    # Two times give two value files and two interface files.
    assert len(processed.cache_paths) == 4
    assert all(path.is_file() for path in processed.cache_paths)
    interface_paths = [
        path
        for path in processed.cache_paths
        if "map1d-section-interfaces" in path.parts
    ]
    assert len(interface_paths) == 2

    plotted = plot_map1d_stage(project)

    assert len(plotted.output_paths) == 2
    assert plotted.reused_cache_paths == processed.cache_paths
