# Configuration

Project files are validated with Pydantic v2 models. Unknown keys and invalid
values are rejected. YAML is loaded with `yaml.safe_load`; JSON files are also
supported. Dates and ISO-8601 datetimes are accepted as time selections.
The [command-line interface](./cli.md) provides schema export and validation
against discovered simulation output.

## Example

```yaml
simulations:
  - path: ./model
    label: reference
reference_simulation: reference
language: en
labels:
  vertical_datum: "+NAP"
  extra_dictionaries: []
output:
  root: ./postprocessing
status:
  stale_after: 1 hour
analyses:
  - analysis: map2d
    variables: [bed_level]
    times:
      at: [2021-02-08, 2021-08-08]
      axis: morphological
      tolerance: 10 days
    comparisons: [value, difference_time]
    map:
      render: auto
      extents: [[10000, 12000, 20000, 22000]]
```

`times.at` accepts `all`, `last`, a one-based integer index, an explicit list
of dates/times, an `{indices: [...]}` mapping, or a `{start, end, step}` range.
`NaN` is an alias for `all`; any NaN in a Matlab-style selector vector selects
all outputs. Positive `Inf` is an alias for `last` and may be combined with
one-based integer indices; use `{indices: [1, 3], include_last: true}` for the
equivalent explicit mapping. Use the readable `all`/`last` spellings in new
YAML configurations. Integer selectors are one-based to preserve Matlab
behavior, so `times.at: 1` selects the first output; `{indices: [1, 3]}`
selects the first and third outputs. `times.axis` is
`hydrodynamic` or `morphological`; `times.tolerance` accepts durations such as
`10 days` or ISO-8601 durations. Measurement-matching tolerances remain scoped
to their measurement settings, for example
`measurements.bed_level.time_tolerance`.
With `times.tolerance: null`, explicit requests select the nearest available
output without a distance limit; a configured tolerance is a hard maximum
distance. Duplicate hydrodynamic times within one second and morphological
times within 60 seconds resolve to the last output in hydrodynamic order.
`duplicate_morphological_times` remains an analysis-level setting and can keep
the first output for morphological duplicates. `time_matching` selects whether
other simulations follow the reference simulation's selected times or use
their own.
`status.stale_after` controls how long output files must remain unchanged before
an incomplete run is reported as stopped; it defaults to one hour and accepts
durations such as `30 minutes`.

Explicit vertical layers use Matlab-style one-based numbers. Set `layers: [1]`
under `vertical` to select the top bed layer. Layer numbers are converted to
zero-based NetCDF array indices internally.

For 3D water-column velocity, `umag_layer` (or
`velocity_magnitude_layered`) reads `mesh2d_ucmag` per water layer. `umag`
prefers the depth-averaged `mesh2d_ucmaga` and retains its existing
`mesh2d_ucmag` fallback. The direct name `mesh2d_ucmag` retains its existing
resolution; use `umag_layer` to require a water-layer dimension.

`time_zone` accepts a fixed UTC offset such as `+01:00`; it is used only when
the map time units have no offset and the MDU does not explicitly set `Tzone`.
Map time units take precedence over explicit MDU `Tzone`, which takes
precedence over the project setting. Conflicts are reported as `V-TIME-002`.
For figures that compare simulations, an explicit `time_zone` sets the displayed zone;
without it, the reference simulation's offset is used. If no offset is known at all, the
figure is shown in UTC with a warning.
`check_corrupt_partitions` defaults to `false`. When `false`, the inspection reads
the time of one partition per sub-run and does not open every partition to look
for corrupt files, so `on_corrupt_output` has no effect until it is set to `true`.
Set it to `true` to read every partition of every selected sub-run and apply
`on_corrupt_output`; this is slow on large projects.
`on_corrupt_output` controls selected outputs with corrupt partitions: `mask`
keeps the output and masks affected faces, `skip` omits it, and `error` rejects
it. `check_boundary_duplicates` defaults to `true` and compares bed levels at
duplicate SMT restart outputs; mismatched `morft` is an error (`V-OUT-032`) and
different bed levels are a warning (`V-OUT-033`).
`check_map_headers` defaults to `false`; set it to `true` to open every
discovered map file briefly during discovery and verify its NetCDF header. The
default avoids thousands of network-file opens for large SMT runs.

Map drawing options belong to the shared `map` block. In particular, use
`map.render` (`polygons`, `raster`, or `auto`) for map rendering. Global figure
style is configured under `figure`; analysis-level values override only the
fields explicitly set there. Automatic map colour limits use only the faces
visible in each extent. For a one-sided limit such as `[5, null]`, if all
visible values fall below the configured bound, the automatic bound is extended
slightly beyond it; the adjustment is recorded in the diagnostic log.
For difference comparisons (`difference_time`, `difference_simulation`,
`difference_simulation_time` and `difference_simulation_relative`), automatic
colour limits are symmetric around zero: `[-m, m]` with `m` the largest absolute
finite value. A limit that is set explicitly is used as given; a bound set on
one side only keeps its data-derived other side.

Set `movie: {total_duration_s: 40}` on a `map2d` analysis to write one MP4 for each
subject, variable, comparison, extent, and colour-limit set, lasting 40 s in total.
Frames are ordered by hydrodynamic time, and each frame gets an equal share of the
total. Use `movie: {duration_s: 0.5}` instead to set the duration of each frame.
The two options are mutually exclusive. MP4 encoding requires the optional `movies`
extra (`d3dplot[movies]`).

A `profile` analysis accepts `comparisons: [value, difference_time, difference_simulation]`.
`difference_time` subtracts the first selected time, and `difference_simulation`
subtracts the reference simulation (`reference_simulation`) at the matching time. The
differences are available for the `profile` and `section` views; `difference_simulation`
is not available for `section`. `figure.show_initial` defaults to `false`, so the
first selected time is omitted; set it to `true` to include it. It applies to the `profile`
view only and has no effect on `section`. `figure.variable_limits` (a list, or a dictionary keyed by
variable and comparison) sets the vertical axis of each profile figure. A list with
several rows draws one figure per row, in its own `l<n>/` folder.

Set `movie: {total_duration_s: 40}` (or `duration_s`, mutually exclusive, as for `map2d`)
on a `profile` analysis to write one `movie.mp4` in each figure folder. Each folder holds
one variable, line, selection, comparison and limit set, and its frames follow the
selected times, with reused figures included. A `movie` block needs the `profile` or
`section` view; `space_time` figures are not included. Movies start at the first plotted
time, so the initial time is skipped unless `figure.show_initial` is `true`.

A `section` view (`views: [section]`, with `vertical: all`) draws the layers as coloured
bands along the line. Sediment variables use the bed layers, other variables the water
column. `figure.variable_limits` sets the colour scale per variable and comparison, and
takes one row per figure (a single row applies to every `elevation_limits` row). Example:

```yaml
figure:
  elevation_limits: [[null, null], [-2, 6]]
  variable_limits:
    mean_grain_size_arithmetic:
      difference_time: [[-0.03, 0.03]]
```

Limit rows are checked when the configuration is loaded:

- An empty row list (`[]`, or an empty comparison list in the dictionary form) is
  rejected (V-CFG-001). Use `null` for automatic limits.
- A section figure pairs `elevation_limits` and `variable_limits` one row per figure, for every
  variable and comparison. A single row on either side applies to all figures.
  Otherwise the counts must match; a mismatch is an error (V-CFG-005) and stops the run.
- A dictionary form with no entry for a variable or comparison that the analysis uses
  gets automatic limits for it. Validation reports this as a warning (V-CFG-006) that
  names the missing entries. A flat list applies to every variable and comparison, so
  it never triggers V-CFG-006.
- `figure.time_limits` is a list of `[start, end]` rows of timezone-aware ISO datetimes,
  with `null` for an open end. A naive datetime or a start that is not before its end is
  rejected (V-CFG-007). Each row is a display window: it zooms the time axis (HIS `line`)
  or the vertical time axis (HIS `x_t`, profile `space_time`, map1d `space_time`), and
  never changes the data, `times` or the `difference_time` baseline. Profile `line` views
  do not read `time_limits`, because their horizontal axis is distance. With several
  rows, each figure goes in its own `l<n>/` folder. A window with fewer than two times is
  skipped with a note in the `.dia` file, unless it is the full span, which is an error.
  Window rows pair with the other limit rows as section figures do: one row on either side
  applies to all, otherwise the counts must match (V-CFG-008). For HIS `line` the other
  side is `variable_limits`; for `x_t`, profile `space_time` and map1d `space_time` it is
  the (distance, colour) rows.

`language` selects English (`en`), Dutch (`nl`), or Spanish (`es`) labels.
`labels.vertical_datum` controls the datum shown for reference elevations, and
`labels.extra_dictionaries` lists additional translation CSVs. See
[Labels](./labels.md) for their format and the label-building API.

## HIS station time series

A `his` analysis plots time series from Flow FM `*_his.nc` files (found in the MDU
`OutputDir`) and from Delft3D 4 `trih` files (the case's `.mdf` gives the time origin).
Observation stations, cross-sections, hydraulic structures and laterals are all
"locations" in the HIS file, and they are selected the same way. Example:

```yaml
analyses:
  - analysis: his
    locations: [1, "Station_A", "Driel_Z"]
    variables: [water_level, crest_level]
    comparisons: [value, difference_simulation]
    views: [line]
```

- `locations` takes `all`, one-based station indices, or exact names as written in the
  file (stations, cross-sections, general structures, weirs, gates and laterals). Booleans
  and duplicate names are rejected, and a HIS analysis needs `locations`.
- `variables` is one list for all locations. It needs at least one entry.
- An explicit location must have every listed variable, otherwise the run fails. With
  `locations: all`, a location without a listed variable is skipped, and the `.dia`
  counts the skipped pairs. For example, `crest_level` applies to structures and weirs,
  and `gate_height` to general structures only.
- Location kinds and their variables (FM):
  - stations: `water_level`, `water_depth`, `salinity`, `velocity_magnitude`, and
    `bed_level` for trih;
  - general structures: `crest_level`, `gate_height`, `discharge`;
  - weirs: `crest_level`, `discharge`;
  - gategen structures: `crest_level`, `flow_through_height`, `discharge`;
  - cross-sections: `discharge`, `area`, `velocity`;
  - laterals: `prescribed_discharge`, `realized_discharge`.
  A trih constituent is named as in `NAMCON` (matched case-insensitively). Multi-layer
  variables are rejected. Trih files have no structures or cross-sections.
- Non-station locations use the `line` view only. Figures go to
  `his/<variable>/structures/<name>/` for structures, `his/<variable>/cross_sections/<name>/`
  for cross-sections and `his/<variable>/laterals/<name>/` for laterals.
- `comparisons`: `value` draws each simulation's series in its own folder.
  `difference_simulation` subtracts the reference simulation (`reference_simulation`)
  and is written to the reference's folder; it needs a reference. `difference_time` is
  not available for HIS.
- `times` supports `at: all` only, and `time_matching: reference` (the default).
  Differences interpolate each compared series linearly onto the reference times.
  Masked samples are bridged, and times outside the compared series are left out.
- `times.tolerance` is unset by default, which means no distance limit. A configured
  value is the largest allowed distance from a reference time to the nearest valid
  compared sample.
- `views` (default `[line]`):
  - `line`: `his/<variable>/<location>/<comparison>/all_times.png`, one line per simulation.
    Non-station locations go to the group folders above. `figure.variable_limits` (a list, or a
    dictionary keyed by variable and comparison) sets the vertical axis. A list with
    several rows draws one figure per row, in its own `l<n>/` folder, as for `profile`.
    Example: `variable_limits: {gate_height: {value: [[null, null], [0, 0.6]]}}` gives
    `gate_height/structures/<name>/value/l1/` (automatic axis) and `l2/` (0 to 0.6).
  - `all_stations`: one figure per simulation and variable, one line per station.
  - `convergence`: the standard deviation of each station's raw values over the last
    `convergence_time` (default `1 h`) before each simulation's final time. It is
    written once per variable and layer in the reference simulation's folder, so it
    needs `reference_simulation`.
  - `x_t`: a river-km by time colour figure per simulation, variable and layer, in
    that simulation's folder. Each station's river km is taken from the nearest point
    in `river_km_file`, and the placement distance is logged to the `.dia`. Colour
    limits are automatic.
- `vertical`: `all` (default) or `layers: [...]`, one-based from the bottom of the
  stored layer axis. Each layer is written to its own `layer-<n>` folder.
- `filter: godin` applies the Godin tidal filter (24 h, 24 h, 25 h running means)
  and draws the filtered lines over the raw ones. It needs about 70 h of hourly data,
  so shorter series give no filtered output, and a `.dia` message says so.
- `measurements` overlays measured station series in black on the value line figures
  and the `all_stations` figures. It takes a CSV `catalogue` (columns `station`, `variable`,
  `file`, `factor` and optional `layer`) and an optional `time_zone` for naive times.
- `river_km_file` is required for the `x_t` view.

Figures are cached: each (station, variable, simulation, layer) series is stored under
`cache/data/his/<variable>/`, and each non-station series under
`cache/data/his/<group>/<variable>/` (group `structures`, `cross_sections` or `laterals`),
so later figures reuse it.

A variable without an entry keeps automatic limits. Each variable and comparison
needs exactly one row, and rows are `[lower, upper]` pairs (`null` is not accepted here).

## Execution and sharding

```yaml
execution:
  executor: processes
  workers: null
  shard: null
  process_block_times: 50
  slurm:
    nodes: 1
    tasks_per_node: 4
    partition: 4vcpu
    time_limit: "12:00:00"
    job_name: null
```

`execution.shard` uses the zero-based `i/N` form and selects tasks by a stable
digest of their canonical task keys. The SLURM stub uses
`execution.slurm.tasks_per_node` as `--cpus-per-task`; only one node per array
job is currently supported. `d3dplot slurm write project.yaml --dry-run`
prints the guarded job template without writing. The template expects the
cluster-visible YAML path in `D3DPLOT_CONFIG`; choose a zero-based array range
at submission time. Automatic submission and the `d3dplot run` command remain
deferred.

## Map measurements

Map2d measurements are configured per variable. CSV catalogues require `time`,
`file`, and `factor` columns; YAML catalogues use the same fields and may also
specify `type`, `crs`, and `value_field`. Catalogue entries accept GeoTIFF,
VRT, and CF raster NetCDF files, or polygon Shapefiles and GeoPackages.
Relative catalogue paths resolve from the working directory, while relative
source-file paths resolve from the catalogue's directory. `paths.mappings`
translates configured paths when moving between Windows and Linux.

```yaml
analyses:
  - analysis: map2d
    variables: [bed_level]
    measurements:
      bed_level:
        catalogue: ./measurements/bed_level.csv
        time_zone: "+01:00"
        time_tolerance: 30 days
        spatial_margin_m: 1000
        mosaic: first
        variable_limits_from_measurements: true
        polygon_filters:
          preset: rws_vakken
```

Naive catalogue timestamps use `measurements.<variable>.time_zone`, then the
model/project fixed UTC offset, and otherwise UTC. A file's values are
multiplied by its catalogue `factor`. Raster tiles are aligned with nearest
neighbour resampling and mosaicked in catalogue order; `mosaic` may be `first`,
`last`, or `mean`. For each plotted time and extent, `time_tolerance` and
`spatial_margin_m` select eligible files. Only tiles from the nearest eligible
survey timestamp are combined; an equal-distance tie selects the earlier
timestamp. Polygon values can be filtered with explicit
fields or the `rws_vakken` preset. Time differences match polygons by ID, then
geometry, then record order with a count check; simulation differences do not
display measurements. Measurements appear in a side-by-side panel sharing the
model's colormap and limits. `variable_limits_from_measurements` uses measurement
values for automatically selected limits. Set `project.crs` when the model grid
does not provide a usable CRS; measurement plotting does not infer the map CRS
from the measurement files.

## Defaults and supported analyses

If omitted, `times.at` defaults to `all`, `times.axis` to `hydrodynamic`, and
`times.tolerance` is unset (`null`), which means unbounded nearest-output
matching for explicit requests. Setting a tolerance limits selection to outputs
within that distance. A morphological time axis requires output `morft` values.
The analysis option `active_sediment_thickness_threshold_m` defaults to
`0.001` m and controls which faces count toward the `morphological_active_area`
quantity (`ba_mor`): a face contributes its cell area when total sediment
thickness is at least the threshold, and zero otherwise.
The arithmetic and geometric mean grain sizes (`dm` and `dg`) are undefined
and return NaN when the sum of sediment fractions is within `1e-8` of zero.

The default figure style is 10 pt DejaVu Sans, 16 × 10 cm at 150 dpi. Map
titles use `yyyy-mm-dd HH:MM` by default; set `figure.time_format` (or an
analysis-level `figure.time_format`) to change it. The format accepts
`yyyy`, `mm`, `dd`, `HH`, `MM`, and `ss` tokens, or Python `strftime`
directives. Every figure picks its colormap from one convention
(`plotting/colormaps.py`): `turbo` for values, `RdYlBu` for time-difference
plots, and `RdYlGn` for differences between simulations
(`difference_simulation`, `difference_simulation_time` and
`difference_simulation_relative`). Set `map.colormap` to override it; a
variable-keyed mapping uses the convention for variables without an entry.
Maps use `auto` rendering and `auto` aspect. Set
`velocity_vectors: scaled` or `normalized` on a value map to draw velocity
arrows from the cached `mesh2d_ucx` and `mesh2d_ucy` components. Scaled arrows
keep one fixed reference scale per view, set by the first frame's maximum
speed, so arrow length shows speed. Normalized arrows show direction only. Every
face is drawn; there is no thinning yet. `mask_range` hides values outside the
configured range. Options that are not implemented in v1 (`view_3d`,
`fixed_weirs`, `export`, and `display_name`) raise V-CFG-001 when set to a
non-default value. The `river_km_statistics` analysis defaults to
`mean_area_weighted` and the `profile` view.

River-km files use the fixed comma-delimited `x, y, label, km` format. The
branch is the label suffix after the first underscore and is matched
case-insensitively. Rijntakken files require `river_km.track`, which selects the
track to use; the track can change the branch label at a given km. For a generic file with
multiple branch tags, set `river_km.branches` to one branch to use throughout or
one branch per requested km centre.

River-km region polygons may contain multiple polygon parts and holes. Their
source CRS must be present; when the model CRS is known, polygons are
transformed before face membership is calculated. Missing or incompatible CRS
information is reported as `V-SMB-002`. Segment polygons are validated by
default. Set `river_km.allow_invalid_segments: true` only when intentionally
accepting invalid segment geometry or overlapping segments; overlapping faces
are still assigned deterministically to the lower segment index and remain
available to diagnostics.

Grain-size mixture quantities (`dm`, `dg`, `d10`, `d50`, and `d90`) use
all sediment fractions. They accept bed-layer selection but reject explicit
`fractions` or `sum_fractions: true` with `V-VAR-003`. Use separate analyses
when other variables need fraction selections.

For river-km `time_series` plots, measurement overlays use the closest
measurement location within `measurements_km_tolerance`. For `difference_time`,
the entire measurement series is offset by the measurement nearest the first
model time, within `measurements_time_tolerance`. If that baseline is missing
or non-finite, the overlay is skipped and `V-MEA-004` is logged.
For grouped `difference_time` figures, each measurement overlay uses its
source's first matched model time, even when the initial difference is not
plotted. A shared measurement with different source baselines is shown once
per distinct baseline.

Use `fraction_grouping` to sum per-fraction SMB statistics into grain-size
classes. It applies only to the named variables, and those names must also
appear in the analysis's `variables` list. Statistics are calculated per
fraction first, then summed into each class; this matches Matlab's SMB
post-statistic grouping.

```yaml
analyses:
  - analysis: river_km_statistics
    variables: [Fak]
    vertical:
      layers: [1]
    fraction_grouping:
      variables: [Fak]
      limits_m: [0.002, 0.016]
      labels: [sand, fine gravel, coarse gravel]
```

`limits_m` must be positive and strictly increasing. With the example above,
diameters below 2 mm are `sand`, diameters from 2 mm to less than 16 mm are
`fine gravel`, and diameters of 16 mm or more are `coarse gravel`. A diameter
exactly on any limit belongs to the higher-size class. Classes with no selected
fractions are omitted. Grouping requires finite positive grain diameters in the
model's `.sed` input and cannot be combined with `sum_fractions`.

The current schema recognizes the built-in `map1d`, `map2d`, and
`river_km_statistics` analyses. A map1d analysis uses explicit one-dimensional
branch chains:

```yaml
  - analysis: map1d
    variables: [h]
    branches:
      - [NRHBR, NRHBR2, WL, WLds]
      - [NRHBR, NRHBR2, PKan2, IJ]
      - [NRHBR, NRHBR2, PKan2, Ned]
    branch_names: [w, k, n]
    branch_titles: [Rhine-Waal, Rhine-IJssel, Rhine-Nederrijn]
    times: {at: all, axis: hydrodynamic}
    views: [space_time]
```

map1d currently reads a single unpartitioned 1D map file and writes figures only
under the configured local `output.root`. The branch-chain reader uses the
quantity registry and removes duplicate coordinates at connected branch
junctions. `variables` accepts canonical registered quantities such as
`water_depth`, `bed_level`, `water_level`, and `velocity_magnitude`, their
aliases, and raw `mesh1d_*` NetCDF names such as `mesh1d_q1`.
map1d, map2d, and river-km cache and figure paths use the same canonical registry
names: `h` is stored as `water_depth`, while `bed_level` keeps its canonical
name. Shared store helpers resolve aliases and assemble these variable-specific
paths consistently across analyses.
A complete annotated example with dummy paths is provided as
`examples/map1d.yml` in the repository.

A map1d `section` view (`views: [section]`, with `vertical: all`) draws a layered
variable as bed layers stacked down from the bed level along the chain, as the
`profile` section does for 2D results. Use it with layered variables such as
`layer_thickness` or `mean_grain_size_geometric`. The horizontal axis is the chain
distance, or river-km when `river_km` is set. Tick labels on the section axes are plain numbers
for small ranges and Matlab-style exponential numbers (`5e+04`, `1.5e+05`) once a tick reaches
10000 in magnitude, chosen from the drawn ticks; the same applies to the 2D `profile` section.
The view makes one figure per chain,
time and comparison. Its `comparisons` are `value` and `difference_time` only.
`figure.elevation_limits` sets the elevation axis and `figure.variable_limits` the colour scale,
as for the 2D section view. This differs from `space_time`, where `variable_limits` sets the
colour scale. `figure.distance_limits` sets the distance axis, as for the line views. A list that mixes layered
and flat variables draws the layered ones in `section` and skips flat variables for
`section` with a message, and the reverse for the other views.

The section values are cached per variable, chain and time, and the bed-layer
interfaces per chain and time, shared by all layered variables of the chain. Both
use the same fingerprint and `reprocess` policy as the flat map1d caches. The
`process` stage writes them and the `plot` stage reuses them.

## Static validation

`d3dplot.validate.validate_config(data)` accepts parsed configuration data and
returns `(project_config, report)`. Pydantic errors become `V-CFG-001` issues
and return `None` for the project; otherwise, the validated project is returned
along with static checks for the reference simulation, duplicate simulation
labels or output roots, and matching row counts when both `figure.distance_limits` and
`figure.variable_limits` are configured as lists. Use `report.is_valid`,
`report.to_text()`, or `report.to_json()` to inspect the result.
`validate_project_config(config)` runs the static checks on an already
validated `ProjectConfig`.

## Output locations and safety

Each simulation writes beneath its own `d3dplot/` folder. The base directory is
chosen in this order:

1. `simulations[*].output_dir`, when set;
2. `output.root`, when `output.root` is set;
3. the simulation folder.

The selected base always contains `d3dplot/`. Since `output.root` is used
directly, multiple simulations cannot share it; assign distinct
`simulations[*].output_dir` values or omit `output.root` for those simulations.

Writing into the simulation folder is the default and is allowed, including
when that folder is on the P-drive (plan D124). Model inputs are never
modified. To keep outputs off the P-drive, set `output.root` or
`simulations[*].output_dir` to a local folder. If you do this, do not list the
run folder in `forbidden_roots`.

`output.forbidden_roots` lists directories that must not contain generated
output. Validation reports `V-OUT-041` when a resolved output root is inside
one of those directories, is not writable, or is an invalid non-empty,
unmarked folder.

Before a write, the store requires a `.d3dplot-output` marker. It creates this
marker only in a new or empty output folder; an existing marked folder can be
reused. Writes are guarded and use same-directory temporary files followed by
an atomic replacement. See [Output store](./output-store.md) for the marker,
guard, and fingerprint APIs.

## Python API

```python
from d3dplot import load_config
from d3dplot.config import apply_overrides, dump_config
from d3dplot.validate import validate_config

config = load_config("project.yaml")
config = apply_overrides(config, ["analyses[0].figure.dpi=300"])
yaml_text = dump_config(config)

validated_config, report = validate_config(config.model_dump(mode="python"))
if not report.is_valid:
    print(report.to_text())
```

Override values are parsed as YAML, so booleans, numbers, lists, dates, and
durations retain their types. Dotted paths and zero-based list indices are
supported.

`dump_config` preserves explicitly configured values so project-level figure
settings continue to be inherited. The resolved-config writer serializes model
defaults and effective analysis figure, reprocess, and replot settings. File
writers are supplied by the caller so runtime outputs can go through the
store's write guard.

## Plotting and provenance replay

`d3dplot plot project.yaml` renders configured map2d analyses from existing
processed caches; it does not reopen model output. Each run stores its fully
resolved configuration as `config/run_<timestamp>.yaml` and updates
`config/latest.yaml` under the reference simulation's `d3dplot/` output folder.
The command also accepts that output folder (or its `config/latest.yaml`) as
input. Use repeated `--set path=value` options for temporary overrides, and
`--simulation`, `--variable`, `--only`, or `--fresh-figures` to narrow or rebuild
the plot stage.

Each PNG records the resolved configuration and the identity needed to replay
that figure. `d3dplot replot path/to/figure.png` regenerates only that map2d
figure; it does not regenerate the other frames or movies. `replot` accepts the
same repeated `--set` overrides. It reports `V-PLOT-005` when the PNG lacks
valid d3dplot provenance or its recorded figure can no longer be reproduced.

## JSON Schema

`d3dplot.config.dump_json_schema()` returns the JSON Schema for the project
configuration. It can be saved as `d3dplot.schema.json` for editor
autocompletion.
