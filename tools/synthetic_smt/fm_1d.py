# SPDX-License-Identifier: GPL-3.0-or-later
"""Synthetic D-Flow FM 1D map: a main river and a side channel leaving at a junction."""

from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path

import netCDF4
import numpy as np
from fields import SubRunTimes, bed_level, hydro_fields, layer_fractions
from fm_files import _global_attrs, _var, write_dia, write_mdu, write_mor, write_sed
from mesh import Centreline
from params import TIME_UNITS, Params, SimulationParams

JUNCTION_S_M = 6_000.0
DISTRIBUTARY_LENGTH_M = 2_500.0
DISTRIBUTARY_FLOW_FRACTION = 0.4
BED_LAYER_WAVELENGTH_M = 1_500.0


@dataclass(frozen=True)
class _Branch:
    name: str
    s_start: float
    length: float
    includes_start: bool  # the junction node belongs to the upstream branch only
    side_channel: bool  # leaves the centreline at the junction, to the right bank
    flow_fraction: float


@dataclass(frozen=True)
class Topology1D:
    branch_names: tuple[str, ...]
    branch_lengths: np.ndarray
    node_branch: np.ndarray
    node_offset: np.ndarray
    node_s: np.ndarray
    node_x: np.ndarray
    node_y: np.ndarray
    edge_branch: np.ndarray
    edge_offset: np.ndarray
    edge_x: np.ndarray
    edge_y: np.ndarray
    edge_nodes: np.ndarray
    edge_flow_fraction: np.ndarray


def _branches(p: Params) -> tuple[_Branch, ...]:
    return (
        _Branch("MAIN_UP", 0.0, JUNCTION_S_M, True, False, 1.0),
        _Branch("MAIN_DOWN", JUNCTION_S_M, p.length - JUNCTION_S_M, False, False, 1.0),
        _Branch(
            "DIST_A",
            JUNCTION_S_M,
            DISTRIBUTARY_LENGTH_M,
            False,
            True,
            DISTRIBUTARY_FLOW_FRACTION,
        ),
    )


def build_topology(p: Params, cl: Centreline) -> Topology1D:
    x_j, y_j, th_j = cl.at(JUNCTION_S_M)
    names, lengths = [], []
    node_branch, node_offset, node_s, node_x, node_y = [], [], [], [], []
    edge_branch, edge_offset, edge_x, edge_y, edge_nodes, edge_fraction = (
        [],
        [],
        [],
        [],
        [],
        [],
    )
    n_nodes = 0
    junction = -1
    for index, branch in enumerate(_branches(p)):
        offsets = np.arange(round(branch.length / p.ds) + 1) * p.ds
        s = branch.s_start + offsets
        if branch.side_channel:
            x = x_j + offsets * np.sin(th_j)
            y = y_j - offsets * np.cos(th_j)
        else:
            x, y = cl.xy(s, 0.0)
        # Branches starting at the junction reuse the node the upstream branch
        # ends on.
        is_new = np.ones(len(offsets), dtype=bool)
        ids = np.empty(len(offsets), dtype=np.int32)
        if not branch.includes_start:
            is_new[0] = False
            ids[0] = junction
        n_new = int(is_new.sum())
        ids[is_new] = np.arange(n_nodes, n_nodes + n_new)
        n_nodes += n_new
        if branch.s_start + branch.length == JUNCTION_S_M:
            junction = ids[-1]
        names.append(branch.name)
        lengths.append(branch.length)
        node_branch.append(np.full(n_new, index, dtype=np.int32))
        node_offset.append(offsets[is_new])
        node_s.append(s[is_new])
        node_x.append(x[is_new])
        node_y.append(y[is_new])
        edge_branch.append(np.full(len(offsets) - 1, index, dtype=np.int32))
        edge_offset.append(0.5 * (offsets[:-1] + offsets[1:]))
        edge_x.append(0.5 * (x[:-1] + x[1:]))
        edge_y.append(0.5 * (y[:-1] + y[1:]))
        edge_nodes.append(np.column_stack([ids[:-1], ids[1:]]))
        edge_fraction.append(np.full(len(offsets) - 1, branch.flow_fraction))
    return Topology1D(
        branch_names=tuple(names),
        branch_lengths=np.asarray(lengths, dtype=np.float64),
        node_branch=np.concatenate(node_branch),
        node_offset=np.concatenate(node_offset),
        node_s=np.concatenate(node_s),
        node_x=np.concatenate(node_x),
        node_y=np.concatenate(node_y),
        edge_branch=np.concatenate(edge_branch),
        edge_offset=np.concatenate(edge_offset),
        edge_x=np.concatenate(edge_x),
        edge_y=np.concatenate(edge_y),
        edge_nodes=np.concatenate(edge_nodes),
        edge_flow_fraction=np.concatenate(edge_fraction),
    )


def _write_network(ds, topo: Topology1D) -> None:
    names = np.array(topo.branch_names, dtype="S")
    ds.createDimension("network1d_nBranches", len(topo.branch_names))
    ds.createDimension("network1d_nChars", names.dtype.itemsize)
    ds.createDimension("mesh1d_nNodes", len(topo.node_s))
    ds.createDimension("mesh1d_nEdges", len(topo.edge_offset))
    _var(
        ds,
        "network1d_branch_id",
        "S1",
        ("network1d_nBranches", "network1d_nChars"),
        data=netCDF4.stringtochar(names),
    )
    _var(
        ds,
        "network1d_edge_length",
        "f8",
        ("network1d_nBranches",),
        data=topo.branch_lengths,
    )
    for name, dtype, values in (
        ("mesh1d_node_branch", "i4", topo.node_branch),
        ("mesh1d_node_offset", "f8", topo.node_offset),
        ("mesh1d_node_x", "f8", topo.node_x),
        ("mesh1d_node_y", "f8", topo.node_y),
    ):
        _var(ds, name, dtype, ("mesh1d_nNodes",), data=values)
    for name, dtype, values in (
        ("mesh1d_edge_branch", "i4", topo.edge_branch),
        ("mesh1d_edge_offset", "f8", topo.edge_offset),
        ("mesh1d_edge_x", "f8", topo.edge_x),
        ("mesh1d_edge_y", "f8", topo.edge_y),
    ):
        _var(ds, name, dtype, ("mesh1d_nEdges",), data=values)


def write_map_1d(
    path: Path,
    p: Params,
    topo: Topology1D,
    sim: SimulationParams,
    run: SubRunTimes,
) -> None:
    nt = len(run.time)
    n_nodes = len(topo.node_s)
    bl = np.stack(
        [
            bed_level(p, topo.node_s, 0.0, run.morft[k], sim.erosion_rate_m_per_day)
            for k in range(nt)
        ]
    )
    stage = p.stage_m[run.index]
    s1, h, u, _ = hydro_fields(p, topo.node_s[None, :], bl, stage)
    width = 2.0 * p.channel_half_width
    discharge = (
        u[:, topo.edge_nodes].mean(axis=-1)
        * h[:, topo.edge_nodes].mean(axis=-1)
        * width
        * topo.edge_flow_fraction
    )
    top_layer = 0.5 + 0.2 * np.sin(2 * np.pi * topo.node_s / BED_LAYER_WAVELENGTH_M)
    thickness = np.ones((n_nodes, p.n_bed_layers))
    thickness[:, 0] = top_layer
    thickness = np.broadcast_to(thickness, (nt, n_nodes, p.n_bed_layers)).copy()
    fractions = np.broadcast_to(
        layer_fractions(p, topo.node_s),
        (nt, n_nodes, p.n_bed_layers, p.n_fractions),
    ).copy()

    with netCDF4.Dataset(path, "w", format="NETCDF4") as ds:
        _global_attrs(ds, run)
        _write_network(ds, topo)
        ds.createDimension("time", None)
        ds.createDimension("nBedLayers", p.n_bed_layers)
        ds.createDimension("nSedTot", p.n_fractions)
        _var(
            ds,
            "time",
            "f8",
            ("time",),
            {"standard_name": "time", "units": TIME_UNITS},
            data=run.time,
        )
        _var(
            ds,
            "morft",
            "f8",
            ("time",),
            {"long_name": "Current morphological time", "units": TIME_UNITS},
            data=run.morft,
        )
        _var(
            ds,
            "mesh1d_flowelem_bl",
            "f8",
            ("mesh1d_nNodes",),
            {"long_name": "bed level at flow nodes", "units": "m"},
            data=bl[0],
        )
        node_fields = {
            "mesh1d_mor_bl": (bl, "m"),
            "mesh1d_s1": (s1, "m"),
            "mesh1d_waterdepth": (h, "m"),
            "mesh1d_ucmag": (u, "m s-1"),
        }
        for name, (values, units) in node_fields.items():
            _var(
                ds,
                name,
                "f8",
                ("time", "mesh1d_nNodes"),
                {"units": units},
                data=values,
            )
        _var(
            ds,
            "mesh1d_q1",
            "f8",
            ("time", "mesh1d_nEdges"),
            {"long_name": "discharge through edges", "units": "m3 s-1"},
            data=discharge,
        )
        _var(
            ds,
            "mesh1d_thlyr",
            "f8",
            ("time", "mesh1d_nNodes", "nBedLayers"),
            {"long_name": "bed layer thickness", "units": "m"},
            data=thickness,
        )
        _var(
            ds,
            "mesh1d_lyrfrac",
            "f8",
            ("time", "mesh1d_nNodes", "nBedLayers", "nSedTot"),
            {"long_name": "volume fraction in bed layer", "units": "-"},
            data=fractions,
        )


def write_plain_fm_1d(
    root: Path,
    p: Params,
    cl: Centreline,
    sim: SimulationParams,
    run: SubRunTimes,
) -> None:
    """Write one plain 1D FM run: network, bed and sediment inputs, one map file."""
    root.mkdir(parents=True, exist_ok=True)
    topo = build_topology(p, cl)
    net_file = "synthetic_1d_net.nc"
    with netCDF4.Dataset(root / net_file, "w", format="NETCDF4") as ds:
        _global_attrs(ds, None)
        _write_network(ds, topo)
    write_mor(root / "mor.mor", p)
    write_sed(root / "sed" / "synthetic.sed", p)
    map_interval = (float(run.time[1] - run.time[0]), run.tstart, run.tstop)
    write_mdu(
        root / "dflowfm.mdu",
        p,
        run,
        net_file,
        map_interval,
        output_dir="output_1d",
        sed_file="sed/synthetic.sed",
    )
    output = root / "output_1d"
    output.mkdir(parents=True, exist_ok=True)
    write_map_1d(output / "dflowfm_map.nc", p, topo, sim, run)
    write_dia(output / "dflowfm.dia", run, 0, 1, True, "dflowfm.mdu")
