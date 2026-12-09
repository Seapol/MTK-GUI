# -*- coding: utf-8 -*-
"""Node 04 Station Resource headless model (no ICT limits)."""
from __future__ import annotations

from mtkgui.gui.yamlbuild.station_resource import (
    MECHANISM_MANUAL, MECHANISM_PSU, MECHANISM_PSU_RELAY,
    MECHANISM_RELAY, RESOURCE_COUNTER, RESOURCE_OUT_OF_RANGE,
    RESOURCE_TOTALIZER, SOURCE_ADAPTER, SOURCE_PSU, ClockRow,
    StationResource, PowerRow, RailRow, capacity_components,
    capacity_line, clock_resolution_ppm,
    derive_mechanism, emit_station_resource, map_clock_resource,
    parse_station_resource, validate)
from mtkgui.gui.yamlbuild.model import YamlBuildModel


# ------------------------------------------------------------- instruments
def test_capacity_line_full_rack():
    cfg = StationResource()
    assert capacity_components(cfg.instruments) == {
        "v_ohm_pts": 80, "dio_out": 8, "dio_in": 8, "counters": 2,
        "ai": 12, "dio_u2355a": 24, "psu": 1}
    assert capacity_line(cfg.instruments) == (
        "80 V/Ohm pts | 8 DIO out / 8 DIO in (907A) | "
        "12 AI + 24 DIO + 2 counters (U2355A) | 1 PSU")


def test_capacity_line_one_module_off():
    cfg = StationResource()
    cfg.instruments["daqm908a_2"] = False
    assert capacity_components(cfg.instruments)["v_ohm_pts"] == 40


# ------------------------------------------------------------- mechanism
def test_derive_mechanism_four_combos():
    assert derive_mechanism(SOURCE_PSU, False) == MECHANISM_PSU
    assert derive_mechanism(SOURCE_PSU, True) == MECHANISM_PSU_RELAY
    assert derive_mechanism(SOURCE_ADAPTER, True) == MECHANISM_RELAY
    assert derive_mechanism(SOURCE_ADAPTER, False) == MECHANISM_MANUAL


# ------------------------------------------------------------- clock
def test_map_clock_resource_three_ranges():
    assert map_clock_resource(32_768) == RESOURCE_TOTALIZER
    assert map_clock_resource(1_000_000) == RESOURCE_COUNTER
    assert map_clock_resource(100_000) == RESOURCE_TOTALIZER     # boundary
    assert map_clock_resource(6_000_000) == RESOURCE_COUNTER     # boundary
    assert map_clock_resource(7_000_000) == RESOURCE_OUT_OF_RANGE


def test_clock_resolution_is_a_capability_check():
    # resolution at 32.768 kHz / 1 s ~= 30.5 ppm
    assert 30 < clock_resolution_ppm(32_768, 1.0) < 31
    # 0.1 s gate -> ~305 ppm (coarser than tolerance)
    assert clock_resolution_ppm(32_768, 0.1) > 300



# ------------------------------------------------------------- gate
def _allocated() -> StationResource:
    cfg = StationResource()
    cfg.check_run = True
    cfg.power_rows = [PowerRow(net="VDD1", channel="daqm908a_1:1")]
    cfg.clock_rows = [ClockRow(net="CLK1", nominal_hz=32768,
                               resource=RESOURCE_TOTALIZER)]
    return cfg


def test_validate_does_not_require_instrument_check():
    # M197: availability is a read-only status, never a completion gate.
    cfg = StationResource()
    ok, item = validate(cfg)
    assert ok is True and item == ""


def test_validate_power_not_allocated():
    cfg = _allocated()
    cfg.power_rows.append(PowerRow(net="VDD2", channel=""))
    ok, item = validate(cfg)
    assert not ok
    assert item == "1 power nets not allocated"


def test_validate_adapter_needs_relay_or_prompt():
    cfg = _allocated()
    cfg.source = SOURCE_ADAPTER
    cfg.prompt_on = ""
    cfg.prompt_off = ""
    cfg.fixture.relay_channel = ""
    ok, item = validate(cfg)
    assert not ok
    # M184: an empty power-up prompt is the specific refusal now
    assert item == "adapter source needs a power-up prompt"
    # a power-up prompt alone is still not enough: the off prompt / relay
    # is required (the original "relay or both prompts" gate)
    cfg.prompt_on = "Insert the DUT power adapter, then press Go."
    ok, item = validate(cfg)
    assert not ok
    assert item == "adapter power needs the fixture relay or a prompt"
    # both prompts non-empty satisfies it (default prompt_off stays set)
    cfg.prompt_off = "Remove the DUT power adapter, then press Go."
    assert validate(cfg)[0] is True


def test_validate_duplicate_rail_ai():
    cfg = _allocated()
    cfg.rails.rows = [
        RailRow(rail="VDD1", ai_channel="U2355A AI01", order=1),
        RailRow(rail="VDD2", ai_channel="U2355A AI01", order=2),
    ]
    ok, item = validate(cfg)
    assert not ok
    assert item == "duplicate rail AI channel"


def test_validate_malformed_port():
    cfg = _allocated()
    cfg.fixture.port1 = "30"
    ok, item = validate(cfg)
    assert not ok
    assert item == "fixture port address malformed"


# ------------------------------------------------------------- yaml
def test_yaml_round_trip():
    cfg = _allocated()
    cfg.source = SOURCE_ADAPTER
    cfg.fixture.relay_channel = "daqm907a:1:0"
    cfg.rails.rows = [RailRow(rail="VDD1", nominal_v=1.8,
                              ai_channel="u2355a:ai1", order=1)]
    cfg.peripherals.wifi = True
    out = parse_station_resource(emit_station_resource(cfg))
    assert out.source == SOURCE_ADAPTER
    assert out.fixture.relay_channel == "daqm907a:1:0"
    assert out.power_rows[0].channel == "daqm908a_1:1"
    # M166: the legacy node-04 spelling is normalised on import
    assert out.rails.rows[0].ai_channel == "U2355A AI01"
    assert out.peripherals.wifi is True
    assert not hasattr(out.power_rows[0], "min_v")
    assert not hasattr(out.power_rows[0], "r_gnd_min_ohm")
    assert not hasattr(out.clock_rows[0], "ppm")
    assert not hasattr(out.rails.rows[0], "min_v")
    # check_run is a build-session gate, intentionally not persisted


def test_legacy_equipment_config_section_is_rejected():
    model = YamlBuildModel()
    errors = model.apply_yaml_dict(
        {"yaml_build": {"equipment_config": {}}})
    assert errors == [
        "legacy yaml_build.equipment_config is not supported; "
        "rebuild the project in the current MTK version"]
