# SPDX-License-Identifier: GPL-3.0-or-later
"""Tests for validation reports and static configuration checks."""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

import pytest

from d3dplot.config import ProjectConfig
from d3dplot.validate import (
    ValidationIssue,
    ValidationReport,
    validate_config,
    validate_project_config,
)


def _minimal_data() -> dict[str, Any]:
    return {
        "simulations": [{"path": "model", "label": "reference"}],
        "analyses": [{"analysis": "map2d", "variables": ["bed_level"]}],
    }


@pytest.mark.unit
def test_report_serialization_and_text_summary() -> None:
    issue = ValidationIssue(
        code="V-CFG-002",
        level="error",
        location="reference_simulation",
        message="Reference simulation label 'missing' was not found.",
        hint="Use a configured label.",
    )
    report = ValidationReport((issue,))

    assert not report.is_valid
    assert report.errors == (issue,)
    assert report.warnings == ()
    assert report.to_dict() == {
        "valid": False,
        "issues": [
            {
                "code": "V-CFG-002",
                "level": "error",
                "location": "reference_simulation",
                "message": "Reference simulation label 'missing' was not found.",
                "hint": "Use a configured label.",
            }
        ],
    }
    assert json.loads(report.to_json()) == report.to_dict()
    assert report.to_text() == (
        "Validation failed: 1 error(s), 0 warning(s).\n"
        "ERROR V-CFG-002 at reference_simulation: "
        "Reference simulation label 'missing' was not found.\n"
        "  Hint: Use a configured label.\n"
    )

    empty_report = ValidationReport()
    assert empty_report.is_valid
    assert empty_report.to_text() == "Validation passed: no issues.\n"


@pytest.mark.unit
def test_v_cfg_001_collects_pydantic_errors() -> None:
    data = _minimal_data()
    data["unexpected"] = True
    data["language"] = "fr"
    data["analyses"][0]["unsupported"] = "value"

    config, report = validate_config(data)

    assert config is None
    assert not report.is_valid
    assert len(report.issues) == 3
    assert {issue.code for issue in report.issues} == {"V-CFG-001"}
    assert {issue.location for issue in report.issues} == {
        "unexpected",
        "language",
        "analyses[0].unsupported",
    }


@pytest.mark.unit
@pytest.mark.parametrize("selection", [{"fractions": [1]}, {"sum_fractions": True}])
def test_validation_rejects_fraction_operations_on_grain_size(
    selection: dict[str, Any],
) -> None:
    data = _minimal_data()
    data["analyses"][0].update({"variables": ["d50"], **selection})

    config, report = validate_config(data)

    assert config is not None
    assert [issue.code for issue in report.issues] == ["V-VAR-003"]
    assert report.issues[0].location == "analyses[0].variables"


@pytest.mark.unit
@pytest.mark.parametrize("reference", ["missing", -1, 1])
def test_v_cfg_002_requires_a_valid_reference_simulation(
    reference: str | int,
) -> None:
    data = _minimal_data()
    data["reference_simulation"] = reference

    config, report = validate_config(data)

    assert config is not None
    assert [issue.code for issue in report.issues] == ["V-CFG-002"]
    assert report.issues[0].location == "reference_simulation"


@pytest.mark.unit
def test_v_cfg_003_rejects_duplicate_labels_and_output_roots() -> None:
    data = _minimal_data()
    data["simulations"] = [
        {"path": "model-a", "label": "duplicate", "output_dir": "shared"},
        {"path": "model-b", "label": "duplicate", "output_dir": "shared"},
    ]

    config, report = validate_config(data)

    assert config is not None
    assert [issue.code for issue in report.issues] == [
        "V-CFG-003",
        "V-CFG-003",
    ]
    assert report.issues[0].location == "simulations[1].label"
    assert report.issues[1].location == "simulations[1]"


@pytest.mark.unit
def test_v_cfg_003_rejects_shared_output_root_for_multiple_simulations() -> None:
    data = _minimal_data()
    data["simulations"] = [
        {"path": "model-a", "label": "a"},
        {"path": "model-b", "label": "b"},
    ]
    data["output"] = {"root": "shared-output"}

    config, report = validate_config(data)

    assert config is not None
    assert [issue.code for issue in report.issues] == ["V-CFG-003"]
    assert report.issues[0].location == "simulations[1]"


@pytest.mark.unit
def test_v_cfg_004_checks_effective_list_axis_limit_row_counts() -> None:
    data = _section_profile_data()
    data["analyses"][0]["views"] = ["profile"]
    data["figure"] = {
        "distance_limits": [[0, 1], [1, 2]],
        "variable_limits": [[0, 1], [1, 2], [2, 3]],
    }

    config, report = validate_config(data)

    assert config is not None
    assert [issue.code for issue in report.issues] == ["V-CFG-004"]
    assert report.issues[0].location == "analyses[0].figure"

    data["figure"]["variable_limits"] = [[0, 1]]
    broadcast_config, broadcast_report = validate_config(data)

    assert broadcast_config is not None
    assert broadcast_report.is_valid


@pytest.mark.unit
def test_v_cfg_004_does_not_compare_dictionary_axis_limits() -> None:
    data = _minimal_data()
    data["figure"] = {
        "distance_limits": [[0, 1], [1, 2]],
        "variable_limits": {"bed_level": {"value": [[0, 1]]}},
    }

    config, report = validate_config(data)

    assert config is not None
    assert report.is_valid


@pytest.mark.unit
def test_validate_project_config_accepts_valid_model() -> None:
    config = ProjectConfig.model_validate(_minimal_data())

    report = validate_project_config(config)

    assert report.is_valid
    assert report.issues == ()


@pytest.mark.unit
def test_v_out_041_rejects_output_roots_inside_forbidden_roots(
    tmp_path: Path,
) -> None:
    protected_root = tmp_path / "protected"
    data = _minimal_data()
    data["simulations"][0]["path"] = str(protected_root / "model")
    data["output"] = {"forbidden_roots": [str(protected_root)]}

    config, report = validate_config(data)

    assert config is not None
    assert [issue.code for issue in report.errors] == ["V-OUT-041"]
    assert report.errors[0].location == "simulations[0].path"
    assert "inside forbidden root" in report.errors[0].message


@pytest.mark.unit
def test_v_out_041_rejects_output_root_that_is_not_writable(
    monkeypatch: pytest.MonkeyPatch,
    tmp_path: Path,
) -> None:
    import d3dplot.validate.checks.config as config_checks

    monkeypatch.setattr(config_checks.os, "access", lambda _path, _mode: False)
    data = _minimal_data()
    data["output"] = {"root": str(tmp_path / "shared")}

    config, report = validate_config(data)

    assert config is not None
    assert [issue.code for issue in report.errors] == ["V-OUT-041"]
    assert "not writable" in report.errors[0].message


def _section_profile_data(**figure: Any) -> dict[str, Any]:
    data = _minimal_data()
    data["analyses"] = [
        {
            "analysis": "profile",
            "variables": ["water_level"],
            "lines": [{"name": "section", "file": "section.pli"}],
            "views": ["section"],
            "vertical": "all",
            "fractions": [1],
        }
    ]
    if figure:
        data["figure"] = figure
    return data


@pytest.mark.unit
def test_empty_limit_row_lists_are_rejected_at_load() -> None:
    config, report = validate_config(_section_profile_data(elevation_limits=[]))
    assert config is None
    assert [issue.code for issue in report.errors] == ["V-CFG-001"]
    assert "use null for automatic limits" in report.errors[0].message

    config, report = validate_config(
        _section_profile_data(variable_limits={"water_level": {"value": []}})
    )
    assert config is None
    assert [issue.code for issue in report.errors] == ["V-CFG-001"]


@pytest.mark.unit
def test_v_cfg_005_flags_section_rows_that_do_not_pair() -> None:
    config, report = validate_config(
        _section_profile_data(
            elevation_limits=[[0, 1], [1, 2]], variable_limits=[[0, 1]] * 3
        )
    )

    assert config is not None
    assert [issue.code for issue in report.errors] == ["V-CFG-005"]
    assert report.errors[0].location == "analyses[0].figure"
    assert (
        "elevation_limits has 2 row(s) and variable_limits has 3 row(s)"
        in report.errors[0].message
    )


@pytest.mark.unit
def test_v_cfg_005_accepts_one_row_broadcast_and_matching_counts() -> None:
    for figure in (
        {"elevation_limits": [[0, 1]], "variable_limits": [[0, 1]] * 3},
        {"elevation_limits": [[0, 1], [1, 2]], "variable_limits": [[0, 1], None]},
    ):
        config, report = validate_config(_section_profile_data(**figure))
        assert config is not None
        assert report.is_valid, figure


def _his_time_data(**figure: Any) -> dict[str, Any]:
    data = _minimal_data()
    data["analyses"] = [
        {
            "analysis": "his",
            "variables": ["water_level"],
            "locations": [1],
            "views": ["line"],
        }
    ]
    data["figure"] = figure
    return data


@pytest.mark.unit
def test_v_cfg_008_flags_time_rows_that_do_not_pair_with_variable_rows() -> None:
    windows = [["2021-01-01T00:00:00Z", None], [None, "2021-01-02T00:00:00Z"]]
    config, report = validate_config(
        _his_time_data(time_limits=windows, variable_limits=[[0, 1]] * 3)
    )

    assert config is not None
    assert [issue.code for issue in report.errors] == ["V-CFG-008"]
    assert "time_limits has 2 row(s) and variable_limits has 3 row(s)" in (
        report.errors[0].message
    )

    config, report = validate_config(
        _his_time_data(time_limits=windows[:1], variable_limits=[[0, 1]] * 3)
    )
    assert config is not None
    assert report.is_valid


@pytest.mark.unit
def test_v_cfg_006_warns_when_dictionary_limits_miss_an_analysis_entry() -> None:
    data = _minimal_data()
    data["analyses"] = [
        {
            "analysis": "profile",
            "variables": ["water_level", "bed_level"],
            "lines": [{"name": "section", "file": "section.pli"}],
            "views": ["profile"],
            "comparisons": ["value", "difference_time"],
        }
    ]
    data["figure"] = {"variable_limits": {"water_level": {"value": [[0, 1]]}}}

    config, report = validate_config(data)

    assert config is not None
    assert report.is_valid
    assert [issue.code for issue in report.warnings] == ["V-CFG-006"]
    assert report.warnings[0].location == "analyses[0].figure.variable_limits"
    assert "water_level (difference_time), bed_level" in report.warnings[0].message

    data["figure"] = {
        "variable_limits": {
            "water_level": {"value": [[0, 1]], "difference_time": [[0, 1]]},
            "bed_level": {"value": [[0, 1]], "difference_time": [[0, 1]]},
        }
    }
    _, complete_report = validate_config(data)
    assert complete_report.issues == ()


@pytest.mark.unit
def test_v_cfg_007_rejects_naive_and_reversed_time_limits() -> None:
    config, report = validate_config(
        _section_profile_data(time_limits=[["2021-01-01T00:00:00", None]])
    )
    assert config is None
    assert [issue.code for issue in report.errors] == ["V-CFG-007"]
    assert "timezone-aware" in report.errors[0].message

    config, report = validate_config(
        _section_profile_data(
            time_limits=[["2021-01-02T00:00:00+00:00", "2021-01-01T00:00:00+00:00"]]
        )
    )
    assert config is None
    assert [issue.code for issue in report.errors] == ["V-CFG-007"]
    assert "start before end" in report.errors[0].message


@pytest.mark.unit
def test_renamed_figure_limit_keys_are_rejected_at_load() -> None:
    config, report = validate_config(_section_profile_data(y_limits=[[0, 1]]))
    assert config is None
    assert [issue.code for issue in report.errors] == ["V-CFG-001"]
    assert "figure.y_limits was renamed" in report.errors[0].message
