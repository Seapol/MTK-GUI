# -*- coding: utf-8 -*-
"""M216: first-article BT triage markers.

The BT L2CAP row must say whether the DUT lacks l2ping, the host has no
Bluetooth address, or the link genuinely failed.  A missing tool is a
station/DUT prerequisite gap, not a silent timeout.
"""
from __future__ import annotations

from mtkgui.engine import fct_test_runner


class _Serial:
    def __init__(self, lines):
        self.data = ("\n".join(lines) + ("\n" if lines else "")).encode()

    def write(self, _data):
        return None

    def flush(self):
        return None

    def reset_input_buffer(self):
        return None

    def read(self, _size=4096):
        chunk, self.data = self.data, b""
        return chunk


def test_missing_host_address_is_unconfigured(monkeypatch):
    monkeypatch.setattr(fct_test_runner, "host_bt_address", lambda _r: "")
    verdict, text = fct_test_runner.dut_bt_l2ping(_Serial([]), None, 1)
    assert verdict == "ERROR"
    assert "BT_L2CAP_UNCONFIGURED" in text


def test_missing_l2ping_is_tool_missing(monkeypatch):
    monkeypatch.setattr(fct_test_runner, "host_bt_address",
                        lambda _r: "AA:BB:CC:DD:EE:FF")
    verdict, text = fct_test_runner.dut_bt_l2ping(
        _Serial(["BT_L2CAP_TOOL_MISSING"]), None, 1)
    assert verdict == "ERROR"
    assert "BT_L2CAP_TOOL_MISSING" in text


def test_link_ok_still_passes(monkeypatch):
    monkeypatch.setattr(fct_test_runner, "host_bt_address",
                        lambda _r: "AA:BB:CC:DD:EE:FF")
    verdict, text = fct_test_runner.dut_bt_l2ping(
        _Serial(["10 sent, 10 received, 0% loss"]), None, 10)
    assert verdict == "PASS"
    assert "0% loss" in text
