# -*- coding: utf-8 -*-
"""M171: the main power input ways (pure model cases).

M179 removed the node-04 input card; the way model, its ranking and the
prompt helpers stay because old YAML still round-trips them and node 05 /
06 consume ``ict_power`` / the prompt text.
"""
from __future__ import annotations

from pathlib import Path

from mtkgui.gui.yamlbuild.equipment_config import (
    EquipmentConfig,
    PowerInputWay,
    adapter_prompt,
    detect_power_inputs,
    strongest_way,
    validate,
)
from mtkgui.ict.netparse import read_text_any_encoding
from mtkgui.ict.netparse.parser import parse_testable_nets

FIXTURE = Path(__file__).parent / "fixtures" / "NET-96317_A.net"

#: the 96317 BOM entries the evidence strings name
BOM = {
    "F1": {"part_number": "FUSE",
           "description": "FUSE FAST ACTING 5A 32V"},
    "J45": {"part_number": "CON",
            "description": "CON 1 PWR PLUG RA TH 6A 35V"},
    "U17": {"part_number": "IC",
            "description": "IC USB PD TYPE C CURRENT LIMITED PWR SW "
                           "2.5-5.5V"},
    "U45": {"part_number": "IC",
            "description": "IC USB PD TYPE C CURRENT LIMITED PWR SW "
                           "2.5-5.5V"},
}


def _testable() -> dict:
    """The 96317 NET fixture as the node-02 testable_nets mapping."""
    result = parse_testable_nets(read_text_any_encoding(str(FIXTURE)))
    testable: dict = {}
    for record, category in (
            *((rec, "Power") for rec in result.power),
            *((rec, "Clock") for rec in result.clock)):
        testable[record.name] = {"category": category,
                                 "members": list(record.members)}
    return testable


# ------------------------------------------------------------- detection
def test_detect_power_inputs_lists_the_three_net_ways():
    ways = detect_power_inputs(_testable(), BOM)
    ranked = [way for way in ways if way.tier >= 0]
    assert [way.net for way in ranked] == \
        ["DC_5V_IN", "5V_SDA_PSW", "5V_USB0_OTG"]
    by_net = {way.net: way for way in ways}
    assert by_net["DC_5V_IN"].tier == 0
    assert "fuse F1" in by_net["DC_5V_IN"].evidence
    assert "PWR PLUG J45" in by_net["DC_5V_IN"].evidence
    assert by_net["5V_SDA_PSW"].tier == 1
    assert "USB-PD current-limited PWR SW U17" in \
        by_net["5V_SDA_PSW"].evidence
    assert by_net["5V_USB0_OTG"].tier == 1
    evidence = by_net["5V_USB0_OTG"].evidence
    assert "U45" in evidence and "TP89" in evidence


# ------------------------------------------------------------ validation
def _config(ways) -> EquipmentConfig:
    config = EquipmentConfig(check_run=True)
    config.power_inputs = list(ways)
    return config


def test_confirmed_way_requires_an_override_reason_below_tier_zero():
    way = PowerInputWay(key="way1", label="USB Type-C", net="USB_IN",
                        tier=-1, volts=5.0, amps=1.0, confirmed=True)
    ok, message = validate(_config([way]))
    assert ok is False
    assert "reason required" in message
    way.override = "measured 5 V on the bench inlet"
    assert validate(_config([way])) == (True, "")


def test_two_ways_on_one_net_is_rejected():
    ways = [
        PowerInputWay(key="way1", label="DC jack", net="DC_5V_IN", tier=0,
                      volts=5.0, amps=5.0, confirmed=True),
        PowerInputWay(key="way2", label="USB Type-C", net="DC_5V_IN",
                      tier=1, volts=5.0, amps=1.0, confirmed=True),
    ]
    ok, message = validate(_config(ways))
    assert ok is False
    assert message == "two ways share DC_5V_IN"


# ------------------------------------------------------------- downstream
def _confirmed_dc_and_usb() -> list[PowerInputWay]:
    return [
        PowerInputWay(key="way1", label="DC jack", net="DC_5V_IN", tier=0,
                      volts=5.0, amps=5.0, confirmed=True,
                      prompt_on="Insert the DC jack (DC_5V_IN), then press Go."),
        PowerInputWay(key="way2", label="USB Type-C", net="5V_USB0_OTG",
                      tier=1, volts=5.0, amps=1.5, confirmed=True,
                      prompt_on="Insert the USB Type-C (5V_USB0_OTG), "
                                "then press Go."),
    ]


def test_power_on_prompt_enumerates_the_confirmed_ways():
    ways = _confirmed_dc_and_usb()
    assert adapter_prompt(ways) == (
        "Insert the DC jack (DC_5V_IN), or the USB Type-C "
        "(5V_USB0_OTG), then press Go.")


def test_psu_drives_the_strongest_confirmed_way():
    ways = _confirmed_dc_and_usb()
    assert strongest_way(ways).net == "DC_5V_IN"
