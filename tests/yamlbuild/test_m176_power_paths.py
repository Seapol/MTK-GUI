# -*- coding: utf-8 -*-
"""M176 B: the power page's pure row generators and the ICT plan."""
from __future__ import annotations

import pytest

from mtkgui.gui.yamlbuild import power_paths
from mtkgui.gui.yamlbuild.equipment_config import (
    EquipmentConfig,
    PowerInputWay,
)
from mtkgui.gui.yamlbuild.ict_sequence import (
    generate_sequence,
    standard_ict_sequence,
)

NETS = ("DC_5V_IN", "5V_SDA_PSW", "5V_USB0_OTG")


def _way(net: str, slot: int, *, tier: int = 0, connector: str = "",
         pin: str = "", volts: float = 5.0, label: str = "DC jack",
         ict: bool = True, fct: bool = False) -> PowerInputWay:
    return PowerInputWay(
        key=f"way-{net}", label=label, net=net, connector=connector,
        pin=pin, volts=volts, amps=1.0, tier=tier, ict=ict, fct=fct,
        primary_slot=slot, confirmed=True)


def _config(*ways) -> EquipmentConfig:
    config = EquipmentConfig()
    config.power_inputs = list(ways)
    config.psu_voltage = 12.0
    config.psu_current_limit = 3.0
    return config


def _testable() -> dict:
    return {net: {"category": "Power", "members": [f"TP{index}.1"]}
            for index, net in enumerate(NETS, start=1)}


def _sequence(config):
    rows = generate_sequence(_testable())
    return standard_ict_sequence(rows, rail_count=0,
                                 plan=power_paths.ict_plan(config))


# --------------------------------------------------------------- prompts
def test_input_prompt_template_carries_volts_connector_and_pin():
    way = _way("DC_5V_IN", 1, connector="J45", pin="1")
    assert power_paths.input_prompt(way) == (
        "Please apply DC 5V on J45.1 and then check voltage 5V")


def test_input_prompt_degrades_without_a_refdes():
    way = _way("5V_SDA_PSW", 2, label="USB-PD inlet")
    assert power_paths.input_prompt(way) == (
        "Please apply DC 5V on the USB-PD inlet (5V_SDA_PSW) "
        "and then check voltage 5V")


def test_input_prompt_never_invents_volts_for_a_zero_nominal():
    way = _way("MYSTERY_RAIL", 1, volts=0.0, label="Other")
    prompt = power_paths.input_prompt(way)
    assert "DC xxV" in prompt and "0V" not in prompt


# ------------------------------------------------------------------- ICT
def test_ict_plan_pairs_apply_measure_unplug_for_every_input_but_the_last():
    config = _config(_way("DC_5V_IN", 1, connector="J45", pin="1"),
                     _way("5V_SDA_PSW", 2, tier=1, label="USB-PD inlet"),
                     _way("5V_USB0_OTG", 3, tier=1, label="USB Type-C"))
    kinds = [entry["kind"] for entry in power_paths.ict_plan(config)]
    assert kinds == ["gostop", "voltage", "unplug",
                     "gostop", "voltage", "unplug",
                     "gostop", "voltage_all"]


def test_ict_plan_gives_the_last_input_every_power_net_exactly_once():
    config = _config(_way("DC_5V_IN", 1), _way("5V_SDA_PSW", 2, tier=1))
    names = [row[1] for row in _sequence(config)]
    last_apply = max(index for index, name in enumerate(names)
                     if name.startswith("MessageGoStop: Please apply"))
    sweep = names[last_apply + 1:]
    for net in NETS:
        assert sweep.count(f"Power Voltage - {net}") == 1


def test_ict_plan_has_no_unplug_after_the_last_input():
    config = _config(_way("DC_5V_IN", 1), _way("5V_SDA_PSW", 2, tier=1))
    names = [row[1] for row in _sequence(config)]
    last_apply = max(index for index, name in enumerate(names)
                     if name.startswith("MessageGoStop: Please apply"))
    assert not any(name.startswith("MessageGoStop: Remove the DC supply")
                   for name in names[last_apply:])


def test_ict_plan_skips_an_unchecked_input():
    config = _config(_way("DC_5V_IN", 1),
                     _way("5V_SDA_PSW", 2, tier=1, ict=False))
    plan = power_paths.ict_plan(config)
    assert [entry.get("net") for entry in plan] == ["DC_5V_IN", None]
    assert not any(entry["kind"] == "unplug" for entry in plan)


def test_ict_plan_keeps_exactly_one_power_off_after_all_voltage_rows():
    config = _config(_way("DC_5V_IN", 1), _way("5V_SDA_PSW", 2, tier=1))
    names = [row[1] for row in _sequence(config)]
    assert names.count("Power Off DUT") == 1
    power_off = names.index("Power Off DUT")
    voltage_at = [index for index, name in enumerate(names)
                  if name.startswith("Power Voltage - ")]
    assert max(voltage_at) < power_off
    assert names[power_off + 1] == "Reset Instruments"


def test_unplug_prompt_degrades_without_a_refdes():
    way = _way("5V_USB0_OTG", 3, label="USB Type-C")
    assert power_paths.unplug_prompt(way) == (
        "Remove the DC supply from the USB Type-C (5V_USB0_OTG), "
        "then press Go")


def test_standard_ict_sequence_without_a_plan_is_unchanged():
    rows = generate_sequence(_testable())
    assert standard_ict_sequence(rows, rail_count=1) == \
        standard_ict_sequence(rows, rail_count=1, plan=None)
    assert standard_ict_sequence(rows, rail_count=1) == \
        standard_ict_sequence(rows, rail_count=1, plan=[])


# ------------------------------------------------------------------- FCT
def test_fct_plan_adapter_mode_emits_one_gostop_per_fct_input():
    config = _config(_way("DC_5V_IN", 1, connector="J45", pin="1", fct=True),
                     _way("5V_SDA_PSW", 2, fct=False),
                     _way("5V_USB0_OTG", 3, fct=True))
    steps = power_paths.fct_power_steps(config, adapter=True)
    assert len(steps) == 2
    assert all(step.name.startswith("MessageGoStop: Please apply DC")
               for step in steps)
    assert all(step.params.get("power_source") == "node04"
               for step in steps)


def test_fct_plan_psu_mode_emits_power_on_and_the_optional_gostop():
    config = _config(_way("DC_5V_IN", 1, volts=5.0))
    steps = power_paths.fct_power_steps(config, adapter=False)
    assert steps[0].name == "Power On DUT"
    assert steps[0].params["power_source"] == "node04"
    assert len(steps) == 2
    assert steps[1].params["message"] == (
        "PSU on: 5 V, readout 3 A — press Go to continue")
    config.psu_confirm_after_readout = False
    assert len(power_paths.fct_power_steps(config, adapter=False)) == 1


def test_fct_plan_is_idempotent_when_reapplied():
    pytest.importorskip("PySide6")
    from PySide6.QtWidgets import QApplication

    from mtkgui.gui.yamlbuild.fct_build import (
        build_fct_sequence,
        from_project_fct_cases,
        to_project_fct_cases,
    )
    from mtkgui.gui.yamlbuild.fct_sequence_v2_panel import (
        BuildFctSequencePanel)

    _app = QApplication.instance() or QApplication([])
    config = _config(_way("DC_5V_IN", 1, volts=5.0))
    steps = power_paths.fct_power_steps(config, adapter=False)
    sequence = build_fct_sequence("M176", power_steps=steps)
    panel = BuildFctSequencePanel()
    try:
        panel.set_sequence(from_project_fct_cases(
            to_project_fct_cases(sequence)))
        panel.insert_power_steps(steps)
        panel.insert_power_steps(steps)
        node04 = [step for step in panel.sequence().steps
                  if (step.params or {}).get("power_source") == "node04"]
        assert [step.name for step in node04] == \
            ["Power On DUT",
             "MessageGoStop: PSU on: 5 V, readout 3 A — "
             "press Go to continue"]
    finally:
        panel.deleteLater()


def test_psu_setpoints_prefill_from_primary_input_1():
    config = _config(_way("DC_5V_IN", 1, volts=5.0),
                     _way("5V_SDA_PSW", 2, volts=3.3))
    assert power_paths.psu_setpoints(config) == (5.0, 3.0)
    config.power_inputs = [_way("5V_SDA_PSW", 2, volts=0.0)]
    assert power_paths.psu_setpoints(config) == (12.0, 3.0)
