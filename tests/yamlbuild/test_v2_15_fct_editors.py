# -*- coding: utf-8 -*-
"""v2-15 F / M160 C: FCT panel editor — common Timeout/Retries block,
BT_Tone range slider."""
from __future__ import annotations

import pytest

pytest.importorskip("PySide6")

from PySide6.QtWidgets import QApplication

from mtkgui.gui.yamlbuild.FCTTestConfigWidget import _ToneRangeSlider
from mtkgui.gui.yamlbuild.fct_sequence_v2_panel import BuildFctSequencePanel


@pytest.fixture(scope="module")
def qapp():
    return QApplication.instance() or QApplication([])


def test_panel_editor_has_eight_templates_and_no_retries(qapp):
    """M201: 8 templates, per-row Stop on fail / Not test, no Retries."""
    from mtkgui.gui.yamlbuild.fct_build import FCT_TEMPLATES, FctStep

    panel = BuildFctSequencePanel()
    try:
        assert panel.stack.count() == len(FCT_TEMPLATES) == 8
        assert not hasattr(panel, "edit_retries")
        assert not hasattr(panel, "edit_timeout")
        assert hasattr(panel, "edit_stop_on_fail")
        assert hasattr(panel, "edit_not_tested")
        panel.set_sequence(_sequence_with(
            FctStep(name="step", category="Console", type="serial",
                    timeout_s=12.5)))
        panel.table.setCurrentCell(0, 0)
        assert panel.edit_wait_timeout.value() == 12.5
    finally:
        panel.deleteLater()


def _sequence_with(*steps):
    from mtkgui.gui.yamlbuild.fct_build import FctSequence
    return FctSequence(name="FCT", steps=list(steps))


def test_tone_slider_set_total_resets_segment(qapp):
    slider = _ToneRangeSlider(6.0)
    slider.set_values(1.0, 4.0)
    slider.set_total(12.0)
    assert slider.total() == 12.0
    assert slider.start_s() == 0.0
    assert slider.end_s() == 12.0


def test_operation_editor_writes_the_atom_not_the_label(qapp):
    from mtkgui.gui.yamlbuild.fct_build import FctStep

    panel = BuildFctSequencePanel()
    try:
        panel.set_sequence(_sequence_with(FctStep(
            name="init", category="Operation", type="init_instruments")))
        panel.table.setCurrentCell(0, 0)
        panel._on_editor_edited()
        assert panel._sequence.steps[0].params["op"] == "Init Instruments"
        # The stored atom stays a routing key, not the menu label.
        assert panel._sequence.steps[0].type == "init_instruments"
    finally:
        panel.deleteLater()


def test_import_flash_routes_cli_through_the_firmware_executor(qapp):
    """Import Flash creates one ExternalGui.flash row per Node 03 item.

    A CLI item still stores its method in the item snapshot; the shared
    firmware executor then applies the Node 03 idle timeout / keywords.
    """
    panel = BuildFctSequencePanel()
    try:
        panel.set_firmware_items([{
            "id": "fat-cli", "name": "FAT",
            "method": "cli",
            "cli": {"command": "flash.bat", "working_dir": "C:\\fw",
                    "timeout_s": 60, "pass_keywords": ["PASS"],
                    "fail_keywords": ["FAIL"]},
            "gui": {},
            "operator_message": "Flash FAT",
        }])
        step = panel._make_flash_step(panel._firmware_items[0])
        assert (step.category, step.type) == ("ExternalGui", "flash")
        assert step.params["firmware_item"]["method"] == "cli"
        assert step.params["message"] == "Flash FAT"
        assert step.timeout_s == 60.0
    finally:
        panel.deleteLater()


def test_imported_firmware_row_is_type_locked(qapp):
    from mtkgui.gui.yamlbuild.fct_build import FctSequence, FctStep

    panel = BuildFctSequencePanel()
    try:
        panel.set_sequence(FctSequence(name="FCT", steps=[
            FctStep(name="Flash FAT", category="ExternalGui", type="flash",
                    params={"firmware_item_id": "fat",
                            "firmware_item": {"id": "fat", "method": "gui"}}),
            FctStep(name="Boot", category="Console", type="serial",
                    channel="ser1")]))
        panel.table.setCurrentCell(0, 0)
        assert not panel.edit_name.isEnabled()
        assert not panel.edit_category.isEnabled()
        assert not panel.edit_type.isEnabled()
        panel.table.setCurrentCell(1, 0)
        assert panel.edit_name.isEnabled()
        assert panel.edit_category.isEnabled()
        assert panel.edit_type.isEnabled()
    finally:
        panel.deleteLater()


def test_set_firmware_items_refreshes_imported_row_snapshot(qapp):
    from mtkgui.gui.yamlbuild.fct_build import FctSequence, FctStep

    panel = BuildFctSequencePanel()
    try:
        panel.set_sequence(FctSequence(name="FCT", steps=[FctStep(
            name="Flash Old", category="ExternalGui", type="flash",
            params={"firmware_item_id": "fat", "firmware_item": {
                "id": "fat", "name": "Old", "method": "gui"}})]))
        panel.set_firmware_items([{
            "id": "fat", "name": "New", "method": "cli",
            "cli": {"command": "flash.bat", "working_dir": "C:\\fw",
                    "timeout_s": 60, "pass_keywords": ["PASS"],
                    "fail_keywords": ["FAIL"]},
            "gui": {}, "operator_message": "Flash new",
        }])
        step = panel._sequence.steps[0]
        assert step.name == "Flash New"
        assert step.command == "flash.bat"
        assert step.timeout_s == 60.0
        assert step.params["firmware_item"]["name"] == "New"
    finally:
        panel.deleteLater()
