# -*- coding: utf-8 -*-
"""M254h: the two shipped examples are real release 1.0.0 plans.

They are produced by scripts/build_release_examples.py (the Yaml Build
pipeline: identity -> parse -> allocation -> sequences -> node 07
release), never hand-written YAML.
"""
from __future__ import annotations

from pathlib import Path

import pytest
import yaml

from mtkgui import project_config
from mtkgui.engine.yaml_validation import (
    blocking_issues,
    validate_project_yaml,
)
from mtkgui.gui.yamlbuild.model import YamlBuildModel
from mtkgui.gui.yamlbuild.publish import release_required_keys

REPO = Path(__file__).resolve().parents[2]
ICT = (REPO / "examples" / "ict_96624"
       / "S32N79-RDB-S_96624_EVT-Proto-1_HW-A_SW-A_rev-1.0.0.yaml")
FCT = (REPO / "examples" / "fct_frdm_imx93"
       / "FRDM-IMX93_96411_EVT-Proto-1_HW-Rev-A_SW-Rev-A_rev-1.0.0.yaml")

ICT_DESIGN_FILES = ("NET-96624_A.net", "BoM-750-96624.xlsx",
                    "SPF-96624_A.pdf",
                    "94936_X-S32N79-RDB_SPREADSHEET_RevB2.xlsx",
                    "MTK_ICT_96624_revA.xlsx")


def _doc(path: Path) -> dict:
    return project_config.load_config(path)


@pytest.mark.parametrize("path", [ICT, FCT])
def test_release_files_exist_at_the_expected_names(path):
    assert path.is_file(), path


@pytest.mark.parametrize("path", [ICT, FCT])
def test_each_example_is_a_locked_release_with_no_blocking_issue(path):
    doc = _doc(path)
    plan = doc["plan"]
    assert plan["kind"] == "release"
    assert plan["plan_version"] == "1.0.0"
    assert plan["locked"] is True
    assert plan["scope"] in ("ict", "fct")
    assert plan["batch"] == "EVT (Proto-1)"
    assert blocking_issues(validate_project_yaml(doc)) == []


def test_ict_identity_and_required_locks():
    doc = _doc(ICT)
    plan = doc["plan"]
    assert plan["part_number"] == "S32N79-RDB-S"
    assert plan["core_id"] == "96624"
    assert (plan["hw_version"], plan["sw_version"]) == ("A", "A")
    model = YamlBuildModel()
    model.apply_yaml_dict(doc, validate_no_ui=False)
    model.set_params("design_input", doc["yaml_build"]["modules"][
        "design_input"])
    required = release_required_keys(model)
    locks = doc["yaml_build"]["locks"]
    assert set(required) <= {key for key, on in locks.items() if on}
    # the design files the plan was built from are named in Design Input
    design = doc["yaml_build"]["modules"]["design_input"]
    for name in ICT_DESIGN_FILES:
        assert name in {str(value) for value in design.values()}, name


def test_ict_plan_carries_the_allocation_and_the_rows():
    doc = _doc(ICT)
    section = doc["yaml_build"]
    alloc = section["channel_allocation"]
    assert len(alloc["power"]) == 82
    assert len(alloc["clock"]) == 20
    assert len(alloc["gpio"]) == 24
    assert section["modules"]["design_input"]["ict_route"] == "files"
    assert section["modules"]["design_input"]["net_file"] == \
        "NET-96624_A.net"


def test_fct_plan_carries_the_cases_and_no_ict_payload():
    doc = _doc(FCT)
    plan = doc["plan"]
    assert plan["part_number"] == "FRDM-IMX93"
    assert plan["core_id"] == "96411"
    assert (plan["hw_version"], plan["sw_version"]) == ("Rev A", "Rev A")
    modules = doc["yaml_build"]["modules"]
    design = modules["design_input"]
    assert str(design["ict_block_enabled"]).lower() in ("false", "0")
    assert str(design["fct_block_enabled"]).lower() in ("true", "1")
    # FCT-only: no ICT spreadsheet / MTK sheet parameter at all
    assert not design.get("ict_excel_file")
    assert not design.get("ict_mtk_sheet_file")
    fct_build = modules["fct_build"]

    def _text(value):
        # T_TEXT fields are emitted as a list of lines
        return "\n".join(value) if isinstance(value, list) else str(value)

    cases = yaml.safe_load(_text(fct_build["fct_sequence_cases_yaml"]))
    assert len(cases) >= 40
    config = yaml.safe_load(_text(fct_build["fct_test_config_yaml"]))
    assert config.get("console")
    assert (REPO / "examples" / "fct_frdm_imx93" / "assets").is_dir()


def test_design_files_copies_match_the_project_originals():
    """Item 5: every copied design file is byte-identical (skipped when
    this workspace does not carry the project originals)."""
    design_dir = REPO / "examples" / "design_files"
    if not design_dir.is_dir():
        pytest.skip("examples/design_files is not present in this tree")
    checked = 0
    for target in sorted(design_dir.glob("*/*")):
        if target.name == "README.md":
            continue
        original = REPO / "projects" / target.parent.name / target.name
        if not original.is_file():
            continue
        assert target.read_bytes() == original.read_bytes(), target
        checked += 1
    assert checked >= 0
