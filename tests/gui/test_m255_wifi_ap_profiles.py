# -*- coding: utf-8 -*-
"""Router Wi-Fi AP profiles dialog + Equipment Host Auto Detect GUI tests."""
from __future__ import annotations

import time

import pytest

pytest.importorskip("PySide6")

from PySide6.QtWidgets import QApplication, QDialog  # noqa: E402

from mtkgui import equipment_page as ep  # noqa: E402
from mtkgui.engine import host_platform  # noqa: E402
from mtkgui.wifi_ap_profiles import normalize_profiles  # noqa: E402


@pytest.fixture(scope="module")
def qapp():
    return QApplication.instance() or QApplication([])


def _wait(qapp, cond, timeout=5.0):
    deadline = time.time() + timeout
    while time.time() < deadline:
        qapp.processEvents()
        if cond():
            return True
        time.sleep(0.01)
    return False


def test_router_ap_dialog_adds_switches_and_deletes_profiles(qapp):
    dlg = ep._RouterApProfilesDialog(
        None, {"ssid": "Old-AP", "password": "old-pw"})
    try:
        assert dlg.table.rowCount() == 1
        assert dlg.table.item(0, 2).text() == "Old-AP"
        assert dlg.values()["active_profile"] == "Old-AP"

        dlg._new_profile()
        dlg.edit_name.setText("Backup")
        dlg.edit_ssid.setText("Backup-AP")
        dlg.edit_password.setText("backup-pw")
        dlg.chk_make_active.setChecked(True)
        dlg._save_profile()
        assert dlg.table.rowCount() == 2
        values = dlg.values()
        assert values["active_profile"] == "Backup"
        assert values["ssid"] == "Backup-AP"
        assert values["password"] == "backup-pw"
        assert [p["name"] for p in values["profiles"]] == [
            "Old-AP", "Backup"]

        # Select the first row (Old-AP) and make it active again.
        dlg.table.selectRow(0)
        qapp.processEvents()
        dlg._use_selected()
        values = dlg.values()
        assert values["active_profile"] == "Old-AP"
        assert values["ssid"] == "Old-AP"
        assert values["password"] == "old-pw"

        # Delete the active Old-AP -> Backup is promoted automatically.
        dlg.table.selectRow(0)
        qapp.processEvents()
        dlg._delete_profile()
        values = dlg.values()
        assert [p["name"] for p in values["profiles"]] == ["Backup"]
        assert values["active_profile"] == "Backup"
        assert values["ssid"] == "Backup-AP"
    finally:
        dlg.deleteLater()


def test_router_ap_dialog_autodetect_adds_current_ap(qapp, monkeypatch):
    monkeypatch.setattr(host_platform, "detect_host_network", lambda: {
        "wifi_ssid": "Home-5G", "wifi_ip": "192.168.71.13",
        "gateway": "192.168.71.1"})
    monkeypatch.setattr(host_platform, "read_wifi_password",
                        lambda ssid: "detected-pw")
    dlg = ep._RouterApProfilesDialog(None, {"ssid": "Old-AP",
                                            "password": "old-pw"})
    try:
        dlg._start_autodetect()
        assert _wait(qapp, lambda: dlg.btn_auto.isEnabled())
        values = dlg.values()
        names = [p["name"] for p in values["profiles"]]
        assert "Home-5G" in names
        assert values["active_profile"] == "Home-5G"
        assert values["ssid"] == "Home-5G"
        assert values["password"] == "detected-pw"
    finally:
        dlg.deleteLater()


def test_equipment_open_entry_routes_router_ap_to_profiles_dialog(
        qapp, monkeypatch):
    captured = {}

    class _FakeDialog:
        def __init__(self, parent, title_or_values, *args, **kwargs):
            # The real branch passes (parent, values); keep the check simple.
            captured["values"] = dict(title_or_values or {})

        def exec(self):
            return QDialog.DialogCode.Rejected

    monkeypatch.setattr(ep, "_RouterApProfilesDialog", _FakeDialog)
    page = ep.EquipmentPage()
    try:
        page.configs["router"]["groups"]["ap"] = normalize_profiles({
            "ssid": "Old-AP", "password": "old-pw"})
        page.open_entry("router_ap")
    finally:
        page.deleteLater()
    assert captured["values"]["ssid"] == "Old-AP"


def test_equipment_page_autodetect_fills_and_requests_station_save(
        qapp, monkeypatch):
    monkeypatch.setattr(host_platform, "detect_host_network", lambda: {
        "wired_ip": "", "wired_port": "",
        "wifi_ip": "192.168.71.13", "wifi_port": "WLAN",
        "gateway": "192.168.71.1", "wifi_ssid": "Home-5G"})
    monkeypatch.setattr(host_platform, "read_wifi_password",
                        lambda ssid: "wifi-pw")
    monkeypatch.setattr(host_platform, "host_bt_identity",
                        lambda: ("HOSTPC", "00:11:22:33:44:55"))
    page = ep.EquipmentPage()
    saved = []
    page.station_save_requested.connect(lambda: saved.append(True))
    try:
        groups = page.configs["host_pc"]["groups"]
        groups["wifi"] = {"host_ip": "", "hotspot_ssid": "",
                          "hotspot_password": "", "adapter": ""}
        groups["bluetooth"] = {"host_name": "", "host_address": "",
                               "dut_name": "", "dut_address": ""}
        page.configs["router"]["groups"]["ethernet"] = {
            "router_ip": "", "gateway": ""}
        page.configs["router"]["groups"]["ap"] = normalize_profiles({})

        page._start_host_autodetect(manual=False)
        assert _wait(qapp, lambda: page._host_detect_worker is None
                     and saved)
        wifi = page.configs["host_pc"]["groups"]["wifi"]
        assert wifi["host_ip"] == "192.168.71.13"
        assert wifi["hotspot_ssid"] == "Home-5G"
        assert wifi["hotspot_password"] == "wifi-pw"
        ap = page.configs["router"]["groups"]["ap"]
        assert ap["ssid"] == "Home-5G"
        assert ap["password"] == "wifi-pw"
        assert ap["active_profile"] == "Home-5G"
        assert page._dirty is True
        assert saved
    finally:
        page.deleteLater()


def test_host_wifi_dialog_preserves_adapter_field(qapp):
    dlg = ep._HostWifiDialog(None, {
        "host_ip": "192.168.71.13", "adapter": "WLAN",
        "hotspot_ssid": "Home-5G", "hotspot_password": "pw"})
    try:
        assert dlg.edit_adapter.text() == "WLAN"
        assert dlg.values()["adapter"] == "WLAN"
    finally:
        dlg.deleteLater()