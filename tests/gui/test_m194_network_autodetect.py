# -*- coding: utf-8 -*-
"""Auto Detect on the Host PC RJ45 / Wi-Fi configuration dialogs.

The M100 split moved the old Wired & Wireless Network dialog into two
Host PC groups, but the M65 Auto Detect control was lost in that move.
These tests lock the restored button and its field mapping.
"""
from __future__ import annotations

import time

import pytest

pytest.importorskip("PySide6")

from PySide6.QtWidgets import QApplication, QDialog  # noqa: E402

from mtkgui import equipment_page as ep  # noqa: E402
from mtkgui.engine import host_platform  # noqa: E402
from mtkgui.style import gui_theme_color  # noqa: E402


@pytest.fixture(scope="module")
def qapp():
    return QApplication.instance() or QApplication([])


def _wait_for_detect(qapp, dlg, timeout=5.0):
    deadline = time.time() + timeout
    while time.time() < deadline:
        qapp.processEvents()
        if dlg.detect_result.text() != "Auto Detect ...":
            break
        time.sleep(0.01)
    return dlg.detect_result.text()


def test_rj45_dialog_has_auto_detect(qapp):
    dlg = ep._GroupConfigDialog(
        None, "Host PC RJ45 Wired Network",
        ep.GROUP_FIELDS[("host_pc", "rj45")], {},
        autodetect_map=ep._NETWORK_AUTODETECT_FIELDS[("host_pc", "rj45")])
    try:
        assert dlg.detect_button.text() == "Auto Detect"
        assert dlg.detect_result is not None
    finally:
        dlg.deleteLater()


def test_auto_detect_fills_rj45_fields(qapp, monkeypatch):
    info = {"wired_ip": "192.168.1.10", "wired_port": "en0",
            "gateway": "192.168.1.1"}
    monkeypatch.setattr(host_platform, "detect_host_network",
                        lambda: dict(info))
    dlg = ep._GroupConfigDialog(
        None, "Host PC RJ45 Wired Network",
        ep.GROUP_FIELDS[("host_pc", "rj45")], {},
        autodetect_map=ep._NETWORK_AUTODETECT_FIELDS[("host_pc", "rj45")])
    try:
        dlg.detect_button.click()
        text = _wait_for_detect(qapp, dlg)
        assert dlg.values() == {
            "host_ip": "192.168.1.10",
            "lan_port": "en0",
            "gateway": "192.168.1.1",
        }
        assert "updated" in text
        assert gui_theme_color("ok") in dlg.detect_result.styleSheet()
    finally:
        dlg.deleteLater()


def test_auto_detect_fills_wifi_without_touching_password(
        qapp, monkeypatch):
    info = {"wifi_ip": "10.0.0.6", "wifi_ssid": "MTK-AP"}
    monkeypatch.setattr(host_platform, "detect_host_network",
                        lambda: dict(info))
    dlg = ep._GroupConfigDialog(
        None, "Host PC Wi-Fi Wireless Network",
        ep.GROUP_FIELDS[("host_pc", "wifi")],
        {"hotspot_password": "keep-me"},
        autodetect_map=ep._NETWORK_AUTODETECT_FIELDS[("host_pc", "wifi")])
    try:
        dlg.detect_button.click()
        _wait_for_detect(qapp, dlg)
        values = dlg.values()
        assert values["host_ip"] == "10.0.0.6"
        assert values["hotspot_ssid"] == "MTK-AP"
        assert values["hotspot_password"] == "keep-me"
    finally:
        dlg.deleteLater()


def test_auto_detect_keeps_manual_text_when_nothing_is_found(
        qapp, monkeypatch):
    monkeypatch.setattr(
        host_platform, "detect_host_network",
        lambda: {"wired_ip": "", "wired_port": "", "gateway": "",
                 "wifi_ip": "", "wifi_ssid": ""})
    dlg = ep._GroupConfigDialog(
        None, "Host PC RJ45 Wired Network",
        ep.GROUP_FIELDS[("host_pc", "rj45")],
        {"host_ip": "manual.example", "lan_port": "en7",
         "gateway": "manual.gw"},
        autodetect_map=ep._NETWORK_AUTODETECT_FIELDS[("host_pc", "rj45")])
    try:
        dlg.detect_button.click()
        text = _wait_for_detect(qapp, dlg)
        assert dlg.values()["host_ip"] == "manual.example"
        assert "found nothing" in text
        assert gui_theme_color("bad") in dlg.detect_result.styleSheet()
    finally:
        dlg.deleteLater()


def test_non_network_group_has_no_auto_detect(qapp):
    dlg = ep._GroupConfigDialog(
        None, "DIO signals", [("press", "Press", "")], {})
    try:
        assert not hasattr(dlg, "detect_button")
        assert not hasattr(dlg, "detect_result")
    finally:
        dlg.deleteLater()


def test_equipment_page_wires_rj45_autodetect(qapp, monkeypatch):
    captured = {}

    class _FakeDialog:
        def __init__(self, parent, title, spec, values, **kwargs):
            captured["title"] = title
            captured["map"] = kwargs.get("autodetect_map")

        def exec(self):
            return QDialog.DialogCode.Rejected

    monkeypatch.setattr(ep, "_GroupConfigDialog", _FakeDialog)
    page = ep.EquipmentPage()
    try:
        page.open_entry("rj45_wired")
    finally:
        page.deleteLater()
    assert captured["title"] == "Host PC RJ45 Wired Network"
    assert captured["map"] == \
        ep._NETWORK_AUTODETECT_FIELDS[("host_pc", "rj45")]
