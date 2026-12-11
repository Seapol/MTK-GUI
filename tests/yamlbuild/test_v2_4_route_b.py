# -*- coding: utf-8 -*-
"""v2-4 (node 02) Route B importer + rules.v2 schema — headless.

The Route B importer reads an ICT Excel ``RESULTS`` sheet and the
rules layer now refuses the superseded v1 schema.
"""
from __future__ import annotations

import json
import os

import pytest

from mtkgui.ict.netparse.route_b import (REASON_Y_DESIGNATOR,
                                         parse_results_sheet)
from mtkgui.ict.netparse.rule_layers import load_external

FIXTURES = os.path.join(os.path.dirname(__file__), "..", "fixtures")
PROD = os.path.join(
    FIXTURES, "96317_FRDM-IMXRT700_SPREADSHEET_revA_for_production.xlsx")
VARIANT = os.path.join(
    FIXTURES,
    "96317_FRDM-IMXRT700_SPREADSHEET_revA_for_production_variant_TP11.xlsx")


# ---------------------------------------------------------- Route B parse
def test_route_b_parses_results_sheet():
    """The real workbook (Y3 -> TP1.1 variant) parses to the v2 counts.

    The sheet has 16 impedance power nets == 16 voltage power nets and
    one probeable clock (TP1.1).  It carries NO GND data row - the GND
    reference (TP6.1 TP46.1) only appears in the impedance PROCEDURE
    text, so the GND bucket is empty here (the directive's "GND 1 net /
    16 points" does not match this workbook).  The two crystals above
    6 MHz stay Clock rows (M213), so nothing is skipped.
    """
    result = parse_results_sheet(VARIANT)
    assert result.count("Power") == 16
    assert result.count("SE Clock") == 3
    assert result.count("GND") == 0
    assert result.count("Other") == 0
    assert result.gate_ok is True
    assert result.summary() == (
        "Power 16 · SE Clock 3 · GND 0 · Other 0 · skipped 0 rows")


def test_route_b_voltage_block_feeds_power_nominal():
    """The Voltage block's Nominal(V) column feeds the Power rows.

    Route B builds Power rows from the impedance block, but node 02 is
    allowed to carry the nominal voltage only: the workbook's voltage
    nominal is copied by net name; Min/Max never enter node 02.
    """
    result = parse_results_sheet(VARIANT)
    power = [n for n in result.nets if n.category == "Power"]
    assert len(power) == 16
    assert all(n.nominal for n in power)
    by_name = {n.name: n for n in power}
    assert by_name["SYS_5V0"].nominal == "5"
    assert by_name["DCDC_3V3"].nominal == "3.3"
    assert by_name["VDDN"].nominal == "1.1"


def test_route_b_missing_voltage_nominal_stays_empty_and_warns(tmp_path):
    """A blank / absent voltage nominal is never inferred from the name."""
    import openpyxl

    path = tmp_path / "missing-nominal.xlsx"
    wb = openpyxl.Workbook()
    ws = wb.active
    ws.title = "RESULTS"
    ws.append(["#", "TESTS", "PROCEDURE", "Refdes", "Expected"])
    ws.append([2, "STATIC IMPEDANCE TEST", "x", "Reference Designator",
               "Expected Value"])
    ws.append([None, None, "SYS_5V0", "TP35.1", "> 10"])
    ws.append([3, "VOLTAGE MEASUREMENTS", "x", "Reference Designator",
               "Min(V)", "Nominal(V)", "Max(V)"])
    ws.append([None, None, "SYS_5V0", "TP35.1", "4.5", None, "5.25"])
    wb.save(path)

    result = parse_results_sheet(str(path))
    power = [n for n in result.nets if n.category == "Power"][0]
    assert power.nominal == ""

    from mtkgui.gui.yamlbuild.parse_nets_v2 import collapse_route_b
    state = collapse_route_b(result)
    row = next(r for r in state.rows if r.name == "SYS_5V0")
    assert row.nominal == "NA"
    assert "nominal missing" in row.warnings
    assert row.status == "REVIEW"


def test_route_b_clock_above_counter_stays_a_clock():
    """Y1 / Y2 / Y3 are above 6 MHz: still Clock rows (M213).

    Node 02 never drops a single-ended clock because of its frequency;
    the row keeps the "above every counter" note and node 04 decides
    that no resource exists.
    """
    from mtkgui.ict.netparse.route_b import REASON_ABOVE_COUNTER

    result = parse_results_sheet(PROD)
    other = [n for n in result.nets if n.category == "Other"]
    slow = [n for n in result.nets if n.category == "SE Clock"
            and n.note == REASON_ABOVE_COUNTER]
    assert other == []
    assert len(slow) == 2
    assert result.skipped == []


def test_route_b_gnd_collapse(tmp_path):
    """A single GND row collapses its points into (N points)."""
    import openpyxl

    path = tmp_path / "gnd.xlsx"
    wb = openpyxl.Workbook()
    ws = wb.active
    ws.title = "RESULTS"
    ws.append(["#", "TESTS", "PROCEDURE", "Refdes", "Expected"])
    ws.append([2, "STATIC IMPEDANCE TEST", "x", "Reference Designator",
               "Expected Value"])
    ws.append([None, None, "GND", "TP6.1 TP46.1", "> 10"])
    ws.append([None, None, "SYS_5V0", "TP35.1", "> 10"])
    ws.append([3, "VOLTAGE MEASUREMENTS", "x", "Reference Designator",
               "Min"])
    ws.append([None, None, "SYS_5V0", "TP35.1", "4.5"])
    wb.save(path)

    result = parse_results_sheet(str(path))
    assert result.count("GND") == 1
    assert result.gnd_points == 2
    assert result.count("Power") == 1
    gnd = [n for n in result.nets if n.category == "GND"][0]
    assert gnd.name == "GND"
    assert gnd.test_point == "(2 points)"


def test_route_b_missing_results_sheet(tmp_path):
    import openpyxl

    path = tmp_path / "noresults.xlsx"
    wb = openpyxl.Workbook()
    wb.active.title = "Other"
    wb.save(path)
    with pytest.raises(ValueError, match="has no 'RESULTS' sheet"):
        parse_results_sheet(str(path))


# ------------------------------------------------------------- rules v2
def test_rules_v1_is_refused(tmp_path):
    path = tmp_path / "v1.json"
    path.write_text(json.dumps({
        "schema": "mtkgui.ict.netparse.rules.v1",
        "tokens": {"add": {"power": ["NEWRAIL"]}},
    }), encoding="utf-8")
    with pytest.raises(ValueError, match=(
            "Unsupported net-rule schema: mtkgui.ict.netparse.rules.v1. "
            "Re-export the rules as v2.")):
        load_external([str(path)])


def test_rules_v2_accepted(tmp_path):
    path = tmp_path / "v2.json"
    path.write_text(json.dumps({
        "schema": "mtkgui.ict.netparse.rules.v2",
        "tokens": {"add": {"power": ["NEWRAIL"]}},
    }), encoding="utf-8")
    merged = load_external([str(path)])
    assert "NEWRAIL" in merged["tokens"]["add"]["power"]


def test_route_b_imports_minimum_common_set(tmp_path):
    """Impedance-only / voltage-only nets are dropped, not rejected.

    Hand-built workbooks test a few PMIC switching nodes for impedance
    only; MTK imports the nets that both blocks prove and reports the
    rest with a named reason.
    """
    import openpyxl

    from mtkgui.ict.netparse.route_b import (REASON_NO_IMPEDANCE_ROW,
                                             REASON_NO_VOLTAGE_ROW)

    path = tmp_path / "common-set.xlsx"
    wb = openpyxl.Workbook()
    ws = wb.active
    ws.title = "Results"          # template uses "Results", not "RESULTS"
    ws.append(["#", "TESTS", "PROCEDURE"])
    ws.append([2, "STATIC IMPEDANCE TEST", "x"])
    ws.append([None, None, "P3V3", "Impedance Measure at",
               "Expected Value (ohm, greater than)"])
    ws.append([None, None, "P3V3", "TP65.1", "30"])
    ws.append([None, None, "FS25_BUCK1SW", "TP61.1", "30"])
    ws.append([3, "VOLTAGE MEASUREMENTS", "POWER ON DUT STEPS"])
    ws.append([None, None, "Measure voltages for below rails",
               "Voltage Measure at", "Min(V)", "Nominal(V)", "Max(V)"])
    ws.append([None, None, "P3V3", "TP65.1", "3.14", "3.3", "3.46"])
    ws.append([None, None, "P5V0", "TP16.1", "4.75", "5", "5.25"])
    ws.append([4, "FREQUENCY MEASURMENTS", "x"])
    ws.append([None, None, "OSC 125MHz", "CLK Reference Designator",
               "Min(Hz)", "Nominal(Hz)", "Max(Hz)"])
    ws.append([None, None, "OSC 125MHz", "Y4", "0", "125000000",
               "125006250"])
    wb.save(path)

    result = parse_results_sheet(str(path))
    assert result.validation_ok is True
    assert result.gate_ok is True
    assert [net.name for net in result.nets
            if net.category == "Power"] == ["P3V3"]
    # the 125 MHz oscillator is above the counter range but stays a
    # Clock row (M213)
    assert [net.category for net in result.nets
            if net.name == "OSC 125MHz"] == ["SE Clock"]
    reasons = dict(result.skipped)
    assert reasons["FS25_BUCK1SW"] == REASON_NO_VOLTAGE_ROW
    assert reasons["P5V0"] == REASON_NO_IMPEDANCE_ROW
    assert result.gate_error.startswith("minimum common set: 1 power nets")


def test_route_b_multi_point_cell_is_one_net(tmp_path):
    """``TP1.1, TP14.1`` is one net row, not a dropped row."""
    import openpyxl

    path = tmp_path / "multipoint.xlsx"
    wb = openpyxl.Workbook()
    ws = wb.active
    ws.title = "RESULTS"
    ws.append(["#", "TESTS", "PROCEDURE"])
    ws.append([2, "STATIC IMPEDANCE TEST", "x"])
    ws.append([None, None, "Reference Designator", "Expected Value"])
    ws.append([None, None, "P12V", "TP1.1, TP14.1", "30"])
    ws.append([3, "VOLTAGE MEASUREMENTS", "x"])
    ws.append([None, None, "Reference Designator", "Min", "Nominal"])
    ws.append([None, None, "P12V", "TP1.1", "11.64", "12"])
    ws.append([4, "FREQUENCY MEASUREMENTS", "x"])
    ws.append([None, None, "Measure at", "Min", "Nominal"])
    wb.save(path)

    result = parse_results_sheet(str(path))
    power = [n for n in result.nets if n.category == "Power"]
    assert len(power) == 1
    assert power[0].test_point == "TP1.1, TP14.1"


def test_route_b_clock_rules(tmp_path):
    """RTC / <=6 MHz clocks get a point; faster clocks stay Clock (M213)."""
    import openpyxl

    from mtkgui.ict.netparse.route_b import (REASON_ABOVE_COUNTER,
                                             REASON_CLOCK_RANGE,
                                             REASON_TP_ADDED)

    path = tmp_path / "clocks.xlsx"
    wb = openpyxl.Workbook()
    ws = wb.active
    ws.title = "RESULTS"
    ws.append(["#", "TESTS", "PROCEDURE"])
    ws.append([2, "STATIC IMPEDANCE TEST", "x"])
    ws.append([None, None, "P3V3", "Reference Designator", "Expected Value"])
    ws.append([None, None, "P3V3", "TP1.1", "30"])
    ws.append([3, "VOLTAGE MEASUREMENTS", "x"])
    ws.append([None, None, "P3V3", "Reference Designator", "Min", "Nominal"])
    ws.append([None, None, "P3V3", "TP1.1", "3.14", "3.3"])
    ws.append([4, "FREQUENCY MEASURMENTS", "x"])
    ws.append([None, None, "Part", "Measure at", "Min(Hz)", "Nominal(Hz)"])
    # RTC, no TP, nominal left blank in the sheet
    ws.append([None, None, "XTAL 32.768KHZ RTC", "Y2", 0, None])
    # a 4 MHz clock with a real TP
    ws.append([None, None, "XTAL 4MHZ", "TP9.1", 3999000, 4000000])
    # a 4 MHz clock without a TP
    ws.append([None, None, "XTAL 4MHZ LP", "Y7", 0, None])
    # above the counter range
    ws.append([None, None, "OSC 25MHZ", "Y3", 0, None])
    # a generator covering a range
    ws.append([None, None, "IC CLK GEN 5MHz-200MHz", "U25", 0, None])
    wb.save(path)

    result = parse_results_sheet(str(path))
    clock = {n.name: n for n in result.nets if n.category == "SE Clock"}
    other = {n.name: n for n in result.nets if n.category == "Other"}

    assert clock["XTAL 32.768KHZ RTC"].test_point == "Y2.1"
    assert clock["XTAL 32.768KHZ RTC"].nominal == "32.768"
    assert REASON_TP_ADDED in clock["XTAL 32.768KHZ RTC"].note
    assert clock["XTAL 4MHZ"].test_point == "TP9.1"
    assert clock["XTAL 4MHZ LP"].test_point == "Y7.1"
    assert clock["XTAL 4MHZ LP"].nominal == "4000"
    assert REASON_ABOVE_COUNTER in clock["OSC 25MHZ"].note
    assert clock["OSC 25MHZ"].test_point == ""
    assert clock["OSC 25MHZ"].nominal == "25000"
    assert other == {}
    assert ("IC CLK GEN 5MHz-200MHz", REASON_CLOCK_RANGE) in result.skipped
