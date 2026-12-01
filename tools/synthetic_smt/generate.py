# SPDX-License-Identifier: GPL-3.0-or-later
"""Generate synthetic SMT and plain FM cases.

Usage:
    python tools/synthetic_smt/generate.py
        [--out data_local/synthetic_smt_01] [--force]
        [--no-variants] [--no-verify]
"""

from __future__ import annotations

import argparse
import json
import shutil
import sys
from dataclasses import replace
from datetime import timedelta
from pathlib import Path

from expected import merged_time_axis, write_expected
from fields import (
    SubRunTimes,
    bed_level,
    map_fields,
    plain_fm_times,
    subrun_times,
    three_dimensional_fields,
)
from fm_1d import write_plain_fm_1d
from fm_files import (
    write_dia,
    write_dimr_config,
    write_map,
    write_mdu,
    write_mor,
    write_net,
    write_sed,
    write_smt_yml,
    write_substance,
)
from his_files import write_his
from matlab_script import write_matlab_script
from measurements import write_catalogue, write_rasters, write_smb_mat, write_vakken
from mesh import Centreline, Mesh, make_centreline, make_mesh, partition_subset
from params import GENERATOR_VERSION, REFERENCE_TIME, Params, SimulationParams
from project_inputs import write_land_boundaries, write_regions, write_rkm_files

MARKER = ".synthetic_smt"
REPO_ROOT = Path(__file__).resolve().parents[2]
DEFAULT_OUT = REPO_ROOT / "data_local" / "synthetic_smt_01"


def _check_output_folder(out: Path, force: bool, discard_matlab: bool = False):
    """Never write to P-drive; replace only folders created by this generator."""
    resolved = out.resolve()
    drive = resolved.drive.lower()
    if drive.startswith("p:") or str(resolved).replace("\\", "/").lower().startswith(
        "/p/"
    ):
        raise SystemExit(f"Refusing to write to the P-drive: {resolved}")
    if resolved.exists() and any(resolved.iterdir()):
        if not (resolved / MARKER).is_file():
            raise SystemExit(
                "Output folder exists, is not empty and was not created by "
                f"this generator: {resolved}"
            )
        if not force:
            raise SystemExit(
                f"Output folder exists: {resolved}. Use --force to regenerate it."
            )
        matlab = [d for d in (resolved / "simulations").glob("*/mat") if d.is_dir()]
        if matlab and not discard_matlab:
            raise SystemExit(
                "The case contains Matlab D3D_plot reference results ("
                + ", ".join(str(d) for d in matlab)
                + "). Regenerating deletes them. "
                "Use --discard-matlab-reference to confirm, "
                "or --out to generate elsewhere."
            )
        shutil.rmtree(resolved)
    resolved.mkdir(parents=True, exist_ok=True)
    (resolved / MARKER).write_text(
        f"synthetic_smt {GENERATOR_VERSION}\n", encoding="utf-8"
    )


def write_simulation(
    root: Path,
    p: Params,
    mesh: Mesh,
    sim: SimulationParams,
    runs: list[SubRunTimes],
    *,
    partitioned: bool = True,
    skip_subruns: tuple[int, ...] = (),
    truncate_last: bool = False,
    finished_last: bool = True,
    work_folder: bool = False,
    corrupt: tuple[int, int, tuple[int, ...]] | None = None,
    three_dimensional: bool = False,
):
    """`corrupt` is (sub-run, partition, map-time indices) with r209-like garbage."""
    root.mkdir(parents=True, exist_ok=True)
    write_smt_yml(root / "smt.yml", p, len(runs))
    write_sed(root / "sed" / "synthetic.sed", p)
    if three_dimensional:
        write_substance(root / "synthetic.sub")
    initial_bl = bed_level(p, mesh.face_s, mesh.face_n, 0.0, sim.erosion_rate_m_per_day)
    full = partition_subset(mesh, None)
    subsets = (
        [partition_subset(mesh, k) for k in range(p.n_partitions)]
        if partitioned
        else []
    )

    for run in runs:
        if run.index in skip_subruns:
            continue
        fields = (
            three_dimensional_fields(p, mesh, sim, run)
            if three_dimensional
            else map_fields(p, mesh, sim, run)
        )
        last = run.index == runs[-1].index
        if last and truncate_last:
            run = replace(run, time=run.time[:2], morft=run.morft[:2])
            fields = {k: v[:2] for k, v in fields.items()}
        finished = finished_last or not last

        d = root / "output" / str(run.index)
        d.mkdir(parents=True, exist_ok=True)
        map_interval = (p.spinup_s, run.tstart, run.tstop)
        write_mdu(
            d / "dflowfm.mdu",
            p,
            run,
            "synthetic_net.nc",
            map_interval,
            substance_file="../../synthetic.sub" if three_dimensional else None,
        )
        write_net(d / "synthetic_net.nc", p, mesh, full, initial_bl)
        write_mor(d / "mor.mor", p)
        write_dimr_config(
            d / "dimr_config.xml", p.n_partitions if partitioned else None
        )
        res = d / "results"
        if partitioned:
            for sub in subsets:
                k = sub.partition
                bad = (
                    corrupt[2]
                    if corrupt and corrupt[0] == run.index and corrupt[1] == k
                    else ()
                )
                write_mdu(
                    d / f"dflowfm_{k:04d}.mdu",
                    p,
                    run,
                    "synthetic_net.nc",
                    map_interval,
                    substance_file=(
                        "../../synthetic.sub" if three_dimensional else None
                    ),
                )
                write_map(
                    res / f"dflowfm_{k:04d}_map.nc",
                    p,
                    mesh,
                    sub,
                    run,
                    fields,
                    initial_bl,
                    partitioned=True,
                    corrupt_times=bad,
                    three_dimensional=three_dimensional,
                )
                write_dia(
                    res / f"dflowfm_{k:04d}.dia",
                    run,
                    k,
                    p.n_partitions,
                    finished,
                    f"dflowfm_{k:04d}.mdu",
                )
            write_dia(res / "dflowfm.dia", run, 0, p.n_partitions, False, "dflowfm.mdu")
        else:
            write_map(
                res / "dflowfm_map.nc",
                p,
                mesh,
                full,
                run,
                fields,
                initial_bl,
                partitioned=False,
                three_dimensional=three_dimensional,
            )
            write_dia(res / "dflowfm.dia", run, 0, 1, finished, "dflowfm.mdu")
    if work_folder:
        (root / "output" / "work").mkdir(parents=True, exist_ok=True)


def write_plain_fm(
    root: Path,
    p: Params,
    mesh: Mesh,
    sim: SimulationParams,
    run: SubRunTimes,
    *,
    partitioned: bool,
    output_dir: str,
    three_dimensional: bool = False,
):
    """Write one plain FM run without an SMT manifest or sub-run directory."""
    root.mkdir(parents=True, exist_ok=True)
    stem = "dflowfm"
    full = partition_subset(mesh, None)
    initial_bl = bed_level(p, mesh.face_s, mesh.face_n, 0.0, sim.erosion_rate_m_per_day)
    fields = (
        three_dimensional_fields(p, mesh, sim, run)
        if three_dimensional
        else map_fields(p, mesh, sim, run)
    )
    map_interval = (float(run.time[1] - run.time[0]), run.tstart, run.tstop)

    write_net(root / "synthetic_net.nc", p, mesh, full, initial_bl)
    write_mor(root / "mor.mor", p)
    write_sed(root / "sed" / "synthetic.sed", p)
    if three_dimensional:
        write_substance(root / "synthetic.sub")
    write_mdu(
        root / f"{stem}.mdu",
        p,
        run,
        "synthetic_net.nc",
        map_interval,
        output_dir=None if partitioned else output_dir,
        sed_file="sed/synthetic.sed",
        substance_file="synthetic.sub" if three_dimensional else None,
    )

    output = root / output_dir
    output.mkdir(parents=True, exist_ok=True)
    if partitioned:
        write_dimr_config(
            root / "dimr_config.xml",
            p.n_partitions,
            input_file=f"{stem}.mdu",
        )
        for sub in (partition_subset(mesh, k) for k in range(p.n_partitions)):
            rank = sub.partition
            write_map(
                output / f"{stem}_{rank:04d}_map.nc",
                p,
                mesh,
                sub,
                run,
                fields,
                initial_bl,
                partitioned=True,
                three_dimensional=three_dimensional,
            )
            write_dia(
                output / f"{stem}_{rank:04d}.dia",
                run,
                rank,
                p.n_partitions,
                True,
                f"{stem}.mdu",
            )
        write_dia(
            output / f"{stem}.dia",
            run,
            0,
            p.n_partitions,
            False,
            f"{stem}.mdu",
        )
    else:
        write_map(
            output / f"{stem}_map.nc",
            p,
            mesh,
            full,
            run,
            fields,
            initial_bl,
            partitioned=False,
            three_dimensional=three_dimensional,
        )
        write_dia(
            output / f"{stem}.dia",
            run,
            0,
            1,
            True,
            f"{stem}.mdu",
        )


VARIANTS = {
    # name: (description, keyword arguments of write_simulation)
    "running": (
        (
            "SMT run in progress: output/work exists, last sub-run truncated "
            "and not finished"
        ),
        {"truncate_last": True, "finished_last": False, "work_folder": True},
    ),
    "crashed": (
        "last sub-run stopped before TStop, no 'Computation finished'",
        {"truncate_last": True, "finished_last": False},
    ),
    "non_partitioned": (
        "same as r001 but one map file per sub-run (no partitions, no domain numbers)",
        {"partitioned": False},
    ),
    "gap": (
        "sub-run 2 is missing: validation must report an error",
        {"skip_subruns": (2,)},
    ),
    "corrupt_partition": (
        (
            "sub-run 0, partition 1: garbage time/morft and +-1e308 values "
            "at map times 1-2 (as r209 sub-run 0, partition 0021)"
        ),
        {"corrupt": (0, 1, (1, 2))},
    ),
}


def write_readme(
    out: Path, p: Params, runs: list[SubRunTimes], mesh: Mesh, variants: bool
):
    axis = merged_time_axis(runs)
    lines = [
        "# Synthetic SMT and plain FM case",
        "",
        (
            f"Generated by `tools/synthetic_smt/generate.py` "
            f"(version {GENERATOR_VERSION}). Do not edit by hand: regenerate."
        ),
        "",
        "Artificial D-Flow FM SMT and plain FM simulations follow the",
        "**structure and file formats** of Maas run `r209` (sub-runs,",
        "partitions with ghost cells, map metadata, `.dia`, MDU, `.mor`).",
        "Analytic fields keep expected results known; no project data is included.",
        "",
        "## Contents",
        "",
        "| Path | Content |",
        "|------|---------|",
        (
            "| `simulations/r001`, `r002` | SMT runs (4 sub-runs × 3 partitions); "
            "r002 erodes faster (for differences between simulations); "
            "r001 has NaN/Inf faces |"
        ),
        (
            "| `simulations/variants/*` | running, crashed, non-partitioned, "
            "missing sub-run, corrupt partition |"
        )
        if variants
        else "",
        (
            "| `simulations/fm_partitioned`, `fm_single` | plain FM runs "
            "(one sub-run, 40 map times); partitioned default output and "
            "non-partitioned explicit `OutputDir` |"
            if variants
            else ""
        ),
        (
            "| `simulations/fm_3d` | plain FM sigma-layer run with "
            "layered velocity, salinity, tracer, and interface fields |"
            if variants
            else ""
        ),
        (
            "| `simulations/fm_1d` | plain FM 1D network: `MAIN_UP` and "
            "`MAIN_DOWN` meet at a junction with side channel `DIST_A`; "
            "map output in `output_1d/` with 40 times |"
        ),
        (
            "| `inputs/rkm` | river-km files, fixed format "
            "(`MA` = Maas, `SY` = generic, `WA` = Rijntakken) |"
        ),
        (
            "| `inputs/regions` | region shapefiles: `L1R1` summer bed, "
            "`L1L3`/`R1R3` halves, `WIDE` whole width |"
        ),
        "| `inputs/ldb` | land boundary (`.ldb`, Tekal) |",
        (
            "| `inputs/measurements/smb` | `<region>_measured.mat` "
            "(Matlab structure, unsorted times) |"
        ),
        (
            "| `inputs/measurements/2d` | GeoTIFF/VRT rasters, polygon "
            'shapefiles ("vakken"), catalogues (`time, file, factor`) |'
        ),
        (
            "| `expected` | merged time axis, cells per segment, SMB "
            "statistics per simulation and region |"
        ),
        (
            "| `expected/plain_fm` | one-run time axis and SMB statistics "
            "for the plain FM cases |"
            if variants
            else ""
        ),
        (
            "| `scripts/main_plot_synthetic.m` | Matlab `D3D_plot` input; "
            "run it to create the Matlab reference |"
        ),
        "| `parameters.json` | all generator parameters |",
        "",
        "## Key facts",
        "",
        (
            f"- Mesh: {mesh.n_faces} faces "
            f"({int((mesh.face_nodes[:, 3] < 0).sum())} triangles), "
            f"{p.n_partitions} partitions "
            "(2 = left-floodplain strip along the whole river)."
        ),
        (
            f"- Map time units: `seconds since "
            f"{REFERENCE_TIME:%Y-%m-%d %H:%M:%S} +01:00`; "
            f"MDU `RefDate = {p.mdu_refdate}` (mismatch on purpose)."
        ),
        f"- MorFac {p.morfac:g}, spin-up {p.spinup_s:.0f} s; `morft` in the map files.",
        "- The first map time of sub-run k>0 duplicates the last of sub-run k-1.",
        "- Map files have EPSG 0 (as r209); inputs are EPSG:28992.",
        "",
        "## Merged time axis",
        "",
        "| # | sub-run | hydrodynamic time | morphological time |",
        "|---|---------|-------------------|--------------------|",
    ]
    lines += [
        f"| {i} | {r['subrun']} | {r['time']} | {r['morph_time']} |"
        for i, r in enumerate(axis)
    ]
    (out / "README.md").write_text(
        "\n".join(x for x in lines if x is not None) + "\n", encoding="utf-8"
    )


def generate(
    out: Path, force: bool = False, variants: bool = True, discard_matlab: bool = False
) -> Path:
    p = Params()
    _check_output_folder(out, force, discard_matlab)
    cl: Centreline = make_centreline(p)
    mesh = make_mesh(p, cl)
    runs = subrun_times(p)
    plain_run = plain_fm_times(p)

    sims = out / "simulations"
    for sim in p.simulations:
        write_simulation(sims / sim.label, p, mesh, sim, runs)
        print(f"  simulation {sim.label}")
    if variants:
        base = p.simulations[0]
        for name, (_, kwargs) in VARIANTS.items():
            write_simulation(sims / "variants" / name, p, mesh, base, runs, **kwargs)
            print(f"  variant {name}")
        write_plain_fm(
            sims / "fm_partitioned",
            p,
            mesh,
            base,
            plain_run,
            partitioned=True,
            output_dir="DFM_OUTPUT_dflowfm",
        )
        write_plain_fm(
            sims / "fm_single",
            p,
            mesh,
            base,
            plain_run,
            partitioned=False,
            output_dir="single_output",
        )
        single = sims / "fm_single" / "single_output"
        write_his(single / "dflowfm_map.nc", single / "dflowfm_his.nc", cl)
        write_plain_fm(
            sims / "fm_3d",
            p,
            mesh,
            base,
            plain_run,
            partitioned=False,
            output_dir="output_3d",
            three_dimensional=True,
        )
        print("  plain FM variants")
    write_plain_fm_1d(out / "simulations" / "fm_1d", p, cl, p.simulations[0], plain_run)
    print("  plain FM 1D (branches with a junction)")

    inputs = out / "inputs"
    write_rkm_files(inputs / "rkm", p, cl)
    write_regions(inputs / "regions", p, cl)
    write_land_boundaries(inputs / "ldb", p, cl)
    erosion = p.simulations[0].erosion_rate_m_per_day
    mea = inputs / "measurements"
    raster_entries = write_rasters(mea / "2d" / "rasters", p, cl, mesh, erosion)
    vakken_entries = write_vakken(mea / "2d" / "vakken", p, cl, erosion)
    write_catalogue(mea / "2d" / "catalogue_raster.csv", raster_entries)
    write_catalogue(mea / "2d" / "catalogue_vakken.csv", vakken_entries)
    write_smb_mat(mea / "smb", p, mesh, erosion, [e[1] for e in vakken_entries])
    print("  inputs and measurements")

    write_expected(out / "expected", p, mesh, runs)
    if variants:
        write_expected(out / "expected" / "plain_fm", p, mesh, [plain_run])
    times = [REFERENCE_TIME + timedelta(seconds=float(r.morft[-1])) for r in runs]
    times = [REFERENCE_TIME] + times
    write_matlab_script(
        out / "scripts" / "main_plot_synthetic.m",
        p.km0,
        p.km0 + p.length / 1000.0,
        times,
    )
    (out / "parameters.json").write_text(
        json.dumps(p.to_dict(), indent=2, default=str), encoding="utf-8"
    )
    write_readme(out, p, runs, mesh, variants)
    return out


def main(argv=None):
    ap = argparse.ArgumentParser(
        description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter
    )
    ap.add_argument("--out", type=Path, default=DEFAULT_OUT)
    ap.add_argument(
        "--force",
        action="store_true",
        help="replace an existing case created by this generator",
    )
    ap.add_argument(
        "--discard-matlab-reference",
        action="store_true",
        help=(
            "with --force: also delete Matlab D3D_plot results "
            "(simulations/*/mat, fig) in the case"
        ),
    )
    ap.add_argument("--no-variants", action="store_true")
    ap.add_argument("--no-verify", action="store_true")
    args = ap.parse_args(argv)
    print(f"Generating synthetic test case in {args.out}")
    out = generate(
        args.out,
        force=args.force,
        variants=not args.no_variants,
        discard_matlab=args.discard_matlab_reference,
    )
    if not args.no_verify:
        from verify import verify

        verify(out)
    size = sum(f.stat().st_size for f in out.rglob("*") if f.is_file()) / 1e6
    print(f"Done: {out} ({size:.1f} MB)")


if __name__ == "__main__":
    sys.exit(main())
