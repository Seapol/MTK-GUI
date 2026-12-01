# -*- coding: utf-8 -*-
"""ICT Test Work Flow Sequence builder (block 04, user direction).

Clicking the "Build ICT Test Work Flow Sequence" card opens this
dialog: it seeds the ICT sequence from the parse result (R-GND ->
power rails (voltage) -> clock, one test per row) and then edits the
WHOLE sequence with the shared step editor - test items plus the
standard operations, the flash operations and Delay steps.  This dialog
is the single sequence edit source (the Test Work Flow page shows the
same sequence read-only as "ICT Test Results").
"""

from __future__ import annotations

import re

from PySide6.QtWidgets import (QLabel, QDialogButtonBox, QPushButton,
                               QWidget)

from ...engine.steps import METHOD_R_GND
from ...ict.netparse.confidence import LOW, has_strong_power_token
from ..steps_editor import StepsEditorDialog

#: Test Method -> unit (mirrors the Test Work Flow step edit dialog)
METHOD_UNITS = {
    METHOD_R_GND: "Ω",
    "Power Voltage": "V",
    "Clock Hz": "Hz",
    "test": "—",
}

#: Test Method -> the parse-result category of the offered nets
METHOD_NET_CATEGORY = {
    METHOD_R_GND: "Power",
    "Power Voltage": "Power",
    "Clock Hz": "Clock",
    "test": "GPIO",
}


def daq_ai_rail_count(channel_allocation) -> int:
    """Number of power rails assigned to DAQ AI channels (U2355A AI).

    The power-rails capture scope is every net already allocated to a
    DAQ AI channel in Channel Allocation.
    """
    return sum(
        1 for row in (channel_allocation or {}).get("power") or []
        if "U2355A AI" in str(row.get("power_rails") or ""))

#: canonical ICT standard-operation skeleton around the generated
#: tests (R-GND runs BEFORE power-on: a short under power risks
#: damaging the board).  The Build ICT dialog is the single sequence
#: EDIT source; this skeleton is the canonical SEED reused by the
#: Load-current-yaml flow and the ICT demo build script so they emit
#: the same sequence the dialog would.
ICT_OPS_BEFORE_TEST = ("Init Instruments", "Fixture Ready")
ICT_OPS_MID = ("Power On DUT",)
ICT_OPS_AFTER_TEST = ("Power Off DUT", "Reset Instruments")
#: v2-9b: the rails capture is an op pair wrapping the power step
RAILS_START_OP = "DAQ AI Start"
RAILS_END_OP = "DAQ AI End"


def standard_ict_sequence(tests: list, rail_count: int = 0,
                          plan: list | None = None) -> list[tuple]:
    """The canonical ICT sequence: the standard-operation skeleton
    around the test rows, with the derived DAQ AI power-rails capture
    (Start / End op pair) wrapping Power On DUT, right BEFORE the
    voltage / clock tests (user direction 2026-10-14).

    Any operation row already present in ``tests`` is kept (its saved
    parameters win); the rails capture is derived from ``rail_count``
    (the number of U2355A AI power rails allocated in Channel
    Allocation).

    M176: with a ``plan`` (an interleaved GoStop / voltage row list) the
    mid block follows it row for row - one supply applied at a time,
    every non-last input measured alone and unplugged, the last input
    carrying every Power Voltage row.  No plan keeps the historical
    sequence byte-identical.  M179 no longer builds plans; the v2
    generator owns the prompt rows.
    """
    from mtkgui.engine.steps import op_step

    rows = list(tests or [])
    by_name = {s[1]: s for s in rows
               if s and s[0] == "op" and len(s) > 1}

    def op(name: str):
        return by_name.get(name) or op_step(name)

    # R-GND rows run BEFORE power-on; legacy rows still say "Impedance"
    r_gnd = [t for t in rows
             if "R-GND" in str(t[1]) or "Impedance" in str(t[1])]
    rest = [t for t in rows
            if "R-GND" not in str(t[1]) and "Impedance" not in str(t[1])]
    if plan:
        power_rows = [t for t in rest
                      if "Power Voltage - " in str(t[1])]
        remaining = [t for t in rest
                     if "Power Voltage - " not in str(t[1])]
        mid: list[tuple] = []
        if rail_count:
            mid.append(op(RAILS_START_OP))
        emitted: set[int] = set()
        for entry in plan:
            kind = str(entry.get("kind") or "")
            if kind in ("gostop", "unplug"):
                mid.append(("test", str(entry.get("name") or ""),
                            "—", "—", "—", "—"))
            elif kind == "voltage":
                label = str(entry.get("label") or
                            "Power Voltage - " + str(entry.get("net") or ""))
                for index, row in enumerate(power_rows):
                    if str(row[1]) == label and index not in emitted:
                        emitted.add(index)
                        mid.append(row)
                        break
            elif kind == "voltage_all":
                # the sweep re-measures every power net under the last
                # supply (a net measured alone may legitimately appear
                # twice across the block - that is the point)
                mid.extend(power_rows)
        if rail_count:
            mid.append(op(RAILS_END_OP))
        return ([op(n) for n in ICT_OPS_BEFORE_TEST] + r_gnd + mid
                + remaining + [op(n) for n in ICT_OPS_AFTER_TEST])
    mid = [op(n) for n in ICT_OPS_MID]
    if rail_count:
        mid.insert(0, op(RAILS_START_OP))
        mid.append(op(RAILS_END_OP))
    return ([op(n) for n in ICT_OPS_BEFORE_TEST] + r_gnd + mid + rest
            + [op(n) for n in ICT_OPS_AFTER_TEST])

#: the canonical generation order (user direction): R-GND ->
#: power voltage -> clock
METHOD_ORDER = (METHOD_R_GND, "Power Voltage", "Clock Hz")

#: default Auto tolerances (user direction): power rails +/- 5 %,
#: clock +/- 50 ppm (= 0.005 %)
POWER_TOL = 0.05
CLOCK_TOL_PPM = 50.0
#: counter gate time (s) - the measurable resolution is 1 / gate Hz, so
#: a 1 s gate reports whole Hz (M99: the sub-Hz digits were fabricated)
CLOCK_GATE_S = 1.0
#: R-GND min limit default (user direction 2026-10-25): 30 ohm - a
#: low-impedance rail-to-ground short would draw excessive current and
#: heat up the board, so the measured impedance must stay ABOVE it
R_GND_MIN_OHM = 30.0

_V_RE = re.compile(r"(\d+)V(\d+)")            # 3V3 / 1V8 / 1V05
#: plain form: "V" NOT followed by a digit.  A "\b" boundary rejected
#: "12V_DECT_1" ("_" is a word char) and parsed it as no nominal -> the
#: rail showed 0.000 V in the report; the lookahead accepts it while
#: still rejecting the 3V3-style names (handled by _V_RE above).
_V_PLAIN_RE = re.compile(r"(\d+)V(?![0-9])")  # 24V / 5V / 12V_DECT_1


def expected_voltage(net: str) -> float | None:
    """Parse the nominal voltage from a power-net name
    (P3V3_LDO -> 3.3, MCU_1V8 -> 1.8, VIN_24V -> 24.0)."""
    m = _V_RE.search(net or "")
    if m:
        return float(f"{m.group(1)}.{m.group(2)}")
    m = _V_PLAIN_RE.search(net or "")
    if m:
        return float(m.group(1))
    return None


def expected_hz(net: str) -> float | None:
    """Parse the nominal frequency from a clock-net name
    (CLK_24M -> 24 MHz, OSC_125M -> 125 MHz, CLK_32K -> 32 kHz)."""
    for suffix, mult in (("G", 1e9), ("M", 1e6), ("K", 1e3)):
        m = re.search(rf"(\d+(?:\.\d+)?)\s*{suffix}", net or "",
                      re.IGNORECASE)
        if m:
            return float(m.group(1)) * mult
    return None


def _fmt_power(value: float) -> str:
    """Power limits / expected: 0.001 V precision (user direction)."""
    return f"{value:.3f}"


def _fmt_clock(value: float) -> str:
    """Clock limits / expected at the counter's gate resolution.

    A 1 s gate resolves 1 Hz, so the cells carry integers; a
    sub-second gate falls back to one decimal place."""
    resolution = 1.0 / CLOCK_GATE_S
    if resolution >= 1.0:
        return f"{round(value):d}"
    return f"{value:.1f}"


def generate_sequence(testable: dict,
                      allocation: dict | None = None) -> list[tuple]:
    """The automatic sequence rows (module level so the Load-current-
    yaml flow reuses it without instantiating the dialog): per power
    net one R-GND and one Power Voltage test, per clock net one Clock
    Hz test - R-GND -> power rails (voltage) -> clock.

    The Expected / Min / Max cells stay unset ("—"); combine with
    :func:`auto_fill_limits` for the fully derived rows."""
    testable = testable or {}
    rows: list[tuple] = []
    for method in METHOD_ORDER:
        category = METHOD_NET_CATEGORY[method]
        for net in sorted(n for n, info in testable.items()
                          if (info or {}).get("category")
                          == category):
            info = testable.get(net) or {}
            # M99: a low-confidence "rail" without any strong power
            # token is not evidence enough for numeric ICT rows
            if (category == "Power"
                    and str(info.get("confidence") or "") == LOW
                    and not has_strong_power_token(net)):
                continue
            label = {METHOD_R_GND: f"R-GND - {net}",
                     "Power Voltage": f"Power Voltage - {net}",
                     "Clock Hz": f"Clock Hz - {net}"}.get(
                method, f"{method} - {net}")
            rows.append(("test", label,
                         METHOD_UNITS[method], "—", "—", "—"))
    return rows


def _stored_number(value) -> float | None:
    """M8: a stored ``nominal_v`` / ``nominal_khz`` as a positive float."""
    try:
        number = float(str(value).strip())
    except (TypeError, ValueError):
        return None
    return number if number > 0 else None


def auto_fill_limits(rows: list[tuple],
                     testable: dict | None = None) -> list[tuple]:
    """Fill Expected / Min / Max from the parsed nominal values (the
    Auto semantics, table-free): Min = Expected * (1 - tolerance),
    Max = Expected * (1 + tolerance); power voltage +/- 5 % (0.001 V
    precision), clock +/- 50 ppm at the counter gate resolution.

    The nominal comes from the ``imported.testable_nets`` entry when the
    parse knows one (``nominal_v`` / ``nominal_khz`` - M8), else it is
    parsed from the net name (P3V3 -> 3.3 V, CLK_24M -> 24 MHz).  Rows
    with no known nominal stay untouched (user-editable limits).
    """
    testable = testable or {}
    out: list[tuple] = []
    for step in rows:
        kind, name, unit, _expected, _lo, _hi = step[:6]
        method = (name.split(" - ")[0] if " - " in name else name)
        net = name.split(" - ", 1)[1] if " - " in name else ""
        info = testable.get(net) or {}
        nominal = tol = fmt = None
        if method == "Power Voltage":
            nominal = (_stored_number(info.get("nominal_v"))
                       or expected_voltage(net))
            tol, fmt = POWER_TOL, _fmt_power
        elif method == "Clock Hz":
            khz = _stored_number(info.get("nominal_khz"))
            nominal = (khz * 1000.0 if khz is not None
                       else expected_hz(net))
            tol, fmt = CLOCK_TOL_PPM * 1e-6, _fmt_clock
        if nominal is None or tol is None:
            out.append(step)
            continue
        out.append((kind, name, unit, fmt(nominal),
                    fmt(nominal * (1 - tol)),
                    fmt(nominal * (1 + tol)), *step[6:]))
    return out


def _filled(text) -> str:
    """A limit cell value that carries real content (not a dash
    placeholder)."""
    value = str(text).strip()
    return "" if value in ("", "—", "--") else value


def production_missing_limits_note(batch: str, steps) -> str | None:
    """v2-9c: the Production-batch note shown on 04/05.

    A Production run must ship, so a measurement row with no Expected /
    Min / Max (which would report TBD and make the board Pending) is
    called out.  Engineering / proto batches may run without limits on
    purpose, so no note is shown for them."""
    if "Production" not in (batch or ""):
        return None
    for step in steps or ():
        if not step or step[0] != "test":
            continue
        if any(not _filled(value) for value in step[3:6]):
            return ("Production batch with missing limits - every run "
                    "will be Pending and cannot ship")
    return None


_SKELETON_OP_NAMES = frozenset(
    ICT_OPS_BEFORE_TEST + ICT_OPS_MID + ICT_OPS_AFTER_TEST
    + (RAILS_START_OP, RAILS_END_OP))
#: generated operations that must appear exactly once.
_DEDUP_OP_NAMES = _SKELETON_OP_NAMES


def _drop_repeated_skeleton_ops(rows: list[tuple]) -> list[tuple]:
    """One row per generated operation: a rebuild that passes the saved
    skeleton ops through ``standard_ict_sequence`` keeps their saved
    parameters (``by_name``) but the same rows also land in the "rest"
    block - keep the first occurrence only."""
    seen: set[str] = set()
    out: list[tuple] = []
    for step in rows:
        if step and step[0] == "op" and step[1] in _DEDUP_OP_NAMES:
            if step[1] in seen:
                continue
            seen.add(step[1])
        out.append(step)
    return out


def merge_saved_limits(rows: list[tuple],
                       previous_steps: list[tuple]) -> list[tuple]:
    """Keep previously filled Expected / Min / Max cells across a
    sequence regeneration (user direction 2026-10-14): Auto re-derives
    what it can, any manually edited value wins.  Rows are matched by
    test name; empty / dash cells fall back to the fresh derivation.
    Operation rows pass through unchanged (their saved parameters are
    merged by :func:`merge_saved_ops`)."""
    old = {s[1]: s for s in previous_steps
           if s[0] != "op" and len(s) >= 6}
    merged: list[tuple] = []
    for step in rows:
        kind, name, unit, exp, lo, hi = step[:6]
        if kind == "op":
            merged.append(step)
            continue
        prev = old.get(name)
        if prev is not None:
            exp = _filled(prev[3]) or exp
            lo = _filled(prev[4]) or lo
            hi = _filled(prev[5]) or hi
        merged.append((kind, name, unit, exp, lo, hi, *step[6:]))
    return merged


def merge_saved_ops(rows: list[tuple],
                    previous_steps: list[tuple]) -> list[tuple]:
    """Keep the saved operation rows (with their parameters) across a
    rebuild: a generated default operation is replaced in place by the
    saved row of the same name (the operator's channels / pattern win),
    and any saved operation the seed does not know (flash / Delay /
    custom) is appended."""
    saved: dict[str, tuple] = {}
    for step in previous_steps or []:
        if step and step[0] == "op" and len(step) > 1:
            saved.setdefault(step[1], step)
    seen: set[str] = set()
    out: list[tuple] = []
    for step in rows:
        if step and step[0] == "op":
            name = step[1]
            if name in saved and name not in seen:
                out.append(saved[name])
                seen.add(name)
                continue
            seen.add(name)
        out.append(step)
    for name, step in saved.items():
        if name not in seen:
            out.append(step)
            seen.add(name)
    return out


def _allocation_by_net(allocation: dict | None) -> dict:
    """Flatten the 03 Channel Allocation rows into {net: row} (M19)."""
    by_net: dict = {}
    for kind in ("power", "clock", "gpio"):
        for row in (allocation or {}).get(kind) or []:
            if isinstance(row, dict) and row.get("net"):
                by_net.setdefault(row["net"], row)
    return by_net


def apply_allocation_limits(rows: list[tuple],
                            allocation: dict | None) -> list[tuple]:
    """Override Expected / Min / Max from the 03 Channel Allocation
    rows (M19: the allocation page is the single edit point for
    nominal / limits; the 04 sequence inherits them).  Power voltage
    and clock rows matched by net name; unknown nets pass through."""
    by_net = _allocation_by_net(allocation)
    if not by_net:
        return rows
    out: list[tuple] = []
    for step in rows:
        if not step or step[0] == "op":
            out.append(step)
            continue
        kind, name, unit, exp, lo, hi = step[:6]
        method = name.split(" - ", 1)[0] if " - " in name else name
        net = name.split(" - ", 1)[1] if " - " in name else ""
        row = by_net.get(net)
        if row is None:
            out.append(step)
            continue
        if method == "R-GND" and _filled(
                str(row.get("r_gnd_min_ohm") or "")):
            # R-GND carries only a MIN limit (no nominal / no max)
            lo = row["r_gnd_min_ohm"]
            hi = "—"
            exp = "—"
        elif method == "Power Voltage" and _filled(
                str(row.get("nominal_v") or "")):
            exp = row["nominal_v"]
            lo = _filled(str(row.get("lower_v") or "")) or exp
            hi = _filled(str(row.get("upper_v") or "")) or exp
        elif method == "Clock Hz" and _filled(
                str(row.get("nominal_khz") or "")):
            khz = float(row["nominal_khz"])
            lo_khz = _stored_number(row.get("lower_khz")) or khz
            hi_khz = _stored_number(row.get("upper_khz")) or khz
            exp = _fmt_clock(khz * 1000.0)
            lo = _fmt_clock(lo_khz * 1000.0)
            hi = _fmt_clock(hi_khz * 1000.0)
        else:
            out.append(step)
            continue
        out.append((kind, name, unit, exp, lo, hi, *step[6:]))
    return out


def canonical_ict_sequence(testable: dict, previous_steps=None,
                           rail_count: int = 0,
                           allocation: dict | None = None) -> list[tuple]:
    """The ONE canonical ICT seed shared by the 04 Build dialog and the
    Load-current-yaml path (M8 W3 / M9 W1):

    1. Auto-filled test rows (R-GND -> voltage -> clock) plus the two
       auto-appended DIO operations when GPIO nets exist;
    2. saved manual limits and saved operation parameters win;
    3. the standard-operation skeleton (Power On DUT + DAQ AI rails
       capture BEFORE the voltage / clock tests, R-GND before power-on).
    """
    testable = testable or {}
    previous = list(previous_steps or [])
    rows = auto_fill_limits(generate_sequence(testable, allocation),
                            testable)
    # M19: the 03 allocation nominal / limits win over the name
    # heuristic, but a manually edited 04 value still wins over both
    rows = apply_allocation_limits(rows, allocation)
    rows = merge_saved_limits(rows, previous)
    rows = merge_saved_ops(rows, previous)
    return _drop_repeated_skeleton_ops(
        standard_ict_sequence(rows, rail_count))


class IctWorkFlowSequenceDialog(StepsEditorDialog):
    """The block-04 dialog: seeds the ICT sequence from the parse
    result and edits the WHOLE sequence - test items plus the standard
    operations, the flash operations and Delay steps - with the shared
    step editor (single sequence edit source)."""

    def __init__(self, net_provider, initial_tests=None, rail_count=0,
                 allocation=None,
                 parent: QWidget | None = None,
                 available_ops=None, batch: str = "") -> None:
        self._net_provider = net_provider
        self._rail_count = int(rail_count)
        self._allocation = allocation
        self._batch = batch or ""
        # M9 W1: ONE canonical pipeline shared with the Load-current-yaml
        # path - Auto-filled limits plus the DIO operations when GPIO nets
        # are present, saved manual limits / user operation parameters
        # win, then the standard-operation skeleton (Power On DUT + rails
        # capture BEFORE the voltage / clock tests)
        previous = list(initial_tests or [])
        testable = net_provider() if net_provider else {}
        steps = canonical_ict_sequence(
            testable, previous, self._rail_count,
            allocation=self._allocation)
        n = len(steps)
        super().__init__(
            "ict", steps, [True] * n, [100] * n, [5000] * n, parent,
            available_ops=available_ops)
        self.setWindowTitle("Build ICT Test Work Flow Sequence")
        # M124: the node chain continues INSIDE the dialog - "Next"
        # applies this sequence and opens node 05 straight away.
        self.requested_next: str | None = None
        box = self.findChild(QDialogButtonBox)
        if box is not None:
            self.btn_next = QPushButton("Next: 05 Build FCT →")
            self.btn_next.setToolTip(
                "Apply the ICT sequence and open the FCT builder")
            self.btn_next.clicked.connect(self._on_next_clicked)
            box.addButton(self.btn_next, QDialogButtonBox.ButtonRole.AcceptRole)
        self.setMinimumSize(640, 460)
        # the step editor offers the nets PER TEST METHOD from the
        # parse result; the DAQ AI Net stays a read-only rail count
        self.net_catalog_provider = net_provider
        self.daq_ai_rail_count_provider = lambda: self._rail_count
        # M9 W2: make a Clock row whose limits are still empty obvious
        self._limits_hint = QLabel(self)
        self._limits_hint.setWordWrap(True)
        self._limits_hint.setStyleSheet(
            "color: #b45309; font-weight: bold;")
        self.layout().insertWidget(0, self._limits_hint)
        # v2-9c: Production-batch footer note when any measurement row
        # is missing its limits (the run will be Pending and cannot ship)
        self._production_note = QLabel(self)
        self._production_note.setWordWrap(True)
        self._production_note.setStyleSheet(
            "background: #fef3c7; color: #92400e;"
            "border: 1px solid #f59e0b; padding: 4px 8px;"
            "border-radius: 3px; font-weight: bold;")
        self.layout().addWidget(self._production_note)
        self._refresh_limits_hint()
        self._refresh_production_note()

    def _on_next_clicked(self) -> None:
        """M124: accept the sequence and hand over to node 05."""
        self.requested_next = "fct_build"
        self.accept()

    def _populate(self):
        super()._populate()
        self._refresh_limits_hint()
        self._refresh_production_note()

    def _refresh_limits_hint(self) -> None:
        """[WARNING] line for low-confidence power nets with no rail
        topology (M99) - those generate no ICT rows and are re-judged in
        Parse Nets.

        (v2-9c removed the Clock-limits-missing warning: a missing limit
        no longer stops the run - the row reports TBD and the board is
        Pending, so there is nothing to warn about here.)"""
        label = getattr(self, "_limits_hint", None)
        if label is None:
            return
        lines: list[str] = []
        # M99: a low-confidence rail with no rail topology generates no
        # rows - say so, one line per net, so it is re-judged in Parse Nets
        testable = self._net_provider() if self._net_provider else {}
        for net in sorted(testable or {}):
            info = testable.get(net) or {}
            if (info.get("category") == "Power"
                    and str(info.get("confidence") or "") == LOW
                    and not has_strong_power_token(net)):
                lines.append(
                    f"[WARNING] {net} has low confidence and no rail "
                    "topology - no ICT rows generated (judge it in Parse "
                    "Nets)")
        if lines:
            label.setText("\n".join(lines))
            label.show()
        else:
            label.clear()
            label.hide()

    def _refresh_production_note(self) -> None:
        """v2-9c: amber footer when a Production batch has any test row
        with an empty Expected / Min / Max cell (that row reports TBD,
        so the board is Pending and cannot ship)."""
        note = getattr(self, "_production_note", None)
        if note is None:
            return
        text = production_missing_limits_note(self._batch, self._steps)
        if text:
            note.setText(text)
            note.show()
        else:
            note.clear()
            note.hide()
