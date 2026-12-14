# -*- coding: utf-8 -*-
"""M187: draft-newer detection for the Yaml Build resume strip (Qt-free)."""
from __future__ import annotations

from datetime import datetime
from pathlib import Path

import yaml

from mtkgui import app_paths
from mtkgui.gui.yamlbuild import steps_v2 as sv


def _flag(value) -> bool:
    """The same boolean parse as ``YamlBuildWizard.ict_on`` / ``fct_on``."""
    return str(value or "").strip().lower() not in ("false", "0", "no")


def _parse_iso(text) -> datetime | None:
    """Parse ``saved_at``; a value without a zone is local wall time."""
    if not text:
        return None
    try:
        return datetime.fromisoformat(str(text))
    except (ValueError, TypeError):
        return None


def _wall(stamp: datetime | None) -> datetime | None:
    """The local wall clock of ``stamp``, never through ``mktime``.

    ``datetime.timestamp`` and ``datetime.astimezone`` both bottom out in
    ``time.mktime``, which on Windows rejects anything before the epoch
    ("[Errno 22] Invalid argument").  Drafts are compared as wall clocks
    instead, so the resume strip keeps working on both platforms (M245).
    """
    if stamp is None:
        return None
    if stamp.tzinfo is not None:
        return stamp.astimezone().replace(tzinfo=None)
    return stamp


def _mtime_wall(mtime: float) -> datetime | None:
    try:
        return datetime.fromtimestamp(mtime)
    except (OSError, OverflowError, ValueError):
        return None


def _station_text(document: dict, station) -> str:
    if station is None:
        return "station not configured"
    station_id = str((station.get("station") or {}).get("id") or "unnamed")
    yb = document.get("yaml_build") or {}
    station_resource = yb.get("station_resource")
    if not isinstance(station_resource, dict):
        return f"station {station_id} match not checked"
    try:
        from mtkgui.gui.yamlbuild.station_resource import parse_station_resource
        from mtkgui import station_config
        plan_station = parse_station_resource(station_resource)
        issues = station_config.check_plan(plan_station, [], station)
    except Exception:                 # noqa: BLE001 - never raise for a draft
        return f"station {station_id} match not checked"
    errors = [i for i in issues if i.severity == "error"]
    if errors:
        return f"station {station_id} mismatch: {len(errors)} errors"
    return f"station {station_id} match OK"


def find_newer_draft(model, state: dict | None = None,
                     station: dict | None = None) -> dict | None:
    """Find a newer matching draft for the model, or None.

    Never raises for a malformed draft; a bad / unrelated candidate is
    simply skipped.
    """
    design = model.get_params("design_input") or {}
    core = str(design.get("product_id")
               or design.get("core_id") or "").strip()
    part = str(design.get("part_number") or "").strip()
    if not core or not part:
        return None

    work = app_paths.work_dir()
    candidates = list((work / core).glob("*_Draft.yaml"))
    drafts_dir = work / "drafts"
    if drafts_dir.is_dir():
        candidates += list(drafts_dir.glob("*_Draft.yaml"))
    # M191: drafts now live inside the per-project workspace folder
    projects = app_paths.projects_dir()
    if projects.is_dir():
        for folder in projects.iterdir():
            if folder.is_dir():
                candidates += list(folder.glob("*_Draft.yaml"))

    matched: list[tuple[Path, dict, float]] = []
    for path in candidates:
        try:
            document = yaml.safe_load(
                path.read_text(encoding="utf-8")) or {}
            plan = document.get("plan") or {}
            doc_core = str(plan.get("core_id")
                           or plan.get("product_id") or "").strip()
            doc_part = str(plan.get("part_number") or "").strip()
            if doc_core != core or doc_part != part:
                continue
            matched.append((path, document, path.stat().st_mtime))
        except (OSError, ValueError, yaml.YAMLError, KeyError):
            continue

    saved_wall = _wall(_parse_iso((state or {}).get("saved_at")))
    ignored = ((state or {}).get("ui") or {}).get("ignored_draft") or {}
    newer: list[tuple[Path, dict, float]] = []
    for path, document, mtime in matched:
        draft_wall = _mtime_wall(mtime)
        if saved_wall is not None and draft_wall is not None and \
                draft_wall <= saved_wall:
            continue
        if ignored.get("path") == str(path) and \
                float(ignored.get("mtime", 0.0)) >= mtime:
            continue
        newer.append((path, document, mtime))

    if not newer:
        return None
    newer.sort(key=lambda item: item[2], reverse=True)
    path, document, mtime = newer[0]

    yb = document.get("yaml_build") or {}
    locks = yb.get("locks") or {}
    checks = sum(1 for key, value in locks.items()
                 if value is True and key in sv.STEP_KEYS)

    ict_on = _flag(design.get("ict_block_enabled"))
    fct_on = _flag(design.get("fct_block_enabled"))
    next_label = "none"
    for key in sv.enabled_step_keys(ict_on, fct_on):
        if locks.get(key) is not True:
            next_label = sv.step_label(key)
            break

    return {
        "path": str(path),
        "mtime": mtime,
        "checks": checks,
        "station_text": _station_text(document, station),
        "next_label": next_label,
    }
