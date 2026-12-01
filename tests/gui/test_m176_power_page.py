# -*- coding: utf-8 -*-
"""M176 A: the power page owns the operator's main-input decisions."""
from __future__ import annotations

from pathlib import Path

import pytest

pytest.importorskip("PySide6")

from PySide6.QtCore import QRect  # noqa: E402
from PySide6.QtWidgets import QApplication, QComboBox  # noqa: E402

from mtkgui.gui.yamlbuild.equipment_config import (  # noqa: E402
    EquipmentConfig,
    emit_equipment_config,
    parse_equipment_config,
)
from mtkgui.gui.yamlbuild.equipment_panel import (  # noqa: E402
    EquipmentConfigPanel,
    dialog_clipping,
)
from mtkgui.ict.netparse import read_text_any_encoding  # noqa: E402
from mtkgui.ict.netparse.bom import load_bom_library  # noqa: E402
from mtkgui.ict.netparse.parser import parse_testable_nets  # noqa: E402

FIXTURES = Path(__file__).parent.parent / "yamlbuild" / "fixtures"
NET = FIXTURES / "NET-96317_A.net"
BOM = FIXTURES / "BOM-96317_minimal.csv"


@pytest.fixture(scope="module")
def qapp():
    return QApplication.instance() or QApplication([])


def _testable() -> dict:
    result = parse_testable_nets(read_text_any_encoding(str(NET)))
    testable = {}
    for rec, category in (*((rec, "Power") for rec in result.power),
                          *((rec, "Clock") for rec in result.clock)):
        testable[rec.name] = {"category": category,
                              "members": list(rec.members)}
    return testable


def _panel(spf: dict | None = None) -> EquipmentConfigPanel:
    panel = EquipmentConfigPanel()
    panel._config.check_run = True
    panel.set_power_input_context(_testable(), str(BOM), spf or {})
    return panel


def _way(panel, net: str):
    return next(way for way in panel._config.power_inputs if way.net == net)


def _row(panel, net: str) -> int:
    return [way.net for way in panel._visible_ways()].index(net)


# ------------------------------------------------------------- the dialog
def test_power_dialog_opens_at_1180_and_clips_nothing(qapp):
    panel = _panel()
    try:
        panel._screen_geometry = lambda: QRect(0, 0, 1920, 1080)
        dialog = panel.open_module("power")
        assert dialog is not None
        qapp.processEvents()
        assert dialog.width() == 1180
        assert dialog_clipping(dialog) == []
    finally:
        panel.deleteLater()


# ---------------------------------------------------------- PSU gate
def test_psu_radio_is_disabled_when_n5747a_is_unavailable(qapp):
    panel = _panel()
    try:
        panel._config.instruments["n5747a"] = False
        panel.refresh_tiles()
        assert panel.src_psu.isEnabled() is False
        assert panel.src_psu.toolTip() == \
            "N5747A PSU is not enabled on 04 Instruments"
        assert panel.src_adapter.isChecked() is True
        assert panel._config.source == "adapter"
        assert not panel.lbl_psu_unavailable.isHidden()
        assert not panel.lbl_psu_gate.isHidden()
        assert panel.lbl_psu_gate.text() == (
            "Disabled — N5747A PSU not available on this station.")
        assert panel.psu_group.isEnabled() is False
    finally:
        panel.deleteLater()


def test_psu_radio_keeps_the_adapter_when_the_psu_returns(qapp):
    panel = _panel()
    try:
        panel._config.instruments["n5747a"] = False
        panel.refresh_tiles()
        panel._config.instruments["n5747a"] = True
        panel.refresh_tiles()
        assert panel.src_psu.isEnabled() is True
        assert panel.src_adapter.isChecked() is True
        assert panel._config.source == "adapter"
        assert panel.lbl_psu_unavailable.isHidden()
        assert panel.lbl_psu_gate.isHidden()
    finally:
        panel.deleteLater()


# ---------------------------------------------------------- connector
def test_connector_cell_offers_the_bom_candidates(qapp):
    panel = _panel()
    try:
        panel._detect_power_inputs(library=load_bom_library(str(BOM))[0])
        row = _row(panel, "DC_5V_IN")
        combo = panel.inputs_table.cellWidget(row, 4)
        assert isinstance(combo, QComboBox)
        items = [combo.itemText(index) for index in range(combo.count())]
        assert any(text.startswith("J45 · ") for text in items)
        assert combo.currentText().startswith("J45")
        assert panel.inputs_table.item(row, 5).text() == "BOM"
    finally:
        panel.deleteLater()


def test_connector_typed_by_the_operator_reads_manual(qapp):
    panel = _panel()
    try:
        panel._detect_power_inputs(library=load_bom_library(str(BOM))[0])
        way = _way(panel, "DC_5V_IN")
        row = _row(panel, "DC_5V_IN")
        combo = panel.inputs_table.cellWidget(row, 4)
        combo.setEditText("X99")
        assert way.connector == "X99"
        assert way.connector_source == "manual"
        panel._refresh_power_inputs()
        assert panel.inputs_table.item(row, 5).text() == "manual"
    finally:
        panel.deleteLater()


def test_connector_from_the_spf_reads_spf(qapp):
    spf = {"source": "text",
           "nets": {"DC_5V_IN": ["J45.1", "F1.1", "TP72.1"]},
           "pin_types": {"DC_5V_IN": {"J45.1": "PWR_IN"}}}
    panel = _panel(spf=spf)
    try:
        panel._detect_power_inputs(library=load_bom_library(str(BOM))[0])
        way = _way(panel, "DC_5V_IN")
        assert way.connector == "J45"
        assert way.connector_source == "spf"
        assert way.pin == "1"
        row = _row(panel, "DC_5V_IN")
        assert panel.inputs_table.item(row, 5).text() == "SPF"
        assert panel.inputs_table.item(row, 6).text() == "1"
    finally:
        panel.deleteLater()


# ------------------------------------------------------- round-trip
def test_ict_and_fct_boxes_survive_export_and_load(qapp):
    panel = _panel()
    try:
        panel._detect_power_inputs(library=load_bom_library(str(BOM))[0])
        row = _row(panel, "DC_5V_IN")
        panel.inputs_table.cellWidget(row, 0).setChecked(False)
        panel.inputs_table.cellWidget(row, 1).setChecked(True)
        doc = emit_equipment_config(panel._config)
        entry = next(item for item in doc["power_inputs"]
                     if item["net"] == "DC_5V_IN")
        assert entry["ict"] is False and entry["fct"] is True
        loaded = parse_equipment_config(doc)
        way = next(item for item in loaded.power_inputs
                   if item.net == "DC_5V_IN")
        assert way.ict is False and way.fct is True
        assert way.connector_source == "bom" and way.pin == "1"
    finally:
        panel.deleteLater()


def test_detect_from_bom_keeps_the_operators_connector(qapp):
    panel = _panel()
    try:
        panel._detect_power_inputs(library=load_bom_library(str(BOM))[0])
        way = _way(panel, "DC_5V_IN")
        combo = panel.inputs_table.cellWidget(_row(panel, "DC_5V_IN"), 4)
        combo.setEditText("X99")
        assert way.connector == "X99"
        panel._detect_power_inputs(library=load_bom_library(str(BOM))[0])
        assert way.connector == "X99"
        assert way.connector_source == "manual"
    finally:
        panel.deleteLater()
