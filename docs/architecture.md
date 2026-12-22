# Delft3D_plot (Python): Architecture and Implementation Plan

**Current status (2026-11-30, v7.92):** the direct HYDROLIB-core dependency is removed from d3dplot (D121, §15.1b; WP R.0–R.12 done, as recorded in Appendix B). The removal is merged into `main` (`c91d8f0`). The distribution is renamed to `d3dplot` (D44, v7.48) because PyPI rejected `delft3d-plot`; `v0.2.0` is released on PyPI. The model-input readers are native; the MDU keyword table is generated from the Deltares specification (D123). The v1 implementation is complete locally for WP 0.1 (HYDROLIB-core, PR [#1278](https://github.com/Deltares/HYDROLIB-core/pull/1278), open, optional upstream work), WP 1.x–4.x, WP 5.2–5.5 and WP 6.1 (map1d). The first public release is complete; remaining post-release acceptance and implementation work is listed below. Delft3D 4 trim runs are supported for discovery, inspection, map reading and map2d processing (D120, §7.5a); trih/HIS output is read by the HIS analysis (D132; phases A to C implemented locally), and map1d is not. The user reports r209 and Rijn acceptance done (§13.4, §13.4a); evidence and WP 5.1 closure remain to be recorded. Plugin runtime handlers and SLURM submission remain open. PRF phase 1 (the `LineSampling` core, D114) and phase 2 (`.pli` reading and the persisted crossing-index cache, D116) are implemented locally (§15.7, WP 7.1 and 7.2); the PRF topology is read from the inspection grid file (D117). The `profile` analysis and section quantities are implemented locally (D118–D119). Its process core and its stage are implemented locally: profile, space-time and section figures, the CLI `plot` dispatch (the process stage writes caches only and the plot stage renders figures), and tests on the synthetic case, including an `fm_3d` section. Profile and section figures can be written as movies, one `movie.mp4` per figure folder (D133). Open: figure reuse under `if_changed` (§7.10; the stage currently reuses only under `never`) and the crossing-cache benchmark. **Post-release follow-up:** record the reported r209 and Rijn acceptance evidence (§13.4, §13.4a), and work the review items in §3.1 not marked *Resolved*. The `tools/process_project.py` wrapper is retired: `d3dplot run <config.yml>` and `d3dplot process <config.yml>` take the YAML configuration directly. The `d3dplot prepare` command is removed (D125); `d3dplot inspect` does the same work. The P-drive read-only rule covers development only; the tool's default output may sit on `p:\` (D124). The detailed status log that preceded v7.28 is in the git history of this file.

**Latest update (v7.91):** partly resolve RV-41: map2d renders extents outermost and frames sequentially, creating one map template per extent in normal plotting; targeted replot restricts rendering to its selected extent.

The decision log (§2) is the source for behaviour, and the review (§3.1) is the source for open issues. This document is self-contained: a new session should be able to continue from §0 alone.

Document map:
* §0 Session handover
* §1 Goals and constraints
* §2 Decision log
* §3 Review of the plan (what changed and why); §3.1 review of plan and implementation (v6.94)
* §4 Reference: Matlab `D3D_plot`
* §5 Reference: real data (`r209`)
* §6 Libraries and tools
* §7 Architecture
* §8 Specification of the v1 analyses
* §9 File formats
* §10 Configuration
* §11 Command line and user workflows
* §12 Validation catalogue
* §13 Quality and tests
* §14 Upstream contributions
* §15 Implementation plan
* §16 Risks
* §17 Open questions
* §18 Glossary
* Appendix A: Matlab → Python names
* Appendix B: history of this document

---

## 0. Session handover

### 0.1 What exists

| Item | Location | State |
|------|----------|-------|
| Repository | GitHub [V-Chavarrias/Delft3D_plot](https://github.com/V-Chavarrias/Delft3D_plot), local `c:\checkouts\Delft3D_plot` | `d3dplot` `v0.3.0` is prepared for PyPI; `v0.3.0rc0` was installed from TestPyPI in a clean Python 3.12 environment and passed import and CLI smoke tests. The user reports r209 and Rijn acceptance done (§13.4, §13.4a); evidence and WP 5.1 closure remain to be documented. |
| Plan (this file) | `docs/architecture.md` | v7.99 (RV-23/25/32/33/34/35/36/37 fixes and partial RV-41 map2d draw-once fix; view-level hooks and helpers D147; hook files D148; process-based plot groups, profile `if_changed` figure reuse and crossing-cache benchmark remain open; Codecov and coverage status in §13.7) |
| Licence | `LICENSE` | GPL-3.0 |
| Synthetic SMT and plain FM test case generator | `tools/synthetic_smt/` | Implemented and verified locally (§13.3) |
| Land-boundary converter (`.mat` cache → `.ldb`) | `tools/mat_to_ldb.py` | Implemented. Used to recreate the Maas land boundary (D45) |
| Generated synthetic case | `data_local/synthetic_smt_01/` | Git-ignored; regenerate with the generator |
| Recreated Maas land boundary | `data_local/maas/j21_ldb.ldb` (55.7 MB) | Git-ignored. 174 220 polylines, 2 343 057 points; read by HYDROLIB-core in 22 s, identical to the `.mat` |
| HYDROLIB-core modifications | §14.1–§14.3 (not required by d3dplot after D121) | WP 0.1 and both DIMR fixes are included in open PR [Deltares/HYDROLIB-core#1278](https://github.com/Deltares/HYDROLIB-core/pull/1278); local SonarCloud follow-up `69096c17` is not pushed |
| Python environment | `.venv/` (uv, Python 3.12) | Git-ignored. dfm_tools is installed editable from the local checkout; HYDROLIB-core comes from PyPI as dfm_tools' dependency (D121) |
| Package `d3dplot` | `pyproject.toml`, `src/d3dplot/` | WP 1.1–1.11 foundations, WP 2.1–2.3 execution, WP 3.1–3.5 map2d, and WP 4.1–4.5 river-km geometry, processing, plotting, and profile measurements implemented and locally validated; WP 4.6 sediment grouping implemented locally, runtime tests pending; map2d D100 labels use registry keys, figure fingerprints include effective appearance settings, and plotting now reuses one view per extent across frames |
| map1d analysis | `src/d3dplot/analyses/map1d/` | WP 6.1 implemented locally: configuration, branch-chain geometry, quantity-engine-backed 1D reads using MDU/`.sed` context, guarded per-time caches fingerprinted by those inputs, shared profile/all-times/space-time views, a substrate `section` view for layered variables (D137) with guarded per-time section caches (D138), comparisons, optional river-km coordinates, measurement overlays, multiple axis-limit sets, processing-helper routing, and the full supplied YAML acceptance |
| Configuration design | §2 decisions D57–D59, D69–D70, D86–D89 | Nested `times` object, Matlab-compatible one-based time and bed-layer indices, configurable active-sediment threshold, shared `map.render`, SMB sediment-class grouping, Windows mapped-drive path preservation, and elapsed morphological-time origin handling; WP 1.3 complete locally; plugin config integration deferred to the analysis registry |
| Validation framework | `src/d3dplot/validate/` | WP 1.4 complete locally: report serialization and static V-CFG-001..006 checks (limit rows, D130) |
| Model-input adapters | `src/d3dplot/model_input/` | WP 1.5 implemented locally; MDU, `.mor`, `.sed`, DIMR, V-MDU-001, and real r209 read-only validation complete |
| HYDROLIB-core removal | §15.1b, D121–D123 | Done and merged into `main` (R.0–R.12; `c91d8f0`). The MDU keyword module (R.4) is generated from `mdu.json` under the Deltares contributor's statement that it may be used (D123). Q1–Q3 answered (§17) |
| Simulation discovery | `src/d3dplot/simulation/` | WP 1.6 implemented locally; synthetic FM/SMT cases pass; prior read-only r209 discovery took 99.283 s; current `d3dplot info` took 337.905 s for 195 sub-runs and 44 partitions |
| Simulation status | `src/d3dplot/simulation/status.py` | WP 1.7 implemented locally; synthetic statuses pass; real r209 is finished with no validation issues; bounded status scan 27.371 s |
| Output store | `src/d3dplot/store/` | WP 1.8 implemented locally; guarded marked roots, atomic writers, fingerprints, and input snapshots are tested |
| Labels | `src/d3dplot/labels/` | WP 1.9 implemented locally; all 47 registered canonical quantity names resolve to packaged translation keys, alongside legacy aliases |
| Variables | `src/d3dplot/variables/` | WP 1.10/WP 2.2a complete locally; WP 2.2b sampling and vertical-request groundwork is implemented; 24 raw and 23 derived v1 specs, dependency resolution, per-time caching, formula callbacks, grid operators, aliases, NetCDF candidates, suggestions, and generated documentation. PRF phase 1: `LineSampling` core with per-fingerprint plan caching (`line_sampling.py`, D114) is implemented locally; the `.pli` reader and the persisted crossing-index cache (D116) are implemented locally; the topology reader from `grid.nc` (D117) is implemented locally; section quantities and the `profile` analysis are implemented locally (D118–D119), with a tested `fm_3d` section; remaining profile work is `if_changed` figure reuse and the crossing-cache benchmark |
| CLI | `src/d3dplot/cli.py` | WP 1.11/WP 2.4 implementation: `info`, `variables`, `schema`, `validate`, `inspect`, `status`, `clean`, `process`, `run`, no-overwrite `init`, and guarded non-submitting `slurm write`; native multi-simulation processing, reprocess policies, executor/shard overrides, and config-only analysis plugins are implemented. Diagnostic setup failures exit cleanly; unknown simulation filters use exit 2 |
| Synthetic-case pytest fixture | `tests/conftest.py` | Session-scoped fixture generates and verifies in pytest's temporary folder (WP 1.2) |
| CI and documentation site | `.github/workflows/ci.yml`, `mkdocs.yml` | On 2026-11-30, the full suite before RV-24 passed 617 CI-eligible tests (10 `requireslocaldata` tests deselected), with 76% branch coverage (§13.7). The RV-24 map and diagnostic plotting regressions pass locally; CI collects and uploads coverage on Ubuntu/Python 3.12, and the user reports CI and Codecov verification completed |
| Matlab reference results of the synthetic case | `data_local/synthetic_smt_01/`, `data_local/synthetic_smt_02/` | Original v0.1.0 references preserved. Current v0.3.0 case has five bed-level and specific-discharge maps per simulation and 15 SMB files per simulation; numerical references are complete. Matlab's later SMB figure stage exits in `fig_1D_01` on a measurement-overlay size mismatch; numeric comparisons pass. |
| Agent guidance for development | `AGENTS.md`, `.github/instructions/plotting.instructions.md`, `.github/skills/{add-analysis-or-option,upstream-contribution}` | Done (§13.6) |
| User-facing workflow skills | `src/d3dplot/skills/` | Three packaged resources for creating input, replaying a figure, and troubleshooting; copy a skill folder into a workspace skill directory for VS Code discovery |

Workspace (`Delft3D_plot.code-workspace`) with sibling checkouts used as reference and dependencies:

| Checkout | Path | Use |
|----------|------|-----|
| oet_matlab | `c:\checkouts\oet_matlab` | Matlab reference. `D3D_plot` is in `applications/vtools/D3D/plot/` |
| HYDROLIB-core | `c:\checkouts\HYDROLIB-core` | Reference for the Deltares MDU and polyline formats only; d3dplot has no run-time dependency (D121) |
| dfm_tools | `c:\checkouts\dfm_tools` | Model output reading |

### 0.2 Rules that must never be broken

1. **Developing d3dplot never modifies, creates or deletes anything on the P-drive (`p:\`).** This covers code, tests, documentation, the agent, and acceptance runs. Reading is allowed, and real project data there may be inspected read-only. The tool itself is not bound by this rule for its *outputs*: by default each simulation's output goes to `<simulation folder>\d3dplot\` (D10, D124), which is on the P-drive for P-drive projects. Development tests and runs set `output.root` or `simulations[*].output_dir` to a local folder. The generator refuses to write to `p:\`.
2. Inputs of the tool are never modified (§7.17).
3. Do not commit project data. `data_local/` is git-ignored.
4. Every commit message ends with the trailer `Co-authored-by: Copilot <223556219+Copilot@users.noreply.github.com>`.

### 0.3 Environment and practical notes

```powershell
# from c:\checkouts\Delft3D_plot (Windows PowerShell 5.1)
uv venv .venv --python 3.12
uv pip install --python .venv\Scripts\python.exe -e c:\checkouts\dfm_tools rasterio scipy h5py shapely pyyaml
.venv\Scripts\python.exe tools\synthetic_smt\generate.py --force      # regenerate + self-check (~1 min, ~87 MB)
```

* **PowerShell 5.1**:
  * there is no `&&`; use `;` and `if ($?) {…}`;
  * native programs writing to stderr (git, uv, python) make PowerShell report errors even on success, so check the exit code or the output;
  * multi-line commit messages must be written to a UTF-8 file and committed with `git commit -F <file>`. Inline quotes break the arguments.
* Git warns "CRLF will be replaced by LF": expected (`.gitattributes` uses `eol=lf`).
* Opening one `r209` sub-run with dfm_tools takes about 75 s (§5.3). Do not do this in loops.

**Verified environment** (2026-10-25; everything in this document was tested with these versions). Minimum versions in `pyproject.toml` start from these and are relaxed only when CI proves it.

| Package | Version | Package | Version |
|---------|---------|---------|---------|
| Python | 3.12.7 | dfm_tools | 0.47.1 (checkout `2f1fc680`, 2026-10-24) |
| hydrolib-core | 1.5.0 (PyPI, transitive via dfm_tools; checkout `14cdeffe`, 2026-10-23; not used by d3dplot after WP R.10) | xugrid | 0.15.3 |
| xarray | 2026.9.0 | netCDF4 | 1.7.5.1 |
| numpy | 2.5.4 | pandas | 3.1.0 |
| scipy | 1.18.1 | shapely | 2.2.0 |
| geopandas | 1.2.0 | pyogrio | 0.13.0 |
| rasterio | 1.5.2 | matplotlib | 3.11.2 |
| pydantic | 2.14.1 | h5py | 3.16.0 |
| oet_matlab (reference) | checkout `ea3ad2482`, 2026-10-14 | | |

APIs the design relies on (check them first when upgrading):
* `dfm_tools.open_partitioned_dataset(file_nc, remove_ghost=True, **xr_kwargs)`;
* `xugrid.Ugrid2d.to_dataset()`;
* `shapely.contains_xy`, `shapely.touches`;
* `rasterio.open(...).read(window=...)`.

### 0.4 Where to continue

`d3dplot` v0.2.0 is released. Current follow-up work:

1. The user reports r209 and Rijn acceptance cases are done (§13.4, §13.4a).
   Record their results and evidence, then review the remaining WP 5.1 closure
   criteria; no acceptance run was performed in this session.
2. Work the review items marked "after first release" in §3.1, in the order of
   §3.1.7.
3. Complete open profile work: `if_changed` figure reuse and the crossing-cache
   benchmark. An `fm_3d` section test now passes.
4. Plugin runtime handlers (WP 2.4) and SLURM submission remain deferred.

The HYDROLIB-core removal (D121, §15.1b, WP R.0–R.12) is complete; d3dplot has
no direct dependency on it. PR [#1278](https://github.com/Deltares/HYDROLIB-core/pull/1278)
remains optional upstream work, not a release blocker. See [upstream.md](./upstream.md).

Rules for new work: conventional commits with the Copilot trailer, one WP per branch (RV-03 accepted by the user). Do not push or open a pull request unless asked. Per-WP completion history is in §15 and Appendix B; the detailed log that preceded v7.28 is in the git history of this file.

---

## 1. Goals and constraints

### 1.1 Goal

A script-based Python tool that postprocesses Delft3D results and makes figures, replacing the Matlab tool `D3D_plot` (OET). It is not a 1:1 translation: concepts are kept, internals and names are redesigned.

### 1.2 Requirements

| # | Requirement | Design consequence |
|---|-------------|--------------------|
| R1 | Script-based | Python script or YAML file + CLI |
| R2 | `D3D_plot` is the functional reference | §4 documents what is kept |
| R3 | Reuse dfm_tools and xugrid for model output; model input is read by d3dplot's own readers (D121) | §6. Gaps in dfm_tools or xugrid are contributed upstream (§14) |
| R4 | Professional project: docs, version control, standards | §13.1 |
| R5 | Extensive test bench | §13 |
| R6 | Linux and Windows | `pathlib`, `spawn` start method, CI on both, short paths (§7.18) |
| R7 | Parallel processing and plotting | §7.13 |
| R8 | Process first, plot later; replot from processed data | Two stages with a persistent cache (§7.10) |
| R9 | Validate all input before processing | §7.4, §12 |
| R10 | Never modify inputs | §7.17 |
| R11 | Plot measurements with model results | §7.15 |
| R12 | Robust to imperfect real output (corrupt partitions, mismatching metadata) | §5, §7.6, §12 |

### 1.3 Scope of version 1

* Model types: **D-Flow FM** (plain or DIMR, partitioned or not) **and SMT** (FM-based), plus **Delft3D 4 trim maps** (D120, §7.5a) for discovery, inspection, map reading and map2d processing. Both FM types are first-class: a plain FM simulation is handled as a simulation with **exactly one sub-run**, so every component (discovery, merge plan, time axis, status, quantity engine, tasks, cache) has one code path for both (§7.5, §7.13). Tests cover both kinds (§13.3).
* Analyses: **M2D** (`map2d`) and **SMB** (`river_km_statistics`), including measurements.
* Executors: serial and a local process pool. SLURM is a stub.
* Figures: PNG.
* Labels: English, Dutch, Spanish.

---

## 2. Decision log

Status: **A** = agreed with the user; **P** = proposed in this plan and awaiting review.

| ID | Decision | Rationale | Status |
|----|----------|-----------|--------|
| D1 | v1 analyses: M2D and SMB | User priority | A |
| D2 | v1 models: D-Flow FM and SMT | User priority | A |
| D3 | Cache in NetCDF; one grid file per simulation; **one data file per time step** | Simple, parallel-safe writes; resumable | A |
| D4 | Public GitHub repository, GPL-3.0 | dfm_tools is GPL-3.0 | A |
| D5 | Gaps are contributed upstream through branches/PRs | Reuse | A |
| D6 | Local process pool on Windows and Linux; SLURM stub in v1 | User | A |
| D7 | No reading of Matlab JSON configurations | User | A |
| D8 | Descriptive option names, not Matlab abbreviations (Appendix A) | Readability | A |
| D9 | SMB geometry as Matlab, with a fixed river-km file format; Rijn/Maas rules detected from the file tags | User | A |
| D10 | Output in a `d3dplot/` sub-folder of each simulation folder, with overrides | User | A |
| D11 | PNG only in v1, behind a writer registry | User | A |
| D12 | Labels from separate dictionaries (as `labels4all`), languages en/nl/es | User | A |
| D13 | Measurements: rasters (GeoTIFF/VRT) and polygon shapefiles for M2D; `.mat` **v5/v7** accepted for SMB and converted to NetCDF (v7.3/HDF5 later; V-MEA-006) | User; the real files are v5/v7 (read with scipy) | A |
| D14 | Inputs are never modified | User | A |
| D15 | Rivers, cutoffs, measurement formats and polygon filters are data or plugins | User: "the architecture should be general" | A |
| D16 | Colour limits can come from the measurement range | User | A |
| D17 | Misaligned measurement rasters are resampled, not shifted by half a cell | User | A |
| D18 | Measurement time zone: configured, otherwise the model's | User | A |
| D19 | Synthetic SMT case generated locally; no frozen copy committed | User | A |
| D20 | **Land boundaries are input as `.ldb` only**. Parsed results are cached | User | A |
| D21 | **Model output is read through a per-simulation merge plan**. dfm_tools/xugrid build the merged grid once (§7.6) | Measured: 75 s vs 1 s per `r209` sub-run (§5.3) | A (general terms, v6.6) |
| D22 | **The MDU is read with HYDROLIB-core `ResearchFMModel(path, recurse=False)`**, after HYDROLIB-core is modified to accept the missing keywords (§14.1). `.mor`/`.sed` are read with HYDROLIB-core's INI parser until HYDROLIB-core has typed models for them | User: "read the mdu with the right file in hydrolibcore and modify the file to accept morphopol and the other flags"; reuse (R3) | A (v6.2; replaces "tolerant parser"; model-input reader superseded by D121) |
| D23 | **Corrupt or inconsistent partitions are detected**. `time`/`morft` come from the partition majority. Affected faces are **masked** (NaN) and every masking is written to the diagnostic file (D41) | `r209` sub-run 0, partition 0021 is corrupt (§5.2); user | A |
| D24 | Times are stored internally as time-zone-aware UTC and shown in the model time zone. Cache file names use the hydrodynamic time | xarray drops the offset; morphological time is not unique (§7.8); user: time zones must be handled | A |
| D25 | When several outputs share a morphological time, select the **last** one, and write the choice to the diagnostic file (D41) | Morphological time repeats during spin-up (§7.8); user | A |
| D26 | Cache values in **float32** by default (`output.dtype: float64` optional). Computations (selections, SMB statistics, differences) are done in float64 in memory; only the stored values are float32 | User: faster reading and writing, enough for visualisation. float32 has ~7 significant digits: 1 mm on a bed level of 1 000 m | A (v6.3; replaces float64) |
| D27 | **Unit of work of the process stage**: one `ProcessTask` per (simulation × sub-run × **block of times**), serving **all analyses** at once. It opens the sub-run's map files once, asks the quantity engine for every quantity any analysis needs at the times of the block (each raw variable read once), and lets each analysis reduce the arrays in memory and write its own files (one per analysis, quantity, selection, time). Only outputs whose fingerprint is missing or stale are computed; tasks with nothing missing are skipped. Tasks run in parallel; SMT parallelises over sub-runs, plain FM over time blocks (§7.13). Revised in v6.5–v6.7; originally one task per (simulation × sub-run × analysis) | Avoids reading the same variable once per analysis; plain FM simulations (one sub-run) also run in parallel (§7.13, §7.9a) | A |
| D28 | Environment and packaging with **uv** + `pyproject.toml` (hatchling) | Already used, fast, pip-compatible; GDAL via rasterio wheels | A |
| D29 | Draw-once plotting with matplotlib `PolyCollection` directly; xugrid only for grid objects and rasterising | Speed (§7.14); visible faces are selected from cached geometry and static artists are reused within each plot group | A |
| D30 | Windows path length: keep paths short and warn above 240 characters | P-drive paths are long; Windows MAX_PATH is 260 | A |
| D31 | No dask in the processing path. Parallelism only at task level, with single-threaded libraries in workers | Avoids nested parallelism and memory blow-ups | A |
| D32 | Configuration: pydantic v2 models; YAML read with `yaml.safe_load`; CLI with typer | Typed, schema export | A |
| D33 | The CRS comes from the configuration when map files have EPSG 0 | `r209` has EPSG 0 | A (v5) |
| D34 | Validation includes a read-only **inspect** phase that builds the required metadata cache from the first sub-run's grid plus every sub-run's time metadata. No value processing starts before a clean report; runtime-only checks are listed explicitly (§7.4) | "Validate first" needs the grid/time metadata, while later-sub-run topology is assumed equal (§7.6) | A |
| D35 | **Recursive fingerprints** over all result-affecting inputs and upstream artefacts; content hashes for small inputs, stat-based identity for model output (§7.10) | Stale-cache safety (independent review) | A |
| D36 | The first sub-run's partition identity, `globalnr`, and topology build the single merge plan reused by every sub-run; later sub-runs provide time/`morft` metadata only and are assumed to share the grid (§7.6) | The grid is invariant across SMT sub-runs; scanning large topology arrays in every sub-run dominated inspection time | A |
| D37 | Deterministic sharding with a blake2b digest of canonical task keys | Python `hash()` is randomised | A |
| D38 | Fixed UTC offsets only (no named time zones with DST); CF numeric UTC on disk | D-Flow FM uses offsets | A |
| D39 | SMB geometry: boundaries inclusive for regions, shared cut lines to the lower segment; invalid or overlapping segments are errors unless overridden | Determinism (independent review) | A |
| D40 | Every output path contains its subject (simulation, simulation_vs_reference, or all_simulations) | No two tasks write the same file | A |
| D41 | **Every run writes a diagnostic file** `logs/d3dplot_<timestamp>.dia` recording what was done: inputs, choices (selected times, duplicates resolved), masked corrupt outputs, reused/rebuilt cache, files written, warnings, errors (§7.19) | User: "make sure a dia file is created with what is being done" | A |
| D42 | **Background tiles with contextily** (as recommended by dfm_tools, which deprecated its own `plot_background`) and contextily's persistent on-disk cache (`tiles_cache_dir`). This replaces Matlab's `earth_tiles` cache (`plotMapTiles`) | User; dfm_tools | A |
| D43 | Land boundaries `.ldb` have the `.pli`/`.pol` (Tekal) format and are read with HYDROLIB-core `PolyFile` | User; verified (§3 F6) | A (reader superseded by D121) |
| D44 | **Distribution on PyPI** as `d3dplot` (same as the import and CLI name), published from GitHub Actions with PyPI Trusted Publishing on version tags. PyPI rejected `delft3d-plot` with "Invalid project name" on 2026-11-12 (TestPyPI accepted it); `d3dplot` was accepted on both indexes, so the distribution is renamed (v7.48) | User | A |
| D45 | The Maas land boundary is recreated from the Matlab cache `j21_ldb.mat` as `.ldb` with `tools/mat_to_ldb.py`, into `data_local/maas/j21_ldb.ldb`. The original polyline names are not in the `.mat`, so blocks are named `L000001…` | User: "recreate it from the mat file"; the source `.ldb` is unknown | A |
| D46 | **Common figure finalisation** for every figure of every analysis (present and future): one function applies fonts and sizes, legend/labels language, user hooks (Matlab `function_handles`), metadata, saving through the writer registry, and closing (§7.14a) | User; Matlab repeats this per figure function (`apply_adhoc_functions`, `fig_print_close`) | A |
| D47 | **Reusable plot building blocks**: the map view (grid values, extents incl. windows along a river-km file, river-km labels from a possibly different river-km file, land boundaries, tiles, measurements panel) and the line view (lines or stacked areas) are shared by M2D, the SMB diagnostic maps and future analyses (§7.14b) | User; Matlab reuses `fig_M2D` for SMB in-polygon maps | A |
| D48 | **Agent guidance**: always-on `AGENTS.md` (principles: plan first, read-only P-drive, reuse HYDROLIB-core/dfm_tools, performance, finalisation, names, time, diagnostics), a plotting file instruction, and two skills (`add-analysis-or-option`, `upstream-contribution`) (§13.6) | User: future agent development must follow the plan | A |
| D49 | The user is a contributor of HYDROLIB-core and dfm_tools. Upstream changes are developed locally in the checkouts; branches, issues and PRs are created when the user decides (§14, skill `upstream-contribution`). Recommended: commit on a **local feature branch** from the start (no access needed); committing on local `main` is possible and can be moved to a branch later | User | A |
| D50 | **Quantity engine**: one central service resolves requested quantities (raw or derived, e.g. Froude, vorticity), reads each raw input once per (sub-run, time) through the merge plan, computes derived quantities in dependency order, and is the only reader of model output for all analyses (§7.9a). The merge plan includes edges for edge-located inputs | User; Matlab `gdm_read_data_map_simdef` | A |
| D51 | HYDROLIB-core PR 1 scope: **6 `[sediment]` keywords** (`dredgeFile`, `morCFL`, `DzbDtMax`, `morphoPol`, `inMorphoPol`, `upperLimitSSC`) and **3 `ResearchGeometry` keywords** (`circumcenterMethod`, `circumcenterTolerance`, `calculateBedLevelOverNonActiveLinks`); the other missing `[sediment]` keywords will be deprecated and are not added (§14.1) | User; agreed with the HYDROLIB-core maintainer | A |
| D52 | Second acceptance case: the Rijn **plain FM** run `D16000` (§5.5, §13.4a) | User | A |
| D53 | **Physical constants from the model**: `g` (MDU `Ag`), `ρ` (MDU `Rhomean`) per simulation, `ρ_s` per sediment fraction (`.sed` `RhoSol`); D-Flow FM defaults when absent; values written to the `.dia` (§7.9a) | User | A |
| D54 | **All quantities of the §7.9a catalogue are in v1**, including the 3D ones (layer mean, chloride mass, residence times, vertical selections), and the stream functions. Exceptions: `morphodynamic_celerity` (ECT is not ported or coupled for now) and the section quantities, which belong to PRF (D55) | User | A |
| D55 | **Reading along a line (plot type PRF) is a second phase.** v1 reads quantities on the whole grid only (faces, edges internally). The engine already takes a `Sampling` argument (§7.9b) so that line sampling, the section quantities and the PRF analysis can be added later without changing the engine, the store or the analyses of v1 | User | A |
| D56 | `Geometry.inifieldfile` accepts a `DiskOnlyFileModel` as well as `IniFieldModel` when `recurse=False`, preserving path-only loading and allowing `ResearchFMModel(path, recurse=False)` to load MDUs that reference an initial-fields file | Reproduced on the synthetic MDU and real `r209` before the new keywords are reached; user approved this WP 0.1 scope expansion on 2026-10-26 | A |
| D57 | Time selection uses one nested `times` object: `at` selects `all`, `last`, explicit times, indices, or a range; `axis` selects hydrodynamic or morphological time; `tolerance` controls matching. Measurement-specific tolerances remain scoped to their measurement settings | User selected the §10.2 nested YAML shape over the separate Appendix A names | A |
| D58 | The map rendering mode is `map.render` in the shared `MapViewConfig`; `figure` contains global figure styling and output settings | User selected the shared map-settings path over `figure.render` | A |
| D59 | WP 1.3 validates and exports schemas for the built-in analyses only. Plugin config discovery, validation, and schema integration are delivered with the `d3dplot.analyses` entry-point registry | Keep WP 1.3 bounded and define the plugin config contract alongside the analysis registry | A |
| D60 | When both are configured as lists, `figure.x_limits` and `figure.y_limits` must have the same number of rows (V-CFG-004) | User selected row-count validation for the two per-figure axis-limit lists | A |
| D61 | Simulation discovery uses a bounded thread pool (up to 64 workers) for I/O-bound sub-run tasks; small cases remain serial, and netCDF4 access is serialized | Read-only r209 discovery with 64 workers found 195 sub-runs and 8,580 map files without issues in 99.283 s; 16 workers took 131.981 s | A |
| D62 | WP 1.10 provides metadata for v1 quantities before the engine exists: resolve canonical names, Matlab aliases, and registered NetCDF names case-insensitively while preserving candidate spelling for file reads; unknown names raise V-VAR-001 with up to three canonical suggestions. Compute callbacks and dependency execution are added in WP 2.2a/b | The registry and CLI need stable names before model-output processing is implemented | A |
| D63 | At the WP 1.11 stage, `info`/`variables` inspected only the first map-file header per sub-run and `validate` combined config checks, variable-name/raw-field availability checks, and discovery without building inspect caches; `init` refused to overwrite an existing target. An unregistered raw NetCDF name is accepted only when present in the selected simulation | Deliver useful CLI commands before the merge-plan/inspect phase existed, and protect existing user configuration | A |
| D64 | WP 2.1 adds `inspect cfg.yaml [--simulation label]` to build or reuse guarded grid and merge-plan caches; `validate` runs the same inspect phase only when earlier config, discovery, and variable checks have no errors. `info`/`variables` remain read-only | Expose the output-inspection phase consistently while avoiding cache writes for already-invalid project inputs | A |
| D65 | Develop and run automated acceptance against local synthetic data first. Defer P-drive acceptance runs until the planned local-data work packages and tests are complete; then perform the required model-data acceptance read-only, with `output.root` on a local drive. This changes sequencing, not acceptance requirements | User proposed avoiding expensive network-model runs during development while retaining final real-data verification | A |
| D66 | With `times.tolerance: null`, explicit time requests select the nearest available output without a distance limit. A configured tolerance remains a hard maximum distance | User selected unbounded nearest-output matching for the unset default | A |
| D67 | Build the edge merge plan and edge reader in WP 2.2; WP 2.2a consumes that plan for edge quantities | User selected implementation in WP 2.2 to resolve the overlap between the work-package descriptions | A |
| D68 | Match Matlab's velocity direction as degrees clockwise from geographic north (`mod(degrees(atan2(u_x, u_y)), 360)`). Match its grain-size percentile calculation by linearly interpolating in diameter between cumulative fractions, with endpoint diameters `D_1/2` and `2·D_n`; return NaN when the fraction sum is outside `1 ± 0.001` | Verified against `EHY_getMapModelData` and `grain_size_dX_mat`/`grain_size_dX`; the catalog requires these Matlab conventions | A |
| D69 | Preserve Matlab time-selector semantics in `times.at`: `NaN` anywhere in a selector vector selects all outputs; positive `Inf` selects the last output and may be combined with one-based integer indices; integer selectors are one-based (`1` is the first output). Python configuration also accepts the readable `all` and `last` spellings and `{indices: [...], include_last: true}` for the mixed form | User requested Matlab behavior and selected one-based indexing for both integer forms | A |
| D70 | `ba_mor` is `morphological_active_area`, not morphological volume: return face area when total sediment thickness is at least `active_sediment_thickness_threshold_m` (default `0.001 m`), otherwise zero. The threshold is configurable per analysis | Matlab `gdm_read_data_map_ba_mor` applies `Ltot_thres = 1e-3` and zeros area only when `Ltot < Ltot_thres`; user clarified the physical meaning and requested a configurable threshold | A |
| D71 | Water-level rate uses the interval between consecutive map outputs. When `mesh2d_s0` is available, compute `(s1 − s0)/Δt`; otherwise compute `(s1[current] − s1[previous])/Δt`. The first output has no preceding map interval and returns NaN. The source choice is recorded in the diagnostic file | User clarified the reference behavior after the Matlab reader's `timestep` use was found to conflict with the original wording | A |
| D72 | `variable_limits_mode: {days_since: date}` sets each frame's colour limits to `[0, max((time_UTC − date_at_UTC_midnight).days, 0)]`, retaining fractional days and overriding configured numeric bounds | Matches Matlab `gdm_plot_M2D.fcn_clims_type` (`clims_type=2`) | A |
| D73 | When hooks are configured, `figure.hooks_mode` defaults to `rebuild`: create a fresh figure for every image so arbitrary hook mutations cannot leak between frames. With no hooks, continue reusing the draw-once template. `per_image` remains an explicit opt-in to snapshot/restore of common mutations | User selected rebuilding hooked images as the safe behavior; snapshots cannot undo every possible Matplotlib mutation | A |
| D74 | Built-in river-km providers are versioned package data for Rijntakken, Maas, and generic rivers. Provider dispatch uses the fixed-file branch tags case-insensitively; provider rules resolve track branches and bend cutoffs, while generic multi-branch files require an explicit branch assignment. `branches` accepts one branch to broadcast or one branch per requested km centre | Keep provider data separate from geometry code as required by D15 and WP 4.1; make branch selection deterministic | A |
| D75 | WP 4.2 prepares region and segment membership/check results; diagnostic maps are rendered in WP 4.4 through the shared `MapView` and common finalisation, not by a separate WP 4.2 plot | Reconcile the WP 4.2 package row with the shared-view diagnostic-map specification in WP 4.4 (D46–D47) | A |
| D76 | V-SMB-011 coverage is measured only for region face centres between the perpendicular endpoint planes through the first and last river-km edges; lateral distance from the centreline is unrestricted for this range test | Detect an undersized corridor without warning for region faces beyond the configured km span | A |
| D77 | WP 4.2 exposes deterministic geometry and assignment results in memory; WP 4.3 wires these into the guarded NetCDF geometry caches together with the SMB prepare stage | The execution layer does not yet provide an analysis `GeometryTask`; keep this package independently testable and avoid adding an unused writer | A |
| D78 | `segment_membership` figure bounds are the segment-polygon bounds padded by 10% of the larger dimension on every side | The diagnostic specification requires a segment-centred window with margin but no numeric margin; this deterministic rule keeps neighbouring geometry visible | A |
| D79 | Configured SMB time-average selections are supplementary selections in the shared process plan; duplicate output indices are merged so the quantity engine reads each output once | Plot-stage averages must have processed caches for every selected output without creating duplicate processing work | A |
| D80 | Plotters treat both the declared UGRID fill value and `-1` as face-node padding; other negative indices remain invalid | Inspection normalizes masked connectivity to `-1`, while xugrid may expose a different declared `fill_value` for the same cache | A |
| D81 | Standalone `measurements convert` requires a fixed `--time-zone`; analysis loading uses `ProfileMeasurementsConfig.time_zone` or the inspected model offset. Conversion writes guarded, no-overwrite NetCDF files and never modifies `.mat` inputs | Matlab datenums contain no timezone, while standalone conversion has no model time axis from which to inherit the offset (D18) | A |
| D82 | The synthetic Matlab comparison uses `qsp` for derived-map parity. Matlab's vorticity helper currently returns 2,800 values while `grd.mat` exposes 6,406 face centres, without a corresponding subset index; defer vorticity parity until that mapping is available | Observed while generating the v1 synthetic Matlab references; do not compare a partial, unmapped field to the full Python grid | A |
| D83 | The v1 SLURM command writes a guarded single-node array-job template without submitting it. The cluster-visible YAML path is supplied as `D3DPLOT_CONFIG`; zero-based `SLURM_ARRAY_TASK_ID` and `SLURM_ARRAY_TASK_COUNT` form `--shard i/N`. `--dry-run` prints the template without creating output | Avoid assuming that a local config path is visible on the cluster or that submission should happen automatically; multi-node execution remains deferred | A |
| D84 | Release tags build distributions, but publishing and GitHub-release jobs require repository variable `D3DPLOT_RELEASES_ENABLED=true`; prereleases publish only to TestPyPI, while final tags publish to TestPyPI before PyPI and create the GitHub release after PyPI | Keep tag-triggered builds testable without accidental publication; WP 0.2 is not released yet | A |
| D85 | Inspect partition metadata across independent sub-runs using a bounded thread pool from D61, preserving result order and the NetCDF4 read lock | Eight r209 sub-runs took 59.704 s serially and 42.830 s with the bounded pool; all metadata and warning results matched | A |
| D86 | Explicit vertical layer selections use Matlab's one-based indexing; layer 1 is the top bed layer. Convert to zero-based NetCDF array indices only inside the quantity engine | Matches Matlab `layer` selectors and avoids exposing Python array offsets in project YAML | A |
| D87 | Sediment-class grouping is a shared quantity-component utility. SMB computes segment statistics per fraction first, then sums those statistics into configured grain-size classes before caching; exact custom limits belong to the higher-diameter class at every boundary (D136), and empty classes are omitted. `fraction_grouping` names the affected variables, limits in metres, and class labels. Include grouping settings in cache selection identity. | Ports the shared Matlab `gdm_group_idx` behavior without duplicating it in each analysis; harmonizes its default and one-limit boundary rules, correcting its multi-limit final-boundary exception | A |
| D88 | Preserve a Windows drive-qualified path when canonicalization changes its drive letter into a UNC path; use that drive-qualified path for configured inputs, discovery, file reads, diagnostics, and fingerprints | A mapped drive may be accessible through its drive letter even when its UNC spelling is not usable by the process; silent path rewriting can make a valid configured input appear missing | A |
| D89 | When `morft` is expressed as elapsed seconds (or another supported standalone time unit), decode it using the origin in that map's CF `time` units; retain explicit CF origins on `morft` when present | D-Flow FM output can encode morphological time as elapsed units without an epoch; the hydrodynamic time coordinate provides the shared model origin needed for date-based selection | A |
| D90 | Log parent-owned phase starts in `.dia`; log task starts/outcomes and detailed river-km, polygon, and profile-measurement input/cache operations in `.log`, flushing each start before the work begins | The user needs Matlab-like visibility into the active operation during long-running processing; keep user-facing diagnostics and detailed technical progress in their existing files | A |
| D91 | Log map2d and river-km analysis starts/completions, time steps, quantity evaluation and raw reads, and processed-cache writes in `.log`; keep phase summaries in `.dia` | Per-task records alone do not tell the user which analysis or operation is currently active; detailed records make long-running processing observable without changing user-facing diagnostic content | A |
| D92 | Build or reuse one `grid.nc`/`merge_plan.nc` pair per simulation from sub-run 0, and build or reuse `times.nc` from `time`/`morft` metadata across all sub-runs; do not rescan later-subrun topology in `inspect`, `validate`, or plotting | The grids are invariant between sub-runs; different simulations have separate caches, and the expensive grid metadata is not needed to select or plot time-varying values | A |
| D93 | Persist every valid-configuration validation or inspection report as a timestamped, guarded file under the reference output root's `tables/`; use the requested text/JSON format for validation and text for inspection | Reports must remain available after the command exits without shell redirection; model inputs stay read-only and output writes remain guarded | A |
| D94 | `merge_plan.nc` contains one simulation-wide mapping with no `plan_of_subrun` or plan dimension; all SMT sub-runs and the single plain-FM sub-run use it | Different simulations can have different grids, but an SMT simulation does not change grid between sub-runs | A |
| D95 | SMT discovery reads/parses the MDU, `.mor`, and `.sed` metadata only from sub-run 0 and rebases that template for later sub-runs; opening every map file briefly for NetCDF-header validation is optional and disabled by default via `check_map_headers` | SMT sub-runs share model-input settings; thousands of network-file opens are unnecessary for normal discovery | A |
| D96 | When `track: MA` selects the Maas provider, use tag `MA` for km ≤ 230.0 and `BM` for km > 230.0, even when the input file does not contain `BM` (coordinate lookup then reports missing branch data) | The user confirmed the Maas input convention; explicit track selection takes precedence over file tags | A |
| D97 | Rijntakken track selection follows Matlab `branch_rijntakken.m` defaults: Waal-family tracks (`WA`, `WL`, `BO`, `NI`) use `WA` above km 867 and do not switch to `BO`/`NI` unless a future explicit option enables Matlab's `NI_BO` argument | Preserve the default Matlab call used by `gdm_load_rkm_polygons.m`; do not infer optional branches from file tags | A |
| D98 | River-km geometry construction enables Matlab-style linear endpoint extrapolation when a selected branch's requested km lies just outside its available point range; direct provider calls remain strict, and each extrapolation is logged | Matlab `convert2rkm` extrapolates from the first/last branch segment; this is needed for the Maas MA/BM boundary gap | A |
| D99 | Reuse parsed first-sub-run sediment metadata for all SMT sub-runs; when `.sed` provides `SedMinDia`/`SedMaxDia`, use their geometric mean as the effective diameter, matching Matlab `D3D_read_sed` | The referenced sediment file contains diameter ranges rather than `SedDia`; rereading later sub-runs is unnecessary and left derived quantities without diameters | A |
| D100 | Map2d titles show only the formatted model time; default `figure.time_format` is `yyyy-mm-dd HH:MM`, map axes show localized x/y coordinate labels, colorbars show quantity and unit. Colormaps follow one convention in `plotting/colormaps.py` (`default_colormap`, `resolve_colormap`): `turbo` for values, `RdYlBu` for time-difference maps, `RdYlGn` for between-simulation differences, for every figure type (map2d, map1d, river-km, profile). An explicitly configured `map.colormap` overrides it. Resolved configurations preserve whether `map.colormap` was explicit | Make map figures self-explanatory and consistent across figure types while preserving explicit user colormap overrides through CLI resolution and replay | A |
| D101 | Duplicate profile measurement river-km coordinates keep the last source row; the choice is logged and measurement caches use a bumped algorithm version | Match the requested last-value behavior while preserving deterministic cached measurements | A |
| D102 | River-km plotting skips measurement variables absent from a configured measurement source and logs each skip; strict measurement conversion/API loading remains unchanged | Model profiles should still be plotted when an optional measurement file covers only some requested variables | A |
| D103 | Preserve Matlab's current edge-based vorticity result, even though its use of edge-normal velocity is mathematically divergence-like; do not silently change numerical behavior in the Python port | User selected Matlab parity over changing the established result | A |
| D104 | Keep standard deviation as NaN when a segment contains one face; do not change it to Matlab's single-value result of zero | User selected NaN for the one-face case | A |
| D105 | The SMB `values × width` post-processing uses `mean_area_weighted × width` | User selected the area-weighted mean | A |
| D106 | For faster inspection, first scan one reference partition per sub-run to construct the candidate time axis; then scan all partitions only for sub-runs implicated by the requested selection, and derive majority/corruption metadata before processing selected values. Selection must be confirmed against the majority axis before any values are processed. **Partly superseded by D126:** the single-partition candidate axis now applies to every `times` selector, and the full scan runs only when `check_corrupt_partitions` is `true` | User approved faster inspection while retaining D23's majority rule and corrupt-partition handling for outputs actually used | A |
| D107 | Add map1d (Matlab M1D) as a planned analysis. Its YAML configuration uses explicit branch chains and names (`branches`, `branch_names`, `branch_titles`), shared `variables` and `times`, views (`profile`, `space_time`, `all_times`), `comparisons`, `x_limits`, `y_limits`, optional `river_km` coordinates, and optional measurements. The first acceptance testcase is `c:\dummy\matlab\main_plot_01.m`, using the read-only simulation `p:\dummy-project\06_simulations\03\r003\`; no P-drive output is permitted. | User requested M1D plotting availability and supplied the testcase; descriptive YAML replaces Matlab `do_*` flags | A |
| D108 | Use `output.root` directly as the base for the output store (`<output.root>/d3dplot/`), without appending the simulation label. `simulations[k].output_dir` still takes precedence; multiple simulations must resolve to distinct output roots and therefore need distinct `output_dir` values or no shared `output.root` | User selected direct-root behavior after observing the unwanted `RTC` label directory | A |
| D109 | Use canonical registry names for map1d variable-specific figure and cache directories and cache fingerprints, while accepting configured aliases for processing; for example, `h` maps to `water_depth` | User requested consistent variable folder names and clarified that `h` means water depth | A |
| D110 | Resolve quantity aliases and construct variable-specific cache and figure paths through shared store path helpers for map1d, map2d, and river-km statistics; analysis modules provide only their analysis-specific path components | User requires consistent names and centralized path construction across analyses | A |
| D111 | WP 2.2b keeps sampling in the quantity engine: every `QuantityRequest` carries a default `GridSampling`, whose fingerprint and prepared plan participate in request identity; vertical selections are normalized from the existing `vertical` config and applied after raw layer reads, using `zw` interfaces for thickness-weighted depth averages and elevation interpolation. Line sampling remains rejected until PRF supplies a non-grid sampling plan | Complete the v1 sampling extension point without moving model-output reads into analyses; preserve cache identity and make the 3D selection rules explicit | A |
| D112 | Figure filenames carry only the time (or `all_times`) and the limit tokens: `c<k>` (colour limits) and `e<k>` (extents) for map2d, `l<NN>` for map1d and river-km (superseded by D129: limit sets are `l<n>/` folders). The variable, layer, comparison, view and plot type are folders. Map movies are `movie_c<k>_e<k>.mp4` in the variable folder. The colour part of this decision is superseded by D113 | User requested consistent filenames because the variable, layer and type already appear in the folder path | A |
| D113 | Map2d colour limits move from the filename to a folder: `<variable>/c<k>/<yyyymmddTHHMMSS.ffffff>_e<k>.png` and `<variable>/c<k>/movie_e<k>.mp4`. The xy-axis extent index `e<k>` stays in the filename. map1d and river-km `l<NN>` (xy-axis limit sets) were unchanged here; they became `l<n>/` folders in D129. Movies are named `movie_e<k>.mp4` (confirmed by the user) | User requested that colour limits sit in a folder while xy-axis limits stay in the filename, in the same folder | A |
| D114 | PRF sampling core (`variables/line_sampling.py`): `LineSampling(polyline_xy, topology)` intersects the polyline with the faces once through xugrid `intersect_edges` (the call dfm_tools `polyline_mapslice` uses). The engine caches the plan per fingerprint, so each time step only gathers values (`np.take`). The topology (node coordinates and face-node connectivity) is read from `grid.nc` (D117, revises the topology source stated here), so no inspect is repeated and no cache schema change is needed for PRF. Cartesian grids only; geographic grids raise until a haversine variant is added. Measured on 200×200 faces: about 60 ms per time to recompute the crossings versus about 16 µs to apply the cached plan; the first `intersect_edges` call per process costs about 20 s (xugrid numba warm-up) | Efficiency requirement: cache the profile indices once and reuse them for every time (user request) | A |
| D115 | Line sampling is generic: any registered variable can be sampled along a line. Section quantities (`velocity_parallel`, `velocity_perpendicular`, `discharge`) and vertical sections are added on top of the sampling core in later phases; phase 1 implements the core only | User asked for all variables along a line, vertical sections included, implemented in phases | A |
| D116 | **Line crossing indices are cached before any analysis.** `read_pli_polylines` reads `.pli` objects with HYDROLIB-core `PolyFile` (points must be finite, at least two). `prepare_line_plan` loads `cache/geometry/line_crossings_<fp[:24]>.nc` when its fingerprint matches (sampling fingerprint + `CACHE_SCHEMA_VERSION` + tool version + algorithm version), otherwise it computes the crossings once and writes them atomically through the write guard. Values are float64 (geometry, as map1d does; D26 float32 applies to values cached on disk). The plan is registered with the engine, so several times and variables along one profile only gather values (`np.take`). Corrupt files or fingerprint mismatches raise `LineInputError` and are never silently recomputed | User: "cache the indices to be taken for the profile, so that it is efficient to analyse data from several timesteps or variables along the same profile" | A |
| D117 | **PRF topology source: the inspection grid file.** `read_line_topology(grid.nc, *, is_geographic)` (`variables/line_crossings_cache.py`) reads `mesh2d_node_x`, `mesh2d_node_y` and `mesh2d_face_nodes`, which inspection already writes for the merged grid (`grid.to_dataset()`). The connectivity is 1-based (`start_index` 1, fill -999) and is normalised with the geometry reader's `_read_connectivity`. No extra map read and no schema change. `is_geographic` is passed by the caller from the inspection CRS, because the grid file does not record it reliably and `InspectionResult` carries no CRS. Check on the synthetic case: polygon areas from the topology equal `mesh2d_flowelem_ba` within 1e-6 relative | Option A chosen by the user at the topology-source question (node coordinates and connectivity in the grid file, not a separate map read) | A |
| D121 | **Remove the direct dependency of d3dplot on HYDROLIB-core (§15.1b).** Model input (MDU, `.mor`, `.sed`, `.sub`, DIMR, `.pli`/`.pol`/`.ldb`) is read by d3dplot's own read-only readers in `model_input/`, `variables/` and `plotting/`. `pyproject.toml`, `tools/` and `tests/` import no `hydrolib` module after WP R.10. Superseded: D22; the model-input part of R3 and §6.1; the reader part of D43; D51 and D56 as release dependencies (PR #1278 becomes optional). dfm_tools stays for model output; HYDROLIB-core still arrives through dfm_tools as a transitive dependency (§17 Q1, option c) | User: "You have to remove the dependency on hydrolib-core. Make a plan, write in the architecture." PyPI cannot take a direct-URL or unreleased HYDROLIB-core pin (§15.1a), and the WP 0.1 change is needed for the r209 MDU read | A |
| D122 | **Rules for the native readers (WP R.1–R.9).** (1) Same values as HYDROLIB-core on the baseline (WP R.1: the local models in `data_local/`, v7.39), compared exactly, with no new tolerance. (2) Same error codes and locations; message text may change. (3) No validation rule is weakened. Where a native reader is stricter than HYDROLIB-core, the difference is listed here and approved by the user before merge. (4) The baseline is written once to `data_local/` by a script that is deleted in WP R.10 and is not part of CI. (5) Only the keys d3dplot uses are typed; V-MDU-001 uses the full keyword list (D123). (6) Read time is no worse than the HYDROLIB-core baseline (Maas `.ldb`: 22 s, §0.1) | Keeps behaviour identical while the dependency is replaced; the HYDROLIB-core baseline is the only oracle for the new code. Approved differences (user, v7.38): a leading UTF-8 BOM is stripped (HYDROLIB-core kept it and dropped the first section); a DIMR `creationDate` is read and never rejects the file (HYDROLIB-core rejects `27-Jan-2023 17:21:58`); the `[model]` MDU section is accepted with its keywords taken from `mdu.json` (R.4) | A |
| D123 | **Keyword source for V-MDU-001.** The valid MDU sections and keywords (with type and deprecated flag) are generated by a `tools/` script from `Deltares/Delft3DFM.File.Specifications`, `specifications/dflowfm/mdu.json` at a pinned commit, into a module in `model_input/`. Obsolete keywords are accepted, keep their value and write a note to the run `.dia` (D41); unknown keywords are accepted, keep the raw key and value, and write a note to `.dia`. Only structural errors stay hard errors (unreadable file, broken section structure, unparseable value of a known keyword); invalid values of known keywords are not checked here (user decision, v7.38). The generator is re-run for each kernel release. Decided (§17 Q2, option a). Licence check (v7.43): `Deltares/Delft3DFM.File.Specifications` is internal and has no `LICENSE` file, licence field or licence text. The user (a Deltares contributor to `mdu.json`) stated that the file can be used (v7.45); that statement is the basis for committing the derived keyword module under GPL-3.0-or-later. The pinned file is commit `fe15f64…`, blob `3a57da78…` (`tools/generate_mdu_keywords.py` checks the blob) | HYDROLIB-core has no `mdu.json`; its keywords live in pydantic models (`hydrolib/core/dflowfm/mdu/models.py`), which the spec cross-check of §14.1 used as reference; HYDROLIB-core rejects unknown and obsolete keywords, which blocks old simulations (user, v7.38) | P |
| D124 | **Scope of the P-drive rule and default output location.** The rule "never modify, create or delete anything on `p:\`" constrains the development of d3dplot (agent, code, tests, docs, acceptance runs) and the tool's inputs (never modified, §7.17). It does not restrict the tool's outputs. With neither `simulations[*].output_dir` nor `output.root` set, the output of a simulation is `<simulation folder>\d3dplot\`, which for P-drive projects is on `p:\`. `output.forbidden_roots` is checked against that resolved location, so a default run needs no `p:\` entry there, and a project that lists `p:\` must set `output.root` or `output_dir`. Users who want outputs off the P-drive set `output.root` to a local folder (for example in `data_local/`). §7.17 rule 2 and §0 rule 1 are amended accordingly | User correction (v7.50): "The rule is that, in creating this tool, you cannot modify nor write in the p-drive. However, by default the processing is done in the p-drive." Confirmed in code: `store/layout.py` `resolve_output_root` falls back to the simulation path | A |
| D125 | **No `d3dplot prepare` command.** The command is removed. Before the removal it only called `inspect` with the same arguments, so `d3dplot inspect` keeps its behaviour and builds the same grid and merge-plan caches. `process`, `plot` and `run` are unchanged and `run` still performs the prepare work internally. The command list and help text no longer show `prepare` | User decision (v7.51): keep the removal and update the plan. The command duplicated `inspect` | A |
| D120 | **Delft3D 4 (trim) input (§7.5a).** (1) Scope change to D2: D3D4 trim maps (`trim-<name>.dat/.def` with the `.mdf`) are supported for discovery, inspection, map reading and map2d processing; map1d and SMT-style multi-run folders are out of scope (one run per folder, V-SIM-013). trih/HIS output is read by the HIS analysis (D132), which revises this exclusion. (2) The NEFIS 5 files are read by a pure-Python, read-only reader (`simulation/nefis.py`); `nefis.dll` is used only as a test oracle. (3) D3D4 enters the FM pipeline through a small FM-format topology NetCDF in the output cache (`d3d4-topology-<digest>.nc`), so the quantity engine, tasks and figures are unchanged. Only the data reads differ: variables are read on demand per time from the trim files and nothing is converted up front. (4) Cells are quadrilateral faces and U1/V1 are staggered values; `mesh2d_u1` is the edge-normal velocity (average of the adjacent face velocities projected on the FM edge normal). (5) Morphodynamic runs (both `Filsed` and `Filmor` set) read the current bed from `DPS` and the initial bed from `DPS0`; `MORFT` is taken as days (`× 86400` s) from the arithmetic `805 s × MORFAC / 86400`, not yet checked against a reference. (6) Output layout is threaded into discovery so that the topology is cached under the output root; config-less commands (`info`, `variables`, `status`) use the default layout. (7) Timing on `data_local\d3d4` (31 outputs): topology write 0.09 s; open 15–20 ms; each variable read for 31 outputs 25–40 ms (FM S1+U1 read: 28 ms) | User decisions: pure-Python reader, trim output only, cells as quads, U1/V1 staggered, cache in FM format, `MduInfo` extended for D3D4, morphology included, layout threaded into discovery | A |
| D119 | **PRF stage decisions (WP 7.4, `analyses/profile/stage.py`).** (1) `--shard` is rejected for `profile` (`ProjectStageUnavailable`), as for map1d, because the stage processes whole sub-runs. (2) `section` requires `vertical: all`; its y-axis is elevation in metres and layers are drawn between interfaces. (3) Fractions are 1-based. `fractions: all` gives one selection with `fractions=None`; an explicit list without `sum_fractions` gives one selection per index; an explicit list with `sum_fractions: true` gives one summed selection. A sediment variable (`nSedTot` in `extra_dims`) needs one of these, and a non-sediment variable rejects an explicit list. (4) `profile` draws one `LineView` series per selection (`series_per_fraction`); `space_time` and `section` need exactly one selection. (5) `space_time` gives one figure per (line, selection) from all times; `profile` and `section` give one figure per time with draw-once views. (6) Figure reuse follows the map1d convention: figures are skipped only under `replot: never`. The fingerprint reuse of §1241 for `if_changed` is not yet implemented (open, see §0.1). (7) The process stage (`run`, `process`) writes the profile value caches only (`render_figures=False`). Figures are rendered by the plot stage (`plot_profile_analyses`, dispatched from `_run_plot_stage` next to map1d), which reads the caches by fingerprint and calls the sub-run reader only on a cache miss. This differs from map1d, which renders in the process step. | User decisions: `shard_rejected = true`, `fractions_all_only = false`, `section_needs_all_layers = true`, `section_y_axis_elevation = true`, `series_per_fraction` | A |
| D118 | **`profile` analysis (PRF, §7.9b).** Config `profile`: `lines` (each `name` and either `file` (`.pli`) with an optional `polyline` name when the file holds several, or inline `coordinates` as `[x, y]` pairs), `variables`, `times`, `comparisons` (`value`, `difference_time`, `difference_simulation`; differences need `views: [profile]`), `views` (`profile`, `space_time`, `section`), `hooks`, `figure`. The x-axis is distance along the line (`distance_m`); river km is deferred. **Section quantities are in the first phase** (user decision): a section quantity is an ordinary face quantity requested with `LineSampling` and a `layers`/`vertical` selection, so the engine keeps the layer axis (`np.take` on axis 0) and no new location kind is needed. Per line, the crossings are prepared once (`prepare_line_plan`, persisted) and registered with the engine; per (line, variable, time) the values are cached under `cache/data/profile/<variable>/<line>/<yyyymmddTHHMMSS.ffffff>.nc` with a fingerprint over sampling, variable, layers, vertical selection, time and input fingerprint. Figures: `LineView` (profile per time), `SpaceTimeView` (distance × time) and a new `SectionView` (distance × layer or elevation) for `section`; all finished with `finalize_figure`. The process core (`analyses/profile/process.py`) is implemented first; the stage, plots, runner dispatch and CLI follow in WP 7.3 and 7.4 | User decisions: section quantities in phase 1, distance on the x-axis, inspection CRS for `is_geographic`, shared lines and variables for all comparisons | A |
| D126 | **Inspection reads only what is needed (supersedes the full-scan part of D106).** (1) The time axis is built from one partition per sub-run (partition 0), for every `times` selector (`all`, `last`, `first`, explicit dates), not only `last`. No sub-run reads the time of all its partitions. (2) Every partition is read only to build the merged grid (reference sub-run) and its merge plan. (3) The corrupt-partition check (per-partition time, `morft` and signature reads, `on_corrupt_output` effects) is optional through `check_corrupt_partitions` (default `false`, config option). (4) Boundary bed comparison (`check_boundary_duplicates`) reads the bed of one healthy partition per boundary, and this bed is read in the same open as that sub-run's time (one open of partition 0 per sub-run). Topology signatures are read on demand. Measured on the synthetic SMT case (4 sub-runs, 3 partitions, flag off): partition 0 of each non-reference sub-run is opened once; the reference sub-run's partition 0 is opened 4 times (metadata, bed, merge plan, merged grid), partitions 1–2 are opened 3 times each. Total 13 opens, down from 18 |  The inspection fingerprint includes `check_corrupt_partitions`, so existing inspection caches are rebuilt once. `run` passes the same time selections and `on_corrupt_output` as `process` and `inspect` (before, `run` passed none, so its cache did not match and the corrupt-partition selection pass was skipped), so the three commands share one inspection cache. Time construction logs one line per sub-run with a percentage (`Reading the time of sub-run N: i of n, p%`), and the restart-boundary checks log the same way | User (v7.52): "Never should all partitions be read for building the time. Also, all partitions are only read for building the grid. Checking for corrupt files should be optional. It is too expensive." Time is shared by all partitions of a sub-run, so one partition is sufficient | A |
| D127 | **Inspection cache reuse without per-file fingerprints (supersedes the map-output part of the D126 fingerprint).** The inspection fingerprint no longer includes a stat of every map file, which took about 0.2 s per file on the P-drive (about 27 min for 152 sub-runs × 44 partitions). The grid and the time cache have separate keys. The grid key holds the reference sub-run's topology files, the reference MDU hash, the CRS, the reference sub-run index and the partition count. The time key holds the topology files of all sub-runs, the reference MDU hash, the time zone, the selections, `check_boundary_duplicates`, `check_corrupt_partitions`, `on_corrupt_output` and the sub-run list. (1) **Grid and merge plan:** the cached grid and merge plan are reused whenever they exist and their key matches; the grid does not change while a simulation runs, and a time rebuild never rewrites them. (2) **Time, finished simulation:** the cached time is reused only if the simulation state is `finished` and the cache was written after the simulation's finish time (taken from the partition `.dia` files, and the cache's write time is stored with it). (3) **Time, running simulation:** see D128. A time rebuild keeps the cached grid and does not read the reference sub-run's topology: it reads only the time (and morph time) of the reference's first partition, which is the same for all partitions (the other sub-runs are read the same way). Setting `check_corrupt_partitions` true keeps the full reference read, since corrupt checks need every partition's time. The finished check reads the tail of each partition `.dia` file and takes the latest `.dia` write time. Known limit: a finished output edited after its cache was written is not detected. Status: implemented (`finished_output_time` in `simulation/status.py`; `_time_cache_stale_reason` and `_ALGORITHM_VERSION` 4 in `simulation/inspection.py`; tests `test_unfinished_output_rebuilds_time_cache`, `test_output_written_after_time_cache_rebuilds_it`) | User decision (v7.53): "The grid cannot change while the simulation is running. Once the grid has been cached, it can always be reused. For the time vector ... if the simulation has finished and the cached time vector has been created after the simulation finished ... the cached file can be used. ... It must be reuild when running if the user want the last result available or a time which is not cached. Otherwise it can be reused." | A |
| D128 | **Running simulation: the time cache is reused when it covers the request (refines D127 step 3).** For an unfinished simulation the cached time is reused only if every time selection is explicit (no `all`, `last` or open end) and every requested time lies inside the cached span on the selection's axis (`TimeAxis.covers`). Otherwise the time is rebuilt. Rewriting existing time records is not considered. `TimeAxis.select` snaps out-of-range explicit times to the nearest output when no tolerance is set, so the coverage check is needed. The time key includes the selections only when `check_corrupt_partitions` is true, because selections change the cache only in that mode. Analysis caches: map files are no longer stat-ed. `map2d`, `profile`, `d3d4` topology and `map1d` keys use MDU/mor/sed hashes and the inspected cache fingerprints; `map1d` also uses the map path. Known limits: an edited map file after its cache was written is not detected; `river_km_statistics` keys on its inspected grid and merge plan, region polygons and river inputs; output values are not part of its key, so a change in output values with the same grid may not be detected (not yet verified by a test). Status: implemented (`_running_time_cache_stale_reason` in `simulation/inspection.py`; `TimeAxis.covers` in `simulation/time_axis.py`; `map1d_input_fingerprint` in `analyses/map1d/process.py`; tests `test_running_simulation_reuses_time_cache_for_cached_times`, `test_running_simulation_rebuilds_time_cache_for_unresolved_request`) | User decision (v7.54): "When a simulation is running, the time is to be recached if the user requests all times, last time, or a time not in the existing cache." Map-file limit accepted by user (v7.52) | A |
| D129 | **Figure file layout and axis labels shared by all figures (`plotting/figure_names.py`).** A figure file is `<series>/<analysis>/<simulation>/<variable>/<folders>/<time>.png`, or `all_times.png` for a figure over all times. Profile figures: `profile/<simulation>/<variable>/<line>/[<selection>/]<comparison>/[l<n>/]<time>.png` (all profile analyses share the `profile` folder; the variable separates them, and a collision between analyses is rejected); section figures: `<line>/[<selection>/]section/<comparison>/[l<n>/]<time>.png`; space-time figures: `<line>/[<selection>/]space_time/all_times.png`. Each comparison (`value`, `difference_time`, `difference_simulation`) is a folder. `l<n>/` is added when a figure has several `variable_limits` rows (named `y_limits` before D143; see D146 for the pairing). The selection folder is readable (`layer-2`, `z-m2p5_to_0`) and omitted for the whole column in figures; the per-time profile cache uses the same readable folder, with `all` for the whole column, and no hash anywhere in the path. Titles of profile and section figures carry the time only, and space-time titles are empty. Axis labels come from `axis_label` (`Name [unit]`, `difference in Name [unit]` for differences). The label form of a comparison comes from `comparison_label_kind` (`value`, `difference`, or `percentage` for `difference_simulation_relative`), used by every analysis, so colour bars and y-axes agree. Map1d figures use `Distance [m]` on the x-axis, `Time` on the y-axis of space-time figures, and the value label on the colour bar and y-axis. The legend is shown only for more than one line. Profile and section figures have a major grid; in section figures it is drawn behind the filled cells. Map1d figures: `map1d/<simulation>/<variable>/<chain>/<comparison>/<view>/[l<n>/]<time>.png`, where the `all_times` and `space_time` views are `all_times.png` (they cover all times, as in profile). The analysis index is no longer in the folder name, and each y-limit set is a `l<n>/` folder, added only when there are several limit sets. River-km: `river_km_statistics/<region>/<km_set>/<variable>/<comparison>/<view_statistic>/[l<n>/]<time>.png`, where `l<n>/` (one folder per y-limit set) appears only when there are several, and component or location indices of space-time and time-series figures are `c<n>/` and `loc<n>/` folders, again only when there are several. Map2d: `map2d/<variable>/<subject>/<comparison>/c<k>/<time>_e<n>.png`. The subject is always a folder. The extent index `e<n>` stays in the filename, not in a folder, by decision (v7.60): the plotting loops over extents (for example river-km points) for each time, so the extents of one time must share one folder; a folder per extent would split them. All four analyses build the path through `figure_file_path`. Simulation differences (`difference_simulation`, `difference_simulation_time`, `difference_simulation_relative`) of profile, map1d, map2d and river-km are written under the **reference simulation's** output tree, with the subject `<source>_vs_<reference>` (`difference_subject`) in the simulation slot: `profile/<source>_vs_<reference>/<variable>/…`, `map1d/<source>_vs_<reference>/<variable>/…`, `map2d/<variable>/<source>_vs_<reference>/…`. River-km puts the subject after the series, before `river_km_statistics`, as `all_simulations` does. Per-simulation figures stay in their own tree | User (v7.55): "I would expect only the first profile and the name are needed." and "I would expect the figure also inside a folder." Labels and folders must be enforced by one shared function | A || D130 | **Section stack for sediment variables.** A section draws the water column (`vertical_interfaces`, from `mesh2d_flowelem_zw`) for water quantities, and the sediment bed layers for variables with `nBedLayers` in `extra_dims`. The bed-layer interfaces are `mesh2d_mor_bl` minus the cumulative sum of `mesh2d_thlyr`, with layer 0 at the top (the recent deposit), as in `EHY_getMapModelData_construct_Zint_bed_fm.m`. They are cached as `bed_layer_interfaces` (fingerprint `stack: bed`). Section `y_limits` and `color_limits` take one row per figure (`l<n>`); a single colour row applies to every y-limit row. Section comparisons are `difference_time` only (`difference_simulation` is rejected). Colour map `turbo` | User (v7.56): the reference substrate figure shows layer thicknesses and the mean grain size, with `y_limits` `[-2, 6]` m+NAP and colours `±0.03` m. Limit rows are checked at load time: an empty row list is rejected by `FigureConfig` (V-CFG-001), a section whose `y_limits` and `color_limits` counts do not pair is an error (V-CFG-005, shared `limits.paired_limits` helper), and a dictionary form without an entry for an analysis variable or comparison warns (V-CFG-006) | A |
| D131 | **Map1d chain geometry is cached once per chain (refines D3).** The chain's `index`, `offset_m`, `x` and `y` are written to `cache/geometry/map1d_chain_<chain>.nc`, one file per chain (name-based, like the per-time value files; chain names are unique per analysis, enforced by the map1d config validator). The file stores the fingerprint, which covers the map input fingerprint (D128), chain name, branch ids and location; a mismatch rebuilds and overwrites the same file, so changed branches do not leave stale copies. A rerun reads this file instead of rebuilding the chain from the grid, and the grid is still read for the other checks. Per-time value files under `cache/data/map1d/` hold only `values` and the fingerprint, so the geometry copies (about 17 KB of each ~30 KB file on the riverlab run) are no longer written per time. Files written before this change still read (only `values` is read). Measured on the riverlab run (366 times): rebuilding a chain costs ~0.06 s, so the time saving is small. Known limit: opening the per-time value files (~7.5 ms each, about 16 s for 2196 files) costs more than a direct read of one series from the map (~0.4 s). The value cache is therefore slower than no cache on that case; not changed here. The reference chain of a comparison is still built from the reference grid | User: "I think it is better to cache the geometry and reuse it when re reading." | A |
| D132 | **HIS analysis (`his`, time series at observation stations).** (1) Input: Flow FM `*_his.nc` (dfm_tools' `preprocess_hisnc` decodes station names; no general station reader in dfm_tools, so the time-series reader is d3dplot's own, read-only) and Delft3D 4 trih (`his-const`, `his-info-series`, `his-series` NEFIS groups, read through `simulation/nefis.py`). Trih is read directly, not through the FM topology cache (D120(3)). (2) Time: FM times are read as CF times; trih time is `ITHISC × DT × TUNIT` seconds from the MDF `refdate` and `tzone`, the origin `MduInfo.from_d3d4_mdf` reads (not `ITDATE` as first planned; deviation recorded for review). Times are UTC-aware (fixed offsets) in memory. (3) Values: water level `ZWL`, bed `DPS`, velocity `ZCURU`/`ZCURV` (speed and direction derived in the quantity engine); constituents are matched by `NAMCON` name (case-insensitive), not by index. (4) Each (station, variable, simulation) is cached once per run and read from its cache by fingerprint, so several plots share one read. (5) Comparisons: `value` and `difference_simulation` (Matlab `do_diff_s`). (6) Phases: **A** readers, `his` config, `LineView` per station, comparisons above, registry and runner dispatch, tests; **B** layers (`layers`), `all_stations` figure (`SpaceTimeView`, Matlab `fig_his_sal_01`), CSV `time_series` measurements (§7.15), filtering (`fil_tim`, Godin, Matlab `filter_1D`); **C** convergence (`convergence_time`, Matlab `fig_his_convergence`) and x-t along river km (Matlab `fcn_plot_his_xt`), after reading their Matlab definitions. Per-station values are float32 on disk, float64 in computations (D26). Map-based HFM (`his_type` 2) is not in scope. Deprecated Matlab flags (`do_s`, `do_diff_s`, `do_all_sim`, `do_diff`) are not carried over as flags; their replacements are the options above. (7) Phase A (implemented locally): one figure per station, variable and comparison, one line per simulation; `value` figures go into each selected simulation's tree and `difference_simulation` into the reference's (user decision). Differences interpolate the compared series linearly onto the reference times, with masked samples bridged; `times.tolerance` unset means no distance limit, a configured value is a hard maximum to the nearest valid sample. Nearest-output matching was rejected after a 1 s tolerance matched 22 of 636 reference times. `difference_time` and `velocity` direction are not in phase A; `velocity_magnitude` replaces the planned `speed`. (8) Phases B and C (implemented locally): layered variables are written to `layer-<n>` folders; `all_stations` draws one figure per simulation and variable with one line per station; measurements (`time_series`) overlay the value line figures and the all-stations figures; `filter: godin` needs about 70 h of hourly data, and shorter series get a `.dia` message. Convergence is the standard deviation of raw values over `convergence_time` (default 1 h) before each simulation's final time, one line per simulation, in the reference simulation's `convergence/` folder, so it needs a reference. The x-t view places each station at the river km of its nearest `river_km_file` point (point accuracy only; branches ignored; the distance is logged) and writes one figure per simulation, variable and layer under `x_t/` with automatic colour limits. Open deviation for review: the request's "difference with respect to initial" (Matlab `difference_time`) is not implemented; only `value` and `difference_simulation` are | User: plot HIS data from FM and trih, "see what is possible in the Matlab tool", subset with the current Matlab option names, plan before code, phase A first. Scope revises D120(1) | A
| D133 | **Profile movies.** A `profile` analysis with a `movie` block (the same `MovieConfig` as map2d: `total_duration_s` or `duration_s`, mutually exclusive) writes one guarded `movie.mp4` in each figure folder (D129), so a movie holds the frames of one variable, line, selection, comparison and layer. Frames follow the selected hydrodynamic-time order and include reused figures. The `movie` block needs the `profile` or `section` view; `space_time` figures are not movied, because they are one figure per line. The movie fingerprint is built from the group name, the simulation label, the frame duration, a hash of the whole project and analysis configuration, and each frame's time, file name and input fingerprint. It does not read PNG metadata, which profile figures do not carry (map2d uses `figure_fingerprint`). Movies start at the first plotted frame: the initial time is skipped unless `show_initial` is set, and the initial time of `difference_time` is skipped by default. `difference_simulation` figures sit in the reference tree and their movie fingerprint covers the configuration but not the reference's input changes, the same limit as figure reuse. Movie errors use V-PLOT-004 (or V-ENV-001 when the encoder is missing) | User: "Can I make a movie of a `profile`?" then "Implement." | A
| D134 | **Map measurement survey selection.** For each model time and extent, first filter catalogue entries by time tolerance and spatial intersection. Select the nearest eligible timestamp; if two are equally distant, choose the earlier timestamp. Mosaic only entries with that timestamp, in catalogue order. The selected sources and cache reuse are logged; the measurement-cache algorithm version changes so earlier mixed-survey caches are not reused. | RV-26 and user decision (2026-11-30): earlier survey on ties | A |
| D135 | **Map automatic colour limits.** Calculate automatic limits from visible faces, for both polygon and raster rendering. If a single explicit bound is beyond all finite visible values, retain it and extend the automatic bound slightly past it, rather than producing an invalid interval; apply the same bound handling to measurement panels. Figure fingerprints must change so older figures with different limits are rebuilt. | RV-24 and user decision (2026-11-30): clamp rather than error | A |
| D136 | **Sediment-class boundaries.** For `fraction_grouping`, a diameter exactly equal to a configured limit belongs to the higher-diameter class. Classes are lower-inclusive and upper-exclusive; the first class is below the first limit and the final class includes the last limit. This intentionally fixes `gdm_group_idx`'s custom multi-limit exception, while matching its default and custom one-limit behavior. | RV-35; user selected higher-class assignment after confirming the Matlab boundary inconsistency | A |
| D137 | **map1d substrate section view.** `views: [section]` draws the bed layers of a layered variable (`nBedLayers`, for example `layer_thickness` and `mean_grain_size_geometric`) stacked down from the bed level, as the 2D `profile` section does (D130). The horizontal axis is the chain distance, or river-km when `river_km` is configured. One figure per chain, time and comparison; comparisons are `value` and `difference_time`, and `vertical` must be `all`. `figure.y_limits` sets the elevation axis and `figure.color_limits` the colour scale, following the 2D section convention (both names are superseded by D143, `elevation_limits` and `variable_limits`). This differs from map1d `space_time`, where `y_limits` sets the colour scale. `x_limits` is ignored with a message. In one views list, layered variables are skipped for flat views and flat variables are skipped for `section`, each with a message. The 1D reader selects the network axis by name (`mesh1d_nNodes`, `mesh1d_nEdges`) for any array rank. | User design answers for the map1d section view; Matlab parity with the 2D section | A || D138 | **map1d section caches.** The section values (points × layers) are cached per variable, chain and time under `map1d-section/<variable>/<chain>/`. The bed-layer interfaces (points × layers + 1) are cached per chain and time under `map1d-section-interfaces/<chain>/`, shared by every layered variable of the chain, because they depend only on `bed_level` and `layer_thickness` (`QuantityEngine.bed_layer_interfaces`) and not on the variable. Interfaces still vary with time, since the bed and layers move, so they are not cached once for all times. Each file is guarded by the map1d input fingerprint, chain, variable (values only) and time (`kind=map1d_section` or `kind=map1d_section_interfaces`); a mismatch rebuilds. The process stage writes both for layered variables in both modes, and the plot stage reuses them under the `reprocess` policy. Sizes on `data_local\sre` (compressed netCDF, 366 times, 3 chains): about 115–125 KB per value file and 128 KB per interface file. Each extra layered variable now adds only its value files. Timings on `data_local\sre` with one variable: process 66 s cold (build) and 22 s warm (reuse), over the full 366-time run with the split. Earlier, before the split, the figures were pixel-identical to model-read figures and plot times were 96 s to 187 s cached against 203 s without the cache; rendering dominates the plot time. The 2D profile keeps its interfaces separate (`analyses/profile/process.py`). | User: "do the caching in a new branch", then "Please cache the interfaces. It can be in this same Git branch." | A |
| D139 | **Automatic exponential tick labels on section axes.** `SectionView` installs `AutoTickFormatter` (`plotting/ticks.py`) on the distance axis. The notation is chosen from the drawn ticks on every draw: plain numbers while the largest absolute tick is below 1e4, and Matlab-style `%e` labels with trailing zeros removed (`5e+04`, `1.5e+05`, `0`) at or above it. The mantissa decimals follow the tick step, so neighbouring ticks stay distinct. The map1d section no longer sets `EngFormatter`, and the 2D `profile` section, which uses the same `SectionView`, gets the same rule. Other views keep their formatters. | User: "The ticklabels are as in the image attached. I would prefer exponential notation, as in matlab. Also, I would like this to be automatic and not an ad-hoc solution. It must be general." | A |
| D140 | **Symmetric automatic colour limits for difference comparisons.** When both colour bounds are automatic, `difference_time`, `difference_simulation`, `difference_simulation_time` and `difference_simulation_relative` use ±max\|finite value\| around zero, so zero stays the neutral colour of the diverging colormap (`uses_symmetric_limits` in `plotting/colormaps.py`). Views store the flag at creation (`symmetric` on `MapView`, `SpaceTimeView`, `SectionView`). One configured bound keeps the data-derived other bound as before. `value` comparisons are unchanged. | User: "I would like that, by default, the difference_time and difference_simulation have symetric limits around 0." | A |
| D141 | **HIS structures (`structures` option).** Superseded by D142 (same unreleased change set; the `structures` key was removed). The `his` analysis plots structure time series from Flow FM `*_his.nc` files. Structure figures were written to `his/<variable>/structures/<name>/`. | User: "Add to this yml file plotting of the HIS properties: gate heigth and crestlevel. Do this for all structures. Make the ylim unlimitted and [0,0.6]." | A |
| D142 | **HIS locations (`locations` and `variables`).** One selector serves every location kind in a HIS file: observation stations, cross-sections, general structures, weirs, gategen structures and laterals. `locations` takes `all`, one-based station indices or exact names (unique across kinds, no booleans, no duplicates). `variables` is one shared list. Each kind has fixed FM variables (`LOCATION_KINDS` in `simulation/his.py`): stations `water_level`, `water_depth`, `salinity`, `velocity_magnitude` (and `bed_level` for trih); general structures `crest_level`, `gate_height`, `discharge`; weirs `crest_level`, `discharge`; gategen `crest_level`, `flow_through_height`, `discharge`; cross-sections `discharge`, `area`, `velocity`; laterals `prescribed_discharge`, `realized_discharge` (the `_average` FM variables). An explicit location without a listed variable fails the run (`HisStageError`); with `locations: all` such pairs are skipped and counted in one `.dia` note. Non-station locations use the `line` view only and go to `his/<variable>/<group>/<name>/` with group `structures`, `cross_sections` or `laterals`. Caches for non-station series are `cache/data/his/<group>/<variable>/`. The user chose one shared name input and run-time checks over separate keys (the user's proposal). Y-limits were `figure.y_limits` and are now `figure.variable_limits` and `figure.elevation_limits` (D143); the sre case sets `gate_height` to `[0, 0.6]` and leaves `crest_level` automatic. Trih has no structures or cross-sections. | User: "a HIS file contains data over observation stations ... I am wondering whether it would be simpler for the user to just have one input to specify the name ... The input may be wrong ... and this would be checked." and "all_kinds" choice for cross-sections and laterals | A || D143 | **Semantic limit names.** The shared figure limit options name the quantity they constrain, not the matplotlib axis. `variable_limits` is the value of the plotted variable: the vertical axis of line views and the colour scale of maps, sections and space-time views (a list, or a dictionary keyed by variable and comparison, as `color_limits` was). `elevation_limits` is the elevation axis of section views (as `y_limits` was there). `distance_limits` is a distance or river-km axis (as `x_limits` was). `time_limits` is a display window `[start, end]` on a time axis, with UTC-aware ISO datetimes and `null` for an open end; each row makes one figure in an `l<n>/` folder. Its pairing with `variable_limits` is set by D144. The old keys `x_limits`, `y_limits` and `color_limits` are rejected at load, and the message names the replacement. Map1d `space_time` `y_limits` (colour) becomes `variable_limits`, as in the 2D section views. Time-on-x views are HIS `line`; time-on-vertical views are HIS `x_t`, profile `space_time` and map1d `space_time`. The time window is display-only: it never changes `times`, the data or the `difference_time` baseline. Earlier decisions that name the old keys keep their history. | User (v7.94): "the limits of xt plots ... should be consistent"; approved the semantic names `variable_limits`, `time_limits`, `distance_limits` and `elevation_limits` | A |
| D144 | **Display-only time windows (`figure.time_limits`).** Each `time_limits` row is a `[start, end]` display window in UTC; a `null` end is open. HIS `line` zooms the time axis. HIS `x_t`, profile `space_time` and map1d `space_time` zoom the vertical time axis. A window never changes `times`, the data or the `difference_time` baseline. Each row makes one figure, in an `l<n>/` folder when there are several rows. HIS `line`, HIS `x_t` and profile `space_time` pair window rows with `variable_limits` rows by the D130 rule (one row broadcasts; otherwise the counts must match: V-CFG-008 reports a mismatch at validation, and the run raises `ValueError` if it is reached anyway). Map1d `space_time` pairs window rows with its (distance, variable) rows, as HIS and profile do (D146). Each figure is in an `l<n>/` folder. A window that leaves fewer than two times is skipped with a `.dia` note in HIS, profile and map1d, unless it is the full span, which fails the run. | User: "What would be the best way to make also plots zooming on different times (i.e., x axis)?"; the user approved combining the rename (D143) with time windows | A || D145 | **Distance limits on river-km axes.** `figure.distance_limits` is the horizontal distance axis in the units of that axis: kilometres for river-km axes (HIS `x_t`, river-km statistics, and map1d views with `river_km`), metres along the chain otherwise (map1d without river km). It applies to HIS `x_t`, map1d `line`, `section` and `space_time`, and river-km statistics, with a `null` bound keeping the automatic bound. It applies to HIS `x_t`, map1d `line`, `section` and `space_time`, and river-km statistics, with a `null` bound keeping the automatic bound. Profile views also apply it to their distance axis (D146). | User: "Does the new limits properly consider the use of river kilometer limits?"; the user chose to fix HIS `x_t` and map1d views and to document the units | A |
| D146 | **One limit-pairing rule across analyses.** Each view pairs its limit rows the same way the validator checks them. Distance rows pair with variable rows, one figure per pair, in profile `profile` views, river-km distance views and map1d `profile`/`all_times` views (V-CFG-004). A single row on either side broadcasts; otherwise the counts must match. Section views pair elevation with colour rows (V-CFG-005), then distance with them (V-CFG-004). Time windows pair with the other rows (V-CFG-008). `distance_limits` sets the x-axis of profile `profile` and `section` views, whose horizontal axis is distance. Profile `line` views do not read `time_limits`, because they have no time axis. Map1d `space_time` pairs windows with its (distance, variable) rows, as HIS and profile do, and each figure is in an `l<n>/` folder; the earlier `t<n>/` folder is removed. A window with fewer than two times is skipped with a `.dia` note, except a full-span window, which fails the run. Naming: `color_limits_mode` and `color_limits_from_measurements` become `variable_limits_mode` and `variable_limits_from_measurements`. | Review of limit handling after the D143–D145 refactor; the user chose the pairing rules, the empty-window skip and the profile distance axis | A |
| D147 | **View-level hooks and shipped helpers (§7.21).** Hooks reach every figure: river-km diagnostic figures (`invalid_segment`) now receive the project and analysis hooks too. Analyses may set `view_hooks: {<view>: {hooks, hooks_replace}}`, which name only views the analysis produces (checked by `check_view_hooks` in `config/analysis.py`). A hook entry is a string or `{hook, options}`, and the options are bound as keyword arguments. Shipped helpers live in `d3dplot/hooks.py`: `legend_horizontal` and `add_polylines`. A view-level `hooks_replace` replaces the shared hooks for that view only. | User: "Are Hooks (Matlab `function_handles`) implemented?" and "Add hooks to all plots."; the user chose view hooks plus helpers, a separate `view_hooks` field and `{hook, options}` entries | A |
| D148 | **Hook files without packaging.** A figure hook may be `path/to/script.py:function` as well as `package.module:function`. The file is loaded directly (`plotting/finalize.py` `load_hook`), so a user with an installed (PyPI) d3dplot can change any figure in plain Python without rebuilding the tool. Finalisation and the map2d fingerprint share this loader. Hooks may change anything on the Matplotlib figure; they receive read-only data and labels, and cannot change the computed data, the output path or the writer. Inline code in YAML is not supported, because it would execute code from config files. | User: "The user must be able not to repackage Delft3D_plot. The ides is that the user has a Pypi version, and wants to modify a figure based on a python function." | A |

## 3. Review of the plan (v6)

This round re-checked every earlier decision against real data (`r209`, read-only) and the libraries. Each change is reflected in the relevant section.

| # | Finding (verified) | Impact | Change |
|---|--------------------|--------|--------|
| F1 | `dfm_tools.open_partitioned_dataset` on one `r209` sub-run (44 partitions, 501 230 faces): **75 s to open + 10 s to load one field**. Direct reading of the same field with a precomputed merge plan: **1.4 s once + 1.0 s per field**. Values identical | With 195 sub-runs: hours instead of minutes | D21, §7.6 |
| F2 | HYDROLIB-core `FMModel(..., recurse=False)` **rejects the real MDU**: 13 unknown keywords. `ResearchFMModel` rejects only 7 (5 standard `[sediment]` keywords missing upstream, 2 deprecated `[geometry]` keywords). There is no switch to relax the check | The strict model cannot read real morphological MDUs today | D22 (v6.2): read with `ResearchFMModel` after modifying HYDROLIB-core (§14.1); §5.4 |
| F3 | `r209` **sub-run 0, partition 0021**: map times 2–3 have `time` ≈ −5·10⁻¹⁷⁹, `morft` ≈ −5·10²²⁵ and bed levels ≈ ±10³⁰⁸. The other 43 partitions are correct. dfm_tools fails to merge the sub-run ("duplicate time values") | Real output can be corrupt. Matlab results were not affected (they used time 1 only) | D23, §7.6, checks V-OUT-*, synthetic variant `corrupt_partition` |
| F4 | xarray decodes `seconds since 2021-02-08 00:00:00 +01:00` to time-zone-naive UTC (`2021-02-07T23:00`) | Off-by-one-hour errors in names and matching | D24, §7.8 |
| F5 | Morphological time is constant during spin-up: synthetic case exactly; `r209` 0 → 11.5 s while the hydrodynamic time advances 86 400 s | Selecting by morphological time is ambiguous | D25, §7.8 |
| F6 | HYDROLIB-core `PolyFile` reads `.ldb`: about 7.7 s per 10⁶ points (`j21` land boundary: 2.5·10⁶ points ≈ 20 s); a NumPy reader takes 0.7 s | Acceptable once; cache the parsed result | D20, §7.16 |
| F7 | `r209` map files: EPSG 0; MDU `RefDate = 20121231` while the map time units say 2021-02-08; "Computation finished" only in partition `.dia` files; repeated boundary time between sub-runs | Already in v5 | §5 |
| F8 | float32 vs float64 cache. v6 chose float64 for exact comparisons; v6.3 (user) returns to **float32** for speed, with float64 computation in memory. Tests compare with tolerances (§13.2) | Comparisons use tolerances, not equality | D26 |
| F9 | One process task per time step would open a sub-run once per time step (costly even with a merge plan) | — | D27 |
| F10 | Deep output paths under long P-drive paths can exceed Windows' 260-character limit | — | D30 |
| F11 | Measurements: `.ldb` only for land boundaries (user) | — | D20 |
| F12 | **Independent review** (rubber-duck agent) of the v6 draft found 14 issues: validation needing metadata built later; output collisions between simulations; merge-plan identity assumptions; under-validated plan reuse across sub-runs; incomplete fingerprints; non-deterministic sharding; missing dimension/missing-value contract; conflicting duplicate-time rules; incomplete time encoding; non-deterministic geometry boundaries; undefined derived statistics; MAT v7.3 contradiction; static measurement artists; missing versions and gates | All fixed in this version | D34–D40, §7.4, §7.6–7.8, §7.10, §7.13–7.14, §4.5, §8.2, §0.3, §15.8 |

Earlier decisions re-confirmed:
* NetCDF cache with a separate grid;
* fingerprints inside files;
* the `d3dplot/` output sub-folder;
* the SLURM stub;
* agent skills on top of deterministic tooling;
* GPL-3.0;
* NetCDF for SMB measurements.

Alternatives considered and **not** chosen:

| Alternative | Why not |
|-------------|---------|
| Zarr cache | NetCDF agreed; readable from Matlab and QGIS. Zarr could be added behind the store interface later |
| dask for parallel processing | Task-level parallelism is simpler, predictable in memory, and works the same on Windows. dask arrays are not needed with per-time reads |
| datashader for large maps | An extra heavy dependency. xugrid's rasterisation plus matplotlib `imshow` covers the "raster" render mode |
| pixi environment | uv is already in use, faster to set up, and the package must also install with plain `pip`. A `pixi.toml` can be added for users who prefer it |
| click/argparse CLI | typer gives typed commands with little code, built on click |
| `FMModel` (standard model) for reading the MDU | Does not know the research keywords used in real MDUs; `ResearchFMModel` is used instead, after the upstream fix (D22, §14.1) |
| Reading partitions with `xu.open_mfdataset` each time | Too slow (F1) |

### 3.1 Review of the plan and implementation (v6.94, 2026-10-31)

**Scope.** This is a senior-developer review of the plan and of every commit from `29b08d3` to `73aba47` on local `main`. It covers `src/`, `tests/`, `tools/`, CI, and the documentation. The review was done against this plan's decisions and against the Matlab reference.

**Baseline.**
* `pytest -m "not requireslocaldata"`: 312 passed and 1 failed (RV-01). The run took 6 min.
* `mypy src` (strict) reports no issues in 92 files, and `mkdocs build --strict` passes.
* `ruff check`/`ruff format --check` fail on `src`/`tests` (RV-02). `tools/` has 245 more Ruff findings.
* Every `.py` file has an SPDX header.
* No code was changed by this review. The findings are actions for the next sessions.

**Status (2026-11-02):** rows marked *Resolved* are closed. Every other row is deferred to after the first release (user decision).

Severity: **H** = wrong results, a red build, or a plan rule broken; **M** = incorrect in specific cases, or a significant gap; **L** = minor. IDs `RV-nn` are stable. When a finding is resolved, mark it "fixed in `<commit>`" here and do not renumber.

#### 3.1.1 Build, repository and plan hygiene

| ID | Sev | Where | Finding | Action |
|----|-----|-------|---------|--------|
| RV-01 | H | `tests/test_map2d_process.py:336-349` | `test_smb_fraction_grouping_follows_per_fraction_statistics` runs only river-km analyses (`analysis_keys=()`), but since `44c8a83` it asserts map2d progress events (`Starting map2d analysis processing`, …). The suite on `main` is red. | **Resolved locally:** keep this test scoped to river-km events; map2d progress is covered by the combined-analysis test |
| RV-02 | H | `.github/workflows/ci.yml`, `pyproject.toml` | CI would fail on `main`. Ruff reports I001 in `variables/grouping.py:4`, and three files are unformatted (`river_km_statistics/config.py`, `variables/grouping.py`, `tests/test_map2d_process.py`). `uv run pytest` could not import `tools` in the former `tests/test_process_project.py`; only `python -m pytest` adds the working directory to `sys.path`. `tools/` is not linted at all. | **Resolved locally:** add `pythonpath = ["."]`, lint `src tests tools` in CI, and fix lint/format findings; the configured Ruff checks pass |
| RV-03 | M | git | The 12 commits `f1bd27c`…`73aba47` ("works", "geometry", "plot improvements", …) are not conventional commits and carry no Copilot trailer. They were committed directly on `main` and have been pushed to `origin/main` (now `f6a5b2d`) without force. This breaks §0.2 rule 4 and §15.8. | Accepted by the user: no regrouping, the commits stay as pushed. New work follows conventional commits with the Copilot trailer, one WP per branch |
| RV-04 (after first release) | M | this file | The status is inconsistent: <ul><li>The header says v6.82 while §0.1 says v6.93.</li><li>§0.1 says `main` = `4b88447`.</li><li>§0.4 is a chronological log, not a "where to continue" list. It jumps from item 22 to item 23 = WP 4.3 and omits WP 3.5, 4.1, 4.2, 4.6 and 5.x.</li><li>§0.3's install line differs from `AGENTS.md` (`.[dev]`).</li><li>§13.3 still says plain-FM integration "remains with WP 1.6".</li><li>§17 says "no decisions pending", but D74–D85 are still **P**.</li></ul> | Updated in v6.94 (header, §0.1, §0.4 item 0, §17). Confirm or reject D74–D85 with the user. Shorten §0.4 to the next steps and move the per-WP history to Appendix B |
| RV-05 (after first release) | M | §7.2 | The package layout does not match the code: <ul><li>`execute/` is really `execution/`; `reader.py`/`timeaxis.py` are `map_reader.py`/`time_axis.py`; `geometry/` is `river_km/`.</li><li>These listed modules do not exist: `quality.py`, `analyses/base.py` (plugin registry, D15/D59), `comparisons.py`, `hooks.py`, `logging.py`, `store/cache.py`, `plotting/templates.py`/`style.py`, and `measurements/raster.py`/`polygons.py`/`profiles.py`/`mat_convert.py`/`match.py`.</li></ul> | Rewrite §7.2 from the code. Record the missing analysis registry as an open WP (RV-07) |
| RV-06 | M | §0, §15.3 | The earlier review found WP 2.2b unimplemented: no sampling protocol, no 3D callbacks, and vertical modes silently ignored. | **Resolved locally:** WP 2.2b now provides `Sampling`/`GridSampling`, sampling fingerprints, vertical request normalization and reductions, 3D quantity callbacks, `.sub` metadata, a synthetic FM 3D variant, and analytic acceptance tests |
| RV-07 | H | §11, §15 | **There are no `prepare`/`process`/`run`/`status`/`clean` commands, and no WP owns them.** Processing is only possible through `tools/process_project.py`, which this plan does not mention. That script handles one simulation, always rebuilds caches unless `--reuse-inspection-cache` is given, then calls `plot` as a subprocess; `:270` passes `workers=None`. As a result: <ul><li>`execution.*`, `reprocess` and `--shard` are dead configuration;</li><li>`executor: slurm` validates and then raises `ValueError`;</li><li>the SLURM template always exits 2;</li><li>the `d3dplot.analyses` entry-point registry (D15, D59) does not exist.</li></ul> **Resolved in WP 2.4:** stage commands, analysis registry, multi-simulation support and `reprocess` are implemented; `tools/process_project.py` is retired |
| RV-08 (after first release) | M | `uv.lock`, `pyproject.toml` | CI installs HYDROLIB-core 1.5.0 from PyPI, which lacks the WP 0.1 keywords, while local runs use the unreleased branch. CI therefore tests different upstream code, and the real MDUs fail V-MDU-001 with the released version. | Record this in §14. Until WP 0.2 is released, pin the PR branch as a git source in a CI-only extra, or skip the MDU-keyword tests in CI with a reason |
| RV-09 (after first release) | L | §13.1/§13.5 | <ul><li>No coverage gate (`fail_under = 85` is absent) and no coverage upload.</li><li>The synthetic case is not cached across CI steps.</li><li>Nightly benchmarks do not exist.</li><li>`docs/cli.md:143-163` refers to the removed `run_maas_sk_processing.bat` and a git-ignored YAML.</li><li>`README.md` still says "package skeleton".</li></ul> | Add `[tool.coverage.report] fail_under = 85` once RV-01 is fixed. Make the `cli.md` example generic |
| RV-10 | L | §12, tests | <ul><li>V-MDU-002 and V-OUT-040 were missing.</li><li>Nine codes used in code still need dedicated tests: V-HOOK-001, V-MEA-002, V-MEA-005, V-OUT-020, V-OUT-025, V-PLOT-003, V-SMB-011, V-SMB-012 and V-SMB-015.</li></ul> | **Resolved locally:** implement V-MDU-002 and V-OUT-040 with focused tests; the remaining code-test inventory is open |

#### 3.1.2 Correctness bugs

| ID | Sev | Where | Finding | Action |
|----|-----|-------|---------|--------|
| RV-11 | H (known compatibility limitation) | §7.9a `vorticity` row; `variables/geometry.py:184-194`, `compute.py:154`; Matlab `D3D_vorticity_from_u1.m` | `ω_f = Σ s·u1·L / A` with `u1` the **edge-normal** velocity is the net outflow per area: a divergence by Gauss's theorem, not a circulation. The Matlab reference has the same behavior. The synthetic generator writes a tangential component into `mesh2d_u1`, so its analytic test does not establish physical vorticity for real output. `solve_streamfunction` (`geometry.py:196`) has the same normal/tangential limitation. | **Resolved by D103:** keep Matlab's established result; make no numerical change. Treat the divergence-like interpretation as a known compatibility limitation and require a new explicit user decision before changing it |
| RV-12 | H | `variables/selection.py:10-37`, `river_km_statistics/process.py:1384` | `quantity_selection_label` ignored the percentile, so `d10`/`d50`/`d90` could produce the same label and cache path. | **Resolved locally:** include `d<p>` in the selection label; regression tests verify distinct labels |
| RV-13 | H | `simulation/inspection.py:1163-1184` | `_mark_mdu_time_bounds` compared map `time` in seconds with `TStart`/`TStop` in `TUnit` without converting. With `TUnit = M` (the Rijn `D16000` acceptance case, §5.5), outputs could be flagged corrupt (V-OUT-030). | **Resolved locally:** convert both series to seconds, support the MDU minute token `M`, and test `TUnit=M`; retain the elapsed-offset comparison used by status (§7.11) |
| RV-14 | H | `river_km/geometry.py:188` | `build_segment_geometry` called `RiverKmProvider.from_points(points)` without `track`, while the process stage passed it (`process.py:700`). The two stages could choose different providers. | **Resolved locally:** pass the configured track into provider construction; a mixed-tag regression test covers the case |
| RV-15 | H | `plotting/stage.py:345` | The map2d plot stage took every `*.nc` in `cache/data/map2d/<var>/<selection>/`, including stale times and times from another analysis with the same variable and selection. This could change the `difference_time` baseline and break reference matching. | **Resolved locally:** load `times.nc`, apply the configured selector, and retain only cache files whose `(subrun, local_index)` is selected; an integration test verifies `times.at: last` |
| RV-16 | H | `analyses/map2d/plot.py:379, 603, 1075`; `plotting/stage.py:395` | Titles, file names and measurement titles used UTC; §7.8 requires the simulation's fixed offset. `Map2DPlotSource.model_time_zone` was also unset, so naive catalogue times could be matched one hour off. | **Resolved locally:** set the source offset from `times.nc`, pass it to measurement selection, and convert displayed times and file names; a `+01:00` integration test covers the output name |
| RV-17 | H | `river_km_statistics/plot.py:3434, 3600-3603` | Time series, cumulative values and space-time plots always use hydrodynamic time. With `times.axis: morphological`, the time integral is wrong by a factor of MorFac (Matlab `gdm_time_flow_mor`). | **Resolved locally:** time-series, space-time, and cumulative plots use the selected axis time; missing morphological metadata raises V-TIME-012. Regression tests verify morphological intervals and the missing-time failure |
| RV-18 | M | `analyses/map2d/plot.py`; `analyses/river_km_statistics/plot.py`; `simulation/time_axis.py` | Simulation and region comparisons matched on exact hydrodynamic-time equality, ignoring `times.axis`, `times.tolerance`, `duplicate_morphological_times`, and `time_matching` (§7.8); unmatched times were not recorded in `.dia` (D41). | **Resolved locally:** `TimeAxis.match` now preserves target/candidate pairs and unmatched outputs. Map2d and river-km simulation/region comparisons apply the configured axis, tolerance, duplicate policy, and reference/own direction; first-time differences use the first matched pair. Unmatched outputs and duplicate choices are reported. Regression tests cover tolerance, morphology, both matching modes, duplicate resolution, and baseline selection |
| RV-19 | M | `simulation/subrun.py` | `_rebase_path` returns the template path unchanged when it is outside the sub-run 0 folder (for example, an absolute `OutputDir`). Every SMT sub-run would then silently read sub-run 0's maps. | **Resolved locally:** reject a map path whose resolved location does not change during rebasing, reporting V-SIM-012; a regression test covers an absolute shared `OutputDir` |
| RV-20 | M | `simulation/status.py` | For SMT, `n_subruns = len(report.errors)`. If any sub-run has no maps, the whole simulation is reported `not_started` with a wrong count. | **Resolved locally:** count the discovered numeric sub-run folders rather than validation errors; a regression verifies the three-folder count when one sub-run lacks maps |
| RV-21 | M | `simulation/inspection.py` | The inspect-cache fingerprint includes only map-file stats and `time_zone`. It does not include the MDU (`Tzone`, `RefDate`, `TStart`/`TStop`), which drives the offset and the bound checks, so an MDU edit silently reuses a stale `times.nc`. This breaks D35. | **Resolved locally:** include the reference MDU content hash in inspection-cache inputs; regression changes `Tzone` and verifies cache rebuild plus V-TIME-002 |
| RV-22 | M | `simulation/map_reader.py` | Without a session, `Dataset(path)` was opened before `_NETCDF4_READ_LOCK` was taken. netCDF-C is not thread-safe. | **Resolved locally:** open and close each dataset inside the lock; a regression checks the lock during opens, and session reuse remains tested |
| RV-23 (after first release) | M | `simulation/inspection.py` | V-OUT-002 ("map unreadable") was also used for missing files, cache-write failures, unresolved time zones and optional boundary comparison. | **Resolved locally:** use V-OUT-001 for missing map inputs, V-OUT-041 for all inspection-cache writes, and V-TIME-002 for the documented UTC fallback when no model offset can be resolved; invalid configured offsets remain V-CFG-001. A failed optional bed-level boundary comparison is reported only as V-OUT-033 warning, not as an unreadable-map error |
| RV-24 | M | `plotting/views/map.py` | Automatic colour limits used all faces rather than visible faces; one-sided limits outside the data could produce an invalid interval. | **Resolved locally:** use visible-face values, retain the configured bound and extend the automatic bound if needed (D135); log adjustments and invalidate map2d and river-km diagnostic figure fingerprints. Tests cover polygon and raster views, updates, empty data, rendering and old-figure invalidation |
| RV-25 (after first release) | M | `analyses/map2d/plot.py` | A failing map2d hook aborted the whole plot stage; a partially rendered template could not safely be reused, and a movie could include a failed frame. | **Resolved locally:** log V-HOOK-001 and the traceback as a `.dia` error, skip the failed image, discard its figure and rebuild for the next image even in `per_image` mode. Omit a movie group if any frame hook fails, and include the hook-failure count in the stage summary |
| RV-26 | M | `measurements/map2d.py` | Catalogue entries from multiple surveys within `time_tolerance` were mosaicked together, so catalogue order could select the wrong survey. | **Resolved locally:** select the nearest eligible survey timestamp, choosing the earlier timestamp on ties, then mosaic its tiles (D134); invalidate old measurement-cache fingerprints and test both catalogue orders |
| RV-27 | M | `river_km_statistics/plot.py` | For `difference_time`, time-series overlays drew raw measurements on top of difference curves. Time-difference figure fingerprints also omitted model baseline frames; grouped overlays used the first plotted time, not each source's baseline. | **Resolved locally:** subtract the measurement at the selected km and nearest first model time; skip and log missing/non-finite baselines. Include model baseline fingerprints for time and simulation-time differences and invalidate old time-series figures. Grouped profile and time-series overlays use each source's first aligned model time and distinguish shared measurements with different baselines |
| RV-28 | M | `variables/compute.py` | On an empty bed layer (Σ F = 0), `dm` returned 0 and `dg` returned 1 mm instead of NaN. | **Resolved locally:** return NaN when the total fraction is close to zero; increment quantity versions and include them in profile/map1d cache identities. Regression tests cover empty, near-empty and populated layers |
| RV-29 | M | `variables/registry.py`; `variables/engine.py` | <ul><li>The alias `umag_layer` resolved to `velocity_magnitude` (§7.9a specifies a separate layered quantity).</li><li>Fraction selection and `sum_fractions` on `dm`/`dg`/`dXX` were silently ignored, contrary to §7.9a.</li></ul> | **Resolved locally:** report V-VAR-003 in static validation, cache planning and quantity evaluation for the mixture selection; retain layer selection. Register `umag_layer` as a distinct layer-required raw quantity, preserving the 2D fallback and direct NetCDF-name resolution. Reuse shared physical inputs only when the chosen candidate and dimensions are compatible; layer mean now reads the layered quantity and its version invalidates old caches. Regressions cover both request orders, distinct 3D fields, the 2D fallback and synthetic 3D output |
| RV-30 | M | `river_km/regions.py` | The V-SMB-011 coverage test used adjacent edge chords instead of the end cut-line directions, causing false or missed uncovered faces in bends. | **Resolved locally:** use the endpoint angles used to build the cut lines, invalidate the region geometry cache, and test inside/outside faces at both bent endpoints |
| RV-31 | M | `analyses/map2d/config.py:44-56`; `config/figure.py`; `MapViewConfig` | Several options are accepted and then ignored: `export`, `view_3d`, `velocity_vectors`, `mask_range`, `figure.formats` (the writer is hard-coded to PNG), `display_name` and `map.fixed_weirs`. | **Resolved locally:** `mask_range` and `velocity_vectors` (`scaled` or `normalized`) are implemented; `figure.formats` accepts only `png`, its sole writer. `export`, `view_3d`, `display_name` and `map.fixed_weirs` raise V-CFG-001 ("not implemented in v1") when set to a non-default value. Regression tests cover both paths |
| RV-32 (after first release) | M | `labels/data/variable_to_key.csv`; `analyses/map2d/plot.py` | Many canonical registry names lacked mappings to their existing translation keys, causing NetCDF-metadata fallbacks; map2d also rebuilt static labels for every frame. | **Resolved locally:** map all 47 registered canonical names to `VariableSpec.label_key` and test the full registry without warnings. Build quantity, comparison, coordinate and measurement labels once per map2d group; remove the duplicate x-coordinate label call |
| RV-33 (after first release) | M | `cli.py` (`validate`/`inspect`, `_make_diagnostic_log`, `plot`, `replot`) | A failure initializing diagnostic output can escape validation/inspection; unknown `--simulation` had inconsistent exit codes; `replot` did not catch `RiverKmStatisticsPlotError`. | **Resolved locally:** validate/inspect report output-initialization failures and exit 1; inspect/plot use exit 2 for unconfigured simulation labels; replot catches and formats river-km plot errors. Tests cover each path; `cli.md` documents the selection exit code |
| RV-34 (after first release) | M | `execution/tasks.py`; `execution/cache.py` | One unreadable cache file stopped planning. Under `if_changed`, it should be treated as a mismatch and rebuilt, with a `.dia` warning. | **Resolved locally:** recover per output path only for `if_changed`, mark the affected fingerprint missing so its state is a mismatch and schedules a rebuild, and carry the read error as a decision warning into `.dia`. Other policies remain strict; regression verifies a matching cache is still reused |
| RV-35 (after first release) | L | `variables/grouping.py` | Grain-size class boundaries were inconsistent: the Matlab custom single-limit case assigned equality upward, while the multi-limit final boundary assigned it downward. | **Resolved locally:** assign equality to the higher class for every limit, matching Matlab's default and one-limit convention; record the multi-limit exception and resolution in D136. Regression tests cover one and multiple limits |
| RV-36 (after first release) | L | D53; `variables/context.py`; `analyses/map1d/` | The `g`, `ρ` and `ρ_s` values used are not written to the `.dia`, which D53 requires. Map1D also constructed default contexts for derived quantities and omitted `.sed` from cache identity. | **Resolved locally:** log constants once per simulation (including sub-run-specific values where available); pass MDU/`.sed` context into Map1D quantity evaluation and fingerprint both files; invalidate old Map1D caches. Regressions verify one diagnostic record, gravity-sensitive Map1D Froude values and `.sed` cache invalidation |
| RV-37 (after first release) | L | `--fresh-figures`; `analyses/map2d/plot.py` | It only forces overwriting and never builds a fresh figure per image. The §7.14 pixel-identity test therefore compares draw-once with draw-once. | **Resolved locally:** rebuild the map template for every output image when `fresh_figures` is set. Regression tests assert one view creation per image for polygon and raster modes while comparing fresh outputs pixel-for-pixel |
| RV-40 | H | `analyses/profile/stage.py`; `analyses/map1d/stage.py`; `analyses/river_km_statistics/plot.py` | Profile, map1d and river-km titles and file names formatted the UTC clock, so figures were one hour off from Matlab and from map2d (§7.8). | **Resolved locally:** convert displayed times to the simulation's offset (river-km uses each cache's own offset) and keep cache names in UTC. HANNEKE profile figures now read `20020101T090255…`, as in Matlab. The map1d offset helper has a unit test; river-km has no offset test yet |
| RV-55 | M | `river_km_statistics/plot.py`, `_source_statistic_values` | Grouped region-difference values subtracted the partner frame but preserved only the left frame's fingerprint, allowing stale figures under `if_changed`, including time-difference baselines. | **Resolved locally:** retain the real left cache identity and propagate partner fingerprints through value, time, simulation and simulation-time comparisons, including both baselines. Regression tests change left and partner inputs and cover reference partners |

#### 3.1.3 Matlab parity decisions and disposition

RV-28 benchmark (Windows, 100,000 faces × 5 fractions, minimum of three
10-call runs): arithmetic mean 4.934 → 8.056 ms/call; geometric mean
6.913 → 9.041 ms/call. The added reduction detects near-empty layers.
RV-22 serial microbenchmark (Windows, one-value NetCDF, minimum of three
100-read runs): opening outside → inside the lock took 3.342 → 3.832 ms/read.
RV-26 selection-only benchmark (10,000 eligible catalogue entries, minimum of
three 30-selection runs): 3.403 → 8.187 ms/selection; file I/O is excluded.
RV-30 endpoint-range benchmark (100,000 faces, identical inputs, minimum of
three 30-call runs): 2.979 → 2.879 ms/call.
RV-24 automatic limit benchmark (100,000 faces, minimum of three 100-call
runs): 0.294 → 0.301 ms/call, including the visible-face selection after the fix.
RV-27 measurement selection benchmark (10,000 measurement times, minimum of
three 100-call runs): 0.005 → 2.256 ms per location, including nearest-baseline
matching and subtraction after the fix; figure rendering is excluded.
RV-55 region-difference preparation benchmark (Windows, 25 frames × 100
segments, minimum of five 100-call runs): 1.715 → 2.230 ms/call; the paired
baseline suppresses frame copies and figure rendering is excluded.
RV-29 cached grain-size request benchmark (Windows, 100 faces, minimum of five
10,000-call runs): 1.978 → 3.234 µs/call; model I/O is excluded.
RV-29 velocity request benchmark (Windows, 1,000 faces × 2 layers, minimum of
five 1,000-call runs with an in-memory reader): 11.163 → 17.837 µs per session
requesting both velocity aliases. The corrected aliases now resolve separately;
real model I/O is excluded, and a shared candidate is still read once.

| ID | Topic | Python | Matlab | Proposal |
|----|-------|--------|--------|----------|
| RV-38 | `std` of a segment with one face (`process.py:1548-1556`) | NaN | 0 | **Resolved by D104:** retain NaN and its regression test |
| RV-39 | Values × width (`plot.py:574-588`) | `mean_area_weighted · W` | `val_mean · W` | **Resolved by D105 and implemented locally:** multiply the area-weighted mean by width, including when the configured statistic is `mean`; add the weighted statistic to the cache and test the result |
| RV-11 | Vorticity | Matlab formula (divergence-like) | same | **Resolved by D103:** preserve Matlab parity; record the physical limitation and do not silently change numerical behavior |

#### 3.1.4 Performance

| ID | Sev | Where | Finding | Action |
|----|-----|-------|---------|--------|
| RV-40 (after first release) | H | `simulation/inspection.py:556-610`, `partitions._NETCDF4_READ_LOCK` | The single global netCDF4 lock covers every open and read. The 64-thread `time`/`morft` scan is therefore effectively serial: 8,580 network opens took 2,344 s against the §7.22 target of <2 min. Status opens the same files again. | **Addressed by D126 (implemented locally):** the time axis is built from one partition per sub-run for every `times` selector, and the full partition scan runs only when `check_corrupt_partitions` is `true`. Earlier measurement on synthetic r001 (`at: last`, before D126) took 9.524 s / 9 non-reference partition reads versus 5.866 s / 7 reads; the r209 target remains unmeasured |
| RV-41 (after first release) | H | `analyses/map2d/plot.py:323-573`; §7.13 | <ul><li>There is no `PlotGroupTask` and no workers; all map2d plotting runs serially in the main process.</li><li>Frames are the outer loop and extents the inner one, so the `MapView` (Python polygon loop at `views/map.py:325`, or rasterisation) is rebuilt per frame × extent.</li></ul> | **Partly resolved locally (v7.91):** map2d now loops extents first and frames second; normal plotting builds one map template per extent. Targeted replot limits the group to the requested extent. The synthetic two-frame/three-extent benchmark reduced template builds from 6 to 3; timings are recorded below. **Still open:** process-based parallelism over plot groups: map2d groups (analysis, variable, comparison, simulation) and equivalent river-km/map1d groups. Groups write to disjoint guarded folders after processing; frames stay sequential. Use processes, following `execution/runner.py` (`run_tasks`), because matplotlib is not thread-safe. User hooks must be picklable or the group falls back to serial. This is part of WP 2.4 |
| RV-42 (after first release) | M | `river_km_statistics/plot.py:2000, 2974, 3144, 3508, 1340, 1473` | Every image creates a new figure. The river-km views do not follow draw-once (§7.14, plotting instructions). | Resolved (user approved) for `_plot_profiles`: one `LineView` per limit and series shape, overlays cleared and limits re-autoscaled per frame, figure closed after the loop. Still open, to be done with the same pattern: `_plot_time_average_profiles` and the diagnostic `MapView` sites |
| RV-43 (after first release) | M | `map2d/plot.py:282`; `river_km_statistics/plot.py:602-614, 2925-2950` | Figure fingerprints hash the whole project and analysis dump, rebuilt per image. Any unrelated change (a new simulation, `execution`, another analysis) replots every figure, against §7.22 "only affected figures". | Fingerprint only the fields each view uses, once per group |
| RV-44 (after first release) | M | `map2d/plot.py:442-498`; `plotting/stage.py:283` | `replot` reads every frame and prepares measurements before it skips non-target figures. It also loads the caches of non-target simulations, so a missing cache elsewhere breaks a single-figure replot. | Filter by target before loading |
| RV-45 (after first release) | M | `river_km/regions.py:252-270` | `intersects_xy` runs over all faces for every segment polygon (faces × segments). | Restrict to region faces and use a `shapely.STRtree` |
| RV-46 (after first release) | M | `variables/geometry.py:98-109` | A Python double loop builds `edge_faces` in every task; this takes seconds per task on million-face grids. | Vectorise it, or store `edge_faces` in `grid.nc` |
| RV-47 (after first release) | M | `variables/engine.py` | About six INFO records per quantity, time and raw read go through the worker queue to the Rich console. The "used inputs" choice is appended on every cache miss. | Log these at DEBUG, and deduplicate choices before writing them to the `.dia` |
| RV-48 (after first release) | L | D35, §7.10 | Model-output identity uses the absolute path. With D88, the same file reached via `P:\` and via UNC (or after a move) gets a new fingerprint, and everything is reprocessed. | Fingerprint paths relative to the simulation folder, plus size and `mtime_ns` |

RV-41 map2d plotting benchmark (Windows, synthetic 2-face grid, two frames × three
extents, five cold end-to-end runs): median duration 1.701 → 1.600 s; map-template
constructions 6 → 3 per run; each run wrote six PNGs. The timing includes cache
reads and image writes and is indicative only; the reduction in template builds is
the direct regression measure.

#### 3.1.5 Robustness on real data (open r209 inspection failure)

The last Maas run ended in inspection with **1,754** V-OUT-002 reports, and the same files were readable later. 1,754 is not a multiple of the 44 partitions, which points to per-file, intermittent failures rather than missing sub-runs. The code gives these candidate causes, in order of likelihood; none is confirmed:

1. **No retry, and the error type is lost** (`inspection.py:577-610`): every `OSError` during a non-reference open becomes one V-OUT-002, without `errno`, exception type or path length. A transient SMB/network error is indistinguishable from a corrupt file. *Action:* include `type(error).__name__`, `errno` and `len(path)` in the message; retry `OSError` a bounded number of times with back-off; use V-OUT-001 for `FileNotFoundError`.
2. **Paths longer than 260 characters**: `os.scandir` handles them, but netCDF-C/HDF5 may open them through the ANSI Windows API and fail with ENOENT. *Action:* log the longest map path of r209; implement V-OUT-040 (RV-10).
3. **`HDF5_USE_FILE_LOCKING` is set late**: it is set inside `_netcdf4_module()`, but `cli.py` already imports `netCDF4` through `analyses.map2d.plot`/`plotting.stage`. *Action:* set it at the top of `d3dplot/__init__.py` (cheap and harmless) and verify whether HDF5 reads it per open.

Add a synthetic test that injects intermittent `OSError`s.

**Plan gap (RV-49, M, after first release):** under D36/D92, later sub-runs are trusted to share sub-run 0's topology, and nothing checks it. A re-partitioned restart with the same partition count would silently place values on the wrong faces. The time scan already opens every partition header, so comparing the `mesh2d_nFaces`/`nEdges` dimension sizes per partition with sub-run 0 is free. Report V-OUT-022 when they differ.

#### 3.1.6 Maintainability

| ID | Where | Finding | Proposal |
|----|-------|---------|----------|
| RV-50 (after first release) | `river_km_statistics/plot.py` (3,925 lines; the stage function is ~550 lines) | Too large to review or test in isolation | Split into a `plot/` package: `cache_frames`, `values` (statistics and comparisons), `measurement_overlays`, `diagnostic_maps`, one module per view (profile, profile_all_times, space_time, time_series, cumulative, time_average), `figure_io` (paths, reuse, fingerprints), and a thin `stage` |
| RV-51 (after first release) | `simulation/inspection.py` (2,926 lines; four functions of 280–360 lines) | Same as RV-50 | Split into an `inspection/` package: `metadata`, `time_cache`, `merge_plan`, `cache_io` |
| RV-52 (after first release) | `analyses/map2d/plot.py` (`plot_map2d_group` ~630 lines); `analyses/map2d/process.py` also holds SMB preparation; `measurements/map2d.py` (1,124 lines) | Mixed responsibilities | Separate the frame/comparison iterator, limits, measurement provider and fingerprint builder. Move the shared `ProcessTask` processor out of `map2d/` (it serves every analysis, D27). Split measurements into `raster`, `polygons`, `cache` (as §7.2 intended) |
| RV-53 (after first release) | `_netcdf4_module` in five modules; private `_NETCDF4_READ_LOCK`, `_MAX_DISCOVERY_WORKERS` and `_hook_fingerprints` imported across packages | Hidden coupling | Add one `d3dplot/io/netcdf.py` (lock, module, environment) and a public `plotting.hooks` |
| RV-54 (after first release) | Missing tests (beyond those listed above) | — | <ul><li>Multiple extents × frames build one template per extent.</li><li>Autoscale on visible faces.</li><li>Non-UTC display.</li><li>Two surveys within tolerance.</li><li>Replot of `difference_simulation`.</li><li>Hook failure continues.</li><li>Worker crash (`BrokenProcessPool`) and an unpicklable result.</li><li>Template rebasing with an absolute `OutputDir`.</li><li>Edge-plan and `globalnr`-less matching.</li><li>V-OUT-032/033 restarts.</li><li>`std` with one face.</li><li>Morphological-axis cumulative values.</li><li>The success path of `check_map_headers` (`tools/process_project.py` is retired).</li></ul> |

#### 3.1.7 Recommended order

1. **Green build:** RV-01 and RV-02 are resolved locally and the CI-eligible suite passes; RV-03 remains a pre-push blocker. Do not rewrite history without explicit approval.
2. **Wrong-result bugs:** RV-11 is resolved by D103 as a deliberate compatibility limitation; RV-12–RV-21 and the D100 map2d appearance/cache regression are fixed locally.
3. **r209 robustness and inspection speed:** §3.1.5 and RV-49. D106 is approved and the safe `times.at: last` scan path is implemented locally; measure it on r209 only when that local-data validation is authorized.
4. **Parallel plotting (RV-41)** and the WP 2.4 remainder (plugin runtime handlers, SLURM submission) are needed before WP 5.1 can close.
5. **Plan alignment:** RV-05, RV-06, RV-10, RV-31, D74–D85 confirmation.
6. **Performance and maintainability:** RV-42–RV-48, RV-50–RV-53.

---

## 4. Reference: Matlab `D3D_plot`

Entry point: [D3D_plot.m](https://github.com/openearth/matlab-tools/blob/main/applications/vtools/D3D/plot/D3D_plot.m). Local copy: `c:\checkouts\oet_matlab\applications\vtools\D3D\plot\`.

### 4.1 Workflow

```
in_plot (struct or JSON)
  └─ gdm_read_input, create_mat_default_flags      copy global flags into every tag
  └─ for each simulation:
       simulation_paths -> D3D_simpath              detect D3D4/FM/SOBEK3/SMT, find files, cache simdef.mat
       gdm_create_mat                               per enabled tag: gdm_create_mat_<TAG>  -> mat/*.mat
  └─ gdm_plot (all simulations)                     per enabled tag: gdm_plot_<TAG>        <- mat/*.mat
  └─ gdm_adhoc                                      project-specific functions
  └─ gdm_save_json                                  configuration used (provenance, replot)
  └─ copy log to <reference sim>/log
```

Tags: `GRD`, `M2D`, `M1D`, `PRF`, `SMB`, `HIS`, `HFM`, `CRS`, `STO`, plus legacy tags.

### 4.2 Concepts kept

* **Comparison variants**: value; difference with the initial time; difference with the reference simulation; the combination of both; percentage difference; all simulations in one figure; all times in one figure; space–time; movies.
* **Selections**: variable (short names, [D3D_list_of_variables.m](https://github.com/openearth/matlab-tools/blob/main/applications/vtools/D3D/fcn/D3D_list_of_variables.m)); fraction index; layer, depth average or elevation; times; flow vs. morphological time.
* **Cache**: one file per (tag, variable, time, …) ([mat_tmp_name.m](https://github.com/openearth/matlab-tools/blob/main/applications/vtools/D3D/plot/mat_tmp_name.m)), with the grid stored separately. **Matlab cache names use the hydrodynamic time**, e.g. `M2D_20210222074325_var_bl.mat` is morphological time 2021-08-12.
* **Simulation status** ([D3D_status.m](https://github.com/openearth/matlab-tools/blob/main/applications/vtools/D3D/fcn/D3D_status.m)): not started / running / finished / interrupted, stored only when final.
* **Provenance**: the JSON of the configuration used.
* **Ad-hoc functions** applied to figures (`function_handles`).

### 4.3 Pain points addressed

1. Late, scattered validation.
2. An untyped configuration where typos are silently ignored.
3. A cache keyed only on file names, so stale data is reused.
4. Serial loops, with shuffling (`order_anl`) as the only way to run in parallel.
5. Processing mixed with plotting, and copy-pasted logic.
6. Cryptic, overlapping flags.
7. Every figure is rebuilt from scratch, which is slow for zoomed windows.
8. Measurements are re-read for every colour-limit set, window and simulation.

### 4.4 M2D in Matlab

[gdm_create_mat_M2D.m](https://github.com/openearth/matlab-tools/blob/main/applications/vtools/D3D/plot/gdm_create_mat_M2D.m), [gdm_plot_M2D.m](https://github.com/openearth/matlab-tools/blob/main/applications/vtools/D3D/plot/gdm_plot_M2D.m), [fig_M2D.m](https://github.com/openearth/matlab-tools/blob/main/applications/vtools/D3D/plot/fig_M2D.m)

* **Processing**: per time and variable, read the face values (with layer, fraction, depth-average or elevation selection) and store them. Optional exports: shapefile, NetCDF. Velocity vectors and grid polygons are cached too.
* **Plotting**, per variable, time and comparison: one image per colour-limit set (`clims` rows) × window (`xlims`/`ylims` rows, or windows along river km: `fpath_rkm_plot_along` ± `rkm_tol_x/y`).
* **Overlays**: tiles, land boundary, fixed weirs, velocity vectors, river-km labels.
* **Measurements**: a second panel (§4.6).

### 4.5 SMB in Matlab, including the geometry (must be preserved)

[gdm_create_mat_SMB.m](https://github.com/openearth/matlab-tools/blob/main/applications/vtools/D3D/plot/gdm_create_mat_SMB.m), [gdm_create_mat_SMB_postprocess.m](https://github.com/openearth/matlab-tools/blob/main/applications/vtools/D3D/plot/gdm_create_mat_SMB_postprocess.m), [gdm_plot_SMB.m](https://github.com/openearth/matlab-tools/blob/main/applications/vtools/D3D/plot/gdm_plot_SMB.m), [gdm_read_summerbed.m](https://github.com/openearth/matlab-tools/blob/main/applications/vtools/D3D/plot/gdm_read_summerbed.m), [gdm_load_rkm_polygons.m](https://github.com/openearth/matlab-tools/blob/main/applications/vtools/D3D/plot/gdm_load_rkm_polygons.m), [convert2rkm.m](https://github.com/openearth/matlab-tools/blob/main/applications/vtools/rkm/convert2rkm.m), [perpendicular_polyline.m](https://github.com/openearth/matlab-tools/blob/main/applications/vtools/polyline/perpendicular_polyline.m), [angle_polyline.m](https://github.com/openearth/matlab-tools/blob/main/applications/vtools/polyline/angle_polyline.m), [cen2cor.m](https://github.com/openearth/matlab-tools/blob/main/applications/vtools/general/cen2cor.m), [branch_str_num.m](https://github.com/openearth/matlab-tools/blob/main/applications/vtools/rkm/branch_str_num.m), [which_river.m](https://github.com/openearth/matlab-tools/blob/main/applications/vtools/rkm/which_river.m), [branch_rijntakken.m](https://github.com/openearth/matlab-tools/blob/main/applications/vtools/rkm/branch_rijntakken.m), [branch_maas.m](https://github.com/openearth/matlab-tools/blob/main/applications/vtools/rkm/branch_maas.m), [correct_for_bendcutoff.m](https://github.com/openearth/matlab-tools/blob/main/applications/vtools/rkm/correct_for_bendcutoff.m)

**Concept.** A *region polygon* (typically the summer bed) selects the model cells that belong to the region. Lines perpendicular to the river axis, between consecutive river-km points, cut the region into segments. Statistics per segment are computed from the cells that are in the region **and** in the segment.

```
            L_i ─────────── L_i+1 ─────────── L_i+2        L/R: offset ±half_width
             │   segment i    │   segment i+1   │             perpendicular to the axis
   axis ── e_i ──── c_i ──── e_i+1 ─── c_i+1 ── e_i+2      c: requested km (centre)
             │  ░░region░░░░  │  ░░░░░░░░░░░░░  │           e: segment edge
            R_i ─────────── R_i+1 ─────────── R_i+2        cut line = segment L_k–R_k
```

**River-km file (input; format fixed).**
* Comma-delimited text, one header line, columns `x, y, branch label, km`:
  ```
  X,Y,MODELKM,KM
     175918.445300,   308038.484400,3.00_MA,  3.000000
  ```
* Branch tag = the text after the first `_` of column 3, compared case-insensitively. If there is no `_`, the whole string is the tag.
* Matlab writes a parsed `.mat` copy next to the CSV. **The Python tool caches in its own cache instead.**

**River detection (from the tags in the file; decided).** Matlab decided this from the track string instead.

| Tags in the file | River | Branch of a km |
|------------------|-------|----------------|
| any of `RH`/`Rhein`, `BR`, `PK`, `WA`/`WL`, `BO`, `NI`, `NR`, `LE`, `IJ` | Rijntakken | From the user's **track** and the km (table below); the track is required |
| `MA`, `BM` | Maas | `MA` if km ≤ 230.0, else `BM` |
| other / none | Generic | The single tag. If there are several tags, the user gives the branch |

| Rijntakken track | Branch by km |
|------------------|-------------|
| `WA` (`WL`, `BO`, `NI`) | > 867.00 `WA` · > 852.90 `BR` · else `Rhein` |
| `IJ` | > 878.05 `IJ` · > 867.05 `PK` · > 852.90 `BR` · else `Rhein` |
| `NR`, `LE` | > 929.35 `LE` · > 878.08 `NR` · > 867.05 `PK` · > 852.90 `BR` · else `Rhein` |
| `PK` | `PK` (error outside 867.05–878.05) |
| `BR`, `RH` | as given |

**Provider implementation and Matlab flags.** Provider tags, track thresholds, cutoffs, and `ds_pol_km` are stored in package data, not embedded in geometry code. Provider matching is case-insensitive. An explicit `track: MA` selects the Maas provider and uses `MA` through km 230.0, then `BM` above 230.0; if the selected tag is absent from the file, coordinate lookup reports the missing branch. Waal-family Rijntakken tracks use the default Matlab `waal_name = 'WA'`; the optional `NI_BO` argument is not exposed, so `BO` and `NI` are not selected by default. A single explicit branch is broadcast, or `branches` may supply one value per requested centre. A Rijntakken `track` takes precedence over file-based provider detection and explicit generic branches, matching `gdm_load_rkm_polygons.m`. Geometry construction allows and logs Matlab-style endpoint extrapolation; direct provider coordinate calls remain strict by default.

The Matlab checker maps legacy tag `fig_map_summerbed_01` to `SMB` and reads no geometry flags. `gdm_create_mat_SMB.m` and `gdm_plot_SMB.m` call `gdm_parse_summerbed.m`: `sb_pol` and `fpath_rkm` are required; `rkm_name` and `rkm` are required; `rkm_br` and `rkm_track` default empty, and one must supply a branch or track. `gdm_load_rkm_polygons.m` defaults its optional `parallel_distance` to 1000 m and `ds_pol` to 0.1 km. `do_plot_inpoly` defaults false for the per-segment diagnostic. The remaining `do_*`, `tim_tol`, and plotting-limit defaults in `gdm_parse_summerbed.m` apply to processing/plotting work packages, not provider geometry.

**Algorithm** (per region × km set; distances in m, km in km):
1. **Centres**: `c_1..c_n`, the requested km values; not necessarily equidistant.
2. **Edges and lengths**: `e = cen2cor(c)`, the midpoints with extrapolated ends (`e_1 = c_1 − Δ_1/2`, `e_{n+1} = c_n + Δ_{n−1}/2`). `Δs_i = e_{i+1} − e_i` (km), from the original centres.
3. **Bend cutoffs** (provider data; today IJssel 891.9–896.0, 902.5–903.0, 905.3–910.0):
   * centres inside a cutoff are removed;
   * after filtering, edges are rebuilt as `c_i − Δs_i/2` for each retained centre and `c_n + Δs_n/2` for the final edge, even when no centre was removed; the retained `Δs_i` remain the segment lengths used by statistics;
   * an edge `q` inside a cutoff interval `(a, b)` (tolerance `0.01` km at both ends: `a + 0.01 < q < b − 0.01`), with `c` the centre of its segment, is mapped as in `correct_for_bendcutoff.m`:
     * if `q > c`: `q' = b + (q − a) − 0.1`;
     * else: `q' = a + (q − b) + 0.1`.
     
     The constant `0.1` km is Matlab's `ds_pol`. The provider data holds it per river.
4. **Edge coordinates**: each edge has a branch (from the provider). Its x, y are interpolated linearly in km between the two bracketing points of **that branch** in the file. At a branch transition the two edges of a segment can lie on different branches; the segment polygon is still built from its two edge cut lines, as in Matlab.
5. **Direction**: `θ_k = atan2(y_{k+1} − y_{k−1}, x_{k+1} − x_{k−1})`. The ends copy the angle of their neighbour; with 2 edges, both use the direction between them.
6. **Cut lines**: `L_k = e_k + W·(cos(θ_k+π/2), sin(θ_k+π/2))`, `R_k = e_k − W·(…)`. `W` = `half_width_m` (Matlab default 1000).
7. **Segment polygons**: `P_i = [L_i, L_{i+1}, R_{i+1}, R_i]`.
8. **Region membership**: the face centre is inside the region polygon (shapefile; multi-part allowed). Multipart geometries are unioned, holes are preserved, and an optional concave hull builds one polygon from unordered parts (Matlab `boundary(…, 0.8)`, default off). Region CRS is retained and transformed to the model CRS when available; a missing source CRS or failed transformation is V-SMB-002.
9. **Assignment**: a face belongs to segment `i` if its centre is in `P_i` **and** in the region. Faces whose value is NaN or ±Inf are excluded at processing time.
   * **Boundaries are deterministic.** Points exactly on a region boundary count as inside (Matlab `inpolygon` includes the boundary): `shapely.covers`-equivalent, implemented as `contains_xy | touches`. A point exactly on a shared cut line belongs to the **lower** segment index (Matlab would count it in both segments: a deliberate difference). Ties are resolved by index order, so results do not depend on the shapely version.
   * Multi-part regions are the union of their parts. Holes are respected.

**Statistics per segment** (Matlab definitions):

| Statistic | Definition |
|-----------|------------|
| `mean` | mean of the valid values |
| `std` | standard deviation with N−1 normalisation |
| `max`, `min` | maximum and minimum |
| `count` | number of valid faces |
| `sum` | sum of the valid values |
| `sum_per_length` | `sum / (Δs_i·1000)` |
| `mean_area_weighted` | `Σ(v·A)/ΣA`, with A the face area (`mesh2d_flowelem_ba`) |

**Post-processing**: streamwise slope (`detab_ds`, central difference of `mean` over the km centres); value × width (flow or morphological area per length); region differences; time averages.

**Plots**:
* views: profile along km per time; all simulations; all times; space–time; time series at chosen km; cumulative in time; stacked fractions;
* each view with the difference variants;
* measurements per region;
* region groups (several regions in one figure);
* diagnostic polygon-membership plot.

**New checks** (Matlab had none):
* every `P_i` is a valid, non-self-intersecting quadrilateral (cut lines can cross in sharp bends with a large `W`). **Error** V-SMB-010, unless `allow_invalid_segments: true`;
* no face is assigned to two segments (overlap). **Error** V-SMB-013, same override;
* coverage: region faces between the perpendicular endpoint planes through the first and last river-km edges that are in no segment (`W` too small). Warning V-SMB-011 with the count; points on a shared cut line are assigned to the lower index and are not reported as an overlap;
* the requested km are within the branch range in the file;
* edge-to-axis distance within tolerance (`TolMinDist`).

*To confirm in the acceptance test:* that the Python face centre (`mesh2d_face_x/y`) equals Matlab's `Xcen/Ycen`.

### 4.6 Measurements in Matlab

**M2D**: [gdm_ini_2D_mea.m](https://github.com/openearth/matlab-tools/blob/main/applications/vtools/D3D/plot/gdm_ini_2D_mea.m), [gdm_load_2D_measurements.m](https://github.com/openearth/matlab-tools/blob/main/applications/vtools/D3D/plot/gdm_load_2D_measurements.m), [SHP_read_and_filter.m](https://github.com/openearth/matlab-tools/blob/main/applications/vtools/general/SHP_read_and_filter.m), [VRT_bounding_boxes.m](https://github.com/openearth/matlab-tools/blob/main/applications/vtools/general/VRT_bounding_boxes.m)
* **Catalogue** CSV: `time, file, factor`. Times are ISO 8601 with offset. Files: `.tif`, `.vrt` (bounding boxes from `ComplexSource`/`DstRect` and a `, `-separated `GeoTransform`), `.shp`. Matlab uses the paths as given; relative paths are not resolved.
* **Selection**: `|t_mea − t| < tol_time_measurements` (default 30 days) and bounding box overlapping the window ± `tol_x/y_measurements` (default 1000 m). All files for one image must have the same type.
* **Rasters**: windowed read × `factor`; mosaic in catalogue order (fill only empty cells); validity mask; 0.5-cell shift attempt when grids are not aligned.
* **Polygons**: the value field (`MEAN`) is set to NaN when:
  * `COUNT/area < 0.99`, with area field `oppervlak_` (Matlab default; it is `A` in the 2026 data);
  * the location code (`Locatie`; `locatie` in 2026) is not in −3…3. The code is parsed by [pol_str2double.m](https://github.com/openearth/matlab-tools/blob/main/applications/vtools/morpho_setup/pol_str2double.m): `R` → +, `L` → −, followed by one digit.
* **Comparisons**:
  * `value`: measurements at *t*;
  * `difference_time`: *t* − *t₀*. Rasters are subtracted on the grid intersection; polygons by order, which requires the same count;
  * differences between simulations: no measurements.
* **Display**: a second panel to the right with the same colormap and limits; title = mean measurement time. `do_clims_measurements=1` takes the colour limits from the measurement range.

**SMB**: [gdm_load_measurements_match_time.m](https://github.com/openearth/matlab-tools/blob/main/applications/vtools/D3D/plot/gdm_load_measurements_match_time.m), [gdm_load_measurements.m](https://github.com/openearth/matlab-tools/blob/main/applications/vtools/D3D/plot/gdm_load_measurements.m)
* One `.mat` per region, with the structure:
  ```
  data.<variable>.<statistic>.{rkm[nx], s[nx] (optional), tim_dnum[nt] (Matlab datenum, unsorted), val[nx,nt], unit}
  data.<variable>.source{nt}
  ```
* Aliases:
  * variables: `bl` = `mesh2d_mor_bl` = `DPS`;
  * statistics: the model `val_mean_weighted` is compared with the measured `val_mean`.
* Matching:
  * profile views: the nearest time within `tol_time_measurements` (days);
  * time series: the nearest km within 1 km (hard-coded).
* Differences in time: *t* − *t₀*. None for simulation differences.
* Region differences use `measurements_diff`.
* Axis limits can include the measurements (`do_include_mea_xylims`).

---

## 5. Reference: real data (Maas, `r209`; read-only)

### 5.1 Locations

| Item | Path |
|------|------|
| Example script (acceptance case 1) | `p:\dummy-project-b\scripts\dummy-analysis\main_plot_01.m` |
| Project paths function | `…\E_Software_Scripts\co\00_general\paths_project.m` |
| Simulation | `p:\dummy-project-b\C_Work\dummy-model\computations_smt\r209\` |
| Matlab output of the example | `r209\mat\` (47 files), `r209\fig\` (3 819 PNGs) |
| River-km files | `…\C_Work\00_data\01_rkm\` (`rkm.csv` with `MA` tags, `rkm_1km_lr.csv`, `rkm_3km_lr.csv`, …) |
| Region shapefiles | `…\C_Work\00_data\02_sb\` (`L1R1.shp`, …) |
| SMB measurements | `…\C_Work\00_data\11_bl_DM_pol_measurements\dummy-measurements-2021-2026\<region>_measured.mat` |
| 2D measurement catalogues | `…\C_Work\00_data\12_2D_measurements\2D_measurements_02.csv` |
| Land boundary | `…\C_Work\00_data\05_landuse\j21_ldb.mat` (Matlab cache; the source `.ldb` is unknown). Recreated as `data_local\maas\j21_ldb.ldb` (D45), in the format of `…\dummy-model\geometry\dummy-model_thd.pli` |

### 5.2 Structure and peculiarities of `r209`

* **SMT**: `smt.yml`; `output/0 … output/194` (195 sub-runs, no gaps). `output/work` is present only while running.
* **Sub-run folder** contents:
  * `dflowfm.mdu` plus partition MDUs `dflowfm_0000.mdu … dflowfm_0043.mdu`;
  * `mor.mor` (`MorFac = 10`, `MorStt = 86400 s`), `dimr_config.xml`, restart files;
  * `results/dflowfm_00pp_map.nc` (44 partitions, about 113 MB each, so about 8 GB per sub-run and about 1.6 TB in total);
  * `results/dflowfm_00pp.dia` and `results/dflowfm.dia`.
* **Map file**:
  * dimensions: `mesh2d_nFaces` ≈ 12 500 per partition (501 230 faces after merging), `time = 3`, `nSedTot = 12`, `nBedLayers = 7`;
  * 68 variables, among them `mesh2d_mor_bl`, `mesh2d_flowelem_ba`, `mesh2d_flowelem_domain` (0-based, equal to the partition number in the file name), `mesh2d_flowelem_globalnr`, `mesh2d_lyrfrac(time, face, layer, fraction)` and `morft`.
* **Time**:
  * `time` and `morft` both have units `seconds since 2021-02-08 00:00:00 +01:00`;
  * the MDU has `RefDate = 20121231`. The map files were updated afterwards (the script mentions `update_mat_to_newtime.m`);
  * global attribute `time_coverage_start = 2013-01-01…` (stale).
* **Map times per sub-run**: `TStart`, `TStart + spin-up` and `TStop`, with `TStart(k+1) = TStop(k)`. The boundary time therefore appears twice.
* **Morphological time**: constant during spin-up (+11.5 s), then +`MorFac`·Δt.
* **CRS**: `projected_coordinate_system` has EPSG 0 ("Unknown projected").
* **Status**: "Computation finished at:" appears about 10 lines before the end of the partition `.dia` files, never in `results/dflowfm.dia`.
* **Corrupt partition**: sub-run 0, partition 0021, map times 2–3 have garbage `time`/`morft`/values (F3). Sub-runs 1 and 177 are fine.
* **Matlab time cache** (`mat/M2D_tim.mat`): the 4 requested morphological times (2021-02-08, 2021-08-08, 2023-01-15, 2025-12-31, tolerance 10 days) matched 2021-02-08, 2021-08-12, 2023-01-16 and 2026-01-01, in sub-runs 0, 18, 48 and 177.

### 5.3 Measured costs (r209, one sub-run, from a Windows laptop over the network)

| Operation | Time |
|-----------|------|
| `dfm_tools.open_partitioned_dataset` (44 partitions) | 74.7 s |
| … then load `mesh2d_mor_bl` at one time | 9.6 s |
| Merge plan: read `mesh2d_flowelem_domain` of 44 partitions | 1.4 s (once per simulation) |
| Direct read of one variable at one time, 44 partitions, with the merge plan | 1.0 s |
| `Parser.parse_as_dict` of the MDU / `.mor` / `.sed` | 0.19 / 0.08 / 0.10 s |
| HYDROLIB-core `PolyFile` of 10⁶ points (synthetic `.ldb`) | 7.7 s |

### 5.4 HYDROLIB-core on the real MDU

`FMModel(path, recurse=False)` raises pydantic `ValidationError`s ("Unknown keywords are detected in section …") for `[sediment]` (`dredgefile`, `morcfl`, `dzbdtmax`, `morphopol`, `inmorphopol`), `[time]` (`tstarttlfsmo`), `[restart]` (`rstignorebl`), `[output]` (`wrimap_trachytopes`, `writedfminterpretedvalues`, `wrirst_bnd`, `nccompression`) and others. `UnknownKeywordErrorManager` (`hydrolib/core/dflowfm/ini/util.py`) has no option to downgrade these errors to warnings.

`ResearchFMModel` (`hydrolib.core.dflowfm.research.models`, which also accepts research keywords) gets much further. It fails only on:
* `[geometry]` `circumcentermethod`, `circumcentertolerance`: deprecated keywords; D-Flow FM itself only warns about them (seen in the `r209` `.dia`);
* `[sediment]` `dredgefile`, `morcfl`, `dzbdtmax`, `morphopol`, `inmorphopol`: valid morphology keywords that are missing from the model.

Related upstream issues:
* [#931](https://github.com/Deltares/HYDROLIB-core/issues/931) (obsolete/deprecated keywords; its to-do list includes "unknown keywords → warning, later error, once all keywords are in `mdu.json`");
* [#643](https://github.com/Deltares/HYDROLIB-core/issues/643) (strict unknown-keyword checks for other files);
* [#788](https://github.com/Deltares/HYDROLIB-core/issues/788), [#648](https://github.com/Deltares/HYDROLIB-core/issues/648) (precedents: missing MDU keywords added).

No issue existed (2026-10-25) for the missing `[sediment]` keywords.

**Cross-check with the official MDU specification** (`Deltares/Delft3DFM.File.Specifications`, `specifications/dflowfm/mdu.json`, commit `fe15f64`, blob `3a57da78`) of all 13 keywords rejected by `FMModel` in the `r209` MDU:

| Section | Keyword (spec spelling) | Spec type, default | Spec status | HYDROLIB-core today | Needed change |
|---------|-------------------------|--------------------|-------------|---------------------|---------------|
| sediment | `dredgeFile` | path, `''` | standard | missing | add to `Sediment` |
| sediment | `morCFL` | intbool, `1` | standard | missing | add to `Sediment` |
| sediment | `DzbDtMax` | float, `0.1` (m) | standard | missing | add to `Sediment` |
| sediment | `morphoPol` | path (`*.pol`), `''` | standard | missing | add to `Sediment` |
| sediment | `inMorphoPol` | intenum {0, 1}, `1` | standard | missing | add to `Sediment` |
| geometry | `circumcenterMethod` | enum {`internalNetlinksEdge`, `internalNetlinksLoop`, `allNetlinksLoop`}, `allNetlinksLoop` | **deprecated** (2026-03-01) | missing | accept, warn as deprecated |
| geometry | `circumcenterTolerance` | float, `1e-15` (m) | **deprecated** (2026-03-01) | missing | accept, warn as deprecated |
| output | `ncCompression` | intbool, `0` | standard | research only | move to `Output` (optional, 2nd PR) |
| output | `wriMap_trachytopes` | intbool, `0` | standard | research only | move to `Output` (optional, 2nd PR) |
| time | `tStartTlfsmo` | float, `0.0` (tUnit) | standard | research only | move to `Time` (optional, 2nd PR) |
| output | `wrirst_bnd` | intbool, `1` | research | research | none |
| output | `writedfminterpretedvalues` | intbool, `0` | research | research | none |
| restart | `rstignorebl` | intbool, `0` | research | research | none |

With the 5 `[sediment]` and 2 `[geometry]` changes, `ResearchFMModel` reads the `r209` MDU (PR 1, §14.1, adds these plus `upperLimitSSC` and `calculateBedLevelOverNonActiveLinks`). The last 6 keywords are already covered by `ResearchFMModel`, which is why D22 uses it rather than `FMModel`.

### 5.5 Reference: plain D-Flow FM run (Rijn, `D16000`; read-only)

Second real case, a **regular (non-SMT) D-Flow FM simulation** (acceptance case 2, §13.4):

| Item | Value |
|------|-------|
| Folder | `p:\dummy-project-c\C_Work\dummy-model\computations\test\D16000\` |
| MDU | `RIJN.mdu` (plus partition MDUs `RIJN_0000…0003.mdu`) |
| DIMR | `dimr_config.xml` with **two components**: `FlowFM` (`dflowfm`, `RIJN.mdu`, processes 0–3) and `Real-Time Control` (`FBCTools_BMI`, working dir `../../../rtc/rtc_ini1`). Discovery must select the `dflowfm` component, not the first one |
| Net file | `rijn-beno24_6-v1a_net.nc` (270 MB) and partition net files `…_000p_net.nc` |
| Time | `RefDate = 20000101`, `Tunit = M`, `Tzone = 1`, run defined by `StartDateTime = 20000101000000` / `StopDateTime = 20000119000000` (instead of `TStart`/`TStop`; `MduInfo` must handle both) |
| Output | `results/`: 4 partition map files (≈ 400 MB each), `RIJN_0000_his.nc` (3.2 GB, partition 0 only), 4 `*_fou.nc`, `.dia` files |
| Map | `MapInterval = 14400 s` → **109 map times**; units `seconds since 2000-01-01 00:00:00 +01:00`; EPSG 0; faces per partition ≈ 131 000 (≈ 523 600 owned in total), up to 6 nodes per face (hexagons), 268 651 edges in partition 0 |
| Map variables (time-dependent) | `mesh2d_s1`, `mesh2d_waterdepth`, `mesh2d_ucx`, `mesh2d_ucy`, `mesh2d_ucmag`, `mesh2d_u1`, `mesh2d_cfcl`, `mesh2d_cftrt`, `mesh2d_dtcell`, `mesh2d_Numlimdt`; **no morphology** (no `morft`, no `mesh2d_mor_bl`; bed level from `mesh2d_flowelem_bl`) |
| Status | "Computation finished" in the 4 partition `.dia` files, not in `RIJN.dia` (same pattern as `r209`) |
| HYDROLIB-core | `FMModel` rejects 8 keywords (`[geometry]` 3, `[output]` 5); `ResearchFMModel` rejects only `[geometry]` `calculateBedLevelOverNonActiveLinks`, `circumcenterMethod`, `circumcenterTolerance` → added in PR 1 (§14.1) |

What it tests: plain FM discovery (DIMR with several components), `StartDateTime` handling, time-block parallelism (109 times, §7.13), hexagonal faces, a hydrodynamic-only run (`times.axis: morphological` must be rejected, V-TIME-012), derived quantities from velocity (Froude, vorticity from `mesh2d_u1`).

## 6. Libraries and tools

### 6.1 Reused domain libraries

| Need | Library and API | Notes |
|------|-----------------|-------|
| MDU | Native reader `model_input/mdu.py` (WP R.3); keyword list `model_input/mdu_keywords.py` (WP R.4) | Replaces `ResearchFMModel(path, recurse=False)` (D22, D121). §14.1 is not needed by d3dplot |
| `.mor`, `.sed` | Native INI reader `model_input/ini.py` (WP R.2) | `.mor` values arrive as `"10   [-]   comment"`: take the first token |
| `dimr_config.xml` | Native reader `model_input/dimr.py` on `xml.etree.ElementTree` (WP R.5) | Must match the HYDROLIB-core baseline on the local models (synthetic case and `fm`) |
| `.ldb`, `.pli`, `.pol` | Native Tekal reader `model_input/polyline.py` (WP R.6) | HYDROLIB-core takes 7.7 s/10⁶ points; cached (§7.16) |
| Windows/Linux paths in model files | `paths.py` (D88), replacing HYDROLIB-core `FilePathStyleConverter` and `PathStyle` (WP R.9) | |
| Merged grid, ghost cells (once per simulation) | dfm_tools `open_partitioned_dataset` (xugrid `merge_partitions`) | Only to build the grid and verify the merge plan (D21) |
| Grid object, topology, plotting helpers, rasterising | xugrid `Ugrid2d`, `UgridDataset`, `ugrid.rasterize` | |
| Regridding between simulations | xugrid regridders (`CentroidLocatorRegridder`, `OverlapRegridder`) | Only when grids differ |
| Layers, depth average, z-coordinates (3D, v1, D54) | dfm_tools `reconstruct_zw_zcc`, `get_Dataset_atdepths` | Needed by the 3D quantities of §7.9a and the vertical selections |
| Faces crossed by a line (PRF, later) | dfm_tools `polyline_mapslice` | `LineSampling` (§7.9b) |
| D-WAQ substance file (`.sub`) | Native reader `model_input/substance.py` (WP R.7) | Decay rates for residence times (§7.9a) |
| Coastlines (optional) | dfm_tools `plot_coastlines` | |

### 6.2 General libraries

| Purpose | Choice | Alternatives considered |
|---------|--------|-------------------------|
| Arrays, tables | numpy, pandas | — |
| NetCDF I/O | netCDF4 (direct, fast slices), xarray (writing the cache, user access) | h5netcdf: possible later |
| Geometry | shapely ≥ 2 (vectorised `contains_xy`), geopandas + pyogrio | — |
| Rasters, VRT | rasterio (GDAL wheels for Windows/Linux), rioxarray optional | GDAL Python bindings: hard to install on Windows |
| `.mat` input | scipy.io (v5/v7) in v1; h5py for v7.3 later | mat73: fewer users |
| Configuration | pydantic v2, pyyaml (`safe_load`), JSON schema export | ruamel.yaml: only if comments must be preserved |
| CLI | typer (+ rich for tables and progress) | click, argparse |
| Plotting | matplotlib (Agg); `PolyCollection` directly (D29) | xugrid `.ugrid.plot` per figure: too slow for draw-once |
| Background tiles | contextily (optional extra `tiles`) with its persistent cache (D42) | dfm_tools `plot_background` (deprecated in favour of contextily); Matlab `earth_tiles` cache (replaced) |
| Movies | imageio + imageio-ffmpeg (optional extra `movies`) | — |
| Parallel | `concurrent.futures.ProcessPoolExecutor` (`spawn`) | dask, joblib (§3) |
| Logging | stdlib `logging` + `rich`; workers log through `QueueHandler` | loguru |
| Hashing | `hashlib.blake2b` of canonical JSON | — |

### 6.3 Development tools

| Purpose | Choice |
|---------|--------|
| Environment, lock | uv (`uv.lock`), Python 3.11–3.13 (dfm_tools ≥ 3.11) |
| Build | hatchling, `src/` layout |
| Lint/format | ruff (lint + format, isort rules) |
| Types | mypy (strict for `d3dplot`, lenient for tests) |
| Tests | pytest, pytest-cov, pytest-xdist, pytest-mpl (image baselines), hypothesis (geometry properties), pytest-benchmark |
| Hooks | pre-commit (ruff, mypy, end-of-file, trailing whitespace, check-yaml/toml) |
| Versioning | commitizen (conventional commits → semver + `CHANGELOG.md`) |
| Docs | MkDocs Material + mkdocstrings (as HYDROLIB-core) |
| CI | GitHub Actions: `{ubuntu-latest, windows-latest} × {3.11, 3.12, 3.13}` |

---

## 7. Architecture

### 7.1 Stages and layers

```
            ┌────────────────────────────────────────────────────────────────────┐
  user      │ Python script │ YAML + CLI │ agent skills (on top of CLI + schema)  │
            └──────────────┬─────────────────────────────────────────────────────┘
                           ▼
  config    │ pydantic models, defaults, JSON schema, resolved-config writer         │
                           ▼
  1 validate│ static → discovery → INSPECT → content checks → ValidationReport (§12)  │  seconds–minutes
            │   inspect = read-only scan of model output metadata; builds the        │
            │   metadata cache: sub-run 0 grid/merge plan and all-sub-run times,      │
            │   status, parsed small inputs (writes only inside the cache)            │
  2 prepare │ geometry (regions, segments, extents), land boundaries, measurements    │  once per input
  3 process │ (simulation × sub-run) tasks → one cache file per time step             │  parallel
  4 plot    │ plot groups → PNGs (draw once, save many)                               │  parallel
  5 movie   │ frames → mp4 (optional)                                                 │
                           ▼
  store     │ grid.nc, times.nc, merge_plan.nc, geometry/, measurements/, data/       │
  output    │ figures/, tables/, config/, logs/                                       │
```

Stages run in order. Within a stage, tasks run in parallel. Every task output carries a fingerprint, so finished work is skipped (resumable runs).

### 7.2 Package layout

```
src/d3dplot/
├─ __init__.py              public API: Project, Simulation, analyses, load_config, __version__
├─ cli.py                   typer app (§11)
├─ config/
│  ├─ base.py               ConfigModel, fixed-UTC-offset and duration types
│  ├─ project.py            ProjectConfig, SimulationConfig, OutputConfig, ExecutionConfig, LabelsConfig
│  ├─ analysis.py           AnalysisConfigBase, shared fields and processing policies
│  ├─ selections.py         Times, Vertical, Fractions
│  ├─ figure.py             FigureConfig (style, formats, hooks_mode, line limits), MapViewConfig (map settings including render)
│  ├─ measurements.py       MapMeasurementsConfig, PolygonFilters, ProfileMeasurementsConfig
│  └─ io.py                 load/save YAML/JSON, resolved config, JSON schema export, --set overrides
├─ model_input/
│  ├─ ini.py                INI reading for .mor/.sed (HYDROLIB-core Parser) + value-token parsing
│  ├─ mdu.py                MduInfo (typed adapter: times, output, files, morphology)
│  ├─ mor.py, sed.py        MorphologyInfo, SedimentInfo (fractions, diameters)
│  └─ dimr.py               find the MDU from dimr_config.xml
├─ simulation/
│  ├─ discover.py           folder → FmSimulation | SmtSimulation; MDU selection rules
│  ├─ subrun.py             SubRun (folder, MduInfo, partitions, output files)
│  ├─ partitions.py         partition file discovery; MergePlan (faces and edges) build/load/verify
│  ├─ map_reader.py         MapReader: read(raw variable, subrun, time_index) → global face/edge array (only used by the engine)
│  ├─ time_axis.py          TimeAxis (merged SMT axis, duplicate handling, selection, matching)
│  ├─ status.py             SimulationStatus detection (.dia tails, work folder, last time vs TStop)
│  └─ quality.py            corruption/consistency checks of output (time/morft/values)
├─ variables/
│  ├─ registry.py           VariableSpec registry: raw and derived specs (names, aliases, NetCDF candidates, inputs, dims, units, label key)
│  ├─ engine.py             QuantityEngine: dependency graph, read each raw input once, compute derived, per-task memory cache (§7.9a)
│  ├─ derived/              derived quantities: hydrodynamics.py (Froude, specific discharge, velocity vector),
│  │                        spatial.py (vorticity, …; uses grid geometry), sediment.py (mean grain size, transport magnitude)
│  └─ selection.py          fraction/layer/vertical reductions
├─ geometry/
│  ├─ river_km.py           RiverKmFile (fixed format), edges, cut lines, segment polygons (§4.5)
│  ├─ rivers/               providers: base.py, rijntakken.py, maas.py, generic.py + data/*.yaml
│  ├─ regions.py            region polygons, membership, concave hull
│  ├─ segments.py           cell → segment assignment + checks
│  ├─ extents.py            extents (explicit, along river km), visible-face subsets
│  └─ landboundary.py       .ldb reading (HYDROLIB-core) + cache
├─ measurements/
│  ├─ catalogue.py          CSV/YAML catalogue, bounding boxes (incl. VRT tiles)
│  ├─ raster.py             windowed reads, mosaic, resampling, differences
│  ├─ polygons.py           shapefile reading, filters (presets), id matching
│  ├─ profiles.py           river-km profile NetCDF (canonical format) read/write
│  ├─ mat_convert.py        Matlab .mat → profile NetCDF
│  └─ match.py              time/location matching
├─ analyses/
│  ├─ base.py               Analysis protocol and entry-point registry ("d3dplot.analyses"); plugin config models join validation/schema here (D59)
│  ├─ map2d/                config.py, process.py, plot.py
│  └─ river_km_statistics/  config.py, geometry.py, process.py, postprocess.py, plot.py
├─ comparisons.py           value/difference operators, regridding cache
├─ store/
│  ├─ layout.py             OutputLayout: all paths of a simulation's d3dplot/ folder
│  ├─ guard.py              write guard (§7.17)
│  ├─ atomic.py             atomic NetCDF/PNG/CSV writes
│  ├─ fingerprint.py        canonical JSON + blake2b; file attribute access
│  └─ cache.py              read/write grid, times, data files; open as xugrid
├─ plotting/
│  ├─ finalize.py           finalize_figure: style, language, hooks, metadata, save, close (§7.14a)
│  ├─ views/                MapView, MapDecorations, ExtentSet, MeasurementPanel, LineView (lines/stacked areas), SpaceTimeView (§7.14b)
│  ├─ templates.py          draw-once groups on top of the views
│  ├─ style.py              fonts, sizes, colour orders
│  ├─ map.py, profile.py, space_time.py, time_series.py   analysis-specific compositions of the views
│  ├─ decorations.py        land boundaries, river-km labels, tiles, colour bars
│  ├─ writers.py            writer registry (PNG; metadata in text chunks)
│  └─ movie.py
├─ labels/
│  ├─ builder.py            label(variable, language, kind, scale, datum, fraction)
│  └─ data/variable_to_key.csv, translations.csv, units.csv
├─ execute/
│  ├─ tasks.py              Task dataclasses (prepare/process/plot/movie), fingerprints
│  ├─ planner.py            config → task graph; skip finished tasks; sharding
│  ├─ executors.py          SerialExecutor, ProcessExecutor (+ SlurmExecutor stub)
│  └─ worker.py             worker initialiser (env vars, logging queue)
├─ validate/
│  ├─ report.py             ValidationIssue, ValidationReport (text/JSON)
│  └─ checks/               one module per group (§12)
├─ hooks.py                 hook loading ("module:function"), source hashing
└─ logging.py               logging setup, run summary
```

### 7.3 Core objects

| Object | Responsibility | Key attributes / methods |
|--------|----------------|--------------------------|
| `ProjectConfig` | The validated user input | `simulations`, `reference_simulation`, `analyses`, `output`, `execution`, `labels`, `crs`, `time_zone` |
| `Simulation` | One simulation folder (FM or SMT) | `label`, `kind`, `subruns: list[SubRun]`, `layout: OutputLayout`, `status`, `time_axis`, `merge_plan`, `grid` |
| `SubRun` | One FM run (an SMT sub-run, or the only run) | `index`, `folder`, `mdu: MduInfo`, `map_files: list[Path]` (partition order), `partitioned` |
| `MduInfo` | Typed view of the MDU (D22) | `refdate`, `tunit`, `tstart`, `tstop`, `tzone`, `output_dir`, `map_file`, `net_file`, `mor_file`, `sed_file`, `raw: dict` |
| `MergePlan` | How to assemble global face arrays from partitions | `n_faces`, per partition: `owned_local: int[]`, `global_pos: int[]` |
| `TimeAxis` | Merged output times of a simulation | rows: `(subrun, local_index, time_utc, morph_time_utc)`; `select(spec, axis)`, `match(times, tolerance)` |
| `VariableSpec` | How to read or derive a quantity | `name`, `aliases`, `netcdf_candidates`, `location`, `extra_dims`, `units`, `label_key`, `derive` |
| `OutputLayout` | All output paths of a simulation | `root/cache/…`, `figures/…`, `tables/…`, `config/…`, `logs/…` |
| `Task` | A unit of work | `kind`, `key`, `inputs`, `outputs`, `fingerprint`, `cost_estimate` |
| `ValidationIssue` | One finding | `code` (§12), `level`, `location`, `message`, `hint` |

### 7.4 Run flow

1. **Load configuration**: script objects or YAML → `ProjectConfig` (pydantic; unknown keys are errors).
2. **Validate** (§12), collecting all issues, in four phases:
   1. **static**: the configuration itself;
   2. **discovery**: folders, MDUs, sub-runs, output file lists (metadata only);
   3. **inspect**: read-only scan of model-output metadata. It builds the *metadata cache*: `grid.nc` and one `merge_plan.nc` from sub-run 0, `times.nc` with quality flags from every sub-run (§7.7), simulation status, and parsed small inputs (river-km files, `.ldb`, region polygons, measurement catalogues). Later-subrun topology is assumed equal and is not rescanned. This is the only part of validation that writes, and it writes only inside the cache (§7.17). Results are reused when their fingerprints match;
   4. **content**: variables present, times available within tolerance, corrupt outputs at requested times, river-km ranges, measurement coverage. These use the metadata cache.
   
   Any error stops the run, unless `--force-invalid` is used for debugging. **No value processing starts before a clean report.**
3. **Plan**: build the task graph; drop tasks whose outputs exist with matching fingerprints.
4. **Execute** the stages: prepare → process → plot → movie.
5. **Write provenance**: resolved configuration, run summary (counts, durations, skipped/failed tasks), status tables, logs. Plot commands save both `config/run_<timestamp>.yaml` and `config/latest.yaml` under the reference output root; configuration paths are resolved before saving so the file can be replayed from any working directory.

**Runtime-only checks** (they need values, so they cannot run before processing): V-OUT-031 (implausible values), and SMB statistics on empty segments. They are reported as warnings in the run summary and never silently ignored.

### 7.5 Simulation discovery and model input

**Folder → kind**:

| Condition | Kind |
|-----------|------|
| `smt.yml` exists and `output/<integer>/` folders exist | SMT |
| `dimr_config.xml` with an FM component | FM (the MDU from `inputFile` of the component whose `library` is `dflowfm`, relative to `workingDir`; other components such as RTC are ignored, §5.5) |
| exactly one `*.mdu` that is not a partition MDU (`*_\d{4}.mdu`) | FM |
| otherwise | error V-SIM-001 |

**SMT**:
* sub-runs are `output/<n>` sorted **numerically** (not alphabetically: `10` comes after `9`);
* the numbering must be contiguous (V-SIM-010);
* sub-run 0's MDU is chosen with the FM rule; its MDU, `.mor`, and `.sed`
  metadata is reused for later sub-runs with paths rebased to each folder.
  Status checks for template-based sub-runs do not apply per-sub-run MDU
  stop-time bounds.

Inside an SMT sub-run, relative paths in the MDU are resolved against the sub-run folder (e.g. `SedFile = ../../sed/…`).

**MDU adapter** (`MduInfo`): a thin, read-only view on the native MDU reader `model_input/mdu.py` (WP R.3; D22, D121). Referenced files are never read; file references are resolved relative to the MDU folder. Unknown and obsolete keywords are accepted and reported as `.dia` notes and `validate` info issues V-MDU-003 (D123); only structural errors fail (V-MDU-001), and the report names the section and keyword. The keyword list comes from the Deltares specification (`model_input/mdu_keywords.py`, WP R.4).

| Field | MDU source | Notes |
|-------|------------|-------|
| `refdate` | `[time] RefDate` | `yyyymmdd` (int) |
| `tunit` | `[time] Tunit` | `S`, `M`, `H`, `D` |
| `tstart`, `tstop` | `[time] StartDateTime`/`StopDateTime` when set (`yyyymmddHHMMSS`), otherwise `[time] TStart`/`TStop` | `tstart`/`tstop` are in `tunit` from `refdate`; the Rijn run uses `StartDateTime`/`StopDateTime` with `Tunit = M` (§5.5) |
| `tzone` | `[time] TZone` | hours |
| `output_dir` | `[output] OutputDir` | default `DFM_OUTPUT_<stem>` |
| `map_file` | `[output] MapFile` | default `<stem>_map.nc`; partitions `<stem>_<pppp>_map.nc` |
| `net_file` | `[geometry] NetFile` | |
| `mor_file`, `sed_file` | `[sediment] MorFile`, `SedFile` | then `.mor` → `MorFac`, `MorStt`; `.sed` → per fraction `Name`, `SedTyp`, `SedDia` or `SedMinDia`/`SedMaxDia`, **`RhoSol`** (D53) with the native INI reader; a min/max range yields `sqrt(SedMinDia*SedMaxDia)` |
| `gravity`, `water_density` | `[physics] Ag`, `RhoMean` | D53; defaults 9.81 and 1000 when absent |

**Output files**:
* partitioned: `<output_dir>/<stem>_<pppp>_map.nc` with consecutive `pppp`;
* otherwise: `<stem>_map.nc`.
* Discovery enumerates map files and checks partition numbering by default. When
  `check_map_headers: true`, it also opens each map header read-only. NetCDF3
  classic/64-bit-offset headers use SciPy's memory-mapped reader; other formats
  use netCDF4. A header that cannot be parsed reports V-OUT-002.

The partition count must be equal in all sub-runs (V-OUT-003).

### 7.5a Delft3D 4 (trim) input (D120)

* **Discovery and model input:** a folder with one `trim-<name>.def` (and `.dat`) and one `.mdf` is a D3D4 run (`simulation/d3d4.py`, `find_d3d4_runs`). `MduInfo.from_d3d4_mdf` reads the MDF (`model_input/mdf.py`) for the grid, time, morphology and output settings. Only `Tunit` seconds is supported.
* **Reader:** `simulation/nefis.py` reads NEFIS 5 groups (`map-const`, `map-series`, `map-sed-series`, `map-info-series`, `map-infsed-serie`) in pure Python. Data is Fortran column-major and float32 on disk. Strides are tested only for 2-D arrays.
* **Topology:** `write_topology` stores the grid as an FM-format NetCDF (`mesh2d_*` variables, 0-based indices) in the output cache, keyed by a digest and `_TOPOLOGY_ALGORITHM_VERSION`. Cells with `KCS ≠ 0` are faces. Older topology files stay in the cache. `inspection.py` writes it after the output-root guard. A missing topology gives V-OUT-002 with a hint to run `d3dplot inspect` first.
* **Variables:** `D3D4MapDataset` exposes `mesh2d_s1`, `mesh2d_ucx`, `mesh2d_ucy`, `mesh2d_mor_bl` and the derived `mesh2d_waterdepth` (water level minus bed), `mesh2d_ucmag` (speed) and `mesh2d_u1` (edge-normal). Frames are cached per time (size 16). The bed is `-DPS0` for static runs and `-DPS` per output for morphodynamic runs.
* **Velocity stencil:** the cell-centred velocities follow the Matlab `vs_meshgrid2dcorcen.m` / `vs_let_vector_cen.m` convention, checked against source only. The edge-normal convention is `n = (dy, -dx)/L` along the edge from its first to its second node, checked against the FM output sign.
* **Unsupported:** map1d (`Map1DProcessError`) and multi-run folders (V-SIM-013). trih/HIS output is read by the HIS analysis (D132, §8.4).
* **Open:** `MORFT` units are inferred from arithmetic. Morphodynamic values and the vorticity definition (a normal-flux divergence in `variables/compute.py`, shared with FM) are not validated against a reference.

### 7.6 Reading model output: merge plan (D21, D23)

**In plain words.** A partitioned D-Flow FM run writes one map file per processor (44 for `r209`). Each file holds its own piece of the grid plus a strip of neighbouring cells that belong to other files ("ghost cells"). To get one value per cell of the whole model, the pieces must be glued together: drop the ghost cells, then put every remaining cell at its place in the full grid.

dfm_tools does this gluing, but it rebuilds the whole grid every time a sub-run is opened: 75 s for one `r209` sub-run, 195 times. Yet the grid is the same in every sub-run and at every time; only the values change. So the tool does the expensive part **once per simulation** and stores the result. That stored result is the *merge plan*: for each map file, the list "local cell number → position in the full grid". Afterwards, getting the bed level of any sub-run and time means reading that variable from the 44 files and placing the values with the plan: about 1 s instead of 85 s. dfm_tools is still used to build the full grid once, and the result is checked against it.

The rest of this section specifies how the plan is built and used. The first
sub-run is the grid reference for the whole simulation; later sub-runs are
trusted to use the same local topology and are scanned only for time metadata.

**Partition identity** (checked for every partition file of sub-run 0 during inspect, V-OUT-022):
* the partition number `p` comes from the file name (`<stem>_<pppp>_map.nc`), and the set of numbers must be `0 … N−1` without gaps;
* the owned faces of file `p` are those with `mesh2d_flowelem_domain == p`. This assumes D-Flow FM's convention (0-based domain number equal to the file number), which holds for `r209` and the synthetic case. **It is checked, not assumed**: every file must own at least one face, and the domain values found across all files must be exactly `0 … N−1`;
* `mesh2d_flowelem_globalnr` (when present) must be ≥ 1 (1-based) on owned faces, unique across all owned faces of all partitions, and cover `1 … n_faces` exactly.

**Build a merge plan** (inspect phase) on sub-run 0, independently of its time quality.
1. Open the sub-run with `dfm_tools.open_partitioned_dataset(..., drop_variables=["time", "morft"], decode_times=False)` to get the merged `Ugrid2d` with ghost cells removed.
2. For every partition `p`: `owned_local = flatnonzero(domain == p)`.
3. Global position of each owned face in the merged grid:
   * **primary**: by `globalnr`, matched against the merged dataset's `globalnr`;
   * **degraded mode** (no `globalnr`): one-to-one matching of face centres with a KD-tree (tolerance 1 mm). Ambiguous or missing matches are an error, not a guess. This mode is logged as a warning.
4. Verify that every merged face is covered exactly once (V-OUT-020).
5. Write `cache/grid.nc` and `cache/merge_plan.nc` (§9.3).

**Edges** (WP 2.2, D67): map each partition's edge endpoints to the merged grid's nodes by coordinates within 1 mm, then match the endpoint pair to one merged edge. For partitioned output, an edge belongs to the lowest-numbered domain among its adjacent faces; this deterministically selects one copy, including at partition boundaries. A non-partitioned file owns every edge. Store the edge orientation relative to the merged UGRID edge direction, and verify every merged edge is covered exactly once. The edge topology is included in the sub-run 0 signature. Directed edge quantities can apply the stored orientation in the quantity engine.

**Topology assumption**: the merge-plan topology signature is measured for sub-run 0 and recorded once for the simulation. Later-subrun topology is not compared during inspect because all sub-runs use the simulation-wide plan; if a selected value cannot be read or scattered with the cached plan, the read reports an explicit V-OUT/V-VAR error.

**Reading** (`MapReader.read`):
* for each partition, open with netCDF4 (`mode="r"`) and read the variable by **named dimensions**: the `VariableSpec` declares the expected dimensions (e.g. `time`, `mesh2d_nFaces`, `nBedLayers`, `nSedTot`). The reader maps them to positions in the file's actual dimension order, slices `time = t` and `face = owned_local`, and transposes to the canonical order. Unexpected dimensions are an error (V-VAR-004);
* **missing values**: `_FillValue`/`missing_value` (masked arrays), NaN and ±Inf all become NaN before any reduction;
* values are scattered into a preallocated global array at `global_pos`;
* non-partitioned output is read directly (plan = identity);
* handles are opened per task and never shared between processes.
**Time and corruption checks** (`quality.py`):
* `time` and `morft` are read from **every partition** of every sub-run during inspect only when `check_corrupt_partitions: true`. Otherwise one partition per sub-run (partition 0) supplies the time (D126). These are small reads; for `r209` the full scan is about 8 600 file opens, a few minutes, cached in `times.nc`.
* The reference values are those of the majority of the partitions. A partition whose `time`/`morft` differ (beyond 1 s), or are not finite, or are outside `[TStart, TStop]`, is marked **corrupt for those map times** (V-OUT-030, warning).
* When a value is read for a time with a corrupt partition, the policy `on_corrupt_output` applies:
  * `mask` *(default; agreed)*: the faces owned by that partition are set to NaN. Each occurrence is written to the diagnostic file (D41) with sub-run, partition, map time and the number of masked faces. It is also counted in the run summary;
  * `error`: the task fails with a clear message;
  * `skip`: that time is dropped from the analysis (also written to the diagnostic file).
* Plausibility of values: `|v| > 1e30` or non-finite in a partition that is not marked → V-OUT-031 (warning during processing; the face values are masked).

### 7.7 SMT time axis

* Per sub-run, the map times are the reference values of §7.6 (majority of the partitions).
* **Merged axis**: all `(subrun, local_index)` outputs, ordered by hydrodynamic time.
* **Boundary duplicates** (same hydrodynamic time within 1 s, from consecutive sub-runs, i.e. a restart): keep the entry of sub-run *k* (the end of the run that produced the state) and drop the one of *k+1*. Their `morft` must also agree within 1 s; otherwise V-OUT-032 (error). A value check (bed level of the lowest-numbered partition that is healthy at both outputs) is on by default (`check_boundary_duplicates: true`, V-OUT-033, warning); values are aligned by `globalnr` when available, and finite values must agree exactly.
* `cache/times.nc`, per merged entry: `subrun`, `local_index`, `time`, `morph_time`, plus `corrupt_partition(time, partition)`. The `time` coordinate is CF numeric UTC seconds since the Unix epoch; `morph_time` uses the same units and calendar. Entries without a majority hydrodynamic time are not usable and are omitted. The cache records its fingerprint, schema, the simulation's source UTC offset, and `d3dplot_inspected_utc` (the epoch time at which the inspection started reading the output).
* The axis is trusted from the cache only when the simulation status is final (§7.11) and the cache was written after the last partition `.dia` write (D127). Otherwise the inspection rebuilds the cache.

### 7.8 Time handling (D24, D25)

**Representation**:
* **In memory**: time-zone-aware UTC (`pandas.Timestamp`, `tz="UTC"`; NumPy `datetime64[ns]` in UTC inside arrays).
* **On disk (cache, profile NetCDF)**: CF numeric time, `units = "seconds since 1970-01-01 00:00:00"` (UTC), `calendar = "proleptic_gregorian"`, float64. The original offset is kept in the attribute `source_utc_offset` (e.g. `"+01:00"`).
* **Time zones are fixed UTC offsets** (D-Flow FM `Tzone` and map units are offsets). Named zones with daylight saving are not supported in v1: configuration values must be offsets (`"+01:00"`), and validation rejects names (V-CFG-001).

**Model offset**: from the map time units, otherwise MDU `Tzone`, otherwise the configuration `time_zone`. A conflict is a warning (V-TIME-002). If inspection cannot resolve any model offset, it decodes the model axis using UTC and reports V-TIME-002 rather than failing inspection. Each simulation has its own offset. A figure of one simulation is shown in that simulation's offset. A figure comparing simulations is shown in the explicit project `time_zone` if one is set, otherwise in the reference simulation's offset; if no offset is known, UTC is used with a warning. The rule is one function, `figure_timezone` (`simulation/time_utils.py`), used by every analysis. Cached data stays in UTC.

**Morphological elapsed time**: when `morft` has a supported standalone unit such as `s` instead of a complete CF unit string, interpret it relative to the origin in that map's `time` units. A complete CF origin on `morft` takes precedence.

**User times** in the configuration: aware datetimes are used as given. Naive datetimes and dates are interpreted in the **reference simulation's** offset. YAML accepts ISO 8601 strings.

**Display** (titles, tables): in the offset of the simulation shown (reference simulation for multi-simulation figures), format `yyyy-mm-dd HH:MM`.

**File names** of cache data and figures: the **hydrodynamic** time in the simulation's offset, `%Y%m%dT%H%M%S`. It is unique per output; morphological time is not (F5). Both times are stored as attributes.

**Selecting times**, on `times.axis` (`hydrodynamic` | `morphological`):
* The nested `times` object has `at`, `axis` and `tolerance` fields (D57). `at` accepts `all` (`NaN`), `last` (positive `Inf`), a one-based integer index, an explicit list of times, `{indices: […]}` with one-based indices, or `{start, end, step}` (D69). The readable `all` and `last` forms are preferred in YAML; NaN/Inf aliases are accepted for Matlab-compatible input.
* In the WP 1.3 models, `at` defaults to `all`, `axis` to `hydrodynamic`, and `tolerance` is unset (`null`). With `tolerance: null`, an explicit request selects the nearest output without a distance limit (D66); a configured tolerance restricts candidates to that maximum distance.
* For each explicit time, select the nearest candidate on the configured axis. If a configured tolerance excludes every output, report V-TIME-010 and list the nearest available times. An empty usable axis also reports V-TIME-010.
* **Duplicates** (one rule for every case): candidates whose times on the selection axis differ by less than `duplicate_tolerance` from the nearest candidate form a duplicate group. Default: 60 s on the morphological axis, 1 s on the hydrodynamic axis. The 60 s default covers the spin-up drift observed in `r209` (11.5 s), while distinct morphological outputs are at least `MorFac × map interval` apart (days in practice). Within a group, the **last** output in hydrodynamic order is selected (agreed: the state after the spin-up of that sub-run). `duplicate_morphological_times: "first"` remains available for comparisons with other tools. Every resolved duplicate is written to the diagnostic file (D41): requested time, candidates with both times, and the chosen output. Boundary duplicates are already removed by §7.7, so this rule only sees distinct outputs.
* The selected outputs are listed in the run summary with both times, so the choice is visible.

**Matching between simulations** (`time_matching`): `reference` (default; every simulation uses the reference simulation's selected times, matched within `times.tolerance` with the same duplicate rule) or `own`.

**Measurements**:
* catalogue times carry offsets;
* naive times (catalogues, Matlab datenums) are interpreted in `measurements.time_zone`, otherwise in the reference simulation's offset (D18). The same measurements serve all simulations through UTC;
* Matlab datenum → datetime: `datetime.fromordinal(int(d)) − 366 days + (d mod 1) days`.
### 7.9 Variables

**Registry entries** (data in `variables/registry.py`, documented automatically):

| Field | Example (`bed_level`) |
|-------|-----------------------|
| `name` | `bed_level` |
| `aliases` | `bl`, `mesh2d_mor_bl`, `DPS`, `etab` |
| `netcdf_candidates` | `["mesh2d_mor_bl", "mesh2d_flowelem_bl"]` (first present wins; time-independent fallback is broadcast) |
| `location` | `face` |
| `extra_dims` | — (e.g. `mesh2d_lyrfrac`: `nBedLayers`, `nSedTot`) |
| `units` / `label_key` | `m` / `bed_elevation` (unit type `Lref`) |

**v1 variables** (needed by the two analyses and the acceptance cases):
* `bed_level`;
* `water_level` (`mesh2d_s1`), `water_depth` (`mesh2d_waterdepth`), `velocity_magnitude` (`mesh2d_ucmag`);
* `bed_shear_stress` (`mesh2d_taus`);
* `cell_area` (`mesh2d_flowelem_ba`);
* `layer_fraction` (`mesh2d_lyrfrac`, with `fractions` and `layer` selection);
* `mean_grain_size_arithmetic` / `_geometric` (derived from `lyrfrac` and the `.sed` diameters).

Raw NetCDF names are always accepted. Names outside the static registry are passed through as direct raw fields when present in the selected simulation; a missing unregistered name is V-VAR-001. The quantity engine will add contextual dimension and location metadata when `MapReader` is implemented.

The registry resolves canonical names, Matlab aliases, and registered NetCDF candidate names case-insensitively; it preserves each candidate's exact spelling for model-file reads. An unknown name raises V-VAR-001 with up to three canonical-name suggestions when matches are available. WP 1.10 supplies registry metadata only and does not open model output; quantity computation and dependency execution are delivered in WP 2.2a/b.

**Selection order** for a variable: fraction(s) → bed layer / vertical selection → reduction (sum of fractions, depth average). This yields one value per face per time.

Explicit `vertical.layers` values are positive, one-based layer numbers, matching
Matlab: layer 1 selects the top bed layer. The quantity engine converts these to
zero-based NetCDF array indices when slicing `nBedLayers`; internal array offsets
are not exposed in project configuration (D86).

### 7.9a Quantity engine: central reading and derived quantities (D50)

Several plotted quantities are not stored in the map file but computed from one or more stored variables, e.g. the Froude number, the vorticity, the specific discharge or the mean grain size. Matlab does this in one central function, `gdm_read_data_map_simdef.m` (a `switch` over `Fr`, `vorticity`, `qsp`, `dm`, `Ltot`, `stot`, …), used by all tags. The Python tool keeps that idea, as **one engine used by every analysis**:

* **No analysis reads model output directly.** M2D, SMB and every future analysis ask the `QuantityEngine` (`variables/engine.py`) for `(quantity, selection)` pairs at a sub-run and time. Only the engine calls `MapReader` (§7.6).
* **Registry of quantities.** A `VariableSpec` (§7.9) is either
  * `raw`: read from `netcdf_candidates`; or
  * `derived`: `inputs` (other quantity names, raw or derived), `requires` (grid geometry, `.sed` fractions, `.mor` settings, constants), `compute(inputs, context) → array`, `location`, units and label key, and a `version` that enters the fingerprint.
  WP 1.10 establishes the metadata catalog for v1 quantities; the compute callbacks and executable dependency graph are added with the engine in WP 2.2a/b.
* **Executable dependencies.** `inputs` are required together; `input_alternatives` lists ordered, mutually exclusive input sets, and the first complete set is used. `optional_inputs` are read when present and otherwise left for the compute callback to resolve from context. Shields uses `bed_shear_stress` when available, otherwise `velocity_magnitude` plus `chezy`; `water_level_rate` uses `mesh2d_s0` when available and otherwise the preceding map output. Dependency errors include the selected quantity chain and sub-run.
* **Dependency resolution.** For a request, the engine builds the dependency graph, detects cycles at registration time, and **reads every raw input once** per (sub-run, time), even if several requested quantities or several analyses need it. The arrays live in a per-task memory cache that is cleared after each time.
* **Where selections apply.** Each derived spec declares `selection: inputs` (default: vertical/fraction selection is applied to the inputs before computing, e.g. Froude from depth-averaged velocity and depth) or `selection: output`. Scalar grain-size descriptors (`dm`, `dg`, `d10`, `d50`, `d90`) use the full sediment-fraction distribution and expose layer selection only; fraction selection and `sum_fractions` apply to component-valued quantities, not these mixture scalars.
* **Grid information** needed by spatial operators (face–edge connectivity, edge lengths and orientation signs, face areas, neighbours) is computed once per merge plan in the inspect phase and stored in `cache/grid.nc` (§9.3). Spatial operators work on **global** arrays, which the merge plan provides, so they are correct across partition boundaries.
* **Reader lifetime.** A process task holds one `MapReader` session for its sub-run/time block. The session opens each partition map once, reads raw variables under the NetCDF read lock, and closes all handles at task completion; the quantity engine's per-time cache is cleared between times.
* **Map1D context and cache identity.** Map1D uses the same model-derived `QuantityContext` for derived quantities; its per-time cache identity includes the MDU and referenced `.sed` inputs so changed physical constants or fraction densities rebuild cached values.
* **Request identity.** Requests retain the spelling used by the caller as well as the canonical spec and selection, so aliases with parameters (`d10`, `d50`, `d90`) compute distinct percentiles while sharing the same dependency graph.
* **Sediment-density default.** Shields calculations use `RhoSol` from each `.sed` fraction. The default for an omitted `RhoSol` has not been verified from an authoritative D-Flow FM source; until then no generic density such as 2650 kg/m³ is assumed, and a Shields request reports the missing value.
* **Validation.** Requested quantities are resolved during validation: a missing input reports V-VAR-002 with the dependency chain (e.g. `vorticity → mesh2d_u1 missing in sub-runs 3–5`).
* **Extensible.** Projects can register their own derived quantities through the entry point `d3dplot.quantities` (same mechanism as analyses and hooks), with tests.

**Catalogue of quantities** (all derived quantities of Matlab `D3D_plot`, which M2D and SMB share through `gdm_read_data_map_simdef.m`, its line-profile variant `gdm_read_data_map_ls_simdef.m` and `gdm_read_data_map.m`; definitions taken from the Matlab code). **Physical constants are read from the model of each simulation, not hard-coded** (D53): gravity `g` from MDU `[physics] Ag` (HYDROLIB-core `physics.ag`), water density `ρ` from MDU `[physics] Rhomean` (`physics.rhomean`), sediment density `ρ_s,i` **per fraction** from the `.sed` file (`RhoSol` of each `[Sediment]` block). When a keyword is absent, the D-Flow FM default applies (HYDROLIB-core defaults: `Ag = 9.81`, `Rhomean = 1000`). The values used are written to the `.dia` file. Matlab hard-codes `g = 9.81`, `ρ = 1000`, `ρ_s = 2650`; both real runs have `Ag = 9.813` (§5), so Matlab comparisons of g-dependent quantities use a relative tolerance of 1e-3. Each entry gets a unit test with hand-computed values and, where the synthetic case allows it, an analytic test. Notation: `‖u‖` velocity magnitude, `h` water depth, `F_i` volume fraction of sediment fraction `i`, `D_i` its diameter.

*Raw quantities with aliases* (registry entries of kind `raw`; Matlab short names from `D3D_var_num2str.m`):

| Canonical | Matlab | FM NetCDF |
|-----------|--------|-----------|
| `water_depth` | `h`, `wd`, `waterdepth` | `mesh2d_waterdepth` |
| `velocity_magnitude` | `umag` | `mesh2d_ucmaga` in 3D, otherwise `mesh2d_ucmag` (2D depth-averaged magnitude; the historical fallback also accepts it when layered) |
| `velocity_magnitude_layered` | `umag_layer` | `mesh2d_ucmag` per `nLayers` (3D; WP 2.2b) |
| `water_level` | `wl` | `mesh2d_s1` |
| `bed_level` | `bl`, `DPS`, `etab` | `mesh2d_mor_bl` (morphological runs), otherwise `mesh2d_flowelem_bl`; 1D maps use `mesh1d_mor_bl` before the static `mesh1d_flowelem_bl` (v7.64) |
| `layer_thickness` | `thlyr`, `La` (NetCDF layer index 0 = active layer; YAML layer 1) | `mesh2d_thlyr` |
| `layer_fraction` | `Fak`, `lyrfrac`, `Fs` | `mesh2d_lyrfrac` (selection `fractions`, `layer`, `sum_fractions`) |
| `chezy` | `czs` | `mesh2d_czs` |
| `bed_shear_stress` | `taub` | `mesh2d_taus` |
| `mean_grain_size_geometric_output` | `mesh2d_dg` | `mesh2d_dg` (as written by D-Flow FM; differs from the derived `dg` below) |
| `cell_area` | `ba` | `mesh2d_flowelem_ba` |

*Derived quantities* (registry entries of kind `derived`):

| Canonical | Matlab (file) | Inputs | Definition | Phase |
|-----------|---------------|--------|------------|-------|
| `froude_number` | `Fr`, `fr` (`gdm_read_data_map_Fr`) | `velocity_magnitude`, `water_depth` | `‖u‖ / sqrt(g·h)`; NaN where `h < dry_depth_m` (default 0.01 m; Matlab has no threshold) | v1 |
| `specific_discharge` | `qsp` (`gdm_read_data_map_q`) | `velocity_magnitude`, `water_depth` | `‖u‖·h` (m²/s) | v1 |
| `energy_head` | `E` (`gdm_read_data_map_E`) | `water_level`, `velocity_magnitude` | `η + ‖u‖²/(2g)` (m) | v1 |
| `shields_number_times_diameter` | `ShieldsD` (`gdm_read_data_map_ShieldsD`) | `bed_shear_stress`; if absent `velocity_magnitude`, `chezy`; `g`, `ρ`, `ρ_s,i` | `θ_i·D_i = τ_b / (g·ρ·R_i)` (m), `R_i = (ρ_s,i − ρ)/ρ`; without `τ_b`: `τ_b = ρ·(g/C²)·‖u‖²`. Matlab's formula has no diameter, hence the name. One value per fraction (component dimension) when `RhoSol` differs between fractions, one value otherwise. Requires a `.sed` file | v1 |
| `velocity_direction` | `udir` (`gdm_read_data_map_udir`) | `mesh2d_ucx`, `mesh2d_ucy` | `mod(degrees(atan2(u_x, u_y)), 360)`: degrees clockwise from geographic north, in `[0, 360)` (D68) | v1 |
| `velocity_vector` | `uv` | `mesh2d_ucx`, `mesh2d_ucy` | two components; M2D arrows | v1 |
| `velocity_magnitude_layer_mean` | `umag` with `layer` (`gdm_read_data_map_umag`) | `velocity_magnitude_layered` | arithmetic mean over the selected layers (Matlab behaviour; not thickness-weighted). Needs 3D layers (§7.9) | v2 (3D) |
| `water_level_rate` | `dzetadt` (`gdm_read_data_map_dzetadt`) | `mesh2d_s1`, optional `mesh2d_s0` | `(s1 − s0)/Δt`, with `Δt` between map outputs (m/s). If `mesh2d_s0` is absent, use the preceding map output's `mesh2d_s1`; the first output is NaN. The source choice is written to the `.dia` (D71) | v1 |
| `vorticity` | `vorticity` (`gdm_read_data_map_vorticity`, `D3D_vorticity_from_u1`) | `mesh2d_u1` (edges), grid geometry | `ω_f = Σ_{e∈f} s_{f,e}·u1_e·L_e / A_f` (s⁻¹, positive counter-clockwise) | v1 |
| `streamfunction`, `transport_streamfunction` | same names (`gdm_read_data_map_streamfunction`, `D3D_compute_streamfunction`) | `mesh2d_u1` (× `mesh2d_hu` for transport; NaN → 0), grid Laplacian | edge fluxes `u_e·L_e` assembled into `b` (`b_L −=`, `b_R +=`), gauge `b_1 = 0`, `ψ = L⁻¹ b` (sparse solve, scipy; the factorised Laplacian is cached per merge plan) | v1 |
| `total_sediment_thickness` | `Ltot` (`gdm_read_data_map_Ltot`) | `layer_thickness` | `Σ_k thlyr_k` (m) | v1 |
| `morphological_active_area` | `ba_mor` (`gdm_read_data_map_ba_mor`) | `cell_area`, `total_sediment_thickness` | `A_f` where `L_tot ≥ active_sediment_thickness_threshold_m` (default `0.001 m`), otherwise `0`; `Ltot_thres` is configurable per analysis (D70) | v1 |
| `sediment_transport_magnitude` | `stot` (`gdm_read_data_map_stot`) | `mesh2d_sxtot`, `mesh2d_sytot` | `sqrt(sx² + sy²)` per fraction (component dimension) | v1 |
| `sediment_transport_magnitude_sum` | `stot_sum` (`gdm_read_data_map_stot_sum`) | `sediment_transport_magnitude` | `Σ_i` over fractions | v1 |
| `bed_load_transport_magnitude` | `sb` (profile reader) | `mesh2d_sbcx`, `mesh2d_sbcy` | `sqrt(sbx² + sby²)` | v1 |
| `mean_grain_size_arithmetic` | `dm` (`gdm_read_data_map_mean_grain_size`) | `layer_fraction`, `.sed` diameters | `d_m = Σ_i F_i·D_i` (m) | v1 |
| `mean_grain_size_geometric` | `dg` (same file) | `layer_fraction`, `.sed` diameters | `d_g = d_0·2^{Σ_i F_i·log2(D_i/d_0)}`, `d_0 = 10⁻³ m` | v1 |
| `grain_size_percentile` | `d10`, `d50`, `d90` (profile reader `gdm_read_data_map_ls_grainsize`) | `layer_fraction`, `.sed` diameters | Matlab-compatible cumulative fraction interpolation, linear in diameter; pad with `D_1/2` and `2·D_n`; return NaN when fractions do not sum to `1 ± 0.001` (D68) | v1 |
| `velocity_parallel`, `velocity_perpendicular` | `vpara`, `vperp` (profile reader) | `velocity_vector`, a section polyline | projection on the section direction / its normal, on the faces crossed by the section (dfm_tools `polyline_mapslice`) | later (PRF, D55) |
| `discharge` | `Q` (profile reader `gdm_read_data_map_ls_Q`) | `velocity_perpendicular`, `water_depth` along a section polyline | `Σ u_⊥·h·Δs` over the crossed faces (m³/s) | later (PRF, D55) |
| `chloride_mass` | `clm2` (`gdm_read_data_map_sal_mass`) | `sal`, `mesh2d_flowelem_zw` | `Σ_k (Cl_k/1000)·Δz_k`, `Cl = sal2cl(sal)` (port of the small Matlab `sal2cl`, formula and reference documented) | v1 (3D) |
| `residence_time_max` / `_depth_average` / `_surface` | `T_max`, `T_da`, `T_surf` (`gdm_read_data_map_T_max`) | `mesh2d_cTR<i>`, `mesh2d_dTR<i>`, `zw`, decay rate `RcDecTR<i>` from the substance file (`.sub`, read with HYDROLIB-core `hydrolib.core.dflowfm.substance.models.SubstanceModel`; positive in the file, a decay in the formula) | `T = ln(C_d/C_c)/r`, with Matlab's clipping rules; depth average, surface layer, or max over layers. Requires a `.sub` file (V-VAR-002 otherwise) | v1 (3D) |
| `morphodynamic_celerity` | `*cel_morpho*` (`gdm_read_data_map_cel_morpho`, `call_ECT`) | `velocity_magnitude`, `water_depth`, `chezy`, active layer, fractions, transport parameters | eigenvalues of the morphodynamic system (ECT) | later (D54: ECT, 27 Matlab files, is not ported or coupled for now) |

*Selections that work like derived quantities* (applied by the engine to any 3D input, §7.9): `vertical: {depth_average: {z_range}}` = `Σ v_k Δz_k / Σ Δz_k` with `Δz` from `mesh2d_flowelem_zw`, layers outside `z_range` masked (Matlab `depth_average`, `depth_average_limits`); `vertical: {elevation: z}` = linear interpolation of the profile at elevation `z` using `mesh2d_flowelem_zc` (Matlab `elevation`). v1 (D54); `zw`/`zc` are read when written, otherwise reconstructed with dfm_tools `reconstruct_zw_zcc`.

"v1" quantities are implemented in WP 2.2a (2D) and WP 2.2b (3D); `morphodynamic_celerity` (D54) and the section quantities (D55) are added later through the same registry.

**Section quantities** (`velocity_parallel`, `velocity_perpendicular`, `discharge`) only exist along a line. They are registered with `location: line` and come with PRF (D55, §7.9b). In v1 requesting them is a validation error (V-VAR-006).

**Edge-located inputs** (e.g. `mesh2d_u1`): the merge plan (§7.6) also has an **edge part**. Owned edges per partition are those whose owning face (first of `mesh2d_edge_faces`) is owned by the partition. Their global positions are matched by edge mid-point coordinates against the merged grid (KD-tree, 1 mm, one-to-one, error on ambiguity). Coverage is checked as for faces (V-OUT-020).

**Two levels of "derived"** (not to be confused):
* **face-level** derived quantities: computed by the engine from model output, before any analysis (this section);
* **analysis-level** post-processing: computed by an analysis from its own processed results, e.g. SMB `bed_slope_streamwise` from segment means, or values × width (§8.2).

**Sharing between analyses.** The process stage runs **one `ProcessTask` per (simulation × sub-run) for all analyses together** (D27, revised). The planner collects the requests of all analyses for that sub-run, the engine reads each raw input once, and each analysis then reduces the arrays in memory (M2D writes face values, SMB computes segment statistics). The `bed_level` needed by both M2D and SMB is therefore read once.

### 7.9b Sampling: extension point for reading along a line (PRF, D55)

Matlab `D3D_plot` has the plot type **PRF**: quantities read along a line (a `.pli` polyline or a river-km track), plotted against the distance along the line, per time or as a space-time plot, including 3D vertical sections. PRF is **not in v1**, but the v1 architecture is built so that it can be added as an ordinary analysis:

* **Engine requests carry a sampling.** Every request is `(quantity, selection, sampling)` at a (sub-run, time). `Sampling` is a small protocol: `kind`, `fingerprint()`, `prepare(grid, merge_plan) → SamplingPlan` (built once per merge plan in a `GeometryTask` and cached under `cache/geometry/`, like the SMB region membership), and `apply(global_array, plan) → array`. v1 implements only `GridSampling` (all faces; edges for edge-located inputs), the default, so M2D and SMB never mention it.
* **PRF adds `LineSampling(polyline_xy, topology)`** (implemented in phase 1, D114): the faces crossed by the line, in distance order, with the crossing segment lengths and directions, from xugrid `intersect_edges` as in dfm_tools `polyline_mapslice`. The polyline comes from a `.pli` read with d3dplot's own reader (D121), and the topology from the inspection grid file (D117). The crossing indices are computed once per polyline and topology, persisted in `cache/geometry/line_crossings_<fingerprint>.nc`, and registered with the engine (`QuantityEngine.register_sampling_plan`) so that every time and variable of the task reuses them. Values are still read through the merge plan for the whole grid and then sampled, so reading stays centralised (§7.9a) and the raw-read-once rule still holds when M2D, SMB and PRF run in the same task.
* **Registry.** `VariableSpec.location` is `face`, `edge` or `line`. `line` quantities (section quantities of §7.9a) receive the `SamplingPlan` (segment directions, lengths) in their `compute` context. The validator rejects a `line` quantity without a `LineSampling` (V-VAR-006).
* **Store.** PRF writes its own files per (analysis, simulation, time) with a `distance` coordinate (and `layer`/`z` for vertical sections), next to the M2D and SMB files (§9.5); fingerprints include the sampling fingerprint, so reprocessing and skipping work as in v1.
* **Plotting.** PRF profiles use `LineView` (x = distance or river km) and `SpaceTimeView`; vertical sections need a new `SectionView` (§7.14b). Measurements along a line reuse the profile measurements of SMB (§7.15). Finalisation and hooks are the common ones (§7.14a).
* **Configuration.** A future `profile` analysis takes `lines` (paths to `.pli` files or river-km tracks) and the usual options (`variables`, `times`, `comparisons`, `distance_limits`, `hooks`, …); no v1 option needs to change.

**v1 test of the extension point** (WP 2.2b): a test registers a dummy sampling (a fixed list of faces) and a dummy `line` quantity, and checks that the engine applies it and that the fingerprint changes with the sampling. This keeps the protocol honest without implementing PRF.

### 7.10 Cache store and reprocessing

**Output root of a simulation** (precise rule):
1. `simulations[k].output_dir`, if set → `<output_dir>/d3dplot/`;
2. else, if `output.root` is set → `<output.root>/d3dplot/`;
3. else → `<simulation folder>/d3dplot/`.

Two simulations may never resolve to the same root (V-CFG-003). Because `output.root` is used directly, multi-simulation projects must assign a distinct `simulations[k].output_dir` to each simulation or omit `output.root`. Files that combine simulations, and project-level files (logs, resolved configuration, run summary, measurement cache), live under the **reference simulation's** root.

**Layout** of one root (D10):

```
d3dplot/
├─ .d3dplot-output                marker (tool version, created); required before writing or cleaning
├─ cache/
│  ├─ grid.nc                     merged UGRID mesh + face area + CRS
│  ├─ merge_plan.nc               §9.3
│  ├─ times.nc                    merged time axis + corrupt-partition flags (§7.7)
│  ├─ simulation_status.json      §7.11
│  ├─ inputs/                     parsed copies of inputs: river_km_<hash>.nc, ldb_<hash>.nc
│  ├─ geometry/                   region_<name>.nc, segments_<region>_<set>.nc, extent_<hash>.nc
│  ├─ measurements/               (reference simulation only) catalogue_<hash>.csv, profiles/, map2d/
│  └─ data/
│     ├─ map2d/<variable>/<selection>/<yyyymmddTHHMMSS.ffffff>.nc
│     └─ river_km_statistics/<region>/<km set>/<variable>/<yyyymmddTHHMMSS.ffffff>.nc
├─ figures/<series>/<analysis>/<comparison>/…/<variable>/<file>.png
│                                 <subject> = <simulation label> for single-simulation figures,
│                                 <simulation>_vs_<reference> for simulation differences (written under the reference simulation's tree),
│                                 all_simulations for grouped figures
├─ tables/                        simulation_status.csv, river_km_statistics/*.csv
├─ config/                        run_<timestamp>.yaml (resolved), latest.yaml
└─ logs/                          d3dplot_<timestamp>.dia (diagnostic file, D41), d3dplot_<timestamp>.log (debug)
```

* `<selection>` is a short readable label (`all`, `layer-top`, `fraction-3`, `depth-average`). The full selection is in the file attributes.
* Data files contain only values (`face` or `segment × statistic`); `store.open()` re-attaches the grid.
* Encoding: **float32** (D26), zlib level 4, CF attributes, `_FillValue` NaN. Optional `output.dtype: float64`. Values are computed in float64 and rounded only when written; coordinates, areas and times stay float64.

**Fingerprint** (global attribute `d3dplot_fingerprint`, plus a readable attribute `d3dplot_parameters` with the canonical JSON).

Fingerprints are **recursive**: an artefact's fingerprint includes the fingerprints of everything it was computed from.

```
fingerprint(artefact) = blake2b(canonical_json({
  "kind": artefact kind, "schema": cache schema version, "tool": d3dplot minor version,
  "algorithm": analysis/algorithm version,              # bumped when results change
  "parameters": all result-affecting parameters,        # variable spec (resolved), selection, region, km set,
                                                        # policies (on_corrupt_output, duplicate rule), dtype; NOT styling
  "inputs": [fingerprint of each input],                # files and upstream artefacts, see below
  "time": hydrodynamic time (data files only)
}))
```

Input fingerprints:

| Input | Identity used |
|-------|---------------|
| Model output files (large) | per file `(normalised path, size, mtime_ns)` of every partition of the sub-run, plus the MDU/`.mor`/`.sed` **content** hashes. Content hashing of map files is optional (`cache.hash_model_output: false`); with `true`, the first and last 1 MB plus the size are hashed |
| Small inputs (river-km, `.ldb`, shapefiles + sidecar files, catalogues, `.mat`, label CSVs) | content hash (blake2b of the bytes) |
| Upstream artefacts (grid, merge plan, times, geometry, measurement windows) | their own fingerprint |
| Hooks (figures only) | module name + source hash |

`date_created` attributes are not used: they are often missing or stale (`r209`).

**Reprocess policy** `reprocess` (per analysis; CLI `--reprocess`):

| Value | Behaviour |
|-------|-----------|
| `if_changed` *(default)* | Reuse a file if its fingerprint matches; otherwise rebuild it |
| `never` | Reuse any existing file; warn on a mismatch (Matlab behaviour) |
| `always` | Rebuild |

`replot` (`if_changed | never | always`) does the same for figures, using a fingerprint over the inputs and all styling, stored in the PNG text chunks.

The planner reads fingerprints of existing files once per folder at start-up (one attribute per file).

**Atomic writes**: write `*.tmp` in the same folder, then `os.replace`. There is no global index file, so parallel workers never write the same file.

### 7.11 Simulation status

* **Detection**, per sub-run (FM: the only one):
  1. no map files → `not_started`;
  2. read the **last 4 KB** of every partition `.dia`, or of the main `.dia` when not partitioned. If all contain `Computation finished` → `finished`;
  3. a controlled-exit message → `interrupted`;
  4. last map time < `TStop` and all map/`.dia` files unchanged for `status.stale_after` (default 1 h) → `stopped`;
  5. otherwise → `running`.
* For numeric `TStop`, compare the map time coordinate and `TStop` as elapsed seconds after converting their respective units. The map's CF origin may differ from MDU `RefDate` (V-MDU-002), so do not compare decoded absolute instants in this case. Date/time `TStop` values are compared as UTC instants.
* `inspect_simulation_status(path)` returns the status alongside the discovery report. A valid MDU with missing map output has status `not_started` while the report still contains V-OUT-001; invalid or unselectable model input has no status.
* **SMT**: `output/work` exists → `running`; otherwise the status of the last sub-run (and a check that all sub-runs are finished).
* SMT status checks with at least eight sub-runs use the bounded I/O thread pool from discovery; NetCDF4 reads share its access lock.
* **Storage**:
  * `cache/simulation_status.json` (machine-readable) is trusted on later runs only when final;
  * `tables/simulation_status.csv` (human-readable) is regenerated every run. Columns: `label, path, kind, state, n_subruns, n_partitions, last_output_time, last_morph_time, morfac, corrupt_outputs, checked_at, dflowfm_version`.
  * `corrupt_outputs` is `null` until output-quality inspection has populated the per-sub-run counts.
  
  The project summary goes to the reference simulation's `tables/`.
* **Use**: validation warnings, cache trust, reporting.

### 7.12 Comparisons

Applied in the plot stage, from cached values:

| Comparison | Formula | Measurements shown |
|------------|---------|--------------------|
| `value` | `v_s(t)` | measurement(t) |
| `difference_time` | `v_s(t) − v_s(t₀)` | measurement(t) − measurement(t₀) |
| `difference_simulation` | `v_s(t) − v_ref(t)` | none |
| `difference_simulation_time` | `[v_s(t) − v_s(t₀)] − [v_ref(t) − v_ref(t₀)]` | none |
| `difference_simulation_relative` | `100·(v_s − v_ref)/v_ref` | none |

* `t₀` is the first selected time.
* Differences between simulations on different grids: `v_s` is regridded to the reference grid (xugrid `CentroidLocatorRegridder`). The regridder is built once per grid pair and cached in `cache/geometry/regrid_<hash>.nc`.
* For SMB, segments are identical across simulations, so no regridding is needed.

### 7.13 Execution and parallelism

**Task kinds and granularity** (D27):

| Stage | Task | Unit | Writes |
|-------|------|------|--------|
| inspect | `GridTask` | simulation (per merge plan) | `grid.nc`, `merge_plan.nc` |
| inspect | `TimeAxisTask` | simulation (per sub-run, in parallel) | `times.nc` (+ quality flags, signatures) |
| inspect | `StatusTask` | simulation | status json/csv |
| inspect | `InputTask` | each river-km file, `.ldb`, region, catalogue, `.mat` | `cache/inputs/*`, `cache/measurements/profiles/*`, `catalogue_<hash>.csv` |
| prepare | `GeometryTask` | simulation × region × km set; simulation × extent | `cache/geometry/*` |
| prepare | `MeasurementWindowTask` | catalogue × extent × plot time (× difference) | `cache/measurements/map2d/*` |
| process | `ProcessTask` | simulation × sub-run × **block of times**, for **all analyses** together (D27): the quantity engine (§7.9a) reads each raw input once, each analysis reduces in memory | one data file per (analysis, quantity, selection, time) |
| plot | `PlotGroupTask` | subject (simulation, or simulation vs reference, or all) × variable × comparison × block of times (map2d); view × comparison × variable × region group (SMB) | PNGs |
| movie | `MovieTask` | subject × variable × comparison × extent × colour-limit set | guarded MP4 |

Every task key contains the subject (and the reference label for simulation differences), so no two tasks write the same file.

**Parallelism for plain FM and SMT simulations.** The unit of work is a block of output times of one sub-run, so both kinds parallelise the same way:

| Simulation | Sub-runs | Process tasks | Example |
|------------|----------|---------------|---------|
| SMT (`r209`) | 195 | per sub-run; usually one block per sub-run (3 map times each), so parallel **over sub-runs** | 4 requested times → 4 tasks (the 4 sub-runs that contain them); all times → 195 tasks |
| Plain FM, partitioned or not | 1 | the requested times are split into **blocks**, so parallel **over time blocks** | a 1-year run with 365 daily map outputs, all requested, 8 workers → about 32 blocks of ~12 times |
| Several simulations | any | tasks of all simulations are mixed in one queue | 3 plain FM runs × 32 blocks → 96 tasks |

* **Block size**: `block_size = clamp(ceil(n_times / (workers × 4)), 1, max_block_times)`. The factor 4 gives enough tasks for load balancing. `max_block_times` (default 50) limits memory. A sub-run never shares a task with another sub-run. Configurable: `execution.process_block_times`.
* **Cost of a task**: open the map files of its sub-run (for `r209`, 44 files ≈ 1 s, §5.3) and read the requested times with the merge plan (≈ 1 s per variable and time). The merge plan itself is built once per simulation in the inspect phase, never per task. Opening the files once per block instead of once per sub-run costs about 1 s per extra block, which is negligible against the read time of a block.
* **Very large single times** (hundreds of millions of faces, beyond v1): a block could be split further by partition. Not needed for the expected models; the task interface allows it later.
* **Inspect phase**: topology and merge-plan construction read sub-run 0 only; reading `time`/`morft` from the remaining sub-runs is parallel per (sub-run × partition-file group), so a plain FM run with 44 partitions still has one grid scan and one time scan.
* **Plot stage**: independent of the model kind; parallel over plot groups.

**Discovery validation** is the I/O-bound exception to the default process executor: for at least eight sub-runs it uses a `ThreadPoolExecutor` with up to 64 workers, one task per sub-run; smaller simulations are serial. There is no nested parallelism. netCDF4 access is protected by a lock because its native reader is not thread-safe.

**Executors**:

| Executor | Notes |
|----------|-------|
| `serial` | Debugging, deterministic tests |
| `processes` *(default)* | `ProcessPoolExecutor(mp_context=spawn)`. Workers = physical cores − 1, capped by available memory / estimated task memory. Tasks are handed out one at a time (dynamic balancing), largest first |
| `slurm` *(stub in v1)* | Writes a guarded, single-node array-job template; submission later. `tasks_per_node` sets `--cpus-per-task`; the template uses `D3DPLOT_CONFIG` and zero-based SLURM array variables. Defaults: `nodes=1`, `tasks_per_node=4`, `partition=4vcpu`, `time_limit=12:00:00`, `job_name=<stage>` |

**Worker initialisation** (`worker.py`):
* `MPLBACKEND=Agg`;
* `OMP_NUM_THREADS=1` and `OPENBLAS_NUM_THREADS=1` (no nested parallelism, D31);
* `HDF5_USE_FILE_LOCKING=FALSE` (reading NetCDF4 files on network drives; read-only access);
* logging through a `QueueHandler` to the main process;
* the task callable and its read-only worker context are sent once to each spawned worker during initialisation; individual task submissions then contain only the `ProcessTask`.

**Sharding**: `--shard i/N` executes only the tasks whose **stable digest** satisfies `int.from_bytes(blake2b(task.key.encode()).digest()[:8], "big") % N == i`. Python's `hash()` is randomised per process and must not be used. Task keys are canonical strings (e.g. `process|r001|subrun=3`), frozen by tests. This is the building block for SLURM arrays.

**Failure handling**: a failing task is logged with its traceback and does not stop other tasks. The run summary lists failures, and the exit code is non-zero if any task failed. A re-run retries only failed or missing outputs.

**Windows**: a script that starts a run must have `if __name__ == "__main__":`. The CLI handles this itself.

### 7.14 Plotting

**Figure templates** (draw once, save many; D29):
* **Map template** (per simulation × variable × comparison × extent):
  * built once with a `PolyCollection` of only the faces visible in the extent (indices from `cache/geometry/extent_<hash>.nc`);
  * static decorations: land boundaries, river-km labels, tiles, fixed weirs;
  * colour bar and labels;
  * the measurement panel if configured.
* **Loop**: for each time, `collection.set_array(values[visible])` and update the title; for each colour-limit set, `collection.set_clim(...)` → save. `variable_limits_mode: {days_since: date}` overrides each set with `[0, max(elapsed_UTC_days, 0)]` for that frame (D72).
* **Line template** (SMB profiles, time series): axes, structures/hooks and measurement artists are created once; only line data change.
* **Render modes** (`map.render`, shared by map2d and river-km diagnostic maps):
  * `polygons`;
  * `raster`: values rasterised on the figure's pixel grid with xugrid, then `imshow`;
  * `auto` *(default)*: raster when faces per screen pixel exceed 1.
* **Robustness**:
  * only data, limits and titles change inside a group;
  * figures are closed at the end of every group;
  * after a hook error the failed image is skipped and the next image uses a fresh figure; a movie group is omitted if any frame failed;
  * `--fresh-figures` rebuilds every image, and a test asserts pixel-identical output.
* **Writers**: a registry by format. v1 has PNG only (`figure.formats: ["png"]`). Metadata goes into PNG text chunks: `d3dplot_version`, `config_hash`, `figure_fingerprint`, `task_key`, the resolved provenance path, and the replot selector (analysis index, simulation, variable, comparison, time, extent, and colour-limit set).
* **Figure file names**: only the time (`<yyyymmddTHHMMSS.ffffff>` or `all_times`) and the extent index, for example `20210101T000000.000000_e1.png` (map2d: extent index `e<k>`). River-km and map1d put each limit set in an `l<n>/` folder, only when there are several (D129). The fraction is always written, so names and cache files share one shape (`format_hydrodynamic_timestamp`). Map2d colour limits are a folder, `c1/`, below the `<variable>/<subject>/<comparison>` folders (D113, D129). The variable, subject, comparison and plot type are folders, so the file sits inside them (§7.10). Short, to stay under the path-length limit (§7.18).
* **Measurement artists may change between times**: different raster grids or tiles, polygon sets, or source types. Each measurement artist has a **compatibility key**: type, grid transform and shape (rasters), or the hash of the polygon ids (polygons). Within a group, the artist is updated in place only when the key of the next time equals the current one; otherwise it is removed and rebuilt. Tests alternate grids and polygon sets.

### 7.14a Common figure finalisation (D46)

Every figure of every analysis, present and future, ends in **one function**, `plotting.finalize.finalize_figure(fig, context, style, hooks, writer)`. Analyses never save or close figures themselves. Matlab repeats this in each figure function (`apply_adhoc_functions(in_p)` in 20 functions, then `fig_print_close`).

Steps, in this order:
1. **Style**: font family and sizes (`figure.font_size`, `figure.font_family`; tick, label, title and legend sizes derived from it), figure size (`figure.size_cm`), line widths. Applied to all axes, colour bars and legends of the figure.
2. **Language**: axis labels, colour-bar labels, titles and legend entries come from the label builder (§7.20) in `language`.
3. **Hooks** (Matlab `function_handles`): every hook in `hooks` is called as `hook(fig, context)` (§7.21). Hooks may add or change artists. They run after the tool has drawn everything and **after** the style step, so a hook's changes are not overwritten, and before saving.
4. **Metadata**: tool version, configuration hash, figure fingerprint (including the hook source hashes) and task key, written by the writer.
5. **Save** through the writer registry (§7.14): each format in `figure.formats` (PNG in v1), resolution `figure.dpi`; atomic write; overwrite policy `replot`.
6. **Close or keep**: in a draw-once group, the figure is kept for the next image and only the data change (§7.14); the finalisation then re-applies only steps 3–5. Otherwise it is closed.
7. **Diagnostic file**: one `** INFO` line per saved figure group (count, folder); hook errors include the hook name and traceback, with the failure count in the plot-stage summary.

Draw-once and hooks: a hook can change anything, so after hooks the figure is no longer a clean template. Policy `hooks_mode`:
* `rebuild` *(default)*: when hooks are configured, rebuild the figure for every image. Hooks may mutate arbitrary Matplotlib state, so this is the only mode that guarantees isolation. When no hooks are configured, retain draw-once template reuse.
* `per_image`: explicit performance opt-in; snapshot and restore added artists and common text/axes properties after each image. Arbitrary mutations may not be restored.

A test runs a hook that adds a line and changes the title and checks that every saved image contains exactly one such line.

### 7.14b Reusable plot building blocks (D47)

Analyses compose figures from shared blocks. New analyses (HIS, PRF, …) use the same blocks.

| Block | Draws | Used by |
|-------|-------|---------|
| `MapView` | face values of a grid (`PolyCollection`, or raster mode), colour map and limits, colour bar | M2D; SMB `segment_map`/`segment_membership`; future GRD, HFM |
| `MapDecorations` | land boundaries (`.ldb`), river-km labels, background tiles, fixed weirs, polygons (regions, cut lines) | every `MapView` |
| `ExtentSet` | the list of plot windows: full model, explicit `extents`, and **windows along a river-km file** (`extents_along_river_km: {file, window_x_m, window_y_m}`, one window per point) | every `MapView` |
| `MeasurementPanel` | second map panel with measurements (§7.15) | M2D (later others) |
| `LineView` | lines with styles per simulation/time/region, or **stacked areas** for multi-component data; measurements as lines/markers; distance-limits sets | SMB views; future HIS, PRF |
| `SpaceTimeView` | km × time colour plot | SMB `space_time`; future map1d, PRF |
| `finalize_figure` | §7.14a | all |

**River-km files in maps are independent of each other**: the windows (`extents_along_river_km.file`, Matlab `fpath_rkm_plot_along`), the labels (`river_km_labels.file`, Matlab `fpath_rkm_disp`) and the SMB segment definition (`river_km.file`, Matlab `fpath_rkm`) can be three different files, all in the fixed format (§9.1). In the Maas case they are `rkm_3km_lr.csv`, `rkm_1km_lr.csv` and `rkm.csv`.

The map settings form one configuration block, `MapViewConfig` (§10.1), used as `map:` in `map2d` and in `river_km_statistics` (for its diagnostic maps). The same extents, labels and land boundaries therefore produce the same windows in both analyses, and the visible-face subsets (`extent_<hash>.nc`) are computed once and shared.

### 7.15 Measurements

**Kinds**:

| Kind | Used by | Accepted input | Canonical form |
|------|---------|----------------|----------------|
| `raster` | map2d | `.tif`, `.vrt`, NetCDF CF raster `([time,] y, x)` | DataArray + validity mask |
| `polygons` | map2d | `.shp`, `.gpkg` with value field | GeoDataFrame (geometry, value, id) |
| `river_km_profiles` | SMB | **NetCDF** (recommended), `.mat` (converted) | Dataset `(statistic, time, river_km)` (§9.4) |
| `time_series` *(HIS phase B, D132)* | HIS | CSV (`time` with UTC offset, `value`) per station, listed in a catalogue (`station, variable, file, factor`); NetCDF later | — |

**Map measurements**:
* **Catalogue**: the CSV `time, file, factor` (existing format) or YAML. Paths can be absolute or relative to the catalogue, with Windows↔Linux path mapping (§7.18). One catalogue per variable.
* **Inspect** (metadata only): parse the catalogue, then read the bounding box and CRS of every file and VRT tile → `catalogue_<hash>.csv`.
* **Prepare**: per (extent × plot time × value/difference): filter entries (`|Δt| ≤ time_tolerance`, bounding box ∩ extent ± `spatial_margin_m`), select the nearest eligible timestamp (earlier on a tie, D134), read windows from its entries, × factor, align misaligned tiles to the first selected tile's grid with nearest neighbour (D17), then mosaic (`mosaic: first` default, `last`, `mean`). Then:
  * compute differences with *t₀* (rasters: *t₀* resampled to the *t* grid; polygons: match by `id_field`, then geometry, then order with a count check);
  * write fingerprinted results atomically to `cache/measurements/map2d/<catalogue>/<extent>/<time>[_diff].nc|.gpkg`. Fingerprints include the catalogue and selected source identities, extent, time, factors, filters, mosaic policy, and target grid.
* **Polygon filters**: configurable rules, with preset `rws_vakken`:
  * value `MEAN`;
  * coverage `COUNT / area ≥ 0.99` (area field candidates `A`, `oppervlak_`);
  * location field candidates `locatie`, `Locatie`, accepted codes −3…3 (`L`→−, `R`→+);
  * id field `code_uniek`.
  
  Field names are case-insensitive.
* **Plot**:
  * layout `side_by_side` (model | measurements, same colormap, limits and colour bar), with the measurement title showing the mean measurement time;
  * `variable_limits_from_measurements` takes automatic limits from the measurement range (D16);
  * no measurements in simulation differences.

**SMB measurements**:
* per region (and per region difference) a profile file. `.mat` input is converted in the prepare stage to `cache/measurements/profiles/<region>_<hash>.nc` (§9.4) and only the NetCDF is used afterwards;
* `d3dplot measurements convert` makes permanent copies and never overwrites;
* matching:
  * profile views: nearest time within `measurements_time_tolerance` (30 days);
  * time series: nearest km within `measurements_km_tolerance` (1 km);
  * statistic equivalences: `mean_area_weighted → [mean_area_weighted, mean]`; `mean → [mean, mean_area_weighted]`.

### 7.16 Land boundaries and other overlays

* **Land boundaries**: **`.ldb` only** (D20); Tekal blocks, also `.pli`/`.pol` as polylines.
  * read with HYDROLIB-core `PolyFile` in the prepare stage;
  * cached as `cache/inputs/ldb_<hash>.nc` (NaN-separated x, y arrays), keyed by the content hash of the `.ldb`;
  * clipped per extent when drawn.
* **River-km labels**: from a river-km file (fixed format). Points within the extent get a label with their km.
* **Extents along river km**: one extent per point of a river-km file, of size `2·window_x_m × 2·window_y_m` centred on the point (Matlab `rkm_tol_x/y`).
  * Extent generation and labels share one fixed-format reader, but retain independent file paths as required by D47.
* **Background tiles** (D42): contextily, an optional extra. dfm_tools deprecated its own `plot_background` in favour of contextily.
  * Default provider: satellite imagery (`Esri.WorldImagery`); configurable (`background_tiles: {provider: …}`). The provider's attribution text is not drawn on the figure.
  * Tiles are fetched once per extent in the prepare stage, in the model CRS (configured `crs`, since the map files have EPSG 0).
  * Caching: `contextily.set_cache_dir(tiles_cache_dir)` gives a persistent on-disk cache. This replaces Matlab's `earth_tiles` folder (Matlab `plotMapTiles`: `<cache>/<server>/<z>/<x>/<y>.png`). Default: a per-user cache folder. It can point to a shared folder so several users and offline machines reuse downloaded tiles; the write guard allows this one configured folder.
  * Without network and without cached tiles: a warning (V-ENV-002) and the figure is drawn without a background. The provider and attribution are resolved once per map group; tiles are drawn behind the model values.
* **Fixed weirs** (later): HYDROLIB-core `PolyFile` on `.pliz`.

### 7.17 Inputs are read-only (D14)

1. **Single write path**: every write goes through `store.atomic` with the **write guard**. It refuses any target outside an output root that contains `.d3dplot-output`. The marker is created only in a new or empty folder. Cache, data, and configuration outputs use atomic replacement; the streaming `.dia` and `.log` files are deliberate exceptions because diagnostic progress and worker records must remain visible after a crash. They open exclusively through `guarded_text_stream` in `store.atomic` and use the same guard. Contextily's library-managed tile cache is the only additional exception: its default or explicitly configured folder is allow-listed on the output guard, and contextily is never given any other write location.
2. Model input files are never modified. Generated output goes to the `d3dplot/` folder of the simulation by default, or to the configured `simulations[*].output_dir` or `output.root` (D124). Parsed copies of inputs live in `cache/inputs/`.
3. Inputs are opened read-only: netCDF4 `mode="r"`, rasterio `"r"`, `open(…, "rb")`.
4. `clean` only deletes inside marked roots and only files it recognises (a fingerprint attribute or a known name). It never follows links out of the root.
5. Converters never overwrite, and refuse targets that are inputs of the configuration.
6. `output.forbidden_roots`: validation fails if any output root is inside one of them.
7. Tests:
   * guard unit tests;
   * a full run with a before/after snapshot (size, mtime, hash) of every input file;
   * acceptance tests on the P-drive use `output.root` in a temporary folder.

### 7.18 Paths and platforms

* **Path mappings** (`paths.mappings`, default `{"p:\\": "/p/"}`, as Matlab `linuxify`): applied to paths read from configuration and catalogues when running on the other operating system. Matching is case-insensitive on Windows. On Linux the real case is resolved with HYDROLIB-core `resolve_casing` when needed. On Windows, drive-qualified paths retain their drive letter if canonicalization would replace it with a UNC path (D88).
* **Path length (Windows)**: validation computes the longest planned output path and warns above 240 characters (V-OUT-040). The hint is to use `output.root` or enable long paths. Output names are kept short (§7.14).
* **Line endings**: the tool writes `\n`, and text inputs are read in universal-newline mode.
* **Process start**: always `spawn`.

### 7.19 Logging, provenance and replotting

* **Logging**: console (rich, level INFO) + file `logs/d3dplot_<timestamp>.log` (DEBUG, for developers); worker records arrive through a queue. Every task logs its start, key, duration and outcome. Long-running stages and input/cache reads announce their start before work begins.
* **Diagnostic file** (D41): `logs/d3dplot_<timestamp>.dia`, written by the main process for **every** command that does work (`validate`, `inspect`, `process`, `plot`, `run`, `replot`, `clean`). It is plain UTF-8 text in the style of D-Flow FM `.dia` files: one message per line, prefixed `** INFO   :`, `** WARNING:` or `** ERROR  :`. It is meant for users: everything that was done and every choice made, in order:
  1. header: tool version, command line, start time, host, user, configuration file and its hash, resolved-configuration path;
  2. inputs: each simulation (kind, sub-runs, partitions, status), each input file (path, content hash);
  3. validation: all issues (code, location, message, hint);
  4. **choices**: per analysis and simulation, the requested times → selected outputs (sub-run, hydrodynamic and morphological time), including every resolved duplicate (D25) and every time matched between simulations;
  5. **data quality**: every corrupt partition found (V-OUT-030) and every masking or skipping applied at read time (D23), with the number of faces; implausible values (V-OUT-031);
  6. work: per stage, tasks run / reused from cache / failed, with durations. Files written are counted per folder; individual paths go to the `.log`;
  7. footer: end time, total duration, outcome, and `** INFO   : d3dplot finished` as the last line (or `** ERROR  : d3dplot stopped` with the reason).
  
  The file is written to the reference simulation's root, and a copy goes to every other simulation root involved, so each simulation's `d3dplot/` folder documents the work done on it. Messages are flushed line by line, so the file is useful even after a crash. The tool's own `.dia` files live in `d3dplot/logs/`, never in model output folders, so they cannot be confused with D-Flow FM's `.dia` files by the status detection (§7.11).
  * **Implementation status:** `validate` and `inspect` write guarded `.dia` copies with configuration provenance, validation findings, discovery/inspection outcomes, and cache state. The processing helper records discovery, inspection, selection, and processing phase starts. Worker task and river-km/polygon input progress goes to `.log`; plot stages and profile-measurement reads go to `.dia` and `.log`. `plot` and `replot` report the resolved configuration, figure writes/reuse, and errors; `plot` writes the resolved `run_<timestamp>.yaml` and `latest.yaml` files. `replot` loads the marked-root provenance referenced by the PNG, then uses the normal cache-only map2d plot path while restricting writes to that single figure. `run_process_stage` connects task outcomes to diagnostics and the guarded atomic run-summary CSV writer. The CLI `run` command and model-value worker integration remain outstanding.
* **Provenance**:
  * `config/run_<timestamp>.yaml` and `config/latest.yaml`: the resolved configuration, with all defaults and the tool version;
  * the run summary at the end of the log and in `tables/run_<timestamp>.csv`;
  * fingerprints in every cache file;
  * metadata in every PNG.
* **Replot**:
  * `d3dplot plot <path to latest.yaml or a d3dplot/ folder>` plus `--set key=value` overrides;
  * `d3dplot replot <figure.png>` regenerates one map2d figure from its metadata; missing or invalid provenance is V-PLOT-005;
  * Python: `Project.from_yaml(...)`, `project.plot(...)`, `project.results(...)`.

### 7.20 Labels (as `labels4all`)

* Files in `labels/data/`:
  * `variable_to_key.csv` (`variable,key`);
  * `translations.csv` (`key,en,nl,es,unit_type`), including templates such as `template.difference` = `difference in {quantity}` / `verschil in {quantity}` / `diferencia de {quantity}`;
  * `units.csv` (`unit_type,scale,symbol`).
  
  They are seeded from the Matlab `labels4all_variable_to_key.csv` and `labels4all_translation_keys.csv` (`oet_matlab/applications/vtools/figure/`).
* API: `label(variable, language, kind, scale=1, datum="+NAP", fraction=None) → Label(text, quantity, unit)`.
* Rules:
  * UTF-8;
  * all keys in all three languages (unit test);
  * unknown variables fall back to the NetCDF `long_name`/`units` with a warning;
  * users can add `labels.extra_dictionaries`.

### 7.21 Hooks (Matlab `function_handles`)

* Available for **every figure of every analysis** (present and future), because they run in the common finalisation (§7.14a).
* Configuration, at three levels, combined in this order: project (`hooks`, all figures), analysis (`analyses[i].hooks`), and view (`analyses[i].view_hooks: {<view>: {hooks: […], hooks_replace: false}}`, Matlab `p_single_function_handles`). `hooks_replace: true` at a lower level replaces the hooks above it instead of extending them; a view-level replacement affects only that view. `view_hooks` may only name views the analysis produces (`map2d` has none, so it takes project and analysis hooks only).
* A hook entry is either a string, or `{hook: "…", options: {…}}`. The string is `"package.module:function"` (an importable module, e.g. installed in the environment) or `"path/to/script.py:function"` (a plain Python file, so the user needs no packaging or PyPI rebuild). Relative file paths are resolved against the working directory; absolute paths are recommended. Options are bound as keyword arguments (`functools.partial`), so a hook receives `hook(fig, context, **options)`. Both forms work from YAML and in worker processes. Python scripts may also pass callables; they must be importable (module-level functions) for the process executor. A hook file is executed again only when its modification time changes.
* Signature `hook(fig, context)`. `context` (a read-only dataclass) holds what Matlab passed in `in_p`: analysis, view, comparison, variable, simulation(s), time(s) (UTC and display), extent, axes handles by role (`context.axes["model"]`, `["measurements"]`, `["colorbar"]`), the plotted data, labels, language, river-km provider and the output path.
* A failing hook: the figure is not saved, the error (with hook name and traceback) goes to the diagnostic file and plot-stage summary; other figures continue. Its figure is discarded, and the next image gets a fresh template even when `hooks_mode: per_image`. If it belongs to a movie, that movie group is omitted rather than encoded with a missing frame.
* The hook names and source hashes are part of the figure fingerprint.
* Generic hooks shipped with the tool in `d3dplot/hooks.py`: `d3dplot.hooks:legend_horizontal` (move each axes legend below the axes), `d3dplot.hooks:add_polylines` (draw a polyline file on the `model` axes with `path`, `color`, `linewidth`, `linestyle` options; it keeps the view limits).
* Project-specific hooks (e.g. `add_structures_rkm`) live in the user's own package.

### 7.22 Performance targets (acceptance case 1, Windows laptop, P-drive)

| Step | Target |
|------|--------|
| Validation | < 2 min (dominated by reading 195 MDUs and partition metadata) |
| Prepare (grid, merge plan, times of 195 × 44 partitions, geometry, measurements) | < 15 min, once |
| Process M2D + SMB, 4 times × 1 variable | < 5 min with 8 workers |
| Plot (M2D: about 30 extents × 2 comparisons × 4 times; SMB: as in the script) | < 10 min with 8 workers |
| Re-plot after a styling change | only affected figures |

Local read-only r209 validation completed in **99.283 s**: 195 sub-runs, 8,580 map files, no issues, using the discovery thread pool (D61).

On 2026-10-28, inspecting partition metadata for eight read-only r209 sub-runs
took 59.704 s serially and 42.830 s with the bounded sub-run thread pool (D85),
a 28.3% reduction with matching metadata and warning results. This sample is
not an end-to-end validation or acceptance result; network-backed discovery
and full r209 validation still miss the targets or remain unmeasured.

## 8. Specification of the v1 analyses

### 8.1 `map2d` (Matlab M2D)

**Configuration** (main fields; full names in Appendix A):
* `variables`, `times: {at, axis, tolerance}`, `vertical`, `fractions`;
* `comparisons` (§7.12);
* `figure` (fonts, size, dpi, hooks via finalisation §7.14a) and `map` (the shared map view §7.14b: `variable_limits`, `extents`, `extents_along_river_km`, `river_km_labels`, `land_boundaries`, `background_tiles`, `aspect`, `colormap`, `render`);
* `measurements`, `movie`, `export`, `hooks`.

`variables` accepts canonical names, Matlab aliases, and registered raw NetCDF names through the §7.9 registry.

**Prepare**:
* extents → visible-face subsets (`extent_<hash>.nc`);
* land boundaries → cache;
* measurements → windows per (extent, time) (§7.15);
* tiles per extent (optional).

**Process** (inside the shared `ProcessTask` per simulation × sub-run, §7.13): for each requested time in that sub-run, the quantity engine (§7.9a) returns the global face array of each requested quantity and selection (raw or derived, e.g. `froude_number`, `vorticity`). M2D writes them to `cache/data/map2d/<requested-variable>/<selection>/<time>.nc`.
* Variables: `values(face)`.
* Attributes: fingerprint, hydrodynamic and morphological time (ISO, with offset), sub-run, variable, units, selection.

**Plot** (`PlotGroupTask` per subject × variable × comparison × extent × block of times):
* Read the fingerprinted map2d data files only; model output is not reopened.
* Build an `ExtentSet` from the full model, explicit windows, and optional windows from `extents_along_river_km` (fixed CSV format §9.1). Cache each visible-face subset as `cache/geometry/extent_<hash>.nc`, fingerprinted from the grid and bounds. An extent with no faces is reported and skipped.
* Build a shared `MapView` template once per group from the inspected UGRID mesh and visible faces. `map.render: polygons` uses a matplotlib `PolyCollection`; `raster` uses xugrid rasterisation at the figure's pixel resolution; `auto` selects raster when visible faces exceed screen pixels.
* For every time: apply the comparison (§7.12), update the map values and title, and for every colour-limit set update limits and save. `variable_limits_mode: {days_since: date}` uses `[0, max(elapsed_UTC_days, 0)]` per frame (D72); `figure.display_scale` scales both values and limits. Cross-simulation differences use the reference grid; regridders are constructed once per grid pair.
* Run every image through `plotting.finalize.finalize_figure` and the guarded PNG writer. The group reuses the template when no hooks are configured; with hooks, `figure.hooks_mode: rebuild` creates a fresh view for every image by default, while the explicit `per_image` mode snapshots common mutations.

Images = times × extents × colour-limit sets. Differences between simulations are stored under the reference simulation's figures.

**Movies**: after all PNG frames of a (simulation, variable, comparison, extent, colour-limit set) exist, write one guarded MP4 beside the figures. Frames remain in selected hydrodynamic-time order; `movie.total_duration_s` sets the total length and each frame gets an equal share, or `movie.duration_s` sets the duration of each frame (the two are mutually exclusive). A guarded adjacent `.mp4.json` stores the fingerprint of the ordered PNG fingerprints and the per-frame duration, so unchanged movies are reused. MP4 encoding uses the optional `movies` extra and reports V-ENV-001 if its encoder is unavailable; invalid frames or encoding failures report V-PLOT-004.

**Edge cases**:
* A variable missing in some sub-runs → error V-VAR-002, listing the sub-runs.
* A requested time with a corrupt partition → `on_corrupt_output` (§7.6).
* An extent with no faces → warning, and the extent is skipped.
* A selected quantity retaining a non-singleton extra dimension → error V-VAR-005; map2d cache files contain one value per face.

### 8.2 `river_km_statistics` (Matlab SMB)

**Configuration**:
* `variables`, `times`;
* `regions[]`: name, polygon, optional `measurements`, optional `concave_hull`;
* `region_groups`, `region_differences`;
* `river_km`: `file`, `sets` (`name → [km]`), `track`, `branches`, `half_width_m`; `allow_invalid_segments` defaults to `false` and controls the V-SMB-010/V-SMB-013 override;
* `statistics`, `views`, `comparisons`, `time_series_locations_km`;
* optional `fraction_grouping: {variables, limits_m, labels}` to sum per-fraction statistics into sediment classes;
* `multiply_by_width`, `time_averages`, `diagnostics: [segment_map, segment_membership]`, `display: auto | lines | stacked_area` (per variable);
* `map`: the shared map-view settings for the diagnostic maps (§7.14b), including `extents_along_river_km` and `river_km_labels`;
* `figure` (`distance_limits`, `variable_limits`, fonts), measurement tolerances, `hooks`.

`variables` accepts canonical names, Matlab aliases, and registered raw NetCDF names through the §7.9 registry.

`river_km.branches` is either one explicit branch broadcast to every requested centre, or one branch per centre. For multiple named sets, the list must be broadcastable or match each set; Rijntakken branch transitions are inferred from `track` and take precedence. Generic files with multiple branch tags require an explicit branch assignment.

**Inspect/prepare**: parse the river-km file into the guarded `cache/inputs/river_km_<hash>.nc`; detect the river provider from the tags (§4.5); read the region polygons, retaining their CRS and rejecting missing source CRS (V-SMB-002).

**Prepare** (per simulation × region × km set; WP 4.2 supplies the calculation core and WP 4.3 writes it to guarded caches):
1. Build edges, cut lines and segment polygons (§4.5). Transform region polygons to the model CRS when available and run the geometry checks.
2. Compute boundary-inclusive region membership and deterministic face-to-segment assignment (shared cut lines → lower index) in `cache/geometry/river_km_statistics/<region>/<set>.nc` (§9.6). Check coverage and overlaps and retain the results for diagnostics; WP 4.4 renders requested figures through the shared `MapView` (D75).

**Process** (inside the shared `ProcessTask` per simulation × sub-run, §7.13): for each time, variable, region and km set, the quantity engine (§7.9a) returns the global face values (raw or derived, e.g. `froude_number`); SMB keeps the faces with a segment index ≥ 0 and finite values. Compute **all** statistics per segment, vectorised with `numpy` `bincount`-style reductions on the segment index. Write `cache/data/river_km_statistics/<region>/<set>/<variable>/<selection>/<time>.nc`, holding `values(segment, statistic[, component])` with coordinates `km_centre`, `km_edge_start/end`, `segment_length_m`, and (when requested) `segment_width_m`.

**Multi-dimensional variables** (Matlab `var_idx` with several indices, e.g. `Fak` or `stot` per sediment fraction): when the selection keeps one extra dimension (`fractions: [1, 2, …]` or `"all"`, without `sum_fractions`), the statistics are computed **per component**, and the data file has the extra dimension `component` (with the fraction names from the `.sed` file as labels). At most one extra dimension is kept; more is a validation error (V-VAR-005). The NaN/Inf exclusion is applied per component. This intentionally follows the v1 contract rather than Matlab's shared vector mask, which excludes a face when any component is invalid; scalar outputs remain directly comparable with the Matlab reference.

**Sediment classes** (`fraction_grouping`, shared with future component-grouping analyses): for each configured variable, first compute every segment statistic independently per selected fraction, then sum those statistic values into classes. This matches Matlab SMB's post-statistic `gdm_group_idx` behavior. `limits_m` are strictly increasing positive grain diameters; with custom limits, the first class is `< limit[0]`, interior classes are lower-inclusive and upper-exclusive except the final interior class (upper-inclusive), and the last class is `> limits[-1]` (one limit produces `< limit` and `>= limit`). Classes containing no selected fractions are omitted, as in Matlab. Group labels replace fraction names in the cache and plot legend; grouping settings form part of the cache selection identity. Missing or invalid fraction diameters fail with V-SMB-015.

**Post-process** (plot stage, from the cache). WP 4.3 implements and tests the numerical kernels; WP 4.4 wires them into plot views. The cache keeps raw spatial statistics and optional width; matching Matlab post-processing applies width to `mean` and `mean_area_weighted`, not to counts or every statistic. Definitions follow Matlab: `gdm_create_mat_SMB_postprocess.m`, `pp_sb_tim_ave_01.m`, `gdm_compute_cumulative.m`.

| Quantity | Definition | Edge rules |
|----------|------------|-----------|
| `bed_slope_streamwise` | `S_i = (v_{i+1} − v_{i−1}) / ((c_{i+1} − c_{i−1})·1000)` with `v` = segment `mean` and `c` the km centres | `S_1 = S_n = NaN`; NaN if a neighbour is NaN. Works for irregular km spacing |
| `multiply_by_width: flow` | `v_i · W_i`, with `W_i = Σ_{faces in segment} A / (Δs_i·1000)` (width from the face area `mesh2d_flowelem_ba`) | Faces with NaN/≤ 0 area are excluded from `W` |
| `multiply_by_width: morphological` | the same with the morphological active area: face area where total sediment thickness is at least `active_sediment_thickness_threshold_m` (default `0.001 m`; Matlab `ba_mor`) | needs the sediment thickness variable; error V-VAR-002 if absent |
| Region difference | `v_a,i − v_b,i` per segment and statistic (same km set required) | NaN if either is NaN |
| Time average over times `t_1…t_n` (n ≥ 2) | weights `w = diff(cen2cor(t))` (in seconds); `mean = Σ v_k w_k / Σ w_k`; `std = sqrt(Σ w_k (v_k − mean)² / Σ w_k)`; `max`, `min`; `dominant = (Σ w_k v_k^{5/3} / Σ w_k)^{3/5}` | Applied to each statistic series separately; a NaN at any time gives NaN (as Matlab: `sum` without `omitnan`); n < 2 → error. Resolve configured times through `TimeAxis` and merge them as supplementary process selections (D79) |
| `cumulative` (view) | `C(t_1) = 0`, `C(t_j) = Σ_{k<j} v(t_k)·(t_{k+1} − t_k)` in value·s (left block sum) | NaN propagates |
| `difference_simulation_relative` | `100·(v_s − v_ref)/v_ref` | NaN where `v_ref = 0` |
| `mean_area_weighted` | `Σ v A / Σ A` over valid faces with `A > 0` | NaN if `Σ A = 0` |

Each definition gets a small numeric unit test with hand-computed values.

**Plot**: views × comparisons × groupings.

| View | x-axis | y-axis | Notes |
|------|--------|--------|-------|
| `profile` | km | value | one figure per time; measurements at the matched time |
| `profile_all_times` | km | value | one line per time |
| `space_time` | km | time | colour = value |
| `time_series` | time | value | at `time_series_locations_km` (nearest segment centre) |
| `cumulative` | km | cumulative value | |

* Groupings: `per_simulation`, `all_simulations`, and region groups (several regions in one figure).
* `distance_limits` and `variable_limits` rows: one figure per row; line templates are reused.
* **Line or area** (`display`, per variable): `lines` (one line per simulation/time/region), `stacked_area` (components stacked, as Matlab `do_area`, e.g. fractions of a sediment transport or composition) or `auto` *(default)*: `stacked_area` when the variable has a `component` dimension, otherwise `lines`. In `stacked_area` mode each figure shows one simulation and one time (or one km for `time_series`), the components in a fixed colour order with a legend of fraction names. Differences in time or between simulations are drawn per component as lines, because stacking differences is misleading. Measurements are drawn as lines on top. This is built on the shared line view (§7.14b).

**Diagnostic maps** (`diagnostics`, Matlab `do_plot_inpolygon` and `do_plot_inpoly`), drawn with the shared map view (§7.14b), so they get the same land boundaries, river-km labels, tiles, hooks and finalisation as M2D maps:

| Diagnostic | Content | Extents | Matlab |
|------------|---------|---------|--------|
| `segment_map` | faces coloured by the km centre of the segment they belong to (region ∩ segment); faces in no segment transparent; region outline and cut lines on top | full model **and** every window of `map.extents_along_river_km` | `gdm_plot_SMB` → `fig_M2D` (`inpoly`, `inpoly_<k>`) |
| `segment_membership` | one figure per segment: the faces of that segment highlighted, region outline, title with the km | window around the segment (bounding box + margin) | `gdm_create_mat_SMB` → `fig_inpoly` |

* Diagnostics are produced once per simulation × region × km set from `geometry/segments_*.nc` (prepare stage output), not per time.
* Faces counted twice or regions not covered (V-SMB-011/013) are highlighted in `segment_map`.
* Matlab skips the diagnostic when several regions are grouped; here they are drawn per region.
* `segment_membership` windows use the segment polygon bounds padded by 10% of the larger bounds dimension on every side (D78).

**Edge cases**:
* Segments with no faces → NaN, with count 0.
* Measurements outside the km range → ignored.
* A region group with regions on different km sets → error V-SMB-012.

**Profile measurements (WP 4.5)**: a configured region or region-difference input may be canonical NetCDF or Matlab v5/v7 `.mat`. Convert each requested variable once per source fingerprint and fixed UTC offset into the guarded `cache/measurements/river_km_statistics/` cache; never reopen or rewrite a `.mat` for every figure. Interpret naive MATLAB datenums using the measurement-specific offset when configured, otherwise the inspected `times.nc` source offset. Profiles (`profile`, `profile_all_times`) select the nearest measurement time within `measurements_time_tolerance` and overlay measured values at their own river-km coordinates. `time_series` selects the nearest measured river-km within `measurements_km_tolerance` and plots its full measurement-time series. `mean_area_weighted` accepts Matlab's `val_mean` equivalence, preferring it as Matlab does. `difference_time` subtracts the measurement profile at the first model time from the matched current-time profile; for a time series it subtracts the value at the selected river-km from every measurement time. Grouped sources each use their own first aligned model time; a shared measurement with distinct baselines yields distinct overlays. If the time-series baseline is unavailable, outside `measurements_time_tolerance`, or non-finite, skip that overlay and report V-MEA-004. Simulation-difference comparisons omit measurement overlays. Region differences use only their explicitly configured difference-measurement input. Missing matches are reported as V-MEA-004; absent requested variables/statistics are V-MEA-005. Measurement source and grouped baseline fingerprints participate in figure reuse and hook context includes the measurement artists/data.

---

### 8.3 `map1d` (in progress; Matlab M1D)

map1d extracts one-dimensional values along explicit branch chains from the model grid and plots them with the shared `LineView`/`SpaceTimeView` building blocks. It is not part of the current built-in analysis registry; this section defines the target contract for WP 6.1.

**Configuration**:

```yaml
simulations:
  - {path: 'p:\dummy-project\06_simulations\03\r003', label: RTC}
reference_simulation: RTC
language: en
series: "01"
output: {root: 'c:\temp\d3dplot_map1d'}
analyses:
  - analysis: map1d
    variables: [water_depth]
    branches:
      - [NRHBR, NRHBR2, WL, WLds]
      - [NRHBR, NRHBR2, PKan2, IJ]
      - [NRHBR, NRHBR2, PKan2, Ned]
    branch_names: [w, k, n]
    branch_titles: [Rhine-Waal, Rhine-IJssel, Rhine-Nederrijn]
    times: {at: all, axis: hydrodynamic}
    views: [profile, space_time]
    comparisons: [value]
```

`branches` is an ordered chain of model branch identifiers. `branch_names` are stable output identifiers and `branch_titles` are display labels. `river_km.file` is optional; when present, the x-axis uses river-km coordinates, otherwise it uses distance along the extracted chain. `variables`, `times`, `comparisons`, `distance_limits`, `variable_limits`, `elevation_limits` (section views), `figure`, `hooks`, `reprocess`, and `replot` retain the shared names and semantics. Matlab flags map as follows: `do_p_single` → `value`, `do_diff_t` → `difference_time`, `do_diff_s` → `difference_simulation`, `do_all_s` → `grouping: all_simulations`, `do_xtv` → `space_time`, and `do_xvallt` → `all_times`. Optional measurement overlays use the existing measurement catalogue contract.

**Process and plot**: resolve each branch chain to ordered edge/node coordinates once (its geometry is cached per chain and location, D131), sample every requested quantity through the quantity engine, and cache one-dimensional values by simulation, branch, variable, selection, and time. Canonical quantities include water depth, bed level, water level, and velocity; raw `mesh1d_*` fields are also accepted, with edge chains selected for edge-centred fields. Build one line or space-time template per figure group and update artists per frame; all figures go through `finalize_figure`. Differences use the shared time matching rules and are logged in `.dia`. The first acceptance testcase is the read-only `main_plot_01.m` input, whose active M1D settings are `h`, three branch chains, all times, single-result and space-time views, and `RTC` as the sole simulation. Bed-level and other-variable time plots are covered by the same contract; the commented `M1D` settings remain regression coverage for option parsing but do not require output.

### 8.4 `his` (phase A implemented locally; Matlab HIS; D132)

Time series at observation stations, read from Flow FM `*_his.nc` and from Delft3D 4 trih (`his-const`, `his-info-series`, `his-series`). Config `his` (`analyses/his/config.py`, `HisConfig`):

```yaml
analyses:
  - analysis: his
    locations: [s01, s02, 14, Driel_Z]   # names as in the file, or 1-based station indices
    variables: [water_level, velocity_magnitude]
    times: {at: all}
    comparisons: [value, difference_simulation]
    views: [line]
```

* `locations` (D142): `all`, one-based station indices, or exact names from the file (stations, cross-sections, general structures, weirs, gategen structures and laterals). Names are unique across kinds. An unknown name or index is V-HIS-001. A HIS analysis needs `locations`.
* `variables` (D142): one shared list. An explicit location must have every listed variable (`HisStageError` otherwise); with `locations: all`, missing pairs are skipped and counted in one `.dia` note. Kind-specific variables are in D142.
* `variables`: registry quantities. Phase A: water level (`ZWL` in trih, `waterlevel` in FM), bed level (`DPS`, trih only), water depth, and `velocity_magnitude` from the two velocity components (trih `ZCURU`/`ZCURV`). Trih constituents are matched by `NAMCON` name (case-insensitive) in phase B. A variable missing from the file is V-HIS-002; a constituent name not in `NAMCON` is V-HIS-004.
* `layers` (phase B): layer indices or `all`; an index outside the file's layers is V-HIS-003. Phase A rejects multi-layer variables with V-HIS-003.
* `times` keeps the shared names. Phase A supports `times.at: all` only. `times.axis` is accepted but not used: HIS times are always hydrodynamic. `times.tolerance` limits how far a reference time may lie from the nearest valid compared sample (see differences below). `vertical`, `fractions` and `sum_fractions` are rejected unless left at their defaults. `figure` and `hooks` keep the shared names and semantics.
* `comparisons`: `value` and `difference_simulation` (Matlab `do_diff_s`). `difference_time` (Matlab's difference with respect to the first time) is not in phase A. `difference_simulation` needs the reference simulation to be selected.
* `views`: `line` (phase A, one figure per location, variable and comparison, one line per simulation; non-station locations use `line` only); `all_stations` (phase B, `SpaceTimeView`, Matlab `fig_his_sal_01`); `convergence` and `x_t` (phase C, Matlab `fig_his_convergence` and `fcn_plot_his_xt`, after their definitions are read). `convergence` needs `reference_simulation`; `x_t` needs `river_km_file`, and the station positions come from the readers (FM `station_x/y_coordinate`, trih `XYSTAT`).

**Process and plot**: each (simulation, station, variable, layer) series is read once per run and cached under `cache/data/his/<variable>/` with a fingerprint over the input file identity, station, variable, layer, constituent and algorithm version. Values are float32 on disk and float64 in computations (D26). FM times are CF times from the file. Trih times are `ITHISC × DT × TUNIT` seconds from the MDF `refdate` and `tzone` (`MduInfo.from_d3d4_mdf`), not from `ITDATE` as first planned; both are UTC-aware in memory. The FM file is looked up in the MDU `OutputDir` (default `DFM_OUTPUT_<stem>`). The MDU is found through the root `dimr_config.xml` (D-Flow FM component) first, then through the single root `*.mdu`, then `output/`. Figures go through `finalize_figure` and `LineView`. The path is `his/<variable>/<location>/<comparison>/all_times.png`; non-station figures go to `his/<variable>/<group>/<name>/<comparison>/all_times.png` (group `structures`, `cross_sections` or `laterals`), and their series are cached under `cache/data/his/<group>/<variable>/`. `figure.variable_limits` (keyed by variable, one row) sets the value axis of line figures. One figure holds one line per simulation. Layered output goes into `layer-<n>` folders. Convergence figures are `his/<variable>/convergence/` in the reference folder, and x-t figures are `his/<variable>/x_t/` in each simulation's folder. `value` figures go into each selected simulation's tree; `difference_simulation` figures go into the reference simulation's tree (D129). The `.dia` notes the matched station, the constituent index and any layer choice (D41).

**Differences** (`difference_simulation`): each compared simulation is linearly interpolated onto the reference times. Non-finite (masked) samples are dropped before interpolation, so a masked sample is bridged. A reference time outside the span of the compared series' valid samples is NaN. With `times.tolerance` unset, there is no distance limit (D66). A configured tolerance is a hard maximum distance from the reference time to the nearest valid compared sample. The `.dia` notes how many reference times were matched. Nearest-output matching within `times.tolerance` was rejected: a 1 s tolerance matched 22 of 636 reference times of a 94.7 s trih against a 60 s FM output.

**Tests**: synthetic FM `*_his.nc` and trih files built in `tmp_path`; no P-drive or `data_local` dependency for the default tests.

## 9. File formats

### 9.1 River-km file (input; fixed)

As §4.5. Parsed with `csv` (comma, header skipped, whitespace stripped). Columns: `x, y, label, km`, with `branch = label.split("_", 1)[1] if "_" in label else label`. Points are grouped case-insensitively and sorted by km for interpolation; duplicate km within a branch is an error (V-RKM-003). Built-in provider records are packaged under `d3dplot.river_km/data/`; generic provider data has no river-specific cutoffs.

### 9.2 Measurement catalogue (input)

```
time, file, factor
2021-02-08T00:00:00+01:00, p:\…\2021_pre_floodwave.vrt , 1.0
```

* Header required; whitespace around fields is stripped.
* `time` in ISO 8601 with offset (or naive → `measurements.time_zone` / model time zone).
* `file`: absolute, or relative to the catalogue.
* `factor`: multiplies the values.

The YAML alternative has the same fields plus optional `type`, `crs`, `value_field`.

### 9.3 `grid.nc` and `merge_plan.nc` (cache)

* `grid.nc`: UGRID-1.0 `mesh2d` as written by xugrid (`Ugrid2d.to_dataset()`), plus `mesh2d_flowelem_ba` (face area), `mesh2d_face_x/y` and global attribute `crs` (from the configuration if EPSG 0).
* `merge_plan.nc`:
  * dimensions `partition`, `owned_face`, and `owned_edge`;
  * faces: `partition_offset(partition)`, `partition_n_owned(partition)`, `owned_local(owned_face)` (local face index in the partition file, 0-based), and `global_pos(owned_face)`;
  * edges (D67): `edge_partition_offset`, `edge_partition_n_owned`, `edge_owned_local(owned_edge)`, `edge_global_pos(owned_edge)`, and `edge_orientation(owned_edge)` (+1/−1 relative to the merged UGRID edge direction);
  * `signature(partition)` (hex string, §7.6);
  * attributes `n_faces`, `n_edges`, `reference_subrun`, `matching` (`globalnr` | `coordinates`), `grid_file`, and the cache fingerprint/schema metadata.
  
  There is one merge plan per simulation. Different simulations have separate
  cache roots and therefore separate grid and merge-plan files.
* `times.nc`: dimensions `time` and `partition`; `time(time)` is CF numeric UTC seconds since 1970-01-01 with a proleptic Gregorian calendar; variables `subrun(time)`, `local_index(time)`, `morph_time(time)` (same units/calendar as `time`), and `corrupt_partition(time, partition)` (int8, 1 = corrupt); global attributes include `source_utc_offset` and the cache fingerprint/schema metadata.
* `grid.nc` also stores the grid geometry for spatial operators (§7.9a): `face_edges(face, max_edges)`, `face_edge_sign(face, max_edges)` (+1/−1 orientation), `edge_length(edge)`, `face_area(face)`.

### 9.4 River-km profile measurements (canonical NetCDF; recommended input for new data)

```
dimensions:  statistic, time, river_km
coordinates: time(time)              CF numeric, "seconds since 1970-01-01 00:00:00" (UTC), proleptic_gregorian; attribute source_utc_offset
             river_km(river_km)      km
             s(river_km)             m, distance along the axis (optional)
             branch(river_km)        string (optional)
             statistic(statistic)    string: mean, mean_area_weighted, std, …
variables:   <canonical variable>(statistic, time, river_km)   units, long_name, vertical_datum (if level)
global:      Conventions "CF-1.8", d3dplot_kind "river_km_profiles", region, source_files, history
```

**`.mat` conversion**:
* read with scipy (v5/v7). v7.3 (HDF5) files are rejected in v1 with V-MEA-006 and a hint to save them with `save(…, '-v7')`;
* map statistics `val_<stat>` → SMB names (`val_mean` → `mean`, `val_mean_weighted` → `mean_area_weighted`, `val_std` → `std`, `val_max` → `max`, `val_min` → `min`, `val_num` → `count`, `val_sum` → `sum`, `val_sum_length` → `sum_per_length`);
* map variables through the registry aliases (`bl` → `bed_level`, `detab_ds` → `bed_slope_streamwise`);
* convert datenums (§7.8) and **sort the times**;
* parse the unit string `'<quantity> [<unit>]'` (e.g. `[m+NAP]` → units `m`, datum `NAP`);
* copy `source` → `source_files`;
* validate the shapes `val[n_location, n_time]`;
* if the axes differ between variables, write one dataset per variable; cached and explicitly converted datasets are per variable;
* convert naive MATLAB datenums with a configured fixed UTC offset. Analysis loading falls back to `times.nc:source_utc_offset`; the standalone converter requires `--time-zone` because it has no model context (D81);
* cache conversion by source fingerprint, canonical variable, timezone, and converter/schema version. The input file remains read-only;
* standalone conversion writes beneath a new or empty marked output root and refuses to overwrite an existing target. For a multi-variable input, output names receive the canonical variable suffix.

### 9.5 Cache data file (map2d)

```
dimensions: face
variables:  values(face) float32 (D26), _FillValue NaN, units, long_name
attributes: d3dplot_fingerprint, d3dplot_parameters (JSON), d3dplot_version, d3dplot_cache_schema,
            time (ISO with offset), time_utc (CF numeric), morph_time (ISO with offset), subrun, local_index,
            variable, selection, grid_file "../../../../grid.nc" (relative), plan (merge plan id)
```

For SMB: `values(segment, statistic)`, plus `km_centre(segment)`, `km_start(segment)`, `km_end(segment)`, `segment_length_m(segment)`, `count(segment)`.
When `fraction_grouping` is enabled for a variable, `values` retains a class component axis and `component_name(component)` stores the configured labels for non-empty classes. The grouping key is part of `selection`; grouped data are stored only after per-fraction statistics have been reduced.

### 9.6 Geometry files (cache)

* `region_<name>.nc`: `inside(face)` int8; attributes: polygon source path and hash, source/model CRS, and optional concave-hull ratio.
* `segments_<region>_<set>.nc`:
  * `segment(face)` int32, −1 = none;
  * `km_centre`, `km_start`, `km_end`, `branch` per segment;
  * `cut_line_x/y(edge, 2)` and `polygon_x/y(segment, 5)`;
  * check results as attributes (`n_uncovered`, `n_overlap`, `invalid_segments`); shared-cut-line ties count once for the lower segment and are excluded from `n_overlap`.
* `extent_<hash>.nc`: `faces(n)` int32; attributes: the extent bounds and margin.

### 9.7 Simulation status (`simulation_status.json`)

```json
{"label": "r209", "path": "…", "kind": "smt", "state": "finished", "checked_at": "…",
 "subruns": [{"index": 0, "state": "finished", "last_time": "…", "last_morph_time": "…", "corrupt": null}],
 "n_partitions": 44, "morfac": 10.0, "corrupt_outputs": null,
 "dflowfm_version": "…", "tool_version": "…"}
```

---

## 10. Configuration

### 10.1 Structure

```
ProjectConfig
├─ simulations: [SimulationConfig{path, label, output_dir?}]
├─ reference_simulation: label | index            (default: first)
├─ crs: "EPSG:28992" | null                       (needed when map files have EPSG 0 and CRS-dependent inputs are used)
├─ time_zone: "+01:00" | null                     (default: from the map time units)
├─ language: en | nl | es
├─ series: "01"                                   (figure sub-folder)
├─ output: {root?, forbidden_roots[], dtype: float32 | float64}   (default float32, D26)
├─ status: {stale_after: 1 h}                     (default; threshold for an unchanged incomplete run)
├─ paths: {mappings: {"p:\\": "/p/"}}
├─ execution: {executor: serial|processes|slurm, workers?, shard?, slurm: {…}}
├─ labels: {vertical_datum: "+NAP", extra_dictionaries: []}
├─ tiles_cache_dir: path                         (optional; default per-user cache, D42)
├─ figure: {font_size, font_family, size_cm, dpi, formats: [png], hooks_mode: rebuild | per_image, distance_limits, variable_limits, elevation_limits, time_limits}   (rebuild default when hooks are configured; D73)
├─ hooks: ["module:function", …]                (applied to every figure; §7.21)
├─ reprocess / replot: if_changed | never | always
├─ on_corrupt_output: mask | error | skip         (default mask; every masking goes to the diagnostic file)
└─ analyses: [Map2DConfig | RiverKmStatisticsConfig] (plugin configs join with the analysis registry; D59)
     each with: times, figure (overrides), hooks, map: MapViewConfig, and map2d measurements
MapViewConfig (shared by map2d and the SMB diagnostic maps, §7.14b)
├─ variable_limits, colormap, render, aspect
├─ extents: [[xmin, xmax, ymin, ymax], …]       (null = full model)
├─ extents_along_river_km: {file, window_x_m, window_y_m}   (Matlab fpath_rkm_plot_along, rkm_tol_x/y)
├─ river_km_labels: {file, color: cyan}          (Matlab fpath_rkm_disp; may differ from the file above)
├─ land_boundaries: [*.ldb]
└─ background_tiles: {provider, …} | false
```

* All models use `extra="forbid"`.
* Defaults live in the models; global options are inherited by analyses unless overridden.
* `RiverKmStatisticsConfig.fraction_grouping` is optional and contains `variables`, strictly increasing positive `limits_m`, and one non-empty `labels` entry per interval (`len(limits_m) + 1`). It groups requested per-fraction segment statistics after reduction.
* When both effective `figure.distance_limits` and `figure.variable_limits` are lists, their row counts must match (D60, D143).
* `d3dplot schema > d3dplot.schema.json` exports a JSON schema for editor autocompletion.
* WP 1.3 currently accepts the two built-in analysis discriminators only. Third-party plugin models will be discovered, validated, and included in the schema when the `d3dplot.analyses` registry is implemented (D59).

The following WP 1.3 model defaults were not specified elsewhere in the plan:

| Setting | Default |
|---------|---------|
| `times` | `at: all`, `axis: hydrodynamic`, `tolerance: null` (unset) |
| `figure` | `font_size: 10` pt, `font_family: DejaVu Sans`, `size_cm: [16, 10]`, `dpi: 150` |
| `map` | `colormap: null` (convention per comparison, D100), `render: auto`, `aspect: auto` |
| `river_km_statistics` | `statistics: [mean_area_weighted]`, `views: [profile]` |

### 10.2 YAML example (Maas acceptance case, abbreviated)

```yaml
simulations:
  - {path: 'p:\dummy-project-b\C_Work\dummy-model\computations_smt\r209', label: validation}
crs: EPSG:28992
language: en
series: "05"
output: {root: 'c:\temp\d3dplot_acceptance', forbidden_roots: ['p:\dummy-project-b']}
execution: {executor: processes, workers: 8}
analyses:
  - analysis: map2d
    variables: [bed_level]
    times: {at: [2021-02-08, 2021-08-08, 2023-01-15, 2025-12-31], axis: morphological, tolerance: 10 days}
    comparisons: [value, difference_time]
    measurements:
      bed_level: {catalogue: 'p:\…\12_2D_measurements\2D_measurements_02.csv', time_tolerance: 60 days, variable_limits_from_measurements: true}
    map:
      variable_limits: {bed_level: {difference_time: [null, [-1, 1]]}}
      extents_along_river_km: {file: 'p:\…\01_rkm\rkm_3km_lr.csv', window_x_m: 1500, window_y_m: 1500}
      river_km_labels: {file: 'p:\…\01_rkm\rkm_1km_lr.csv'}
      land_boundaries: ['c:\checkouts\Delft3D_plot\data_local\maas\j21_ldb.ldb']   # recreated from j21_ldb.mat (D45)
      aspect: equal
  - analysis: river_km_statistics
    variables: [bed_level]
    regions:
      - {name: L1R1, polygon: 'p:\…\02_sb\L1R1.shp', measurements: 'p:\…\L1R1_measured.mat'}
      # … L3R3, L1L3, R1R3, L2L3, R2R3
    region_groups: [[R2R3, L2L3], [R1R3, L1L3]]
    river_km: {file: 'p:\…\01_rkm\rkm.csv', sets: {250m: {start: 2, end: 85, step: 0.25}}}
    statistics: [mean_area_weighted]
    times: {at: [2021-02-08, 2021-08-08, 2023-01-15, 2025-12-31], axis: morphological, tolerance: 10 days}
    views: [profile, time_series]
    comparisons: [value, difference_time]
    time_series_locations_km: [15, 16, 17, 18, 23, 24, 25, 26, 27, 28, 29, 30, 35, 36, 37, 38, 39, 40, 41]
    measurements_time_tolerance: 60 days
    figure: {distance_limits: [[2, 85], [2, 7], [16, 21], [30, 36], [15, 55]]}
    hooks: ["maas_project.plotting:add_structures_rkm", "d3dplot.hooks:legend_horizontal"]
```

The land boundary is the `.ldb` recreated from `j21_ldb.mat` (D45).

### 10.3 Python example

The same as §10.2 with objects (`Project`, `Simulation`, `Map2D`, `RiverKmStatistics`, `Times`, `Figure`, `RiverKm`, `Region`, `RegionGroup`, `Measurements`, `Execution`, `Output`), ending with:

```python
if __name__ == "__main__":
    project.run()          # = validate() -> prepare() -> process() -> plot()
```

`Project.from_yaml(path)` and `project.to_yaml(path)` convert between both forms.

### 10.4 Overrides

`--set analyses[0].figure.dpi=300` (dotted path, list indices; values parsed as YAML). The same syntax is used by `replot`.

---

## 11. Command line and user workflows

| Command | Purpose | Key options |
|---------|---------|-------------|
| `d3dplot info <sim>` | Kind, sub-runs, partitions, status, times, variables, CRS | `--json` |
| `d3dplot variables <sim>` | Available variables (canonical, aliases, raw) | |
| `d3dplot init <sim>… -o cfg.yaml` | Commented starter configuration | `--analyses map2d,river_km_statistics` |
| `d3dplot schema` | JSON schema of the configuration | |
| `d3dplot validate cfg.yaml` | Configuration/static checks, variable validation, simulation discovery, and grid/merge-plan inspection when earlier checks pass | `--format text|json` |
| `d3dplot inspect cfg.yaml` | Build or refresh grid and merge-plan caches | `--simulation <label>` |
| `d3dplot process|plot|run cfg.yaml` | Stages (`run` = all; there is no separate `prepare` command, D125) | `--only <analysis>`, `--variable`, `--time`, `--simulation`, `--workers`, `--executor`, `--shard i/N`, `--reprocess`, `--replot`, `--fresh-figures`, `--set` |
| `d3dplot replot <figure.png>` | Regenerate one figure | `--set` |
| `d3dplot status cfg.yaml` | Status table + cache/figure progress | |
| `d3dplot clean cfg.yaml` | Remove stale or all tool output (inside marked roots) | `--stale`, `--figures`, `--cache` |
| `d3dplot measurements convert in.mat -o out.nc --time-zone +01:00` | Permanent conversion | `--variable <name>` selects one variable; otherwise output is one canonical-variable file per variable |
| `d3dplot slurm write cfg.yaml` | Write a non-submitting SLURM array-job template | `--dry-run` |

`info` and `variables` use read-only discovery and inspect only the first map-file
header per sub-run for raw variable names and CRS. `info` reports per-sub-run
partition counts and last hydrodynamic/morphological times; `--json` returns the
same summary as structured JSON. `variables` lists detected raw NetCDF names,
matching canonical registry entries and their aliases, plus the registered
derived quantities. `inspect` checks partition identity and topology in sub-run
0, reads time quality from every sub-run, and atomically builds or reuses the
simulation's grid, merge-plan, and time-axis caches. It accepts
`--simulation <label>` to limit the run. `validate` runs configuration checks,
validates known variable names and raw-field availability, and discovers the
configured simulations; when those earlier checks have no errors, it also
builds or reuses the inspect caches. `init` writes a commented starter YAML and
refuses to overwrite an existing target.

`slurm write` writes `config/slurm_array.sh` beneath the reference simulation's
marked output root; `--dry-run` prints it without creating files. The template
requires a cluster-visible path in `D3DPLOT_CONFIG` and a zero-based array
submission (`--array=0-N`); `SLURM_ARRAY_TASK_ID/SLURM_ARRAY_TASK_COUNT` map to
the deterministic `--shard i/N`. It never submits jobs and supports one node
per array job. The generated command now targets the native `d3dplot run`
stage; SLURM execution itself remains a deferred integration.

**Packaged user-facing agent skills** (`src/d3dplot/skills/`):
* `d3dplot-create-input`, `d3dplot-replot`, `d3dplot-troubleshoot`.

The user-facing skills are packaged resources. Copy a skill folder to a
workspace skill directory such as `.github/skills/<name>/` to make it
discoverable by VS Code; see the [user guide](./user-guide.md). Developer
skills are maintained separately in `.github/skills/`.

They instruct agents to use `info`, `variables`, `init`, `validate` and the schema rather than guess.

---

## 12. Validation catalogue

Codes are stable, documented, and tested one by one. **E** = error, **W** = warning.

| Code | Level | Check |
|------|-------|-------|
| V-CFG-001 | E | Unknown option, wrong type or value (pydantic) |
| V-CFG-002 | E | `reference_simulation` not found |
| V-CFG-003 | E | Duplicate simulation labels or output folders |
| V-CFG-004 | E | Effective `figure.distance_limits` and `figure.variable_limits` are both lists but have different row counts (D60) |
| V-CFG-005 | E | Section `figure.elevation_limits` and `figure.variable_limits` do not pair for a variable and comparison: the counts differ and neither is a single row (D130) |
| V-CFG-006 | W | Dictionary-form `figure.variable_limits` (profile or section views) has no entry for a variable or comparison the analysis uses; automatic limits are used there (D130) |
| V-CFG-007 | E | `figure.time_limits` window is invalid: start is not before end, or a datetime has no timezone |
| V-CFG-008 | E | `figure.time_limits` and `figure.variable_limits` do not pair for a HIS `line` (per comparison), HIS `x_t` or profile `space_time` view: the counts differ and neither is a single row (D144) |
| V-SIM-001 | E | Folder missing, or no model found |
| V-SIM-002 | E | Several candidate MDUs |
| V-SIM-010 | E | SMT sub-run numbering has gaps |
| V-SIM-011 | W | SMT running (`output/work`) |
| V-SIM-012 | E | SMT map output cannot be rebased to a distinct sub-run path |
| V-SIM-013 | E | Folder holds more than one D3D4 run (one run per folder) |
| V-MDU-001 | E | MDU cannot be read or fingerprinted, or `.mor`/`.sed` cannot be parsed |
| V-MDU-002 | W | MDU `RefDate` differs from the map time units |
| V-MDU-003 | I | Note in the run `.dia` (D41, D123): unknown MDU section or keyword is accepted and not used or checked; deprecated or obsolete keyword is accepted. Not an error. Keys are shown in their normalised (lower-case) form |
| V-OUT-001 | E | Map files missing |
| V-OUT-002 | E | Map file unreadable (not NetCDF, truncated) |
| V-OUT-003 | E | Partition count differs between sub-runs |
| V-OUT-020 | E | Merge plan does not cover each face exactly once, or coordinate matching is ambiguous |
| V-OUT-022 | E | Partition identity: file numbers not `0…N−1`, domain values inconsistent with file numbers, `globalnr` not 1-based/unique/complete |
| V-OUT-023 | W | Global face numbers are absent; merge-plan matching uses face centres within 1 mm |
| V-OUT-025 | W | Existing inspect cache is incomplete, unreadable, or stale and is rebuilt |
| V-HIS-001 | E | HIS station or structure not found in the file (name absent or not unique, or index outside `1…N`) |
| V-HIS-002 | E | HIS variable not present in the file (for example salinity in a run without constituents) |
| V-HIS-003 | E | HIS layer index outside the file's layers (phase B) |
| V-HIS-004 | E | Trih constituent named in `variables` is not in `NAMCON` (case-insensitive match) |
| V-HIS-005 | E | HIS output cannot be found or read: no or several `*_his.nc` in the MDU output directory, a missing time or station variable, or a NEFIS group missing from the trih file |
| V-OUT-030 | W | Corrupt or inconsistent `time`/`morft` in a partition (lists sub-run, partition, times) |
| V-OUT-031 | W | Implausible values (> 1e30 or non-finite) in a partition (runtime) |
| V-OUT-032 | E | Boundary duplicate between sub-runs with different `morft` |
| V-OUT-033 | W | Boundary duplicate between sub-runs whose bed values differ or could not be compared |
| V-OUT-040 | W | Output path longer than 240 characters (Windows) |
| V-OUT-041 | E | Output folder not writable, inside `forbidden_roots`, or an inspection cache cannot be written |
| V-TIME-002 | W | Time zone conflict or no model offset can be resolved (UTC fallback) |
| V-TIME-010 | E | Explicit time cannot be resolved: no usable output exists, or a configured tolerance excludes every output (lists the nearest when available) |
| V-TIME-011 | W | Requested time hits a corrupt output (`on_corrupt_output` decides) |
| V-TIME-012 | E | `times.axis: morphological` requested for a simulation without morphology (no `morft`) |
| V-VAR-001 | E | Unknown variable (suggest up to three canonical names when close matches exist; an unregistered raw NetCDF name is accepted only when present) |
| V-VAR-002 | E | Variable or required raw input missing in some sub-runs |
| V-VAR-003 | E | Fraction or layer index out of range, or fraction selection/summation on a grain-size mixture descriptor |
| V-VAR-004 | E | Variable has dimensions other than those declared in its `VariableSpec` |
| V-VAR-005 | E | After selection, a variable keeps extra dimensions unsupported by the analysis (SMB allows one `component` dimension; map2d requires scalar face values) |
| V-VAR-006 | E | A `line` quantity (section quantity, §7.9a) requested without a line sampling; in v1 always an error, because PRF comes later (D55) |
| V-RKM-001 | E | River-km file unreadable or wrong format |
| V-RKM-002 | E | Rijntakken tags without a valid `track`, ambiguous generic branches without a valid assignment, or mixed recognized river tags |
| V-RKM-003 | E | Duplicate km in a branch |
| V-RKM-004 | E | Requested km outside the branch range |
| V-RKM-005 | E | Requested km set has fewer than two finite, strictly increasing, distinct centres |
| V-SMB-001 | E | Region polygon unreadable or empty |
| V-SMB-002 | E | Region polygon CRS missing, invalid, or incompatible with the model grid |
| V-SMB-010 | E | Invalid or self-intersecting segment polygon (override: `allow_invalid_segments`) |
| V-SMB-011 | W | Region faces not covered by any segment (count; `half_width_m` too small) |
| V-SMB-012 | E | Region group mixes km sets |
| V-SMB-013 | E | A face is assigned to two segments (override: `allow_invalid_segments`) |
| V-SMB-014 | E | Time average has fewer than two distinct ordered outputs |
| V-SMB-015 | E | Sediment-class grouping requires a component quantity and finite positive grain diameters from the model's `.sed` input |
| V-MEA-001 | E | Measurement file or catalogue missing or unreadable |
| V-MEA-002 | E | Catalogue columns wrong; mixed file types for one time |
| V-MEA-003 | E | Measurement or model CRS is missing, invalid, or incompatible |
| V-MEA-004 | W | No measurement within the tolerance for a plot time (lists the nearest) |
| V-MEA-005 | E | Variable or statistic not in the profile file (with aliases/equivalences) |
| V-MEA-006 | E | `.mat` is v7.3 (HDF5), not supported in v1 |
| V-MEA-007 | E | Malformed profile-measurement structure, coordinate, time, or value shape |
| V-PLOT-001 | W | Configured map extent contains no visible faces; list the extent and skip it |
| V-PLOT-002 | E | Required map2d data/grid/extent cache is missing, unreadable, or has invalid geometry or face count |
| V-PLOT-003 | E | Invalid map comparison request or incompatible simulation/time match (identify the missing reference or mismatched key) |
| V-PLOT-004 | E | Movie frame is unreadable or incompatible, or movie encoding fails |
| V-PLOT-005 | E | Figure lacks valid d3dplot provenance/replot metadata, or the recorded figure cannot be regenerated |
| V-LDB-001 | E | `.ldb` unreadable (or a non-`.ldb` land boundary given) |
| V-ENV-001 | E | Optional dependency missing for a requested feature (tiles, movies) |
| V-ENV-002 | W | Background tiles not available (no network and not cached); figures drawn without background |
| V-HOOK-001 | E | Hook cannot be imported |

## 13. Quality and tests

### 13.1 Engineering standards

* `pyproject.toml` (hatchling, `src/` layout), uv lock file, Python 3.11–3.13.
* ruff (lint + format; Python 3.11 syntax target) and mypy (strict for `src/`;
  Python 3.12 type target because NumPy 2.5 stubs use PEP 695), run through
  pre-commit. The mypy target does not change the supported runtime range.
* Conventional commits + commitizen → semver, `CHANGELOG.md`; protected `main`; pull requests with CI.
* SPDX header `GPL-3.0-or-later` in every source file.
* Docstrings (numpy style). MkDocs site with:
  * user guide;
  * configuration reference generated from the pydantic models;
  * variable list generated from the registry;
  * validation codes (§12);
  * a "coming from Matlab D3D_plot" page (Appendix A);
  * an examples gallery;
  * architecture (this file).
* Coverage target ≥ 85 % for `src/`; current measured coverage and the difference
  between the target and CI enforcement are recorded in §13.7.

### 13.2 Test layers

| Layer | Content | Data | When |
|-------|---------|------|------|
| Unit | **Comparisons of cache values use tolerances** (float32 cache, D26: relative 1e-6, absolute 1e-5 m for levels); Config, overrides, validation codes, INI adapters, time handling (tz, duplicates, matching), variable registry, labels (all keys, UTF-8), fingerprints, write guard, atomic writes, river-km parsing and providers, geometry algorithm (hypothesis property tests: segments partition the axis, angles, cutoffs), statistics, measurement filters, `.mat` conversion, sharding | Synthetic in-memory objects | Every commit, Windows + Linux |
| Integration | Full runs of `map2d` and `river_km_statistics` on the **synthetic SMT case** (§13.3) and its variants. Results compared with `expected/` | Generated in a session temporary folder (pytest fixture) | Every commit |
| Merge plan | Python reader == dfm_tools merged values for every variable and time (synthetic); corrupt variant detected and handled per policy | Synthetic | Every commit |
| Images | pytest-mpl baselines (Linux, fixed fonts); `--fresh-figures` pixel-identical to draw-once | Synthetic | Every commit (Linux) |
| Parallel equivalence | `serial` == `processes` == union of all shards (byte-identical cache), for an SMT simulation **and** a plain FM simulation (time blocks) | Synthetic | Every commit |
| Read-only inputs | Snapshot (size, mtime, hash) of all inputs before and after a full run | Synthetic | Every commit |
| Diagnostic file | The `.dia` of each command exists, ends with the finish line, and contains the expected choices (selected times, duplicates, masking) for the synthetic variants | Synthetic | Every commit |
| Matlab comparison (synthetic) | Compare selected `map2d` bed-level and derived-specific-discharge caches with Matlab `M2D` outputs by hydrodynamic time and face-centre coordinates (1 mm); compare all eight SMB statistics for the three exact regions and 40 river-km segments | Synthetic + Matlab results (`@pytest.mark.requireslocaldata`) | Locally |
| Acceptance (real) | Acceptance case 1 (§13.4) | P-drive, read-only (`requireslocaldata`) | Manually / before releases |
| Benchmarks | Prepare, process and plot throughput; merge-plan reader vs dfm_tools | Synthetic (CI), r209 (local) | Nightly / locally |

pytest markers: `unit`, `integration`, `mpl`, `slow`, `requireslocaldata`, `acceptance`.

### 13.3 Synthetic SMT case (implemented)

Generator: `tools/synthetic_smt/` ([README](https://github.com/V-Chavarrias/Delft3D_plot/blob/main/tools/synthetic_smt/README.md)). Run with `.venv\Scripts\python.exe tools\synthetic_smt\generate.py --force`; the output goes to `data_local/synthetic_smt_01/` (about 92 MB, git-ignored). Its self-check uses independent minimal MDU, DIMR, and Tekal readers, plus dfm_tools, rasterio, geopandas and scipy; it does not use HYDROLIB-core. The session-scoped `synthetic_case` fixture generates it into pytest's temporary directory for integration tests (WP 1.2). No frozen copy is committed (D19).

**Model**:
* a 10 km meandering channel (sine-generated, EPSG:28992-like coordinates, km 10–20);
* 6 406 faces: quadrilaterals plus 12 triangles. The summer bed is 4 × 25 m cells; the floodplains are 6 × 50 m on each side; Δs = 25 m;
* **3 partitions** with ghost cells, `mesh2d_flowelem_domain`/`globalnr`. Partition 2 is a strip along the whole left floodplain (as `r209` partitions 12 and 31);
* **SMT**: 4 sub-runs; map times start, end of spin-up and end; `TStart(k+1) = TStop(k)`; `MorFac = 10`, spin-up 1 day; morphological time 0, 30, 90, 210 and 300 days.

**Analytic fields**:
* `mesh2d_mor_bl = z₀ − i·s + A·sin(2πs/250)·cos(πn/100) + e·t_mor` in the summer bed, and `z₀ − i·s + 5` on the floodplains;
* water level, depth, velocity and shear stress depend on a stage per sub-run;
* 3 fractions × 2 bed layers;
* NaN (3 faces) and Inf (1 face) in `r001`, sub-run 2, last time.

**Simulations**: `r001` (erosion −2 mm/day) and `r002` (−4 mm/day).

**Variants**:
* `running` (`output/work`, last sub-run truncated);
* `crashed`;
* `non_partitioned`;
* `gap` (sub-run 2 missing);
* `corrupt_partition` (sub-run 0, partition 1, map times 1–2 garbage; as `r209`).

**Plain FM variants** (WP 1.2a): `fm_partitioned` has one root `dflowfm.mdu`, a root `dimr_config.xml`, three partition files under the default `DFM_OUTPUT_dflowfm/`, and 40 map times. `fm_single` has one root MDU, a single unpartitioned map under the explicit `single_output/`, and 40 map times. Neither has `smt.yml`; both represent one run. Their shared expected time axis and SMB statistics are in `expected/plain_fm/`. Discovery classification and the same integration tests as SMT remain to be completed with WP 1.6. (`non_partitioned` above is an SMT run whose sub-runs are not partitioned.)

**`r209` peculiarities reproduced**:
* map time units 2021-02-08 vs MDU `RefDate` 20121231;
* EPSG 0;
* "Computation finished" only in the partition `.dia` files;
* duplicate boundary times between sub-runs;
* `morft` with time units.

**Inputs**:
* river-km files (Maas `MA`, generic `SY`, Rijntakken `WA`; 100 m, 1 km and 3 km);
* regions `L1R1`, `L1L3`, `R1R3`, `WIDE`;
* `synthetic.ldb`.

**Measurements**:
* SMB `.mat` per region (unsorted times);
* VRT of 2 tiles; a half-pixel-shifted GeoTIFF in cm (factor 0.01); a GeoTIFF outside the tolerance;
* "vakken" shapefiles (2026 field names, failing filters, shuffled order);
* catalogues (absolute paths, because Matlab needs them).

**Expected results**:
* `time_axis.csv` (9 merged times);
* `cells_per_segment_250m.csv`;
* `smb_<sim>_<region>_250m.csv` (all statistics, Matlab definitions).

**Matlab input**: `scripts/main_plot_synthetic.m`, generated with bed level and derived specific-discharge map outputs as well as the SMB statistics above. Run it on a newly generated case to create the Matlab reference (`mat/`, `fig/` in each simulation folder); existing reference results are preserved.

### 13.3a Matlab comparison

The local-only comparison test processes the generated synthetic case into a pytest temporary output root. It matches each Matlab map timestamp to the hydrodynamic time axis and uses a KD-tree on face centres from `grd.mat`; every Matlab face must have a unique Python match within 1 mm. Finite/non-finite masks must match; Python intentionally normalizes non-finite map values to NaN (V-OUT-031). Finite map values use `rtol=1e-6`, `atol=1e-5`. For each of the five selected times, all eight SMB statistics are compared across the three exact regions and 40 river-km segments using the same float32-aware tolerances. The Matlab vorticity helper currently returns 2,800 values for the 6,406-face grid without exposing the subset coordinates, so vorticity comparison remains deferred; derived specific discharge is used for the coordinate-matched derived-quantity comparison. The required Matlab MAT outputs were generated, but the plotting stage terminated in `fig_1D_01` when assigning a 100-point measurement overlay to a scalar handle slot. The test never writes to the Matlab reference case.

### 13.4 Acceptance case 1: Maas Lixhe–Roermond (`r209`)

**Status:** On 2026-11-30 the user reported acceptance done. Run details and evidence were not provided in this session; the checklist below remains for recording them. It is not gated on HYDROLIB-core PR #1278; that PR is optional upstream work after D121.

* Input: `data_local\maas_sk_initial_final_bed_level.yml` (the committed/local YAML testcase; it replaces direct validation of the equivalent `main_plot_01.m` input).
* **Rules**:
  * read-only on `p:\`;
  * `output.root` in a local temporary folder;
  * `forbidden_roots` contains the project folder;
  * input snapshot check.
* Comparison with `r209\mat` (values) and `r209\fig` (visual review):
  * Matlab face order differs from ours, so faces are matched **by coordinates** (KD-tree on face centres from `r209\mat\grd.mat`, read-only, tolerance 1 mm);
  * times are matched through `M2D_tim.mat`/`tim.mat` (sub-run, local index);
  * SMB per segment: absolute tolerance 1e−6 m on statistics, except where face-centre conventions differ (to be investigated: §4.5).
* Performance targets: §7.22.

  On 2026-10-28, read-only `d3dplot info` confirmed the finished SMT simulation
  (195 sub-runs, 44 partitions) in 337.905 s. A `d3dplot validate` attempt used a
  local `output.root` under `data_local/` and included the P-drive project in
  `forbidden_roots`; it was stopped after 900 s without a validation summary or
  inspection cache. The diagnostic log had reached simulation discovery. No
  P-drive writes occurred. A read-only sample measured one sub-run's discovery
  (MDU plus 44 map-header checks) at 2.686 s. The eight-sub-run metadata scan
  improved from 59.704 s serially to 42.830 s using bounded threads, with
  matching metadata and warning results. WP 5.1 remains incomplete: validation
  was not rerun end-to-end, Matlab value/visual/SMB comparisons remain, and the
  <2 min validation target is still unverified.

### 13.4a Acceptance case 2: Rijn plain FM run (`D16000`)

**Status:** On 2026-11-30 the user reported acceptance done. Run details and evidence were not provided in this session; the checklist below remains for recording them. Like §13.4, it is not gated on HYDROLIB-core PR #1278.

* Input: §5.5 (read-only); `output.root` local; `forbidden_roots` contains the project folder.
* Scope (user): **`map2d` only**; the check is that M2D figures are generated. No `river_km_statistics`, no river-km windows or labels.
* Analyses: `map2d` of `water_level`, `water_depth`, `velocity_magnitude`, and derived `froude_number` (with `g` from `Ag = 9.813`) and `vorticity`, all 109 times, comparisons `value` and `difference_time`, full-model extent plus one explicit extent.
* Checks: the expected PNGs exist (one per variable × comparison × time × extent) and are non-empty; engine values equal direct NetCDF reads; serial == parallel (time blocks); performance (§7.22); visual review. No Matlab reference.

### 13.5 CI

GitHub Actions on push and pull request:
* lint (ruff), types (mypy);
* tests on `{ubuntu-latest, windows-latest} × {3.11, 3.12, 3.13}`. The synthetic case is generated once per job and cached between steps;
* the Ubuntu/Python 3.12 test-matrix entry collects branch coverage and uploads `coverage.xml` to Codecov; other matrix entries run pytest without coverage instrumentation (§13.7);
* docs build;
* on tags: build wheel and sdist.

Nightly: benchmarks and slow tests.

### 13.6 Agent guidance for development (D48)

Future development with AI agents must follow this plan. The guidance is split by when it applies:

| File | Kind | Loaded | Content |
|------|------|--------|---------|
| `AGENTS.md` (root) | always-on instructions (open standard; read by Copilot, Claude, Codex) | every task | plan first (§0, §2); never write on `p:\`; read-only inputs; reuse HYDROLIB-core/dfm_tools before writing code and fix upstream; performance rules (merge plan, one open per sub-run, draw-once, caching, float32 storage); figure finalisation; option names; time handling; `.dia` messages; build/test commands; commit conventions |
| `.github/instructions/plotting.instructions.md` | file instruction (`applyTo` plotting and analyses code) | when editing plots | finalisation as the only exit, hooks, shared views, draw-once, option and label rules |
| `.github/skills/add-analysis-or-option/` | skill (with `references/naming-checklist.md`) | on demand / `/add-analysis-or-option` | steps to port a Matlab tag or add a view, variable or option: reference, reuse search, design in the plan, implementation, tests incl. synthetic case and Matlab comparison, benchmarks |
| `.github/skills/upstream-contribution/` | skill | on demand | local branch workflow for HYDROLIB-core and dfm_tools (D49), conventions of each repository, verification from d3dplot, recording in §14 |

These workspace customizations are for **developers**. User-facing skills
(`d3dplot-create-input`, `d3dplot-replot`, and `d3dplot-troubleshoot`) are
packaged resources documented in §11 and shipped with WP 5.4.

Maintenance: when a decision in §2 changes a rule, update `AGENTS.md` or the instruction in the same commit.

### 13.7 Coverage and repository audit (2026-11-30)

The `dev` extra already installs `pytest-cov`; no dependency installation was
needed. Branch coverage is enabled in `pyproject.toml`. CI collects coverage
only in its Ubuntu/Python 3.12 test-matrix entry, writes `coverage.xml`, and
uploads it using `codecov/codecov-action@v5` with the `CODECOV_TOKEN` Actions
secret. The user reports that CI and Codecov verification is complete; the
README badge reflects Codecov's latest main-branch report.
Other matrix entries run pytest without coverage instrumentation to limit the
runtime cost. The 85% figure in §13.1 is a target, not an enforced gate.

On Windows with Python 3.12.7, the CI-eligible suite before RV-24 completed with
**617 passed, 10 deselected** (`requireslocaldata`) in 11m33s. Focused additions
cover cache reuse, canonical labels, the correctness fixes in §3.1, and an
`fm_3d` profile section. The canonical label fix removed the missing-translation
warnings emitted by the earlier baseline.

The corresponding branch-enabled coverage report is **76%**: 17,319 statements (3,452 missed)
and 5,882 branches (1,400 partial). Largest low-coverage supported paths are:

| Module | Coverage | Follow-up |
|--------|----------|-----------|
| `analyses/his/stage.py` | 27% | Add end-to-end synthetic HIS stage cases for supported plots, comparisons, and cache reuse |
| `simulation/nefis.py` | 22% | Test supported NEFIS read/error paths using small local fixtures |
| `simulation/d3d4.py` | 31% | Expand synthetic D3D4 discovery, map reading, and map2d tests |
| `execution/project_runner.py` | 54% | Cover native process/plot dispatch, skip/failure handling, and cache-planning routes |
| `analyses/map1d/stage.py` | 61% | Extend beyond the new cache/process/plot smoke path to comparisons and replot policies |
| `measurements/map2d.py` | 66% | Exercise measurement validation, alignment, and error cases |

These percentages identify test gaps, not confirmed defects. The suite exposed
one concrete label inconsistency: canonical quantity names lacked mappings to
their already-packaged translation keys; the mappings and focused regression
tests now cover it. Remaining scheduled implementation/acceptance work is the
`profile` `if_changed` figure reuse, the crossing-cache
benchmark, acceptance evidence and WP 5.1 closure, plugin runtime handlers,
and SLURM submission. Keep the 85% target unenforced until the missing supported paths
are covered and the long test runtime is accounted for.

---

## 14. Upstream contributions

Upstream changes are made by the user (a contributor of both repositories) locally in `c:\checkouts\HYDROLIB-core` and `c:\checkouts\dfm_tools` (D49); branches on GitHub, issues and pull requests follow when the user decides. Recommended: a local feature branch from the start (creating local branches needs no access); work committed on local `main` can still be moved to a branch later (recipe in skill `upstream-contribution`). Workflow: skill `upstream-contribution` (§13.6). Develop each item first behind an adapter in `d3dplot`, with tests. Propose it upstream when stable, then switch to the upstream version and pin the minimum version. Track the status in `docs/upstream.md`. The HYDROLIB-core MDU change is the exception: the tool reads the MDU with HYDROLIB-core directly (D22), so that change comes first (§14.1).

The table records the upstream work that was considered. After D121 (WP R.10) none of it is a d3dplot prerequisite, and PR #1278 is optional upstream work.

| Repository | Contribution | Why | Priority |
|------------|--------------|-----|----------|
| HYDROLIB-core | **MDU keywords**: add 6 morphology keywords to `[sediment]` and 3 deprecated/research keywords to `ResearchGeometry` (detailed plan §14.1; scope agreed with the maintainer, D51) | `ResearchFMModel` must read real morphological MDUs (D22) | **High, first** (prerequisite of WP 1.5) |
| HYDROLIB-core | Support non-recursive `[geometry]` `iniFieldFile` loading by accepting `DiskOnlyFileModel` alongside `IniFieldModel` (§14.1, D56) | `ResearchFMModel(path, recurse=False)` previously failed on synthetic and `r209` MDUs before keyword validation | Completed locally; upstream release still required |
| HYDROLIB-core | Accept a DIMR `<parallel>` control containing only its main `<start>` component (§14.2) | Valid one-component DIMR files such as r209 are rejected because `Parallel.startGroup` is required | **High; prerequisite to finish WP 1.5** |
| HYDROLIB-core | Move the standard keywords `ncCompression`, `wriMap_trachytopes`, `tStartTlfsmo` from the research model to the standard model (§14.1, PR 2) | Spec conformity | Medium |
| HYDROLIB-core | Opt-in lenient loading (unknown keywords → warnings), contributing to #931 | Future kernel keywords | Low (discuss with maintainers) |
| HYDROLIB-core | `MorphologyModel` (`.mor`) and `SedimentModel` (`.sed`) | Typed access to MorFac, MorStt, fractions | High |
| HYDROLIB-core | Faster `PolyFile` path for large `.ldb`/`.pol` (NumPy block reader) | 7.7 s vs 0.7 s per 10⁶ points (F6) | Medium |
| HYDROLIB-core | Typed `RefDate`/`TStart`/`TStop` → datetime helpers | Time handling | Low |
| dfm_tools | Fast partitioned reader with a cached merge plan (`MergePlan`) | 75 s vs 1 s per sub-run (F1) | High |
| dfm_tools | Robust `open_partitioned_dataset` against corrupt or inconsistent `time`/`morft` (take from a reference partition, report) | Fails on `r209` sub-run 0 (F3) | High |
| dfm_tools | SMT support: `open_smt_dataset` (merged time axis, duplicate handling, sub-run index) | SMT | Medium |
| dfm_tools | Morphological time helper (`morft`, MorFac/MorStt) | Time axis | Medium |
| dfm_tools | Zonal statistics of face values per polygon set (area-weighted, NaN/Inf-safe) | SMB | Medium |
| dfm_tools | River-km utilities (fixed-format file, km ↔ xy, perpendicular cut lines, segment polygons; generic part of §4.5) | SMB | Medium |
| D-Flow FM (report) | Corrupt `time`/values in partition 0021 of `r209` sub-run 0 | Data quality | To decide with the user (§17) |


### 14.1 Plan: HYDROLIB-core MDU keywords (detailed; WP 0.1 complete locally)

> **Superseded for d3dplot by D121 (§15.1b).** d3dplot no longer reads the MDU with HYDROLIB-core, so this change is optional upstream work. The text below is kept as the record of the keyword analysis, which D123 reuses.

#### Goal and scope

**Goal**: `ResearchFMModel(path, recurse=False)` loads the real `r209` MDU, and every MDU using standard morphology keywords, without errors. Every keyword keeps the official name, type, default and description of the MDU specification.

WP 0.1 fixes non-recursive loading of `[geometry]` `iniFieldFile`: when `recurse=False`, the existing path converter returns `DiskOnlyFileModel`, which `Geometry.inifieldfile` now accepts alongside `IniFieldModel`. Recursive loading remains unchanged.

**Status (2026-10-28)**: PR [Deltares/HYDROLIB-core#1278](https://github.com/Deltares/HYDROLIB-core/pull/1278) is open against `main` at remote head `79741685`. Local follow-up commit `69096c17` updates three SonarCloud type hints to PEP 604 and teaches the path converter to recognize `types.UnionType`; it is not pushed. The full local suite passes (3,350 passed, 10 skipped, 2 xfailed). Read-only loading succeeds for r209 sub-runs 0, 1, and 194 and Rijn D16000 with `recurse=False`, preserving each `iniFieldFile` as a relative `DiskOnlyFileModel` path. The first published HYDROLIB-core version containing this change is not yet known. See [upstream.md](./upstream.md).

**Reference**: `Deltares/Delft3DFM.File.Specifications`, `specifications/dflowfm/mdu.json` at commit `fe15f64` (blob `3a57da78`); an earlier note cited `a4d5827`. The repository needs a GitHub login; it was read through the GitHub API.

**Findings** (comparison of the spec with HYDROLIB-core 1.5.0, checkout `14cdeffe`, and of two real MDUs, 2026-10-26):
* `[sediment]`: the spec has 31 keywords; HYDROLIB-core `Sediment` has 3 (`Sedimentmodelnr`, `MorFile`, `SedFile`), `ResearchSediment` 4 research keywords. 22 standard keywords are missing in HYDROLIB-core. **Most of them will be deprecated in D-Flow FM soon** (user, 2026-10-26), so only the morphology keywords below are added.
* `[geometry]`: the deprecated `circumcenterMethod`/`circumcenterTolerance` (in both real MDUs) and the research keyword `calculateBedLevelOverNonActiveLinks` (in the Rijn MDU, §5.5) are missing.
* Real MDUs: `ResearchFMModel` fails on `r209` (7 keywords) and on the Rijn `RIJN.mdu` (3 keywords, all in `[geometry]`).
* Non-recursive loading (fixed in WP 0.1): before the fix, `ResearchFMModel(..., recurse=False)` failed when `Geometry.inifieldfile` received a `DiskOnlyFileModel` that its annotation rejected. This blocked D22 and real-MDU verification. The related open issue [Deltares/HYDROLIB-core#1188](https://github.com/Deltares/HYDROLIB-core/issues/1188) concerns migrating the deprecated keyword to `extForceFileNew`, not this path-only type mismatch; no matching PR was found.

**Scope of PR 1** (keyword set agreed with the HYDROLIB-core maintainer, D51; `iniFieldFile` loading fix added by D56):

| Part | Class | Keywords | Why |
|------|-------|----------|-----|
| A | `Sediment` (standard) | `dredgeFile`, `morCFL`, `DzbDtMax`, `morphoPol`, `inMorphoPol`, `upperLimitSSC` | Standard keywords used by morphological models; the other 16 missing `[sediment]` keywords will be deprecated and are **not** added |
| B | `ResearchGeometry` | `circumcenterMethod`, `circumcenterTolerance` (deprecated), `calculateBedLevelOverNonActiveLinks` (research) | Existing convention: deprecated and research keywords live in the research classes (`research/models.py`, comment `DEPRECATED_KEYWORD` for the deprecated ones, default `None`, as `s1incinterval`) |
| C | `Geometry` | `[geometry]` `iniFieldFile` accepts `DiskOnlyFileModel` when `recurse=False` | Required for path-only MDU loading; recursive parsing as `IniFieldModel` is unchanged (D56) |
| — | not in PR 1 | `[geometry]` `zLayerGrowthFactor`, `bedLevMode`; moving `stretchCoef`, `ncCompression`, `wriMap_trachytopes`, `tStartTlfsmo` from research to standard | PR 2: different sections; moving keywords changes the public API |

**Part A: fields added to `Sediment`** (`hydrolib/core/dflowfm/mdu/models.py`). Attribute = lower-case key; alias = spec spelling; types follow existing HYDROLIB-core patterns (`intbool` → `bool`, `path` → file model, `intenum` → `int` validated against the spec values):

| Alias (spec) | Type | Default | Spec description |
|--------------|------|---------|------------------|
| `dredgeFile` | `DiskOnlyFileModel` with `set_default_disk_only_file_model` (as `morfile`) | empty | Dredging/dumping settings file (`*.dad`) |
| `morCFL` | `bool` | `True` | Use CFL-like condition for morphologic updating |
| `DzbDtMax` | `float` | `0.1` | Maximum bed level change (m) per time step for `MorCFL=1` |
| `morphoPol` | `Optional[Union[PolyFile, DiskOnlyFileModel]]` (as `Geometry.partitionfile`) | `None` | Only apply bed updating within the polygon (`*.pol`) |
| `inMorphoPol` | `int` ∈ {0, 1} | `1` | 0 = no update inside the polygon, 1 = update inside |
| `upperLimitSSC` | `float` | `1e-06` | (re-read the spec description and unit at implementation time) |

**Part B: fields added to `ResearchGeometry`** (`hydrolib/core/dflowfm/research/models.py`):

| Alias (spec) | Type | Default | Comment |
|--------------|------|---------|---------|
| `circumcenterMethod` | `Optional[Literal["internalNetlinksEdge", "internalNetlinksLoop", "allNetlinksLoop"]]` | `None` | `DEPRECATED_KEYWORD` |
| `circumcenterTolerance` | `Optional[float]` | `None` | `DEPRECATED_KEYWORD` |
| `calculateBedLevelOverNonActiveLinks` | `Optional[bool]` | `None` | spec description (research, intbool, default 0) |

Each field gets a `Comments` entry. Types, defaults and descriptions are re-read from the spec at implementation time.

**Open point to check during implementation**: `FMModel` uses `skip_empty_properties=False`, so new **standard** fields with defaults (part A) are written by `FMModel().save()`. Precedent: #648, #788. Research fields with default `None` (part B) are not written. Confirm with the maintainer in the PR.
#### Procedure

**Step 0: preparation** (local, `c:\checkouts\HYDROLIB-core`):
* `git switch main; git pull` (read access is enough).
* Environment: HYDROLIB-core uses poetry (`poetry install`). Alternative without poetry: the d3dplot `.venv` already has HYDROLIB-core installed editable, plus `pip install pytest black isort` for the checks.
* Branch: `git switch -c feat/mdu_morphology_keywords` (local; no access needed, D49).
* Baseline: run `pytest tests/dflowfm/test_mdu.py tests/dflowfm/test_research.py` and note the result before changing anything.

**Step 1: tests first** (they fail before the change):
* New test data `tests/data/input/dflowfm_individual_files/mdu_morphology_keywords.mdu`, written by hand, **no project data**: `[sediment]` with the 6 keywords set to non-default values (mixed casing, e.g. `MorphoPol`, `morphopol`); `[geometry]` with the 3 part-B keywords; a small `.pol` next to it for `morphoPol`.
* `tests/dflowfm/test_mdu.py`, new `class TestSedimentMorphologyKeywords`:
  1. `FMModel(path, recurse=False)` loads the `[sediment]` part; each of the 6 attributes has the expected value and type (parametrised);
  2. defaults when absent equal the spec defaults;
  3. `inMorphoPol = 2` → `ValidationError`;
  4. `morphoPol`/`dredgeFile` are file models with the right path; with `recurse=True`, `morphoPol` is parsed as `PolyFile`;
  5. round trip: save and load give equal values;
  6. an unknown keyword in `[sediment]` still raises (pattern of `test_mdu_unknown_keyword_loading_throws_valueerror_for_unknown_keyword`).
* `tests/dflowfm/test_research.py`:
  1. `ResearchFMModel` loads the 3 part-B keywords with the right values; `FMModel` still rejects them;
  2. a new `ResearchFMModel()` saved to file does not contain them;
  3. MDU test files containing exactly the keyword sets that failed in `r209` and in `RIJN.mdu` (synthetic values, §5.4, §5.5) load with `ResearchFMModel`.
* `tests/dflowfm/test_mdu.py` and `test_research.py`: `iniFieldFile` loads as a `DiskOnlyFileModel` with `recurse=False` in both `FMModel` and `ResearchFMModel`; the existing recursive `IniFieldModel` behavior remains covered.

**Step 2: implementation**:
* `Sediment`: part-A fields and their `Comments`; an `inMorphoPol` validator (or `Literal[0, 1]`, whichever matches neighbouring code); `parse_file_model_paths`-style validator if the class needs it for `morphoPol` (check how `Geometry` does it).
* `ResearchGeometry`: part-B fields and `Comments`.
* `Geometry.inifieldfile`: accept `DiskOnlyFileModel` alongside `IniFieldModel` so `recurse=False` can preserve the path without parsing the `.ini`; keep recursive parsing unchanged.
* Nothing changes in `ResearchSediment`/`ResearchFMModel` (they inherit).

**Step 3: documentation**: `docs/reference/dflowfm/mdu/fm-model-attributes-detailed.md` (new `Sediment` attributes and the `Geometry.inifieldfile` union type) and `docs/reference/dflowfm/mdu/research.md` if it lists `ResearchGeometry` attributes. Changelog via commitizen.

**Step 4: checks**: `black .`, `isort .`, full `pytest`, locally with Python 3.12; CI later runs 3.10–3.14 on Windows/Ubuntu/macOS and SonarCloud.

**Step 5: verification from d3dplot** (the editable install follows the checked-out branch), read-only on the P-drive:
* `ResearchFMModel(<r209>\output\{0,1,194}\dflowfm.mdu, recurse=False)` loads; `sediment.morphopol` points to the `.pol`; `sediment.morcfl`, `sediment.dzbdtmax`, `geometry.research_circumcentermethod` have the file's values;
* `ResearchFMModel(<Rijn D16000>\RIJN.mdu, recurse=False)` loads (§5.5);
* the synthetic case MDUs load with `recurse=False`.

**Step 6: commits** (local), conventional, with the Copilot trailer:
1. `test(mdu): cover morphology keywords, research geometry, and non-recursive iniFieldFile`
2. `feat(mdu): add dredgeFile, morCFL, DzbDtMax, morphoPol, inMorphoPol and upperLimitSSC to [sediment]`
3. `feat(research): accept circumcenterMethod, circumcenterTolerance and calculateBedLevelOverNonActiveLinks in [geometry]`
4. `fix(mdu): support non-recursive iniFieldFile loading`
5. `docs(mdu): document morphology keywords and non-recursive iniFieldFile`

**Step 7: when the user has push access** (D49): push the branch, open an issue (title: "MDU: morphology keywords missing in [sediment]; circumcenter and calculateBedLevelOverNonActiveLinks rejected in [geometry]"; body: the tables above, the error messages, links to #648, #788, #931), open a draft PR with `Closes #<issue>`; maintainers squash-merge with `Refs: #<issue>`.
**Done when**: all new and existing HYDROLIB-core tests pass locally; step 5 passes, including `recurse=False` on synthetic, `r209`, and Rijn MDUs; plan §0.1 and §14 updated (branch name, status "local").

**Effort estimate**: about half a day.

#### PR 2 (later, separate issue)

* `[geometry]`: add `zLayerGrowthFactor`, `bedLevMode`; move `stretchCoef` from research to standard.
* `[output]`/`[time]`: move `ncCompression`, `wriMap_trachytopes`, `tStartTlfsmo` from research to standard. Keep the old attribute names as `DeprecatedAttributeAlias` (`hydrolib/core/base/_deprecation.py`) and document in `docs/migration.md`.
* Needs maintainer agreement (public API, written output).

#### Later

Typed `MorphologyModel` (`.mor`) and `SedimentModel` (`.sed`), if specification files exist in `Delft3DFM.File.Specifications`.

#### Dependency for d3dplot

* During development d3dplot uses the local HYDROLIB-core branch (editable install).
* d3dplot's first PyPI release needs a HYDROLIB-core **release** containing PR 1 (PyPI packages cannot depend on git branches); `pyproject.toml` then pins `hydrolib-core >= <that version>` (WP 0.2).

### 14.2 Plan: DIMR parallel control with one component

**Finding (2026-11-15)**: the read-only r209 `dimr_config.xml` contains a single D-Flow FM component and the valid control flow `<control><parallel><start name="FlowFM" /></parallel></control>`. HYDROLIB-core's `Parallel` model requires both `start` and `startGroup`, so `DIMR(path, recurse=False)` raises a validation error for the absent `startGroup`. The DIMR file's own documentation describes `start` as the main component and `startGroup` as the form for additional components. Existing HYDROLIB-core issue #127 concerned generating an empty `control` element and was fixed separately; no matching open issue or pull request was found.

**Scope**: make `Parallel.startGroup` optional while keeping `start` required, and add a regression test that parses a one-component parallel control without changing existing explicit `startGroup` behavior. The d3dplot adapter must continue to use `DIMR(path, recurse=False)` and select the `dflowfm` component.

**Status (2026-10-28)**: included in open PR [Deltares/HYDROLIB-core#1278](https://github.com/Deltares/HYDROLIB-core/pull/1278). Its local SonarCloud follow-up is commit `69096c17`, not yet pushed. The combined local suite passes (3,350 passed, 10 skipped, 2 xfailed); the 70 DIMR tests pass, and read-only r209 sub-run 0 DIMR resolution plus MDU/`.mor`/`.sed` parsing succeeds in 0.390 s. No project inputs are modified. WP 1.5 project checks also pass; its d3dplot commit remains.

**Done when**: HYDROLIB-core's DIMR tests pass; d3dplot resolves the r209 DIMR MDU with the local fix; the synthetic one-component DIMR case passes; §0.1 and `docs/upstream.md` record the local branch and commit. The upstream contribution and WP 1.5 validation are complete locally; the d3dplot WP 1.5 commit remains.

### 14.3 Plan: external DIMR component libraries

**Finding (2026-10-26)**: while implementing WP 1.6, parsing the Rijn `dimr_config.xml` fixture with HYDROLIB-core's `DIMR(path, recurse=False)` fails when it reaches the valid `FBCTools_BMI` real-time-control component. The current discriminated union accepts only `rr_dll` and `dflowfm`, even though this configuration also contains the FM component discovery must select (§5.5). The rejection was reproduced with a minimal local regression fixture; no project input was modified.

**Scope**: update HYDROLIB-core's DIMR component model so valid non-FM library identifiers can be retained as generic components, while preserving the specialized `dflowfm` and `rr_dll` parsing and validation. Add a regression test with an external component before a `dflowfm` component. d3dplot must continue to select the FM component through HYDROLIB-core rather than adding an XML parser workaround.

**Status (2026-10-28)**: included in open PR [Deltares/HYDROLIB-core#1278](https://github.com/Deltares/HYDROLIB-core/pull/1278); local SonarCloud follow-up `69096c17` is not pushed. The integrated local suite passes (3,350 passed, 10 skipped, 2 xfailed), and the DIMR tests pass (71). WP 1.6 is complete locally on `feat/simulation-discovery`; its 51-test CI-eligible suite passes, and read-only r209 discovery found 195 sub-runs and 8,580 maps without issues in 99.283 s. Read-only on `p:\`.

**Done when**: the upstream regression test and DIMR suite pass; d3dplot discovers the FM component in the multi-component synthetic case; the combined HYDROLIB-core suite and WP 1.6 checks pass; `docs/upstream.md` and §0.1 record the local branch and status.

---

## 15. Implementation plan

### 15.1 Phase 0: done

* Plan (this document), licence, repository.
* Synthetic SMT generator with self-check and variants.
* Exploration of the real case (§5).
* Maas land boundary recreated as `.ldb` (D45).

### 15.1a HYDROLIB-core contribution (prerequisite of WP 1.5)

| WP | Content | Done when |
|----|---------|-----------|
| 0.1 | HYDROLIB-core PR 1 on a local branch: 6 `[sediment]` keywords + 3 `ResearchGeometry` keywords (§14.1, steps 0–6; step 7 when access exists) | §14.1 "Done when"; `ResearchFMModel` loads the `r209` MDU locally |
| 0.2 | Optional follow-up HYDROLIB-core release containing PR 1 | No longer required for d3dplot distribution: the direct dependency was removed in WP R.10 before `d3dplot` v0.2.0 was released. PR 1278 remains optional upstream work |

### 15.1b HYDROLIB-core removal (D121, done)

Goal: d3dplot imports no `hydrolib` module at runtime, in tests or in tools. Model input is read by d3dplot's own read-only readers, with the same results as HYDROLIB-core on the baseline (WP R.1). Writes stay inside `output.root` and the cache folders; no input is touched (§7.17).

Order: R.0 gates everything. R.1 must be complete before R.2–R.9 are merged. R.2, R.4, R.5, R.6 and R.7 are independent of each other; R.3 needs R.2 and R.4; R.8 needs R.2; R.9 goes with R.3. R.10 needs R.2–R.9; R.11 and R.12 follow R.10. One WP per branch (§15.8).

| WP | Content | Done when |
|----|---------|-----------|
| R.0 | Answer §17 Q1–Q3; set D122 and D123 to A | Decisions recorded in §2 |
| R.1 | Baseline written once with HYDROLIB-core (script in `tools/`, deleted in R.10, not in CI). Inputs: the local models in `data_local/` (synthetic FM/SMT cases, `fm`, `maas`; r209 and Rijn removed from scope, v7.39). Output to `data_local/hydrolib_baseline/` as JSON: `MduInfo` fields, `.mor`, `.sed`, `.sub`, DIMR dflowfm component, `.pli`/`.pol`/`.ldb` object count and point hash, and the V-MDU-001/002 messages with locations | Baseline files exist; only a summary without project data is committed |
| R.2 | Native INI reader `model_input/ini.py` (replaces `Parser.parse_as_dict`): sections, `key = value`, comments, repeated sections as lists, case-insensitive keys, encoding and BOM, as HYDROLIB-core parses them (read `hydrolib/core/dflowfm/ini/parser.py`) | Same dict as the baseline for the MDU, `.mor` and `.sed` files; tests for comments, repeated sections and `"10   [-]   comment"` values. **Done (v7.38):** 269 of 269 local INI files equal the baseline (temporary `tools/hydrolib_parity.py`, deleted in R.10); 0.09 s total; BOM stripped (approved, D122); `tests/test_ini.py` |
| R.3 | Native MDU reader `model_input/mdu.py` for `[time]`, `[output]`, `[geometry]`, `[sediment]`, `[physics]` and `[processes]` with the defaults of HYDROLIB-core (read from `hydrolib/core/dflowfm/mdu/models.py`, not from memory); paths resolved by `paths.py` | `MduInfo` equals the baseline for every baseline MDU; unknown sections and keywords are accepted (D123), only structural errors and unparseable known values fail. **Done (v7.42):** 194 of 194 MDU values equal the HYDROLIB-core oracle (`data_local/hydrolib_baseline/mdu_values.json`); `r001` (`[model]`) is accepted, the approved D122 difference. `tests/test_mdu.py`; two V-MDU-001 tests in `tests/test_model_input.py` that asserted the old rule were changed to D123. The `.dia` notes for unknown keywords need the R.4 keyword list and are open |
| R.4 | Keyword module `model_input/mdu_keywords.py` generated by a `tools/` script from the official `mdu.json` at a pinned commit (D123): section, keyword, type, deprecated flag | All keywords of the r209 MDU (13 rejected by `FMModel`, §14.1) are accepted; the generator reproduces the file; the licence basis is recorded (D123). **Done (v7.45):** `tools/generate_mdu_keywords.py` pins `fe15f64…` (blob `3a57da78…`); `--check` reproduces `model_input/mdu_keywords.py`; the module imports `normalise_key` from `ini.py`. Unknown and deprecated keywords give `.dia` notes (D123, V-MDU-003). Parity 194/0 (`r001` approved, D122). The Rijn MDU's 3 keywords are not identified in the plan and are not tested |
| R.5 | Native DIMR reader `model_input/dimr.py` on `xml.etree.ElementTree`: `component` with `name`, `library`, `inputFile`, `filepath`; the `<parallel>` handling of §14.2 | Same dflowfm component and same `NoDflowFMComponentError` and `MultipleDflowFMComponentsError` as the baseline; synthetic and local `fm` files. **Done (v7.40):** 56 of 56 DIMR records equal the baseline (temporary `tools/hydrolib_parity.py`, deleted in R.10); the one rejected baseline file (`creationDate`) is accepted (D122); `tests/test_dimr.py` |
| R.6 | Native Tekal reader `model_input/polyline.py` for `.pli`, `.pol` and `.ldb`: object names, metadata lines, finite points and at least two points (D116); used by `variables/line_crossings_cache.py` and `plotting/views/decorations.py` | Same point arrays and counts as the baseline for synthetic files and the Maas `.ldb` (174 220 polylines, 2 343 057 points); read time no worse than 22 s. **Done (v7.40):** 5 of 5 polyline files equal the baseline (0 mismatches); Maas `.ldb` read 4.4 s (was 22 s); `tests/test_polyline.py` |
| R.7 | Native `.sub` reader `model_input/substance.py`: `rcdectr` parameters, positive-value rule (v7.25) | Same `SubstanceInfo` and validation errors as the baseline. **Done (v7.40):** the baseline has no `.sub` file, so parity uses 25 synthetic cases: parsed `(name, value)` lists and failure outcomes equal HYDROLIB-core (`tools/hydrolib_sub_parity.py`, deleted in R.10); RcDecTR messages kept; the read-error prefix "HYDROLIB-core could not read" is removed (D122 wording change); `tests/test_substance.py` |
| R.8 | `.mor` and `.sed` readers (`morphology.py`, `sediment.py`) on R.2; `optional_float` rules unchanged (first token; trailing values rejected unless they start with `[`) | Values equal the baseline; existing tests pass without change to their expected values. **Done (v7.41):** docstrings in `morphology.py` and `sediment.py` updated; 74 of 74 `.mor` and `.sed` files equal HYDROLIB-core's raw INI dict (`Parser.parse_as_dict`, the only HYDROLIB oracle, as HYDROLIB-core has no morphology or sediment model). The semantic values in the baseline come from d3dplot's own readers, so they guard against regressions only; they are not a HYDROLIB check |
| R.9 | Path handling with `paths.py` (D88): Windows and Linux separators in MDU and DIMR paths; replaces `FilePathStyleConverter` and `PathStyle` | Baseline paths resolve identically; tests for `..\` and `../`. **Done (v7.44):** `paths.model_text_to_path` converts `\` to `/` on POSIX only (Windows `Path` accepts both); used by the MDU input, output and `.mdf` paths and the DIMR `workingDir`/`inputFile`. `FilePathStyleConverter` and `PathStyle` are not in the current code. 194 of 194 MDU values still equal the oracle. `tests/test_paths.py` (30 targeted tests pass with `test_mdu.py` and `test_dimr.py`) |
| R.10 | Switch and remove: every `hydrolib` import and every `# type: ignore[import-untyped]` for hydrolib removed from `src/`, `tools/` and `tests/`; `hydrolib-core` removed from `pyproject.toml` and `tools/synthetic_smt/requirements.txt`; `tools/synthetic_smt/verify.py` self-checks use an independent minimal reader, not the d3dplot reader, so the check is not circular; baseline script deleted; guard test sets `sys.modules["hydrolib"] = None` and runs the model-input readers and `d3dplot info` on the synthetic case; dfm_tools paths are exempt because dfm_tools imports HYDROLIB-core (§17 Q1 option c) | `grep` for `hydrolib` in `src`, `tools` and `tests` finds no import; guard test passes | **Done (v7.46):** `tools/hydrolib_*.py` and `tools/mdu_*.py` deleted; `verify.py` uses minimal MDU, DIMR and Tekal readers (its checks passed in the synthetic fixture); `hydrolib-core` removed from `pyproject.toml`, `uv.lock` (2 lines, still a transitive dependency of dfm_tools) and `tools/synthetic_smt/requirements.txt`; the HYDROLIB integration-branch step removed from `.github/workflows/ci.yml`; `tests/test_no_hydrolib.py` passes. The remaining `hydrolib` mentions are design-reference docstrings and comments, and `tools/synthetic_smt/README.md` (R.12) |
| R.11 | Verification: regenerate the synthetic case (`tools/synthetic_smt/generate.py --force`); CI-eligible suite; ruff; mypy; strict MkDocs; MDU parse of the local `fm` and `maas` models; `d3dplot info` on the synthetic case; timings before and after (`time.perf_counter`) for the local MDU, the Maas `.ldb` and `d3dplot info` (§7.22), recorded in Appendix B | All pass; timings stated in the PR. **Done (v7.47):** all pass; timings in Appendix B v7.47 |
| R.12 | Documentation and guidance: `docs/model-input.md`, `docs/upstream.md`, `docs/releasing.md`, `tools/synthetic_smt/README.md`; `AGENTS.md` (the "Reuse before writing code" rule and the HYDROLIB-core line of the module list); `.github/instructions` and the `upstream-contribution` skill where they name HYDROLIB-core as the model-input reader; §0.1, §0.3 (the `uv pip install` line drops `-e c:\checkouts\HYDROLIB-core`; HYDROLIB-core comes from PyPI through dfm_tools, §17 Q1 option c), §0.4, §6.1, §14, §16, §17, Appendix B | No file says d3dplot reuses HYDROLIB-core for model input; `docs/upstream.md` states that PR #1278 is not a release blocker. **Done (v7.47)** |

### 15.2 Phase 1: foundations

| WP | Content | Deliverables | Done when |
|----|---------|--------------|-----------|
| 1.1 | Repository skeleton | `pyproject.toml` (deps §6; extras `tiles`, `movies`, `dev`, `docs`), `src/d3dplot/__init__.py`, ruff/mypy/pytest config, pre-commit, CI workflow, MkDocs skeleton, `CONTRIBUTING.md`, `CHANGELOG.md`, commitizen | `uv pip install -e .[dev]` works; CI green on Windows + Linux with a smoke test; docs build |
| 1.2 | Synthetic case as a test fixture | `tests/conftest.py`: session fixture adding `tools/synthetic_smt` to `sys.path` and generating into `tmp_path_factory`; marker `requireslocaldata` | Integration tests can use `synthetic_case` |
| 1.2a | **Plain FM variants in the generator** (§13.3): `fm_partitioned` (one MDU at the root with `dimr_config.xml`, output in `DFM_OUTPUT_<stem>/`, 3 partitions, ~40 map times so that time blocks are exercised), `fm_single` (non-partitioned, `OutputDir` set explicitly), both without `smt.yml`; expected time axis and SMB statistics | Discovery classifies them as FM with one sub-run; the same tests as for SMT pass on them |
| 1.3 | Configuration | Built-in `config/*` models (nested `times` and shared `map.render`, D57–D59), YAML IO, `--set` overrides, resolved-config writer, JSON schema; plugin config support deferred to the analysis registry | Round trip YAML ↔ models; unknown keys rejected; schema exported |
| 1.4 | Validation framework | `validate/report.py`, `validate/checks/config.py`, V-CFG-001..004, text/JSON output, static configuration checks | Each code has a test; reference selection, duplicate labels/output roots, and effective x/y limit row counts are reported |
| 1.5 | Model input | Native read-only `model_input/*` readers for MDU/INI, `.mor`, `.sed`, DIMR, polyline, and substance files; see §15.1b | Synthetic model inputs and the local FM/SMT cases are covered by the native-reader tests; HYDROLIB-core is not a d3dplot runtime dependency |
| 1.6 | Discovery | `simulation/discover.py`, `subrun.py`, partition file discovery, V-SIM-*, V-OUT-001..003; bounded thread-based validation for large SMT cases (D61) | All synthetic SMT and plain-FM variants classified correctly; 51 CI-eligible tests pass; read-only r209 discovery of 195 sub-runs/8,580 map files completes in <2 min |
| 1.7 | Status | `simulation/status.py` (`.dia` tails), path-level status inspection, stale-time configuration, JSON/CSV serializers | Synthetic SMT/plain-FM states are correct, including `not_started`; corrupt counts stay unknown until WP 2.2. Read-only r209 is `finished` with no issues; bounded status scan is 27.371 s (433.548 s serial baseline) |
| 1.8 | Store | `store/layout.py`, `guard.py`, `atomic.py`, `fingerprint.py`; input-snapshot test helper | Guard refuses unmarked or forbidden roots; atomic writes tested |
| 1.9 | Labels | `labels/*` + CSVs seeded from Matlab | en/nl/es complete; templates; units |
| 1.10 | Variables | `variables/registry.py` with metadata for every v1 raw/derived quantity, canonical names, aliases, NetCDF candidates, dimensions, units, label keys, and V-VAR-001 suggestions | Alias/candidate lookup and unknown-name suggestions are tested; generated `docs/variables.md` matches the registry |
| 1.11 | CLI part 1 | `d3dplot` entry point and `python -m d3dplot`; `info`, `variables`, `schema`, `validate`, and `init`; `docs/cli.md` | Commands run on synthetic SMT/plain-FM cases; JSON/text shapes, V-VAR errors, raw header availability, schema, and no-overwrite starter config are tested |

The WP 1.2a generator and expected-output deliverables are implemented; their discovery acceptance passes with WP 1.6.

### 15.3 Phase 2: model output engine

| WP | Content | Done when |
|----|---------|-----------|
| 2.1 | Inspect phase: sub-run 0 partition identity, one merge plan + `grid.nc`, all-sub-run time metadata + `times.nc` (§7.6, §9.3), guarded cache persistence, `inspect` CLI, and validation integration | Synthetic scattered values equal dfm_tools; cache reuse without metadata rescanning, coordinate fallback, corrupt time metadata, and first-sub-run grid reuse are tested; (local) `r209` merge plan built |
| 2.2 | Face and edge `MapReader`, edge merge plan (D67), quality checks, `times.nc`, `TimeAxis` (merge, duplicates, tz, selection, matching) | Implemented and tested on local synthetic data: all nine expected `time_axis.csv` rows reproduced; face/edge values scatter to the checked grids; boundary duplicates, corrupt-partition policies, V-OUT-030/031/032/033 and V-TIME-* covered. P-drive acceptance remains deferred per D65 |
| 2.2a | **Quantity engine** (§7.9a): raw/derived registry, dependency resolution, read-once memory cache, grid geometry in `grid.nc`, use the edge merge plan from WP 2.2, and all 2D quantities marked "v1" in the catalogue of §7.9a (Froude, specific discharge, energy head, Shields number, velocity direction and vector, water-level rate, vorticity, stream functions, total sediment thickness, thresholded morphological active area, sediment transport magnitude (per fraction and summed), bed-load transport magnitude, mean grain sizes, grain-size percentiles); entry point `d3dplot.quantities`. **Generator extension**: the synthetic case gets `mesh2d_ucx`/`ucy` and `mesh2d_u1` (edges) with an analytic vorticity, `mesh2d_czs`, `mesh2d_thlyr`, `mesh2d_sxtot`/`sytot` and `mesh2d_sbcx`/`sbcy` per fraction, and `.sed` diameters and `RhoSol` (one fraction with a different value, to test per-fraction densities); the MDU gets `Ag = 9.813` and `Rhomean = 1000` (as the real runs), plus expected values | Local synthetic acceptance: every raw input is read once per (sub-run, time) when shared; all v1 quantities match hand-computed/analytic values, including vorticity across partition boundaries; the configurable active-area threshold follows the Matlab `Ltot_thres` default and comparison rule; missing dependencies report V-VAR-002 with the quantity chain. Direct-NetCDF acceptance on r209 and Rijn `D16000` remains deferred per D65 |
| 2.2b | **3D quantities and sampling protocol** (§7.9a, §7.9b, D54, D55, D111): layer dimension in `VariableSpec`, `zw`/`zc` (read or dfm_tools `reconstruct_zw_zcc`), vertical selections (`depth_average` with `z_range`, `elevation`), `velocity_magnitude_layer_mean`, `chloride_mass` (`sal2cl`), residence times (`.sub` with HYDROLIB-core `SubstanceModel`); the `Sampling` protocol with `GridSampling` only (§7.9b, D55). **Generator extension**: a 3D variant of the plain FM synthetic case (sigma layers; `mesh2d_ucmag` per layer, `mesh2d_sa1`, `mesh2d_cTR1`/`mesh2d_dTR1`, `mesh2d_flowelem_zw`/`zc`; a `.sub` with `RcDecTR1`), with analytic expected values | **Implemented locally:** 3D callbacks, vertical reductions, sampling fingerprint/plan tests, `.sub` metadata loading, and the `fm_3d` synthetic plain-FM analytic acceptance pass; line sampling remains deferred to PRF |
| 2.3 | Execution: tasks, planner (one `ProcessTask` per simulation × sub-run for all analyses, D27), fingerprints and skipping, serial/process executors, worker init, logging queue, run summary, **diagnostic file** (D41), sharding | Parallel-equivalence and resumability tests pass; the `.dia` of a synthetic run lists the selected times, the resolved duplicates and the masked corrupt outputs of `corrupt_partition` |
| 2.4 | **Project stages and analysis registry**: native `prepare`, `status`, `clean`, `process`, and `run`; built-in and config-only plugin registry; internal `execution/project.py` and `execution/project_runner.py`; reprocess/executor/shard overrides; multi-simulation planning; native map2d/river-km/map1d dispatch; compatibility-wrapper retirement | Native built-in processing across multiple simulations, fingerprint-aware cache planning, serial/process execution, deterministic sharding, failure diagnostics, plugin validation/schema support, and compatibility-wrapper delegation pass focused synthetic tests; plugin runtime handlers and SLURM submission remain deferred |

Per D65, use generated local cases for development, automated tests, and performance work; retain the real r209 and Rijn acceptance cases as a final read-only gate after local implementation is complete. Any run that reads P-drive inputs must direct generated output to a local `output.root`.

### 15.4 Phase 3: `map2d`

| WP | Content | Done when |
|----|---------|-----------|
| 3.1 | Process through the quantity engine (raw and derived quantities, selections, files §9.5) | Implemented and locally validated: the synthetic integration test verifies `water_depth`, `froude_number`, `vorticity`, selected `d50`, and `water_level_rate` cache values/metadata, plus V-VAR-005 for retained extra dimensions |
| 3.2 | Plot from persisted map2d caches: **common finalisation** (§7.14a: style, language, hooks with `hooks_mode`, metadata, guarded writer), **shared views** (§7.14b: `MapView`, `ExtentSet`, draw-once templates, fingerprinted visible-face subsets, polygon/raster/auto render modes, comparisons incl. regridding, naming) | Synthetic tests cover polygon/raster rendering, time and simulation comparisons with regridding, effective figure settings and `days_since` limits, fresh-figure hook isolation by default plus explicit per-image snapshots, pixel-identical `--fresh-figures`, extent-cache and figure-cache reuse, and V-PLOT-001/002. Map decorations and overlays remain WP 3.3 |
| 3.3 | Overlays: `.ldb` (HYDROLIB-core `PolyFile` + guarded cache), river-km labels, background tiles (contextily + persistent cache, D42) | Implemented and locally validated: synthetic tests cover `.ldb` parsing/cache reuse/clipping and input snapshots, independent river-km label/window files, provider attribution and offline reuse/fallback, and V-LDB-001/V-RKM-001/V-ENV-001/002; tile fetches are stubbed, with no network in CI |
| 3.4 | Map measurements: catalogue, rasters (VRT, factor, mosaic, resampling), polygons (filters, id matching), differences, panel, `color_limits_from_measurements` | Implemented and committed on `feat/map2d-measurements` (`6da45e8`): cross-platform catalogue/source paths and naive-time offsets; CSV/YAML catalogue metadata and fingerprints; raster windows and nearest-neighbour alignment; polygon filters and deterministic difference matching; side-by-side value/time-difference panel; measurement-driven limits. Synthetic acceptance covers time tolerance, cm factor, shifted raster grid, shuffled polygon IDs, and no measurements on simulation differences |
| 3.5 | Provenance, `replot`, `plot --set`, movies | Implemented locally on `feat/map2d-provenance`: ordered/grouped atomic MP4 output and fingerprinted reuse; guarded `run_<timestamp>.yaml`/`latest.yaml` with replayable absolute paths and effective defaults; cache-backed `plot` from a YAML or output directory, including repeated `--set`; PNG provenance selectors and single-figure `replot`. Tests verify directory replay/cache reuse, pixel-identical replot, only the requested figure being rewritten, invalid metadata V-PLOT-005, and actual MP4 encoding. All 218 CI-eligible tests and local quality checks pass. A two-frame synthetic cache takes 0.910 s for fresh plotting, 0.517 s for full cache reuse, and 0.757 s for single-figure replay; optional encoder failures use V-ENV-001/V-PLOT-004 |

### 15.5 Phase 4: `river_km_statistics`

| WP | Content | Done when |
|----|---------|-----------|
| 4.1 | Shared river-km reader and packaged providers (Rijntakken/Maas/generic), branch resolution, irregular-centre edges and lengths, bend cutoffs, interpolation, angles, cut lines, segment polygons, and geometry validation | Implemented and locally validated on `feat/river-km-providers`: property tests; Rijntakken track tables and Maas transition; generic branch ambiguity, duplicate/range failures, and synthetic coordinates/polygons match hand-computed results. All 247 CI-eligible tests, strict mypy (79 files), strict MkDocs, changed-file Ruff/format, and diff checks pass |
| 4.2 | Region loading and membership, segment assignment, coverage/overlap checks, and plot-ready diagnostic results (D75); in-memory calculation core only (D77) | `cells_per_segment_250m.csv` reproduced; boundary, hole, multipart, overlap, and coverage cases tested |
| 4.3 | Implemented locally on `feat/river-km-statistics`: guarded `.rkm` input and region/segment geometry caches; shared-`ProcessTask` quantity-engine processing (including derived quantities); float64 segment statistics stored as float32; tested post-processing kernels (slope, × width, region differences, relative simulation differences, cumulative values and time averages) | Every row in both synthetic simulations' `smb_*.csv` files across all exact regions matches at float32 precision, including NaN/Inf masking; the joint M2D+SMB test reads `mesh2d_mor_bl` once per selected time; component labels come from `.sed`; flow width is stored and verified |
| 4.4 | Plots on the shared views: profile/space-time/time-series views, groupings, region groups, `x_limits`, **lines vs stacked areas** for multi-component variables (`display`), **diagnostic maps** `segment_map` (full model + windows along km) and `segment_membership` on `MapView`; hooks through the finalisation | Pytest-mpl baselines for stacked-area and date-formatted space-time figures; synthetic acceptance covers all five views, x-limits, time averages, hooks, fresh-render pixel identity, numeric simulation differences, and diagnostic maps with D78 membership bounds |
| 4.5 | Profile measurements: guarded per-variable `.mat` v5/v7 → NetCDF conversion and cache, fixed-offset time interpretation, Matlab-compatible nearest-time/profile and nearest-km/time-series matching, explicit region-difference measurements, and plotting hooks/fingerprints | Implemented and locally validated on `feat/river-km-measurements`; synthetic conversion, matching, time-difference overlays, simulation-difference omission, region-difference overlays, hook context, input immutability, and guarded no-overwrite CLI conversion pass focused tests; the 283-test CI-eligible suite passed before the final test-only regression additions |
| 4.6 | Shared sediment-class component aggregation; `fraction_grouping` config for affected variables, grain-size limits and labels; post-statistic SMB grouping, stable cache selection identity, `.dia` choice reporting, configuration docs and synthetic tests | Hand-computed boundary/empty-class tests pass; synthetic SMB cache contains post-statistic class sums and configured labels; cache reuse and plot loading resolve the grouping key; quality checks pass |

### 15.6 Phase 5: hardening and v1.0

| WP | Content |
|----|---------|
| 5.1 | Incomplete; the investigation branch was merged into `main` at `4b88447`. `d3dplot info` took 337.905 s; end-to-end validation remains unverified. Bounded sub-run metadata inspection reduced an eight-sub-run read-only sample from 59.704 s to 42.830 s with identical results. No P-drive writes occurred. Complete the coordinate-matched value/visual/SMB checks and performance targets (§13.4, §7.22) |
| 5.2 | Implemented and locally validated on `feat/matlab-comparison`: coordinate-matched bed-level and derived-specific-discharge maps, plus all eight SMB statistics for both simulations; generated current-version references in a new local case without replacing the original |
| 5.3 | Implemented and locally validated on `feat/slurm-stub`: guarded, single-node SLURM array-template generation (`slurm write`), write-free `--dry-run`, zero-based stable-shard mapping and user documentation. Submission and execution remain deferred; the template checks for the not-yet-integrated `d3dplot run` command and exits explicitly until it exists |
| 5.4 | Implemented and locally validated on `feat/user-documentation`: user guide, reference index, Matlab migration guide, synthetic plot gallery, and three user-facing skills packaged under `d3dplot/skills/`; workspace developer skills remain separate |
| 5.5 | Release v1.0 on **PyPI** as `d3dplot` (D44): tag-triggered GitHub Actions build of sdist + wheel, TestPyPI canary, final-version PyPI Trusted Publishing (OIDC; no tokens), and GitHub release with the matching changelog section. Locally implemented on `feat/pypi-release`; all publication jobs are gated by D84. **Not releasable until WP 0.2 is released**, the dependency minimum is updated, and the trusted-publisher environments are configured |

### 15.7 Later

| WP | Content | Done when |
|----|---------|-----------|
| 6.1 | **M1D analysis** (§8.3): branch-chain extraction, distance and optional river-km coordinates, quantity-engine sampling, cached one-dimensional values, profile/space-time/all-times views, shared comparisons and measurements, `LineView`/`SpaceTimeView` draw-once templates, finalisation, diagnostics, and YAML schema/configuration support. Use `c:\dummy\matlab\main_plot_01.m` as the first testcase with read-only simulation `p:\dummy-project\06_simulations\03\r003`; all generated output goes to a local `output.root`. | Synthetic branch-chain fixtures reproduce hand-computed coordinates and values; unit/integration tests cover all active Matlab M1D settings, comparisons, missing branches, time matching, cache reuse, fresh-figure identity, hooks, and `.dia` choices; the supplied testcase validates read-only on the P-drive and writes only locally |

**WP 6.1 status:** implemented and locally accepted with the supplied YAML testcase; the map1d cache naming, datetime axes, measurements, comparisons, river-km coordinates, limit sets, hooks, and reprocess behavior are covered. Cross-analysis orchestration is implemented under WP 2.4; plugin runtime handlers remain deferred (§0.4).

| 7.1 | **PRF phase 1** (§7.9b, D114, D115): `LineSampling` core in the quantity engine. Intersects a polyline with the faces once through xugrid `intersect_edges`, caches the plan per fingerprint, and gathers values per time with `np.take`. Cartesian grids only. Later phases: `profile` analysis with `LineView`/`SpaceTimeView`, section quantities, vertical sections (`SectionView`) | Hand-computed crossings and lengths on a square mesh; one `intersect_edges` call across times; fingerprint changes with the polyline and topology; values keep trailing layer dimensions; mismatched plans and value shapes are rejected. Implemented locally (`tests/test_line_sampling.py`, quantity-engine tests pass) |
| 7.2 | **PRF phase 2** (§7.9b, D116): `.pli` polylines read with HYDROLIB-core `PolyFile`; the crossing indices of a polyline are computed once and persisted in `cache/geometry/line_crossings_<fp>.nc` (float64, atomic, fingerprinted), then registered with the engine for every time and variable of the task. The topology reader from `grid.nc` (D117) is implemented; the `profile` analysis is still open | Round trip of `.pli` objects; bad or single-point polylines and missing files are rejected; cache miss then hit with one computation; one plan reused across times and variables; a changed polyline gives a new cache file; fingerprint mismatch and corrupt files raise; grid topology reproduces `mesh2d_flowelem_ba` on the synthetic case. Implemented locally (`tests/test_line_crossings_cache.py`, `tests/test_line_topology.py`) |
| 7.3 | **PRF profile process core** (§7.9b, D118): `analyses/profile/config.py` (`ProfileConfig`: `lines`, `variables`, `views`, `times`, `comparisons`, `hooks`, `figure`) and `analyses/profile/process.py`: one `QuantityEngine` pass per (line, time) with `LineSampling` and layer selection for section quantities; per-(line, variable, time) fingerprinted cache files under `cache/data/profile/` | Config rejects missing `.pli` polyline names, duplicate line names and empty lists; section values keep the layer axis (checked by hand on the square mesh); the cache is written once and reused, and a fingerprint mismatch raises; one crossing computation for all times and variables (counted with monkeypatch). Implemented locally (`tests/test_profile_process.py`, `tests/test_profile_config.py`, `tests/test_section_view.py`) |
| 7.4 | **PRF profile stage and plots** (§7.9b, D118, D119): stage in `analyses/profile/stage.py`, `LineView`/`SpaceTimeView` profile and space-time figures, `SectionView` for vertical sections, runner dispatch (`_process_profile_analyses`), registry entry. Open: fingerprint figure reuse under `if_changed` and benchmark of the crossing cache | Stage, plots, runner dispatch, CLI `plot` dispatch and `init` starter implemented locally; the process stage writes caches only and the plot stage renders from them (D119 (7)). End-to-end tests on the synthetic case cover cache-only plotting, profile, space-time and `fm_3d` section figures, and replot-never (`tests/test_profile_stage.py`). Partly done |
| 7.5 | **HIS analysis** (§8.4, D132): readers for FM `*_his.nc` and trih (`simulation/his.py`, NEFIS via `simulation/nefis.py`), `his` config, cached station series, `LineView` figures, `value` and `difference_simulation`, registry and runner dispatch, CLI `plot` dispatch, V-HIS-001 to V-HIS-004. Phase B: layers, `all_stations` figure, CSV `time_series` measurements, filtering. Phase C: convergence and x-t along river km, after the Matlab definitions are read | Phases A to C implemented locally (not yet committed). Done when: synthetic FM and trih fixtures give station figures and a simulation difference that match the source values; the local trih file (`data_local/d3d4`) is read and its station names match `NAMST`; `ruff`, `mypy` and `pytest -m "not requireslocaldata"` pass |

**WP 7.1 status:** phase 1 implemented locally. **WP 7.3 status:** implemented locally (D118). **WP 7.4 status:** stage, plots and runner dispatch implemented locally (D119); the open items above remain.

**Other later analyses**: **PRF** (reading along a line, D55: `.pli` reading, section quantities, `profile` analysis, `SectionView`, §7.9b; the core is WP 7.1); HFM and GRD analyses; HIS `difference_time` (D132(7), open); 3D-specific views (vertical profiles, vertical sections); `morphodynamic_celerity` with a port of ECT (D54); Delft3D4; more figure formats; full SLURM support; MAT v7.3 measurements; model − measurement maps.

### 15.8 Working conventions for implementation sessions

* One work package per branch and pull request, with tests and docs. Conventional commit messages with the Copilot trailer (§0.2).
* **Completion gates use only data available to everyone**: synthetic case, unit fixtures, dfm_tools sample data. Checks marked "(local)" in the tables need P-drive data or the user's Matlab results. They are run when available and reported, but they never block a work package.
* External behaviour (dfm_tools merging, HYDROLIB-core parsing, rasterio windows) is covered by tests on the synthetic case. Where a behaviour cannot be generated (e.g. a specific D-Flow FM quirk), a minimal NetCDF fixture is written by a helper in `tests/fixtures/`.
* Keep this document current: decisions in §2, status in §0.1, new findings in §3/§5.
* Never weaken a validation rule to make a test pass. Fix the cause or record a decision.

---

## 16. Risks

| Risk | Impact | Mitigation |
|------|--------|-----------|
| Network-drive I/O dominates run time | Slow runs | Merge plan; per-sub-run tasks; worker count tuned by `d3dplot benchmark`; `output.root` on a local disk |
| More kinds of corrupt or odd real output | Wrong results or crashes | Quality checks (§7.6), policies, synthetic variants for every new case found |
| Differences from Matlab (face centres, time selection, mosaics) | Acceptance disputes | Document every intended difference (§4, D17, D25); coordinate-based comparison |
| Upstream API changes (dfm_tools, xugrid) | Breakage | Pin minimum versions; adapters; CI against latest |
| Keywords from newer kernels are missing from the V-MDU-001 list (D123) | False V-MDU-001 errors on valid MDUs | Keyword list generated from the official spec at a pinned commit (WP R.4); V-MDU-001 names the keyword; regenerate per kernel release |
| dfm_tools keeps HYDROLIB-core installed (§17 Q1) | HYDROLIB-core stays in the environment | Direct dependency removed (D121); upstream dfm_tools change or documented transitive dependency |
| Native readers differ from HYDROLIB-core on edge cases (D122) | Wrong values or missed errors | Exact comparison with the WP R.1 baseline; every difference listed in D122 and approved by the user |
| Large grids are slow to plot | Slow plots | Visible-face subsets, raster mode |
| Windows path length, permissions on shared drives | Failed writes | V-OUT-040/041; short names; `output.root` |
| Offline machines (tiles) | Missing backgrounds | Tiles optional; persistent contextily cache, shareable (D42); V-ENV-002 |
| Scope creep beyond v1 | Delay | Plugin architecture; v1 scope fixed (§1.3) |

---

## 17. Open questions

**Decisions for the HYDROLIB-core removal (D121, v7.37; WP R.0). Answered by the user:**
* **Q1 dfm_tools.** `import dfm_tools` imports HYDROLIB-core (`dfm_tools/__init__.py` imports `dfm_tools/hydrolib_helpers.py`, which imports `hydrolib.core`). Options: (a) make that import lazy or optional in dfm_tools (upstream, skill `upstream-contribution`; recommended); (b) stop d3dplot from importing dfm_tools and replace `open_partitioned_dataset`, `reconstruct_zw_zcc`, `get_Dataset_atdepths`, `polyline_mapslice` and `plot_coastlines` (large); (c) keep HYDROLIB-core as dfm_tools' transitive dependency and remove only the direct one (fastest, but HYDROLIB-core stays installed). **Answer: c.** d3dplot imports no `hydrolib` module itself; HYDROLIB-core stays installed as dfm_tools' transitive dependency. The R.10 guard test therefore exempts dfm_tools paths.
* **Q2 V-MDU-001 keywords.** Options: (a) generate the list from `Deltares/Delft3DFM.File.Specifications`, `specifications/dflowfm/mdu.json`, at a pinned commit (recommended, after a licence check of that repository; D123); (b) maintain the list by hand in d3dplot (drift risk); (c) warn only, with no unknown-keyword error (weakens V-MDU-001; needs your explicit consent under AGENTS.md). **Answer: a.** The licence check of the spec repository is still to do (WP R.2).
* **Q3 PR #1278 and WP 0.1/0.2.** Keep as optional upstream work (recommended) or close it. WP 0.2 (the release pin) is not needed by d3dplot after WP R.10. Either way, neither blocks the removal. **Answer: keep as optional upstream work.**

**Answers for WP R.2 (user, v7.38):**
* **DIMR `creationDate`.** Read it; do not reproduce HYDROLIB-core's failure on `27-Jan-2023 17:21:58` (approved difference, D122).
* **`[model]` MDU section.** Accept it; keywords come from `mdu.json` (R.4, D123).
* **UTF-8 BOM.** Strip it (approved difference, D122).
* **Obsolete and unknown MDU keywords (user, v7.38).** Accepted, so old simulations process. Obsolete keywords keep their value and write a `.dia` note; unknown keywords keep the raw key and value and write a `.dia` note. Only structural errors stay hard errors (D123). Reason: HYDROLIB-core is too strict for old runs, and the upstream PR (Deltares/HYDROLIB-core#1278) is not accepted because the maintainers do not want to accept obsolete flags.
* **Baselines (user, v7.39).** Remove the r209 and Rijn baselines; use the local models in `data_local/` for WP R.1 and R.11 checks. The r209 and Rijn acceptance runs (§13.4, §13.4a, D65) are not baselines and are unchanged.
* **Commits.** Commit on topic branches, one per work package, with conventional commits and the Copilot trailer; nothing is pushed.

**Open, to deal with later:**
* **Figure folder collisions in map1d and map2d.** Two map1d analyses with the same variable, chain, comparison and view write to the same folders, so they overwrite each other silently when they differ in `grouping`, `river_km`, `measurements` or other settings (the y-limit sets are separated in `l<n>/` folders, D129). Profile has a configuration-level check (`_check_figure_folders_are_unique`, D129); map1d and map2d have none. Options: extend that check to map1d and map2d, make it time-aware (the check today ignores time), or add an explicit analysis `name` that goes into the folder path. Decide when a real case needs two analyses with the same folders.

Resolved with the user (v6.1–v6.3):
* duplicate morphological times → last, logged (D25);
* corrupt output → mask, logged (D23);
* a diagnostic file for every run (D41);
* `.ldb` = Tekal `.pli`/`.pol` format, read with HYDROLIB-core (D43);
* the Maas `.ldb` recreated from `j21_ldb.mat` (D45);
* background tiles with contextily and its cache (D42);
* uv (D28); float32 cache (D26, v6.3);
* the MDU is read with HYDROLIB-core `ResearchFMModel` after modifying HYDROLIB-core (D22, §14.1);
* the corrupt `r209` partition has been reported by the user;
* distribution on PyPI as `d3dplot` (D44);
* hooks for every figure through a common finalisation (D46); shared map/line building blocks (D47);
* SMB stacked areas and diagnostic maps are planned (§8.2);
* D24 and D27–D40 agreed; D27 refined to time blocks so plain FM simulations also run in parallel (v6.7);
* HYDROLIB-core PR 1 scope agreed with the maintainer: 6 `[sediment]` + 3 `ResearchGeometry` keywords (D51);
* second acceptance case: Rijn plain FM run `D16000` (D52, §5.5);
* all Matlab derived quantities catalogued (§7.9a); quantity engine agreed (D50);
* constants `g`, `ρ` from the MDU and `ρ_s` per fraction from the `.sed` (D53);
* Rijn case: only check that M2D figures are generated (§13.4a);
* all quantities in v1 except `morphodynamic_celerity` (D54) and the section quantities;
* reading along a line (PRF) is a second phase; the architecture keeps an extension point (D55, §7.9b);
* the Matlab reference run of the synthetic case is done (the generator needed explicit `statis_plot` and empty `rkm_track`);
* upstream changes are developed locally; the user is a contributor (D49). A local feature branch is recommended, local `main` is possible (skill `upstream-contribution`);
* agent guidance files (D48, §13.6).

**User decisions after the v6.94 review:**
* D103: preserve Matlab's current vorticity behavior; no numerical change.
* D104: retain NaN for standard deviation with one face.
* D105: use the area-weighted mean for values × width.
* D106: use a candidate single-partition time scan, then validate the selected sub-runs against partition majority before processing.
* RV-07 (stage commands and analysis registry) is resolved by WP 2.4. Plugin runtime handlers and SLURM submission remain deferred. D74–D85 remain proposed decisions and are not changed by this approval to proceed with the review fixes.

The official D-Flow FM default for omitted `.sed` `RhoSol` remains a technical question; until verified, the quantity engine does not guess a value. Explicit-time behavior with an unset tolerance, the WP 2.2 edge-plan scope, Matlab quantity conventions, one-based Matlab time indices, and the meaning and threshold of `ba_mor` are recorded as D66–D70.

Scheduling (no decision needed): the HYDROLIB-core change (WP 0.1, §14.1) is done as the first task of Phase 1, on a local branch, because reading the MDU (WP 1.5) depends on it. The merge plan (D21) is agreed in general terms (v6.6).

## 18. Glossary

| Term | Meaning |
|------|---------|
| SMT | Simulation Management Tool: a D-Flow FM simulation split into consecutive sub-runs (`output/<n>`), e.g. a quasi-steady hydrograph |
| Sub-run | One D-Flow FM run within an SMT simulation |
| Partition | Part of the domain computed by one MPI process; one map file `<stem>_<pppp>_map.nc` |
| Ghost cell | A face stored in a partition file but owned by another partition (`mesh2d_flowelem_domain ≠ p`) |
| Merge plan | Per partition: owned local face (and edge) indices and their position in the merged grid |
| Quantity engine | The single service that reads raw model variables and computes derived quantities for all analyses (§7.9a) |
| Raw / derived quantity | Stored in the map file / computed from other quantities (e.g. Froude, vorticity) |
| `morft` | Morphological time in the map file (time units) |
| MorFac, spin-up | Morphological acceleration factor; initial hydrodynamic period without bed updates (`MorStt`) |
| River km (rkm) | Chainage along a river axis; fixed-format file `x, y, <km>_<TAG>, km` |
| Track / branch | Rijntakken route (e.g. `WA`) / the branch a km belongs to (e.g. `BR`, `PK`) |
| Region | Polygon selecting faces (e.g. the summer bed) |
| Segment | Part of a region between two cut lines |
| Cut line | Line perpendicular to the river axis at a segment edge, of half-length `half_width_m` |
| Extent | Plot window `(xmin, xmax, ymin, ymax)` |
| Comparison | `value` or a difference (§7.12) |
| View / grouping | SMB plot type / which simulations or regions share a figure |
| Fingerprint | Hash of everything that determines a cache file or figure |
| Plot group | A plot task producing many images from one reused figure |
| Prepare / process / plot | Pipeline stages (§7.1) |

---

## Appendix A: Matlab → Python names

Principles:
* full English words in `snake_case`;
* no `do_` prefixes;
* orthogonal options (view × comparison × grouping) instead of combined flags;
* one name per concept;
* units in names when ambiguous;
* closed sets of string values instead of magic numbers.

### A.1 Comparisons

| Matlab | Python (`comparisons`) | Meaning |
|--------|------------------------|---------|
| `do_p_single` | `value` | The quantity |
| `do_diff_t` | `difference_time` | v(t) − v(t₀) |
| `do_diff_s` | `difference_simulation` | v_sim − v_ref |
| `do_diff_s_t` | `difference_simulation_time` | [sim(t) − sim(t₀)] − [ref(t) − ref(t₀)] |
| `do_diff_s_perc` | `difference_simulation_relative` | 100·(sim − ref)/ref |
| `do_diff_t_first_time` | `include_initial_time_difference` | Also plot the zero difference at t₀ |
| `do_diff_s_ref_sim` | `include_reference_in_differences` | Also plot ref − ref |
| `use_local_time` | `time_matching: reference \| own` | |
| `tim_tol` | `times.tolerance` | |

### A.2 Common options

| Matlab | Python |
|--------|--------|
| `fdir_sim{k}` / `str_sim{k}` | `simulations[k].path` / `.label` |
| `sim_ref` | `reference_simulation` |
| `lan` | `language` |
| `tag_serie` | `series` |
| `fdir_postprocess`, `fdir_mat`, `fdir_fig` | `simulations[k].output_dir`, `output.root` |
| `simdef_overwrite`, `order_anl`, `do`, `do_p`, `do_mat`, `do_create_mat`, `tim_just_load`, `fig_visible` | removed (CLI stages, executors, fingerprints) |
| `overwrite` / `fig_overwrite` | `reprocess` / `replot` |
| `only_adhoc`, `adhoc` | plugin analyses |
| `function_handles` (all plots), `p_single_function_handles` (one view) | `hooks` at project, analysis or view level (§7.21) |
| `var` | `variables` |
| `var_idx` / `sum_var_idx` | `fractions` / `sum_fractions` |
| `layer`, `depth_average`, `depth_average_limits`, `elevation` | `vertical`; explicit `vertical.layers` are one-based, with layer 1 at the top of the bed (D86) |
| `tim` | `times` |
| `tim_type` | `times.axis: hydrodynamic \| morphological` |
| Matlab `tim = NaN` / `Inf` / integer | `times.at: all` / `last` / one-based integer index; vectors may combine indices with positive `Inf` (`{indices: [...], include_last: true}`), while any `NaN` selects all |
| `Ltot_thres` | `active_sediment_thickness_threshold_m` (analysis-level, default `0.001 m`; `ba_mor`) |
| `xlims` / `ylims` | `extents` (maps); `distance_limits`, `variable_limits` (line plots) |
| `clims`, `clims_diff_t`, `clims_diff_s`, … | `variable_limits: {<variable>: {<comparison>: [[min, max], …]}}` |
| `ylims_diff_*` | `variable_limits: {<variable>: {<comparison>: […]}}` |
| `filter_lims*` | `mask_range` |
| `cmap` | `colormap` |
| `clims_type`, `clims_type_var` | `variable_limits_mode: fixed \| {days_since: date}` |
| `fig_print` | `figure.formats: [png]` |
| `fig_resolution`, `fig_size`, `font_size` | `figure.dpi`, `figure.size_cm`, `figure.font_size` (applied by the common finalisation, §7.14a) |
| — | `figure.time_format` (map title format; `yyyy-mm-dd HH:MM` default) |
| `fig_variable`, `fig_unit` | `display_name`, `display_scale` |
| `do_movie`, `tim_movie` | `movie: {total_duration_s}` |
| `Lref` | `labels.vertical_datum` |
| `do_replace_underscore`, `leg_str` | `legend_labels` |
| `path_tiles` | `tiles_cache_dir` |

### A.3 `map2d`

| Matlab | Python |
|--------|--------|
| `do_3D` | `view_3d` |
| `do_vector` | `velocity_vectors: none \| scaled \| normalized` (implemented in v1: one fixed reference scale per view, every face drawn, no thinning) |
| `do_fxw`, `color_fxw` | `fixed_weirs: none \| input \| snapped`, `fixed_weirs_color` (**not implemented in v1**: rejected with V-CFG-001) |
| `do_axis_equal` | `aspect: equal \| auto` |
| `plot_tiles` | `background_tiles` |
| `epsg_in` | `crs` |
| `fpath_ldb` | `land_boundaries` (**`.ldb` only**) |
| `do_rkm_disp`, `fpath_rkm_disp`, `rkm_disp_color` | `river_km_labels: {file, color}` |
| `do_plot_along_rkm`, `fpath_rkm_plot_along`, `rkm_tol_x/y` | `extents_along_river_km: {file, window_x_m, window_y_m}` |
| `write_shp`, `save_format` | `export: [shapefile, netcdf]` |
| `measurements` (catalogue) | `measurements: {<variable>: {catalogue, …}}` |
| `tol_time_measurements` | `measurements.<variable>.time_tolerance` (30 days) |
| `tol_x/y_measurements` | `measurements.<variable>.spatial_margin_m` (1000) |
| `measurements_edgecolor` | `measurements.<variable>.edge_color` |
| `measurements_tag_*`, `measurements_coverage`, `measurements_pol_location` | `measurements.<variable>.polygon_filters: {preset, value_field, count_field, area_field, min_coverage, location_field, allowed_locations, id_field}` |
| `do_clims_measurements` | `measurements.<variable>.variable_limits_from_measurements` |
| — | `measurements.<variable>.time_zone` (fixed offset for naive catalogue times) |
| — | `measurements.<variable>.layout`, `mosaic`; `map.render` |

### A.4 `map1d` (planned)

| Matlab | Python |
|--------|--------|
| `branch` | `branches` |
| `branch_name` | `branch_names` |
| `branch_title` | `branch_titles` |
| `do_p_single` | `comparisons: [value]` |
| `do_diff_t` | `comparisons: [difference_time]` |
| `do_diff_s` | `comparisons: [difference_simulation]` |
| `do_all_s` / `do_all_sim` | `grouping: all_simulations` |
| `do_xtv` | `views: [space_time]` |
| `do_xvallt` | `views: [all_times]` |
| `fpath_rkm` | `river_km.file` |
| `xlims_var` / `xlims` | `distance_limits` |
| `ylims_var` / `ylims` | `variable_limits` |
| `plot_val0` | `show_initial` |
| `str_time` | `figure.time_format` |
| `leg_str` | `legend_labels` |

### A.5 `river_km_statistics`

| Matlab | Python |
|--------|--------|
| `sb_pol{kp,1}` + `measurements{kp,1}` | `regions: [{name, polygon, measurements}]` |
| `sb_pol{kp,2}` … | `region_groups` |
| `sb_pol_diff`, `measurements_diff` | `region_differences: [{regions: [a, b], measurements}]` |
| `tol_time_measurements` / (1 km hard-coded) | `measurements_time_tolerance` / `measurements_km_tolerance` |
| `do_include_mea_xylims` | `limits_include_measurements` |
| `leg_mea` | `measurements_label` |
| `fpath_rkm` | `river_km.file` |
| `rkm`, `rkm_name` | `river_km.sets` |
| `rkm_br`, `rkm_track` | `river_km.branches`, `river_km.track` (river detected from the tags) |
| (1000 m) | `river_km.half_width_m` |
| `do_polygon_boundary`, `polygon_boundary_shrink` | `regions[].concave_hull: {ratio}` |
| `statis_plot` / `val_*` | `statistics: [mean, std, max, min, count, sum, sum_per_length, mean_area_weighted]` |
| `do_p_single`, `do_all_s` | `views: [profile]`, `grouping: all_simulations` |
| `do_xvt`, `do_xvt_cel` | `views: [profile_all_times, space_time]` |
| `do_tv*`, `rkm_plot_tv` | `views: [time_series]`, `time_series_locations_km` |
| `do_cum` | `views: [cumulative]` |
| `do_area` | `display: auto \| lines \| stacked_area` (per variable; auto = stacked area for multi-component variables) |
| `group_idx`, `group_idx_var`, `group_idx_limits`, `group_idx_classes` | `fraction_grouping: {variables, limits_m, labels}`; custom grain-size boundaries and labels, applied after SMB statistics and shared as a component-grouping helper |
| `do_val_B`, `do_val_B_mor` | `multiply_by_width: none \| flow \| morphological` |
| `detab_ds` | variable `bed_slope_streamwise` |
| `tim_ave`, `tim_ave_type` | `time_averages: [{name, times: {at, axis, tolerance}}]` |
| `do_plot_inpolygon`, `do_plot_inpoly` | `diagnostics: [segment_map, segment_membership]` |
| `do_plot_structures` | `structures_overlay` (or a hook) |
  | `plot_val0`, `do_staircase`, `do_marker`, `xdir` | `show_initial`, `staircase`, `markers`, `x_reversed` |
| `skip_if_not_found` | `on_missing_input: error \| skip` |
| `legend_file` | `legend_labels` |

### A.6 Variables (v1)

The complete model-quantity catalog (all v1 raw and derived registry entries, aliases, NetCDF candidates, dimensions, units, and label keys) is generated in [the variable catalogue](./variables.md). The compact table below lists the primary analysis variables; `bed_slope_streamwise` is an SMB analysis-level statistic rather than a model quantity.

| Canonical | Matlab alias | FM NetCDF |
|-----------|--------------|-----------|
| `bed_level` | `bl` | `mesh2d_mor_bl` / `mesh2d_flowelem_bl` |
| `water_level` | `wl` | `mesh2d_s1` |
| `water_depth` | `wd` | `mesh2d_waterdepth` |
| `velocity_magnitude` | `umag` | `mesh2d_ucmag` |
| `bed_shear_stress` | `taub` | `mesh2d_taus` |
| `cell_area` | — | `mesh2d_flowelem_ba` |
| `layer_fraction` | `Fak` (layer 0) | `mesh2d_lyrfrac` |
| `mean_grain_size_arithmetic` / `_geometric` | `dm` / `dg` | derived (`lyrfrac` + `.sed`) |
| `bed_slope_streamwise` | `detab_ds` | derived (SMB) |

---

## Appendix B: history of this document

| Version | Content |
|---------|---------|
| v7.99 | Hook files (D148): `figure.hooks` and `view_hooks` accept `path/to/script.py:function` as well as `module:function`; `load_hook` in `plotting/finalize.py` loads both forms, and map2d fingerprints reuse it. |
| v7.98 | View-level hooks and shipped helpers (D147): hooks run for every figure, including river-km diagnostic figures; `view_hooks` per view with `hooks_replace`; `{hook, options}` entries; `d3dplot.hooks` provides `legend_horizontal` and `add_polylines`. Map2d has no views, so it takes only project and analysis hooks. |
| v7.97 | Limit pairing consistency (D146): the validator mirrors the figure pairing for every analysis (V-CFG-004 broadcast rule). Profile `distance_limits` sets the x-axis of `profile` and `section` views. Map1d `space_time` pairs windows with (distance, variable) rows in `l<n>/` folders (no `t<n>/`). Windows with fewer than two times are skipped with a `.dia` note, except a full span. `color_limits_mode` and `color_limits_from_measurements` become `variable_limits_*`. Profile `line` views still ignore `time_limits`. |
| v7.96 | Distance limits on river-km axes (D145): `figure.distance_limits` now applies to the river-km axis of HIS `x_t`, map1d `section` and map1d `space_time` (it was ignored there), as it already did for map1d `line`. Units are documented: kilometres for river km, metres along the chain otherwise. Profile views are unchanged. |
| v7.95 | Display-only time windows (D144): `figure.time_limits` zooms the time axis of HIS `line` and the vertical time axis of HIS `x_t`, profile `space_time` and map1d `space_time`. Window rows pair with `variable_limits` (D130) or, for map1d, combine with every distance and variable row. Validation adds V-CFG-008. HIS `x_t` colour follows `variable_limits`. |
| v7.94 | Semantic limit names (D143): `color_limits` and value-axis `y_limits` become `variable_limits`, section `y_limits` becomes `elevation_limits`, `x_limits` becomes `distance_limits`; `time_limits` is added (display window for line and space-time views). Old keys are rejected at load. |
| v7.82 | Finish RV-29: separate layered velocity alias, preserve the 2D fallback and share compatible physical reads |
| v7.83 | Resolve RV-23: classify missing map files, inspection-cache write failures, unresolved time offsets and optional boundary-comparison failures according to the validation catalogue |
| v7.84 | Resolve RV-25 for map2d: report hook failures per image, rebuild after failure and omit incomplete movie groups |
| v7.85 | Resolve RV-32: cover all canonical variable labels and prepare map2d labels once per group |
| v7.86 | Resolve RV-33: handle diagnostic setup failures, normalize unknown-simulation exit codes and catch replot river-km errors |
| v7.87 | Resolve RV-34: rebuild only unreadable `if_changed` caches and warn in `.dia` |
| v7.88 | Resolve RV-35: assign exact grain-size thresholds consistently to the higher class |
| v7.89 | Resolve RV-36: log per-simulation physical constants and use model-derived Map1D quantity context with complete cache inputs |
| v7.90 | Resolve RV-37: make `--fresh-figures` rebuild each map image from a new template and verify pixel identity |
| v7.91 | Partly resolve RV-41: render map2d extents outermost and frames sequentially, filter targeted replot by extent, and benchmark one template per extent; process-based plot groups remain open |
| v7.92 | HIS structures (D141): `structures` option for FM general structures (`crest_level`, `gate_height`) and weirs (`crest_level`); `stations` optional with structures; `figure.y_limits` applies to HIS line figures. Structure series cached under `cache/data/his/structures/` |
| v7.93 | HIS locations (D142): `stations` and `structures` replaced by one `locations` input (stations, cross-sections, structures, weirs, gategen, laterals) and one shared `variables` input with run-time checks. Breaking change for the unreleased `his` config. HIS line titles show the location name, and legends appear only with more than one line |
| v7.81 | Fix the grain-size fraction-selection part of RV-29; keep the layered velocity alias open |
| v7.80 | Fix RV-55 grouped region-difference fingerprints and grouped measurement baselines |
| v7.79 | Fix RV-27 time-series measurement differences and time-difference model baseline fingerprints; record grouped region-difference fingerprint gap RV-55 |
| v7.78 | Fix RV-24 visible-face map limits and one-sided limits (D135); invalidate affected figure fingerprints |
| v7.77 | Fix RV-30 bent endpoint coverage diagnostics with cache invalidation; test an `fm_3d` section through the process and plot stages |
| v7.76 | Fix RV-22 netCDF open locking, RV-26 measurement survey selection (D134), and RV-28 empty-layer grain-size values; invalidate affected caches and record user-reported completion of CI/Codecov and real-model acceptance, with acceptance evidence still to be documented |
| v7.75 | Configure Codecov coverage uploads on the Ubuntu/Python 3.12 CI matrix entry; replace the static README coverage snapshot with Codecov's live main-branch badge; document the required Codecov project and `CODECOV_TOKEN` setup |
| v7.74 | Repository audit (2026-11-30): synchronize release, native-reader, profile, acceptance, and WP 2.4 status; measure branch coverage at 76% against the 85% target; correct canonical `bed_level` and `layer_fraction` label mappings; add map1d stage and label regression tests |
| v7.30 | Start PRF (phase 1): `LineSampling` core with plan caching per fingerprint (D114), phased scope for section quantities and vertical sections (D115) |
| v7.31 | PRF phase 2: `.pli` reading and the persisted crossing-index cache (D116); `QuantityEngine.register_sampling_plan` |
| v7.32 | PRF topology read from the inspection grid file (D117); D114 topology wording revised to point there |
| v7.37 | Plan for removing the direct HYDROLIB-core dependency (D121–D123, §15.1b, WP R.0–R.12): native read-only readers for MDU, INI, DIMR, Tekal polylines, `.sub` and paths; a V-MDU-001 keyword list generated from the official spec; a baseline from HYDROLIB-core before the switch; decisions Q1–Q3 answered (§17). Superseded: D22, the model-input part of R3, the reader part of D43. Not started |
| v7.38 | HYDROLIB-core removal, first slice: WP R.1 baseline for the local inputs (`tools/hydrolib_baseline.py`; 330 records, raw INI dicts included); WP R.2 native INI reader (269 of 269 local INI files equal the baseline; BOM stripped; `tests/test_ini.py`). Approved differences in D122 (BOM, DIMR `creationDate`, `[model]`). r209 and Rijn baseline pending P-drive mapping (superseded by v7.39). Next: R.6 polylines, R.5 DIMR, R.3/R.4 MDU |
| v7.39 | HYDROLIB-core removal: r209 and Rijn baselines removed from scope (user decision). WP R.1, R.5, R.11 and D122 now use the local models in `data_local/` (synthetic FM/SMT cases, `fm`, `maas`). The baseline file has no P-drive records. Acceptance runs on r209 and Rijn stay in §13.4 and §13.4a as before. Next: R.6 polylines, R.5 DIMR, R.3/R.4 MDU |
| v7.40 | HYDROLIB-core removal: WP R.6 native Tekal polylines (5 of 5 files equal the baseline; Maas `.ldb` read 4.4 s, was 22 s), R.5 native DIMR (56 of 56 records equal the baseline), R.7 native `.sub` (25 synthetic cases equal HYDROLIB-core; no local `.sub` file). R.8 docstrings updated, value check open. Tests: `test_polyline.py`, `test_dimr.py`, `test_substance.py`. Next: R.8 value check, R.3/R.4 MDU (licence check first), R.9, R.10 |
| v7.41 | HYDROLIB-core removal: WP R.8 done. The `.mor` and `.sed` check compares the native raw INI parse with HYDROLIB-core's `Parser.parse_as_dict` (74 of 74 files equal). Found that the baseline's semantic `values` for these kinds come from d3dplot's own readers, so they are a regression guard only and not a HYDROLIB oracle; recorded in R.8. Next: R.3 native MDU, R.4 after the licence check, R.9, R.10 |
| v7.42 | HYDROLIB-core removal: WP R.3 native MDU reader (194 of 194 values equal the HYDROLIB-core oracle; `r001` `[model]` accepted, approved D122 difference). Unknown sections and keywords are accepted (D123); two V-MDU-001 tests that asserted the old rule were changed. Open: `.dia` notes for unknown keywords (need R.4). Next: R.4 after the licence check, R.9, R.10 |
| v7.43 | HYDROLIB-core removal: R.4 licence check. The spec repository is `Deltares/Delft3DFM.File.Specifications` (not `Delft3D-FM.File.Specifications`); it is `visibility: internal`, has no `LICENSE` file, no licence field, and no licence text in its README or `mdu.json` (checked at commit fe15f64). Result: no licence to publish derived keyword data under GPL-3.0-or-later. R.4 blocked pending Deltares' written permission or an alternative source (HYDROLIB-core is MIT, Copyright 2021 Deltares, so it could be used with attribution). R.9 and R.10 not started. Next: user decision on R.4, then R.9, R.10 |
| v7.44 | HYDROLIB-core removal: WP R.9 done. `paths.model_text_to_path` makes Windows-style separators (`..\`) in MDU and DIMR paths resolve on POSIX. 194 of 194 MDU values still equal the oracle. The user answered the R.4 question with option 1 (get Deltares' written permission); R.4 stays blocked until it is granted. Next: R.10 |
| v7.45 | HYDROLIB-core removal: WP R.4 done. The user (a Deltares contributor) stated that `mdu.json` can be used, so the licence block of v7.43 is lifted on that basis. `tools/generate_mdu_keywords.py` pins `fe15f64` (blob `3a57da78`) and generates `model_input/mdu_keywords.py`. `ini._to_key` is public as `normalise_key`. Unknown sections and keywords and deprecated or obsolete keywords give V-MDU-003 info notes in `.dia` (D123). The plan's §14.1 commit reference is corrected to `fe15f64`. Parity 194/0. Next: R.10
| v7.47 | HYDROLIB-core removal: WP R.11 and R.12 done. R.11: the synthetic SMT case regenerated (`generate.py --out`, 104 s, "Verification passed"); `d3dplot info` on its `fm_single` sub-case exits 0 (6.07 s, including start-up) with the V-MDU-003 info note; ruff check and format, and mypy on 117 files, pass; strict MkDocs build passes. Timings (`time.perf_counter`, local data, after the switch): MDU parse of `fm/r001.mdu` 0.005 s (min of 3) and of `fm_single/dflowfm.mdu` 0.004 s; Maas `.ldb` read 2.75 s for 174 220 polylines (22 s with HYDROLIB-core, §0.1). The CI-eligible suite (518 passed) ran after the last code change (R.10, v7.46); R.12 changed documentation only. R.12: `docs/model-input.md`, `docs/upstream.md`, `docs/releasing.md`, `CONTRIBUTING.md`, `README.md`, `AGENTS.md`, `tools/synthetic_smt/README.md`, both upstream and analysis skills, and the forward-looking text of §0, §7.5, §12 and §14 updated. Historical records are unchanged. Committed as `c91d8f0` and fast-forwarded into `main`. Release candidate: `bump: version 0.1.0 → 0.2.0rc0` (tag `v0.2.0rc0`, local). The commitizen config now uses `version_provider = "pep621"` (commit `59d79e6`), because `version_files` with `project.version` wrote `[tool.commitizen].version` instead. The wheel and sdist build as `0.2.0rc0` and the wheel installs and runs in a clean venv. Not pushed: the publishing setup (environments, Trusted Publishers, `D3DPLOT_RELEASES_ENABLED`) is not verified. Next: push after that setup and CI pass |
| v7.55 | Profile figure layout and labels (D129): profile figures are `profile_<n>/<simulation>/<variable>/<line>/[<selection>/]<comparison>/[l<n>/]<time>.png`, each comparison in its own folder; the selection folder uses readable names (`ProfileSelection.folder_label`) instead of the hash, which stays for cache keys. Section and space-time figures use the same folder rule. Titles carry the time only, y-labels use `Name [unit]` through the shared `axis_label` helper, and the legend is shown only for more than one line. New `plotting/figure_names.py` with `figure_file_path` and `axis_label` |
| v7.71 | Profile `movie` block: one guarded `movie.mp4` per profile or section figure folder, with a config-based fingerprint, reused when unchanged. `MovieConfig` moves to `config/movies.py` and is shared with map2d. Requires the `profile` or `section` view (D133). |
| v7.70 | HIS analysis designed (D132, §8.4, WP 7.5, V-HIS-001 to V-HIS-004). FM `*_his.nc` and Delft3D 4 trih (`his-*` NEFIS groups) are read by d3dplot's own readers. Phase A: readers, `his` config, station line figures, `value` and `difference_simulation`. Phase B: layers, all-stations figure, CSV `time_series` measurements, filtering. Phase C: convergence and x-t after the Matlab definitions are read. D120(1) is revised: trih/HIS output is no longer out of scope. No code changed yet |
| v7.72 | HIS phase A implemented locally: `simulation/his.py` readers (FM `*_his.nc` from the MDU output directory; trih with the MDF time origin, not `ITDATE`), `his` config, station line figures, `value` and `difference_simulation` (differences interpolated onto reference times; `times.tolerance` unset means no limit). Registry, runner and CLI dispatch added. V-HIS-005 added. Phases B and C pending. Recorded deviations: trih origin from MDF, `difference_time` not in phase A, value overlays in each simulation's folder |
| v7.73 | HIS phases B and C implemented locally: layers (`layer-<n>` folders), `all_stations` figure, `time_series` measurements, Godin filter; convergence (`convergence_time`, reference folder, needs a reference) and x-t along river km (`river_km_file`, nearest point, automatic colour limits). Station positions read from FM coordinates and trih `XYSTAT`. Matlab `difference_time` still open. No new V-HIS codes |
| v7.66 | Map1d chain geometry is stored at `cache/geometry/map1d_chain_<chain>.nc` (chain name, not a hash), matching the per-time value files and profile caches. The fingerprint inside the file still decides reuse; a changed chain or map input overwrites the file (D131). |
| v7.65 | One colormap convention for all figures, chosen by comparison in `plotting/colormaps.py`: `turbo` for values (was `viridis` on map2d, map1d space-time, river-km maps and PRF space-time; section views already used `turbo`), `RdYlBu` for time differences and `RdYlGn` for simulation differences, now also applied to map1d, PRF section and river-km difference views. `map.colormap` defaults to null and an explicit value still overrides the convention. Map2d figures replot once because the resolved config changes. |
| v7.70 | Map figures (`plotting/views/map.py`) use matplotlib's constrained layout instead of fixed subplot margins (`subplots_adjust(right=0.86)`). The fixed right margin left about 16% of the figure width empty and narrowed the map to about 61% of the width when the colour bar was added. The map, colour bar and labels now fit the figure. Affects every map figure (map2d, map1d, river-km statistics). |
| v7.69 | Map2d plots read the processed cache from the canonical variable folder (`cache/data/map2d/water_depth/<selection>`), the same folder processing writes to. Before, the plot stage used the configured alias (`wd`, `h`, `bl`), so the folder was not found and the figures were not drawn. The folder comes from `build_quantity_output_directory` in both places. The cache reader (`_read_frame`) also checks the stored variable against the canonical name, so an alias in the YAML no longer fails with V-PLOT-002. |
| v7.68 | Profile cache paths drop the selection hash: `cache/data/profile/<variable>/<line>/<selection>/<time>.nc`, where `<selection>` is the readable folder name (`layer-2`) or `all` for the whole column. `ProfileSelection.label()` is removed. Reuse is still decided by the fingerprint inside each file, so a cache written before this change is not found and is recomputed once (D129). |
| v7.67 | Map1d figure labels follow the shared label rules (D129): the space-time colour bar carries the value label (for example `difference in bed elevation [m]`), the line and space-time figures use `Distance [m]` instead of `Distance (m)`, the space-time y-axis is `Time` (was `Date/time`), and the line-view y-axes carry the value label (they were empty). The label form of each comparison comes from `comparison_label_kind` in `plotting/figure_names.py`, now used by map1d, map2d and profile. |
| v7.64 | Map1d `bed_level` reads the time-varying `mesh1d_mor_bl` before the static `mesh1d_flowelem_bl` (which has no time dimension), so morphological 1D figures show the evolving bed. Map1d value cache algorithm bumped to 2, so existing per-time values are recomputed. |
| v7.63 | Map1d chain geometry (`index`, `offset_m`, `x`, `y`) is cached once per chain and location under `cache/geometry/map1d_chain_<fp>.nc` and reused on rerun. Per-time map1d value files hold only `values` and the fingerprint (D131). |
| v7.62 | Section and profile limit rows are checked at load time. Empty `y_limits`/`color_limits` lists are rejected (V-CFG-001). Section rows that do not pair are an error (V-CFG-005), and dictionary-form limits without an entry for an analysis variable or comparison warn (V-CFG-006). The row helpers moved to `analyses/profile/limits.py`, shared by rendering and validation. |
| v7.61 | Simulation differences (`difference_simulation`, `difference_simulation_time`, `difference_simulation_relative`) of profile, map1d, map2d and river-km are written under the reference simulation's output tree, with the subject `<source>_vs_<reference>` in the simulation slot (`difference_subject`, D129). Profile and map1d previously wrote them under the plotted simulation's tree, while map2d used the reference tree. River-km puts the subject after the series, as `all_simulations` does. |
| v7.60 | Map2d extent index `e<n>` stays in the filename (not a folder), because the plotting loops over extents for each time and those must share one folder (D129). Map1d `all_times` and `space_time` figures are named `all_times.png` instead of after the first time, as in profile (D129). |
| v7.59 | Figure folders and time zones unified. Map2d figures move to `map2d/<variable>/<subject>/<comparison>/c<k>/` (the subject is always a folder). River-km limit sets move from `_l<NN>` filenames to `l<n>/` folders (only when there are several), and its space-time and time-series component and location indices to `c<n>/` and `loc<n>/` folders (only when several). Map1d and river-km use `figure_file_path`, as profile and map2d do. Every figure's display zone comes from `figure_timezone`: a single simulation uses its own offset; a comparison uses the explicit project `time_zone`, else the reference simulation's offset; with no offset known, UTC with a warning (map2d and map1d warn; river-km and profile already read one). Cache names stay in UTC. |
| v7.58 | Resolve RV-40 locally: profile, map1d and river-km figure titles and file names use the simulation's fixed UTC offset (§7.8), as map2d already does, so a `+01:00` run names `20020101T090255…` where UTC gave `080255`. Cache file names stay in UTC, so no cache is invalidated. The `_time_zone_from_map` test covers the map-units offset and the UTC fallback |
| v7.57 | Profile figures of all profile analyses share one `profile/` folder (`profile/<simulation>/<variable>/...`) instead of `profile_<n>/`; the variable folder separates them. `ProfileStage` rejects two profile analyses that would write the same variable, line, selection and view folders (`_check_figure_folders_are_unique`). Map1d figures use `map1d/<simulation>/...` instead of `analysis-<n>-map1d/<simulation>/...`, and each y-limit set goes into an `l<n>/` folder (only when there are several) instead of an `_l<NN>` filename suffix. |
| v7.56 | Section figures of sediment variables use the bed-layer stack (D130; `mor_bl` minus cumulative `thlyr`, cached as `bed_layer_interfaces`). Profile `y_limits` and section `y_limits`/`color_limits` give one figure per row (`l<n>/`); `SectionView` takes `y_limits` and `grid`. Difference comparisons are allowed for `section` (`difference_time` only). `figure.show_initial` defaults to `false` (profile only; section views ignore it) |
| v7.52 | PRF profile comparisons (D118): `difference_time` (minus the earliest selected time, optional `include_initial_time_difference`) and `difference_simulation` (minus the reference simulation at the matched time, with `time_matching` `reference` or `own`) are implemented for the `profile` view. The runner captures the reference simulation's profile values in its process stage and renders the differences in the plot stage. `figure.show_initial: false` and profile `figure.y_limits` (list or per-variable/comparison dict) are now honoured. Integration test on the synthetic case in `tests/test_profile_stage.py` |
| v7.51 | Removed the `d3dplot prepare` CLI command, an alias of `inspect` (D125). Updated the CLI row, the diagnostic-file command list and the command table. Added the inspection phase messages to the run `.dia` (`log` callback in `inspect_simulation`). Historical rows keep `prepare` |
| v7.50 | Clarified the P-drive rule (§0 rule 1, §7.17 rule 2, D124): the read-only P-drive rule applies to developing d3dplot and to its inputs; by default the tool writes each simulation's output to `<simulation folder>\d3dplot\`, which can be on `p:\`. No code changed |
| v7.49 | First final release `v0.2.0` published to PyPI as `d3dplot` (WP 5.5). Release run `43199881134` on `fd8982f` is green; `pip install d3dplot==0.2.0` works in a clean venv. Three release-only fixes on `main`: `uv.lock` root version regenerated after the Commitizen bump (`aa08f51`; `uv sync --locked` in CI requires it); the TestPyPI step got `skip-existing: true` (`fd8982f`), because a `0.2.0` upload from an earlier, superseded tag run already existed on TestPyPI (400 File already exists). The `v0.2.0` tag now points at `fd8982f`. The `v0.2.0rc0` release stays on TestPyPI only |
| v7.48 | Distribution renamed from `delft3d-plot` to `d3dplot` (D44). PyPI showed "Invalid project name" for `delft3d-plot` in the trusted-publisher form on 2026-11-12, while TestPyPI accepted it; `d3dplot` was accepted on PyPI and is used on both indexes. Changed: `pyproject.toml` name, `__init__.py` metadata lookup, `release.yml` environment URLs, `movies.py` install hints and its test, `user-guide.md`, `configuration.md`, `releasing.md`, `uv.lock`. The historical v6.2 row keeps the old name. The release candidate `v0.2.0rc0` is moved to the rename commit. Next: push `main` and the tag after the TestPyPI and PyPI trusted publishers are set up for `d3dplot` |
| v7.46 | HYDROLIB-core removal: WP R.10 done. The five temporary HYDROLIB scripts are deleted. `tools/synthetic_smt/verify.py` uses minimal independent readers (MDU keys, `dimr_config.xml` `inputFile`, Tekal object count) instead of HYDROLIB-core. `hydrolib-core` is removed from `pyproject.toml`, the synthetic requirements, and the CI integration-branch step; `uv.lock` changes by 2 lines only. `tests/test_no_hydrolib.py` runs the readers and `d3dplot info` with `hydrolib` blocked. Next: R.11 (full suite, timings), then R.12 |
| v7.36 | Rename the M1D analysis to `map1d` for consistency with `map2d`: package `analyses/map1d/`, configuration class and analysis key `map1d`, CLI and registry names, the RiverLab example, and cache and output folders derived from the key. The Matlab tag `M1D` is unchanged. The old `analysis: m1d` key is not accepted (no alias) |
| v7.35 | PRF render split and CLI dispatch (WP 7.4, D119 (7)): the process stage writes profile caches only; `plot_profile_analyses` renders profile and space-time figures from the caches in the CLI `plot` stage; `init` starter for `profile`; `profile` is listed in the `init` help. Lint, mypy and the 32 PRF tests pass |
| v7.34 | PRF stage implemented locally (WP 7.4): profile, space-time and section figures; fraction and section rules recorded as D119; figure reuse follows M1D (`never` only), fingerprint reuse and CLI dispatch left open |
| v7.33 | `profile` analysis designed (D118): section quantities in phase 1, distance x-axis, per-line crossing cache and per-(line, variable, time) value cache; WP 7.3 process core and WP 7.4 stage/plots |
| v7.29 | Move map2d colour limits from figure and movie filenames into a `c<k>` folder (D113); keep extent index in the filename |
| v7.27 | Implement V-MDU-002 RefDate/map-origin diagnostics and V-OUT-040 long model-output path warnings with focused tests |
| v7.26 | Complete WP 2.2b locally with the `fm_3d` synthetic plain-FM case, layered quantity callbacks, residence-time metadata, vertical reductions, and analytic acceptance coverage |
| v7.25 | Add read-only `.sub` metadata loading through HYDROLIB-core and Matlab-compatible residence-time quantity callbacks with explicit decay-rate validation |
| v7.24 | Add layer-capable raw dimensions, optional 2D fallback handling, `velocity_magnitude_layer_mean`, `chloride_mass`, and their hand-computed quantity-engine tests |
| v7.23 | Add the quantity-engine `Sampling`/`GridSampling` extension point, sampling fingerprints, normalized vertical requests, and thickness-weighted/elevation selection groundwork for WP 2.2b |
| v7.22 | Complete the native WP 2.4 process runner for multi-simulation built-in analyses, fingerprint-aware cache reuse, deterministic sharding, config-only analysis plugins, and compatibility-wrapper delegation |
| v7.21 | Synchronize the handover with the current WP 2.4 stage commands and internal runner, mark WP 6.1 M1D complete locally, and add the explicit WP 2.4 scope and remaining multi-simulation/plugin work |
| v7.20 | Move the project processing implementation into `execution/project_runner.py`, make the CLI call it directly, and retain `tools/process_project.py` only as a compatibility wrapper |
| v7.19 | Extract native M1D project dispatch into `execution/project.py`; CLI `process`/`run` use it and fall back to the helper only for unsupported analyses |
| v7.18 | Route M1D-only `process` and `run` projects through the native M1D stage; retain the guarded helper bridge for map2d/river-km processing until shared orchestration is extracted |
| v7.17 | Add executor and deterministic shard overrides to the source-checkout `process`/`run` stage bridges |
| v7.16 | Add `--reprocess if_changed|never|always` to the source-checkout `process` and `run` bridges and apply it to project cache processing |
| v7.15 | Make M1D cache processing honor `reprocess: if_changed|never|always`, including explicit failure when required caches are absent under `never` |
| v7.14 | Add the central built-in analysis registry used by CLI discovery and starter validation; retain the guarded stage commands and temporary process bridge |
| v7.13 | Add native guarded `clean` for figures and caches, retaining the output-root marker and forbidden-root protections |
| v7.12 | Add native project `status` reporting alongside the guarded `prepare` stage; retain the source-checkout process bridge while internal processing orchestration is extracted |
| v7.11 | Add native `d3dplot prepare` as the guarded inspection/geometry preparation stage; retain the source-checkout process bridge until the internal WP 2.4 processor is extracted |
| v7.10 | Add source-checkout `d3dplot process` and `d3dplot run` bridges that invoke the guarded processing helper while the internal WP 2.4 orchestrator and analysis registry are completed |
| v7.09 | Centralize quantity-name resolution and variable-specific analysis output paths across M1D, map2d, and river-km statistics (D110) |
| v7.08 | Use canonical registry names for M1D variable paths and cache fingerprints (D109) |
| v7.07 | Make `output.root` the direct base for `d3dplot/`; preserve per-simulation overrides, reject shared output roots, and document the new behavior (D108) |
| v7.06 | Complete M1D option coverage with existing profile measurement matching, pairwise x/y limit-set figures, measurement overlays, and reuse-aware output naming; focused tests and limit-set smoke test pass |
| v7.05 | Complete the supplied M1D YAML acceptance run: all configured times, `h` and `bed_level`, three branch chains, value/time-difference space-time figures, and local guarded caches produce 12 figures successfully |
| v7.04 | Add the runnable M1D YAML testcase, route M1D-only projects through the processing helper, implement simulation/time/relative comparisons, optional river-km coordinates, time/axis/reuse options, and expanded canonical/raw-variable tests |
| v7.03 | Implement the first M1D slice: configuration/schema, 1D branch-chain reader, quantity-engine integration, guarded per-time caches, shared views, CLI plot-stage wiring, and a read-only smoke test on the supplied 1D model |
| v7.02 | Change the r209 acceptance input from direct Matlab-script validation to the YAML testcase `data_local\maas_sk_initial_final_bed_level.yml`; validation remains optional rather than a required pre-processing step |
| v7.01 | Add proposed decision D107, the planned M1D analysis contract and Matlab-to-YAML mapping, and WP 6.1 with the supplied `main_plot_01.m` acceptance testcase |
| v7.00 | Fix the D100 map2d appearance/cache regression: use the quantity registry's label key and fingerprint the effective colormap and colorbar label so incorrect cached figures are rebuilt; add a regression for the RdYlBu default and explicit colormap overrides |
| v6.99 | Resolve RV-20 locally: use the count of SMT sub-run folders when map discovery has only missing-map errors; add regression coverage for one missing-map sub-run and verify serialized `n_subruns` |
| v6.98 | Resolve RV-21 locally: include the reference MDU content hash in inspection-cache inputs, report an unreadable MDU explicitly, and verify an MDU `Tzone` edit rebuilds `times.nc` and reports V-TIME-002 |
| v6.97 | Resolve RV-19 locally: reject SMT map-output paths that cannot be rebased to a distinct sub-run, report V-SIM-012, and cover absolute shared `OutputDir` with a discovery regression test; the focused simulation-discovery suite passes (24 tests) |
| v6.96 | Resolve RV-18 locally: retain `TimeAxis.match` target/candidate pairings, honor axis/tolerance/duplicate/reference-or-own matching in map2d and river-km comparisons, log unmatched outputs and duplicate choices, and baseline time differences on the first matched pair. The 332-test CI-eligible suite, full Ruff/format, and strict mypy pass |
| v6.95 | Resolve the local RV-01/RV-02 test and lint issues, include `tools/` in Ruff CI checks, and fix RV-17 by using morphological timestamps for time-series, space-time, and cumulative plots. The 324-test CI-eligible suite, full Ruff/format, strict mypy, and strict MkDocs pass; RV-18/RV-19/RV-21 and RV-03 remain open |
| v6.94 | Senior review of the plan and of the implementation up to `73aba47` (§3.1): 54 findings (RV-01–RV-54) on build state, correctness, Matlab parity, performance, r209 robustness and maintainability, with a recommended order and pending user decisions (§17). Status lines in the header, §0.1 and §0.4 updated; no code changed |
| v6.93 | Skip and log missing measurement variables during river-km plotting while retaining strict measurement loading by default (D102) |
| v6.92 | Keep the last duplicate river-km measurement coordinate, log the choice, and invalidate older measurement caches (D101) |
| v6.91 | Improve map2d figure labelling: time-only configurable titles, localized x/y labels, quantity colorbar labels, and `RdYlBu` default for time differences (D100) |
| v6.90 | Reuse first-sub-run sediment metadata and derive effective diameters from `SedMinDia`/`SedMaxDia` using the Matlab geometric mean (D99) |
| v6.89 | Enable and log Matlab-style endpoint extrapolation during river-km geometry construction (D98) |
| v6.88 | Match Matlab's default Rijntakken track switch rules and default Waal branch behavior (D97) |
| v6.87 | Use explicit Maas track selection and switch from `MA` to `BM` above km 230.0, recording the branch rule in the processing log (D96) |
| v6.86 | Reuse first-sub-run MDU/morphology/sediment metadata during SMT discovery and make all-map NetCDF header opens opt-in (`check_map_headers`, D95) |
| v6.85 | Simplify `merge_plan.nc` to one simulation-wide mapping with no plan dimension or per-sub-run assignment (D94); rebuilds old caches through the schema bump |
| v6.84 | Persist timestamped validation and inspection reports under the guarded `tables/` output folder by default (D93) |
| v6.83 | Adopt first-sub-run grid/merge-plan preparation and all-sub-run time metadata scanning (D92); cache reuse now avoids reopening model metadata |
| v6.82 | Extend `.log` with named map2d and river-km analysis starts/completions, time-step, quantity, raw-read, and processed-cache events (D91). Combined synthetic map2d/river-km integration tests pass for r001 and r002 in 160.52 s; Ruff lint, changed-module mypy, and strict MkDocs pass. Ruff format check reports existing unrelated formatting in `map2d/process.py` and `test_map2d_process.py` |
| v6.81 | Add flushed progress events for processing and plotting (D90): phase starts in `.dia`, task and detailed input/cache starts in `.log`, including polygon and profile-measurement reads. The 31 focused process/runner/geometry tests and two profile-plot tests pass; Ruff, mypy (89 source files), and strict MkDocs pass. The corrected Maas run finished with exit code 1: two tasks succeeded and two failed because 230.25 exceeds track `MA`'s `[3, 230]` range; progress logs confirm polygon-read events |
| v6.80 | Support elapsed morphological time units by inheriting the map-time CF origin for inspection and status (D89); all 29 inspection/status tests, changed-module Ruff and strict mypy, and strict MkDocs pass. Real Maas processing has not yet been rerun |
| v6.79 | Preserve Windows mapped-drive paths through configuration resolution, simulation discovery, model-input reads, and input fingerprints (D88); add regression coverage. The 84 focused path/configuration/CLI tests, full Ruff check, and strict mypy pass. The corrected Maas path is accessible, but processing stops at inspection with V-OUT-002 in all 244 sub-runs because morphological CF time units/calendar are `('s', 'standard')`; no output root is created |
| v6.78 | Implemented WP 4.6 locally: shared sediment-class aggregation, post-statistic SMB grouping, Matlab-compatible custom boundaries/empty-class handling, cache identity, `.dia` reporting, configuration docs, and V-SMB-015. Focused VS Code test discovery returned no items; workspace source diagnostics are clean |
| v6.77 | Adopted Matlab-compatible one-based vertical layer selectors (D86): public layer 1 selects the top bed layer, with conversion to zero-based NetCDF indices in the quantity engine |
| v6.76 | Recorded the merge of `feat/acceptance-r209` into pushed `main` at `4b88447`. The 294-test CI-eligible suite passed; after the Ruff-only style fix, focused profile-measurement tests, full Ruff/format, strict mypy, and strict MkDocs passed. WP 5.1 acceptance remains incomplete |
| v6.75 | Updated the HYDROLIB-core contribution status to open PR #1278 and recorded local SonarCloud follow-up `69096c17`; the follow-up full suite passes (3,350 passed, 10 skipped, 2 xfailed). The commit is not pushed |
| v6.74 | Investigated WP 5.1 r209 network I/O on `feat/acceptance-r209`; a bounded thread pool for independent sub-run metadata scans reduced the eight-sub-run sample from 59.704 s to 42.830 s with matching results. Added focused concurrency coverage; all 9 inspection tests, changed-module mypy, Ruff/format, strict MkDocs, and diff checks pass. Full r209 validation and Matlab comparisons remain incomplete; no P-drive writes occurred |
| v6.73 | Implemented WP 5.5 locally on `feat/pypi-release`: tag-triggered sdist/wheel build, tag/version and changelog checks, TestPyPI then PyPI Trusted Publishing, and a changelog-backed GitHub release. Publishing is disabled until repository variable `D3DPLOT_RELEASES_ENABLED` is explicitly enabled after WP 0.2; documented the maintainer setup and release procedure. Strict MkDocs, workflow YAML parsing, distribution build, and diff checks pass. No tag was pushed and nothing was published |
| v6.72 | Implemented WP 5.3 locally on `feat/slurm-stub`: added `slurm write` with an atomic guarded output, write-free `--dry-run`, single-node resource directives, safe SLURM directive validation, and zero-based array sharding documentation. The template does not submit and exits explicitly until CLI `run` integration exists. All 292 CI-eligible tests pass; strict mypy over 87 source files, strict MkDocs, changed-file Ruff/format, and diff checks pass. D83 records the template contract |
| v6.71 | Completed WP 5.2 locally on `feat/matlab-comparison`: added a `requireslocaldata` comparison of bed-level and specific-discharge map caches by hydrodynamic time and 1 mm coordinate matching, plus all eight SMB statistics for both simulations; generated current-version local Matlab MAT references while preserving the original v0.1.0 case. Matlab vorticity output is not coordinate-matchable to the full grid (D82). The 284-test CI-eligible suite, both local comparison tests, strict mypy over 86 files, strict MkDocs, Ruff/format, and diff checks pass. The Matlab figure stage still errors in `fig_1D_01`; numerical references are complete. |
| v6.70 | Completed WP 4.5 locally on `feat/river-km-measurements`: guarded Matlab v5/v7 profile conversion/cache, fixed-offset timezone handling, profile/time-series/time-difference overlays, explicit region-difference measurements, and the `measurements convert` CLI. Added regression coverage for time-difference values and simulation-difference omission; the full 283-test CI-eligible suite and final focused WP 4.5 tests pass. Strict mypy over 86 source files, strict MkDocs, changed-file Ruff/format, and diff checks pass. P-drive acceptance remains deferred per D65 |
| v6.69 | Started WP 4.5 on `feat/river-km-measurements`; specified guarded per-variable `.mat` conversion/cache, fixed-offset precedence (D81), Matlab-compatible time and km matching, difference overlays, input immutability, and the standalone no-overwrite converter. WP 4.4 remains committed as `a52d8f6` |
| v6.68 | Completed WP 4.4 locally on `feat/river-km-plotting`: add pytest-mpl baselines for stacked-area profiles and date-formatted space-time figures; test all five views, x-limits, fresh-render pixel identity, hook context, and numeric r002−r001 comparison values; fix clipped space-time date labels by recalculating the layout after formatting. All 276 CI-eligible tests pass, with focused tests passing after the final plotting change; strict mypy, strict MkDocs, Ruff/format, and diff checks pass. WP 4.5 profile measurements is next |
| v6.67 | Continued WP 4.4 on `feat/river-km-plotting`: synthetic acceptance now covers both diagnostic maps, region and all-simulation grouping paths, r001/r002 simulation differences, region differences, three-component stacked profiles, slope-only cache storage, hooks, and cache reuse. Fixed inspection-normalized UGRID padding and cross-channel cut-line construction; added diagnostic translations (D80). All 274 CI-eligible tests, strict mypy over 85 files, strict MkDocs, Ruff, and diff checks pass. Image baselines remain |
| v6.66 | Continued WP 4.4 on `feat/river-km-plotting`: synthetic acceptance now covers both diagnostic maps, region and all-simulation grouping paths, region differences, three-component stacked profiles, slope-only cache storage, hooks, and cache reuse. Fixed inspection-normalized UGRID padding and cross-channel cut-line construction; added diagnostic translations (D80). All 274 CI-eligible tests, strict mypy over 85 files, strict MkDocs, Ruff, and diff checks pass. Multi-simulation comparison baselines and image baselines remain |
| v6.65 | Continued WP 4.4 on `feat/river-km-plotting`: process-to-plot synthetic acceptance now covers both diagnostic maps, grouped-region plots, and hooks. Fixed handling of inspection-normalized UGRID padding and cross-channel cut-line construction; added diagnostic translations (D80). All 274 CI-eligible tests, strict mypy over 85 files, strict MkDocs, Ruff, and diff checks pass. All-simulation comparisons, region differences, stacked-area integration, slope-only cache storage, and image baselines remain |
| v6.64 | Continued WP 4.4 on `feat/river-km-plotting`: resolve time-average selectors through the shared `TimeAxis`, expose them for supplementary process planning (D79), and add synthetic processing-to-plot coverage for profile, space-time, time-average, and cache reuse. All 273 CI-eligible tests, strict mypy over 85 files, strict MkDocs, changed-file Ruff/format, and diff checks pass. Grouping, diagnostics, hooks, and slope-only cache acceptance remain |
| v6.63 | WP 4.4 remains in progress on `feat/river-km-plotting`. Resolve configured SMB time-average outputs through the shared `TimeAxis` and plan them as supplementary selections, avoiding duplicate output reads (D79); add a focused planner integration test. Thirty focused river-km/view/planner tests pass; full synthetic plot acceptance and package checks remain |
| v6.61 | Completed the WP 4.3 processing implementation: guarded river-km point and region/segment caches; shared per-time quantity processing for M2D and SMB; component labels and per-component finite masks; all synthetic SMB CSVs reproduced at float32 precision; and tested post-processing kernels. Clarified the intentional multi-component-mask difference from Matlab and the WP 4.3/WP 4.4 post-processing boundary. |
| v6.60 | Started WP 4.3 on `feat/river-km-statistics`; documented stable V-SMB-014 for time averages with fewer than two ordered outputs. Processing reuses the per-time quantity engine, preserves per-component finite masks, uses N−1 spatial standard deviation and area-weighted means, and applies centre-to-corner time weights. |
| v6.59 | Completed WP 4.2's in-memory region loading, CRS transformation, boundary-inclusive membership, deterministic segment assignment, overlap/coverage results, and concave-hull option on `feat/river-km-regions`; documented D75–D77 and V-SMB-002. The synthetic CSV acceptance test reproduces exact face IDs for three regions and 40 segments. All 254 CI-eligible tests, strict mypy over 80 files, strict MkDocs, changed-file Ruff/format, and diff checks pass. On 6,406 faces and 40 segments, mesh/segment geometry took 0.257 s and region loading/assignment for three regions 0.130 s (0.388 s total). Guarded geometry-cache wiring and SMB processing are WP 4.3 |
| v6.58 | Completed WP 4.1 locally on `feat/river-km-providers`: shared fixed-format reader, packaged Rijntakken/Maas/generic provider data, branch and cutoff resolution, irregular-centre edges/lengths, interpolation, cut lines, polygons, and validation. All 247 CI-eligible tests pass; strict mypy over 79 files, strict MkDocs, changed-file Ruff/format, and diff checks pass. WP 4.2 region assignment/coverage is next |
| v6.57 | Started WP 4.1 on `feat/river-km-providers`; recorded the data-driven provider contract, Matlab geometry flags, irregular-centre/cutoff rules, and V-RKM-005 before implementation. |
| v6.56 | Completed WP 3.5 locally on `feat/map2d-provenance`: canonical resolved configs with replayable paths, `plot` from YAML/output directories with `--set`, PNG replot selectors, and one-figure pixel-identical replay; added V-PLOT-005. All 218 CI-eligible tests pass, strict mypy over 75 source files, strict MkDocs, Ruff/format, lock, and diff checks pass. Two-frame synthetic-cache timings: fresh plot 0.910 s, cache reuse 0.517 s, single-figure replot 0.757 s; 945×591 MP4 encode/reuse 0.559/0.003 s. CLI `run` integration and P-drive acceptance remain |
| v6.55 | Completed the movie-generation slice of WP 3.5 on `feat/map2d-provenance`: ordered MP4s per map2d frame group, atomic guarded writing, adjacent fingerprint metadata and reuse, plus V-ENV-001/V-PLOT-004. All 215 CI-eligible tests, strict mypy over 74 files, strict MkDocs, Ruff/format, lock, and diff checks pass. Two 945×591 synthetic frames encode in 0.559 s and reuse in 0.003 s. Provenance replay and CLI `plot --set` remain |
| v6.54 | Started WP 3.5 on `feat/map2d-provenance`; implemented ordered map-frame MP4 output with guarded atomic writes, duration and frame fingerprints, reuse, V-ENV-001/V-PLOT-004, and configuration documentation. Twenty-seven focused tests including actual MP4 encoding, strict mypy over 74 source files, strict MkDocs, and changed-file Ruff/format pass; full-suite and provenance/CLI replay remain |
| v6.53 | Committed WP 3.4 measurements as `6da45e8` after 211 CI-eligible tests, strict mypy over 73 source files, strict MkDocs, Ruff/format, lockfile, and diff checks passed. Started WP 3.5 on `feat/map2d-provenance`; movie generation will follow the existing `MovieTask` and optional `movies` extra contract, then provenance replay and CLI overrides |
| v6.52 | Completed and locally validated WP 3.4 map measurements on `feat/map2d-measurements`: CSV/YAML catalogues, guarded metadata and prepared-value caches, raster mosaics/resampling, polygon filters/differences, side-by-side panels, and measurement-driven colour limits. All 211 CI-eligible tests, strict mypy over 73 source files, strict MkDocs, changed-file Ruff/format, lockfile, and diff checks pass. A synthetic 1024×1024 raster prepares in 0.1945 s cold and 0.0285 s from cache |
| v6.51 | Committed WP 3.3 overlays as `53d1bb7` after 201 CI-eligible tests, strict mypy, strict MkDocs, changed-file Ruff/format, lockfile, and diff checks passed. Started WP 3.4 on `feat/map2d-measurements`; its cache, preparation, difference, and side-by-side rendering flow follows the existing D16–D17 and §7.15 contract |
| v6.50 | Completed and locally validated WP 3.3 map overlays on `feat/map2d-overlays`: guarded `.ldb` caching and extent clipping, independent river-km labels/windows, optional contextily tiles with persistent allow-listed caching, attribution, and offline fallback. All 201 CI-eligible tests, strict mypy (70 source files), strict MkDocs, changed-file Ruff/format, `uv lock --check`, and `git diff --check` pass; next work package is WP 3.4 map measurements |
| v6.49 | Started WP 3.3 on `feat/map2d-overlays`: implement shared map decorations, HYDROLIB-core `.ldb` cache, independent river-km labels, and optional contextily tiles while keeping every cache location explicitly write-guarded |
| v6.48 | Implemented D73: rebuild each hooked image by default to guarantee isolation from arbitrary Matplotlib mutations; keep draw-once rendering when hooks are absent and retain snapshots as an explicit performance opt-in. All 196 CI-eligible tests pass, as do strict mypy (68 source files), Ruff/format, strict MkDocs, and `git diff --check` |
| v6.46 | Committed WP 2.3 execution orchestration and WP 3.1 map2d quantity processing (`735fb38`); all 191 CI-eligible tests and local quality checks pass. Started WP 3.2 design: map plots consume persisted data caches, cache visible-face subsets, reuse draw-once templates, support configured comparisons/render modes, and route figures through common finalisation and a guarded writer |
| v6.45 | Implemented and validated the WP 3.1 map2d quantity processor: guarded fingerprinted NetCDF outputs, quantity-choice diagnostics, scalar-dimension validation, and synthetic acceptance for raw/derived/selected quantities. Revalidated `run_process_stage` diagnostics and summaries; all 191 CI-eligible tests pass, along with strict MkDocs, targeted strict mypy, Ruff/format, and `git diff --check` |
| v6.44 | Connected process-task execution to diagnostics and atomic run-summary CSV persistence through `run_process_stage`; process workers now receive the task callable once through the spawn initializer, avoiding repeated context serialization. Added integration coverage for contextual callables and diagnostic/summary output. Validation of this increment is pending |
| v6.43 | Wired one-pass NetCDF fingerprint reads into cache-aware process-task planning with `OutputCacheRequest`/`read_output_cache_states`; matching outputs are omitted and stale outputs are scheduled. Added synthetic resumability coverage. All 189 CI-eligible tests, strict mypy, changed-file Ruff/format, and strict MkDocs pass. A five-run local benchmark over 100 temporary NetCDF outputs measured 0.198 s median for fingerprint indexing and 0.224 s for complete cache-state construction. Processing-stage data I/O and runner/summary integration remain |
| v6.42 | Continued WP 2.3 on `feat/execution`: added one-pass NetCDF fingerprint indexing, unique task-key validation, a guarded debug `.log` with worker queue handlers, and atomic run-summary CSV persistence; validated cache reads, process logging, and summary output locally. Process-stage data I/O, cache-aware task planning, and end-to-end `run` integration remain |
| v6.41 | Started WP 2.3 on `feat/execution`: added shared time-block planning, stable sharding, per-output cache decisions, resource-aware worker sizing, serial/spawn execution with task-failure isolation, worker logging-queue setup, run summaries, and guarded line-flushed `.dia` diagnostics for `validate` and `inspect`; added synthetic diagnostic coverage for duplicate times and corrupt-partition masking; process-stage integration and complete `.log`/summary persistence remain |
| v6.40 | Completed the WP 2.2a quantity engine and local synthetic acceptance; 176 CI-eligible tests, strict mypy, strict docs, Ruff/format, and `git diff --check` pass locally; a one-time 20-quantity synthetic benchmark (median of three runs) improved from 0.067 s without shared caching to 0.046 s with it, reducing raw reads from 31 to 16 (1.47×); documented full-distribution grain-size scalars and the unverified `RhoSol` default; deferred `.dia` choice logging to WP 2.3 and real r209/Rijn acceptance per D65 |
| v6.39 | Recorded D71: water-level rate uses map-output intervals, reads `mesh2d_s0` when available, falls back to the preceding map output, and is NaN at the first output |
| v6.38 | Clarified that NaN in a Matlab time-selector vector selects all and positive Inf can accompany one-based indices; documented the equivalent `include_last` mapping |
| v6.37 | Recorded D69–D70: Matlab-compatible time-selector inputs with one-based integer indices; corrected `ba_mor` to configurable thresholded active sediment area |
| v6.35 | Completed WP 2.2 locally on `feat/map-reader-time-axis`: added the time-quality cache and `TimeAxis` selections/matching, verified nine expected SMT times and boundary/corruption/time-zone behavior with synthetic tests, and documented the runtime contract; P-drive acceptance remains deferred per D65 |
| v6.36 | Updated the handover for `feat/quantity-engine` and WP 2.2a; recorded Matlab-compatible velocity direction and grain-size percentile conventions verified from the reference readers |
| v6.34 | Specified the `times.nc` coordinate and quality-mask schema and the deterministic reference-partition rule for boundary-value checks; WP 2.2 is implementing the time-quality cache and `TimeAxis` locally |
| v6.33 | Added D66 (unbounded nearest-output matching when explicit `times.tolerance` is unset) and D67 (edge merge plan in WP 2.2); aligned WP 2.2/WP 2.2a scope |
| v6.32 | Recorded D65: develop and test on local synthetic cases first, then perform the required P-drive acceptance read-only with a local output root; started WP 2.2 on `feat/map-reader-time-axis` |
| v6.31 | Implemented WP 2.1 locally on `feat/inspect-phase`: topology inspection, merge plans and grid caches, `inspect` CLI, validation integration, coordinate fallback, cache reuse, corruption and changed-topology tests; fixed coordinate matching to use stored merged face centres. Synthetic acceptance passes; r209 discovery took 200.628 s but the full inspect did not finish within 20 min and was stopped at the user's request. Resume with r209 profiling/acceptance before WP 2.2 |
| v6.30 | Completed WP 1.11 locally on `feat/cli-part-1`: added the console and module entry points, five inspection/setup commands, variable/header validation, documentation, and tests; 129 CI-eligible tests, strict mypy, Ruff/format, strict MkDocs, and `git diff --check` pass |
| v6.29 | Started WP 1.11 on `feat/cli-part-1`; specified read-only header inspection, validation before the WP 2.1 inspect cache, direct raw-name availability, and no-overwrite `init` |
| v6.28 | Completed WP 1.10 locally on `feat/variables`: added metadata for all 10 raw and 23 derived v1 quantities, canonical/alias/NetCDF resolution, V-VAR-001 suggestions, generated catalogue docs, and three related label translations; 115 CI-eligible tests, strict mypy, changed-file Ruff/format, and strict MkDocs pass; next handover is WP 1.11 |
| v6.27 | Started WP 1.10 on `feat/variables`; recorded the metadata-only variable registry, case-insensitive canonical/Matlab/registered-NetCDF lookup, V-VAR-001 suggestions, and the WP 2.2a/b boundary for computation callbacks |
| v6.26 | Completed WP 1.9 locally on `feat/labels`: added the Matlab-seeded catalog, completed all en/nl/es translations, comparison templates, unit scales, extra dictionaries, and metadata fallback; all 100 CI-eligible tests, strict mypy, Ruff/format, strict MkDocs, and wheel resource checks pass; next handover is WP 1.10 |
| v6.25 | Completed WP 1.8 locally on `feat/store`: output layout, marked-root write guard, atomic writers, recursive fingerprints, V-OUT-041 checks, input-snapshot helper, and output-store documentation; 82 CI-eligible tests, strict mypy, Ruff/format, and strict MkDocs pass; next handover is WP 1.9 |
| v1 | First architecture proposal |
| v2 | Decisions on scope (M2D, SMB; FM, SMT), cache, reprocessing, status, replot, naming, skills, upstream |
| v3 | SMB geometry specification, one file per time step, Windows process pool, draw-once plotting, labels, GPL-3.0 |
| v4 | Measurements, read-only inputs, hooks, region groups, SLURM stub, acceptance case |
| v5 | Answers on measurements, `r209` findings, synthetic SMT case specification and generator |
| v6 | Thorough review against real data (merge plan, tolerant MDU parsing, corrupt partitions, time zones, duplicate morphological times, float64, task granularity, path lengths); `.ldb`-only land boundaries; independent review (14 issues fixed: inspect phase, recursive fingerprints, topology signatures, deterministic sharding and geometry, derived-statistic definitions, verified versions); consolidated, self-contained plan with handover, file formats, validation catalogue and work packages |
| v6.1 | User answers: last duplicate and masking of corrupt output, both written to a new per-run diagnostic file (`.dia`); `.ldb` read with HYDROLIB-core; contextily cache replaces `earth_tiles`; uv and float64 agreed; HYDROLIB-core keyword contribution analysed (`ResearchFMModel` fails only on 7 keywords) |
| v6.11 | Reading along a line (PRF) moved to a second phase (D55); section quantities later; `Sampling` extension point (§7.9b) tested in WP 2.2b |
| v6.12 | Added D56 and the non-recursive `iniFieldFile` type fix to WP 0.1 after reproducing a `DiskOnlyFileModel`/`IniFieldModel` mismatch on synthetic and real MDUs; user approved the scope extension |
| v6.13 | WP 0.1 complete locally in HYDROLIB-core commit `54011e0d`; recorded upstream status and the pending minimum release; next handover is Phase 1 |
| v6.14 | WP 1.1 package skeleton, dependency lock, CI/docs setup, contributor guide and smoke test implemented locally; local checks pass and remote CI remains pending |
| v6.15 | WP 1.2 session-scoped synthetic-case fixture and integration smoke test implemented; full generator self-check runs once per pytest session; handover moves to WP 1.2a |
| v6.16 | Added 40-time `fm_partitioned` and `fm_single` plain-FM cases, expected time axis/SMB statistics and generator checks; discovery acceptance remains for WP 1.6; next handover is WP 1.3 |
| v6.17 | Resolved configuration-path conflicts with user decisions D57–D58: nested `times: {at, axis, tolerance}` and shared `map.render`; WP 1.3 started on `feat/config-models` |
| v6.18 | Completed WP 1.3 locally: built-in configuration models and IO, documented model defaults and actual package layout, deferred plugin config integration to the analysis registry (D59), and added the configuration page to MkDocs navigation; next handover is WP 1.4 |
| v6.19 | Started WP 1.4 on `feat/validation-framework`; specified V-CFG-004 as matching list row counts for x/y figure limits (D60) |
| v6.24 | Completed WP 1.7 locally: status API and stale-time configuration, `not_started` inspection, caller-writer JSON/CSV serialization, shared NetCDF lock, and bounded sub-run status scan; 69 CI-eligible tests, strict mypy, changed-file Ruff/format, and strict MkDocs pass; read-only r209 is finished, status scan 27.371 s versus 433.548 s serially; next handover is WP 1.8 |
| v6.23 | Completed WP 1.6 locally: plain-FM/SMT discovery, classic NetCDF header validation, D61's bounded I/O thread pool, and full r209 acceptance (195 sub-runs/8,580 maps in 99.283 s); 51 CI-eligible tests, strict mypy, Ruff/format, and strict MkDocs pass; next handover is WP 1.7 |
| v6.22 | Implemented WP 1.5 locally, including DIMR resolution and parallel-control regression coverage; integrated the local HYDROLIB-core fix with WP 0.1, verified all 31 CI-eligible tests and real r209 input parsing; next handover is WP 1.6 |
| v6.21 | Started WP 1.5 on `feat/model-input`; added MDU, `.mor`, and `.sed` adapters with V-MDU-001 reporting and synthetic tests; real r209 model inputs passed read-only parsing; identified the HYDROLIB-core DIMR `startGroup` mismatch |
| v6.20 | Completed WP 1.4 locally: structured validation issues and text/JSON reports, V-CFG-001..004 with static reference, duplicate-root/label, and effective x/y limit checks; 24 CI-eligible tests and all configured checks pass; next handover is WP 1.5 |
| v6.10 | All catalogue quantities in v1 except `morphodynamic_celerity` (D54): 3D layers, residence times (`.sub` via HYDROLIB-core), section quantities (API), new WP 2.2b, V-VAR-006; no open questions |
| v6.9 | Constants from the model (D53): `Ag`, `Rhomean` from the MDU, `RhoSol` per fraction from the `.sed`; Shields per fraction; Rijn case limited to M2D figures; D50 agreed |
| v6.8 | HYDROLIB-core PR 1 reduced to the agreed 6 `[sediment]` + 3 `ResearchGeometry` keywords (D51); catalogue of all Matlab derived quantities with definitions and phases (§7.9a); Rijn plain FM run as reference and acceptance case 2 (§5.5, §13.4a, D52); DIMR with several components, `StartDateTime`, V-TIME-012 |
| v6.7 | Detailed HYDROLIB-core plan (§14.1): spec comparison shows 22 missing standard [sediment] keywords, PR 1 completes the section; D27 agreed and refined to time blocks; parallelism for plain FM vs SMT (§7.13); plain FM synthetic variants planned (WP 1.2a) |
| v6.6 | Merge plan agreed in general terms; D27 explained; HYDROLIB-core change scheduled as first task of Phase 1 |
| v6.5 | Quantity engine for raw and derived quantities (Froude, vorticity, …) shared by all analyses, edge merge plan, one process task per sub-run for all analyses (D50, D27 revised, §7.9a); upstream work on local `main` or branch (D49) |
| v6.4 | Agent guidance (`AGENTS.md`, plotting instruction, two skills); Matlab reference run of the synthetic case done; local upstream branches (user is contributor) |
| v6.3 | Common figure finalisation with hooks for all figures (D46); shared plot building blocks for M2D and SMB diagnostic maps, windows along a river-km file separate from the label file (D47); SMB lines vs stacked areas for multi-component variables; SMB diagnostic maps (`segment_map`, `segment_membership`); float32 cache (D26); D24, D27–D40 agreed |
| v6.2 | MDU read with HYDROLIB-core `ResearchFMModel` after modifying HYDROLIB-core (detailed plan §14.1, cross-checked with the official `mdu.json`); Maas `.ldb` recreated from the `.mat` (`tools/mat_to_ldb.py`); PyPI distribution as `delft3d-plot`; plain-language explanation of the merge plan |
