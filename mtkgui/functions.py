# -*- coding: utf-8 -*-
"""Functions capability tokens (audit ID 24, decision A).

A station advertises a normalized token set (``ICT`` / ``FCT`` /
``FLASH`` / ``REPORTS`` / ``CLOUD``).  A project request must be a
subset of that set; a superset is rejected with the missing tokens and
the reason.  No free-text ``"ICT / FCT / ..."`` strings.
"""
from __future__ import annotations

TOKENS = ("ICT", "FCT", "FLASH", "REPORTS", "CLOUD")

_ALIASES = {
    "ict": "ICT", "in-circuit": "ICT", "in circuit": "ICT",
    "fct": "FCT", "functional": "FCT", "function": "FCT",
    "flash": "FLASH", "firmware": "FLASH", "burn": "FLASH",
    "report": "REPORTS", "reports": "REPORTS", "reporting": "REPORTS",
    "cloud": "CLOUD", "sharepoint": "CLOUD", "upload": "CLOUD",
}


def normalize_functions(value) -> list[str]:
    """Free text / list -> ordered unique canonical tokens."""
    if value is None:
        return []
    if isinstance(value, str):
        raw = [part for part in value.replace("/", ",").split(",")]
    else:
        raw = list(value)
    out: list[str] = []
    unknown: list[str] = []
    for item in raw:
        key = str(item or "").strip().lower()
        token = _ALIASES.get(key) or _ALIASES.get(
            key.replace("-", " ")) or (key.upper() if key else "")
        if not token:
            continue
        if token not in TOKENS:
            unknown.append(str(item).strip())
            continue
        if token not in out:
            out.append(token)
    if unknown:
        raise ValueError("unknown Functions token(s): "
                         + ", ".join(sorted(set(unknown))))
    return out


def station_functions(equipment: dict, console: list | None = None) -> list[str]:
    """Capabilities the configured station can actually provide."""
    eq = equipment or {}
    tokens: list[str] = []
    if eq.get("daq973a") and eq.get("u2355a"):
        tokens.append("ICT")
    if console:
        tokens.append("FCT")
        tokens.append("FLASH")
    # a station with any instrument can always produce reports / upload
    if eq:
        tokens.extend(("REPORTS", "CLOUD"))
    return tokens


def project_functions(project: dict) -> list[str]:
    """Explicit ``project.functions`` or derive from the workflow."""
    project = project or {}
    explicit = (project.get("project") or {}).get("functions")
    if explicit:
        return normalize_functions(explicit)
    tokens: list[str] = []
    tw = project.get("test_workflow") or {}
    flow = tw.get("overall_flow") or []
    for stage in flow:
        if not isinstance(stage, dict) or not stage.get("enable", True):
            continue
        name = str(stage.get("stage") or "").lower()
        if "ict" in name:
            tokens.append("ICT")
        if "fct" in name:
            tokens.append("FCT")
        if any(word in name for word in ("flash", "fat", "oobe", "firmware")):
            tokens.append("FLASH")
    if tw.get("ict_test_cases"):
        tokens.append("ICT")
    if tw.get("fct_test_cases") or tw.get("fct_steps"):
        tokens.append("FCT")
    if tw.get("report") or tw.get("reports"):
        tokens.append("REPORTS")
    if project.get("sharepoint") or project.get("upload"):
        tokens.append("CLOUD")
    # keep deterministic canonical order
    return [token for token in TOKENS if token in set(tokens)]


def validate_project(project: dict, station: dict) -> list[str]:
    """Return human-readable errors (empty list = allowed)."""
    station = station or {}
    caps = station.get("capabilities") or {}
    have = caps.get("functions")
    if have:
        have = normalize_functions(have)
    else:
        have = station_functions(station.get("equipment") or {},
                                 station.get("console") or [])
    want = project_functions(project)
    missing = [token for token in want if token not in have]
    if not missing:
        return []
    return [
        "Project Functions request exceeds this station's capability: "
        f"missing {', '.join(missing)}. Station provides "
        f"{', '.join(have) or '(none)'}.",
        "Fix: add the missing instrument / console capability to the "
        "station file, or remove the unsupported stage from the project.",
    ]
