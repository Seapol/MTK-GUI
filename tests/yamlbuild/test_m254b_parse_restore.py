# -*- coding: utf-8 -*-
"""M254b: node 02 restores the saved parse instead of wiping it.

Node 02 is rebuilt empty every time its node dialog opens.  Without the
reverse mapping the three tables came up empty *and* the shell wrote the
empty state back over ``parsed_nets``, so a loaded release showed no
nets at all.
"""
from __future__ import annotations

import pytest

pytest.importorskip("PySide6")

from PySide6.QtWidgets import QApplication, QStackedWidget  # noqa: E402

from mtkgui.gui.yamlbuild.model import YamlBuildModel  # noqa: E402
from mtkgui.gui.yamlbuild.parse_nets_v2 import (  # noqa: E402
    CLOCK_GND_COLUMNS,
    OTHER_COLUMNS,
    POWER_COLUMNS,
    V2NetRow,
    V2ParseState,
    parse_state_from_parsed_nets,
)
from mtkgui.gui.yamlbuild.wizard_shell import (  # noqa: E402
    YamlBuildWizard,
    _parsed_nets_dict,
)
from mtkgui.ict.netparse.model import (  # noqa: E402
    CATEGORY_GND,
    CATEGORY_OTHER,
    CATEGORY_POWER,
    CATEGORY_SE_CLOCK,
)


@pytest.fixture(scope="module")
def qapp():
    return QApplication.instance() or QApplication([])


def _state() -> V2ParseState:
    """2 power + 1 clock + 1 GND + 1 other, with the node-04 hand-off."""
    return V2ParseState(rows=[
        V2NetRow(name="VDD_1V8", category=CATEGORY_POWER,
                 test_point="TP9.1", nominal="1.800 V", power_in="J60.1",
                 primary_input=1, evidence="NAME", status="AUTO"),
        V2NetRow(name="VDD_3V3", category=CATEGORY_POWER,
                 test_point="TP2.1", nominal="3.300 V", power_in="J60.2",
                 evidence="BOM", status="REVIEW",
                 warnings=["no test point (TP / CP)"]),
        V2NetRow(name="CLK_24M", category=CATEGORY_SE_CLOCK,
                 test_point="TP35.1", nominal="24.000 kHz",
                 evidence="PDF", status="AUTO"),
        V2NetRow(name="GND", category=CATEGORY_GND, test_point="TP1.1",
                 evidence="NAME", status="AUTO"),
        V2NetRow(name="GPIO_01", category=CATEGORY_OTHER,
                 evidence="NAME", status="AUTO"),
    ])


def test_round_trip_reproduces_the_persisted_dict():
    parsed = _parsed_nets_dict(_state())
    rebuilt = parse_state_from_parsed_nets(parsed)
    assert _parsed_nets_dict(rebuilt) == parsed
    assert [r.category for r in rebuilt.rows] == [
        CATEGORY_POWER, CATEGORY_POWER, CATEGORY_SE_CLOCK,
        CATEGORY_GND, CATEGORY_OTHER]


def test_reverse_mapping_tolerates_missing_and_unknown_keys():
    state = parse_state_from_parsed_nets({
        "power_nets": ["VDD_1V8"],
        "unexpected": {"ignored": True},
        "net_details": {"VDD_1V8": {"test_point": "TP9.1"}},
    })
    assert state.route == "files"
    assert state.gate_ok is True
    row = state.rows[0]
    assert row.name == "VDD_1V8"
    assert row.nominal == "NA"          # absent -> V2NetRow default
    assert row.confidence == "NA"
    assert state.rows[0].category == CATEGORY_POWER
    # an empty / absent dict is legal, never raises
    assert parse_state_from_parsed_nets({}).rows == []
    assert parse_state_from_parsed_nets(None).rows == []


def _wizard(qapp, parsed=None):
    model = YamlBuildModel()
    if parsed is not None:
        model.set_parsed_nets(parsed)
    wizard = YamlBuildWizard(model=model)
    wizard.resize(1200, 800)
    wizard.show()
    qapp.processEvents()
    return wizard, model


def test_open_restores_the_tables_and_keeps_the_model(qapp):
    parsed = _parsed_nets_dict(_state())
    wizard, model = _wizard(qapp, parsed)
    try:
        panel = wizard._panels["parse_ict"]
        assert panel.state().count(CATEGORY_POWER) == 2
        assert panel.table.rowCount() == 2
        assert panel.table_clock.rowCount() == 2      # clock + GND
        assert panel.table_other.rowCount() == 1
        assert model.get_parsed_nets() == parsed
    finally:
        wizard.deleteLater()


def test_empty_model_keeps_the_table_frame_and_headers(qapp):
    wizard, _model = _wizard(qapp)
    try:
        panel = wizard._panels["parse_ict"]
        qapp.processEvents()
        # the panel is parked in the wizard's hidden host until its node
        # dialog opens - isVisibleTo() is the offscreen-safe check
        assert panel.findChildren(QStackedWidget) == []
        assert panel.table.isVisibleTo(panel) is True
        assert panel.table_other.isVisibleTo(panel) is True
        assert panel.table.columnCount() == len(POWER_COLUMNS)
        assert panel.table_clock.columnCount() == len(CLOCK_GND_COLUMNS)
        assert panel.table_other.columnCount() == len(OTHER_COLUMNS)
        assert panel.empty_power.isVisibleTo(panel) is True
        assert panel.empty_other.isVisibleTo(panel) is True
        assert panel.table.objectName() == "netsTable"
    finally:
        wizard.deleteLater()


def test_panel_controls_carry_short_tip_tooltips(qapp):
    wizard, _model = _wizard(qapp)
    try:
        panel = wizard._panels["parse_ict"]
        for widget in (panel.lbl_power, panel.lbl_clock, panel.lbl_other,
                       panel.table, panel.table_clock, panel.table_other,
                       panel.lbl_summary, panel.btn_parse,
                       panel.btn_auto_sort, panel.chk_spf_override):
            tip = widget.toolTip()
            assert tip.startswith("Tip: "), (widget, tip)
            assert "\n" not in tip
            assert len(tip) < 120
    finally:
        wizard.deleteLater()
