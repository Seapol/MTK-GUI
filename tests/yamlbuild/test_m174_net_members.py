# -*- coding: utf-8 -*-
"""M174 A: the NET member tokens reach ``imported["testable_nets"]``.

The parser always kept ``rec.members`` and ``input_rail_tier`` always
ranked them, but the v2 row dropped them, so every entry carried the test
point only and node 04's input-rail ranking saw ``["TP37.1"]`` instead of
``["F1.1", "J45.1", ...]``.  These tests pin the row field, the wizard
merge and the ranking on the repo fixture files.
"""
from __future__ import annotations

from pathlib import Path

import pytest

pytest.importorskip("PySide6")

from PySide6.QtWidgets import QApplication  # noqa: E402

from mtkgui.gui.yamlbuild.parse_nets_v2 import (  # noqa: E402
    collapse_route_a,
)
from mtkgui.gui.yamlbuild.wizard_shell import YamlBuildWizard  # noqa: E402
from mtkgui.ict.netparse import read_text_any_encoding  # noqa: E402
from mtkgui.ict.netparse.bom import load_bom_library  # noqa: E402
from mtkgui.ict.netparse.parser import parse_testable_nets  # noqa: E402
from mtkgui.ict.netparse.route_b import parse_results_sheet  # noqa: E402
from mtkgui.ict.netparse.rules import input_rail_tier  # noqa: E402

FIXTURES = Path(__file__).parent / "fixtures"
NET = FIXTURES / "NET-96317_A.net"
BOM = FIXTURES / "BOM-96317_minimal.csv"
WORKBOOK = (Path(__file__).parents[1] / "fixtures"
            / "96317_FRDM-IMXRT700_SPREADSHEET_revA_for_production.xlsx")


@pytest.fixture(scope="module")
def qapp():
    return QApplication.instance() or QApplication([])


def _wizard(net_file: Path = NET) -> YamlBuildWizard:
    wizard = YamlBuildWizard()
    wizard._panels["design_input"].set_values({
        "net_file": str(net_file),
        "ict_route": "files",
    })
    return wizard


# ---------------------------------------------------------- row members
def test_route_a_rows_carry_net_members(qapp):
    result = parse_testable_nets(read_text_any_encoding(str(NET)))
    state = collapse_route_a(result)
    row = next(r for r in state.rows if r.name == "DC_5V_IN")
    record = next(r for r in result.power if r.name == "DC_5V_IN")
    assert row.members == list(dict.fromkeys(record.members))
    assert "J45.1" in row.members and "F1.1" in row.members
    # the same field is filled for every collapsed branch
    usb = next(r for r in state.rows if r.name == "5V_SDA_PSW")
    assert "U17.C2" in usb.members
    clock = next(r for r in state.rows
                 if r.name == "DMIC_CLK")
    assert clock.members == ["SJ210.1", "U66.4", "U67.4", "U82.Y6"]


# ----------------------------------------------- testable_nets content
def test_testable_nets_members_include_the_inlets(qapp):
    wizard = _wizard()
    try:
        panel = wizard._panels["parse_ict"]
        wizard._parse_route_a(panel, notify=False)
        testable = wizard.model.imported["testable_nets"]
        assert "J45.1" in testable["DC_5V_IN"]["members"]
        assert "F1.1" in testable["DC_5V_IN"]["members"]
        assert "U17.C2" in testable["5V_SDA_PSW"]["members"]
        # the categories still come from the parse, not from the NET merge
        assert testable["DC_5V_IN"]["category"] == "Power"
    finally:
        wizard.deleteLater()


def test_route_b_rows_merge_the_netlist_members(qapp):
    """A workbook row with no members takes them from the NET file."""
    wizard = _wizard()
    try:
        assert len(parse_results_sheet(str(WORKBOOK)).nets) > 0
        panel = wizard._panels["parse_ict"]
        panel.load_route_b(str(WORKBOOK))
        wizard._sync_allocation_nets(panel.state())
        testable = wizard.model.imported["testable_nets"]
        # DCDC_3V3 is in the workbook AND the NET - the merge fills it
        assert "J53.2" in testable["DCDC_3V3"]["members"]
        assert wizard.model.imported["net_members"]["DCDC_3V3"]
    finally:
        wizard.deleteLater()


# ---------------------------------------------------------------- tiers
def test_input_rail_tier_ranks_the_three_inputs(qapp):
    library, _report, _bom = load_bom_library(str(BOM))
    result = parse_testable_nets(read_text_any_encoding(str(NET)),
                                 library=library)
    records = {rec.name: rec for rec in result.power}
    assert input_rail_tier(records["DC_5V_IN"].members, library) == 0
    assert input_rail_tier(records["5V_SDA_PSW"].members, library) == 1
    assert input_rail_tier(records["5V_USB0_OTG"].members, library) == 1
