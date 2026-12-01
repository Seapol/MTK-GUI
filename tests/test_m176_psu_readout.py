# -*- coding: utf-8 -*-
"""M176 B: the N5747A power-on readout - voltage and current."""
from __future__ import annotations

import sys
from datetime import datetime, timezone
from types import ModuleType

import pytest

from mtkgui.engine.instruments import RealGateway

EQUIPMENT = {
    "psu": {"fields": {"Address": "TCPIP0::192.168.1.20::inst0",
                       "Model": "Keysight N5747A DC Power Supply"},
            "params": {"Voltage set (V)": "5.0",
                       "Current limit (A)": "1.0"}},
}


def _gateway(monkeypatch, current):
    mod = ModuleType("mtkgui.drivers")

    class InstrumentError(Exception):
        pass

    class InstrumentConfigError(InstrumentError):
        pass

    class Status:
        OK = "OK"
        FAIL = "FAIL"
        ERROR = "ERROR"
        TIMEOUT = "TIMEOUT"

    class MeasurementResult:
        def __init__(self, value, unit, status=Status.OK, source="STUB"):
            self.value = value
            self.unit = unit
            self.status = status
            self.source = source
            self.timestamp = datetime.now(timezone.utc)

    mod.InstrumentError = InstrumentError
    mod.InstrumentConfigError = InstrumentConfigError
    mod.Status = Status
    mod.MeasurementResult = MeasurementResult

    class N5747ADriver:
        def open(self, address, options):
            pass

        def close(self):
            pass

        def set_voltage(self, volts):
            pass

        def set_current(self, amps):
            pass

        def output_on(self):
            pass

        def output_off(self):
            pass

        def measure_voltage(self):
            return MeasurementResult(5.01, "V")

        if current is not None:
            def measure_current(self):
                return MeasurementResult(current, "A")

    mod.N5747ADriver = N5747ADriver
    # the engine resolves the package through ``from .. import drivers``:
    # once any other test has imported the real mtkgui.drivers, the
    # package attribute shadows sys.modules, so patch both.
    import mtkgui
    monkeypatch.setitem(sys.modules, "mtkgui.drivers", mod)
    monkeypatch.setattr(mtkgui, "drivers", mod, raising=False)
    return RealGateway(EQUIPMENT)


def test_power_on_logs_voltage_and_current(monkeypatch):
    gateway = _gateway(monkeypatch, 0.42)
    out = gateway._op_power({"type": "power", "state": "on"})
    assert out.verdict == "Done"
    assert ("N5747A set 5.00 V / 1.00 A (equipment.psu.params) -> "
            "output ON, readback 5.01 V / 0.42 A") in out.lines


def test_power_on_without_a_current_readback_says_so(monkeypatch):
    gateway = _gateway(monkeypatch, None)
    out = gateway._op_power({"type": "power", "state": "on"})
    assert out.verdict == "Done"
    assert ("N5747A set 5.00 V / 1.00 A (equipment.psu.params) -> "
            "output ON, readback 5.01 V "
            "(current readback unavailable)") in out.lines


def test_psu_current_over_limit_is_an_error_not_a_fail(monkeypatch):
    gateway = _gateway(monkeypatch, 2.0)
    out = gateway._op_power({"type": "power", "state": "on"})
    assert out.verdict == "Error"
    assert "N5747A current 2.00 A over the 1.00 A limit -> Error " \
        "(Equipment)" in out.lines
