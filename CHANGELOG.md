# Changelog

All notable changes to Delft3D_plot are documented here. Entries are generated
from conventional commits with Commitizen.

## v0.3.0 (2026-12-22)

### Added

- Plot hydraulic-structure time series in the history (`his`) analysis.
- Plot layered 1D substrate variables as sections, with per-time caches.
- Write profile and section movies, and plot differences between simulations in profiles.
- Attach figure hooks per view or load them from local Python files. Use the shipped helpers for horizontal legends and polyline overlays.
- Limit displayed time and river-km ranges independently of the data selected for processing.

### Changed

- **Configuration migration:** Use `variable_limits` in place of `color_limits` and line-view `y_limits`. Use `distance_limits`, `elevation_limits`, or `time_limits` for the relevant plot axis instead of the previous view-specific axis keys. Old keys are rejected with a migration message.
- Difference maps center automatically calculated colour limits on zero.
- Profile figure folders use the `profile_<n>` naming convention.

### Fixed

- Rebuild stale figures and unreadable caches under `if_changed`.
- Correct river-km difference baselines, grouped sediment figure invalidation, and sediment class boundaries.
- Improve CLI error handling and continue drawing other maps after a figure hook fails.

### Performance

- Reuse a single map template per extent across frames.
- Reuse inspection caches and read the time axis from only one partition per sub-run.

## v0.3.0rc0 (2026-12-22)

TestPyPI release candidate with the same application code as v0.3.0.

## v0.2.0 (2026-11-12)

First stable release of d3dplot, the Python successor of the Matlab D3D_plot tool. The features are the same as v0.2.0rc0, which was published to TestPyPI.

### Added

- Postprocessing and plotting of D-Flow FM and Delft3D 4 (SMT) output: discovery, inspection, map2d figures with overlays and measurement panels, map1d, river-km plots and PRF profile figures.
- Native model-input readers for MDU, DIMR, polyline (`.pli`, `.pol`, `.ldb`) and substance and sediment files.
- Validated YAML project configuration, with `d3dplot` commands for inspection, validation, processing and plotting.
- Quantity engine with a canonical variable registry, including initial three-dimensional quantities.
- Guarded output store, localized label catalogue, provenance replay for map2d figures, and guarded movie generation.
- Delft3D 4 trim-run support for discovery, inspection, map reading and map2d processing.
- Guarded SLURM array job template.
- Synthetic FM and SMT test case generators.

### Changed

- The distribution is named `d3dplot`, matching the import and CLI name. Install it with `pip install d3dplot`.
- HYDROLIB-core is no longer a dependency. Unknown and obsolete MDU keywords are accepted with an information note in the `.dia` file.
- Configuration options that are accepted but not implemented are rejected during validation.

### Fixed

- Stale PRF profile caches are rebuilt instead of failing the run.
- Validation reports model time and path hazards.

### Notes

- The MDU keyword table (`src/d3dplot/model_input/mdu_keywords.py`) comes from Deltares' MDU specification, `Deltares/Delft3DFM.File.Specifications` (`mdu.json`, pinned at commit `fe15f64`). That repository has no licence file. The table is used on the basis of the maintainers' statement as Deltares contributors.

## v0.2.0rc0 (2026-11-12)

First release candidate of d3dplot, the Python successor of the Matlab D3D_plot tool. Published to TestPyPI only.

### Added

- Postprocessing and plotting of D-Flow FM and Delft3D 4 (SMT) output: discovery, inspection, map2d figures with overlays and measurement panels, map1d, river-km plots and PRF profile figures.
- Native model-input readers for MDU, DIMR, polyline (`.pli`, `.pol`, `.ldb`) and substance and sediment files.
- Validated YAML project configuration, with `d3dplot` commands for inspection, validation, processing and plotting.
- Quantity engine with a canonical variable registry, including initial three-dimensional quantities.
- Guarded output store, localized label catalogue, provenance replay for map2d figures, and guarded movie generation.
- Delft3D 4 trim-run support for discovery, inspection, map reading and map2d processing.
- Guarded SLURM array job template.
- Synthetic FM and SMT test case generators.

### Changed

- The distribution is named `d3dplot`, matching the import and CLI name. Install it with `pip install d3dplot`.
- HYDROLIB-core is no longer a dependency. Unknown and obsolete MDU keywords are accepted with an information note in the `.dia` file.
- Configuration options that are accepted but not implemented are rejected during validation.

### Fixed

- Stale PRF profile caches are rebuilt instead of failing the run.
- Validation reports model time and path hazards.

### Notes

- The MDU keyword table (`src/d3dplot/model_input/mdu_keywords.py`) comes from Deltares' MDU specification, `Deltares/Delft3DFM.File.Specifications` (`mdu.json`, pinned at commit `fe15f64`). That repository has no licence file. The table is used on the basis of the maintainers' statement as Deltares contributors. Confirm the licence position before a final release.

### Refactor

- remove direct HYDROLIB-core dependency
- **map1d**: rename the M1D analysis to map1d
- **execution**: move processing runner into package
- **execution**: extract native project dispatch

### Perf

- **inspect**: parallelize subrun metadata scans
