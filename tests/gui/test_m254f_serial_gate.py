# -*- coding: utf-8 -*-
"""M254f (ISSUE-17): a run always carries a DUT serial.

Supervisor runs fall back to a DUMMY serial (no dialog); operators get a
scan prompt whose Enter accepts a valid serial and keeps the same run
going, while rejecting it blocks the run.
"""
from __future__ import annotations

import pytest

pytest.importorskip("PySide6")

from PySide6.QtCore import Qt  # noqa: E402
from PySide6.QtWidgets import QApplication, QDialog  # noqa: E402

from mtkgui.gui.serial_prompt_dialog import (  # noqa: E402
    INVALID_SERIAL_TEXT,
    SerialPromptDialog,
)
from mtkgui.test_workflow_page import TestWorkFlowPage  # noqa: E402


@pytest.fixture(scope="module")
def qapp():
    return QApplication.instance() or QApplication([])


@pytest.fixture()
def page(qapp):
    w = TestWorkFlowPage()
    yield w
    w.deleteLater()
    qapp.processEvents()


@pytest.fixture(autouse=True)
def no_message_boxes(monkeypatch):
    """The gate must not need a QMessageBox any more."""
    from PySide6.QtWidgets import QMessageBox

    def boom(*_args, **_kwargs):
        raise AssertionError("no QMessageBox expected")

    for name in ("warning", "information", "critical"):
        monkeypatch.setattr(QMessageBox, name, staticmethod(boom))


# ------------------------------------------------------------- supervisor
def test_supervisor_run_fills_a_dummy_serial(page):
    page._supervisor = True
    lines = []
    page._log = lines.append
    assert page._ensure_run_serial() is True
    assert page.serial_edit.text().startswith("DUMMY-")
    assert len(page.serial_edit.text()) == len("DUMMY-20261216-143025")
    assert any("dummy serial DUMMY-" in line for line in lines)


def test_supervisor_keeps_a_filled_serial(page):
    page._supervisor = True
    page.serial_edit.setText("FRDM-1")
    logged = []
    page._log = logged.append
    assert page._ensure_run_serial() is True
    assert page.serial_edit.text() == "FRDM-1"
    assert logged == []


# --------------------------------------------------------------- operator
def test_operator_accepts_the_scanned_serial(page, monkeypatch):
    page._supervisor = False
    page.serial_edit.setText("")

    class _Accept:
        def __init__(self, parent=None):
            self.parent = parent

        def exec(self):
            return QDialog.DialogCode.Accepted

        def value(self):
            return "FS1234567890"

    monkeypatch.setattr("mtkgui.test_workflow_page.SerialPromptDialog",
                        _Accept)
    assert page._ensure_run_serial() is True
    assert page.serial_edit.text() == "FS1234567890"


def test_operator_reject_blocks_the_run(page, monkeypatch):
    page._supervisor = False
    page.serial_edit.setText("")
    lines = []
    page._log = lines.append

    class _Reject:
        def __init__(self, parent=None):
            pass

        def exec(self):
            return QDialog.DialogCode.Rejected

        def value(self):
            return ""

    monkeypatch.setattr("mtkgui.test_workflow_page.SerialPromptDialog",
                        _Reject)
    assert page._ensure_run_serial() is False
    assert page.serial_edit.text() == ""
    assert "Run blocked: Serial Number is empty" in lines


def test_operator_with_a_serial_never_opens_the_dialog(page, monkeypatch):
    page._supervisor = False
    page.serial_edit.setText("FRDM-IMX93-1104")

    def fail(*_args, **_kwargs):
        raise AssertionError("dialog must not open")

    monkeypatch.setattr("mtkgui.test_workflow_page.SerialPromptDialog", fail)
    assert page._ensure_run_serial() is True
    assert page.serial_edit.text() == "FRDM-IMX93-1104"


# ----------------------------------------------------------- the dialog
def test_dialog_has_no_ok_cancel_and_forces_upper_case(qapp):
    dlg = SerialPromptDialog()
    try:
        assert dlg.windowTitle() == "Serial Number Required"
        assert dlg.edit.objectName() == "serialHighlight"
        dlg.edit.setText("frdm-1")
        assert dlg.edit.text() == "FRDM-1"
        assert not dlg.error_label.isVisibleTo(dlg)
        # Enter on a valid serial accepts
        dlg.edit.setText("FS1234567890")
        dlg.edit.returnPressed.emit()
        assert dlg.result() == QDialog.DialogCode.Accepted
        assert dlg.value() == "FS1234567890"
    finally:
        dlg.deleteLater()


def test_dialog_keeps_open_on_an_invalid_serial(qapp):
    dlg = SerialPromptDialog()
    try:
        dlg.edit.setText("ABC DE")          # setText bypasses the validator
        dlg.edit.returnPressed.emit()
        assert dlg.result() != QDialog.DialogCode.Accepted
        assert dlg.error_label.text() == INVALID_SERIAL_TEXT
        assert dlg.error_label.isVisibleTo(dlg)
        # an empty entry is invalid too
        dlg.edit.setText("")
        dlg.edit.returnPressed.emit()
        assert dlg.result() != QDialog.DialogCode.Accepted
    finally:
        dlg.deleteLater()


def test_dialog_validator_rejects_illegal_typing(qapp):
    from PySide6.QtTest import QTest
    dlg = SerialPromptDialog()
    try:
        dlg.show()
        qapp.processEvents()
        QTest.keyClicks(dlg.edit, "AB-12")
        assert dlg.edit.text() == "AB-12"
        QTest.keyClicks(dlg.edit, "_!@")
        assert dlg.edit.text() == "AB-12"
        assert Qt is not None
    finally:
        dlg.close()
        dlg.deleteLater()
