# -*- coding: utf-8 -*-
"""M175: primary-input suggestions and declaration normalisation.

The owner's rule: node 02 offers ``Primary Input 1/2/3`` per net with
``n/a`` as the default; the algorithm may only *suggest*, the operator
declares.  These helpers are headless (no Qt):

* :func:`suggest_primary_inputs` ranks the parsed power rows with the
  M3 ``input_rail_tier`` evidence and returns at most three hints;
* :func:`normalize_primary_inputs` accepts both the ``{slot: net}`` and
  ``{net: slot}`` shapes and returns ``{slot: net}``.
"""
from __future__ import annotations

__all__ = ["normalize_primary_inputs", "suggest_primary_inputs"]


def suggest_primary_inputs(rows, library: dict | None = None,
                           net_members: dict | None = None) -> list[dict]:
    """Rank the inlet candidates (a hint, never a value).

    Args:
        rows:        The node-02 rows (``V2NetRow``-shaped).
        library:     The BOM library (``refdes -> {part_number, ...}``).
                     Without a BOM there is no evidence, so no suggestion.
        net_members: ``net -> [tokens]`` fallback when a row carries none
                     (the M174 NET merge map).

    Returns:
        ``[{"net", "slot", "reason", "tier"}]`` - at most three, slots
        1..n.  ``slot`` is a suggestion only; nothing is assigned.
    """
    if not library:
        return []
    from mtkgui.gui.yamlbuild.equipment_config import _way_evidence
    from mtkgui.ict.netparse.rules import input_rail_tier

    candidates: list[tuple[int, int, str, list[str]]] = []
    for row in rows or []:
        name = str(getattr(row, "name", "") or "")
        if not name:
            continue
        if str(getattr(row, "category", "") or "") != "Power":
            continue
        members = [str(token) for token in
                   (getattr(row, "members", None) or [])]
        if not members:
            members = [str(token)
                       for token in ((net_members or {}).get(name) or [])]
        if not members:
            continue
        tier = input_rail_tier(members, library)
        if tier < 0:
            continue
        candidates.append((tier, len(members), name, members))
    # strongest tier first, then the shorter member list, then the name
    candidates.sort(key=lambda item: (item[0], item[1], item[2]))
    suggestions: list[dict] = []
    for slot, (tier, _count, name, members) in enumerate(
            candidates[:3], start=1):
        suggestions.append({
            "net": name,
            "slot": slot,
            "reason": _way_evidence(members, library),
            "tier": tier,
        })
    return suggestions


def normalize_primary_inputs(mapping) -> dict[int, str]:
    """``{slot: net}`` from either declaration shape.

    ``{"1": "DC_5V_IN"}`` (wizard / parsed_nets) and
    ``{"DC_5V_IN": 1}`` (hand-edited) both normalise; unknown slots and
    blank nets are dropped.
    """
    if not isinstance(mapping, dict):
        return {}
    slots: dict[int, str] = {}
    for key, value in mapping.items():
        try:
            slot = int(key)
        except (TypeError, ValueError):
            slot = None
        if slot in (1, 2, 3) and isinstance(value, str) and value.strip():
            slots[slot] = value.strip()
            continue
        try:
            slot = int(value)
        except (TypeError, ValueError):
            continue
        if slot in (1, 2, 3) and str(key).strip():
            slots[slot] = str(key).strip()
    return slots
