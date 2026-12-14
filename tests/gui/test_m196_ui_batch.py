# -*- coding: utf-8 -*-
"""M196: the 2026-12-07 UI batch.

Covers Wi-Fi scan/Connect, Bluetooth identity + one DUT target, Router
route-aware Auto Detect, the FCT Assets gate, the constant Lock & Next
caption, the non-blocking Equipment jump, and the 300 ms Help progress.
"""
from __future__ import annotations

import time
from pathlib import Path

import pytest

pytest.importorskip("PySide6")

from PySide6.QtCore import Qt, QUrl  # noqa: E402
from PySide6.QtGui import QDesktopServices  # noqa: E402
from PySide6.QtWidgets import (  # noqa: E402
    QApplication, QDialog, QProgressBar, QPushButton)

from mtkgui.engine import host_platform  # noqa: E402
from mtkgui.equipment_page import (  # noqa: E402
    GROUP_FIELDS, _GroupConfigDialog, _HostBluetoothDialog, _HostWifiDialog)
from mtkgui.gui.help_launcher import HelpLauncher  # noqa: E402
from mtkgui.gui.yamlbuild import steps_v2 as sv  # noqa: E402
from mtkgui.gui.yamlbuild.wizard_shell import YamlBuildWizard  # noqa: E402


@pytest.fixture(scope="module")
def qapp():
    return QApplication.instance() or QApplication([])


def _wait(qapp, predicate, timeout=5.0):
    deadline = time.monotonic() + timeout
    while time.monotonic() < deadline:
        qapp.processEvents()
        if predicate():
            return
        time.sleep(0.01)
    assert predicate(), "worker did not finish within the timeout"


def test_host_wifi_scan_filter_and_connect(qapp, monkeypatch):
    dlg = _HostWifiDialog(None, {"hotspot_ssid": "Lab-A"})
    monkeypatch.setattr(host_platform, "scan_nearby_wifi", lambda: {
        "networks": ["Lab-A", "Cafe-Guest", "Lab-B"],
        "message": "Scan found 3 Wi-Fi network(s)."})
    dlg._start_scan()
    _wait(qapp, lambda: dlg.btn_scan.isEnabled())
    assert dlg.combo_ssid.count() == 3
    dlg.edit_filter.setText("lab")
    assert dlg.combo_ssid.count() == 2
    assert dlg.combo_ssid.currentText() == "Lab-A"

    calls = []

    def connect(ssid, password):
        calls.append((ssid, password))
        return True, "ok"

    monkeypatch.setattr(host_platform, "connect_host_wifi", connect)
    monkeypatch.setattr(host_platform, "wait_for_wifi_ip", lambda *a, **k: {
        "ip": "10.20.30.40", "ssid": "Lab-A"})
    dlg.edit_password.setText("secret")
    dlg._start_connect()
    _wait(qapp, lambda: dlg.edit_ip.text() == "10.20.30.40")
    assert calls == [("Lab-A", "secret")]
    assert dlg.combo_ssid.currentText() == "Lab-A"
    dlg.deleteLater()
    qapp.processEvents()


def test_host_wifi_autodetect_is_read_only(qapp, monkeypatch):
    dlg = _HostWifiDialog(None, {})
    detected = {"ip": "10.1.2.3", "ssid": "Lab-A"}
    monkeypatch.setattr(host_platform, "detect_current_wifi",
                        lambda: dict(detected))
    dlg._start_autodetect()
    _wait(qapp, lambda: dlg.edit_ip.text() == "10.1.2.3")
    assert dlg.combo_ssid.currentText() == "Lab-A"
    dlg.deleteLater()
    qapp.processEvents()


def test_host_bluetooth_split_target_and_scan(qapp, monkeypatch):
    dlg = _HostBluetoothDialog(None, {
        "adapter": "HostBT",
        "scan_targets": "DUT (B8:F4:4F:59:51:A0)"})
    assert dlg.edit_host_name.text() == "HostBT"
    assert dlg.edit_dut_name.text() == "DUT"
    assert dlg.edit_dut_address.text() == "B8:F4:4F:59:51:A0"

    devices = [{"name": "DUT", "address": "B8:F4:4F:59:51:A0",
                "label": "DUT (B8:F4:4F:59:51:A0)"},
               {"name": "Speaker", "address": "AA:BB:CC:DD:EE:FF",
                "label": "Speaker (AA:BB:CC:DD:EE:FF)"}]
    monkeypatch.setattr(host_platform, "scan_host_bluetooth", lambda: {
        "devices": devices, "known_only": False,
        "message": "Scan found 2 Bluetooth device(s)."})
    dlg._start_scan()
    _wait(qapp, lambda: dlg.btn_scan.isEnabled())
    assert dlg.combo_target.count() == 2
    dlg.combo_target.setCurrentIndex(1)
    dlg._on_target_activated(1)
    assert dlg.edit_dut_name.text() == "Speaker"
    assert dlg.edit_dut_address.text() == "AA:BB:CC:DD:EE:FF"

    monkeypatch.setattr(host_platform, "host_bt_identity", lambda: (
        "HostBT", "11:22:33:44:55:66"))
    dlg._start_autodetect()
    _wait(qapp, lambda: dlg.edit_host_address.text() == "11:22:33:44:55:66")
    assert dlg.edit_host_name.text() == "HostBT"
    assert dlg.edit_host_name.isReadOnly()
    assert dlg.edit_host_address.isReadOnly()
    dlg.deleteLater()
    qapp.processEvents()


def test_host_bluetooth_values_keep_legacy_aliases():
    dlg = _HostBluetoothDialog(None, {
        "host_name": "HostBT", "host_address": "11:22:33:44:55:66",
        "dut_name": "DUT", "dut_address": "B8:F4:4F:59:51:A0"})
    values = dlg.values()
    assert values["dut_name"] == "DUT"
    assert values["dut_address"] == "B8:F4:4F:59:51:A0"
    assert values["adapter"] == "HostBT"
    assert values["scan_targets"] == "DUT (B8:F4:4F:59:51:A0)"
    dlg.deleteLater()


def test_router_autodetect_warns_when_host_is_not_routed_through_it():
    dlg = _GroupConfigDialog(
        None, "Router - Configuration", GROUP_FIELDS[("router", "ethernet")],
        {"router_ip": "192.168.50.1", "gateway": ""},
        autodetect_map=(("router_ip", "gateway"), ("gateway", "gateway")),
        gateway_route_check=True)
    dlg._apply_detected({"gateway": "192.168.50.1"})
    assert dlg._edits["router_ip"].text() == "192.168.50.1"
    assert dlg._edits["gateway"].text() == "192.168.50.1"

    other = _GroupConfigDialog(
        None, "Router - Configuration", GROUP_FIELDS[("router", "ethernet")],
        {"router_ip": "10.0.0.1", "gateway": ""},
        autodetect_map=(("router_ip", "gateway"), ("gateway", "gateway")),
        gateway_route_check=True)
    other._apply_detected({"gateway": "192.168.50.1"})
    assert other._edits["router_ip"].text() == "10.0.0.1"
    assert "not routed through this Router" in other.detect_result.text()
    dlg.deleteLater()
    other.deleteLater()


def test_fct_assets_button_is_gated_by_the_project_folder(qapp, tmp_path,
                                                         monkeypatch):
    from mtkgui.gui.yamlbuild import project_folder
    from mtkgui.gui.yamlbuild.design_input_panel import DesignInputPanel
    panel = DesignInputPanel()
    values = {"product_id": "96317", "part_number": "LSW-409x",
              "sw_version": "RevA", "hw_version": "RevB",
              "batch": "EVT (Proto-1)", "ict_block_enabled": "false",
              "fct_block_enabled": "true"}
    monkeypatch.setattr("mtkgui.app_paths.projects_dir", lambda: tmp_path)
    panel.set_values(values)
    assert not panel.btn_assets.isEnabled()
    assert panel.btn_assets.toolTip() == "Generate Project Folder first"
    result = project_folder.ensure_project_folder(tmp_path, values)
    assert result["status"] in ("created", "exists")
    panel.set_values(values)
    assert panel.btn_assets.isEnabled()

    opened = []
    monkeypatch.setattr(QDesktopServices, "openUrl",
                        staticmethod(lambda url: opened.append(url) or True))
    panel.btn_assets.click()
    assert opened
    assert opened[0].toLocalFile().endswith("/assets")
    panel.deleteLater()
    qapp.processEvents()


def test_lock_and_next_is_constant_on_nodes_01_to_06(qapp):
    wizard = YamlBuildWizard()
    try:
        captured = {}
        real_exec = QDialog.exec

        def fake_exec(dlg):
            captured["dlg"] = dlg
            return 0

        QDialog.exec = fake_exec
        try:
            for key in sv.STEP_KEYS[:-1]:
                captured.clear()
                wizard._open_step_dialog(key)
                buttons = [b.text() for b in
                           captured["dlg"].findChildren(QPushButton)]
                assert any(t.startswith("Lock & Next") for t in buttons), (
                    key, buttons)
                assert "Lock & Next  →" in buttons, (key, buttons)
                assert not any(t.startswith("Next:") for t in buttons), (
                    key, buttons)
        finally:
            QDialog.exec = real_exec
    finally:
        wizard.deleteLater()
def test_equipment_jump_closes_the_active_node_and_emits(qapp, monkeypatch):
    wizard = YamlBuildWizard()
    try:
        emitted = []
        wizard.equipment_page_requested.connect(lambda: emitted.append(True))
        opened = dict(dlg=None)
        real_exec = QDialog.exec

        def fake_exec(dlg):
            opened["dlg"] = dlg
            wizard._on_equipment_page_request()
            return int(dlg.result())

        monkeypatch.setattr(QDialog, "exec", fake_exec)
        monkeypatch.setattr(
            "mtkgui.gui.yamlbuild.wizard_shell.QTimer.singleShot",
            lambda _ms, fn: fn())
        monkeypatch.setattr(wizard, "_restore_node",
                            lambda *a, **k: (_ for _ in ()).throw(
                                AssertionError("jump must not restore")))
        wizard._open_step_dialog("equipment")
        assert opened["dlg"].result() == QDialog.DialogCode.Accepted
        assert emitted == [True]
        assert wizard._jump_to_equipment is False
    finally:
        wizard.deleteLater()


def test_help_launcher_shows_progress_only_after_300_ms(qapp, tmp_path,
                                                       monkeypatch):
    html = tmp_path / "help.html"
    html.write_text("<html>help</html>", encoding="utf-8")

    def slow_render():
        time.sleep(0.45)
        return html

    opened = []
    monkeypatch.setattr(QDesktopServices, "openUrl",
                        staticmethod(lambda url: opened.append(url) or True))
    button = QPushButton("Help")
    progress = QProgressBar()
    launcher = HelpLauncher(button, progress)
    assert HelpLauncher.PROGRESS_DELAY_MS == 300
    assert progress.isHidden()
    launcher.open(slow_render)
    assert not button.isEnabled()
    time.sleep(0.34)
    qapp.processEvents()
    assert progress.isVisible()
    _wait(qapp, lambda: not launcher.busy, timeout=5.0)
    assert button.isEnabled()
    assert progress.isHidden()
    assert opened and Path(opened[0].toLocalFile()) == Path(str(html))
    button.deleteLater()
    progress.deleteLater()
    launcher.deleteLater()
