# -*- coding: utf-8 -*-
"""M193 runtime Console port ownership tests.

A serial COM port is never a station / project setting: the Work Flow
Console page owns a live enumeration, hides ports already opened by this
MTK process, and refuses to start a run when a required SER tab has no
runtime port.
"""
from __future__ import annotations

from types import SimpleNamespace

import pytest

pytest.importorskip("PySide6")

import yaml  # noqa: E402
from PySide6.QtWidgets import QApplication, QMessageBox  # noqa: E402

from mtkgui import station_config  # noqa: E402
from mtkgui.engine.fct_test_config import ConsoleCfg  # noqa: E402
from mtkgui.widgets import multi_console as mc_module  # noqa: E402
from mtkgui.widgets.multi_console import MultiConsoleWidget  # noqa: E402


@pytest.fixture(scope="module")
def qapp():
    return QApplication.instance() or QApplication([])


@pytest.fixture()
def console(qapp, monkeypatch):
    fake = [SimpleNamespace(device="COM3", description="USB Serial"),
            SimpleNamespace(device="COM7", description="FTDI")]
    monkeypatch.setattr(mc_module.list_ports, "comports", lambda: list(fake))
    w = MultiConsoleWidget()
    w.refresh_ports()
    yield w
    w.deleteLater()


def test_runtime_combo_is_read_only(console):
    combo = console.channels["ser1"]["port_combo"]
    assert combo.isEditable() is False
    assert console.channels["ser2"]["port_combo"].isEditable() is False


def test_refresh_enumerates_once_and_shares_four_combo(console):
    assert len(console._port_entries) == 2
    for key in ("ser1", "ser2", "ser3", "ser4"):
        combo = console.channels[key]["port_combo"]
        assert combo.count() == 2
        assert combo.findData("COM3") >= 0
        assert combo.findData("COM7") >= 0


def test_refresh_hides_ports_opened_by_this_mtk_process(console):
    console._open_ports["COM3"] = "ser2"
    console.refresh_ports()
    for key in ("ser1", "ser2", "ser3", "ser4"):
        combo = console.channels[key]["port_combo"]
        assert combo.findData("COM3") < 0
    assert console.channels["ser1"]["port_combo"].findData("COM7") >= 0


def test_refresh_never_mutates_open_ports(console):
    console._open_ports["COM7"] = "ser1"
    before = dict(console._open_ports)
    console.refresh_ports()
    assert console._open_ports == before


def test_own_open_port_is_not_relisted_after_refresh(console):
    console.channels["ser1"]["runtime_port"] = "COM3"
    console._open_ports["COM3"] = "ser1"
    console.refresh_ports()
    channel = console.channels["ser1"]
    combo = channel["port_combo"]
    status = channel["port_status"]
    # ID 6: the MTK-held port is not an option in the dropdown any more;
    # it is shown as read-only status instead.
    assert combo.findData("COM3") < 0
    assert combo.currentIndex() == -1
    assert combo.isHidden()
    assert not status.isHidden()
    assert status.text() == "COM3 (open)"
    # closing the tab releases the port and restores the dropdown
    console.close_channel("ser1")
    assert not combo.isHidden()
    assert status.isHidden()


def test_other_tab_open_port_selection_is_cleared(console):
    console.channels["ser2"]["runtime_port"] = "COM7"
    console._open_ports["COM7"] = "ser1"
    console.refresh_ports()
    assert console.channels["ser2"]["runtime_port"] == "COM7"
    assert console.channels["ser2"]["port_combo"].currentIndex() == -1


def test_release_port_reappears_in_refresh(console):
    console._open_ports["COM3"] = "ser1"
    console.refresh_ports()
    console._release_port("ser1")
    assert "COM3" not in console._open_ports
    assert console.channels["ser2"]["port_combo"].findData("COM3") >= 0


def test_open_without_runtime_port_warns_and_returns(console, monkeypatch):
    calls = []
    monkeypatch.setattr(QMessageBox, "warning",
                        lambda *a, **k: calls.append(a))
    console.open_channel("ser1")
    assert calls
    assert console.channels["ser1"]["worker"] is None


def test_station_load_strips_legacy_port(tmp_path):
    path = tmp_path / "station.yaml"
    path.write_text(yaml.safe_dump({
        "schema_version": 1,
        "station": {"id": "STN-T", "host": "H", "saved_at": "",
                    "revision": 0},
        "equipment": {"daq973a": {"title": "DAQ973A Mainframe",
                                  "fields": {}}},
        "console": [{"name": "SER1", "kind": "serial",
                     "params": {"port": "COM5", "baudrate": 115200}}],
        "capabilities": {},
    }), encoding="utf-8")
    loaded = station_config.load_station(str(path))
    assert "port" not in loaded["console"][0]["params"]
    assert loaded["console"][0]["params"]["baudrate"] == 115200


def test_console_cfg_never_serializes_port():
    cfg = ConsoleCfg(port="COM9")
    assert "port" not in cfg.to_dict()


def test_run_preflight_blocks_missing_serial_port(qapp, monkeypatch):
    from mtkgui.test_workflow_page import TestWorkFlowPage

    page = TestWorkFlowPage()
    try:
        page.fct_op_params = [{"fct_step": {"channel": "ser1"}}]
        page.multi_console.channels["ser1"]["runtime_port"] = ""
        monkeypatch.setattr(QMessageBox, "exec", lambda self: 0)
        monkeypatch.setattr(QMessageBox, "clickedButton",
                            lambda self: None)
        assert page._console_port_preflight() is False
        page.multi_console.channels["ser1"]["runtime_port"] = "COM3"
        assert page._console_port_preflight() is True
    finally:
        page.deleteLater()


def test_auto_open_close_setting_and_selected_port_persist(console, qapp):
    """Checkbox + selected COM port survive creating a fresh Console."""
    from mtkgui.app_paths import get_setting
    combo = console.channels["ser1"]["port_combo"]
    idx = combo.findData("COM7")
    assert idx >= 0
    combo.setCurrentIndex(idx)
    console.chk_auto_port.setChecked(True)
    assert console.auto_open_close_enabled() is True
    assert get_setting("console_auto_open_close", False) is True
    assert get_setting("console_selected_ports", {}).get("ser1") == "COM7"
    console.close()
    console.deleteLater()
    qapp.processEvents()
    fresh = MultiConsoleWidget()
    try:
        assert fresh.auto_open_close_enabled() is True
        assert fresh.channels["ser1"]["runtime_port"] == "COM7"
    finally:
        fresh.deleteLater()


def test_auto_close_selected_ports_stops_worker_and_releases_port(console):
    """End-of-run auto-close stops the channel so the DUT can be swapped."""
    class _Worker:
        stopped = False

        def isRunning(self):
            return True

        def stop(self):
            self.stopped = True

    console.chk_auto_port.setChecked(True)
    ch = console.channels["ser1"]
    worker = _Worker()
    ch["runtime_port"] = "COM3"
    ch["worker"] = worker
    console._open_ports["COM3"] = "ser1"
    closed = console.auto_close_selected_ports(["ser1"])
    assert closed == ["ser1"]
    assert worker.stopped is True
    assert "COM3" not in console._open_ports

    # With the checkbox off, nothing is closed behind the operator's back.
    ch["runtime_port"] = "COM3"
    ch["worker"] = _Worker()
    console.chk_auto_port.setChecked(False)
    assert console.auto_close_selected_ports(["ser1"]) == []
    assert ch["worker"].stopped is False


def test_missing_saved_port_dialog_go_opens_console_popup(qapp, monkeypatch):
    """Go to Console must surface the Console popup, not a hidden tab."""
    from mtkgui.test_workflow_page import TestWorkFlowPage

    def _fake_exec(box):
        for button in box.buttons():
            if button.text() == "Go to Console":
                button.click()
                return 0
        return 0

    monkeypatch.setattr(mc_module.list_ports, "comports", lambda: [])
    monkeypatch.setattr(QMessageBox, "exec", _fake_exec)
    page = TestWorkFlowPage()
    try:
        page.show()
        qapp.processEvents()
        console = page.multi_console
        console.chk_auto_port.setChecked(True)
        console.channels["ser1"]["runtime_port"] = "COM9"
        ok, why = console.auto_open_selected_ports(["ser1"], parent=page)
        qapp.processEvents()
        assert ok is False
        assert "COM9" in why
        assert page._console_dialog is not None
        assert page._console_dialog.isVisible()
        assert page.workflow_tabs.currentWidget() is page._fct_tab
        assert (console._tabs.currentWidget()
                is console.channels["ser1"]["tab_page"])
        page._console_dialog.close()
    finally:
        page.close()
        page.deleteLater()
        qapp.processEvents()
