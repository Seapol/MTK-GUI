# -*- coding: utf-8 -*-
"""M254h: the two shipped examples are real release 1.0.0 plans.

They are produced by scripts/build_release_examples.py (the Yaml Build
pipeline: identity -> parse -> allocation -> sequences -> node 07
release), never hand-written YAML.  M254h-fix: the payload is complete -
the five ICT design files, the Route A parse, the authored 34-row ICT
sequence and the seven projects under examples/design_files/ all ship.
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
ICT_DIR = REPO / "examples" / "ict_96624"
ICT = ICT_DIR / "S32N79-RDB-S_96624_EVT-Proto-1_HW-A_SW-A_rev-1.0.0.yaml"
FCT = (REPO / "examples" / "fct_frdm_imx93"
       / "FRDM-IMX93_96411_EVT-Proto-1_HW-Rev-A_SW-Rev-A_rev-1.0.0.yaml")

ICT_DESIGN_FILES = ("NET-96624_A.net", "BoM-750-96624.xlsx",
                    "SPF-96624_A.pdf",
                    "94936_X-S32N79-RDB_SPREADSHEET_RevB2.xlsx",
                    "MTK_ICT_96624_revA.xlsx")

#: item 5: every project under examples/design_files/ (verbatim copies)
DESIGN_FILES = {
    "29420": ("BOM-750-29420.xlsx", "NET-29420_H.net", "SPF-29420_H1.pdf"),
    "94923": ("BOM-750-94923.xlsx", "NET-94923_A.net", "spf-94923_A.pdf"),
    "95308": ("NET-95308_D.net", "SPF-95308_D1.pdf"),
    "95987": ("NET-95987_B.net", "SPF-95987_a.pdf"),
    "95995": ("NET-95995_A.net", "SPF-95995_a.pdf"),
    "96317": ("96317_FRDM-IMXRT700_SPREADSHEET_revA_for production(1).xlsx",
              "BOM-750-96317.xlsx", "MTK_ICT_96317_revC.xlsx",
              "MTK_ICT_96317_v1.xlsx", "NET-96317_A.net",
              "SPF-96317_a.pdf"),
    "97122": ("97122_X-RING-OPTIC-ETH_SPREADSHEET_revA2.xlsx",
              "BOM-750-97122.xlsx", "NET-97122_A.net", "spf-97122_A.pdf"),
}


def _doc(path: Path) -> dict:
    return project_config.load_config(path)


def _text(value):
    """A T_TEXT field is emitted as a list of lines."""
    return "\n".join(value) if isinstance(value, list) else str(value or "")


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
    design = section["modules"]["design_input"]
    assert design["ict_route"] == "files"
    assert design["net_file"] == "NET-96624_A.net"
    assert design["ict_mtk_sheet_file"] == "MTK_ICT_96624_revA.xlsx"
    # item 2: the real Route A parse travels with the release
    parsed = section["parsed_nets"]
    assert len(parsed["power_nets"]) == 82
    assert len(parsed["clock_nets"]) == 20
    assert len(parsed["gnd_nets"]) == 4
    assert len(parsed["other_nets"]) == 2124
    assert parsed.get("gate_ok") is True
    # item 3: the authored 34-row ICT sequence is part of the release
    cases = section["ict_test_cases"]
    assert len(cases) == 34
    assert sum(1 for c in cases if c.get("enable", True)) == 31


def test_ict_release_restores_parse_and_rows_into_the_model():
    """The release round-trips: node 02's tables and node 05's sequence
    come back from the file (M254b / M254h restore paths)."""
    doc = _doc(ICT)
    model = YamlBuildModel()
    assert model.apply_yaml_dict(doc, validate_no_ui=False) == []
    parsed = model.get_parsed_nets()
    assert len(parsed["power_nets"]) == 82
    assert len(parsed["clock_nets"]) == 20
    assert len(parsed["gnd_nets"]) == 4
    assert len(parsed["other_nets"]) == 2124
    cases = model.get_ict_test_cases()
    assert len(cases) == 34
    assert sum(1 for c in cases if c.get("enable", True)) == 31


def test_ict_plan_ships_the_five_design_files():
    """Item 1: the release sits beside the files it references."""
    for name in ICT_DESIGN_FILES:
        path = ICT_DIR / name
        assert path.is_file(), path
        assert path.stat().st_size > 0, path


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
    cases = yaml.safe_load(_text(fct_build["fct_sequence_cases_yaml"]))
    assert len(cases) == 43
    assert all(c.get("enable", True) for c in cases)
    config = yaml.safe_load(_text(fct_build["fct_test_config_yaml"]))
    assert config.get("console")
    assert (REPO / "examples" / "fct_frdm_imx93" / "assets").is_dir()


def test_fct_deploy_list_is_complete_and_credentials_are_placeholders():
    """M262: connect_wifi.sh is in serial_deploy_files + row 6, and no
    authoring-bench AP credentials ship in the example."""
    doc = _doc(FCT)
    fct_build = doc["yaml_build"]["modules"]["fct_build"]
    config = yaml.safe_load(_text(fct_build["fct_test_config_yaml"]))
    deploy = [f["local"] for f in config["console"]["serial_deploy_files"]]
    assert "assets_FRDM-IMX93/scripts/connect_wifi.sh" in deploy
    assert len(deploy) == 4
    assert config["wifi"]["ap_ssid"] == "YOUR_AP_SSID"
    assert config["wifi"]["ap_password"] == "YOUR_AP_PASSWORD"
    raw = FCT.read_text(encoding="utf-8")
    assert "ChinaNet" not in raw and "dgu3vcgs" not in raw
    script = (REPO / "examples" / "fct_frdm_imx93" / "assets_FRDM-IMX93"
              / "scripts" / "connect_wifi.sh").read_text(encoding="utf-8")
    assert "ChinaNet" not in script and "dgu3vcgs" not in script
    assert "AP_PROFILE_ROUTER_SSID=''" in script
    assert "AP_PROFILE_ROUTER_PASSWORD=''" in script


def test_design_files_are_staged_and_match_the_project_originals():
    """Item 4/5: all seven projects ship, and every copy is byte-identical
    to the ignored originals when this workspace carries them."""
    design_dir = REPO / "examples" / "design_files"
    assert (design_dir / "README.md").is_file()
    for key, names in DESIGN_FILES.items():
        for name in names:
            target = design_dir / key / name
            assert target.is_file(), target
            assert target.stat().st_size > 0, target
            # the originals live under projects/<key>/ (a bench tree may
            # carry the nested projects/projects/<key>/ instead)
            for original in (REPO / "projects" / key / name,
                             REPO / "projects" / "projects" / key / name):
                if original.is_file():
                    assert target.read_bytes() == original.read_bytes(), \
                        target
                    break
