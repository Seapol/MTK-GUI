# -*- coding: utf-8 -*-
"""v2 node 04 Station Resources — headless data model (Qt-free).

Encodes the seven-tab equipment configuration as data and pure
functions: instrument enables + capacity, power source + derived
mechanism, power-net channel allocation, clock resource mapping, the
12-rail capture, the ATE fixture signal vocabulary and the completeness
gate the wizard checks before ``[Next: 05 >]``.
"""
from __future__ import annotations

import re
from dataclasses import dataclass, field

# ---------------------------------------------------------------------------
# Instruments (tab 1) - six rows, cascade from the mainframe
# ---------------------------------------------------------------------------
#: (key, label, default enabled, parent key or None)
INSTRUMENT_ROWS = (
    ("daq973a", "DAQ973A  mainframe", True, None),
    ("daqm908a_1", "DAQM908A #1  40 V/Ohm", True, "daq973a"),
    ("daqm908a_2", "DAQM908A #2  40 V/Ohm", True, "daq973a"),
    ("daqm907a", "DAQM907A  totalizer + 16 DIO", True, "daq973a"),
    ("u2355a", "U2355A  12 AI / 2 counters / 24 DIO", True, None),
    ("n5747a", "N5747A  PSU 60 V / 12.5 A", True, None),
)

INSTRUMENT_KEYS = tuple(r[0] for r in INSTRUMENT_ROWS)
INSTRUMENT_LABEL = {r[0]: r[1] for r in INSTRUMENT_ROWS}
INSTRUMENT_PARENT = {r[0]: r[3] for r in INSTRUMENT_ROWS}

#: 40 V/Ohm points per DAQM908A module; two modules = 80
POINTS_PER_908A = 40
#: DAQM907A digital ports (8 out + 8 in)
DIO_OUT_PER_907A = 8
DIO_IN_PER_907A = 8
#: U2355A counter channels
COUNTERS_PER_U2355A = 2
#: U2355A analog inputs (power-rail capture bank, see drivers/u2355a.py)
AI_PER_U2355A = 12
#: U2355A digital I/O pins
DIO_PER_U2355A = 24


def power_point_channel(index: int) -> str:
    """The deterministic 908A point for the 1-based point *index*.

    ``daqm908a_1:1..40`` then ``daqm908a_2:1..40`` (80 points), which is
    the allocation node 04 shows on a fresh build (M164).
    """
    module = 1 if index <= POINTS_PER_908A else 2
    return f"daqm908a_{module}:{((index - 1) % POINTS_PER_908A) + 1}"


def rail_ai_channel(index: int) -> str:
    """The deterministic AI channel for the 1-based rail *index*.

    ``U2355A AI01..AI12`` - the SAME spelling the Channel Allocation
    power-rails cell and the runtime rail matcher use (M166); past the
    12-channel pool the rail gets no channel (it cannot be captured).
    """
    if 1 <= index <= RAIL_LIMIT:
        return f"U2355A AI{index:02d}"
    return ""


#: the pre-M166 node-04 spelling: ``u2355a:ai1``
_LEGACY_AI_RE = re.compile(r"^u2355a:ai(\d{1,2})$", re.IGNORECASE)


def normalize_ai_channel(channel) -> str:
    """One spelling of the U2355A AI channel (M166).

    Older project files store ``u2355a:ai1``; import normalises it to
    ``U2355A AI01`` so the equipment export, the allocation export, the
    reports and the runtime matcher all read the same string.
    """
    text = str(channel or "").strip()
    if not text:
        return ""
    match = _LEGACY_AI_RE.match(text)
    if match:
        return f"U2355A AI{int(match.group(1)):02d}"
    return text


# ---------------------------------------------------------------------------
# Power source + derived mechanism (tab 2)
# ---------------------------------------------------------------------------
SOURCE_PSU = "psu"
SOURCE_ADAPTER = "adapter"
MECHANISM_PSU = "psu"
MECHANISM_PSU_RELAY = "psu_relay"
MECHANISM_RELAY = "relay"
MECHANISM_MANUAL = "manual"

DEFAULT_PROMPT_ON = "Insert the DUT power adapter, then press Go."
DEFAULT_PROMPT_OFF = "Remove the DUT power adapter, then press Go."
#: M179: the FCT block gets its own power-up prompt
DEFAULT_PROMPT_FCT_ON = "Apply the DUT main supply, then press Go to continue."

# ---------------------------------------------------------------------------
# Clock (tab 4)
# ---------------------------------------------------------------------------
TOTALIZER_MAX_HZ = 100_000          # <= 100 kHz -> DAQM907A totalizer
COUNTER_MAX_HZ = 6_000_000          # <= 6 MHz -> U2355A counter
RESOURCE_TOTALIZER = "daqm907a:totalizer"
RESOURCE_COUNTER = "u2355a:counter"
RESOURCE_OUT_OF_RANGE = "out of range"

DEFAULT_CLOCK_PPM = 50
DEFAULT_GATE_S = 1.0

# ---------------------------------------------------------------------------
# Rails (tab 5)
# ---------------------------------------------------------------------------
RAIL_LIMIT = 12                     # U2355A AI pool
DEFAULT_RAIL_RATE_HZ = 20000
DEFAULT_RAIL_WINDOW_MS = 1000
DEFAULT_RAIL_ARM_LEAD_MS = 100
#: production voltage window: +/- 0.1 % around the nominal (M167)
VOLTAGE_TOLERANCE_PCT = 0.1
RAIL_TOLERANCE_PCT = 5.0            # +/- 5 %


#: M173: the R-GND threshold fallback when the rail current is unknown
R_GND_DEFAULT_OHM = 30.0


@dataclass
class PowerRow:
    """Tab 3 row - one power net, one 908A channel, two tests."""

    net: str
    tp: str = ""
    r_gnd_min_ohm: float = R_GND_DEFAULT_OHM
    nominal_v: float = 0.0
    min_v: float = 0.0
    max_v: float = 0.0
    channel: str = ""               # "daqm908a_1:12"
    not_tested: bool = False
    #: M173: the workbook's expected R-GND value (0 = the source has
    #: none) - evidence, never the ICT threshold itself
    impedance_expect: float = 0.0


@dataclass
class ClockRow:
    """Tab 4 row - one single-ended clock net."""

    net: str
    tp: str = ""
    nominal_hz: float = 0.0
    ppm: float = DEFAULT_CLOCK_PPM
    resource: str = ""
    not_tested: bool = False
    #: M167: the editable per-row window (0 = derive from nominal + ppm)
    min_hz: float = 0.0
    max_hz: float = 0.0
    #: M173: the source line was a component description (the row is
    #: resolved from the netlist's clock candidates, or the gate fails)
    unverified: bool = False
    source_text: str = ""


@dataclass
class RailRow:
    """Tab 5 row - one rail in the up-sequence capture."""

    rail: str
    nominal_v: float = 0.0
    min_v: float = 0.0
    max_v: float = 0.0
    ai_channel: str = ""            # "U2355A AI01"
    order: int = 1
    not_tested: bool = False
    #: M165: why this row is not captured ("" = the operator's choice)
    note: str = ""


@dataclass
class RailsConfig:
    """Tab 5 capture parameters + selected rails."""

    rate_hz: int = DEFAULT_RAIL_RATE_HZ
    window_ms: int = DEFAULT_RAIL_WINDOW_MS
    arm_lead_ms: int = DEFAULT_RAIL_ARM_LEAD_MS
    record_only: bool = True
    rows: list[RailRow] = field(default_factory=list)


@dataclass
class FixtureSignal:
    """One fixture signal bit (port 1 output or port 2 input)."""

    key: str
    port: int
    bit: int
    label: str
    used: bool = True
    enabled: bool = True
    polarity: int = 1              # GOOD level on port 2 inputs


#: fixture signal vocabulary, in fixed order (§6)
FIXTURE_SIGNALS = (
    FixtureSignal("relay", 1, 0, "Power switch relay", polarity=1),
    FixtureSignal("clamped", 2, 0, "Clamped", polarity=1),
    FixtureSignal("inpos", 2, 1, "Cylinder in position", polarity=1),
    FixtureSignal("presence", 2, 2, "DUT presence", polarity=0),
    FixtureSignal("estop", 2, 3, "E-stop healthy", polarity=0),
    FixtureSignal("relay_closed", 2, 4, "Relay closed", polarity=1),
    FixtureSignal("peripheral_all_in", 2, 5, "Peripherals all in",
                  polarity=0),
    FixtureSignal("peripheral_all_out", 2, 6, "Peripherals all out",
                  polarity=0),
)

FIXTURE_TYPE_ATE = "ate"
FIXTURE_TYPE_MANUAL = "manual"


@dataclass
class FixtureConfig:
    """Tab 6 fixture (ATE) state."""

    type: str = FIXTURE_TYPE_ATE
    port1: str = "301"
    port2: str = "302"
    probe_pins: int = 96
    relay_channel: str = ""         # "daqm907a:1:0" / "" (not assigned)
    signals: dict[str, FixtureSignal] = field(default_factory=dict)

    def __post_init__(self) -> None:
        if not self.signals:
            self.signals = {s.key: s for s in FIXTURE_SIGNALS}


@dataclass
class PeripheralsConfig:
    """Tab 7 peripheral declarations (need for node 06)."""

    peripheral_detect_enabled: bool = False
    wifi: bool = False
    bt: bool = False
    router: bool = False
    dut_console: bool = False


#: M171: the operator-facing way names of the power-input ways
POWER_INPUT_LABELS = ("DC jack", "USB Type-C", "USB-PD inlet", "Bench PSU",
                      "Other")


@dataclass
class PowerInputWay:
    """M171: one main power input way (DC jack / two USB-C inlets / ...).

    The candidates and their evidence come from the node-02 parse (+ the
    BOM library); the operator confirms the ways the flow should use.
    """

    key: str
    label: str = "Other"
    net: str = ""
    connector: str = ""             # inlet refdes ("J45"), "" when none
    test_point: str = ""            # TP on the net ("TP72.1")
    volts: float = 0.0
    amps: float = 1.0
    tier: int = -1                  # input_rail_tier
    evidence: str = ""
    #: M174: where the way came from - "parse" (node 02 testable nets)
    #: or "net" (netlist only - not in the test sheet)
    evidence_source: str = "parse"
    #: M175: node 02's operator declaration (0 = none, 1..3 = the slot)
    primary_slot: int = 0
    prompt_on: str = ""
    prompt_off: str = ""
    override: str = ""              # reason when a tier -1 way is confirmed
    confirmed: bool = False
    #: M176: the operator's phase picks - ICT measures every input by
    #: default, FCT energises the checked ones once
    ict: bool = True
    fct: bool = False
    #: M176: "bom" (a BOM candidate answered), "spf" (the drawing
    #: named it), "manual" (the operator typed it) or "" (unknown)
    connector_source: str = ""
    #: M176: the inlet pin from the NET member (``J45.1`` -> ``"1"``);
    #: empty when the NET carries no pin
    pin: str = ""


#: M171: member refdes helpers for the evidence text
_CONNECTOR_REF = re.compile(r"^(J|P)\d+", re.IGNORECASE)
_TP_REF = re.compile(r"^TP\d+\.\d+", re.IGNORECASE)
_FUSE_REF = re.compile(r"^F\d+", re.IGNORECASE)
_IC_REF = re.compile(r"^U\d+", re.IGNORECASE)
_AMP_RE = re.compile(r"(\d+(?:\.\d+)?)\s*A\b")


def _base_refdes(member: str) -> str:
    text = str(member or "").strip()
    return text.split(".", 1)[0] if "." in text else text


def _refdes_text(refdes: str, library: dict | None) -> str:
    """Upper-cased part number + description of one library entry."""
    entry = (library or {}).get(refdes)
    if not entry:
        return ""
    info = entry if isinstance(entry, dict) else {
        "part_number": str(entry), "description": ""}
    return (str(info.get("part_number") or "") + " "
            + str(info.get("description") or "")).upper()


def _way_evidence(members, library) -> str:
    """The human-readable reasons behind a detected way (M171)."""
    parts: list[str] = []
    test_point = ""
    for member in members or []:
        member = str(member)
        base = _base_refdes(member)
        text = _refdes_text(base, library)
        if _FUSE_REF.match(base) and "FUSE" in text:
            part = f"fuse {base}"
        elif _CONNECTOR_REF.match(base) and (
                "PWR PLUG" in text or "PWR JACK" in text):
            kind = "PWR JACK" if "PWR JACK" in text else "PWR PLUG"
            part = f"{kind} {base}"
        elif _IC_REF.match(base) and "CURRENT LIMITED" in text and (
                "USB PD" in text or "PWR SW" in text):
            name = ("USB-PD current-limited PWR SW" if "USB PD" in text
                    else "current-limited PWR SW")
            part = f"{name} {base}"
        else:
            if not test_point and _TP_REF.match(member):
                test_point = member
            continue
        if part not in parts:
            parts.append(part)
    if test_point:
        # a device-only inlet names its probe; a fuse + connector row does
        # not need the redundant TP
        if not any(p.startswith(("fuse ", "PWR ")) for p in parts):
            parts.append(test_point)
        elif not parts:
            parts.append(test_point)
    return " + ".join(parts)


def _way_amps(members, library) -> float:
    for member in members or []:
        for base in (_base_refdes(str(member)), str(member)):
            match = _AMP_RE.search(_refdes_text(base, library))
            if match:
                value = float(match.group(1))
                if value > 0:
                    return value
    return 1.0


def _connector_pin_evidence(net: str, members, pin_types: dict) \
        -> str:
    """M172: ``J45.1 PWR_IN -> DC_5V_IN`` from a text SPF.

    The inlet pin and its schematic attribute are structure evidence -
    stronger than any refdes found in drawing text.
    """
    for member in members or []:
        member = str(member)
        if not _CONNECTOR_REF.match(_base_refdes(member)):
            continue
        attribute = (pin_types or {}).get(member) \
            or (pin_types or {}).get(_base_refdes(member)) or ""
        if attribute:
            return f"{member} {attribute} -> {net}"
    return ""


def _pdf_presence_evidence(members, text_index) -> str:
    """M172: a PDF-only SPF proves the refdes appears in the drawing."""
    for member in members or []:
        base = _base_refdes(str(member))
        if _CONNECTOR_REF.match(base) and base in (text_index or set()):
            return f"{base} appears in the drawing"
    return ""


def detect_power_inputs(testable_nets: dict,
                        library: dict | None = None,
                        spf: dict | None = None,
                        net_members: dict | None = None) \
        -> list[PowerInputWay]:
    """M171 §2: every parsed Power net as a candidate input way.

    ``input_rail_tier`` ranks the nets; the evidence text names the fuse /
    inlet connector / input power device behind the rank.  Unranked nets
    (tier -1) are returned too - the card hides them behind its toggle.

    M172: a text SPF supplies the structural member list (instead of the
    NET token list) plus the inlet pin attribute; a PDF-only SPF adds the
    refdes presence in the drawing.

    M174: ``net_members`` adds the netlist-only inlets - nets the NET
    carries and the test sheet does not.  They are evidence only and
    never enter ``testable_nets`` (allocation counts stay put).
    """
    from mtkgui.ict.netparse.rules import input_rail_tier

    spf = spf or {}
    text_spf = spf.get("source") == "text"
    spf_nets = spf.get("nets") or {}
    pin_types_by_net = spf.get("pin_types") or {}
    text_index = spf.get("text_index") or set()

    ways: list[PowerInputWay] = []
    for index, (net, info) in enumerate((testable_nets or {}).items(),
                                        start=1):
        info = info or {}
        if str(info.get("category") or "") != "Power":
            continue
        sheet_members = list(info.get("members") or [])
        drawing_members = list(spf_nets.get(net) or []) if text_spf else []
        members = drawing_members or sheet_members
        tier = input_rail_tier(members, library)
        evidence = _way_evidence(members, library)
        if text_spf:
            pin_evidence = _connector_pin_evidence(
                net, members, pin_types_by_net.get(net) or {})
        elif spf.get("source") == "pdf":
            pin_evidence = _pdf_presence_evidence(sheet_members, text_index)
        else:
            pin_evidence = ""
        if pin_evidence:
            evidence = f"{evidence} + {pin_evidence}" if evidence \
                else pin_evidence
        ways.append(_way_for(f"way{index}", net, members, library, tier,
                             evidence, "parse",
                             "spf" if drawing_members else "sheet"))
    # M174: the inlets the test sheet does not carry (Excel / MTK routes)
    known = set((testable_nets or {}).keys())
    for index, (net, tokens) in enumerate((net_members or {}).items(),
                                          start=1):
        net = str(net)
        if net in known:
            continue
        members = [str(token) for token in tokens or []]
        if not members:
            continue
        tier = input_rail_tier(members, library)
        if tier < 0:
            continue
        ways.append(_way_for(f"net{index}", net, members, library, tier,
                             _way_evidence(members, library), "net",
                             "net"))
    ways.sort(key=lambda way: (way.tier, way.net))
    return ways


def _way_for(key: str, net: str, members, library, tier: int,
             evidence: str, evidence_source: str,
             member_source: str = "sheet") -> PowerInputWay:
    """Build one candidate way from its member tokens (M171/M174/M176).

    ``member_source`` names where the member list came from: ``spf``
    (the text drawing), ``net`` (the netlist-only lookup) or ``sheet``
    (the node-02 test sheet).  M176 fills ``connector_source`` / ``pin``
    so the page can show where an inlet refdes came from.
    """
    from mtkgui.gui.yamlbuild.ict_sequence import expected_voltage

    connector = ""
    connector_member = ""
    test_point = ""
    for member in members:
        member = str(member)
        base = _base_refdes(member)
        if not connector and _CONNECTOR_REF.match(base):
            connector = base
            connector_member = member
        if not test_point and _TP_REF.match(member):
            test_point = member
    upper = net.upper()
    if "USB" in upper:
        label = "USB Type-C"
    elif "USB-PD" in evidence:
        # a USB-PD power switch whose net name omits "USB"
        label = "USB-PD inlet"
    elif connector:
        label = "DC jack"
    else:
        label = "Other"
    if connector and member_source == "spf":
        connector_source = "spf"
    elif connector and library and connector in library:
        connector_source = "bom"
    elif connector:
        connector_source = "manual"
    else:
        connector_source = ""
    pin = ""
    if connector and "." in connector_member:
        pin = connector_member.split(".", 1)[1]
    volts = expected_voltage(net) or 0.0
    return PowerInputWay(
        key=key, label=label, net=net,
        connector=connector, test_point=test_point,
        volts=volts, amps=_way_amps(members, library),
        tier=tier, evidence=evidence, evidence_source=evidence_source,
        connector_source=connector_source, pin=pin,
        prompt_on=f"Insert the {label} ({net}), then press Go.",
        prompt_off=f"Remove the {label} ({net}).")


def connector_candidates(library: dict | None) -> list[tuple[str, str]]:
    """M176: the inlet refdes the BOM can offer (single source).

    Returns ``(refdes, "refdes · description")`` for every library entry
    whose description names a power plug / DC jack / USB-C inlet.
    """
    candidates: list[tuple[str, str]] = []
    for refdes, entry in sorted((library or {}).items()):
        info = entry if isinstance(entry, dict) else {
            "part_number": str(entry), "description": ""}
        description = str(info.get("description") or "").strip()
        upper = description.upper()
        if not any(kind in upper for kind in
                   ("PWR PLUG", "DC JACK", "USB-C")):
            continue
        candidates.append(
            (str(refdes), f"{refdes} · {description}" if description
             else str(refdes)))
    return candidates


def adapter_prompt(ways: list[PowerInputWay]) -> str:
    """M171 §5: the power-on prompt enumerating the confirmed ways."""
    confirmed = [way for way in ways if way.confirmed]
    if not confirmed:
        return DEFAULT_PROMPT_ON
    parts = [f"the {way.label} ({way.net})" for way in confirmed]
    if len(parts) == 1:
        return f"Insert {parts[0]}, then press Go."
    return "Insert " + ", or ".join(parts) + ", then press Go."


def strongest_way(ways: list[PowerInputWay]) -> PowerInputWay | None:
    """M171 §5 / M175: the PSU drives Primary Input 1 when declared.

    Slot 1 wins; otherwise the M171 rule applies (tier 0 fuse + inlet
    beats tier 1 input power device, so the LOWEST tier number wins).
    """
    confirmed = [way for way in ways if way.confirmed]
    if not confirmed:
        return None
    return sorted(
        confirmed,
        key=lambda way: (0 if way.primary_slot == 1 else 1,
                         way.tier, way.net))[0]


@dataclass
class EquipmentConfig:
    """The whole node 04 payload."""

    instruments: dict[str, bool] = field(default_factory=dict)
    source: str = SOURCE_PSU
    psu_voltage: float = 12.0
    psu_current_limit: float = 3.0
    #: M176: whether the readback is tagged in the Event log
    record_psu_to_event_log: bool = True
    release_delay_ms: int = 200
    prompt_on: str | None = None
    prompt_off: str | None = None
    #: M179: the FCT power-up prompt (one line = one GoStop)
    prompt_fct_on: str | None = None
    power_rows: list[PowerRow] = field(default_factory=list)
    clock_rows: list[ClockRow] = field(default_factory=list)
    rails: RailsConfig = field(default_factory=RailsConfig)
    fixture: FixtureConfig = field(default_factory=FixtureConfig)
    peripherals: PeripheralsConfig = field(
        default_factory=PeripheralsConfig)
    check_run: bool = False
    #: M171: detected / operator-confirmed main power input ways
    power_inputs: list[PowerInputWay] = field(default_factory=list)
    #: M165: how many nets node 02's parse produced.  Kept on the config
    #: so ``validate`` can refuse a parsed-but-unallocated project
    #: without importing the model (pure-function gate).
    parsed_power_nets: int = 0
    parsed_clock_nets: int = 0

    def __post_init__(self) -> None:
        if not self.instruments:
            self.instruments = {k: True for k in INSTRUMENT_KEYS}
        # M184: the operator prompt follows the power source.  A None
        # sentinel means "not yet set" - fill it from the chosen source;
        # an explicitly loaded value is never overwritten.
        if self.prompt_on is None:
            self.prompt_on = (
                DEFAULT_PROMPT_ON if self.source == SOURCE_ADAPTER else "")
        if self.prompt_fct_on is None:
            self.prompt_fct_on = (
                DEFAULT_PROMPT_FCT_ON if self.source == SOURCE_ADAPTER else "")
        if self.prompt_off is None:
            self.prompt_off = (
                DEFAULT_PROMPT_OFF if self.source == SOURCE_ADAPTER else "")


def default_config() -> EquipmentConfig:
    return EquipmentConfig()


# ---------------------------------------------------------------------------
# Instruments + capacity
# ---------------------------------------------------------------------------
def capacity_components(instruments: dict[str, bool]) -> dict[str, int]:
    """Return the enabled counts behind the live capacity line."""
    enabled = instruments.get
    points = sum(
        POINTS_PER_908A for k in ("daqm908a_1", "daqm908a_2")
        if enabled(k, True))
    dio_out = DIO_OUT_PER_907A if enabled("daqm907a", True) else 0
    dio_in = DIO_IN_PER_907A if enabled("daqm907a", True) else 0
    counters = COUNTERS_PER_U2355A if enabled("u2355a", True) else 0
    # M165: the U2355A also carries the 12 AI rail-capture inputs and
    # 24 DIO pins - the inventory must say so
    ai = AI_PER_U2355A if enabled("u2355a", True) else 0
    dio_u2355a = DIO_PER_U2355A if enabled("u2355a", True) else 0
    psu = 1 if enabled("n5747a", True) else 0
    return {"v_ohm_pts": points, "dio_out": dio_out, "dio_in": dio_in,
            "counters": counters, "ai": ai, "dio_u2355a": dio_u2355a,
            "psu": psu}


def capacity_line(instruments: dict[str, bool]) -> str:
    """The live tab-1 capacity line (§1)."""
    cap = capacity_components(instruments)
    return (f"{cap['v_ohm_pts']} V/Ohm pts | "
            f"{cap['dio_out']} DIO out / {cap['dio_in']} DIO in (907A) | "
            f"{cap['ai']} AI + {cap['dio_u2355a']} DIO + "
            f"{cap['counters']} counters (U2355A) | {cap['psu']} PSU")


# ---------------------------------------------------------------------------
# Power source + mechanism (tab 2)
# ---------------------------------------------------------------------------
def derive_mechanism(source: str, relay_enabled: bool) -> str:
    """The single mechanism implied by source + relay (§2)."""
    if source == SOURCE_PSU:
        return MECHANISM_PSU_RELAY if relay_enabled else MECHANISM_PSU
    return MECHANISM_RELAY if relay_enabled else MECHANISM_MANUAL


# ---------------------------------------------------------------------------
# Clock (tab 4)
# ---------------------------------------------------------------------------
def map_clock_resource(nominal_hz: float) -> str:
    """Frequency decides the resource; ``> 6 MHz`` is out of range."""
    if nominal_hz <= TOTALIZER_MAX_HZ:
        return RESOURCE_TOTALIZER
    if nominal_hz <= COUNTER_MAX_HZ:
        return RESOURCE_COUNTER
    return RESOURCE_OUT_OF_RANGE


def clock_limits_hz(nominal_hz: float, ppm: float) -> tuple[float, float]:
    """Min / Max from nominal and a page-level ppm tolerance."""
    delta = nominal_hz * ppm / 1_000_000.0
    return nominal_hz - delta, nominal_hz + delta


def power_voltage_window(nominal_v: float) -> tuple[float, float]:
    """The production voltage window: nominal +/- 0.1 % (M167).

    M173: the nominal and both limits are rounded to three decimals, so
    the window never carries float noise (``3.3032999999999997``).
    """
    nominal = round(float(nominal_v or 0.0), 3)
    delta = nominal * VOLTAGE_TOLERANCE_PCT / 100.0
    return round(nominal - delta, 3), round(nominal + delta, 3)


def _rail_number_text(value: float) -> str:
    """``5.0`` / ``3.3`` - a rail number with at least one decimal."""
    text = f"{value:.3f}".rstrip("0")
    return text + "0" if text.endswith(".") else text


def r_gnd_threshold(volts: float, amps: float) -> tuple[float, str]:
    """M173 §4: the R-GND threshold from the rail, not a constant.

    ``r_gnd_min_ohm = V_rail / I_allow`` where ``I_allow`` is the Power
    On/Off current limit.  A row without a rail voltage or current
    keeps the :data:`R_GND_DEFAULT_OHM` default and says why.

    Returns:
        ``(ohm, tooltip)`` - the tooltip records the source.
    """
    volts = float(volts or 0.0)
    amps = float(amps or 0.0)
    if volts > 0 and amps > 0:
        value = round(volts / amps, 2)
        return value, (f"{_rail_number_text(volts)} V / "
                       f"{_rail_number_text(amps)} A -> {value:.2f} Ω")
    return R_GND_DEFAULT_OHM, "default 30 Ω (no rail current set)"


#: M173 §2: a clock "net" carrying these is a component description
_DESCRIPTION_TOKEN_RE = re.compile(
    r"XTAL|\bPPM\b|(?<![A-Z])PF(?![A-Z])|--\s*SMT", re.IGNORECASE)
#: 3+ spaces is a description shape ("XTAL 32.768KHZ 7PF 20PPM -- SMT")
_DESCRIPTION_SPACES = 3


def _normalized_text(value) -> str:
    return re.sub(r"\s+", " ", str(value or "")).strip().upper()


def looks_like_component_description(text, library: dict | None = None) \
        -> bool:
    """True when a parsed clock "net" is really a component description.

    M173 §2: such a string must never become a net name - the ICT
    sequence would look for a net that does not exist.  ``library`` is
    the imported BOM (``refdes -> {part_number, description}``); a text
    that matches one of its descriptions is a description too.
    """
    text = str(text or "").strip()
    if not text:
        return False
    if text.count(" ") >= _DESCRIPTION_SPACES:
        return True
    if _DESCRIPTION_TOKEN_RE.search(text):
        return True
    key = _normalized_text(text)
    if len(key) < 4:
        return False
    for entry in (library or {}).values():
        if not isinstance(entry, dict):
            continue
        description = _normalized_text(entry.get("description"))
        if description and (key == description
                            or (len(description) >= 8
                                and description in key)):
            return True
    return False


def clock_resolution_ppm(freq_hz: float, gate_s: float) -> float:
    """Resolution the totalizer/counter delivers for a gate time."""
    return 1_000_000.0 / (freq_hz * gate_s)


# ---------------------------------------------------------------------------
# Rails (tab 5)
# ---------------------------------------------------------------------------
def rail_limits_v(nominal_v: float) -> tuple[float, float]:
    """Min / Max around nominal at +/- 5 %."""
    return (nominal_v * (1 - RAIL_TOLERANCE_PCT / 100.0),
            nominal_v * (1 + RAIL_TOLERANCE_PCT / 100.0))


# ---------------------------------------------------------------------------
# Completeness gate (before [Next: 05 >])
# ---------------------------------------------------------------------------
def validate(config: EquipmentConfig) -> tuple[bool, str]:
    """Return ``(ok, first_failing_item)`` per §9."""
    if not config.check_run:
        return False, "instrument check not run"

    # 1. source chosen
    if config.source not in (SOURCE_PSU, SOURCE_ADAPTER):
        return False, "power-on source not selected"

    # 1a. M184: the operator prompt follows the source - a PSU run that
    #     still mentions the adapter is contradictory, and an adapter run
    #     without a power-up prompt is never complete.
    lines = " ".join([config.prompt_on or "", config.prompt_off or ""]).lower()
    if config.source == SOURCE_PSU and ("adapter" in lines or "adaptor" in lines):
        return False, ("ICT power-up prompt mentions the adapter "
                       "but the N5747A owns the power")
    if config.source == SOURCE_ADAPTER and not (config.prompt_on or "").strip():
        return False, "adapter source needs a power-up prompt"

    # 1b. M165: a project whose node 02 parsed nets must have allocated
    #     them - an empty plan with a known net count is never complete
    if config.parsed_power_nets and not config.power_rows:
        return False, ("node 04 has no power allocation - node 02 parsed "
                       f"{config.parsed_power_nets} nets")
    if config.parsed_clock_nets and not config.clock_rows:
        nets = config.parsed_clock_nets
        return False, ("node 04 has no clock allocation - node 02 parsed "
                       f"{nets} clock net" + ("s" if nets != 1 else ""))

    # 1c. M171: the power-input ways.  Only checked when the parse
    #     produced candidates (a project without them keeps the old gate).
    if config.power_inputs:
        confirmed = [way for way in config.power_inputs if way.confirmed]
        if not confirmed:
            return False, "no main power input confirmed"
        seen: list[str] = []
        for way in confirmed:
            net = str(way.net or "").strip()
            if net and net in seen:
                return False, f"two ways share {net}"
            if net:
                seen.append(net)
            if way.tier < 0 and not str(way.override or "").strip():
                return False, (f"way {way.label}: reason required for a "
                               "tier -1 net")
            if way.volts <= 0 or way.amps <= 0:
                return False, (f"way {way.label}: volts and amps must be "
                               "> 0")

    # 2. every power row allocated or not tested (missing nominal -> TBD,
    #    allowed)
    missing_power = sum(
        1 for r in config.power_rows
        if not r.not_tested and not r.channel)
    if missing_power:
        return False, f"{missing_power} power nets not allocated"

    # 2b. M173: a clock "net" that is a component description blocks the
    #     node until a real net is resolved - it is never sent to the
    #     ICT sequence as a net name
    for r in config.clock_rows:
        if r.not_tested or str(r.net or "").strip():
            continue
        if r.unverified:
            return False, (
                "clock row: no net name - the source line "
                f"\"{r.source_text}\" is a component description")
        return False, "clock row: no net name"

    # 3. every clock row has a resource or is not tested
    missing_clock = sum(
        1 for r in config.clock_rows
        if not r.not_tested and not r.resource)
    if missing_clock:
        return False, (f"{missing_clock} clock nets have no nominal "
                       "frequency - type Nominal (kHz) or tick Not tested")

    # 4. adapter requires the relay channel or both prompts
    if config.source == SOURCE_ADAPTER:
        relay = config.fixture.signals.get("relay")
        relay_ok = bool(config.fixture.relay_channel)
        prompts_ok = bool(config.prompt_on.strip() and
                          config.prompt_off.strip())
        if not (relay_ok or prompts_ok):
            return False, "adapter power needs the fixture relay or a prompt"

    # 5. ATE fixture only: wiring completeness + gauge rules are checked
    #    at the panel level (per-row editing); a Manual fixture has none.

    # 7. rail rows: AI channel present, no duplicate
    if config.rails.rows:
        used_ai: set[str] = set()
        for r in config.rails.rows:
            if r.not_tested:
                continue
            if not r.ai_channel:
                return False, "rail missing AI channel"
            if r.ai_channel in used_ai:
                return False, "duplicate rail AI channel"
            used_ai.add(r.ai_channel)

    # 8. ATE fixture only: three-digit port addresses
    if config.fixture.type == FIXTURE_TYPE_ATE:
        for port in (config.fixture.port1, config.fixture.port2):
            if not (port.isdigit() and len(port) == 3):
                return False, "fixture port address malformed"

    return True, ""


# ---------------------------------------------------------------------------
# YAML round-trip
# ---------------------------------------------------------------------------
def emit_equipment_config(config: EquipmentConfig) -> dict:
    """Serialize to the ``equipment_config`` section (§8)."""
    return {
        "instruments": {k: {"enabled": config.instruments.get(k, True)}
                        for k in INSTRUMENT_KEYS},
        "power_on_off": {
            "source": config.source,
            "psu": {"voltage": config.psu_voltage,
                    "current_limit": config.psu_current_limit,
                    "record_to_event_log":
                        bool(config.record_psu_to_event_log)},
            "release_delay_ms": config.release_delay_ms,
            "prompts": {"on": config.prompt_on, "off": config.prompt_off,
                        "fct_on": config.prompt_fct_on},
        },
        "channels": {
            "power": [
                {"net": r.net, "tp": r.tp,
                 "r_gnd_min_ohm": r.r_gnd_min_ohm,
                 "nominal_v": r.nominal_v, "min_v": r.min_v,
                 "max_v": r.max_v, "channel": r.channel or None,
                 "not_tested": r.not_tested}
                for r in config.power_rows],
            "clock": [
                {"net": r.net, "tp": r.tp, "nominal_hz": r.nominal_hz,
                 "ppm": r.ppm, "resource": r.resource or None,
                 "not_tested": r.not_tested,
                 "min_hz": r.min_hz, "max_hz": r.max_hz}
                for r in config.clock_rows],
            "rails": {
                "rate_hz": config.rails.rate_hz,
                "window_ms": config.rails.window_ms,
                "arm_lead_ms": config.rails.arm_lead_ms,
                "record_only": config.rails.record_only,
                "rows": [
                    {"rail": r.rail, "nominal_v": r.nominal_v,
                     "min_v": r.min_v, "max_v": r.max_v,
                     "ai_channel": r.ai_channel or None,
                     "order": r.order, "not_tested": r.not_tested}
                    for r in config.rails.rows],
            },
        },
        "fixture": {
            "type": config.fixture.type,
            "port1": config.fixture.port1,
            "port2": config.fixture.port2,
            "probe_pins": config.fixture.probe_pins,
            "relay_channel": config.fixture.relay_channel or None,
            "signals": {k: {"used": s.used, "enabled": s.enabled}
                        for k, s in config.fixture.signals.items()},
        },
        "peripherals": {
            "peripheral_detect": {
                "enabled": config.peripherals.peripheral_detect_enabled},
            "wifi": {"declared": config.peripherals.wifi},
            "bt": {"declared": config.peripherals.bt},
            "router": {"declared": config.peripherals.router},
            "dut_console": {"declared": config.peripherals.dut_console},
        },
        "power_inputs": [
            {"key": way.key, "label": way.label, "net": way.net,
             "connector": way.connector, "test_point": way.test_point,
             "volts": way.volts, "amps": way.amps, "tier": way.tier,
             "evidence": way.evidence,
             "prompt_on": way.prompt_on, "prompt_off": way.prompt_off,
             "override": way.override, "confirmed": way.confirmed,
             "primary_slot": int(way.primary_slot or 0),
             "ict": bool(way.ict), "fct": bool(way.fct),
             "connector_source": str(way.connector_source or ""),
             "pin": str(way.pin or "")}
            for way in config.power_inputs],
        "dio_unused": 24,
    }


def parse_equipment_config(data: dict) -> EquipmentConfig:
    """Parse the ``equipment_config`` section back to a model."""
    config = EquipmentConfig()
    instruments = data.get("instruments") or {}
    for key in INSTRUMENT_KEYS:
        entry = instruments.get(key) or {}
        config.instruments[key] = bool(entry.get("enabled", True))

    power = data.get("power_on_off") or {}
    config.source = power.get("source", SOURCE_PSU)
    psu = power.get("psu") or {}
    config.psu_voltage = float(psu.get("voltage", 12.0))
    config.psu_current_limit = float(psu.get("current_limit", 3.0))
    config.record_psu_to_event_log = bool(
        psu.get("record_to_event_log", True))
    config.release_delay_ms = int(power.get("release_delay_ms", 200))
    prompts = power.get("prompts") or {}
    config.prompt_on = prompts.get("on", DEFAULT_PROMPT_ON)
    config.prompt_off = prompts.get("off", DEFAULT_PROMPT_OFF)
    config.prompt_fct_on = prompts.get("fct_on", DEFAULT_PROMPT_FCT_ON)

    channels = data.get("channels") or {}
    config.power_rows = [
        PowerRow(net=r.get("net", ""), tp=r.get("tp", ""),
                 r_gnd_min_ohm=float(r.get("r_gnd_min_ohm", 30.0)),
                 nominal_v=float(r.get("nominal_v", 0.0)),
                 min_v=float(r.get("min_v", 0.0)),
                 max_v=float(r.get("max_v", 0.0)),
                 channel=r.get("channel") or "",
                 not_tested=bool(r.get("not_tested", False)))
        for r in (channels.get("power") or [])]
    config.clock_rows = [
        ClockRow(net=r.get("net", ""), tp=r.get("tp", ""),
                 nominal_hz=float(r.get("nominal_hz", 0.0)),
                 ppm=float(r.get("ppm", DEFAULT_CLOCK_PPM)),
                 resource=r.get("resource") or "",
                 not_tested=bool(r.get("not_tested", False)),
                 min_hz=float(r.get("min_hz", 0.0)),
                 max_hz=float(r.get("max_hz", 0.0)))
        for r in (channels.get("clock") or [])]

    rails = (channels.get("rails") or {})
    config.rails = RailsConfig(
        rate_hz=int(rails.get("rate_hz", DEFAULT_RAIL_RATE_HZ)),
        window_ms=int(rails.get("window_ms", DEFAULT_RAIL_WINDOW_MS)),
        arm_lead_ms=int(rails.get("arm_lead_ms", DEFAULT_RAIL_ARM_LEAD_MS)),
        record_only=bool(rails.get("record_only", True)),
        rows=[
            RailRow(rail=r.get("rail", ""),
                    nominal_v=float(r.get("nominal_v", 0.0)),
                    min_v=float(r.get("min_v", 0.0)),
                    max_v=float(r.get("max_v", 0.0)),
                    ai_channel=normalize_ai_channel(r.get("ai_channel")),
                    order=int(r.get("order", 1)),
                    not_tested=bool(r.get("not_tested", False)))
            for r in (rails.get("rows") or [])])

    fixture = data.get("fixture") or {}
    config.fixture = FixtureConfig(
        type=fixture.get("type", FIXTURE_TYPE_ATE),
        port1=fixture.get("port1", "301"),
        port2=fixture.get("port2", "302"),
        probe_pins=int(fixture.get("probe_pins", 96)),
        relay_channel=fixture.get("relay_channel") or "")
    signals = fixture.get("signals") or {}
    for key, sig in config.fixture.signals.items():
        entry = signals.get(key) or {}
        sig.used = bool(entry.get("used", sig.used))
        sig.enabled = bool(entry.get("enabled", sig.enabled))

    peripherals = data.get("peripherals") or {}
    det = peripherals.get("peripheral_detect") or {}
    config.peripherals.peripheral_detect_enabled = bool(
        det.get("enabled", False))
    config.peripherals.wifi = bool(
        (peripherals.get("wifi") or {}).get("declared", False))
    config.peripherals.bt = bool(
        (peripherals.get("bt") or {}).get("declared", False))
    config.peripherals.router = bool(
        (peripherals.get("router") or {}).get("declared", False))
    config.peripherals.dut_console = bool(
        (peripherals.get("dut_console") or {}).get("declared", False))

    config.power_inputs = [
        PowerInputWay(
            key=str(way.get("key") or f"way{index}"),
            label=str(way.get("label") or "Other"),
            net=str(way.get("net") or ""),
            connector=str(way.get("connector") or ""),
            test_point=str(way.get("test_point") or ""),
            volts=float(way.get("volts", 0.0) or 0.0),
            amps=float(way.get("amps", 1.0) or 1.0),
            tier=int(way.get("tier", -1)),
            evidence=str(way.get("evidence") or ""),
            prompt_on=str(way.get("prompt_on") or ""),
            prompt_off=str(way.get("prompt_off") or ""),
            override=str(way.get("override") or ""),
            confirmed=bool(way.get("confirmed", False)),
            primary_slot=int(way.get("primary_slot", 0) or 0),
            ict=bool(way.get("ict", True)),
            fct=bool(way.get("fct", False)),
            connector_source=str(way.get("connector_source") or ""),
            pin=str(way.get("pin") or ""))
        for index, way in enumerate(
            (data.get("power_inputs") or []), start=1)
        if isinstance(way, dict)]

    return config
