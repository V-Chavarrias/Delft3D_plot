# d3dplot

[![GitHub Actions CI](https://github.com/V-Chavarrias/Delft3D_plot/actions/workflows/ci.yml/badge.svg?branch=main)](https://github.com/V-Chavarrias/Delft3D_plot/actions/workflows/ci.yml)
[![PyPI version](https://img.shields.io/pypi/v/d3dplot)](https://pypi.org/project/d3dplot/)
[![Python versions](https://img.shields.io/pypi/pyversions/d3dplot)](https://pypi.org/project/d3dplot/)
[![codecov](https://codecov.io/gh/V-Chavarrias/Delft3D_plot/branch/main/graph/badge.svg)](https://codecov.io/gh/V-Chavarrias/Delft3D_plot)

`d3dplot` is a command-line tool that turns D-Flow FM and SMT simulation results
into figures and tables. You describe what you want in a YAML file, and `d3dplot`
reads the model output, processes it once, and writes the figures next to your
simulation.

It is the Python successor of the Matlab tool `D3D_plot`.

## Why d3dplot?

Several tools serve different stages of working with Delft3D results:

- **QuickPlot** is great for quickly inspecting results interactively. It is
  less suited to processing and comparing many simulations, times and
  variables, and does not provide specialised river-km averaging.
- **dfm_tools** is the Python foundation for reading and working with
  D-Flow FM output. `d3dplot` builds on its model-output capabilities and adds
  a configurable processing and plotting workflow: derived quantities,
  comparisons, river-km statistics, cached results and consistent figures.
- **OET Matlab tools** include the original `D3D_plot` for postprocessing and
  plotting. `d3dplot` is its Python successor, bringing those workflows into a
  modern, maintainable package without requiring Matlab. It does not yet
  replace every OET tool or every Matlab `D3D_plot` feature.
- **Delft3D File Manager** visualises model results in the QGIS environment,
  making it useful for exploring results alongside geographic data. It is less
  suited to large, repeated processing and comparison workflows.

Use `d3dplot` when you need reproducible, batch processing: describe analyses
once in YAML, compare simulations or times, and reuse processed data to
produce consistent figures and tables. It complements interactive inspection
and GIS tools rather than replacing them.

An AI assistant can write a plotting script for one result in a few minutes,
and for a quick look that may be enough. The difficulty comes later: rerunning
that script for another simulation, another time or a colleague, when its
choices are buried in code and each new script may differ slightly from the
last. `d3dplot` keeps those choices in a YAML file that is validated before it
runs, computes each quantity once and reuses it for every figure, applies the
same style, labels and units to every figure, and records in a diagnostics file
which times, duplicates and cached results were used. Figures from different
runs can therefore be compared directly and reproduced later. Use an AI
assistant for the one-off figure; use `d3dplot` when the figure has to be
produced again and again.

## Install

Requires Python 3.11, 3.12 or 3.13.

```powershell
python -m pip install d3dplot
d3dplot --help
```

From a source checkout:

```powershell
python -m pip install .
```

## Quick start

```powershell
d3dplot info C:\models\my-run                      # what is in the simulation
d3dplot init C:\models\my-run -o project.yaml      # write a starter configuration
d3dplot validate project.yaml                      # check the configuration
d3dplot run project.yaml                           # process the results and plot
```

`run` processes the results and then makes the figures. Use `process` and `plot`
separately when you want to control each step, and `replot` to redraw a single
figure after you change its settings.

The [user guide](docs/user-guide.md) walks through a complete project.

## Documentation

| Page | Read it to |
| --- | --- |
| [User guide](docs/user-guide.md) | Go from a simulation to figures, step by step. |
| [Command reference](docs/cli.md) | Look up every command and option. |
| [Configuration reference](docs/configuration.md) | Look up every setting in the YAML file, with examples. |
| [Output store](docs/output-store.md) | Find where results, figures, logs and reports are written. |
| [Variables](docs/variables.md) | Find the variable names and aliases you can plot. |
| [Labels](docs/labels.md) | Use labels to refer to simulations and comparisons. |
| [Model input](docs/model-input.md) | Know which model input files d3dplot reads. |
| [Simulation discovery](docs/simulation-discovery.md) | Understand how d3dplot recognises a simulation folder. |
| [Gallery](docs/gallery.md) | See example figures. |
| [Coming from Matlab](docs/from-matlab.md) | Map `D3D_plot` options and workflows to d3dplot. |

The example configuration is in [examples/map1d.yml](examples/map1d.yml).

## Development

Contributors should read [CONTRIBUTING.md](CONTRIBUTING.md). The design decisions
are recorded in [docs/architecture.md](docs/architecture.md).

## Licence

GPL-3.0-or-later. See [LICENSE](LICENSE).
