# SPDX-License-Identifier: GPL-3.0-or-later
"""Tests for the d3dplot command-line interface."""

from __future__ import annotations

import json
from datetime import UTC, datetime
from pathlib import Path

import pytest
import yaml
from typer.testing import CliRunner

import d3dplot.cli as cli
from d3dplot.analyses.river_km_statistics.plot import RiverKmStatisticsPlotError
from d3dplot.cli import app
from d3dplot.config import load_config
from d3dplot.execution import project_runner
from d3dplot.plotting.stage import ReplotTarget
from d3dplot.store import OutputWriteError
from d3dplot.validate.report import ValidationIssue, ValidationReport

runner = CliRunner()

# The synthetic case has an MDU RefDate that differs from the map time origin (as r209).
SYNTHETIC_EXPECTED_ISSUE_CODES = {"V-MDU-002"}


@pytest.mark.unit
def test_schema_command_prints_project_json_schema() -> None:
    result = runner.invoke(app, ["schema"])

    assert result.exit_code == 0
    schema = json.loads(result.stdout)
    assert "simulations" in schema["properties"]
    assert "analyses" in schema["properties"]


@pytest.mark.integration
@pytest.mark.parametrize(
    ("relative_path", "kind"),
    [
        ("simulations/r001", "smt"),
        ("simulations/fm_partitioned", "fm"),
        ("simulations/fm_single", "fm"),
    ],
)
def test_info_json_reports_synthetic_simulations(
    synthetic_case: Path,
    relative_path: str,
    kind: str,
) -> None:
    result = runner.invoke(
        app,
        ["info", str(synthetic_case / relative_path), "--json"],
    )

    assert result.exit_code == 0, result.output
    summary = json.loads(result.stdout)
    assert summary["kind"] == kind
    assert summary["state"] == "finished"
    assert summary["n_subruns"] >= 1
    assert summary["crs"] == "EPSG:0"
    assert "mesh2d_s1" in summary["raw_variables"]
    assert summary["subruns"][0]["partition_count"] >= 1
    assert summary["subruns"][0]["last_time"] is not None


@pytest.mark.integration
def test_info_text_reports_status_and_variables(synthetic_case: Path) -> None:
    result = runner.invoke(
        app,
        ["info", str(synthetic_case / "simulations" / "fm_single")],
    )

    assert result.exit_code == 0, result.output
    assert "Status: finished" in result.stdout
    assert "CRS: EPSG:0" in result.stdout
    assert "mesh2d_s1" in result.stdout


@pytest.mark.integration
def test_variables_lists_available_raw_and_derived_quantities(
    synthetic_case: Path,
) -> None:
    result = runner.invoke(
        app,
        ["variables", str(synthetic_case / "simulations" / "r001")],
    )

    assert result.exit_code == 0, result.output
    assert "bed_level" in result.stdout
    assert "mesh2d_flowelem_bl" in result.stdout
    assert "mesh2d_s1" in result.stdout
    assert "mesh2d_face_x" in result.stdout
    assert "froude_number" in result.stdout
    assert "Unregistered raw NetCDF variables:" in result.stdout


@pytest.mark.integration
def test_init_writes_valid_starter_and_refuses_overwrite(
    synthetic_case: Path,
    tmp_path: Path,
) -> None:
    simulation = synthetic_case / "simulations" / "r001"
    configuration = tmp_path / "project.yaml"
    result = runner.invoke(
        app,
        ["init", str(simulation), "--output", str(configuration)],
    )

    assert result.exit_code == 0, result.output
    original = configuration.read_text(encoding="utf-8")
    assert original.startswith("# d3dplot starter configuration.")
    assert load_config(configuration).simulations[0].path == simulation.resolve()

    validation = runner.invoke(
        app,
        ["validate", str(configuration), "--format", "json"],
    )
    assert validation.exit_code == 0, validation.output
    payload = json.loads(validation.stdout)
    assert payload["valid"] is True
    assert {
        issue["code"] for issue in payload["issues"] if issue["level"] != "info"
    } == (SYNTHETIC_EXPECTED_ISSUE_CODES)

    overwrite = runner.invoke(
        app,
        ["init", str(simulation), "--output", str(configuration)],
    )
    assert overwrite.exit_code != 0
    assert configuration.read_text(encoding="utf-8") == original


@pytest.mark.integration
def test_init_supports_river_km_statistics(
    synthetic_case: Path,
    tmp_path: Path,
) -> None:
    configuration = tmp_path / "project.yaml"
    result = runner.invoke(
        app,
        [
            "init",
            str(synthetic_case / "simulations" / "r001"),
            "--output",
            str(configuration),
            "--analyses",
            "map2d,river_km_statistics",
        ],
    )

    assert result.exit_code == 0, result.output
    config = load_config(configuration)
    assert [analysis.analysis for analysis in config.analyses] == [
        "map2d",
        "river_km_statistics",
    ]


@pytest.mark.integration
def test_slurm_write_dry_run_does_not_create_output(
    synthetic_case: Path,
    tmp_path: Path,
) -> None:
    output_root = tmp_path / "generated"
    configuration = _write_config(
        tmp_path,
        synthetic_case / "simulations" / "r001",
        ["bed_level"],
        output_root=output_root,
    )

    result = runner.invoke(app, ["slurm", "write", str(configuration), "--dry-run"])

    assert result.exit_code == 0, result.output
    assert "#SBATCH --partition=4vcpu" in result.stdout
    assert '--shard "$SLURM_ARRAY_TASK_ID/$SLURM_ARRAY_TASK_COUNT"' in result.stdout
    assert not output_root.exists()


@pytest.mark.integration
def test_slurm_write_persists_template_inside_marked_output_root(
    synthetic_case: Path,
    tmp_path: Path,
) -> None:
    output_root = tmp_path / "generated"
    configuration = _write_config(
        tmp_path,
        synthetic_case / "simulations" / "r001",
        ["bed_level"],
        output_root=output_root,
    )

    result = runner.invoke(app, ["slurm", "write", str(configuration)])

    script_path = output_root / "d3dplot" / "config" / "slurm_array.sh"
    assert result.exit_code == 0, result.output
    assert script_path.is_file()
    assert (script_path.parent.parent / ".d3dplot-output").is_file()
    assert "d3dplot run" in script_path.read_text(encoding="utf-8")


@pytest.mark.integration
def test_validate_accepts_registered_and_present_raw_variables(
    synthetic_case: Path,
    tmp_path: Path,
) -> None:
    configuration = _write_config(
        tmp_path,
        synthetic_case / "simulations" / "r001",
        ["bed_level", "mesh2d_s1", "mesh2d_face_x"],
        output_root=tmp_path / "generated",
    )

    result = runner.invoke(
        app,
        ["validate", str(configuration), "--format", "json"],
    )

    assert result.exit_code == 0, result.output
    payload = json.loads(result.stdout)
    assert payload["valid"] is True
    assert {
        issue["code"] for issue in payload["issues"] if issue["level"] != "info"
    } == (SYNTHETIC_EXPECTED_ISSUE_CODES)
    assert (tmp_path / "generated" / "d3dplot" / "cache" / "merge_plan.nc").is_file()
    validation_reports = tuple(
        (tmp_path / "generated" / "d3dplot" / "tables").glob("validation_*.json")
    )
    assert len(validation_reports) == 1
    report_payload = json.loads(validation_reports[0].read_text(encoding="utf-8"))
    assert report_payload["valid"] is True
    assert {
        issue["code"] for issue in report_payload["issues"] if issue["level"] != "info"
    } == (SYNTHETIC_EXPECTED_ISSUE_CODES)
    diagnostics = tuple(
        (tmp_path / "generated" / "d3dplot" / "logs").glob("d3dplot_*.dia")
    )
    assert len(diagnostics) == 1
    assert "Validation summary: valid=True" in diagnostics[0].read_text(
        encoding="utf-8"
    )


@pytest.mark.integration
def test_inspect_builds_and_reuses_cache_for_selected_simulation(
    synthetic_case: Path,
    tmp_path: Path,
) -> None:
    output_root = tmp_path / "generated"
    configuration = tmp_path / "project.yaml"
    configuration.write_text(
        yaml.safe_dump(
            {
                "simulations": [
                    {
                        "path": str(synthetic_case / "simulations" / "r001"),
                        "label": "smt",
                        "output_dir": str(output_root / "smt"),
                    },
                    {
                        "path": str(synthetic_case / "simulations" / "fm_single"),
                        "label": "plain",
                        "output_dir": str(output_root / "plain"),
                    },
                ],
                "analyses": [{"analysis": "map2d", "variables": ["bed_level"]}],
                "output": {"root": str(output_root)},
            },
            sort_keys=False,
        ),
        encoding="utf-8",
    )

    first = runner.invoke(
        app,
        ["inspect", str(configuration), "--simulation", "smt"],
    )

    assert first.exit_code == 0, first.output
    assert "smt: one merge plan" in first.stdout
    assert "cache built" in first.stdout
    assert (output_root / "smt" / "d3dplot" / "cache" / "merge_plan.nc").is_file()
    assert not (output_root / "plain" / "d3dplot").exists()
    inspection_reports = tuple(
        (output_root / "smt" / "d3dplot" / "tables").glob("inspection_*.txt")
    )
    assert len(inspection_reports) == 1
    inspection_text = inspection_reports[0].read_text(encoding="utf-8")
    assert "Validation completed with warnings: 0 error(s)" in inspection_text
    assert "WARNING V-MDU-002" in inspection_text
    diagnostics = tuple(
        (output_root / "smt" / "d3dplot" / "logs").glob("d3dplot_*.dia")
    )
    assert len(diagnostics) == 1
    assert "Inspection cache built" in diagnostics[0].read_text(encoding="utf-8")

    second = runner.invoke(
        app,
        ["inspect", str(configuration), "--simulation", "smt"],
    )

    assert second.exit_code == 0, second.output
    assert "cache reused" in second.stdout


@pytest.mark.integration
def test_validate_reports_unknown_variable_suggestions(
    synthetic_case: Path,
    tmp_path: Path,
) -> None:
    configuration = _write_config(
        tmp_path,
        synthetic_case / "simulations" / "r001",
        ["bed_lvel"],
    )

    result = runner.invoke(
        app,
        ["validate", str(configuration), "--format", "json"],
    )

    assert result.exit_code == 1
    report = json.loads(result.stdout)
    assert report["valid"] is False
    errors = [issue for issue in report["issues"] if issue["level"] != "info"]
    assert errors[0]["code"] == "V-VAR-001"
    assert "bed_level" in errors[0]["message"]


@pytest.mark.integration
def test_validate_reports_registered_raw_variable_missing_from_map(
    synthetic_case: Path,
    tmp_path: Path,
) -> None:
    configuration = _write_config(
        tmp_path,
        synthetic_case / "simulations" / "r001",
        ["mean_grain_size_geometric_output"],
    )

    result = runner.invoke(
        app,
        ["validate", str(configuration), "--format", "json"],
    )

    assert result.exit_code == 1
    report = json.loads(result.stdout)
    assert [
        issue["code"] for issue in report["issues"] if issue["level"] != "info"
    ] == ["V-VAR-002"]


@pytest.mark.integration
def test_validate_rejects_line_quantity_without_sampling(
    synthetic_case: Path,
    tmp_path: Path,
) -> None:
    configuration = _write_config(
        tmp_path,
        synthetic_case / "simulations" / "r001",
        ["velocity_parallel"],
    )

    result = runner.invoke(
        app,
        ["validate", str(configuration), "--format", "json"],
    )

    assert result.exit_code == 1
    report = json.loads(result.stdout)
    assert [
        issue["code"] for issue in report["issues"] if issue["level"] != "info"
    ] == ["V-VAR-006"]


@pytest.mark.integration
def test_validate_reports_configuration_schema_errors_as_json(
    tmp_path: Path,
) -> None:
    configuration = tmp_path / "invalid.yaml"
    configuration.write_text("simulations: []\nanalyses: []\n", encoding="utf-8")

    result = runner.invoke(
        app,
        ["validate", str(configuration), "--format", "json"],
    )

    assert result.exit_code == 1
    report = json.loads(result.stdout)
    assert report["valid"] is False
    assert all(issue["code"] == "V-CFG-001" for issue in report["issues"])


def _write_config(
    tmp_path: Path,
    simulation: Path,
    variables: list[str],
    *,
    output_root: Path | None = None,
) -> Path:
    configuration = tmp_path / "project.yaml"
    data: dict[str, object] = {
        "simulations": [{"path": str(simulation), "label": "reference"}],
        "analyses": [{"analysis": "map2d", "variables": variables}],
    }
    if output_root is not None:
        data["output"] = {"root": str(output_root)}
    configuration.write_text(
        yaml.safe_dump(data, sort_keys=False),
        encoding="utf-8",
    )
    return configuration


@pytest.mark.integration
@pytest.mark.parametrize("command", ("validate", "inspect"))
def test_validate_and_inspect_report_diagnostic_output_failures(
    synthetic_case: Path,
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    command: str,
) -> None:
    configuration = _write_config(
        tmp_path,
        synthetic_case / "simulations" / "r001",
        ["bed_level"],
        output_root=tmp_path / "output",
    )

    def fail_diagnostic_setup(*args: object, **kwargs: object) -> None:
        raise OutputWriteError("Output root is not writable.")

    monkeypatch.setattr(cli, "_make_diagnostic_log", fail_diagnostic_setup)

    result = runner.invoke(app, [command, str(configuration)])

    assert result.exit_code == 1
    assert "Could not initialize diagnostic logs: Output root is not writable." in (
        result.output
    )
    assert "Traceback" not in result.output


@pytest.mark.integration
@pytest.mark.parametrize("command", ("inspect", "plot"))
def test_unknown_simulation_selection_uses_usage_exit_code(
    synthetic_case: Path,
    tmp_path: Path,
    command: str,
) -> None:
    configuration = _write_config(
        tmp_path,
        synthetic_case / "simulations" / "r001",
        ["bed_level"],
    )

    result = runner.invoke(
        app,
        [command, str(configuration), "--simulation", "not-configured"],
    )

    assert result.exit_code == 2
    assert "Configured simulation label not found: not-configured" in result.output


@pytest.mark.integration
def test_replot_reports_river_km_plot_errors_cleanly(
    synthetic_case: Path,
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    configuration = _write_config(
        tmp_path,
        synthetic_case / "simulations" / "r001",
        ["bed_level"],
    )
    figure = tmp_path / "figure.png"
    figure.write_bytes(b"test")
    target = ReplotTarget(
        analysis_index=0,
        simulation_label="reference",
        variable="bed_level",
        comparison="value",
        time=datetime.now(UTC),
        extent_index=0,
        color_index=0,
    )
    monkeypatch.setattr(
        cli,
        "read_replot_metadata",
        lambda path: (configuration, target),
    )
    monkeypatch.setattr(cli, "_make_diagnostic_log", lambda *args, **kwargs: None)

    def fail_plot_stage(*args: object, **kwargs: object) -> None:
        raise RiverKmStatisticsPlotError("V-SMB-001", "synthetic plot failure")

    monkeypatch.setattr(cli, "_run_plot_stage", fail_plot_stage)

    result = runner.invoke(app, ["replot", str(figure)])

    assert result.exit_code == 1
    assert "Replot failed: V-SMB-001: synthetic plot failure" in result.output
    assert "Traceback" not in result.output


@pytest.mark.integration
def test_run_inspection_failure_writes_diagnostic_and_debug_logs(
    synthetic_case: Path,
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    configuration = _write_config(
        tmp_path,
        synthetic_case / "simulations" / "r001",
        ["bed_level"],
        output_root=tmp_path / "output",
    )
    inspection_report = ValidationReport(
        (
            ValidationIssue(
                "V-OUT-002",
                "error",
                "synthetic output",
                "Morphological time has unsupported units",
                "Check the output metadata.",
            ),
        ),
    )
    monkeypatch.setattr(
        project_runner,
        "inspect_simulation",
        lambda *args, **kwargs: (None, inspection_report),
    )

    result = runner.invoke(app, ["run", str(configuration), "--serial"])

    assert result.exit_code == 1, result.output
    logs_root = tmp_path / "output" / "d3dplot"
    diagnostic_paths = tuple((logs_root / "logs").glob("d3dplot_*.dia"))
    assert len(diagnostic_paths) == 1
    diagnostic_text = diagnostic_paths[0].read_text(encoding="utf-8")
    assert "Starting simulation discovery:" in diagnostic_text
    assert "Starting output inspection:" in diagnostic_text
    assert "V-OUT-002" in diagnostic_text
    assert "d3dplot stopped" in diagnostic_text
    validation_reports = tuple((logs_root / "tables").glob("validation_*.txt"))
    assert len(validation_reports) == 1
    assert "V-OUT-002" in validation_reports[0].read_text(encoding="utf-8")
    debug_path = diagnostic_paths[0].with_suffix(".log")
    assert debug_path.is_file()
    assert "Starting output inspection:" in debug_path.read_text(encoding="utf-8")
