# -*- coding: utf-8 -*-
"""2026-12-07 Console / Equipment UI polish (owner review).

Four owner-visible fixes:
* Fixture type lives inside the Fixture group, not the page header.
* Refresh sits immediately right of each SER Port combo and still
  performs one host enumeration shared by all four tabs.
* Cmd Helper is a toolbar button that opens a non-modal palette dialog.
* SSH1 uses the FRDM-IMX93 example (DUT IP / root), never "optional";
  the password starts blank and has an eye show/hide button.
"""
from __future__ import annotations

import pytest

pytest.importorskip("PySide6")

from PySide6.QtWidgets import QApplication, QGroupBox, QLabel, QLineEdit  # noqa: E402

from mtkgui.equipment_page import (  # noqa: E402
    EquipmentPage,
    _ConsoleChannelsDialog,
)
from mtkgui.test_workflow_page import TestWorkFlowPage  # noqa: E402


@pytest.fixture(scope="module")
def qapp():
    return QApplication.instance() or QApplication([])


@pytest.fixture()
def equipment(qapp):
    page = EquipmentPage()
    page.resize(1600, 950)
    page.show()
    qapp.processEvents()
    yield page
    page.close()
    page.deleteLater()


@pytest.fixture()
def workflow(qapp):
    page = TestWorkFlowPage()
    page.resize(1200, 900)
    page.show()
    qapp.processEvents()
    yield page
    page.close()
    page.deleteLater()


def test_fixture_type_sits_inside_the_fixture_group(equipment):
    combo = equipment.combo_fixture_type
    group = combo.parentWidget()
    while group is not None and not isinstance(group, QGroupBox):
        group = group.parentWidget()
    assert group is not None
    assert group.title() == "Fixture"
    assert combo.isVisibleTo(equipment)


def test_refresh_button_is_right_of_the_ser_port_combo(workflow, monkeypatch):
    # M254e: the console lives in its own tab now - only the CURRENT tab
    # gets laid out, so bring it to the front before measuring
    workflow.workflow_tabs.setCurrentWidget(workflow.multi_console)
    QApplication.processEvents()
    QApplication.processEvents()
    mc = workflow.multi_console
    channel = mc.channels["ser1"]
    combo = channel["port_combo"]
    button = channel["btn_refresh"]
    assert button.text() == "Refresh"
    assert button.parentWidget() is combo.parentWidget()
    assert button.x() >= combo.x() + combo.width()

    calls = []
    original = mc._enumerate_ports

    def counted():
        calls.append(1)
        return original()

    monkeypatch.setattr(mc, "_enumerate_ports", counted)
    button.click()
    qapp = QApplication.instance()
    qapp.processEvents()
    assert calls == [1]


def test_cmd_helper_is_a_button_opening_a_non_modal_dialog(workflow):
    window = workflow.multi_console.channels["ser1"]["console_window"]
    button = window.console.btn_cmd_helper
    dialog = window._cmd_helper_dialog
    helper = window._cmd_helper

    assert button.text() == "Cmd Helper"
    assert dialog.isModal() is False
    assert helper.parentWidget() is dialog
    assert window.layout().indexOf(helper) < 0

    button.click()
    QApplication.instance().processEvents()
    assert dialog.isVisible()

    helper.fill_send("uname -a")
    assert window.send_panel.edit.text() == "uname -a"
    assert dialog.isVisible()


def test_ssh_dialog_uses_the_imx93_example_with_blank_password(qapp):
    dlg = _ConsoleChannelsDialog(None, {})
    try:
        assert dlg._ssh_edits["host"].text() == "192.168.1.100"
        assert dlg._ssh_edits["user"].text() == "root"
        assert dlg._ssh_edits["password"].text() == ""
        assert dlg._ssh_edits["password"].placeholderText() == \
            "Enter DUT password"
        assert dlg.values()["ssh1"]["password"] == ""
        labels = [label.text() for label in dlg.findChildren(QLabel)]
        assert "DUT Host:" in labels
        assert "Host:" not in labels
        for edit in dlg._ssh_edits.values():
            assert edit.placeholderText() != "optional"
    finally:
        dlg.deleteLater()


def test_ssh_password_eye_toggles_visibility(qapp):
    dlg = _ConsoleChannelsDialog(None, {})
    try:
        password = dlg._ssh_edits["password"]
        eye = dlg._ssh_eye
        assert password.echoMode() == QLineEdit.EchoMode.Password
        assert eye.isCheckable()
        assert not eye.icon().isNull()
        assert eye.toolTip() == "Show DUT password"
        eye.click()
        assert password.echoMode() == QLineEdit.EchoMode.Normal
        assert eye.isChecked()
        assert eye.toolTip() == "Hide DUT password"
        eye.click()
        assert password.echoMode() == QLineEdit.EchoMode.Password
        assert not eye.isChecked()
    finally:
        dlg.deleteLater()


def test_saved_ssh_host_wins_over_the_example(qapp):
    dlg = _ConsoleChannelsDialog(
        None, {"ssh1": {"host": "10.0.0.9", "port": "22",
                        "user": "operator", "password": ""}})
    try:
        assert dlg._ssh_edits["host"].text() == "10.0.0.9"
        assert dlg._ssh_edits["user"].text() == "operator"
        assert dlg._ssh_edits["password"].text() == ""
    finally:
        dlg.deleteLater()
