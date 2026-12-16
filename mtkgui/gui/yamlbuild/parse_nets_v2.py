# -*- coding: utf-8 -*-
"""Node 02 Parse nets — headless model (Qt-free).

The node owns exactly two ICT decisions:

* the net class: **Power / SE Clock / GND / Other**;
* the nominal value (editable, advisory — never a gate).

Limits, impedance expectations and test-method thresholds belong to node
05.  ``POWER IN`` and ``Test Point`` are declarations consumed by node
04; the node never silently writes a value into YAML from a weak guess.

Route A (SPF + NET + BoM) builds the full picture.  Route B (traditional
ICT Excel) and Route C (MTK-authored ICT sheet) are read-only previews:
they have no Other table and no Parse / Auto-sort actions.
"""
from __future__ import annotations

import re
from dataclasses import dataclass, field

from mtkgui.ict.netparse import ParseNetsResult
from mtkgui.ict.netparse.confidence import clock_freq_hz
from mtkgui.ict.netparse.model import (CATEGORY_GND, CATEGORY_OTHER,
                                       CATEGORY_POWER,
                                       CATEGORY_SE_CLOCK, NET_TYPE_DIFF_PAIR,
                                       NET_TYPE_GND_REF, NET_TYPE_POWER,
                                       NET_TYPE_SIGNAL)
from mtkgui.ict.netparse.route_b import RouteBResult
from mtkgui.ict.netparse.route_c import RouteCResult

NA = "NA"

V2_CATEGORIES = (CATEGORY_POWER, CATEGORY_SE_CLOCK, CATEGORY_GND,
                 CATEGORY_OTHER)

#: Power table (left top)
POWER_COLUMNS = ("Net Name", "Tree Position", "Test Point", "Nominal",
                 "Evidence", "POWER IN")
#: Clock & GND table (left bottom)
CLOCK_GND_COLUMNS = ("Net Name", "Class", "Test Point", "Nominal",
                     "Evidence")
#: Other table (right)
OTHER_COLUMNS = ("Net Name", "Category", "Evidence")
#: kept for older callers/tests: the widest schema
V2_COLUMNS = POWER_COLUMNS

#: the operator's declaration uses a free list; the legacy slots remain
#: readable for old YAML but are never written by this node.
PRIMARY_INPUT_CHOICES = (("n/a", 0), ("Primary Input 1", 1),
                         ("Primary Input 2", 2), ("Primary Input 3", 3))
PRIMARY_INPUT_LABELS = {0: "n/a", 1: "Primary Input 1",
                        2: "Primary Input 2", 3: "Primary Input 3"}

ROUTE_A = "files"
ROUTE_B = "excel"
ROUTE_C = "mtk_sheet"

#: test point selectors may only choose these prefixes
TEST_POINT_PREFIXES = ("TP", "CP")
#: POWER IN may choose connectors / jumpers / test points / CP
POWER_IN_PREFIXES = ("J", "JP", "SJ", "P", "TP", "CP")
#: the grey fallbacks shown when a net has no legal point
GREY_FALLBACK_PREFIXES = ("R", "C", "L", "U", "D", "Q", "Y")


@dataclass
class V2NetRow:
    """One collapsed net row."""

    name: str
    category: str          # Power / SE Clock / GND / Other
    sub_type: str = ""
    test_point: str = NA
    nominal: str = NA
    confidence: str = NA
    route: str = ROUTE_A
    members: list[str] = field(default_factory=list)
    #: legacy declaration slot (read-only compatibility)
    primary_input: int = 0
    #: operator declaration: ``NA``, one pin, or "J60.1, J60.2"
    power_in: str = NA
    #: every legal pin for this net's POWER IN dropdown
    power_in_pins: list[str] = field(default_factory=list)
    #: every legal test point for this net
    test_point_pins: list[str] = field(default_factory=list)
    #: P1 / P2 ... from the parser's power-tree rank (Route A only)
    tree_position: str = ""
    #: NAME / BOM / PDF / MTK sheet
    evidence: str = ""
    #: AUTO / WEAK / REVIEW / NOM?
    status: str = "AUTO"
    #: advisory warnings (never blocks Lock & Next)
    warnings: list[str] = field(default_factory=list)

    def warning_text(self) -> str:
        return " • ".join(self.warnings)

    @property
    def warning_count(self) -> int:
        return len(self.warnings)


@dataclass
class V2ParseState:
    rows: list[V2NetRow] = field(default_factory=list)
    route: str = ROUTE_A
    gate_ok: bool = True
    gate_error: str = ""
    skipped: list[tuple[str, str]] = field(default_factory=list)

    def count(self, category: str) -> int:
        return sum(1 for r in self.rows if r.category == category)

    def warning_rows(self) -> int:
        """Bottom summary counts NET ROWS, never individual issues."""
        return sum(1 for r in self.rows if r.warnings)

    def summary(self) -> str:
        return (f"Power {self.count(CATEGORY_POWER)} · "
                f"SE Clock {self.count(CATEGORY_SE_CLOCK)} · "
                f"GND {self.count(CATEGORY_GND)} · "
                f"Other {self.count(CATEGORY_OTHER)} · "
                f"WARNINGS {self.warning_rows()} · "
                f"skipped {len(self.skipped)}")


def _prefix(token: str) -> str:
    match = re.match(r"^([A-Za-z]+)", str(token or "").strip())
    return match.group(1).upper() if match else ""


def _is_test_point(token: str) -> bool:
    prefix = _prefix(token)
    return any(prefix.startswith(p) for p in TEST_POINT_PREFIXES)


def _is_power_in(token: str) -> bool:
    prefix = _prefix(token)
    return any(prefix.startswith(p) for p in POWER_IN_PREFIXES)


def _members_of(rec) -> list[str]:
    members: list[str] = []
    seen: set[str] = set()
    for token in getattr(rec, "members", None) or []:
        text = str(token)
        if text and text not in seen:
            seen.add(text)
            members.append(text)
    return members


def _best_test_point(members: list[str]) -> tuple[str, list[str]]:
    legal = [m for m in members if _is_test_point(m)]
    if not legal:
        return NA, []
    # TP beats CP, then netlist order
    legal.sort(key=lambda m: (0 if _prefix(m).startswith("TP") else 1,
                              members.index(m)))
    return legal[0], legal


def _power_in_pins(members: list[str]) -> list[str]:
    return [m for m in members if _is_power_in(m)]


def _suggest_power_in(members: list[str]) -> str:
    pins = _power_in_pins(members)
    if not pins:
        return NA
    # connector / jumper first, then test point
    pins.sort(key=lambda m: (
        0 if _prefix(m).startswith(("J", "P")) else 1,
        0 if _prefix(m).startswith(("J", "JP", "SJ", "P")) else 1,
        members.index(m)))
    return pins[0]


def _format_voltage(value) -> str:
    text = str(value or "").strip()
    if not text or text in (NA, "—"):
        return NA
    match = re.search(r"(\d+(?:\.\d+)?)", text)
    if not match:
        return NA
    return f"{float(match.group(1)):.3f} V"


def _format_freq(value) -> str:
    text = str(value or "").strip()
    if not text or text in (NA, "—"):
        return NA
    match = re.search(r"(\d+(?:\.\d+)?)", text)
    if not match:
        return NA
    return f"{float(match.group(1)):.3f} kHz"


def _evidence(rec) -> str:
    provenance = str(getattr(rec, "provenance", "") or "").lower()
    if "bom" in provenance:
        return "BOM"
    if "spf" in provenance or "pdf" in provenance:
        return "PDF"
    if "sheet" in provenance:
        return "MTK sheet"
    return "NAME"


def _status(rec, nominal: str, has_point: bool, has_power_in: bool,
            power: bool) -> tuple[str, list[str]]:
    warnings: list[str] = []
    confidence = str(getattr(rec, "confidence", "") or "").lower()
    if not has_point:
        warnings.append("no test point (TP / CP)")
    if power and not has_power_in:
        warnings.append("no POWER IN (connector / jumper / TP / CP)")
    if power and nominal == NA:
        warnings.append("nominal missing")
    if confidence == "low":
        warnings.append("WEAK evidence")
    if confidence == "medium":
        warnings.append("REVIEW evidence")
    if warnings:
        return ("WEAK" if "WEAK evidence" in warnings else "REVIEW",
                warnings)
    if nominal == NA:
        return "NOM?", ["nominal missing"]
    return "AUTO", []


def collapse_route_a(result: ParseNetsResult) -> V2ParseState:
    """Route A: SPF + NET + BoM -> Power / SE Clock / GND / Other."""
    state = V2ParseState(route=ROUTE_A, gate_ok=True)
    for rec in result.power:
        members = _members_of(rec)
        point, point_pins = _best_test_point(members)
        pins = _power_in_pins(members)
        pin = _suggest_power_in(members)
        nominal = _format_voltage(rec.nominal)
        rank = (rec.priority or {}).get("rank") if rec.priority else None
        status, warnings = _status(rec, nominal, point != NA, pin != NA,
                                   power=True)
        state.rows.append(V2NetRow(
            name=rec.name, category=CATEGORY_POWER, sub_type=NET_TYPE_POWER,
            test_point=point, nominal=nominal,
            confidence=rec.confidence or NA, members=members,
            power_in=pin, power_in_pins=pins, test_point_pins=point_pins,
            tree_position=f"P{int(rank)}" if rank is not None else "",
            evidence=_evidence(rec), status=status, warnings=warnings))
    for rec in result.clock:
        members = _members_of(rec)
        point, point_pins = _best_test_point(members)
        nominal = _format_freq(rec.nominal)
        if nominal == NA:
            # M213: the net name carries the frequency (CLK_40M,
            # R_OSC_CLK_12P288M); node 04 needs it to decide whether the
            # rack can measure the clock at all
            hz = clock_freq_hz(rec.name)
            if hz:
                nominal = _format_freq(hz / 1000.0)
        status, warnings = _status(rec, nominal, point != NA, True,
                                   power=False)
        state.rows.append(V2NetRow(
            name=rec.name, category=CATEGORY_SE_CLOCK,
            sub_type="clock_single", test_point=point, nominal=nominal,
            confidence=rec.confidence or NA, members=members,
            test_point_pins=point_pins, evidence=_evidence(rec),
            status=status, warnings=warnings))
    for rec in result.gnd:
        members = _members_of(rec)
        point, point_pins = _best_test_point(members)
        status, warnings = _status(rec, NA, point != NA, True, power=False)
        state.rows.append(V2NetRow(
            name=rec.name, category=CATEGORY_GND,
            sub_type=NET_TYPE_GND_REF, test_point=point,
            confidence=rec.confidence or NA, members=members,
            test_point_pins=point_pins, evidence=_evidence(rec),
            status=status, warnings=warnings))
    for rec in (*result.control_io, *result.others,
                *result.filtered_records):
        status = ("WEAK" if str(getattr(rec, "confidence", "")).lower()
                  == "low" else "AUTO")
        state.rows.append(V2NetRow(
            name=rec.name, category=CATEGORY_OTHER,
            sub_type=_other_sub_type(rec), confidence=rec.confidence or NA,
            members=_members_of(rec), evidence=_evidence(rec),
            status=status))
    return state


def collapse_route_b(result: RouteBResult) -> V2ParseState:
    """Route B: traditional ICT Excel (read-only)."""
    state = V2ParseState(route=ROUTE_B, gate_ok=result.gate_ok,
                         gate_error=result.gate_error,
                         skipped=list(result.skipped))
    for net in result.nets:
        members = list(getattr(net, "members", None) or [])
        point, point_pins = _best_test_point(members)
        if point == NA and getattr(net, "test_point", ""):
            candidate = str(net.test_point)
            # a point Route B had to invent carries the part pin
            # (Y2.1) and is accepted only because its note says so
            added = "test point added" in getattr(net, "note", "")
            if _is_test_point(candidate) or added:
                point, point_pins = candidate, [candidate]
        if net.category == CATEGORY_POWER:
            nominal = _format_voltage(net.nominal)
            status, warnings = "AUTO", []
            has_point = point != NA
            if not has_point:
                warnings.append("no test point (TP / CP)")
                status = "REVIEW"
            if nominal == NA:
                warnings.append("nominal missing")
                status = "REVIEW"
            pins = _power_in_pins(members)
            state.rows.append(V2NetRow(
                name=net.name, category=CATEGORY_POWER,
                sub_type=net.block, test_point=point, nominal=nominal,
                confidence=NA, route=ROUTE_B, members=members,
                power_in=_suggest_power_in(members), power_in_pins=pins,
                test_point_pins=point_pins, evidence="Excel",
                status=status, warnings=warnings))
        elif net.category == CATEGORY_SE_CLOCK:
            nominal = _format_freq(net.nominal)
            warnings = [] if point != NA else ["no test point (TP / CP)"]
            if getattr(net, "note", ""):
                warnings.append(net.note)
            state.rows.append(V2NetRow(
                name=net.name, category=CATEGORY_SE_CLOCK,
                sub_type=net.block, test_point=point, nominal=nominal,
                confidence=NA, route=ROUTE_B, members=members,
                test_point_pins=point_pins, evidence="Excel",
                status="REVIEW" if warnings else "AUTO", warnings=warnings))
        elif net.category == CATEGORY_OTHER:
            # a clock the rack cannot measure (above the counter range);
            # shown on the Other tab, never tested
            warnings = [net.note] if getattr(net, "note", "") else []
            state.rows.append(V2NetRow(
                name=net.name, category=CATEGORY_OTHER,
                sub_type=net.block, test_point=net.test_point or NA,
                nominal=_format_freq(net.nominal) if net.block == "frequency"
                else NA,
                confidence=NA, route=ROUTE_B, members=members,
                evidence="Excel", status="REVIEW", warnings=warnings))
        elif net.category == CATEGORY_GND:
            warnings = [] if point != NA else ["no test point (TP / CP)"]
            state.rows.append(V2NetRow(
                name=net.name, category=CATEGORY_GND, sub_type=net.block,
                test_point=point, confidence=NA, route=ROUTE_B,
                members=members, test_point_pins=point_pins,
                evidence="Excel", status="REVIEW" if warnings else "AUTO",
                warnings=warnings))
    return state


def collapse_route_c(result: RouteCResult) -> V2ParseState:
    """Route C: MTK-authored ICT sheet (read-only audit)."""
    state = V2ParseState(route=ROUTE_C, gate_ok=result.gate_ok,
                         gate_error=result.gate_error,
                         skipped=list(result.skipped))
    for net in result.power:
        point = str(net.test_point or "")
        point = point if _is_test_point(point) else NA
        warnings = [] if point != NA else ["no test point (TP / CP)"]
        state.rows.append(V2NetRow(
            name=net.name, category=CATEGORY_POWER, sub_type="MTK sheet",
            test_point=point, nominal=_format_voltage(net.nominal_v),
            confidence=NA, route=ROUTE_C, test_point_pins=[point]
            if point != NA else [], evidence="MTK sheet",
            status="REVIEW" if warnings else "AUTO", warnings=warnings))
    for net in result.clock:
        point = str(net.test_point or "")
        point = point if _is_test_point(point) else NA
        warnings = [] if point != NA else ["no test point (TP / CP)"]
        state.rows.append(V2NetRow(
            name=net.name, category=CATEGORY_SE_CLOCK,
            sub_type="MTK sheet", test_point=point,
            nominal=_format_freq(net.nominal_khz),
            confidence=NA, route=ROUTE_C, test_point_pins=[point]
            if point != NA else [], evidence="MTK sheet",
            status="REVIEW" if warnings else "AUTO", warnings=warnings))
    for net in result.gnd:
        points = [p for p in str(net.test_points or "").split()
                  if _is_test_point(p)]
        point = points[0] if points else NA
        warnings = [] if point != NA else ["no test point (TP / CP)"]
        state.rows.append(V2NetRow(
            name=net.name, category=CATEGORY_GND, sub_type="MTK sheet",
            test_point=point, confidence=NA, route=ROUTE_C,
            test_point_pins=points, evidence="MTK sheet",
            status="REVIEW" if warnings else "AUTO", warnings=warnings))
    return state


def auto_sort_power(state: V2ParseState) -> bool:
    """Sort the POWER block by the parser's tree rank (Route A only).

    The other classes keep their positions; only the power block moves.
    Returns ``True`` when the route allowed the sort.
    """
    if state.route != ROUTE_A:
        return False
    power = [r for r in state.rows if r.category == CATEGORY_POWER]
    if not power:
        return True
    ordered = sorted(
        power,
        key=lambda r: (int(r.tree_position[1:])
                       if r.tree_position[1:].isdigit() else 10**9,
                       state.rows.index(r)))
    positions = [i for i, r in enumerate(state.rows)
                 if r.category == CATEGORY_POWER]
    for index, row in zip(positions, ordered):
        state.rows[index] = row
    return True


def parse_state_from_parsed_nets(parsed: dict | None) -> V2ParseState:
    """Rebuild the panel state from the model's persisted ``parsed_nets``.

    M254b: this is the inverse of the shell's ``_parsed_nets_dict``.  It
    exists because node 02 is rebuilt from scratch every time its dialog
    opens: without it a loaded project showed three empty tables and the
    shell then wrote the empty state back over ``parsed_nets``.

    The persisted dict only carries what nodes 04/05 consume, so every
    field it does not name falls back to the ``V2NetRow`` defaults.  An
    unknown or absent key must never raise - old YAML files stay loadable.
    """
    data = dict(parsed or {})
    state = V2ParseState(
        route=str(data.get("route") or ROUTE_A),
        gate_ok=bool(data.get("gate_ok", True)),
        gate_error=str(data.get("gate_error") or ""))
    details = data.get("net_details") or {}
    if not isinstance(details, dict):
        details = {}
    primary_by_name: dict[str, int] = {}
    for slot, name in (data.get("primary_inputs") or {}).items():
        try:
            primary_by_name[str(name)] = int(slot)
        except (TypeError, ValueError):
            continue

    def _text(*values) -> str:
        for value in values:
            text = str(value or "").strip()
            if text and text != NA:
                return text
        return NA

    def _seeded(entries) -> dict:
        found: dict[str, dict] = {}
        for entry in entries or []:
            if isinstance(entry, dict) and entry.get("net"):
                found[str(entry["net"])] = entry
        return found

    power = _seeded(data.get("power"))
    clock = _seeded(data.get("clock"))
    for names, category, seed in (
            (data.get("power_nets"), CATEGORY_POWER, power),
            (data.get("clock_nets"), CATEGORY_SE_CLOCK, clock),
            (data.get("gnd_nets"), CATEGORY_GND, {}),
            (data.get("other_nets"), CATEGORY_OTHER, {})):
        for raw in names or []:
            name = str(raw or "").strip()
            if not name:
                continue
            detail = details.get(name) or {}
            if not isinstance(detail, dict):
                detail = {}
            entry = seed.get(name) or {}
            try:
                slot = primary_by_name.get(
                    name, int(detail.get("primary_input") or 0))
            except (TypeError, ValueError):
                slot = 0
            warnings = detail.get("warnings") or []
            state.rows.append(V2NetRow(
                name=name,
                category=category,
                test_point=_text(entry.get("test_point"),
                                 detail.get("test_point")),
                nominal=_text(entry.get("nominal"), detail.get("nominal")),
                route=state.route,
                primary_input=slot,
                power_in=_text(entry.get("power_in"),
                               detail.get("power_in")),
                evidence=str(detail.get("evidence") or ""),
                status=str(detail.get("status") or "AUTO"),
                warnings=[str(w) for w in warnings
                          if str(w or "").strip()]))
    return state


def _other_sub_type(rec) -> str:
    if rec.net_type == NET_TYPE_DIFF_PAIR:
        return NET_TYPE_DIFF_PAIR
    if rec.net_type == NET_TYPE_SIGNAL:
        return rec.sub_class or "signal"
    return rec.net_type or "signal"

def _ohms_value(text) -> float:
    match = re.search(r"(\d+(?:\.\d+)?)", str(text or ""))
    if not match:
        return 0.0
    value = float(match.group(1))
    return value if value > 0 else 0.0
