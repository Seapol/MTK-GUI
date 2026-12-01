# -*- coding: utf-8 -*-
"""M176: the power page's generated ICT / FCT rows (pure, no Qt).

The operator declares the main inputs on node 04 (M171-M175); these
helpers turn that declaration into

* ICT GoStop rows - one supply live at a time: apply, measure that net,
  unplug - except the last input, which carries the whole voltage sweep
  and stays energised until the single ``Power Off DUT``;
* FCT power steps - one power-up, then the spine;
* the PSU setpoints prefilled from Primary Input 1.
"""
from __future__ import annotations

__all__ = [
    "PROMPT_TEMPLATE", "PROMPT_TEMPLATE_NO_REFDES", "REMOVE_TEMPLATE",
    "REMOVE_TEMPLATE_NO_REFDES", "fct_power_steps", "ict_plan",
    "input_prompt", "psu_setpoints", "unplug_prompt",
]

PROMPT_TEMPLATE = ("Please apply DC {volts}V on {connector}.{pin} "
                   "and then check voltage {nominal}V")
PROMPT_TEMPLATE_NO_REFDES = ("Please apply DC {volts}V on the {label} ({net}) "
                            "and then check voltage {nominal}V")
REMOVE_TEMPLATE = "Remove the DC supply from {connector}.{pin}, then press Go"
REMOVE_TEMPLATE_NO_REFDES = ("Remove the DC supply from the {label} ({net}), "
                            "then press Go")


def _volts_text(way) -> str:
    """The way's volts, or ``xx`` - never an invented / falsy number."""
    try:
        volts = float(getattr(way, "volts", 0.0) or 0.0)
    except (TypeError, ValueError):
        volts = 0.0
    return f"{volts:g}" if volts > 0 else "xx"


def _refdes(way) -> str:
    connector = str(getattr(way, "connector", "") or "")
    pin = str(getattr(way, "pin", "") or "")
    if not connector:
        return ""
    return f"{connector}.{pin}" if pin else connector


def input_prompt(way) -> str:
    """The operator prompt to apply one input's DC supply."""
    volts = _volts_text(way)
    refdes = _refdes(way)
    if refdes:
        return PROMPT_TEMPLATE.format(volts=volts, nominal=volts,
                                      connector=way.connector,
                                      pin=way.pin)
    return PROMPT_TEMPLATE_NO_REFDES.format(
        volts=volts, nominal=volts,
        label=str(getattr(way, "label", "") or "input"),
        net=str(getattr(way, "net", "") or "the DUT"))


def unplug_prompt(way) -> str:
    """The prompt that removes one input's DC supply (one at a time)."""
    refdes = _refdes(way)
    if refdes:
        return REMOVE_TEMPLATE.format(connector=way.connector, pin=way.pin)
    return REMOVE_TEMPLATE_NO_REFDES.format(
        label=str(getattr(way, "label", "") or "input"),
        net=str(getattr(way, "net", "") or "the DUT"))


def _plan_order(ways: list) -> list:
    """primary_slot -> tier -> net (undeclared slots after the declared)."""
    return sorted(ways, key=lambda way: (
        0 if int(getattr(way, "primary_slot", 0) or 0) else 1,
        int(getattr(way, "primary_slot", 0) or 0),
        int(getattr(way, "tier", -1)),
        str(getattr(way, "net", "") or "")))


def ict_plan(config) -> list[dict]:
    """The interleaved ICT power rows (§3.1).

    Every checked input except the last: apply -> measure that net ->
    unplug.  The last input's supply stays applied for the whole
    ``voltage_all`` sweep.  Unchecked ways produce no rows.
    """
    ways = [way for way in (getattr(config, "power_inputs", None) or [])
            if bool(getattr(way, "ict", True)) and str(way.net or "")]
    ways = _plan_order(ways)
    plan: list[dict] = []
    for index, way in enumerate(ways):
        plan.append({
            "kind": "gostop",
            "net": way.net,
            "name": "MessageGoStop: " + input_prompt(way),
        })
        if index == len(ways) - 1:
            plan.append({"kind": "voltage_all"})
            continue
        plan.append({
            "kind": "voltage",
            "net": way.net,
            "label": "Power Voltage - " + way.net,
        })
        plan.append({
            "kind": "unplug",
            "net": way.net,
            "name": "MessageGoStop: " + unplug_prompt(way),
        })
    return plan


def fct_power_steps(config, *, adapter: bool = True) -> list:
    """The FCT power steps (M176 §3.1): one power-up, then the spine."""
    from mtkgui.gui.yamlbuild.fct_build import (
        CATEGORY_MESSAGE,
        CATEGORY_OPERATION,
        FctStep,
    )

    if adapter:
        steps = []
        for way in (getattr(config, "power_inputs", None) or []):
            if not bool(getattr(way, "fct", False)):
                continue
            prompt = input_prompt(way)
            steps.append(FctStep(
                name="MessageGoStop: " + prompt,
                category=CATEGORY_MESSAGE, type="gostop",
                timeout_s=0.0,
                params={"message": prompt, "power_source": "node04"}))
        return steps
    steps = [FctStep(name="Power On DUT", category=CATEGORY_OPERATION,
                     type="power_on", timeout_s=0.0,
                     params={"op": "Power On DUT",
                             "power_source": "node04"})]
    if bool(getattr(config, "psu_confirm_after_readout", True)):
        volts, amps = psu_setpoints(config)
        message = (f"PSU on: {volts:g} V, readout {amps:g} A — "
                   "press Go to continue")
        steps.append(FctStep(
            name="MessageGoStop: " + message,
            category=CATEGORY_MESSAGE, type="gostop", timeout_s=0.0,
            params={"message": message, "power_source": "node04"}))
    return steps


def psu_setpoints(config) -> tuple[float, float]:
    """PSU voltage / current: Primary Input 1 wins when it has volts."""
    for way in _plan_order(getattr(config, "power_inputs", None) or []):
        if int(getattr(way, "primary_slot", 0) or 0) != 1:
            continue
        try:
            volts = float(getattr(way, "volts", 0.0) or 0.0)
        except (TypeError, ValueError):
            volts = 0.0
        if volts > 0:
            return volts, float(getattr(config, "psu_current_limit", 3.0)
                                or 0.0)
        break
    return (float(getattr(config, "psu_voltage", 12.0) or 0.0),
            float(getattr(config, "psu_current_limit", 3.0) or 0.0))
