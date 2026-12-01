# -*- coding: utf-8 -*-
"""M174 B: the drawing evidence is live on every parse, and the Excel
route lists the netlist-only inlets.

M172's SPF payload only fired from the manual import button, so a parse
(or a reloaded project) left ``model.imported`` without any ``spf*`` key;
and a workbook route (which carries downstream rails only) never showed
the inlet nets the NET knows.  These tests pin both behaviours.
"""
from __future__ import annotations

import json
from pathlib import Path

import pytest

pytest.importorskip("PySide6")

from PySide6.QtWidgets import QApplication  # noqa: E402

from mtkgui.gui.yamlbuild.wizard_shell import YamlBuildWizard  # noqa: E402

FIXTURES = Path(__file__).parent / "fixtures"
NET = FIXTURES / "NET-96317_A.net"
BOM = FIXTURES / "BOM-96317_minimal.csv"
WORKBOOK = (Path(__file__).parents[1] / "fixtures"
            / "96317_FRDM-IMXRT700_SPREADSHEET_revA_for_production.xlsx")

TEXT_SPF = """# Concept-HDL SPF export
[Drawing]
FRDM-IMXRT700 CPU Board

[Component]
J45 ; CON PWR PLUG

[Net]
DC_5V_IN J45.1@PWR_IN F1.1@PWR
5V_SDA_PSW U17.C2@POWER
5V_USB0_OTG U45.C2@POWER
"""

MISSING_CACHE = ("SPF evidence not loaded - import the drawing again on "
                 "01 Design Input")


@pytest.fixture(scope="module")
def qapp():
    return QApplication.instance() or QApplication([])


def _wizard(spf_file: str = "", net_file: Path = NET,
            bom_file: str = "") -> YamlBuildWizard:
    wizard = YamlBuildWizard()
    wizard._panels["design_input"].set_values({
        "spf_file": spf_file,
        "net_file": str(net_file),
        "bom_file": bom_file,
        "product_id": "96317",
        "part_number": "FRDM-IMXRT700",
        "ict_route": "files",
    })
    return wizard


def _route_b_wizard() -> YamlBuildWizard:
    wizard = YamlBuildWizard()
    wizard._panels["design_input"].set_values({
        "ict_route": "excel",
        "ict_excel_file": str(WORKBOOK),
        "net_file": str(NET),
        "bom_file": str(BOM),
        "product_id": "96317",
        "part_number": "FRDM-IMXRT700",
    })
    return wizard


def _clear_spf(wizard) -> None:
    for key in ("spf", "spf_nets", "spf_bom_diff", "spf_net_only"):
        wizard.model.imported.pop(key, None)


# ---------------------------------------------------------- live SPF
def test_spf_payload_reaches_the_model_on_route_a_parse(qapp, tmp_path):
    spf = tmp_path / "SPF-96317_revA.spf"
    spf.write_text(TEXT_SPF, encoding="utf-8")
    wizard = _wizard(spf_file=str(spf))
    try:
        panel = wizard._panels["parse_ict"]
        wizard._parse_route_a(panel, notify=False)
        assert wizard.model.imported["spf"]["source"] == "text"
        assert "DC_5V_IN" in wizard.model.imported["spf_nets"]
        assert wizard.model.imported.get("spf_net_only") is not None
        # Task 6 consumed the drawing: the inlet is not auto-generated
        entry = wizard.model.imported["testable_nets"]["DC_5V_IN"]
        assert not entry.get("auto_generated")
    finally:
        wizard.deleteLater()


def test_text_spf_is_republished_after_a_project_reload(qapp, tmp_path):
    spf = tmp_path / "SPF-96317_revA.spf"
    spf.write_text(TEXT_SPF, encoding="utf-8")
    wizard = _wizard(spf_file=str(spf))
    try:
        _clear_spf(wizard)                 # a freshly loaded project
        wizard.refresh_spf_payload()
        assert wizard.model.imported["spf"]["source"] == "text"
        assert "DC_5V_IN" in wizard.model.imported["spf_nets"]
    finally:
        wizard.deleteLater()


def test_pdf_index_cache_rebuilds_the_payload_without_a_reimport(
        qapp, tmp_path, monkeypatch):
    monkeypatch.setenv("MTKGUI_WORK_DIR", str(tmp_path))
    from mtkgui.gui.yamlbuild.spf_flow import write_spf_index

    write_spf_index("96317", 38,
                    {"DC_5V_IN", "5V_SDA_PSW", "NOT_A_NET_IN_THE_NET"})
    wizard = _wizard(spf_file="SPF-96317_a.pdf")
    try:
        _clear_spf(wizard)
        wizard.refresh_spf_payload()
        spf = wizard.model.imported["spf"]
        assert spf["source"] == "pdf"
        assert spf["page_count"] == 38
        assert "DC_5V_IN" in spf["text_index"]
        # the NET names present in the index rebuild spf_nets
        assert wizard.model.imported["spf_nets"] == {
            "DC_5V_IN", "5V_SDA_PSW"}
    finally:
        wizard.deleteLater()


def test_missing_spf_cache_is_a_warning_not_silence(
        qapp, tmp_path, monkeypatch):
    monkeypatch.setenv("MTKGUI_WORK_DIR", str(tmp_path / "empty"))
    wizard = _wizard(spf_file="SPF-96317_a.pdf")
    logs: list[tuple[str, str]] = []
    wizard.task_log.connect(lambda level, msg: logs.append((level, msg)))
    try:
        _clear_spf(wizard)
        wizard.refresh_spf_payload()
        assert any(level == "WARNING" and msg == MISSING_CACHE
                   for level, msg in logs)
        assert wizard.model.imported["spf_audit"] == [MISSING_CACHE]
        assert "spf" not in wizard.model.imported
    finally:
        wizard.deleteLater()


# -------------------------------------------------- netlist-only inlets
def _detect(wizard):
    panel = wizard._panels["parse_ict"]
    wizard._parse_route_b(panel, notify=False)
    wizard.goto("equipment")
    equipment = wizard._panels["equipment"]
    equipment._detect_power_inputs()
    return equipment


def test_power_input_card_shows_the_three_ways_after_a_parse(qapp):
    """Route A carries the inlets in its own rows; the Excel route reaches
    the same three through the netlist-only path (B.3)."""
    # Route A: the NET parse itself carries the inlet members
    wizard = _wizard(bom_file=str(BOM))
    try:
        panel = wizard._panels["parse_ict"]
        wizard._parse_route_a(panel, notify=False)
        wizard.goto("equipment")
        equipment = wizard._panels["equipment"]
        equipment._detect_power_inputs()
        table = equipment.inputs_table
        nets = [table.cellWidget(row, 2).currentText()
                for row in range(table.rowCount())]
        assert nets[:3] == ["DC_5V_IN", "5V_SDA_PSW", "5V_USB0_OTG"]
        for row in range(3):
            assert table.item(row, 7).text() not in ("", "—")
    finally:
        wizard.deleteLater()
    # Route B: the workbook lacks the inlets; the recorded NET supplies them
    wizard = _route_b_wizard()
    try:
        equipment = _detect(wizard)
        table = equipment.inputs_table
        nets = [table.cellWidget(row, 2).currentText()
                for row in range(table.rowCount())]
        assert nets[:3] == ["DC_5V_IN", "5V_SDA_PSW", "5V_USB0_OTG"]
        for row in range(3):
            assert table.item(row, 7).text() not in ("", "—")
            assert table.cellWidget(row, 2).toolTip() == \
                "netlist only - not in the test sheet"
    finally:
        wizard.deleteLater()


def test_excel_route_lists_the_netlist_only_inlets(qapp):
    wizard = _route_b_wizard()
    try:
        equipment = _detect(wizard)
        by_net = {way.net: way for way in equipment._config.power_inputs}
        for net in ("DC_5V_IN", "5V_SDA_PSW", "5V_USB0_OTG"):
            assert by_net[net].evidence_source == "net"
            assert by_net[net].tier >= 0
            assert by_net[net].evidence
        assert by_net["DC_5V_IN"].tier == 0
        assert by_net["5V_SDA_PSW"].tier == 1
        assert by_net["5V_USB0_OTG"].tier == 1
        # a workbook rail that ranks is still a parse-driven way
        assert not any(way.evidence_source == "net"
                       for way in equipment._config.power_inputs
                       if way.net == "SYS_5V0")
    finally:
        wizard.deleteLater()


def test_netlist_only_ways_do_not_add_allocation_rows(qapp):
    wizard = _route_b_wizard()
    try:
        panel = wizard._panels["parse_ict"]
        wizard._parse_route_b(panel, notify=False)
        before = json.dumps(wizard.model.imported["testable_nets"],
                            sort_keys=True, default=str)
        count_before = len(wizard.model.imported["testable_nets"])
        pack_before = wizard.model.get_parsed_nets()
        wizard.goto("equipment")
        equipment = wizard._panels["equipment"]
        equipment._detect_power_inputs()
        after = json.dumps(wizard.model.imported["testable_nets"],
                           sort_keys=True, default=str)
        assert after == before
        assert len(wizard.model.imported["testable_nets"]) == count_before
        assert count_before == 16
        # the parsed net lists (the allocation source) are untouched too
        assert wizard.model.get_parsed_nets() == pack_before
        assert len(wizard.model.get_parsed_nets()["power_nets"]) == 16
    finally:
        wizard.deleteLater()
