# -*- coding: utf-8 -*-
"""Three-section station equipment model (audit ID 19).

The flat Equipment config dict is a UI compatibility shape.  This module
adds the station-level view:

    instruments -> fixture -> DUT

and a three-state marker on every entry:

    configured  - values / connection / table present
    deferred    - explicitly deferred during first-run setup
    absent      - no configuration at all

``peripherals`` is kept as a fourth, non-hardware section so the Host PC
console / network groups remain visible in the same order.
"""
from __future__ import annotations

SECTION_ORDER = ("instruments", "fixture", "dut", "peripherals")

_INSTRUMENTS = {"daq973a", "u2355a", "psu", "m908a_1", "m908a_2",
                "m907a", "u2355a_detail", "daq973a_detail", "psu_detail"}
_FIXTURE = {"fixture", "control_board", "cell_press", "cell_led",
            "probe_card", "ate_fixture"}
_DUT = {"dut", "dut_board", "dut_os", "dut_power"}
_PERIPHERALS = {"host_pc", "router", "display", "camera", "speaker",
                "microphone", "headset", "sd_card", "usb_drive",
                "t1_converter"}

STATE_CONFIGURED = "configured"
STATE_DEFERRED = "deferred"
STATE_ABSENT = "absent"


def section_of(key: str) -> str:
    """Map one flat equipment key to its station section."""
    key = str(key or "")
    if key in _INSTRUMENTS:
        return "instruments"
    if key in _FIXTURE:
        return "fixture"
    if key in _DUT or key.startswith("dut_"):
        return "dut"
    return "peripherals"


def setup_state(entry: dict) -> str:
    """configured / deferred / absent for one equipment entry."""
    entry = entry or {}
    explicit = str(entry.get("setup_state") or "").strip().lower()
    if explicit in (STATE_CONFIGURED, STATE_DEFERRED, STATE_ABSENT):
        return explicit
    if entry.get("deferred"):
        return STATE_DEFERRED
    for name in ("fields", "params", "connection", "table", "groups",
                 "identified"):
        value = entry.get(name)
        if value:
            return STATE_CONFIGURED
    return STATE_ABSENT


def normalize(equipment: dict) -> dict:
    """Return a copy with ``setup_state`` on every top-level entry."""
    out = {}
    for key, entry in (equipment or {}).items():
        if not isinstance(entry, dict):
            out[key] = entry
            continue
        copy = dict(entry)
        copy["setup_state"] = setup_state(copy)
        out[key] = copy
    return out


def summarize(equipment: dict) -> dict:
    """Station sections with key lists and state counts."""
    summary = {name: [] for name in SECTION_ORDER}
    for key, entry in (equipment or {}).items():
        summary[section_of(key)].append(key)
        if isinstance(entry, dict):
            entry["setup_state"] = setup_state(entry)
    out = {}
    for name, keys in summary.items():
        counts = {STATE_CONFIGURED: 0, STATE_DEFERRED: 0, STATE_ABSENT: 0}
        for key in keys:
            counts[setup_state((equipment or {}).get(key) or {})] += 1
        out[name] = {"keys": keys, "states": counts}
    out["dut_top_level"] = True
    return out
