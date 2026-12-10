# -*- coding: utf-8 -*-
"""M203: Node 07 is the release gate of the whole Yaml Build.

Covers the release naming, the plan header, the scope matrix, the run
gate that only accepts ``plan.kind: release`` and the post-release MTK
sheet rules (revision in the name, blanks kept, structure locked).
"""
from __future__ import annotations

import pytest

pytest.importorskip("PySide6")
pytest.importorskip("openpyxl")

import openpyxl  # noqa: E402
import yaml  # noqa: E402

from mtkgui.gui.yamlbuild.model import YamlBuildModel  # noqa: E402
from mtkgui.gui.yamlbuild.publish import (  # noqa: E402
    build_plan_document,
    plan_filename,
    plan_scope,
    release_required_keys,
)
from mtkgui.project_config import clean_release_component  # noqa: E402


def _model(ict=True, fct=True) -> YamlBuildModel:
    model = YamlBuildModel()
    model.enable_all()
    model.set_params("design_input", {
        "product_id": "96317", "part_number": "MTK12345",
        "sw_version": "1.2.3", "hw_version": "EVT (Proto-1)",
        "batch": "MP (Production)",
        "ict_block_enabled": "true" if ict else "false",
        "fct_block_enabled": "true" if fct else "false",
    })
    model.set_params("parse_ict", {"netlist_file": "design.net"})
    model.set_params("instruments", {
        "psu_visa": "TCPIP0::1.2.3.4::inst0", "daq_visa": "GPIB0::9::INSTR",
        "dmm_visa": "", "self_test": "true"})
    model.set_params("fct_build", {"flow_steps": "step1",
                                   "yield_threshold_pct": "98.0",
                                   "exception_branch": "stop",
                                   "case_link": ""})
    return model


# ------------------------------------------------------------------ naming
def test_release_name_drops_brackets_and_carries_hw_sw():
    model = _model()
    name = plan_filename(model, "release")
    assert name == ("MTK12345_96317_MP-Production"
                    "_HW-EVT-Proto-1_SW-1.2.3_rev-1.0.0.yaml")
    assert "(" not in name and ")" not in name
    assert "Draft" not in name


def test_release_component_handles_underscores():
    """``_`` is the field separator: it must never survive in a name."""
    assert clean_release_component("EVT (Proto-1)", "x") == "EVT-Proto-1"
    assert clean_release_component("A_B", "x") == "A-B"
    assert clean_release_component("  ", "fallback") == "fallback"


def test_release_name_changes_with_the_revision():
    model = _model()
    model.set_plan_version("1.0.7")
    assert plan_filename(model, "release").endswith("_rev-1.0.7.yaml")
    # the Draft name keeps its old shape (B1: only the release changed)
    assert plan_filename(model, "draft").endswith("_rev_1.0.7_Draft.yaml")


# ------------------------------------------------------------- plan header
def test_release_header_carries_the_six_release_fields():
    model = _model()
    for key in release_required_keys(model):
        model.set_locked(key, True)
    document = build_plan_document(model, "release")
    plan = document["plan"]
    assert plan["kind"] == "release"
    assert plan["locked"] is True
    for name in ("scope", "batch", "hw_version", "sw_version",
                 "released_at", "nodes_locked"):
        assert name in plan, name
    assert plan["scope"] == "full"
    assert plan["batch"] == "MP (Production)"       # YAML keeps brackets
    assert plan["nodes_locked"] == 6
    assert "Draft" not in yaml.safe_dump(document, allow_unicode=True)


def test_draft_header_has_no_release_fields():
    plan = build_plan_document(_model(), "draft")["plan"]
    assert plan["kind"] == "draft"
    assert plan["locked"] is False
    assert "scope" not in plan and "released_at" not in plan


# ------------------------------------------------------------------ scopes
@pytest.mark.parametrize("ict,fct,scope,required", [
    (True, True, "full",
     ("design_input", "parse_ict", "firmware", "equipment",
      "build_ict", "build_fct")),
    (True, False, "ict", ("design_input", "parse_ict", "equipment",
                          "build_ict")),
    (False, True, "fct", ("design_input", "firmware", "equipment",
                          "build_fct")),
])
def test_scope_drives_the_required_node_set(ict, fct, scope, required):
    model = _model(ict, fct)
    assert plan_scope(model) == scope
    assert release_required_keys(model) == required


def test_no_scope_means_no_release():
    model = _model(False, False)
    assert plan_scope(model) == "none"
    assert release_required_keys(model) == ()


# ---------------------------------------------------------------- run gate
class _Gate:
    project_path = ""


def _gate_error(path) -> str:
    from mtkgui.test_workflow_page import TestWorkFlowPage

    stub = _Gate()
    stub.project_path = str(path)
    return TestWorkFlowPage._plan_release_error(stub)


def _write(tmp_path, name, plan):
    path = tmp_path / name
    path.write_text(yaml.safe_dump(
        {"plan": plan, "yaml_build": {"plan_version": "1.0.0",
                                      "modules": {}}},
        sort_keys=False), encoding="utf-8")
    return path


def test_run_gate_accepts_only_a_release_kind(tmp_path):
    released = _write(tmp_path, "anything.yaml",
                      {"kind": "release", "locked": True,
                       "plan_version": "1.0.0"})
    assert _gate_error(released) == ""


def test_run_gate_blocks_a_draft_even_with_a_release_file_name(tmp_path):
    draft = _write(tmp_path, "MTK12345_96317_MP-Production"
                             "_HW-A_SW-1.2.3_rev-1.0.0.yaml",
                   {"kind": "draft", "locked": False,
                    "plan_version": "1.0.0"})
    error = _gate_error(draft)
    assert "Draft" in error and "07" in error


def test_run_gate_blocks_a_release_marked_unlocked(tmp_path):
    broken = _write(tmp_path, "broken.yaml",
                    {"kind": "release", "locked": False,
                     "plan_version": "1.0.0"})
    assert "damaged" in _gate_error(broken)


def test_run_gate_ignores_a_missing_file(tmp_path):
    assert _gate_error(tmp_path / "nope.yaml") == ""


# ------------------------------------------------------------ sheet export
POWER = [
    {"net": "VDD_1V8", "test_point": "TP1.1", "r_gnd_min_ohm": "8",
     "nominal_v": "1.800", "lower_v": "1.710", "upper_v": "1.890"},
    # no limits at all: the row must survive with blank cells
    {"net": "VDD_3V3", "test_point": "TP2.1", "r_gnd_min_ohm": "",
     "nominal_v": "", "lower_v": "", "upper_v": ""},
]
CLOCK = [{"net": "XTAL_32K", "test_point": "TP3.1",
          "nominal_khz": "32.768", "tolerance_ppm": "",
          "lower_khz": "", "upper_khz": ""}]


def _sheet_model() -> YamlBuildModel:
    model = _model()
    model.set_channel_allocation({"power": [dict(r) for r in POWER],
                                  "clock": [dict(r) for r in CLOCK]})
    model.set_parsed_nets({"gnd_nets": ["GND", "AGND"]})
    return model


def test_sheet_default_name_carries_the_release_revision():
    from mtkgui.gui.yamlbuild.mtk_sheet_writer import default_mtk_sheet_name

    model = _sheet_model()
    assert default_mtk_sheet_name(model) == \
        "MTK_ICT_96317_MTK12345_revEVTProto1_rev-1.0.0.xlsx"


def test_missing_limits_keep_the_row_and_stay_blank(tmp_path):
    from mtkgui.gui.yamlbuild.mtk_sheet_writer import export_mtk_sheet
    from mtkgui.ict.netparse.route_c import parse_mtk_sheet

    path = tmp_path / "sheet.xlsx"
    export_mtk_sheet(_sheet_model(), str(path))
    result = parse_mtk_sheet(str(path))
    power = {n.name: n for n in result.power}
    assert set(power) == {"VDD_1V8", "VDD_3V3"}      # the row survived
    blank = power["VDD_3V3"]
    assert blank.nominal_v == 0.0 and blank.lower_v == 0.0
    rows = {r["net"]: r for r in result.to_allocation_rows()["power"]}
    assert rows["VDD_3V3"]["nominal_v"] == ""
    assert rows["VDD_3V3"]["lower_v"] == ""
    assert rows["VDD_1V8"]["nominal_v"] == "1.800"


def test_sheet_structure_is_locked_by_the_fingerprint(tmp_path):
    from mtkgui.gui.yamlbuild.mtk_sheet_writer import export_mtk_sheet
    from mtkgui.ict.netparse.route_c import parse_mtk_sheet

    path = tmp_path / "sheet.xlsx"
    export_mtk_sheet(_sheet_model(), str(path))
    parse_mtk_sheet(str(path))                       # pristine: accepted

    book = openpyxl.load_workbook(path)
    ws = book["Voltage"]
    ws.cell(row=7, column=1).value = "NET NAME"      # header renamed
    book.save(path)
    with pytest.raises(ValueError, match="header at Voltage"):
        parse_mtk_sheet(str(path))


def test_sheet_net_rows_cannot_be_added(tmp_path):
    from mtkgui.gui.yamlbuild.mtk_sheet_writer import export_mtk_sheet
    from mtkgui.ict.netparse.route_c import parse_mtk_sheet

    path = tmp_path / "sheet.xlsx"
    export_mtk_sheet(_sheet_model(), str(path))
    book = openpyxl.load_workbook(path)
    ws = book["Voltage"]
    ws.append(["VDD_NEW", "TP9.1", "", "", "", ""])
    book.save(path)
    with pytest.raises(ValueError):
        parse_mtk_sheet(str(path))
