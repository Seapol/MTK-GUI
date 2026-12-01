# -*- coding: utf-8 -*-
"""M175 C2: node 04 follows the declared primary inputs.

A declaration on node 02 becomes a confirmed card way labelled
``Primary Input 1/2/3``; slot 1 owns the PSU line, a declared way
survives a re-detect at tier -1, and the non-Power warning is exact.
"""
from __future__ import annotations

from pathlib import Path

import pytest

pytest.importorskip("PySide6")

from PySide6.QtWidgets import QApplication  # noqa: E402

from mtkgui.gui.yamlbuild.equipment_config import (  # noqa: E402
    EquipmentConfig,
    PowerInputWay,
    emit_equipment_config,
    parse_equipment_config,
)
from mtkgui.gui.yamlbuild.parse_nets_v2 import collapse_route_b  # noqa: E402
from mtkgui.gui.yamlbuild.wizard_shell import (  # noqa: E402
    YamlBuildWizard,
    _parsed_nets_dict,
)
from mtkgui.ict.netparse.route_b import parse_results_sheet  # noqa: E402

FIXTURES = Path(__file__).parent / "fixtures"
NET = FIXTURES / "NET-96317_A.net"
BOM = FIXTURES / "BOM-96317_minimal.csv"
WORKBOOK = (Path(__file__).parents[1] / "fixtures"
            / "96317_FRDM-IMXRT700_SPREADSHEET_revA_for_production.xlsx")


@pytest.fixture(scope="module")
def qapp():
    return QApplication.instance() or QApplication([])


def _wizard(primary_inputs: dict) -> YamlBuildWizard:
    wizard = YamlBuildWizard()
    wizard._panels["design_input"].set_values({
        "ict_route": "excel",
        "ict_excel_file": str(WORKBOOK),
        "net_file": str(NET),
        "bom_file": str(BOM),
        "product_id": "96317",
        "part_number": "FRDM-IMXRT700",
    })
    parsed = _parsed_nets_dict(
        collapse_route_b(parse_results_sheet(str(WORKBOOK))))
    parsed["primary_inputs"] = dict(primary_inputs)
    wizard.model.set_parsed_nets(parsed)
    wizard.goto("equipment")
    return wizard


def test_card_labels_the_declared_ways_primary_input_1_to_3(qapp):
    wizard = _wizard({"1": "DC_5V_IN", "2": "5V_SDA_PSW",
                      "3": "5V_USB0_OTG"})
    try:
        panel = wizard._panels["equipment"]
        ways = {way.net: way for way in panel._config.power_inputs}
        for slot, net in ((1, "DC_5V_IN"), (2, "5V_SDA_PSW"),
                          (3, "5V_USB0_OTG")):
            assert ways[net].primary_slot == slot
            assert ways[net].label == f"Primary Input {slot}"
            assert ways[net].confirmed is True
        assert panel.inputs_table.rowCount() >= 3
    finally:
        wizard.deleteLater()


def test_psu_drives_primary_input_1(qapp):
    # slot 1 is a tier-1 inlet, slot 2 the tier-0 one: the declaration
    # outranks the ranking
    wizard = _wizard({"1": "5V_SDA_PSW", "2": "DC_5V_IN"})
    try:
        panel = wizard._panels["equipment"]
        panel._config.source = "psu"
        panel.src_psu.setChecked(True)
        panel._after_way_change()
        assert panel.lbl_power_drive.text() == \
            "PSU drives 5V_SDA_PSW (Primary Input 1)"
    finally:
        wizard.deleteLater()


def test_a_declared_way_survives_a_detect_at_tier_minus_one(qapp):
    wizard = _wizard({"1": "DCDC_3V3"})
    try:
        panel = wizard._panels["equipment"]
        panel._detect_power_inputs()
        way = next(item for item in panel._config.power_inputs
                   if item.net == "DCDC_3V3")
        assert way.primary_slot == 1
        assert way.label == "Primary Input 1"
        assert way.confirmed is True
        assert way.tier < 0          # the declaration outranks the rank
    finally:
        wizard.deleteLater()


def test_a_declaration_on_a_non_power_net_is_a_warning(qapp):
    wizard = _wizard({"2": "NOT_A_POWER_NET"})
    try:
        panel = wizard._panels["equipment"]
        assert panel.lbl_primary_warning.objectName() == "muted"
        assert panel.lbl_primary_warning.text() == (
            "Primary Input 2 points at NOT_A_POWER_NET which node 02 "
            "does not classify as Power")
        # no warning when the declaration is a node-02 Power net
        way = next(item for item in panel._config.power_inputs
                   if item.net == "NOT_A_POWER_NET")
        assert way.primary_slot == 2
    finally:
        wizard.deleteLater()


def test_export_and_load_carry_the_primary_slot(qapp):
    config = EquipmentConfig()
    config.power_inputs = [PowerInputWay(
        key="way1", net="DC_5V_IN", label="Primary Input 1",
        primary_slot=1, confirmed=True, tier=0)]
    doc = emit_equipment_config(config)
    entry = doc["power_inputs"][0]
    assert entry["primary_slot"] == 1
    loaded = parse_equipment_config(doc)
    assert loaded.power_inputs[0].primary_slot == 1
    assert loaded.power_inputs[0].label == "Primary Input 1"
