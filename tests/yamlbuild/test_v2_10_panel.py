# -*- coding: utf-8 -*-
"""Node 04 Station Resource Qt panel."""
from __future__ import annotations

import pytest

pytest.importorskip("PySide6")

from mtkgui.gui.yamlbuild.station_resource import (  # noqa: E402
    PowerRow, SOURCE_ADAPTER, StationResource)
from mtkgui.gui.yamlbuild.station_panel import (  # noqa: E402
    StationResourcePanel)
from mtkgui.gui.yamlbuild.wizard_shell import YamlBuildWizard  # noqa: E402


def test_instruments_check_does_not_lock_other_tiles():
    panel = StationResourcePanel()
    try:
        # M197: Check availability is a read-only status probe; it never
        # locks or unlocks any editor.
        for key, tile in panel.tiles.items():
            assert tile.isEnabled() is True, key
        panel.btn_check.click()
        for key, tile in panel.tiles.items():
            assert tile.isEnabled() is True, key
    finally:
        panel.deleteLater()


def test_validate_does_not_require_check():
    panel = StationResourcePanel()
    try:
        ok, item = panel.validate()
        assert ok is True
        assert item == ""
    finally:
        panel.deleteLater()


def test_set_values_round_trip():
    panel = StationResourcePanel()
    try:
        cfg = StationResource()
        cfg.check_run = True
        cfg.source = SOURCE_ADAPTER
        cfg.power_rows = [PowerRow(net="VDD1", channel="daqm908a_1:1")]
        panel.set_values(cfg)
        out = panel.values()
        assert out.source == SOURCE_ADAPTER
        assert out.power_rows[0].channel == "daqm908a_1:1"
    finally:
        panel.deleteLater()


def test_wizard_equipment_node_is_valid_before_check():
    wizard = YamlBuildWizard()
    try:
        wizard.goto("equipment")
        # M128: 03/04 need 01 and 02 (and 03) locked to be reachable
        for key in ("design_input", "firmware", "parse_ict"):
            wizard.model.set_locked(key, True)
        wizard._refresh()
        # M197: the availability probe is not a gate.
        assert wizard.flow.step_state("equipment") == "valid"
        # M127: no page-level [Next] any more - the node windows carry
        # the actions (Save Draft / Next) themselves
        assert not hasattr(wizard, "btn_next")
        assert not hasattr(wizard, "btn_save_draft")
        wizard._panels["equipment"].btn_check.click()
        wizard._refresh()
        assert wizard.flow.step_state("equipment") == "valid"
    finally:
        wizard.deleteLater()
