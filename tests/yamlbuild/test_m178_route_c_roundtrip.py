# -*- coding: utf-8 -*-
"""M178: Route C survives the save -> reload ring."""
from __future__ import annotations

import pytest

pytest.importorskip("PySide6")

from PySide6.QtWidgets import QApplication  # noqa: E402

from mtkgui.gui.yamlbuild.block_flow import MARK_STAR  # noqa: E402
from mtkgui.gui.yamlbuild.design_input_rules import (  # noqa: E402
    ROUTE_MISSING,
    missing_route_file,
    route_of,
)
from mtkgui.gui.yamlbuild.model import YamlBuildModel  # noqa: E402
from mtkgui.ict.netparse.route_c import parse_mtk_sheet  # noqa: E402

#: every required field of the modules validate_all() checks
_REQUIRED = {
    "design_input": {
        "product_id": "P001", "part_number": "MTK12345",
        "sw_version": "1.2.3", "hw_version": "A",
        "batch": "MP (Production)",
    },
    "instruments": {
        "psu_visa": "TCPIP0::192.168.1.20::inst0",
        "daq_visa": "GPIB0::9::INSTR", "dmm_visa": "",
        "self_test": "true",
    },
    "parse_ict": {"netlist_file": "design.net"},
    "fct_build": {"flow_steps": "step1\nstep2",
                  "yield_threshold_pct": "98.0",
                  "exception_branch": "stop", "case_link": ""},
}


@pytest.fixture(scope="module")
def qapp():
    return QApplication.instance() or QApplication([])


def _model(route: str = "mtk_sheet", sheet_file: str = "mtk_sheet.xlsx") \
        -> YamlBuildModel:
    model = YamlBuildModel()
    model.enable_all()
    for key, params in _REQUIRED.items():
        model.set_params(key, {**model.get_params(key), **params})
    design = dict(model.get_params("design_input"))
    design["ict_route"] = route
    if route == "mtk_sheet":
        design["ict_mtk_sheet_file"] = sheet_file
    elif route == "excel":
        design["ict_excel_file"] = sheet_file
    model.set_params("design_input", design)
    return model


def test_mtk_sheet_route_and_path_survive_to_effective_dict():
    design = _model().to_effective_dict()["yaml_build"]["modules"][
        "design_input"]
    assert design["ict_route"] == "mtk_sheet"
    assert design["ict_mtk_sheet_file"] == "mtk_sheet.xlsx"


def test_mtk_sheet_yaml_reloads_unchanged():
    model = _model()
    reloaded = YamlBuildModel()
    assert reloaded.apply_yaml_dict(
        model.to_effective_dict(), validate_no_ui=False) == []
    design = reloaded.get_params("design_input")
    assert design["ict_route"] == "mtk_sheet"
    assert design["ict_mtk_sheet_file"] == "mtk_sheet.xlsx"


def test_mtk_sheet_project_passes_validate_all():
    assert _model().validate_all() == []


def test_missing_route_file_follows_the_route():
    # each route satisfied
    assert missing_route_file({"ict_route": "files", "spf_file": "s.pdf",
                               "net_file": "n.net", "bom_file": "b.xlsx"}) == ""
    assert missing_route_file({"ict_route": "excel",
                               "ict_excel_file": "e.xlsx"}) == ""
    assert missing_route_file({"ict_route": "mtk_sheet",
                               "ict_mtk_sheet_file": "m.xlsx"}) == ""
    # each route with its one file empty returns the exact text
    assert missing_route_file({"ict_route": "files"}) == ROUTE_MISSING["files"]
    assert missing_route_file({"ict_route": "excel"}) == ROUTE_MISSING["excel"]
    assert missing_route_file(
        {"ict_route": "mtk_sheet"}) == ROUTE_MISSING["mtk_sheet"]
    # an unknown route falls back to files
    assert route_of({"ict_route": "bogus"}) == "files"
    assert missing_route_file({"ict_route": "bogus"}) == ROUTE_MISSING["files"]


def _page():
    from mtkgui.yaml_build_page import YamlBuildPage
    return YamlBuildPage()


def _identity():
    return {"product_id": "P001", "part_number": "MTK12345",
            "sw_version": "1.2.3", "hw_version": "A",
            "batch": "MP (Production)"}


def test_gating_opens_node_02_for_a_mtk_sheet_project(qapp):
    page = _page()
    try:
        base = {**_identity(), "ict_route": "mtk_sheet"}
        page.model.set_params("design_input",
                              {**base, "ict_mtk_sheet_file": "m.xlsx"})
        page.model.set_mark("design_input", MARK_STAR)
        assert page.module_openable("parse_ict") is True
        # without the sheet the blocked reason names the MTK sheet, not SPF
        page.model.set_params("design_input",
                              {**base, "ict_mtk_sheet_file": ""})
        reason = page._blocked_reason("parse_ict")
        assert "MTK ICT Excel Sheet" in reason
        assert "SPF" not in reason
    finally:
        page.deleteLater()


def test_gating_opens_node_02_for_an_excel_project(qapp):
    page = _page()
    try:
        page.model.set_params("design_input",
                              {**_identity(), "ict_route": "excel",
                               "ict_excel_file": "sheet.xlsx"})
        page.model.set_mark("design_input", MARK_STAR)
        assert page.module_openable("parse_ict") is True
    finally:
        page.deleteLater()


def test_files_route_still_refuses_a_project_without_all_three(qapp):
    page = _page()
    try:
        page.model.set_params("design_input",
                              {**_identity(), "ict_route": "files",
                               "spf_file": "s.pdf", "net_file": "n.net"})
        page.model.set_mark("design_input", MARK_STAR)
        assert page.module_openable("parse_ict") is False
        assert "BoM" in page._blocked_reason("parse_ict")
    finally:
        page.deleteLater()


def test_route_c_export_then_import_keeps_the_limits(tmp_path):
    from tests.yamlbuild.test_mtk_sheet_writer import _export
    from tests.yamlbuild.test_mtk_sheet_writer import _model as _sheet_model
    model = _sheet_model()
    path = _export(tmp_path, model)
    result = parse_mtk_sheet(str(path))
    rows = result.to_allocation_rows()
    # power net names + R-GND / voltage limits round-trip unchanged
    assert [r["net"] for r in rows["power"]] == ["VDD_1V8", "VDD_3V3"]
    power = {r["net"]: r for r in rows["power"]}
    assert power["VDD_1V8"]["r_gnd_min_ohm"] == "8"
    assert power["VDD_1V8"]["nominal_v"] == "1.800"
    assert power["VDD_1V8"]["lower_v"] == "1.710"
    assert power["VDD_1V8"]["upper_v"] == "1.890"
    # clock net name + nominal / tolerance round-trip unchanged
    assert [r["net"] for r in rows["clock"]] == ["XTAL_32K"]
    clock = rows["clock"][0]
    assert clock["nominal_khz"] == "32.768"
    assert clock["tolerance_ppm"] == "30.5"
