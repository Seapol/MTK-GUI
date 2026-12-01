# -*- coding: utf-8 -*-
"""M178: which file(s) the chosen ICT input route requires.

One source for node 01's own gate and for the page-level module gate,
so the two can never disagree again.
"""

from __future__ import annotations

#: route -> the design_input fields that must be non-empty
ROUTE_FILES: dict[str, tuple[str, ...]] = {
    "files": ("spf_file", "net_file", "bom_file"),
    "excel": ("ict_excel_file",),
    "mtk_sheet": ("ict_mtk_sheet_file",),
}

#: route -> node 01's error text for a missing file
ROUTE_MISSING: dict[str, str] = {
    "files": "SPF, NET and BoM are all required",
    "excel": "ICT Excel Spreadsheet is required",
    "mtk_sheet": "MTK ICT Excel Sheet is required",
}

DEFAULT_ROUTE = "files"


def route_of(params: dict | None) -> str:
    """The route recorded on node 01 (``files`` when absent / unknown)."""
    route = str((params or {}).get("ict_route") or DEFAULT_ROUTE).strip()
    return route if route in ROUTE_FILES else DEFAULT_ROUTE


def missing_route_file(params: dict | None) -> str:
    """Node 01's error text for the current route; ``""`` when satisfied."""
    values = params or {}
    route = route_of(values)
    for name in ROUTE_FILES[route]:
        if not str(values.get(name) or "").strip():
            return ROUTE_MISSING[route]
    return ""
