# -*- coding: utf-8 -*-
"""M214: clock rows are kHz end to end.

The owner's ruling (2026-12-11, option B): YAML / tables / report carry
kHz, the instrument drivers stay in Hz and the conversion happens exactly
at the driver boundary.

* node 05 fills ``expected / min / max`` in kHz with three decimals;
* the engine case carries ``unit: kHz``;
* the virtual rack converts the window back to Hz for the counter and
  reports the measured value in kHz.
"""
from __future__ import annotations

import pytest

from mtkgui.gui.yamlbuild.ict_sequence_v2 import (
    KIND_CLOCK_HZ,
    generate_sequence,
    to_engine_cases,
)
from mtkgui.gui.yamlbuild.station_resource import StationResource


def test_clock_limits_are_khz_in_the_build_and_the_case():
    steps = generate_sequence(["VDD1"], ["CLK_24M"], rails_enabled=False,
                              power={"psu_voltage": 5.0,
                                     "psu_current_limit": 3.0,
                                     "nominals": {"VDD1": 3.3}})
    clock = next(s for s in steps if s.kind == KIND_CLOCK_HZ)
    assert clock.expected == "24000.000"
    assert clock.min_val == "23998.800"
    assert clock.max_val == "24001.200"

    case = next(c for c in to_engine_cases(steps, StationResource())
                if c["kind"] == KIND_CLOCK_HZ)
    assert case["unit"] == "kHz"
    assert case["threshold_min"] == "23998.800"
    assert case["threshold_max"] == "24001.200"


def test_virtual_counter_converts_the_khz_window():
    from mtkgui.virtual_hardware import VirtualRack

    rack = VirtualRack(fail_pct=0.0, err_pct=0.0, seed=11)
    rack.psu.set_output(True, 12.0, 3.0)
    result = rack.measure_row("Clock Hz", "Clock Hz - CLK_32K", "kHz",
                              "32.766", "32.770", force="PASS")
    assert result.verdict == "PASS"
    assert result.text == f"{result.value:.3f}"
    assert result.value == pytest.approx(32.768, abs=0.004)


def test_virtual_counter_fails_outside_the_khz_window():
    from mtkgui.virtual_hardware import VirtualRack

    rack = VirtualRack(fail_pct=100.0, err_pct=0.0, seed=5)
    rack.psu.set_output(True, 12.0, 3.0)
    result = rack.measure_row("Clock Hz", "Clock Hz - CLK_32K", "kHz",
                              "32.766", "32.770", force="FAIL")
    assert result.verdict == "FAIL"
