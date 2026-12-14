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


def _parse_iso(text) -> float | None:
    if not text:
        return None
    try:
        stamp = datetime.fromisoformat(str(text))
    except (ValueError, TypeError):
        return None
    try:
        return stamp.timestamp()
    except (OSError, OverflowError, ValueError):
        # M245: Windows mktime rejects a naive datetime before the epoch
        # ("[Errno 22] Invalid argument").  Attaching the local offset
        # first turns the call into pure arithmetic, so an old saved_at
        # still yields a comparable timestamp instead of crashing the
        # resume strip.
        try:
            return stamp.astimezone().timestamp()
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

    saved_ts = _parse_iso((state or {}).get("saved_at"))
    ignored = ((state or {}).get("ui") or {}).get("ignored_draft") or {}
    newer: list[tuple[Path, dict, float]] = []
    for path, document, mtime in matched:
        if saved_ts is not None and mtime <= saved_ts:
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
