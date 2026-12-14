# -*- coding: utf-8 -*-
"""Console appendix renderer for the DUT certificate (M80-F / M247).

The PDF appendix is a terminal replay: ANSI SGR colours, DEC box-drawing
characters, carriage-return AND backspace progress frames, hard-wrapped
into one black monospace cell.  The module is Qt-free so the pipeline is
unit-testable.

M247 - the compaction is content-driven, not product-driven.  Every rule
below works on any terminal transcript, in this order:

1. terminal semantics - ``\\r`` rewrites the line, ``\\b`` deletes the
   previous character (the "erase and reprint" progress idiom), ANSI /
   DEC / OSC sequences are decoded or dropped;
2. trailing blanks are trimmed and a run of blank lines becomes one;
3. a run of identical lines becomes one line plus ``(xN)``;
4. a block of ``>= MIN_BLOCK`` lines that repeats a block already shown
   becomes a single ``[+N lines repeated: "..."]`` marker.

Nothing here knows about a product, a test suite or a file name: the
rules only look at the transcript itself.

``mtkgui/engine/fct_test_runner.strip_ansi`` is deliberately NOT reused: it
rewrites ``\\r`` to ``\\n`` for the message matcher and must stay untouched
(the renderer therefore has its own pipeline).

No ANSI => no colour: plain text renders the default grey on black.
"""
from __future__ import annotations

import html as _html
import re

from .ansi import AnsiDecoder

#: default appendix colours (console look on white paper)
DEFAULT_FG = "#e6e6e6"
DEFAULT_BG = "#000000"

#: measured A4 appendix capacity (M80-F §0, re-measured in M247): the
#: appendix is emitted one table row per line with no cell padding, so an
#: 8 px monospace line is ~11.2 px high in a 1046 px body - 90 lines per
#: page leave room for the section heading and never reach the page edge.
APPENDIX_MAX_PAGES = 10
APPENDIX_LINES_PER_PAGE = 90
APPENDIX_MAX_LINES = APPENDIX_MAX_PAGES * APPENDIX_LINES_PER_PAGE

#: verdict words that survive an over-budget excerpt (M247 rule 5)
PASS_KEYWORDS = ("PASS",)
FAIL_KEYWORDS = ("FAIL", "ERROR", "TIMEOUT", "EXCEPTION")
VERDICT_KEYWORDS = PASS_KEYWORDS + FAIL_KEYWORDS

#: ANSI-like greens / reds, contrast-guarded on the black cell
PASS_COLOUR = "#00cd00"
FAIL_COLOUR = "#ff0000"

#: compaction thresholds (lines)
MIN_REPEAT_BLOCK = 12
MAX_REPEAT_BLOCK = 400
MAX_BLOCK_SCAN_LINES = 20000
MAX_BLOCK_CANDIDATES = 32

#: DEC special-graphics (``ESC ( 0``) -> real box-drawing characters
_DEC_GRAPHICS = {
    "l": "\u250c", "q": "\u2500", "k": "\u2510", "x": "\u2502",
    "m": "\u2514", "j": "\u2518", "t": "\u251c", "u": "\u2524",
    "v": "\u2534", "w": "\u252c", "n": "\u253c", "a": "\u2592",
    "~": "\u00b7", "`": "\u25c6", "f": "\u00b0", "g": "\u00b1",
}

#: OSC (window title ...) with a bounded body; BEL or ST terminated
_OSC_RE = re.compile("\x1b\\][^\x07\x1b]{0,4096}(?:\x07|\x1b\\\\)")
#: every CSI sequence (SGR included - the sanitized form is plain text)
_CSI_RE = re.compile("\x1b\\[[0-?]*[ -/]*[@-~]")

#: tab stop used when replaying the transcript
_TAB = 8

#: one rendered glyph: ``(character, SGR attributes)``
Cell = tuple


# -------------------------------------------------------------- replay
def _translate_dec(text: str) -> str:
    """Map DEC special-graphics characters to real box-drawing glyphs."""
    out: list[str] = []
    dec = False
    index = 0
    while index < len(text):
        if text.startswith("\x1b(0", index):
            dec = True
            index += 3
            continue
        if text.startswith("\x1b(B", index):
            dec = False
            index += 3
            continue
        char = text[index]
        out.append(_DEC_GRAPHICS.get(char, char) if dec else char)
        index += 1
    return "".join(out)


def _replay(text, expand_tabs: bool = False) -> list[list[Cell]]:
    """Decode the transcript into replayed lines of ``(char, attrs)``.

    ``\\r`` rewrites the current line from column 0 and ``\\b`` deletes the
    character before the cursor - the two idioms every progress printer
    uses, whether it reprints a whole status line or erases a short field
    with backspaces.
    """
    text = _translate_dec(str(text or ""))
    text = _OSC_RE.sub("", text)
    text = re.sub("\ufffd+", "\ufffd", text)
    text = text.replace("\r\n", "\n")
    decoder = AnsiDecoder()
    lines: list[list[Cell]] = [[]]
    for chunk, attrs in decoder.feed(text.encode("utf-8", "replace")):
        for char in chunk:
            if char == "\r":
                lines[-1] = []
            elif char == "\n":
                lines.append([])
            elif char == "\b":
                if lines[-1]:
                    lines[-1].pop()
            elif char == "\t":
                if expand_tabs:
                    lines[-1].extend([(" ", dict(attrs))] * _TAB)
                else:
                    lines[-1].append(("\t", dict(attrs)))
            elif char < " " or char == "\x7f":
                continue                      # other C0 controls print nothing
            else:
                lines[-1].append((char, dict(attrs)))
    return lines


def _plain(line: list[Cell]) -> str:
    return "".join(char for char, _attrs in line)


def _rstrip(line: list[Cell]) -> list[Cell]:
    end = len(line)
    while end and not line[end - 1][0].strip():
        end -= 1
    return line[:end]


def sanitize(text: str) -> str:
    """ANSI/DEC/OSC scrub with CR + BS replay - the plain ASCII form."""
    return "\n".join(_plain(line) for line in _replay(text))


# ------------------------------------------------------------ compaction
def _annotate(text: str) -> list[Cell]:
    """One synthetic ``[...]`` line: italic + dim, never mistakable for log."""
    return [(char, {"italic": True, "dim": True}) for char in text]


def _collapse(lines: list[list[Cell]]) -> list[list[Cell]]:
    """Trim, fold blank runs to one line, fold identical runs to ``(xN)``."""
    out: list[list[Cell]] = []
    pending: list[Cell] | None = None
    pending_text = ""
    pending_run = 0
    blank = 0

    def flush() -> None:
        nonlocal pending, pending_run
        if pending is None:
            return
        if pending_run > 1:
            out.append(list(pending) + _annotate(f"  (x{pending_run})"))
        else:
            out.append(pending)
        pending = None
        pending_run = 0

    for line in lines:
        line = _rstrip(line)
        text = _plain(line)
        if not text.strip():
            flush()
            blank += 1
            if blank == 1 and out:
                out.append([])
            continue
        blank = 0
        if pending is not None and text == pending_text:
            pending_run += 1
            continue
        flush()
        pending, pending_text, pending_run = line, text, 1
    flush()
    while out and not _plain(out[-1]).strip():
        out.pop()
    return out


def _repeat_marker(count: int, first_line: str) -> str:
    head = " ".join(first_line.split()).replace('"', "'")[:56]
    return f'[+{count} lines repeated: "{head}"]'


def _fold_blocks(lines: list[list[Cell]]) -> list[list[Cell]]:
    """Fold a block of lines that repeats an earlier block into one marker."""
    if len(lines) > MAX_BLOCK_SCAN_LINES:
        return list(lines)
    keys = [_plain(line) for line in lines]
    index: dict[str, list[int]] = {}
    for position, key in enumerate(keys):
        if key.strip():
            index.setdefault(key, []).append(position)

    out: list[list[Cell]] = []
    position = 0
    while position < len(lines):
        best = 0
        candidates = [at for at in index.get(keys[position], ())
                      if at < position]
        for earlier in reversed(candidates[-MAX_BLOCK_CANDIDATES:]):
            length = 0
            while (length < MAX_REPEAT_BLOCK
                   and position + length < len(lines)
                   and earlier + length < position
                   and keys[position + length] == keys[earlier + length]):
                length += 1
            if length > best:
                best = length
                if best == MAX_REPEAT_BLOCK:
                    break
        if best >= MIN_REPEAT_BLOCK:
            out.append(_annotate(_repeat_marker(best, keys[position])))
            position += best
        else:
            out.append(lines[position])
            position += 1
    return out


def _compact(lines: list[list[Cell]]) -> list[list[Cell]]:
    return _fold_blocks(_collapse(lines))


def compact(text: str) -> str:
    """Plain text after the full M247 compaction pipeline."""
    return "\n".join(_plain(line) for line in _compact(_replay(text)))


# ------------------------------------------------------------- rendering
def _blend(color_a: str, color_b: str, ratio: float) -> str:
    """Blend two hex colours (weight of *color_b*), the console rule."""
    a = color_a.lstrip("#")
    b = color_b.lstrip("#")
    out = []
    for index in (0, 2, 4):
        va = int(a[index:index + 2], 16)
        vb = int(b[index:index + 2], 16)
        out.append(int(va * (1 - ratio) + vb * ratio))
    return f"#{out[0]:02x}{out[1]:02x}{out[2]:02x}"


def _colours(attrs: dict) -> tuple[str, str]:
    """``(fg, bg)`` after reverse and dim, before the contrast guard."""
    fg = attrs.get("fg") or DEFAULT_FG
    bg = attrs.get("bg") or DEFAULT_BG
    if attrs.get("reverse"):
        fg, bg = bg, fg
    if attrs.get("dim"):
        fg = _blend(fg, bg, 0.5)
    return fg, bg


# ------------------------------------------------------- contrast guard
def _linear(channel: str) -> float:
    value = int(channel, 16) / 255.0
    return value / 12.92 if value <= 0.04045 else ((value + 0.055) / 1.055) ** 2.4


def luminance(hex_colour) -> float:
    """WCAG relative luminance of ``#rrggbb``."""
    colour = str(hex_colour or "").lstrip("#")
    if len(colour) != 6:
        return 0.0
    return (0.2126 * _linear(colour[0:2])
            + 0.7152 * _linear(colour[2:4])
            + 0.0722 * _linear(colour[4:6]))


def contrast(a, b) -> float:
    """WCAG contrast ratio between two ``#rrggbb`` colours."""
    first, second = luminance(a), luminance(b)
    high, low = max(first, second), min(first, second)
    return (high + 0.05) / (low + 0.05)


def ensure_contrast(fg, bg, target=4.5) -> str:
    """Blend *fg* toward white (dark bg) / black (light bg) until *target*.

    The hue direction is preserved - the glyph gets lighter (or darker) on
    its own background instead of being replaced by a fixed colour.
    """
    if contrast(fg, bg) >= target:
        return fg
    # blend toward whichever extreme this background can actually reach:
    # mid-grey backgrounds (luminance 0.21) cannot reach 4.5 toward white
    toward = ("#ffffff" if contrast("#ffffff", bg) >= contrast("#000000", bg)
              else "#000000")
    low, high = 0.0, 1.0
    for _ in range(12):
        mid = (low + high) / 2.0
        if contrast(_blend(fg, toward, mid), bg) >= target:
            high = mid
        else:
            low = mid
    candidate = _blend(fg, toward, high)
    # 8-bit rounding can drop a hair below the target - the extreme end is
    # the maximum this background allows, so use it only then
    return candidate if contrast(candidate, bg) >= target else toward


def _css(attrs: dict) -> str:
    """Inline CSS for one attribute run (palette fixed by the theme)."""
    fg, bg = _colours(attrs)
    fg = ensure_contrast(fg, bg, 3.0 if attrs.get("dim") else 4.5)
    rules = [f"color:{fg}"]
    if bg != DEFAULT_BG:
        rules.append(f"background-color:{bg}")
    if attrs.get("bold"):
        rules.append("font-weight:700")
    if attrs.get("italic"):
        rules.append("font-style:italic")
    if attrs.get("underline"):
        rules.append("text-decoration:underline")
    return "; ".join(rules)


def _spans_html(line: list[Cell]) -> str:
    """The coloured span runs of ONE display line (no trailing ``<br>``)."""
    out: list[str] = []
    run_css: str | None = None
    run_text: list[str] = []

    def flush():
        nonlocal run_css, run_text
        if run_text:
            out.append(f"<span style=\"{run_css}\">" + "".join(run_text)
                       + "</span>")
            run_text = []

    for char, attrs in line:
        css = _css(attrs)
        if css != run_css:
            flush()
            run_css = css
        run_text.append("&nbsp;" if char == " " else _html.escape(char))
    flush()
    return "".join(out)


def _body_html(lines: list[list[Cell]], wrap: int) -> str:
    """The ``<br>``-separated span runs for *lines* (no table wrapper)."""
    out: list[str] = []
    for line in lines:
        if not line:
            out.append("<br>")
            continue
        for start in range(0, len(line), max(1, wrap)):
            out.append(_spans_html(line[start:start + wrap]) + "<br>")
    return "".join(out)


_CELL_STYLE = "font-family:Menlo,Consolas,monospace; font-size:8px"


def _row_html(lines: list[list[Cell]], wrap: int) -> str:
    return (f"<tr><td bgcolor='#000000' style=\"{_CELL_STYLE}\">"
            + _body_html(lines, wrap) + "</td></tr>")


def _table_html(lines: list[list[Cell]], wrap: int) -> str:
    """One black monospace table cell holding *lines*."""
    return ("<table width='100%' cellspacing='0' cellpadding='4'>"
            + _row_html(lines, wrap) + "</table>")


#: Qt honours CSS page-break-before on a block element (empty paragraph)
PAGE_BREAK_HTML = "<p style='page-break-before:always'></p>"
_PAGE_BREAK = PAGE_BREAK_HTML


def _line_rows_html(lines: list[list[Cell]], wrap: int) -> str:
    """One table ROW per display line.

    A table row taller than a page is split by Qt, and the continuation is
    painted without the cell background (the background is filled once, at
    the row origin), which put a bare white log line above the black block
    at the top of every appendix page.  With one row per display line a
    page break always falls BETWEEN rows: nothing is split, every line
    keeps its black background, and Qt never leaves a blank page behind.
    """
    rows: list[str] = []
    for line in lines:
        if not line:
            rows.append(f"<tr><td bgcolor='#000000' "
                        f"style=\"{_CELL_STYLE}\">&nbsp;</td></tr>")
            continue
        for start in range(0, len(line), max(1, wrap)):
            piece = _spans_html(line[start:start + wrap])
            rows.append(f"<tr><td bgcolor='#000000' style=\"{_CELL_STYLE}\">"
                        + (piece or "&nbsp;") + "</td></tr>")
    return "".join(rows)


def _cells_html(lines: list[list[Cell]], wrap: int,
                paged: bool = False,
                break_first: bool = False) -> str:
    """Appendix body; ``paged`` emits one row per line (print appendix)."""
    if not paged:
        return _table_html(lines, wrap)
    return ((_PAGE_BREAK if break_first else "")
            + "<table width='100%' cellspacing='0' cellpadding='0'>"
            + _line_rows_html(lines, wrap) + "</table>")


def _cells(text: str, compacted: bool = True) -> list[list[Cell]]:
    lines = _replay(text, expand_tabs=True)
    return _compact(lines) if compacted else lines


def render_html(text: str, wrap: int = 110, compacted: bool = True,
                paged: bool = False, break_first: bool = False) -> str:
    """The transcript as black monospace table cell(s).

    ``paged`` emits one table row per display line so a page break can
    never split a row (the PDF appendix); without it the whole transcript
    is one cell (the console window).  ``break_first`` starts a new page
    before the table.
    """
    return _cells_html(_cells(text, compacted), wrap, paged, break_first)


def wrapped_lines(text: str, wrap: int = 110, compacted: bool = True) -> int:
    """Number of A4 appendix lines this transcript needs.

    A trailing newline does not add a page line (the transcript ends
    where the last printed line ends).
    """
    lines = _cells(text, compacted)
    if len(lines) > 1 and not lines[-1]:
        lines = lines[:-1]
    total = 0
    for line in lines:
        total += max(1, -(-len(line) // max(1, wrap)))
    return total


# -------------------------------------------------------------- excerpt
def _omitted_marker(count: int) -> list[Cell]:
    return _annotate(f"[\u2026 {count} lines omitted \u2026]")


def _verdict_cells(text: str, keywords: tuple = VERDICT_KEYWORDS) -> list[Cell]:
    """One plain line coloured by verdict word (green pass / red the rest)."""
    spans: list[tuple[int, int, str]] = []
    lowered = text.lower()
    for keyword in keywords:
        if not keyword:
            continue
        colour = (PASS_COLOUR if keyword.upper() in PASS_KEYWORDS
                  else FAIL_COLOUR)
        start = 0
        while True:
            found = lowered.find(keyword.lower(), start)
            if found < 0:
                break
            spans.append((found, found + len(keyword), colour))
            start = found + len(keyword)
    cells: list[Cell] = []
    for position, char in enumerate(text):
        colour = None
        for start, end, span_colour in spans:
            if start <= position < end:
                colour = span_colour
                break
        cells.append((char, {"fg": colour, "bold": True} if colour else {}))
    return cells


def _windows(hits: list[int], radius: int, total: int) -> list[tuple[int, int]]:
    merged: list[tuple[int, int]] = []
    for hit in hits:
        start = max(0, hit - radius)
        end = min(total - 1, hit + radius)
        if merged and start <= merged[-1][1] + 1:
            merged[-1] = (merged[-1][0], max(merged[-1][1], end))
        else:
            merged.append((start, end))
    return merged


def _window_cost(windows: list[tuple[int, int]], total: int) -> int:
    cost = sum(end - start + 1 for start, end in windows)
    if windows:
        cost += 1 if windows[0][0] > 0 else 0
        cost += 1 if windows[-1][1] < total - 1 else 0
        cost += max(0, len(windows) - 1)
    return cost


def build_excerpt(text: str, budget: int = APPENDIX_MAX_LINES,
                  radii: tuple = (20, 10, 5, 2, 0)) -> tuple:
    """Verdict-context excerpt of an over-budget transcript.

    Returns ``(lines, kept, total)`` - ``lines`` is the cell list including
    the ``[… N lines omitted …]`` markers, ``kept`` the number of real
    transcript lines it shows and ``total`` the compacted line count.
    """
    lines = _cells(text, True)
    total = len(lines)
    if total <= budget:
        return lines, total, total
    plain = [_plain(line) for line in lines]
    hits = [index for index, line in enumerate(plain)
            if any(keyword and keyword.lower() in line.lower()
                   for keyword in VERDICT_KEYWORDS)]
    chosen: list[tuple[int, int]] = []
    for radius in radii:
        windows = _windows(hits, radius, total) if hits else []
        if windows and _window_cost(windows, total) <= budget:
            chosen = windows
            break
    if not chosen:
        # no verdict word at all (or even radius 0 does not fit): keep the
        # opening lines - the caller still points at the full dump
        keep = max(1, budget - 1)
        chosen = [(0, min(keep, total) - 1)]

    out: list[list[Cell]] = []
    kept = 0
    cursor = 0
    for start, end in chosen:
        if start > cursor:
            out.append(_omitted_marker(start - cursor))
        for index in range(start, end + 1):
            out.append(_verdict_cells(plain[index]))
            kept += 1
        cursor = end + 1
    if cursor < total:
        out.append(_omitted_marker(total - cursor))
    return out[:budget], kept, total


def excerpt_html(text: str, budget: int = APPENDIX_MAX_LINES,
                 wrap: int = 110, dump_name: str = "",
                 paged: bool = True, break_first: bool = False) -> str:
    """Appendix for an over-budget transcript: verdict context + a note."""
    lines, kept, total = build_excerpt(text, budget)
    raw = len(sanitize(text).splitlines())
    note = (f"<p><small>Console excerpt: {int(kept)} of {int(total)} "
            f"compact lines (verdict context). Full ASCII transcript: "
            f"{_html.escape(dump_name or 'console_log.txt')} "
            f"({int(raw)} raw lines).</small></p>")
    return (_cells_html(lines, wrap, paged, break_first) + note)


__all__ = [
    "APPENDIX_LINES_PER_PAGE",
    "APPENDIX_MAX_LINES",
    "APPENDIX_MAX_PAGES",
    "DEFAULT_BG",
    "DEFAULT_FG",
    "FAIL_KEYWORDS",
    "PASS_KEYWORDS",
    "PAGE_BREAK_HTML",
    "VERDICT_KEYWORDS",
    "build_excerpt",
    "compact",
    "contrast",
    "ensure_contrast",
    "excerpt_html",
    "luminance",
    "render_html",
    "sanitize",
    "wrapped_lines",
]