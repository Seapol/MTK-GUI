# -*- coding: utf-8 -*-
"""M172: the SPF drawing as an evidence source for more algorithms.

Two sources, two strengths (never guess structure from a PDF):

* a **text SPF** parses fully - net -> member pins, refdes + part
  number, drawing title and pin attributes;
* a **Smart PDF** only builds a name index: a net whose exact token
  never appears in the drawing text is not on the schematic, and a
  refdes that never appears is not placed.

The helpers here are headless (no Qt): node 01 ingests the drawing,
node 02 checks the NET names against it and feeds the pin attributes
into the classification, node 04 takes the SPF member list as the
input-rail evidence, and node 07 reports the BOM reconciliation counts.
"""
from __future__ import annotations

import re
from pathlib import Path

from mtkgui.ict.netparse.spf import SpfParseError, parse_spf

__all__ = [
    "SpfParseError", "auto_generated_nets", "board_name_mismatch",
    "bom_spf_diff", "build_spf_model", "classification_conflicts",
    "netlist_net_names", "pin_type_by_net", "project_assets_dir",
    "read_spf_index", "spf_index_path", "spf_net_names", "strongest_pin_type",
    "text_index_of", "schematic_only_nets", "write_spf_index",
]

#: M174: the PDF name-index cache - one drawing token per line, the
#: first line carries ``#pages=<n>`` (a line count is NOT a page count)
SPF_INDEX_FILE = "spf_index.txt"
SPF_INDEX_PAGES = "#pages="

#: a net / refdes / value token in drawing text (exact-string lookup)
_TOKEN_RE = re.compile(r"[A-Za-z0-9_$.\-\[\]/#]+")

#: pin attribute strength ("the net's strongest member"): a power inlet
#: pin outranks a ground pin, which outranks clock / diff attributes
_PIN_RANK = {
    "POWER": 0, "PWR": 0, "PWR_IN": 0, "POWER_IN": 0,
    "GND": 1, "GROUND": 1,
    "CLOCK": 2, "CLK": 2,
    "DIFF": 3, "DIFFERENTIAL": 3,
}


def text_index_of(text: str) -> set[str]:
    """The exact tokens of a drawing text (the PDF name index)."""
    return set(_TOKEN_RE.findall(text or ""))


def project_assets_dir(values) -> Path | None:
    """M191: the ``assets`` folder of an already-created project workspace.

    ``None`` when the five identity fields do not resolve to an existing
    folder - caching an SPF index never creates the workspace as a side
    effect.
    """
    try:
        from mtkgui import app_paths
        from mtkgui.gui.yamlbuild.project_folder import project_folder_name
        values = values or {}
        saved = str(values.get("assets_folder") or "").strip()
        if saved:
            folder = Path(saved).expanduser()
            return folder if folder.is_dir() else None
        name = project_folder_name(
            str(values.get("product_id") or ""),
            str(values.get("part_number") or ""),
            str(values.get("sw_version") or ""))
        folder = app_paths.projects_dir() / name / "assets"
        return folder if folder.is_dir() else None
    except (OSError, ValueError):
        return None


def spf_index_path(core_id: str, project_dir: Path | None = None) -> Path:
    """M191: the cached PDF name index lives inside the project workspace's
    ``assets`` folder; ``<work>/<core id>`` stays the legacy fallback."""
    if project_dir is not None:
        return Path(project_dir) / SPF_INDEX_FILE
    from mtkgui.app_paths import work_dir
    return work_dir() / str(core_id or "default") / SPF_INDEX_FILE


def write_spf_index(core_id: str, page_count: int, names,
                    project_dir: Path | None = None) -> Path:
    """Cache a PDF's name index so a reload needs no re-extraction."""
    path = spf_index_path(core_id, project_dir)
    path.parent.mkdir(parents=True, exist_ok=True)
    lines = [f"{SPF_INDEX_PAGES}{int(page_count or 0)}"]
    lines.extend(sorted(str(name) for name in names or () if str(name)))
    path.write_text("\n".join(lines) + "\n", encoding="utf-8")
    return path


def read_spf_index(core_id: str,
                   project_dir: Path | None = None) -> tuple[int, set[str]] | None:
    """Read the cached PDF index (None when the cache is missing)."""
    try:
        text = spf_index_path(core_id, project_dir).read_text(encoding="utf-8")
    except OSError:
        return None
    lines = [line.strip() for line in text.splitlines() if line.strip()]
    pages = 0
    if lines and lines[0].startswith(SPF_INDEX_PAGES):
        try:
            pages = int(lines[0][len(SPF_INDEX_PAGES):])
        except ValueError:
            pages = 0
        lines = lines[1:]
    if not lines:
        return None
    return pages, set(lines)


def build_spf_model(text: str, source: str, page_count: int = 0,
                    drawing_title: str = "") -> dict:
    """Build the ``model.imported["spf"]`` payload (M172 §3).

    Args:
        text:          Raw SPF / drawing text (already decoded).
        source:        ``"text"`` or ``"pdf"``.
        page_count:    Extracted PDF page count (PDF only).
        drawing_title: Title-block board name (PDF only; the text SPF
                       carries its own ``[Drawing]`` title).

    Returns:
        The model payload; a PDF carries a name index only.

    Raises:
        SpfParseError: A text SPF without a recognizable section - the
                       caller keeps the import and warns (never fails).
    """
    if source == "pdf":
        return {
            "source": "pdf",
            "drawing_title": str(drawing_title or ""),
            "nets": {},
            "components": [],
            "pin_types": {},
            "text_index": text_index_of(text),
            "page_count": int(page_count or 0),
        }
    data = parse_spf(text)
    return {
        "source": "text",
        "drawing_title": data.drawing_title,
        "nets": {name: list(members) for name, members
                 in data.nets.items()},
        "components": [[ref, part] for ref, part in data.components],
        "pin_types": {name: dict(pins)
                      for name, pins in data.pin_types.items()},
        "page_count": 0,
    }


def strongest_pin_type(pins: dict[str, str] | None) -> str:
    """The strongest pin attribute of one net ("" when none known).

    Ties keep the file order (the first member of that rank wins).
    """
    best = ""
    best_rank = 99
    for attribute in (pins or {}).values():
        text = str(attribute or "").strip().upper()
        rank = _PIN_RANK.get(text, 99)
        if rank < best_rank:
            best, best_rank = text, rank
    return best


def pin_type_by_net(spf: dict | None) -> dict[str, str]:
    """``net -> strongest pin attribute`` from a text-SPF payload."""
    if not spf or spf.get("source") != "text":
        return {}
    strongest: dict[str, str] = {}
    for net, pins in (spf.get("pin_types") or {}).items():
        attribute = strongest_pin_type(pins)
        if attribute:
            strongest[str(net)] = attribute
    return strongest


def spf_net_names(spf: dict | None,
                  net_names=()) -> set[str]:
    """The NET names the drawing knows (M172 §2.1).

    A text SPF knows its ``[Net]`` block; a PDF only answers "does this
    name appear in the drawing text" for the given NET names.
    """
    if not spf:
        return set()
    if spf.get("source") == "text":
        return set(spf.get("nets") or {})
    index = spf.get("text_index") or set()
    return {str(name) for name in net_names if str(name) in index}


def netlist_net_names(net_text: str) -> list[str]:
    """The net names of a raw NET text (file order, ValueError free).

    Returns ``[]`` when the text is not a recognizable netlist - the
    caller treats that as "no NET evidence yet".
    """
    from mtkgui.ict.netparse import parse_netlist_auto

    try:
        return list(parse_netlist_auto(net_text or "").nets)
    except ValueError:
        return []


def auto_generated_nets(net_names, spf_nets) -> list[str]:
    """NET names the drawing does not carry, in NET order.

    Allegro invents random nets for unrouted / auto-generated shapes;
    they are marked Do Not Test (M172 §2.2).
    """
    known = set(spf_nets or ())
    return [str(name) for name in net_names if str(name) not in known]


def schematic_only_nets(spf_nets, net_names) -> list[str]:
    """Schematic nets absent from the NET export, sorted.

    Advisory only - the NET export may be stale (M172 §2.5).
    """
    exported = {str(name) for name in net_names or ()}
    return sorted(str(name) for name in spf_nets or ()
                  if str(name) not in exported)


def _normalized_part(value) -> str:
    """Part-number comparison form: case / separator insensitive."""
    return re.sub(r"[\s\-_]+", "", str(value or "")).upper()


def bom_spf_diff(components, library: dict | None) -> dict:
    """BOM <-> SPF reconciliation (M172 §2.4), advisory only.

    Args:
        components: ``[[refdes, part], ...]`` from the text SPF.
        library:    ``refdes -> {part_number, description}`` (BOM).

    Returns:
        ``{"missing_in_bom": [...], "not_on_schematic": [...],
        "part_mismatch": [{"refdes", "spf", "bom"}, ...]}``.
    """
    schematic: dict[str, str] = {}
    for entry in components or []:
        if isinstance(entry, (list, tuple)) and len(entry) >= 2:
            schematic[str(entry[0])] = str(entry[1] or "")
    library = library or {}
    missing = sorted(ref for ref in schematic if ref not in library)
    not_on_schematic = sorted(ref for ref in library if ref not in schematic)
    mismatch: list[dict] = []
    for ref in sorted(schematic):
        entry = library.get(ref)
        if entry is None:
            continue
        known = entry.get("part_number") if isinstance(entry, dict) \
            else str(entry)
        spf_part = schematic[ref]
        if known and spf_part and \
                _normalized_part(known) != _normalized_part(spf_part):
            mismatch.append({"refdes": ref, "spf": spf_part,
                             "bom": str(known)})
    return {"missing_in_bom": missing,
            "not_on_schematic": not_on_schematic,
            "part_mismatch": mismatch}


def board_name_mismatch(drawing_title: str, core_id: str) -> str:
    """The M172 §2.7 warning line ("" when the drawing agrees).

    The title-block board name must carry the project's Core ID; a
    mismatch is advisory - the operator decides which file is right.
    """
    title = str(drawing_title or "").strip()
    core = str(core_id or "").strip()
    if not title or not core or core in title:
        return ""
    return f"SPF name {title} does not match Core ID {core}"


def classification_conflicts(net_names, pin_by_net) -> list[str]:
    """Log lines for nets the pin attribute reclassified (M172 §2.3).

    The pin attribute is kept and the name suggestion is named, so a
    disagreement is auditable instead of silent.
    """
    from mtkgui.ict.netparse.rules import classify_net

    lines: list[str] = []
    for name in net_names or ():
        attribute = (pin_by_net or {}).get(str(name)) or ""
        if not attribute:
            continue
        by_pin = classify_net(name, spf_pin_type=attribute)
        by_name = classify_net(name)
        if by_pin != by_name:
            lines.append(
                f"net {name}: classified {by_pin} by SPF pin {attribute} "
                f"(name suggested {by_name})")
    return lines
