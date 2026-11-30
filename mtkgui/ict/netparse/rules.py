# -*- coding: utf-8 -*-
"""Net classification rules + user-regex override (item 24, Task 1).

Classification priority (highest -> lowest):

1. Manual single-net override
2. SPF pin attribute (POWER / GND / CLOCK / DIFF pin types)
3. User custom regex (project YAML ``net_classification_rules``)
4. Factory default regex

An EMPTY user regex skips the name matching step for that category -
classification then relies fully on the SPF pin attribute (and the
default regex for the remaining categories still applies; an empty
DEFAULT is treated the same way).  Headless: the Qt dialog lives in
``mtkgui.gui.yamlbuild.net_rules``.
"""
from __future__ import annotations

import re

from .model import (NET_TYPE_CLOCK_SINGLE, NET_TYPE_DIFF_PAIR,
                    NET_TYPE_POWER, NET_TYPE_SIGNAL)

#: M3: frozen base rule-set version (exported in the JSON output as
#: ``rules_version`` and in the ``--export-base`` snapshot)
RULES_VERSION = "2.0"

CATEGORY_POWER = "Power"
CATEGORY_GND = "GND"
CATEGORY_SE_CLOCK = "SE Clock"
CATEGORY_DIFF_PAIR = "Diff Pair"
CATEGORY_SIGNAL = "Signal"

#: the editable rule slots (key -> (label, factory default regex)).
#: GND is a SYSTEM-auto category (no user config entry - core standard
#: 5.2); its default regex stays internal for the GND integrity check.
RULE_SLOTS: tuple[tuple[str, str], ...] = (
    ("power", "Power Nets regex"),
    ("se_clock", "SE Clock Nets regex"),
    ("exclude", "Exclude Parse Nets regex"),
)

DEFAULT_RULES: dict[str, str] = {
    "power": r"^(?!.+INTB)(?:V(DD|CC|IN|OUT|PRE|SYS|BAT|BUS|AUX|CORE|IO|A|D)([0-9_].*)?|[0-9]+([.][0-9]+)?V([0-9A-Z_]*)?|P[35][V_][0-9A-Z_]*|(DCDC|DC)_([0-9]+([.][0-9]+)?V)([0-9A-Z_]*)?|[0-9A-Z_]*V(OUT|REF|SW|PWR|FB)[0-9A-Z_]*|[0-9A-Z_]+_(1V0|1V2|1V5|1V8|2V5|3V3|5V|12V|24V)([0-9A-Z_]*)?)$",
    "gnd": r"^(GND\w*|AGND\w*|DGND\w*|PGND\w*|VSS\w*)$",
    "se_clock": r"^(CLK\w*|OSC\w*|XTAL\w*|MCLK\w*|\d+MH?Z\w*)$",
    # nets matching the Exclude regex NEVER become ICT test objects
    # (differential pairs, Reset / Enable / UART / WAKE / I2C / SPI /
    # JTAG / DBGIF / DATA / ADC buses and Allegro system random
    # numeric names); an EMPTY value disables the exclusion entirely.
    # The differential PAIR DETECTION stays a kernel-internal rule
    # (no user config entry).
    "exclude": (r"(?i)(DIFF|RESET|ENABLE|UART|WAKE|I2C|SPI|JTAG|"
                r"DBGIF|DATA|ADC|_EN(_|$)|_(P|N)$|^\$?N?\d+$)"),
    "diff_pair": r"^\w+_(P|N)$",
}

# SPF pin attribute words -> category (higher priority than regex)
_PIN_TYPE_MAP: dict[str, str] = {
    "POWER": CATEGORY_POWER,
    "PWR": CATEGORY_POWER,
    # M172: inlet pin attributes (``J45.1@PWR_IN``) are Power evidence
    "PWR_IN": CATEGORY_POWER,
    "POWER_IN": CATEGORY_POWER,
    "GND": CATEGORY_GND,
    "GROUND": CATEGORY_GND,
    "CLOCK": CATEGORY_SE_CLOCK,
    "CLK": CATEGORY_SE_CLOCK,
    "DIFF": CATEGORY_DIFF_PAIR,
    "DIFFERENTIAL": CATEGORY_DIFF_PAIR,
}


def pin_type_category(spf_pin_type: str) -> str:
    """The category an SPF pin attribute carries ("" when unknown).

    M172: the single mapping the classification chain and the wizard
    log line share - a pin attribute is schematic STRUCTURE, so it is
    applied before every name rule.
    """
    return _PIN_TYPE_MAP.get(
        (spf_pin_type or "").strip().upper(), "")

#: fixed exclusion patterns for the GPIO candidate extraction (Task 5)
GPIO_EXCLUDE_RE = re.compile(
    r"(RESET|SENSE|FEEDBACK|_EN\b|ENABLE|INT\b|INTERRUPT|ANALOG|"
    r"AGND|DIFF|_P$|_N$|TEST_|TP\d)", re.IGNORECASE)

#: user-rule category -> kernel net type (Step 2 override mapping)
_USER_RULE_TYPES = {
    "power": NET_TYPE_POWER,
    "se_clock": NET_TYPE_CLOCK_SINGLE,
    "diff_pair": NET_TYPE_DIFF_PAIR,
}

#: exclusion reason wording (Exclude Parse Nets regex matches)
EXCLUDED_REASON = "excluded by Exclude Parse Nets regex"

#: Allegro auto-generated system-random net names
SYSTEM_RANDOM_RE = re.compile(r"^\$?N?\d+$")

#: interface / pin-multiplex markers: a name carrying one of these is
#: a reused IO, NOT a chip-control IO (owner decision 2026-10-22).
#: M2 Fix 1/2: the FULL B2 rule-2 protocol token list, word-anchored
#: ``(^|_)`` so ``MIPI_CSI0_RST_B`` / ``EMMC_RST_B`` / ``PCIE_RST_B`` /
#: ``SDA_RST_BUFF`` are determined not-tested, while ``DDR0_CS0``
#: (memory chip-select, owner-confirmed) stays control IO.
PROTOCOL_TOKENS = (
    "I2C", "SCL", "SDA", "SPI", "QSPI", "UART", "TX", "RX", "CAN",
    "USB", "SD", "SDHC", "USDHC", "EMMC", "UFS", "PCIE", "ETH", "ENET",
    "RGMII", "MII", "SGMII", "SAI", "ESAI", "I2S", "PSI5", "MIPI",
    "DBGIF", "JTAG", "SWD", "SWCLK", "TCK", "1588", "TRACE", "PHY",
    "SERDES", "LINK", "SPDIF", "MLB", "SIM",
)
#: mux / reuse indicator TOKENS (M3: table form so an external rule
#: layer can add/remove tokens per run); the compiled MUX_RE is built
#: from this tuple
MUX_TOKENS = ("GPIO", "ALT", "MUX", "IOMUX", "REUSE", "FMUX")


def _word_anchored(tokens) -> re.Pattern:
    """Word-anchored ``(^|_)TOKEN`` matcher for a token tuple."""
    return re.compile(
        r"(^|_)(" + "|".join(tokens) + r")([0-9A-Z_]*)?", re.IGNORECASE)


#: compiled word-anchored protocol matcher (one shared definition)
PROTOCOL_RE = _word_anchored(PROTOCOL_TOKENS)
#: mux / reuse indicators: GPIO token, parenthesised mux marker or an
#: explicit ``_ALT`` / ``_MUX`` / ``_IOMUX`` / ``_REUSE`` / ``_FMUX``
#: suffix (spec M2 Fix 1)
MUX_RE = _word_anchored(MUX_TOKENS)
_PAREN_RE = re.compile(r"\([^)]*\)")
#: FPGA names are also reused-JTAG / interface carriers (M1 kept them
#: out of control IO; preserved here for the same pre-filter)
_CONTROL_IO_INTERFACE_RE = re.compile(
    r"(^|_)(FPGA)([0-9A-Z_]*)?" + "|" + PROTOCOL_RE.pattern,
    re.IGNORECASE)


def protocol_token(name: str) -> str:
    """First protocol token matched in *name* ("" = none).

    Deterministic: the leftmost word-anchored match.
    """
    if not name:
        return ""
    match = PROTOCOL_RE.search(name)
    return match.group(2).upper() if match else ""


# ------------------------------------------------ M3 GND-plane subtypes
#: chassis / earth / metal-frame GND (owner decision 2026-10-22)
_GND_CHASSIS_RE = re.compile(
    r"CHASSIS|EARTH|CHS|FRAME|SHELL|METAL", re.IGNORECASE)
#: shield / screening / cable-braid GND
_GND_SHIELD_RE = re.compile(
    r"SHIELD|SGND|GND_SH|_SH_|_SH$", re.IGNORECASE)


def gnd_sub_class(name: str) -> str:
    """GND-plane subtype: ``chassis`` / ``shield`` / ``pcb`` (default).

    The PCB-plane GND is the DEFAULT reference and ranks FIRST (owner
    decision 2026-10-22).
    """
    if _GND_CHASSIS_RE.search(name):
        return "chassis"
    if _GND_SHIELD_RE.search(name):
        return "shield"
    return "pcb"


# --------------------------------------------- input-rail recognition
# (M3 fix2 2026-10-22: input-path-specific evidence ONLY - beads,
# plain connectors and ordinary diodes are NOT input evidence, output
# rails carry them too)
#: connector / header power pins (``J2.A8`` / ``P1`` / ``CN4`` / ``JN9``)
_CONNECTOR_RE = re.compile(r"^(J|JN|P|CN)[0-9]", re.IGNORECASE)
#: test point (M1 counts it as an externally reachable power pin)
_TP_RE = re.compile(r"^TP[0-9]", re.IGNORECASE)
#: S1 - fuse, refdes prefix exactly ``F<digits>`` (NOT FL / FB)
_FUSE_RE = re.compile(r"^F[0-9]+$", re.IGNORECASE)
#: S2 - power inlet jack ``P<digits>`` / power switch ``SW<digits>``
_POWER_JACK_RE = re.compile(r"^P[0-9]+$", re.IGNORECASE)
_POWER_SWITCH_RE = re.compile(r"^SW[0-9]+$", re.IGNORECASE)
#: M2 - input inductor / common-mode choke ``FL<digits>`` (NOT FB bead)
_FL_RE = re.compile(r"^FL[0-9]+$", re.IGNORECASE)
_IC_RE = re.compile(r"^U[0-9]", re.IGNORECASE)
_DIODE_RE = re.compile(r"^D[0-9]", re.IGNORECASE)
#: M1 - INPUT-side power-device markers in the BOM description.
#: Plain STEP DOWN / VREG / BUCK / LDO / PMIC are explicitly NOT
#: input evidence (their VOUT rails also carry the chip); bare
#: ``LOAD SW`` / ``CURRENT LIMITED`` are output-side current limiters
#: (fix2 acceptance: 96624 VDD_5V, 29420 VCC_TX_5V0) - excluded.
_INPUT_CHIP_RE = re.compile(
    r"USB PD|PWR SW|OR-ING|IDEAL DIODE|CHARGE PUMP|BATTERY CHARGER",
    re.IGNORECASE)
#: M1b - USB-PD current-limited power switch: input-path device even
#: WITHOUT a connector on the net (96317 5V_SDA_PSW = U17 only)
_INPUT_CURR_LTD_PSW_RE = re.compile(
    r"CURRENT[- ]LIMITED.*PWR SW|PWR SW.*CURRENT[- ]LIMITED",
    re.IGNORECASE)
#: S1b - resettable input fuse (polyfuse / poly switch)
_POLYFUSE_RE = re.compile(r"PLY ?SW|POLY|RESETTABLE", re.IGNORECASE)
#: S1a - power-inlet connector (PLUG, or a JACK that is not a SKT
#: output socket)
_INLET_CONN_RE = re.compile(r"PWR", re.IGNORECASE)
_INLET_SOCKET_RE = re.compile(r"SKT", re.IGNORECASE)
#: S2 - rated power switch (``5A@125VAC``), not a tact/config switch
_RATED_SW_RE = re.compile(r"[0-9]\s*A\s*@", re.IGNORECASE)


def _member_refdes(token: str) -> str:
    return token.split(".", 1)[0] if "." in token else token


def _library_text(refdes: str, library: dict | None) -> str:
    """Upper-cased ``part_number + description`` of a library entry."""
    entry = (library or {}).get(refdes)
    if not entry:
        return ""
    info = entry if isinstance(entry, dict) else \
        {"part_number": str(entry), "description": ""}
    return (str(info.get("part_number") or "") + " "
            + str(info.get("description") or "")).upper()


def input_rail_tier(members: list[str], library: dict | None = None) \
        -> int:
    """Input-rail evidence tier (M3 fix2: input-path devices only).

    A board power INLET (barrel jack, USB VBUS, battery, external
    supply connector) entering the power system.  Tiers order the
    ranked rails (strongest source first):

    * 0 (STRONG) - S1 fuse ``F<digits>`` + power-inlet connector
      (description ``PWR PLUG`` / ``PWR JACK`` without ``SKT``) or
      resettable polyfuse; S2 power-inlet jack ``P<digits>``
      (description ``PWR``) or rated power switch ``SW<digits>``
      (``<n>A@`` current rating - tact/config switches excluded);
    * 1 (MEDIUM) - M1 input-side power device (``USB PD`` / ``PWR SW``
      / ``OR-ING`` / ``IDEAL DIODE`` / ``CHARGE PUMP`` / ``BATTERY
      CHARGER``; ``USB PD PHY`` protocol chips excluded) with a
      connector / test-point pin, or a USB-PD current-limited power
      switch even without a connector; M2 connector / test-point pin
      + input inductor ``FL<digits>``;
    * -1 - not an input rail.

    Excluded (NOT evidence): ``FB``/``L`` beads and inductors, plain
    connectors alone, ordinary / TVS diodes (output rails carry them
    too - 96624 VDD_12V_CONN D78, VDD_5V_VBUS_DBG D83), bare ``LOAD
    SW`` / ``CURRENT LIMITED`` switches.
    """
    refdes = [_member_refdes(t) for t in members]
    conn_refs = [r for r in refdes if _CONNECTOR_RE.match(r)]
    conn = bool(conn_refs or any(_TP_RE.match(r) for r in refdes))
    # STRONG - S1: fuse + inlet connector, or resettable polyfuse
    fuse_refs = [r for r in refdes if _FUSE_RE.match(r)]
    if fuse_refs:
        for c in conn_refs:
            text = _library_text(c, library)
            if _INLET_CONN_RE.search(text) and (
                    "PLUG" in text or
                    ("JACK" in text and not _INLET_SOCKET_RE.search(text))):
                return 0
        if any(_POLYFUSE_RE.search(_library_text(f, library))
               for f in fuse_refs):
            return 0
        if not library:
            return 1              # unverified fuse+net: medium tier
    # STRONG - S2: power-inlet jack / rated power switch
    for r in refdes:
        text = _library_text(r, library)
        if _POWER_JACK_RE.match(r) and _INLET_CONN_RE.search(text):
            return 0
        if _POWER_SWITCH_RE.match(r) and _RATED_SW_RE.search(text):
            return 0
    # MEDIUM - M1: input-side power device
    for r in refdes:
        if not _IC_RE.match(r):
            continue
        text = _library_text(r, library)
        if not text:
            continue
        if _INPUT_CURR_LTD_PSW_RE.search(text):
            return 1              # M1b: needs no connector
        if conn and _INPUT_CHIP_RE.search(text):
            if "PHY" in text and not re.search(
                    r"PWR SW|SWITCH|LOAD", text):
                continue          # USB PD PHY = protocol chip, not power
            return 1              # M1a
    # MEDIUM - M2: connector / test point + input inductor FL
    if conn and any(_FL_RE.match(r) for r in refdes):
        return 1
    return -1


def is_input_rail(members: list[str], library: dict | None = None) \
        -> bool:
    """True when :func:`input_rail_tier` recognises an input rail."""
    return input_rail_tier(members, library) >= 0


# ---------------------------------- power-name + control-token conflict
#: control tokens that conflict with a power-form name (M3 PART 3)
_CONTROL_CONFLICT_RE = re.compile(
    r"(^|_)(CTL|EN|ENABLE|RST|RESET|CS|MODE)([0-9A-Z_]*)?$",
    re.IGNORECASE)
#: active-low / negated suffix
_ACTIVE_LOW_RE = re.compile(r"(_B|_N|#)$")
#: voltage token anywhere in the name (``1V8`` / ``5V`` / ``3.3V`` ...)
_VOLT_TOKEN_RE = re.compile(
    r"[0-9]+([.][0-9]+)?V|[0-9]+V|_(1V0|1V2|1V5|1V8|2V5|3V3|5V|12V|24V)",
    re.IGNORECASE)


def is_control_conflict_name(name: str) -> bool:
    """True when a name carries power AND control features at once
    (independent control token + active-low suffix)."""
    if not name:
        return False
    return bool(_CONTROL_CONFLICT_RE.search(name)
                and _ACTIVE_LOW_RE.search(name))


#: device families that resolve a power/control conflict to POWER
_POWER_DEVICE_RE = re.compile(
    r"PMIC|DCDC|BUCK|BOOST|LDO|LOAD SWITCH|POWER SWITCH|POWER DIST|"
    r"HOT[- ]?SWAP|E-FUSE|EFUSE|CHARGE|REGULATOR|BATTERY|SUPPLY",
    re.IGNORECASE)
#: device families that resolve it to a CONTROL signal
_LOGIC_DEVICE_RE = re.compile(
    r"BUFFER|LEVEL SHIFT|ANALOG SWITCH|MUX|MULTIPLEX|TRANSCEIVER|PHY|"
    r"CPLD|FPGA|MCU|PROCESSOR|LOGIC|DRIVER|GATE|INVERTER",
    re.IGNORECASE)


def conflict_device_class(part_number: str, description: str) \
        -> str | None:
    """``power`` / ``logic`` device family of a BOM entry (None unknown).

    Used to resolve a power-name + control-token conflict by
    device-role evidence (owner decision 2026-10-22: never power when
    unresolved).
    """
    text = f"{part_number} {description}".upper()
    if not text.strip():
        return None
    if _POWER_DEVICE_RE.search(text):
        return "power"
    if _LOGIC_DEVICE_RE.search(text):
        return "logic"
    return None


def is_muxed(name: str) -> bool:
    """True when *name* carries a mux / reuse indicator."""
    if not name:
        return False
    if _PAREN_RE.search(name):
        return True
    return bool(MUX_RE.search(name))

#: control-semantic rule tables: anchored TOKENS per rule id + the
#: shared suffix shape (M3: table form so an external layer can remove
#: a token per run).  Active-low / rail suffixes (_B, _N, _3.3V,
#: numeric indices) are accepted after the token.
_CONTROL_IO_TOKENS: dict[str, tuple[tuple[str, ...], str]] = {
    "reset": ((  "RESET", "RST"),
              r"(?:[0-9]*)(?:_?[BN])?(?:[_0-9][0-9A-Z._+#-]*)?$"),
    "enable": (("ENABLE", "EN"),
               r"(?:(?:[0-9][0-9A-Z._+#-]*)|(?:_[0-9A-Z._+#-]+)|[BN])?$"),
    "cs":     (("CSB", "CS_N", "CSN", "CS"),
               r"(?:[0-9]*)(?:_?[ABN])?$"),
    "mode":   (("MODE", "BOOTMOD", "BOOT"),
               r"(?:[0-9_][0-9A-Z._+#-]*)?$"),
}


def build_control_io_rules(removed: tuple[str, ...] = ()) \
        -> tuple[tuple[str, re.Pattern], ...]:
    """Compile the control-IO rules, dropping *removed* tokens.

    A rule whose token list becomes empty is dropped entirely.
    """
    rules = []
    for rule_id, (anchors, suffix) in _CONTROL_IO_TOKENS.items():
        kept = tuple(a for a in anchors if a.upper() not in
                     {t.upper() for t in removed})
        if not kept:
            continue
        rules.append((rule_id, re.compile(
            r"(?:^|_)(?:" + "|".join(kept) + r")" + suffix,
            re.IGNORECASE)))
    return tuple(rules)


_CONTROL_IO_RULES: tuple[tuple[str, re.Pattern], ...] = \
    build_control_io_rules()


def control_io_rule(name: str) -> str:
    """Return the control-IO rule id for *name* ("" = not control IO).

    The carrier precondition: no parenthesized reuse marker
    (``GPIO7(MAC2_RGMII_TXCLK)`` is REUSED) and no interface/mux
    marker.  A plain un-reused GPIO without a control token is NOT
    control IO.
    """
    if not name or "(" in name:
        return ""
    if _CONTROL_IO_INTERFACE_RE.search(name):
        return ""
    for rule_id, pattern in _CONTROL_IO_RULES:
        if pattern.search(name):
            return rule_id
    return ""


def exclude_pattern(rules: dict | None) -> str:
    """The active exclusion pattern: the user's Exclude Parse Nets
    regex when configured, the factory default otherwise; an explicit
    EMPTY user value disables the exclusion entirely."""
    rules = rules or {}
    if "exclude" in rules:
        return (rules.get("exclude") or "").strip()
    return DEFAULT_RULES["exclude"]


def apply_user_rules(name: str, net_type: str,
                     rules: dict | None) -> str:
    """Step 2 user-regex override (user rules > system defaults).

    For every user-configured category (Power / SE Clock / Diff Pair
    - GND is system-auto and never overridden): a non-empty user
    pattern that matches the name re-classifies the net; an explicit
    EMPTY pattern suppresses the kernel's name-based default for that
    category (the net falls to Signal).  Categories without a user
    key keep the kernel classification unchanged.
    """
    rules = rules or {}
    matched_user = False
    for key, net_cls in _USER_RULE_TYPES.items():
        if key not in rules:
            continue
        pattern = (rules.get(key) or "").strip()
        if not pattern:
            continue
        try:
            if re.match(pattern, name):
                return net_cls
        except re.error:
            continue
        matched_user = True     # this category HAS a working pattern
    if not matched_user:
        # explicit-empty categories suppress the kernel name default
        for key, net_cls in _USER_RULE_TYPES.items():
            if key in rules and not (rules.get(key) or "").strip() \
                    and net_type == net_cls:
                return NET_TYPE_SIGNAL
    return net_type


def validate_rules(rules: dict[str, str]) -> list[str]:
    """Pre-save validation of the four regex fields.

    Checks syntax AND catastrophic backtracking risk (nested
    quantifiers such as ``(a+)+`` / ``(a|aa)+``).

    Returns:
        List of human readable error strings (empty = safe to save).
    """
    errors: list[str] = []
    for key, label in RULE_SLOTS:
        pattern = (rules.get(key) or "").strip()
        if not pattern:
            continue                    # empty = skip name matching
        try:
            parsed = re.compile(pattern)
        except re.error as exc:
            errors.append(f"{label}: invalid regex syntax ({exc})")
            continue
        if _has_nested_quantifier(parsed):
            errors.append(
                f"{label}: catastrophic backtracking risk (nested "
                "quantifier) - simplify the pattern")
    return errors


def _has_nested_quantifier(parsed) -> bool:
    """True when a repeated group contains another unbounded repeat
    (the classic catastrophic backtracking shape)."""
    import sre_parse
    if isinstance(parsed, re.Pattern):
        parsed = parsed.pattern and sre_parse.parse(parsed.pattern)
    SUBPATTERN, MAX_REPEAT = sre_parse.SUBPATTERN, sre_parse.MAX_REPEAT

    def walk(nodes, inside_repeat: bool) -> bool:
        for op, av in nodes:
            if op is MAX_REPEAT:
                lo, hi, item = av
                unbounded = hi == sre_parse.MAXREPEAT or hi > 1
                if inside_repeat and unbounded:
                    return True
                if walk(item, inside_repeat or unbounded):
                    return True
            elif op is SUBPATTERN:
                if walk(av[-1], inside_repeat):
                    return True
            elif op is sre_parse.BRANCH:
                for branch in av[1]:
                    if walk(branch, inside_repeat):
                        return True
            elif op is sre_parse.IN:
                if walk(av, inside_repeat):
                    return True
        return False

    try:
        return walk(parsed, False)
    except Exception:                   # pragma: no cover - parse guard
        return False


def classify_net(name: str,
                 spf_pin_type: str = "",
                 rules: dict[str, str] | None = None,
                 manual: str = "") -> str:
    """Classify one net name by the priority chain.

    Args:
        name:         Net name.
        spf_pin_type: SPF pin attribute ("" when unknown).
        rules:        User custom regexes ("" / missing key = skip).
        manual:       Manual single-net override (category name; wins
                      over everything).

    Returns:
        One of Power / GND / SE Clock / Diff Pair / Signal.
    """
    if manual:
        return manual
    pin_category = pin_type_category(spf_pin_type)
    if pin_category:
        return pin_category
    rules = rules or {}
    for key, category in (("power", CATEGORY_POWER),
                          ("gnd", CATEGORY_GND),
                          ("se_clock", CATEGORY_SE_CLOCK),
                          ("signal", CATEGORY_SIGNAL),
                          ("diff_pair", CATEGORY_DIFF_PAIR)):
        if key in rules:
            # item 24 Task 1: an EXPLICITLY EMPTY custom regex skips
            # the name matching entirely for this category (no
            # factory fallback) - classification relies on the SPF
            # pin attribute then
            pattern = (rules.get(key) or "").strip()
            if pattern:
                try:
                    if re.match(pattern, name):
                        return category
                except re.error:
                    continue
        else:
            pattern = DEFAULT_RULES.get(key, "")
            if pattern and re.match(pattern, name):
                return category
    return CATEGORY_SIGNAL
