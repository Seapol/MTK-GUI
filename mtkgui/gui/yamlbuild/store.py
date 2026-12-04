# -*- coding: utf-8 -*-
"""Persistence of the Yaml Build model state (V4.0 rule 六-3).

All module parameters and Enable states survive GUI restarts and page
switches.  The store is a single JSON file under the station work
directory (``work_dir()/state/yamlbuild_state.json`` - never the package
``config`` tree, which a frozen upgrade replaces), keyed by the project
identity (Design Input product/part) so multiple tenant projects never
overwrite each other (multi-tenant isolation, rule 六-2).
"""

from __future__ import annotations

import json
from pathlib import Path

from mtkgui import app_paths

STATE_DIR = app_paths.work_dir() / "state"
STATE_FILE = STATE_DIR / "yamlbuild_state.json"


def forget_project_state(project_key: str) -> bool:
    """Drop one project's draft state (Close Yaml).

    The draft store is restart-safe on purpose, but it must not resurrect
    a project the operator closed: without this, Close Yaml wiped the
    model and the next launch reloaded the old draft from disk.

    Args:
        project_key: Project identity (model.project_key()).

    Returns:
        True when the entry is gone (or was never there); False on a
        write failure - persistence never breaks the GUI.
    """
    try:
        if not STATE_FILE.is_file():
            return True
        data = json.loads(STATE_FILE.read_text(encoding="utf-8")) or {}
        projects = data.get("projects") or {}
        if project_key in projects:
            projects.pop(project_key, None)
            STATE_FILE.write_text(
                json.dumps(data, indent=2, ensure_ascii=False),
                encoding="utf-8")
        return True
    except (OSError, ValueError):
        return False


def load_project_state(project_key: str) -> dict | None:
    """Load one project's persisted model state.

    Args:
        project_key: Project identity (model.project_key()).

    Returns:
        The stored state dict, or None when absent / unreadable.
    """
    try:
        if not STATE_FILE.is_file():
            return None
        data = json.loads(
            STATE_FILE.read_text(encoding="utf-8"))
        entry = (data.get("projects") or {}).get(project_key)
        return entry if isinstance(entry, dict) else None
    except (OSError, ValueError):
        return None  # silent fallback: a broken store keeps defaults


def save_project_state(project_key: str, state: dict) -> bool:
    """Persist one project's model state (merge into the store).

    Args:
        project_key: Project identity.
        state:       Model state (model.to_dict()).

    Returns:
        True on success; False (silently) when writing failed - the
        GUI must never break because persistence did.
    """
    try:
        STATE_DIR.mkdir(parents=True, exist_ok=True)
        data = {"projects": {}}
        if STATE_FILE.is_file():
            try:
                data = json.loads(
                    STATE_FILE.read_text(encoding="utf-8")) or data
            except ValueError:
                data = {"projects": {}}
        projects = data.setdefault("projects", {})
        existing = projects.get(project_key) or {}
        entry = dict(state)
        entry["project_key"] = project_key
        # M187: keep the UI section (e.g. the ignored resume draft) across
        # model-state saves, which only replace the model fields.
        if isinstance(existing.get("ui"), dict):
            entry["ui"] = existing["ui"]
        projects[project_key] = entry
        STATE_FILE.write_text(
            json.dumps(data, indent=2, ensure_ascii=False),
            encoding="utf-8")
        return True
    except OSError:
        return False


def set_resume_ignored(project_key: str, path: str, mtime: float) -> bool:
    """Record the draft the operator chose to ignore for now (M187).

    The record lives under the project's ``ui`` section so a later model
    save (which only replaces model fields) keeps it.  Never raises.
    """
    try:
        data = {"projects": {}}
        if STATE_FILE.is_file():
            try:
                data = json.loads(
                    STATE_FILE.read_text(encoding="utf-8")) or data
            except ValueError:
                data = {"projects": {}}
        projects = data.setdefault("projects", {})
        project = projects.setdefault(project_key, {})
        ui = project.get("ui")
        if not isinstance(ui, dict):
            ui = {}
        ui["ignored_draft"] = {"path": str(path), "mtime": float(mtime)}
        project["ui"] = ui
        STATE_DIR.mkdir(parents=True, exist_ok=True)
        STATE_FILE.write_text(
            json.dumps(data, indent=2, ensure_ascii=False),
            encoding="utf-8")
        return True
    except (OSError, ValueError):
        return False


def resume_ignored(project_key: str) -> dict | None:
    """The ignored resume draft record for one project, or None (M187)."""
    try:
        entry = load_project_state(project_key)
        if not entry:
            return None
        ignored = (entry.get("ui") or {}).get("ignored_draft")
        return ignored if isinstance(ignored, dict) else None
    except (OSError, ValueError):
        return None
