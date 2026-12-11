# -*- coding: utf-8 -*-
"""v2-11 (node 05) Build ICT Test Sequence headless model."""
from __future__ import annotations

from mtkgui.gui.yamlbuild.ict_sequence_v2 import (
    BLOCK_CLK, BLOCK_DCV, BLOCK_OHM, BLOCK_POWER, BLOCK_SETUP,
    BLOCK_TEARDOWN, IctStep, KIND_CLOCK_HZ, KIND_OP, KIND_RGND,
    OP_DAQ_AI_END, OP_DAQ_AI_START, OP_INSTRUMENTS, OP_POWER,
    OP_RESET, POWER_OFF, POWER_ON, block_of, emit_sequence,
    generate_sequence, parse_sequence, to_engine_cases,
    validate_sequence)
from mtkgui.gui.yamlbuild.station_resource import (
    ClockRow, StationResource, PowerRow)

POWER_NETS = ["VDD1", "VDD2"]
CLOCK_NETS = ["CLK1"]


def test_generate_sequence_blocks():
    steps = generate_sequence(POWER_NETS, CLOCK_NETS, rails_enabled=False)
    blocks = [block_of(s) for s in steps]
    assert blocks == [
        BLOCK_SETUP, BLOCK_SETUP,          # Init + Fixture Ready
        BLOCK_OHM, BLOCK_OHM,              # R-GND x2
        BLOCK_POWER,                       # Power On DUT
        BLOCK_DCV, BLOCK_DCV,              # Power Voltage x2
        BLOCK_CLK,                         # Clock Hz
        BLOCK_TEARDOWN, BLOCK_TEARDOWN,    # Power Off + Reset
    ]
    assert steps[0].name == "Init Instruments"
    assert steps[-1].name == "Reset Instruments"


def test_generate_sequence_with_rails():
    steps = generate_sequence(POWER_NETS, CLOCK_NETS, rails_enabled=True)
    power_block = [s for s in steps if block_of(s) == BLOCK_POWER]
    assert [s.name for s in power_block] == [
        "DAQ AI Start", "Power On DUT", "DAQ AI End"]


def test_validate_sequence_ok():
    steps = generate_sequence(POWER_NETS, CLOCK_NETS, rails_enabled=True)
    assert validate_sequence(steps) == (True, "")


def test_validate_requires_init_reset():
    steps = generate_sequence(POWER_NETS, CLOCK_NETS, rails_enabled=False)
    steps = steps[1:-1]  # drop Init + Reset
    ok, msg = validate_sequence(steps)
    assert not ok
    assert "start with Init Instruments" in msg


def test_validate_two_power_on():
    steps = generate_sequence(POWER_NETS, CLOCK_NETS, rails_enabled=False)
    extra = IctStep(name="Power On DUT", kind=KIND_OP, op_type=OP_POWER,
                    power_state=POWER_ON)
    steps.insert(4, extra)
    ok, msg = validate_sequence(steps)
    assert not ok
    assert "one power-on per sequence" in msg


def test_validate_unpaired_daq_ai():
    steps = generate_sequence(POWER_NETS, CLOCK_NETS, rails_enabled=True)
    # remove the End step -> unpaired
    steps = [s for s in steps if s.op_type != OP_DAQ_AI_END]
    ok, msg = validate_sequence(steps)
    assert not ok
    assert "not closed" in msg


def test_validate_timeout_bad():
    steps = generate_sequence(POWER_NETS, CLOCK_NETS, rails_enabled=False)
    steps[2].timeout_ms = -5
    ok, msg = validate_sequence(steps)
    assert not ok
    assert "positive number" in msg


def test_yaml_round_trip_flat():
    steps = generate_sequence(POWER_NETS, CLOCK_NETS, rails_enabled=True)
    rows = emit_sequence(steps)
    # no block markers: every row is a step
    assert all("kind" in r for r in rows)
    back = parse_sequence(rows)
    assert [s.name for s in back] == [s.name for s in steps]
    assert back[0].op_type == OP_INSTRUMENTS
    assert back[-1].op_type == OP_RESET
    # power state round-trips
    power = [s for s in back if s.op_type == OP_POWER]
    assert [s.power_state for s in power] == [POWER_ON, POWER_OFF]


def test_block_of_test_kinds():
    assert block_of(IctStep("r", KIND_RGND)) == BLOCK_OHM
    assert block_of(IctStep("v", "Power Voltage")) == BLOCK_DCV
    assert block_of(IctStep("c", KIND_CLOCK_HZ)) == BLOCK_CLK


def test_init_reset_carry_enabled_instruments():
    instruments = ["daq973a", "u2355a", "n5747a"]
    steps = generate_sequence(POWER_NETS, CLOCK_NETS, rails_enabled=False,
                              instruments=instruments)
    assert steps[0].params.get("instruments") == instruments
    assert steps[-1].params.get("instruments") == instruments
    # without instruments, the param is absent (empty params dict)
    bare = generate_sequence([], [], rails_enabled=False)
    assert "instruments" not in bare[0].params


# ---------------------------------------------------------------------------
# v2-11b A: the engine's ict_test_cases shape
# ---------------------------------------------------------------------------
def _equipment() -> StationResource:
    return StationResource(
        power_rows=[PowerRow(net="VDD1")],
        clock_rows=[ClockRow(net="CLK1", nominal_hz=24000000.0)])


def _test_steps() -> list:
    return [IctStep("R-GND - VDD1", KIND_RGND, net="VDD1"),
            IctStep("Power Voltage - VDD1", "Power Voltage", net="VDD1"),
            IctStep("Clock Hz - CLK1", KIND_CLOCK_HZ, net="CLK1")]


def test_to_engine_cases_test_row_shape():
    cases = to_engine_cases(_test_steps(), _equipment())
    for case in cases:
        assert {"unit", "threshold_min", "threshold_max",
                "enable"} <= set(case)
        assert "not_tested" not in case


def test_to_engine_cases_does_not_read_node04_limits():
    # M197: node 05 is the only limit owner.  A row without its own
    # limits keeps the missing marker, even when node 04 has old values.
    cases = to_engine_cases(_test_steps(), _equipment())
    assert cases[0]["threshold_min"] == "—"
    assert cases[0]["threshold_max"] == "—"
    assert cases[2]["threshold_min"] == "—"
    assert cases[2]["threshold_max"] == "—"


def test_generate_sequence_seeds_node05_limits():
    steps = generate_sequence(
        POWER_NETS, ["CLK_24M"], rails_enabled=False,
        power={"psu_voltage": 5.0, "psu_current_limit": 3.0,
               "nominals": {"VDD1": 3.3, "VDD2": 1.8}})
    r_gnd = next(s for s in steps if s.kind == KIND_RGND)
    assert r_gnd.min_val == "1.667"
    assert r_gnd.max_val == ""
    voltage = next(s for s in steps if s.kind == "Power Voltage")
    assert voltage.expected == "3.300"
    assert voltage.min_val == "3.297"
    assert voltage.max_val == "3.303"
    clock = next(s for s in steps if s.kind == KIND_CLOCK_HZ)
    assert clock.expected == "24000.000"
    assert clock.min_val == "23998.800"
    assert clock.max_val == "24001.200"
    assert clock.ppm == "50"
    cases = to_engine_cases(steps, _equipment())
    r_gnd_case = next(c for c in cases if c["kind"] == KIND_RGND)
    assert r_gnd_case["unit"] == "Ω"
    assert r_gnd_case["threshold_min"] == "1.667"
    clock_case = next(c for c in cases if c["kind"] == KIND_CLOCK_HZ)
    assert clock_case["unit"] == "kHz"
    assert clock_case["threshold_min"] == "23998.800"


def test_to_engine_cases_op_row_has_enable_and_op_params():
    step = IctStep("Power On DUT", KIND_OP, op_type=OP_POWER,
                   power_state=POWER_ON)
    case = to_engine_cases([step], _equipment())[0]
    assert case["kind"] == "op"
    assert case["op_params"]["type"] == OP_POWER
    assert case["op_params"]["state"] == POWER_ON
    assert case["enable"] is True
