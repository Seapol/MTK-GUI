# -*- coding: utf-8 -*-
"""v2 node 05 Build ICT Test Sequence — headless model (Qt-free).

Arranges the ICT sequence as **one flat list** grouped for display into
six virtual blocks; the engine never sees a block marker.  Node 05 owns
the per-row limits and timeout; node 04 owns resources and nominal facts.

This is the v2-11 model.  The v1 dialog keeps living in
``ict_sequence.py`` (block 04 editor); it is not imported here.
"""
from __future__ import annotations

import re
from dataclasses import dataclass, field
from typing import TYPE_CHECKING

if TYPE_CHECKING:                       # type hints only - never Qt
    from mtkgui.gui.yamlbuild.station_resource import StationResource

#: step kinds - three test kinds, then op and neutral rows
KIND_RGND = "R-GND"
KIND_POWER_VOLTAGE = "Power Voltage"
KIND_CLOCK_HZ = "Clock Hz"
KIND_OP = "op"
KIND_DELAY = "delay"
KIND_MESSAGE_OK = "message_ok"
KIND_MESSAGE_YES_NO = "message_yes_no"
KIND_MESSAGE_GO_STOP = "message_go_stop"

TEST_KINDS = (KIND_RGND, KIND_POWER_VOLTAGE, KIND_CLOCK_HZ)
NEUTRAL_KINDS = (KIND_DELAY, KIND_MESSAGE_OK, KIND_MESSAGE_YES_NO,
                 KIND_MESSAGE_GO_STOP)

#: op sub-types
OP_INSTRUMENTS = "instruments"
OP_FIXTURE_READY = "fixture_ready"
OP_DAQ_AI_START = "daq_ai_start"
OP_DAQ_AI_END = "daq_ai_end"
OP_POWER = "power"
OP_RESET = "reset"

POWER_ON = "on"
POWER_OFF = "off"

#: display blocks, fixed order (§4)
BLOCK_SETUP = "SETUP"
BLOCK_OHM = "OHM"
BLOCK_POWER = "POWER"
BLOCK_DCV = "DCV"
BLOCK_CLK = "CLK"
BLOCK_TEARDOWN = "TEARDOWN"
BLOCKS = (BLOCK_SETUP, BLOCK_OHM, BLOCK_POWER, BLOCK_DCV, BLOCK_CLK,
          BLOCK_TEARDOWN)

BLOCK_LABELS = {
    BLOCK_SETUP: "Setup",
    BLOCK_OHM: "Unpowered measurement",
    BLOCK_POWER: "Power up",
    BLOCK_DCV: "Powered measurement - voltage",
    BLOCK_CLK: "Powered measurement - clock",
    BLOCK_TEARDOWN: "Teardown",
}

#: empty-block grey lines (§4.2)
EMPTY_BLOCK_TEXT = {
    BLOCK_OHM: "no power nets in this project",
    BLOCK_DCV: "no power nets in this project",
    BLOCK_CLK: "no clock nets in this project",
}


@dataclass
class IctStep:
    """One row of the flat ICT sequence."""

    name: str
    kind: str
    net: str = ""
    tp: str = ""
    op_type: str = ""          # for kind == "op"
    power_state: str = ""      # "on" / "off" for op_type == "power"
    params: dict = field(default_factory=dict)
    timeout_ms: int | None = None
    not_tested: bool = False
    # M197: per-row limits are owned and edited here (node 05).  Empty
    # means "not derived yet"; nothing is read from node 04 limits.
    expected: str = ""
    min_val: str = ""
    max_val: str = ""
    ppm: str = ""
    unit: str = ""

    def is_test(self) -> bool:
        return self.kind in TEST_KINDS

    def is_neutral(self) -> bool:
        return self.kind in NEUTRAL_KINDS


def block_of(step: IctStep) -> str:
    """The display block a step belongs to (§4)."""
    if step.kind == KIND_RGND:
        return BLOCK_OHM
    if step.kind == KIND_POWER_VOLTAGE:
        return BLOCK_DCV
    if step.kind == KIND_CLOCK_HZ:
        return BLOCK_CLK
    if step.kind == KIND_OP:
        if step.op_type == OP_POWER:
            return BLOCK_POWER if step.power_state == POWER_ON \
                else BLOCK_TEARDOWN
        if step.op_type in (OP_DAQ_AI_START, OP_DAQ_AI_END):
            return BLOCK_POWER
        if step.op_type == OP_RESET:
            return BLOCK_TEARDOWN
        if step.op_type == OP_FIXTURE_READY:
            return BLOCK_SETUP
        if step.op_type == OP_INSTRUMENTS:
            return BLOCK_SETUP
    return BLOCK_SETUP


def _init_step(instruments: list[str] | None = None) -> IctStep:
    params = {}
    if instruments:
        params["instruments"] = list(instruments)
    return IctStep(name="Init Instruments", kind=KIND_OP,
                   op_type=OP_INSTRUMENTS, params=params)


def _fixture_ready_step() -> IctStep:
    return IctStep(name="Fixture Ready", kind=KIND_OP,
                   op_type=OP_FIXTURE_READY)


def _daq_start_step(rails: dict) -> IctStep:
    return IctStep(name="DAQ AI Start", kind=KIND_OP,
                   op_type=OP_DAQ_AI_START,
                   params={"rate_hz": rails.get("rate_hz", 20000),
                           "window_ms": rails.get("window_ms", 1000),
                           "arm_lead_ms": rails.get("arm_lead_ms", 100)})


def _daq_end_step() -> IctStep:
    return IctStep(name="DAQ AI End", kind=KIND_OP,
                   op_type=OP_DAQ_AI_END)


def _power_on_step() -> IctStep:
    return IctStep(name="Power On DUT", kind=KIND_OP, op_type=OP_POWER,
                   power_state=POWER_ON)


def _power_off_step() -> IctStep:
    return IctStep(name="Power Off DUT", kind=KIND_OP, op_type=OP_POWER,
                   power_state=POWER_OFF)


def _reset_step(instruments: list[str] | None = None) -> IctStep:
    params = {}
    if instruments:
        params["instruments"] = list(instruments)
    return IctStep(name="Reset Instruments", kind=KIND_OP, op_type=OP_RESET,
                   params=params)


_V_RE = re.compile(r"(\d+)V(\d+)")
_V_PLAIN_RE = re.compile(r"(\d+)V(?![0-9])")
_CLOCK_RE = re.compile(r"(\d+(?:\.\d+)?)\s*(G|M|K)", re.IGNORECASE)
_CLOCK_MULT = {"G": 1e9, "M": 1e6, "K": 1e3}


def _expected_voltage(net: str) -> float | None:
    """Parse a nominal voltage from a power-net name (node 05 seed)."""
    match = _V_RE.search(net or "")
    if match:
        return float(f"{match.group(1)}.{match.group(2)}")
    match = _V_PLAIN_RE.search(net or "")
    return float(match.group(1)) if match else None


def _expected_hz(net: str) -> float | None:
    """Parse a nominal frequency from a clock-net name (node 05 seed)."""
    match = _CLOCK_RE.search(net or "")
    if not match:
        return None
    return float(match.group(1)) * _CLOCK_MULT[match.group(2).upper()]


def _seed_limits(step: IctStep, power: dict | None) -> None:
    """Fill node 05's default limits from nominal facts.

    The PSU voltage/current and node 04's nominal map are *inputs*; the
    resulting R-GND / voltage / clock limits are computed and stored here.
    """
    if step.not_tested or not step.is_test():
        return
    power = power or {}
    if step.kind == KIND_RGND:
        volts = float(power.get("psu_voltage") or 0.0)
        amps = float(power.get("psu_current_limit") or 0.0)
        step.min_val = (f"{volts / amps:.3f}"
                        if volts > 0 and amps > 0 else "30.000")
        return
    if step.kind == KIND_POWER_VOLTAGE:
        nominal = (power.get("nominals") or {}).get(step.net)
        if nominal in (None, ""):
            nominal = _expected_voltage(step.net)
        if nominal is None or float(nominal) <= 0:
            return
        nominal = float(nominal)
        delta = nominal * 0.001
        step.expected = f"{nominal:.3f}"
        step.min_val = f"{nominal - delta:.3f}"
        step.max_val = f"{nominal + delta:.3f}"
        return
    if step.kind == KIND_CLOCK_HZ:
        hz = _expected_hz(step.net)
        if not hz:
            return
        ppm = 50.0
        khz = hz / 1000.0
        delta = khz * ppm / 1_000_000.0
        step.expected = f"{khz:.3f}"
        step.min_val = f"{khz - delta:.3f}"
        step.max_val = f"{khz + delta:.3f}"
        step.ppm = f"{ppm:g}"


def generate_sequence(power_nets, clock_nets, rails_enabled: bool,
                      fixture_type: str = "ate",
                      instruments: list[str] | None = None,
                      power: dict | None = None) -> list[IctStep]:
    """Build the generated order from node 02 + 04 facts (§3).

    M179: ``power`` (``power_paths.ict_power``) interleaves the operator
    GoStop lines and adds Power On / Power Off only when the PSU owns the
    DUT supply.  Without it the output stays the legacy order (always one
    Power On / one Power Off, no prompts).
    """
    steps = [_init_step(instruments)]
    if fixture_type == "ate":
        steps.append(_fixture_ready_step())
    steps += [IctStep(name=f"R-GND - {n}", kind=KIND_RGND, net=n,
                      unit=_ENGINE_UNITS[KIND_RGND])
              for n in power_nets]
    power_steps = [IctStep(name=f"Power Voltage - {n}",
                           kind=KIND_POWER_VOLTAGE, net=n,
                           unit=_ENGINE_UNITS[KIND_POWER_VOLTAGE])
                   for n in power_nets]
    clock_steps = [IctStep(name=f"Clock Hz - {n}", kind=KIND_CLOCK_HZ,
                           net=n, unit=_ENGINE_UNITS[KIND_CLOCK_HZ])
                   for n in clock_nets]
    if power:
        if rails_enabled:
            steps.append(_daq_start_step({}))
        for line in power.get("on") or []:
            steps.append(IctStep(name="MessageGoStop: " + str(line),
                                 kind=KIND_MESSAGE_GO_STOP))
        psu = bool(power.get("psu"))
        if psu:
            steps.append(_power_on_step())
        steps += power_steps
        if rails_enabled:
            steps.append(_daq_end_step())
        steps += clock_steps
        if psu:
            steps.append(_power_off_step())
        else:
            for line in power.get("off") or []:
                steps.append(IctStep(name="MessageGoStop: " + str(line),
                                     kind=KIND_MESSAGE_GO_STOP))
        steps.append(_reset_step(instruments))
        for step in steps:
            _seed_limits(step, power)
        return steps
    if rails_enabled:
        steps.append(_daq_start_step({}))
    steps.append(_power_on_step())
    if rails_enabled:
        steps.append(_daq_end_step())
    steps += power_steps
    steps += clock_steps
    steps.append(_power_off_step())
    steps.append(_reset_step(instruments))
    for step in steps:
        _seed_limits(step, power)
    return steps


# ---------------------------------------------------------------------------
# Validation (§8)
# ---------------------------------------------------------------------------
def validate_sequence(steps: list[IctStep],
                      psu: bool = True) -> tuple[bool, str]:
    if not steps:
        return False, "no test rows left - nothing to run"

    # rule 8: Init first, Reset last
    if steps[0].op_type != OP_INSTRUMENTS:
        return False, ("the sequence must start with Init Instruments - "
                       "without it the instruments run on their reset "
                       "defaults")
    if steps[-1].op_type != OP_RESET:
        return False, ("the sequence must end with Reset Instruments - "
                       "the rack is left with this project's settings")

    power_on = [s for s in steps if s.op_type == OP_POWER
                and s.power_state == POWER_ON]
    power_off = [s for s in steps if s.op_type == OP_POWER
                 and s.power_state == POWER_OFF]

    # rule 1 / 2: exactly one power-on / power-off (PSU mode only)
    # M179: an adaptor run has no power steps - the prompts are the block
    if psu:
        if len(power_on) != 1:
            return False, ("one power-on per sequence - a re-power needs its "
                           "own YAML")
        if len(power_off) != 1:
            return False, ("one power-off per sequence - the board must be "
                           "left unpowered")

    # rule 6: power-on after every R-GND and before every voltage/clock
    if psu:
        power_idx = steps.index(power_on[0])
    else:
        go_stops = [i for i, s in enumerate(steps)
                    if s.kind == KIND_MESSAGE_GO_STOP]
        if not go_stops:
            return False, "adapter power needs a power-up prompt"
        power_idx = go_stops[0]
    for i, s in enumerate(steps):
        if s.kind == KIND_RGND and i > power_idx:
            return False, f"{s.name} runs on the wrong side of the power step"
        if s.kind in (KIND_POWER_VOLTAGE, KIND_CLOCK_HZ) and i < power_idx:
            return False, f"{s.name} runs on the wrong side of the power step"

    # rule 3: daq_ai pair around the power row
    starts = [i for i, s in enumerate(steps)
              if s.op_type == OP_DAQ_AI_START]
    ends = [i for i, s in enumerate(steps) if s.op_type == OP_DAQ_AI_END]
    if len(starts) > 1 or len(ends) > 1:
        return False, "Only one rails capture per run"
    if len(starts) != len(ends):
        if len(starts) > len(ends):
            return False, ("DAQ AI capture is not closed - add the DAQ AI "
                           "End step")
        return False, ("DAQ AI capture is not armed - add the DAQ AI Start "
                       "step")
    if starts:
        s0, e0 = starts[0], ends[0]
        # M179: the operator GoStop rows sit between the capture start and
        # end - the pair still wraps the power block
        prompt_rows = any(s.kind == KIND_MESSAGE_GO_STOP
                          for s in steps[s0:e0])
        if not prompt_rows and (
                e0 - s0 != 2 or steps[s0 + 1].op_type != OP_POWER):
            return False, ("Rails capture window may only contain the power "
                           "step")

    # rule 5: at least one test row not not_tested
    if not any(s.is_test() and not s.not_tested for s in steps):
        return False, "no test rows left - nothing to run"

    # rule 7: timeout empty or positive integer
    for s in steps:
        if s.timeout_ms is not None:
            if not isinstance(s.timeout_ms, int) or s.timeout_ms <= 0:
                return False, ("Timeout must be a positive number of "
                               "milliseconds, or empty")

    # rule 4: class matches block (test rows only)
    expected = {KIND_RGND: BLOCK_OHM, KIND_POWER_VOLTAGE: BLOCK_DCV,
                KIND_CLOCK_HZ: BLOCK_CLK}
    for s in steps:
        if s.is_test() and block_of(s) != expected[s.kind]:
            return False, (f"{s.name} does not belong in the "
                           f"{block_of(s)} block")

    return True, ""


# ---------------------------------------------------------------------------
# Engine contract (v2-11b A)
# ---------------------------------------------------------------------------
#: test kind -> engine unit
_ENGINE_UNITS = {KIND_RGND: "Ω", KIND_POWER_VOLTAGE: "V",
                 KIND_CLOCK_HZ: "kHz"}

MISSING_LIMIT = "—"


def _power_row(station_resource, net: str):
    for row in (getattr(station_resource, "power_rows", None) or []):
        if str(getattr(row, "net", "")) == net:
            return row
    return None


def _clock_row(station_resource, net: str):
    for row in (getattr(station_resource, "clock_rows", None) or []):
        if str(getattr(row, "net", "")) == net:
            return row
    return None


def unit_of(step: IctStep) -> str:
    """The active unit of a test step (per-row unit wins over the default)."""
    return step.unit or _ENGINE_UNITS.get(step.kind, "kHz")


def _test_limits(step: IctStep, station_resource=None) -> dict:
    """The engine ``unit`` / ``threshold_min`` / ``threshold_max`` cells.

    M197: node 05 is the only limit owner.  A row that did not derive
    limits keeps the missing marker; node 04 is never read for them.
    """
    unit = unit_of(step) if step.is_test() else MISSING_LIMIT
    return {"unit": unit,
            "threshold_min": step.min_val or MISSING_LIMIT,
            "threshold_max": step.max_val or MISSING_LIMIT}


def to_engine_cases(steps: list[IctStep], station_resource) -> list[dict]:
    """Flat ICT steps -> engine ``ict_test_cases`` rows.

    ``not_tested`` becomes ``enable``; limits are already on the step.
    """
    cases: list[dict] = []
    for step in steps:
        row = {"name": step.name, "kind": step.kind,
               "enable": not step.not_tested,
               "timeout_ms": step.timeout_ms}
        if step.kind == KIND_OP:
            params = dict(step.params)
            params["type"] = step.op_type
            if step.power_state:
                params["state"] = step.power_state
            row["op_params"] = params
        elif step.kind in (KIND_MESSAGE_OK, KIND_MESSAGE_YES_NO,
                           KIND_MESSAGE_GO_STOP):
            # M176: the engine knows these rows by their hud-style name
            row["kind"] = {
                KIND_MESSAGE_OK: "MessageOK",
                KIND_MESSAGE_YES_NO: "MessageYesNo",
                KIND_MESSAGE_GO_STOP: "MessageGoStop",
            }[step.kind]
            row["op_params"] = dict(step.params)
        elif step.is_test():
            row.update(_test_limits(step, station_resource))
            # M182: the clock test point (the counter routing token, e.g.
            # "TP_C2") is part of the row name - carry it through the
            # engine case so Load-current-yaml and the example YAML both
            # keep it (one ICT sequence source).
            if step.kind == KIND_CLOCK_HZ:
                clock_row = _clock_row(station_resource, step.net)
                tp = (str(clock_row.tp or "").strip()
                      if clock_row is not None else "") or step.tp
                if tp:
                    row["name"] = f"{step.name} ({tp})"
        cases.append(row)
    return cases


# ---------------------------------------------------------------------------
# YAML round-trip (flat list, no block markers)
# ---------------------------------------------------------------------------
def emit_sequence(steps: list[IctStep]) -> list[dict]:
    """Serialize the flat ``ict_test_cases`` list (§10)."""
    out = []
    for s in steps:
        row = {"name": s.name, "kind": s.kind,
               "timeout_ms": s.timeout_ms, "not_tested": s.not_tested}
        if s.kind == KIND_OP:
            params = dict(s.params)
            params["type"] = s.op_type
            if s.power_state:
                params["state"] = s.power_state
            row["op_params"] = params
        else:
            if s.net:
                row["net"] = s.net
            if s.tp:
                row["tp"] = s.tp
            if s.expected:
                row["expected"] = s.expected
            if s.min_val:
                row["min_val"] = s.min_val
            if s.max_val:
                row["max_val"] = s.max_val
            if s.ppm:
                row["ppm"] = s.ppm
        out.append(row)
    return out


_NAME_KINDS = (
    ("R-GND - ", KIND_RGND),
    ("Power Voltage - ", KIND_POWER_VOLTAGE),
    ("Clock Hz - ", KIND_CLOCK_HZ),
)


def _clean_limit(value) -> str:
    """A limit string; the missing marker becomes empty."""
    if value is None:
        return ""
    text = str(value).strip()
    return "" if text in ("", MISSING_LIMIT) else text


def parse_sequence(rows: list[dict]) -> list[IctStep]:
    """Parse the flat ``ict_test_cases`` list back to steps.

    Accepts both authoring-shape rows (``emit_sequence``: step kinds,
    ``min_val/max_val/not_tested``) and released engine-shape rows
    (``to_engine_cases``: ``kind: test|op``, ``enable``,
    ``threshold_min/max``, optional ``unit``), so opening a release keeps
    the authored sequence intact.
    """
    steps: list[IctStep] = []
    for r in rows:
        name = str(r.get("name", "") or "")
        raw_kind = str(r.get("kind", "") or "")
        kind = raw_kind
        if raw_kind == "test":
            for prefix, mapped in _NAME_KINDS:
                if name.startswith(prefix):
                    kind = mapped
                    break
        op_type = ""
        power_state = ""
        params: dict = {}
        if kind == KIND_OP:
            op = r.get("op_params") or {}
            op_type = op.get("type", "")
            power_state = op.get("state", "")
            params = {k: v for k, v in op.items()
                      if k not in ("type", "state")}
        net = str(r.get("net", "") or "")
        tp = str(r.get("tp", "") or "")
        if kind in TEST_KINDS and not net:
            rest = name
            for prefix, mapped in _NAME_KINDS:
                if kind == mapped and rest.startswith(prefix):
                    rest = rest[len(prefix):]
                    break
            if kind == KIND_CLOCK_HZ and not tp:
                match = re.match(r"^(.*) \(([^()]*)\)$", rest)
                if match:
                    rest, tp = match.group(1), match.group(2)
            net = rest
        if "not_tested" in r:
            not_tested = bool(r.get("not_tested"))
        elif "enable" in r:
            not_tested = not bool(r.get("enable"))
        else:
            not_tested = False
        min_val = (r["min_val"] if "min_val" in r
                   else r.get("threshold_min"))
        max_val = (r["max_val"] if "max_val" in r
                   else r.get("threshold_max"))
        unit = str(r.get("unit", "") or "")
        if unit == MISSING_LIMIT:
            unit = ""
        steps.append(IctStep(
            name=name, kind=kind, net=net, tp=tp,
            op_type=op_type, power_state=power_state, params=params,
            timeout_ms=r.get("timeout_ms"), not_tested=not_tested,
            expected=str(r.get("expected", "") or ""),
            min_val=_clean_limit(min_val),
            max_val=_clean_limit(max_val),
            ppm=str(r.get("ppm", "") or ""),
            unit=unit))
    return steps
