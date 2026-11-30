# -*- coding: utf-8 -*-
"""M162 §3.7: the slow "Test Connection" probes must never freeze the GUI.

The equipment Config dialogs run the availability probe (a 25 s-capable
``host_platform.run_link_cmd`` for DUT Wi-Fi / Bluetooth) behind the
``_PeripheralTestWorker`` QThread.  This test locks that invariant in two
ways: the probe executes on a thread other than the GUI thread, and a 50 ms
heartbeat on the parent window never stalls past the §3.7(b) 300 ms band
while a (fake) 400 ms scan runs.
"""
from __future__ import annotations

import threading
import time

import pytest

pytest.importorskip("PySide6")

from PySide6.QtCore import QTimer  # noqa: E402
from PySide6.QtWidgets import QApplication  # noqa: E402

from mtkgui.equipment_page import EquipmentPage, _GroupConfigDialog  # noqa: E402


@pytest.fixture(scope="module")
def qapp():
    return QApplication.instance() or QApplication([])


@pytest.fixture()
def page(qapp):
    p = EquipmentPage()
    yield p
    p.deleteLater()


def test_test_connection_probe_runs_off_gui_thread(page, qapp, monkeypatch):
    """The DUT Wi-Fi probe runs in a worker thread and never freezes the
    GUI thread - a 400 ms scan must not produce a >300 ms heartbeat gap."""
    from mtkgui.engine import host_platform

    gui_ident = threading.get_ident()
    calls: list[int] = []

    def slow_scan(cmd, timeout_s=15):
        calls.append(threading.get_ident())
        time.sleep(0.4)               # slow, but off the GUI thread
        return "my_dut_ssid"

    monkeypatch.setattr(host_platform, "run_link_cmd", slow_scan)

    dlg = _GroupConfigDialog(
        page, "DUT Wi-Fi", [("ssid", "SSID", "my_dut_ssid")],
        {"ssid": "my_dut_ssid"},
        test_probe=lambda v: page._probe_with_span("dut_wifi", v))

    gaps: list[float] = []
    last = [time.perf_counter()]
    beat = QTimer(dlg)
    beat.setInterval(20)

    def _beat():
        now = time.perf_counter()
        gaps.append(now - last[0])
        last[0] = now

    beat.timeout.connect(_beat)
    try:
        dlg.show()
        qapp.processEvents()
        beat.start()
        dlg.test_button.click()
        deadline = time.time() + 5.0
        while time.time() < deadline:
            qapp.processEvents()
            text = dlg.test_result.text()
            if text and text != "Testing ...":
                break
            time.sleep(0.005)
        beat.stop()
        # the probe really ran, on a thread other than the GUI thread
        assert calls, "host_platform.run_link_cmd was never invoked"
        assert calls[0] != gui_ident, (
            "the probe ran on the GUI thread (would freeze the window)")
        assert "Test Connection PASSED" in dlg.test_result.text()
        # §3.7(b): no freeze -> the heartbeat never stalls past 300 ms even
        # though the scan slept 400 ms on the worker thread
        assert gaps, "heartbeat never fired"
        assert max(gaps) < 0.3, (
            f"GUI froze during the probe: max heartbeat gap "
            f"{max(gaps) * 1000:.0f} ms")
    finally:
        beat.stop()
        dlg.deleteLater()
