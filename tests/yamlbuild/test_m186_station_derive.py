# -*- coding: utf-8 -*-
"""M186 A: derive_capabilities resource / console / instrument mapping."""
from __future__ import annotations

from mtkgui import station_config as sc


def _equipment(*drop):
    eq = {
        "daq973a": {"title": "DAQ973A",
                    "connection": {"interface": "GPIB",
                                   "address": "GPIB0::9::INSTR"}},
        "u2355a": {"title": "U2355A"},
        "psu": {"title": "N5747A"},
        "m908a_1": {"title": "M908A 1"},
        "m908a_2": {"title": "M908A 2"},
        "m907a": {"title": "M907A"},
        "fixture": {"title": "Fixture"},
        "control_board": {"title": "Control Board",
                          "groups": {"signals": {"press": {}, "inpos": {}}}},
        "host_pc": {"title": "Host PC", "groups": {
            "serial": {"ser1": {}}, "ssh": {"ssh1": {}},
            "rj45": {"host_ip": ""}, "wifi": {"host_ip": ""},
            "bluetooth": {"adapter": ""}}},
        "router": {"title": "Router",
                   "groups": {"enabled": {"enabled": True}}},
    }
    for key in drop:
        eq.pop(key, None)
    return eq


def test_derive_full_rack_capacities():
    caps = sc.derive_capabilities(_equipment(), [], "ATE")
    resources = caps["resources"]
    assert resources["r_gnd_points"] == 80
    assert resources["voltage_points"] == 80
    assert resources["rails"] == 12
    assert resources["counters"] == 2
    assert resources["dio_lines"] == 24
    assert resources["ai_channels"] == 12
    assert resources["fixture_signals"] == 8
    assert caps["fixture"]["type"] == "ATE"
    assert caps["fixture"]["probe_pins"] == 96
    assert caps["fixture"]["control_signals"] == 2   # two signals present
    assert caps["instruments"]["daq973a"]["present"] is True
    assert caps["instruments"]["daq973a"]["address"] == "GPIB0::9::INSTR"
    assert set(caps["instruments"]) == {"daq973a", "u2355a", "n5747a"}


def test_derive_without_u2355a_has_zero_rails():
    caps = sc.derive_capabilities(_equipment("u2355a"), [], "ATE")
    resources = caps["resources"]
    assert resources["rails"] == 0
    assert resources["counters"] == 0
    assert resources["dio_lines"] == 0
    assert resources["ai_channels"] == 0


def test_derive_without_m908a_has_zero_points():
    caps = sc.derive_capabilities(
        _equipment("m908a_1", "m908a_2"), [], "ATE")
    assert caps["resources"]["r_gnd_points"] == 0
    assert caps["resources"]["voltage_points"] == 0


def test_console_names_are_ser1_to_ser4_and_ssh1():
    console = [
        {"name": "SER1", "kind": "serial", "params": {}},
        {"name": "SER2", "kind": "serial", "params": {}},
        {"name": "SSH1", "kind": "ssh", "params": {}},
    ]
    caps = sc.derive_capabilities(_equipment(), console, "ATE")
    assert caps["console"] == ["SER1", "SER2", "SSH1"]
