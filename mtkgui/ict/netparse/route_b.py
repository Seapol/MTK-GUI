# -*- coding: utf-8 -*-
"""Route B importer: parse an ICT Excel ``RESULTS`` sheet into nets.

Headless (no Qt, no ``mtkgui.gui`` imports).  Route B is the
"ICT Excel Spreadsheet" design-input route from node 01.  The workbook
carries the board's ICT measurements instead of an SPF+NET netlist, so
the classification comes from the BLOCK HEADING above each row, not
from the net name.

Contract (v2-4, C5):

* sheet ``RESULTS`` only; column C = net name, column D = reference
  designator / test point; column F of the voltage block is read as
  ``Nominal(V)`` so a Power row carries the workbook's nominal voltage;
  Min/Max are deliberately ignored by node 02;
* classification is read from the block heading (impedance / voltage /
  frequency), never from the net name;
* a clock row is accepted only when column D matches ``TP\\d+\\.\\d+``;
  a crystal designator (``Y1`` / ``Y2`` / ``XTAL…``) is unprobeable and
  is skipped with the named reason
  ``Y-designator is not probeable from MTK``;
* ``GND`` is a single row from the impedance block whose points collapse
  into ``(N points)``; its net name is simply ``GND``;
* ``Other`` is always empty on this route;
* the consistency rule: import the minimum common set of the impedance
  and voltage blocks.  A power net is imported only when both blocks
  carry it; impedance-only rows (PMIC switching nodes) and voltage-only
  rows are dropped with a named reason instead of rejecting the book.
* the "measure at" column keeps whatever the template calls it
  (``Reference Designator`` / ``Impedance Measure at`` /
  ``Voltage Measure at`` / ``CLK Reference Designator``); the value
  columns are still E / F / G.
"""
from __future__ import annotations

import re
from dataclasses import dataclass, field

from .model import (CATEGORY_GND, CATEGORY_OTHER, CATEGORY_POWER,
                    CATEGORY_SE_CLOCK)

RESULTS_SHEET = "RESULTS"
REASON_Y_DESIGNATOR = "Y-designator is not probeable from MTK"
REASON_NO_VOLTAGE_ROW = ("no voltage row - dropped "
                         "(minimum common set)")
REASON_NO_IMPEDANCE_ROW = ("no impedance row - dropped "
                           "(minimum common set)")
REASON_NO_TEST_POINT = "no test point in column D"
REASON_BAD_TEST_POINT = "column D is not a probeable test point"
REASON_TP_ADDED = ("no TP in the sheet - test point added for "
                   "verification")
REASON_ABOVE_COUNTER = ("> 6 MHz - above every counter in the rack; "
                        "kept as a Clock row, no instrument, not tested")
REASON_CLOCK_RANGE = ("clock generator with a frequency range - "
                      "no single clock to test")

#: The U2355A counters stop at 6 MHz; a clock above it cannot be
#: measured by the rack, so it is filed as an Other net instead of a
#: test that can only ever fail.
MAX_COUNTER_HZ = 6_000_000

#: probeable clock test point: ``TP35.1``
_PROBEABLE_TP_RE = re.compile(r"^TP\d+\.\d+$")
#: crystal designator: ``Y1`` / ``Y2`` / ``XTAL…`` (unprobeable)
_CRYSTAL_DESIGNATOR_RE = re.compile(r"^(Y\d+|XTAL)", re.IGNORECASE)
#: GND net name (same matcher as the netlist classifier)
_GND_RE = re.compile(
    r"^(GND|AGND|DGND|PGND|VSS|GROUND)([_\W].*)?$", re.IGNORECASE)
#: one reference designator: ``TP35.1`` / ``Y1`` / ``C471.1``
_REFDES_ONE_RE = re.compile(r"^[A-Za-z]+\d[\d.]*$")
#: separators inside a multi-point cell (``TP1.1, TP14.1`` /
#: ``C471.1 C472.1`` / ``J14.2, J43.3, J47.3``)
_POINT_SPLIT_RE = re.compile(r"[\s,;/+]+")

#: block headings recognised by the importer
_IMPEDANCE_RE = re.compile(r"IMPEDANCE", re.IGNORECASE)
_VOLTAGE_RE = re.compile(r"VOLTAGE", re.IGNORECASE)
_FREQUENCY_RE = re.compile(r"FREQUEN", re.IGNORECASE)


def _norm_header(text) -> str:
    """Header text without spaces / punctuation (``Nominal(V)``)."""
    return re.sub(r"[^a-z0-9]+", "", str(text or "").lower())


def _header_has(row: tuple, index: int, token: str) -> bool:
    return token in _norm_header(_text(row, index))


@dataclass
class RouteBNet:
    """One parsed net on Route B.

    Attributes:
        name:       Net name (column C).
        category:   One of Power / SE Clock / GND / Other.
        block:      Source block heading (impedance / voltage /
                    frequency).
        test_point: Reference designator / test point (column D).
        min_v / nominal / max_v: Measurement limits from the sheet
                    (empty when the block has no such column).
        points:     Collapsed point count (GND nets only; 1 otherwise).
    """

    name: str
    category: str
    block: str
    test_point: str = ""
    min_v: str = ""
    nominal: str = ""
    max_v: str = ""
    points: int = 1
    #: Operator-facing note ("" when the row needs none).  Route B uses
    #: it to flag an added test point and an above-range clock.
    note: str = ""


@dataclass
class RouteBCheck:
    """One structural check reported to the operator's Event Log."""

    name: str
    ok: bool
    detail: str = ""


@dataclass
class RouteBResult:
    """Parsed Route B workbook.

    Attributes:
        nets:       Power / SE Clock / GND nets, in sheet order.
        skipped:    ``(net name, reason)`` for every rejected row.
        gate_ok:    True whenever the book is loadable; Route B never
                    rejects a book over block coverage.
        gate_error: Note about the minimum common set ("" when the two
                    blocks cover the same power nets).
        checks:     Structural checks the importer ran, with pass/fail.
        validation_ok: False when a required block/column or the
                    impedance/voltage gate is missing.
        validation_error: Why the workbook was rejected ("" when OK).
    """

    nets: list[RouteBNet] = field(default_factory=list)
    skipped: list[tuple[str, str]] = field(default_factory=list)
    gate_ok: bool = True
    gate_error: str = ""
    checks: list[RouteBCheck] = field(default_factory=list)
    validation_ok: bool = True
    validation_error: str = ""

    # -- counts ----------------------------------------------------
    def count(self, category: str) -> int:
        return sum(1 for n in self.nets if n.category == category)

    @property
    def gnd_points(self) -> int:
        for net in self.nets:
            if net.category == CATEGORY_GND:
                return net.points
        return 0

    def summary(self) -> str:
        return (f"Power {self.count(CATEGORY_POWER)} · "
                f"SE Clock {self.count(CATEGORY_SE_CLOCK)} · "
                f"GND {self.count(CATEGORY_GND)} · "
                f"Other {self.count(CATEGORY_OTHER)} · "
                f"skipped {len(self.skipped)} rows")


def parse_results_sheet(path: str) -> RouteBResult:
    """Parse one ICT Excel workbook's ``RESULTS`` sheet.

    Args:
        path: Path to the ``.xlsx`` workbook.

    Returns:
        :class:`RouteBResult`.

    Raises:
        ValueError: the workbook has no ``RESULTS`` sheet or cannot be
            opened.
    """
    import openpyxl

    try:
        workbook = openpyxl.load_workbook(path, read_only=True,
                                          data_only=True)
    except Exception as exc:  # noqa: BLE001 - surface a clean error
        raise ValueError(f"cannot open ICT Excel workbook {path!r}: "
                         f"{exc}") from exc
    try:
        # Excel sheet names are case-insensitive for the operator, so a
        # workbook saved as "Results" must import exactly like "RESULTS".
        sheet_name = next((name for name in workbook.sheetnames
                           if name.strip().upper() == RESULTS_SHEET), None)
        if sheet_name is None:
            raise ValueError(
                f"ICT Excel workbook {path!r} has no {RESULTS_SHEET!r} "
                f"sheet (found {workbook.sheetnames})")
        sheet = workbook[sheet_name]
        return _parse_sheet(sheet)
    finally:
        workbook.close()


def _parse_sheet(sheet) -> RouteBResult:
    rows = list(sheet.iter_rows(values_only=True))
    result = RouteBResult()
    _validate_layout(rows, result)
    impedance_power: list[str] = []
    voltage_power: list[str] = []
    voltage_nominal: dict[str, str] = {}
    gnd_points: int = 0

    block = ""              # current block heading
    for row in rows:
        col_b = _text(row, 1)      # TESTS (block heading)
        col_c = _text(row, 2)      # net name
        col_d = _text(row, 3)      # reference designator / test point

        if col_b:
            # a block heading row switches the active block
            block = _block_kind(col_b)
            continue
        if not col_c:
            continue                # empty / separator row
        is_gnd = bool(_GND_RE.match(col_c))
        if not is_gnd and not _is_designator_cell(col_d):
            if block and " " not in col_c.strip():
                # A net name never carries spaces, so this is a data row
                # we cannot probe: report it, never drop it silently.
                # Free text in column C is the block's procedure text.
                reason = (REASON_NO_TEST_POINT if not col_d
                          else REASON_BAD_TEST_POINT)
                result.skipped.append((col_c, reason))
            continue                # procedure / instruction row

        if block == "impedance":
            if is_gnd:
                gnd_points += _count_points(col_d)
                continue
            impedance_power.append(col_c)
            result.nets.append(RouteBNet(
                name=col_c, category=CATEGORY_POWER, block=block,
                test_point=col_d,
                min_v=_text(row, 4)))   # Expected Value (ohm)
        elif block == "voltage":
            voltage_power.append(col_c)
            # The voltage block repeats the impedance power nets; its
            # Nominal(V) is the only value node 02 consumes.  Min/Max
            # stay on node 05 and are deliberately not stored here.
            voltage_nominal[col_c] = _text(row, 5)
        elif block == "frequency":
            nominal = _text(row, 5)
            hz = _to_hz(nominal or _text(row, 4))
            note = ""
            if not hz:
                # Some sheets leave Nominal(Hz) blank and only write the
                # frequency in the part description.
                found = sorted({round(v, 3) for v in _hz_list(col_c)})
                if len(found) == 1:
                    hz = found[0]
                    note = "frequency read from the part description"
                elif len(found) > 1:
                    # a clock generator covering a range: no single
                    # clock to measure
                    result.skipped.append((col_c, REASON_CLOCK_RANGE))
                    continue
            # MTK keeps frequency in kHz everywhere, the sheet is in Hz
            khz = f"{hz / 1000:g}" if hz else nominal
            if hz is not None and hz > MAX_COUNTER_HZ:
                # M213: node 02 classifies by signal kind only.  A
                # single-ended clock stays a Clock no matter how fast it
                # runs; node 04 decides the resource and this one takes
                # none (kept visible, never tested).
                result.nets.append(RouteBNet(
                    name=col_c, category=CATEGORY_SE_CLOCK, block=block,
                    test_point=(col_d if _PROBEABLE_TP_RE.match(col_d)
                                else ""),
                    nominal=khz, min_v=_text(row, 4), max_v=_text(row, 6),
                    note=_join_note(note, REASON_ABOVE_COUNTER)))
            elif _PROBEABLE_TP_RE.match(col_d):
                result.nets.append(RouteBNet(
                    name=col_c, category=CATEGORY_SE_CLOCK, block=block,
                    test_point=col_d, min_v=_text(row, 4),
                    nominal=khz, max_v=_text(row, 6)))
            elif hz is not None and hz > 0:
                # 32.768 kHz RTC / any clock inside the counter range:
                # verification only, so give it a point of its own.
                result.nets.append(RouteBNet(
                    name=col_c, category=CATEGORY_SE_CLOCK, block=block,
                    test_point=_made_up_point(col_d),
                    min_v=_text(row, 4),
                    # a blank Nominal(Hz) is filled from the frequency
                    # we just read, otherwise the test has no criterion
                    nominal=khz,
                    max_v=_text(row, 6),
                    note=_join_note(note, REASON_TP_ADDED)))
            elif _CRYSTAL_DESIGNATOR_RE.match(col_d):
                result.skipped.append((col_c, REASON_Y_DESIGNATOR))
            else:
                result.skipped.append(
                    (col_c, "not probeable from MTK"))

    # The voltage block follows the impedance block in the real workbook,
    # but resolve by name after the loop so row order never matters.
    for net in result.nets:
        if net.category == CATEGORY_POWER and net.block == "impedance":
            net.nominal = voltage_nominal.get(net.name, "")

    # GND collapses into one net (the points come from a single row)
    if gnd_points:
        result.nets.append(RouteBNet(
            name=CATEGORY_GND, category=CATEGORY_GND,
            block="impedance", test_point=f"({gnd_points} points)",
            points=gnd_points))

    # Minimum common set: import only the power nets that both blocks
    # prove.  Impedance-only rows (PMIC switching nodes) and voltage-only
    # rows are dropped with a named reason instead of rejecting the book.
    keep, dropped = _common_set(impedance_power, voltage_power)
    if keep is not None:
        if dropped:
            result.nets = [
                net for net in result.nets
                if net.category != CATEGORY_POWER or net.name in keep]
            result.skipped.extend(dropped)
            result.gate_error = (
                f"minimum common set: {len(keep)} power nets kept, "
                f"{len(dropped)} row(s) dropped")
    result.gate_ok = True
    _validate_result(result)
    return result


def _validate_layout(rows: list[tuple], result: RouteBResult) -> None:
    """Require the three Route B blocks and the columns 02 reads.

    Traditional ICT workbooks always describe static impedance, voltage
    measurements and frequency measurements.  Node 02 only consumes the
    voltage/frequency nominal, but a workbook without those blocks (or
    without the nominal columns) cannot seed the tables and is rejected
    at import time.
    """
    sections = {"impedance": [], "voltage": [], "frequency": []}
    current = ""
    for row in rows:
        heading = _text(row, 1)
        if heading:
            current = _block_kind(heading)
            if current:
                sections[current].append(row)
            continue
        if current:
            sections[current].append(row)

    block_checks = (
        ("impedance", "STATIC IMPEDANCE TEST block"),
        ("voltage", "VOLTAGE MEASUREMENTS block"),
        ("frequency", "FREQUENCY MEASUREMENTS block"),
    )
    for kind, label in block_checks:
        _add_check(result, label, bool(sections[kind]))

    _check_header_any(result, sections["impedance"],
                      "STATIC IMPEDANCE TEST measure-at column",
                      3, _MEASURE_AT_TOKENS)
    _check_header(result, sections["impedance"],
                  "STATIC IMPEDANCE TEST Expected Value column",
                  4, "expectedvalue")
    _check_header_any(result, sections["voltage"],
                      "VOLTAGE MEASUREMENTS measure-at column",
                      3, _MEASURE_AT_TOKENS)
    _check_header(result, sections["voltage"],
                  "VOLTAGE MEASUREMENTS Nominal(V) column",
                  5, "nominal")
    _check_header_any(result, sections["frequency"],
                      "FREQUENCY MEASUREMENTS measure-at column",
                      3, _MEASURE_AT_TOKENS)
    _check_header(result, sections["frequency"],
                  "FREQUENCY MEASUREMENTS Nominal column",
                  5, "nominal")


#: The template calls column D by several names; the importer accepts
#: any of them as the "where do I probe" column.
_MEASURE_AT_TOKENS = ("referencedesignator", "measureat", "testpoint",
                      "clkreferencedesignator")


def _check_header_any(result: RouteBResult, section_rows: list[tuple],
                      name: str, index: int, tokens: tuple[str, ...]) -> None:
    header = _header_row(section_rows)
    found = bool(header) and any(
        _header_has(header, index, token) for token in tokens)
    detail = ""
    if header is None:
        detail = "no header row found"
    elif not found:
        detail = (f"column {chr(ord('A') + index)} is not one of "
                  f"{' / '.join(tokens)}")
    _add_check(result, name, found, detail)


def _check_header(result: RouteBResult, section_rows: list[tuple],
                  name: str, index: int, token: str) -> None:
    header = _header_row(section_rows)
    found = bool(header) and _header_has(header, index, token)
    detail = ""
    if header is None:
        detail = "no header row found"
    elif not found:
        detail = f"column {chr(ord('A') + index)} is not {token}"
    _add_check(result, name, found, detail)


def _header_row(section_rows: list[tuple]):
    """The first row in a block that carries its column labels."""
    for row in section_rows:
        if (_header_has(row, 3, "referencedesignator")
                or _header_has(row, 3, "measureat")):
            return row
    return None


def _add_check(result: RouteBResult, name: str, ok: bool,
               detail: str = "") -> None:
    result.checks.append(RouteBCheck(name=name, ok=bool(ok),
                                     detail=detail))


def _validate_result(result: RouteBResult) -> None:
    """Semantic checks after the rows are parsed."""
    power = result.count(CATEGORY_POWER)
    _add_check(result, "Power net rows", power > 0,
               "" if power else "no Power rows in the impedance block")
    _add_check(result, "Power nets (minimum common set)", result.gate_ok,
               result.gate_error)
    failures = [check for check in result.checks if not check.ok]
    result.validation_ok = not failures
    if failures:
        result.validation_error = (
            "Route B workbook rejected: "
            + "; ".join(
                f"{check.name}"
                + (f" ({check.detail})" if check.detail else "")
                for check in failures))


def _gate(impedance: list[str], voltage: list[str]) -> tuple[bool, str]:
    """Deprecated strict gate; see :func:`_common_set`.

    Kept for callers that still import it, but Route B no longer rejects
    a workbook because the two blocks differ.
    """
    keep, _dropped = _common_set(impedance, voltage)
    if keep is None:
        return True, ""
    return True, ""


def _common_set(impedance: list[str], voltage: list[str]):
    """Minimum common set: import only nets proven by both blocks.

    Hand-built ICT workbooks routinely list a few PMIC switch nodes in
    the impedance block only (a switching node has no meaningful DC
    voltage) and occasionally carry a voltage row with no impedance row.
    MTK therefore imports the intersection:

    * impedance-only rows are dropped with a named reason;
    * voltage-only rows are dropped too, because MTK never powers a rail
      it has not short-checked first.

    Returns ``(keep, dropped)``; *keep* is ``None`` when one of the two
    blocks is empty (nothing can be compared, nothing is dropped), and
    *dropped* is a list of ``(name, reason)`` pairs.
    """
    imp = set(impedance)
    vol = set(voltage)
    if not imp or not vol:
        return None, []
    keep = imp & vol
    dropped: list[tuple[str, str]] = []
    for name in sorted(imp - vol):
        dropped.append((name, REASON_NO_VOLTAGE_ROW))
    for name in sorted(vol - imp):
        dropped.append((name, REASON_NO_IMPEDANCE_ROW))
    return keep, dropped


def _text(row: tuple, index: int) -> str:
    """Cell text at *index* (0-based), whitespace-stripped."""
    if index >= len(row) or row[index] is None:
        return ""
    return str(row[index]).strip()


def _block_kind(heading: str) -> str:
    if _IMPEDANCE_RE.search(heading):
        return "impedance"
    if _VOLTAGE_RE.search(heading):
        return "voltage"
    if _FREQUENCY_RE.search(heading):
        return "frequency"
    return ""


def _split_points(designator: str) -> list[str]:
    """Split a designator cell into individual points.

    ``TP1.1, TP14.1`` -> 2 points; ``TP6.1`` -> 1; empty -> [].
    """
    return [part for part in _POINT_SPLIT_RE.split(designator) if part]


def _is_designator_cell(text: str) -> bool:
    """True when every token in *text* is a reference designator.

    A procedure/instruction row carries free text in column D
    (``1. Add DC 12V ...``) and must not be read as a data row.
    """
    points = _split_points(text)
    return bool(points) and all(_REFDES_ONE_RE.match(p) for p in points)


def _to_hz(text: str) -> float | None:
    """Parse a frequency cell to Hz (``32768`` / ``32.768kHz``)."""
    raw = str(text or "").strip().replace(",", "")
    if not raw:
        return None
    match = re.match(r"^([0-9]*\.?[0-9]+)\s*([kKmMgG]?)(?:Hz)?$", raw)
    if not match:
        return None
    value = float(match.group(1))
    unit = match.group(2).lower()
    scale = {"": 1.0, "k": 1e3, "m": 1e6, "g": 1e9}.get(unit, 1.0)
    return value * scale


def _join_note(*parts: str) -> str:
    return "; ".join(part for part in parts if part)


def _hz_list(text: str) -> list[float]:
    """Every frequency inside a part description (``32.768KHZ``)."""
    out: list[float] = []
    for match in re.finditer(r"([0-9]+(?:\.[0-9]+)?)\s*([kKmMgG]?)Hz",
                             str(text or ""), re.IGNORECASE):
        scale = {"": 1.0, "k": 1e3, "m": 1e6, "g": 1e9}[match.group(2).lower()]
        out.append(float(match.group(1)) * scale)
    return out


def _made_up_point(designator: str) -> str:
    """The point a clock row is measured at when the sheet names none.

    A crystal / clock generator has no TP column entry, yet the rack
    can still measure it: name the pin (``Y5`` -> ``Y5.1``) so the
    operator knows where the nail has to go.
    """
    points = _split_points(designator)
    if not points:
        return "TP-ADD"
    first = points[0]
    if first.upper().startswith(("TP", "CP")):
        return first
    return first if "." in first else first + ".1"


def _count_points(designator: str) -> int:
    """Count the test points in one designator cell.

    ``TP6.1 TP46.1`` -> 2; a single ``TP6.1`` -> 1; empty -> 1.
    """
    if not designator:
        return 1
    return len(_split_points(designator)) or 1
