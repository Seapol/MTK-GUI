# -*- coding: utf-8 -*-
"""M188 B: node 04 lays out on one screen (FV-57)."""
from __future__ import annotations

from pathlib import Path

import pytest

pytest.importorskip("PySide6")

from PySide6.QtWidgets import QApplication, QTabWidget  # noqa: E402

from mtkgui.gui.yamlbuild.station_resource import (  # noqa: E402
    RESOURCE_TOTALIZER,
    SOURCE_PSU,
    ClockRow,
    StationResource,
    PowerRow,
)
from mtkgui.gui.yamlbuild.station_panel import (  # noqa: E402
    StationResourcePanel,
)

_MODULE_FILE = Path(StationResourcePanel.__module__ and
                    __import__("mtkgui.gui.yamlbuild.station_panel",
                               fromlist=["x"]).__file__)


@pytest.fixture(scope="module")
def qapp():
    return QApplication.instance() or QApplication([])


def _panel(**kwargs) -> StationResourcePanel:
    panel = StationResourcePanel(**kwargs)
    panel.resize(*panel.PREFERRED_DIALOG_SIZE)
    panel.show()
    return panel


def _allocated() -> StationResource:
    """The test_v2_10_equipment fixture: a fully valid PSU plan."""
    cfg = StationResource()
    cfg.check_run = True
    cfg.power_rows = [PowerRow(net="VDD1", channel="daqm908a_1:1")]
    cfg.clock_rows = [ClockRow(net="CLK1", nominal_hz=32768,
                               resource=RESOURCE_TOTALIZER)]
    return cfg


def test_exposes_the_single_screen_grid(qapp):
    panel = _panel()
    try:
        assert panel.PREFERRED_DIALOG_SIZE == (1408, 876)
        assert panel.match_strip is not None
        assert panel.btn_check.text() == "Check availability"
        assert panel.btn_refresh_station.text() == "Refresh from Station"
        assert panel.ate_fixture_card.lbl_title.text() == "ATE FIXTURE"
        assert panel.power_card.lbl_title.text() == "POWER"
        assert panel.ict_card.lbl_title.text() == "ICT"
        assert isinstance(panel.ict_tabs, QTabWidget)
        assert panel.ict_tabs.count() == 3
        assert panel.fct_group is not None
        assert panel.console_bar.lbl_title.text() == "CONSOLE"
        assert panel.networking_bar.lbl_title.text() == "NETWORKING"
    finally:
        panel.deleteLater()


def test_values_and_validate_round_trip(qapp):
    panel = _panel()
    try:
        cfg = _allocated()
        panel.set_values(cfg)
        out = panel.values()
        assert out.source == SOURCE_PSU
        assert out.power_rows[0].channel == "daqm908a_1:1"
        ok, _message = panel.validate()
        assert ok is True
    finally:
        panel.deleteLater()


def test_folded_bars_expand_in_place_and_keep_count(qapp):
    panel = _panel()
    panel._show_pane(2)  # M207: the bars live in the FCT pane
    try:
        # M208: both start expanded (an empty FCT pane looked broken)
        assert panel.console_bar.body.isVisible() is True
        assert panel.networking_bar.body.isVisible() is True
        panel.console_bar.header.setChecked(False)
        panel.networking_bar.header.setChecked(False)
        assert panel.console_bar.body.isVisible() is False
        assert panel.networking_bar.body.isVisible() is False
        panel.console_bar.header.setChecked(True)
        panel.networking_bar.header.setChecked(True)
        assert panel.console_bar.body.isVisible() is True
        assert panel.networking_bar.body.isVisible() is True
        # the count lives on the header, so it is visible while folded
        assert panel.networking_bar.badge is not None
        assert panel.console_bar.badge is not None
    finally:
        panel.deleteLater()


def test_ict_tabs_host_the_tables_without_an_inline_dump(qapp):
    panel = _panel()
    try:
        cfg = _allocated()
        cfg.power_rows = [PowerRow(net=f"VDD_{i}",
                                   channel=f"daqm908a_1:{i}")
                          for i in range(1, 81)]
        panel.set_values(cfg)
        assert panel.ict_tabs.count() == 3
        assert panel.ict_editor_buttons["rgnd"].text() == "Open editor"
        assert panel.ict_editor_buttons["clock"].text() == "Open editor"
        assert panel.ict_editor_buttons["rails"].text() == "Open editor"
        assert panel.rgnd_table.rowCount() == 80
        # the table scrolls inside the 354 px card - never an 80-row dump
        assert panel.rgnd_table.height() < 354
    finally:
        panel.deleteLater()


def test_no_module_tile_or_open_module_remains():
    source = _MODULE_FILE.read_text(encoding="utf-8")
    assert "ModuleTile" not in source
    assert "open_module" not in source
    assert not hasattr(StationResourcePanel, "open_module")
