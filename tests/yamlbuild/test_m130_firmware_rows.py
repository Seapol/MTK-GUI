"""Node 03 panel: one keyword per verdict, working dir, method exclusivity.

The 2026-12-08 item template has one CLI branch and one GUI branch, one
working directory per branch, and one pass / fail keyword per verdict.
"""
from __future__ import annotations

from PySide6.QtWidgets import QDoubleSpinBox, QLabel

from mtkgui.gui.yamlbuild.firmware_config import default_item
from mtkgui.gui.yamlbuild.firmware_panel import (
    FirmwareConfigPanel,
    KeywordCombo,
)


def test_one_keyword_per_verdict_and_working_dir_row():
    panel = FirmwareConfigPanel()
    try:
        editor = panel.editor
        assert isinstance(editor.combo_pass, KeywordCombo)
        assert editor.combo_pass.currentText() == "PASS"
        assert editor.combo_fail.currentText() == "FAIL"
        assert editor.edit_dir_cli.placeholderText() == "Working directory"
        assert editor.edit_dir_gui.placeholderText() == "Working directory"
        assert editor.spin_timeout.value() == 60.0
        assert not editor._gui_body.findChildren(QDoubleSpinBox)
        labels = [lb.text() for lb in editor.findChildren(QLabel)
                  if isinstance(lb, QLabel)]
        assert labels
        assert not hasattr(editor, "edit_pass_keyword")
    finally:
        panel.deleteLater()


def test_cli_values_round_trip_through_the_values_dict():
    panel = FirmwareConfigPanel()
    try:
        editor = panel.editor
        editor.edit_name.setText("FAT")
        editor.radio_cli.setChecked(True)
        editor.edit_dir_cli.setText(r"C:\FW\fat")
        editor.edit_command.setText("flash.bat")
        editor.combo_pass.set_keyword("FAT image flashed")
        editor.combo_fail.set_keyword("Flash failed")
        editor.spin_timeout.setValue(120.0)
        panel._add_item()
        items = panel.values()["items"]
        assert len(items) == 1
        assert items[0]["cli"]["pass_keywords"] == ["FAT image flashed"]
        assert items[0]["cli"]["fail_keywords"] == ["Flash failed"]
        assert items[0]["cli"]["working_dir"] == r"C:\FW\fat"
        assert items[0]["cli"]["timeout_s"] == 120.0
    finally:
        panel.deleteLater()


def test_legacy_keyword_list_keeps_the_first_entry():
    panel = FirmwareConfigPanel()
    try:
        item = default_item()
        item["name"] = "FAT"
        item["cli"]["pass_keywords"] = ["first", "second", "third"]
        item["cli"]["working_dir"] = r"C:\FW\imx93\fat"
        panel.set_values({"items": [item]})
        items = panel.values()["items"]
        assert items[0]["cli"]["pass_keywords"] == ["first"]
        assert items[0]["cli"]["working_dir"] == r"C:\FW\imx93\fat"
    finally:
        panel.deleteLater()


def test_method_branches_are_mutually_exclusive():
    panel = FirmwareConfigPanel()
    try:
        editor = panel.editor
        editor.radio_cli.setChecked(True)
        assert editor._cli_body.isEnabled()
        assert not editor._gui_body.isEnabled()
        editor.radio_gui.setChecked(True)
        assert not editor._cli_body.isEnabled()
        assert editor._gui_body.isEnabled()
    finally:
        panel.deleteLater()
