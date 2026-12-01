# -*- coding: utf-8 -*-
"""M171: Main power inputs module in Power On/Off DUT.

The 96317 netlist ranks DC_5V_IN / 5V_SDA_PSW / 5V_USB0_OTG as input
rails, but a rank is not "an input way".  The card lists the parse
candidates with their evidence, the operator confirms them, and the
prompts / PSU line / rails footer follow the confirmed set.
"""
from __future__ import annotations

from pathlib import Path

import pytest

pytest.importorskip("PySide6")

from PySide6.QtCore import QPoint  # noqa: E402
from PySide6.QtWidgets import QApplication  # noqa: E402

from mtkgui.gui.yamlbuild.equipment_config import (  # noqa: E402
    EquipmentConfig,
    PowerInputWay,
    adapter_prompt,
    detect_power_inputs,
    strongest_way,
    validate,
)
from mtkgui.gui.yamlbuild.equipment_panel import (  # noqa: E402
    EquipmentConfigPanel,
)
from mtkgui.ict.netparse import read_text_any_encoding  # noqa: E402
from mtkgui.ict.netparse.parser import parse_testable_nets  # noqa: E402

FIXTURE = Path(__file__).parent / "fixtures" / "NET-96317_A.net"

#: the 96317 BOM entries the evidence strings name
BOM = {
    "F1": {"part_number": "FUSE",
           "description": "FUSE FAST ACTING 5A 32V"},
    "J45": {"part_number": "CON",
            "description": "CON 1 PWR PLUG RA TH 6A 35V"},
    "U17": {"part_number": "IC",
            "description": "IC USB PD TYPE C CURRENT LIMITED PWR SW "
                           "2.5-5.5V"},
    "U45": {"part_number": "IC",
            "description": "IC USB PD TYPE C CURRENT LIMITED PWR SW "
                           "2.5-5.5V"},
}


@pytest.fixture(scope="module")
def qapp():
    return QApplication.instance() or QApplication([])


def _testable() -> dict:
    """The 96317 NET fixture as the node-02 testable_nets mapping."""
    result = parse_testable_nets(read_text_any_encoding(str(FIXTURE)))
    testable: dict = {}
    for record, category in (
            *((rec, "Power") for rec in result.power),
            *((rec, "Clock") for rec in result.clock)):
        testable[record.name] = {"category": category,
                                 "members": list(record.members)}
    return testable


def _panel(testable=None) -> EquipmentConfigPanel:
    panel = EquipmentConfigPanel()
    panel.set_power_input_context(testable or _testable())
    return panel


def _row_nets(panel) -> list[str]:
    table = panel.inputs_table
    # M176: the Net column moved to index 3 (ICT / FCT / Way precede it)
    return [table.cellWidget(row, 3).currentText()
            for row in range(table.rowCount())]


def _row(panel, net: str) -> int:
    return _row_nets(panel).index(net)


def _way(panel, net: str):
    return next(way for way in panel._config.power_inputs if way.net == net)


# ------------------------------------------------------------- the card
def test_main_power_inputs_card_lists_the_three_net_ways(qapp):
    panel = _panel()
    try:
        panel._detect_power_inputs(library=BOM)
        assert _row_nets(panel)[:3] == \
            ["DC_5V_IN", "5V_SDA_PSW", "5V_USB0_OTG"]
        dc = _row(panel, "DC_5V_IN")
        assert _way(panel, "DC_5V_IN").tier == 0
        assert "fuse F1" in panel.inputs_table.item(dc, 9).text()
        assert "PWR PLUG J45" in panel.inputs_table.item(dc, 9).text()
        usb = _row(panel, "5V_SDA_PSW")
        assert _way(panel, "5V_SDA_PSW").tier == 1
        assert "USB-PD current-limited PWR SW U17" in \
            panel.inputs_table.item(usb, 9).text()
        otg = _row(panel, "5V_USB0_OTG")
        assert _way(panel, "5V_USB0_OTG").tier == 1
        evidence = panel.inputs_table.item(otg, 9).text()
        assert "U45" in evidence and "TP89" in evidence
    finally:
        panel.deleteLater()


def test_detect_without_bom_drops_the_two_usb_inlets(qapp):
    panel = _panel()
    try:
        panel._detect_power_inputs(library={})
        assert _row_nets(panel) == ["DC_5V_IN"]
        panel.chk_unranked.setChecked(True)
        nets = _row_nets(panel)
        assert "5V_SDA_PSW" in nets and "5V_USB0_OTG" in nets
        for net in ("5V_SDA_PSW", "5V_USB0_OTG"):
            assert _way(panel, net).tier == -1
    finally:
        panel.deleteLater()


# ------------------------------------------------------------ validation
def _config(ways) -> EquipmentConfig:
    config = EquipmentConfig(check_run=True)
    config.power_inputs = list(ways)
    return config


def test_confirmed_way_requires_an_override_reason_below_tier_zero(qapp):
    way = PowerInputWay(key="way1", label="USB Type-C", net="USB_IN",
                        tier=-1, volts=5.0, amps=1.0, confirmed=True)
    ok, message = validate(_config([way]))
    assert ok is False
    assert "reason required" in message
    way.override = "measured 5 V on the bench inlet"
    assert validate(_config([way])) == (True, "")


def test_two_ways_on_one_net_is_rejected(qapp):
    ways = [
        PowerInputWay(key="way1", label="DC jack", net="DC_5V_IN", tier=0,
                      volts=5.0, amps=5.0, confirmed=True),
        PowerInputWay(key="way2", label="USB Type-C", net="DC_5V_IN",
                      tier=1, volts=5.0, amps=1.0, confirmed=True),
    ]
    ok, message = validate(_config(ways))
    assert ok is False
    assert message == "two ways share DC_5V_IN"


# ------------------------------------------------------------- downstream
def _confirmed_dc_and_usb() -> list[PowerInputWay]:
    return [
        PowerInputWay(key="way1", label="DC jack", net="DC_5V_IN", tier=0,
                      volts=5.0, amps=5.0, confirmed=True,
                      prompt_on="Insert the DC jack (DC_5V_IN), then press Go."),
        PowerInputWay(key="way2", label="USB Type-C", net="5V_USB0_OTG",
                      tier=1, volts=5.0, amps=1.5, confirmed=True,
                      prompt_on="Insert the USB Type-C (5V_USB0_OTG), "
                                "then press Go."),
    ]


def test_power_on_prompt_enumerates_the_confirmed_ways(qapp):
    panel = _panel()
    try:
        ways = _confirmed_dc_and_usb()
        assert adapter_prompt(ways) == (
            "Insert the DC jack (DC_5V_IN), or the USB Type-C "
            "(5V_USB0_OTG), then press Go.")
        panel._config.source = "adapter"
        panel.src_adapter.setChecked(True)
        panel._config.power_inputs = ways
        panel._after_way_change()
        assert "DC jack (DC_5V_IN)" in panel.prompt_on.text()
        assert "USB Type-C (5V_USB0_OTG)" in panel.prompt_on.text()
        assert panel.prompt_on.text().startswith("Insert ")
        assert panel.prompt_on.text().endswith("then press Go.")
    finally:
        panel.deleteLater()


def test_psu_drives_the_strongest_confirmed_way(qapp):
    panel = _panel()
    try:
        ways = _confirmed_dc_and_usb()
        assert strongest_way(ways).net == "DC_5V_IN"
        panel._config.source = "psu"
        panel.src_psu.setChecked(True)
        panel._config.power_inputs = ways
        panel._after_way_change()
        assert panel.lbl_power_drive.text() == \
            "PSU drives DC_5V_IN (DC jack)"
    finally:
        panel.deleteLater()


# ------------------------------------------------------------- the layout
def test_status_row_never_overlaps_the_current_limit_spinbox(qapp):
    panel = _panel()
    try:
        page = panel.page("power")
        page.resize(680, 640)
        page.show()
        qapp.processEvents()
        panel.lbl_psu_status.setText(
            "6 of 6 instruments enabled · DAQ973A available · "
            "DAQM908A #1 available · DAQM908A #2 available · "
            "DAQM907A available · U2355A available")
        qapp.processEvents()
        page.layout().activate()
        qapp.processEvents()
        spin = panel.psu_current
        spin_rect = spin.rect().translated(
            spin.mapTo(page, QPoint(0, 0)))
        status = panel.lbl_psu_status
        status_rect = status.rect().translated(
            status.mapTo(page, QPoint(0, 0)))
        assert not spin_rect.intersects(status_rect), \
            (spin_rect, status_rect)
        assert status.height() >= 2 * status.fontMetrics().lineSpacing()
    finally:
        panel.deleteLater()
