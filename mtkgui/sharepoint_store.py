# -*- coding: utf-8 -*-
"""SharePoint config / state store (M86, station-scoped since M254c).

The SharePoint **connection** is station scoped: one site link, one
sign-in, one upload mode per station - it lives in the station file
(``Station_Equipment_config.yaml``) as the optional top-level section
``sharepoint:`` (see :mod:`mtkgui.station_config`).  The folder to upload
is PROJECT scoped and lives in the project YAML
(:mod:`mtkgui.project_sharepoint`).

What stays per project under ``work/sharepoint/<PROJECT>/``:

* ``state.json`` - shopfloor light + last result + pending files;
* ``upload_ledger.json`` - the sha256 dedup ledger (written by the uploader).

``sharepoint_upload.json`` (``config_path()``) is the LEGACY per-project
config: it is still read once when the station has no section, but it is
never written again.

Qt-free, atomic writes, never raises into the GUI.
"""
from __future__ import annotations

import json
import os
from pathlib import Path

import yaml

from . import station_config
from .gui import identity
from .report_paths import clean_name, project_key, work_dir

CONFIG_NAME = "sharepoint_upload.json"
STATE_NAME = "state.json"
LEDGER_NAME = "upload_ledger.json"

#: the shopfloor light states (mapped onto the status-bar LED palette)
LIGHTS = ("off", "ok", "busy", "fail")

#: legacy per-module config (pre-M86) - read once, never deleted
LEGACY_CONFIG = Path(__file__).resolve().parent / "config" / CONFIG_NAME

_STATE_DEFAULTS = {"light": "off", "last_result": "", "last_url": "",
                   "last_attempt_ts": "", "pending": []}

#: Windows-forbidden characters for a folder / remote segment
_FORBIDDEN = '[]|:*?"<>'

_migration_logged = False


# ---------------------------------------------------------------- paths
def project_dir() -> Path:
    """``<work>/sharepoint/<PROJECT>/`` (created on demand)."""
    path = work_dir() / "sharepoint" / clean_name(project_key(),
                                                  "no-project")
    path.mkdir(parents=True, exist_ok=True)
    return path


def config_path() -> Path:
    """LEGACY ``<project dir>/sharepoint_upload.json`` (read-only now)."""
    return project_dir() / CONFIG_NAME


def state_path() -> Path:
    """``<project dir>/state.json``."""
    return project_dir() / STATE_NAME


def ledger_path() -> Path:
    """``<project dir>/upload_ledger.json`` (the dedup ledger)."""
    return project_dir() / LEDGER_NAME


# --------------------------------------------------------------- config
def _read_json(path: Path, default: dict) -> dict:
    try:
        data = json.loads(Path(path).read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return dict(default)
    return data if isinstance(data, dict) else dict(default)


def _station_section() -> dict:
    """The station file's ``sharepoint:`` section ({} when absent)."""
    try:
        data = station_config.load_station()
    except (FileNotFoundError, station_config.StationConfigError):
        return {}
    return station_config.station_sharepoint(data)


def _read_section_yaml(path: Path) -> dict:
    """``sharepoint:`` of a plain YAML file (injected test / embedder path)."""
    try:
        data = yaml.safe_load(Path(path).read_text(encoding="utf-8"))
    except (OSError, yaml.YAMLError):
        return {}
    section = (data or {}).get("sharepoint") if isinstance(data, dict) else None
    return dict(section) if isinstance(section, dict) else {}


def _write_section_yaml(path: Path, section: dict) -> Path:
    """Replace ``sharepoint:`` in a plain YAML file, atomically."""
    path = Path(path)
    try:
        data = yaml.safe_load(path.read_text(encoding="utf-8"))
    except (OSError, yaml.YAMLError):
        data = None
    if not isinstance(data, dict):
        data = {}
    data["sharepoint"] = dict(section or {})
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_name(path.name + ".tmp")
    tmp.write_text(yaml.safe_dump(data, sort_keys=False, allow_unicode=True),
                   encoding="utf-8")
    os.replace(tmp, path)
    return path


def _legacy_section() -> dict:
    """The pre-M254c per-project JSON section (read-only, never written)."""
    for candidate in (config_path(), LEGACY_CONFIG):
        section = _read_json(candidate, {}).get("sharepoint")
        if isinstance(section, dict) and section:
            return dict(section)
    return {}


def load_config(path: str | Path | None = None) -> dict:
    """The station's ``sharepoint`` section ({} when missing).

    M254c: the SharePoint connection is STATION scoped - one site, one
    sign-in, one upload mode for the station, not per project.  An
    injected ``path`` (tests / embedders) reads that YAML file instead.
    The legacy per-project JSON is still READ once when the station has
    no section, but it is never written again.
    """
    if path is not None:
        return _read_section_yaml(Path(path))
    section = _station_section()
    return section if section else _legacy_section()


def save_config(section: dict, path: str | Path | None = None) -> Path:
    """Write the ``sharepoint`` section into the station config.

    ``local_folder`` is project scoped (see
    :mod:`mtkgui.project_sharepoint`) and is dropped here, so it can never
    end up in the station file.  Every other station key (``station``,
    ``equipment``, ``console``, ``capabilities``) is preserved: the file is
    loaded through :func:`station_config.load_station` and written back with
    :func:`station_config.save_station` (atomic, revision bump).

    An injected ``path`` (tests / embedders) writes that plain YAML file
    instead, still station-shaped so the dialog can round-trip it.
    """
    payload = {key: value for key, value in dict(section or {}).items()
               if key != "local_folder"}
    if path is not None:
        return _write_section_yaml(Path(path), payload)
    try:
        data = station_config.load_station()
    except FileNotFoundError:
        # the app creates a template at startup; a direct API call before
        # that must not lose the setting
        data = station_config.default_station(
            {"host_pc": {"label": "Host PC"}}, [], "")
    station_config.set_station_sharepoint(data, payload)
    return station_config.save_station(data)


def migrate_legacy_config() -> bool:
    """Move the pre-M254c per-project JSON into the station config, once.

    The old files are left untouched (read-only legacy).  Nothing happens
    when the station already carries a ``sharepoint:`` section.
    """
    global _migration_logged
    if _station_section():
        return False
    section = _legacy_section()
    if not section:
        return False
    try:
        save_config(section)
    except (OSError, ValueError, yaml.YAMLError):
        return False
    if not _migration_logged:
        print(f"[SHAREPOINT] migrated legacy section -> "
              f"{station_config.station_path()}")
        _migration_logged = True
    return True


# ---------------------------------------------------------------- state
def load_state() -> dict:
    """The persisted shopfloor state (defaults when missing / corrupt)."""
    data = _read_json(state_path(), _STATE_DEFAULTS)
    state = dict(_STATE_DEFAULTS)
    state.update({key: data[key] for key in _STATE_DEFAULTS if key in data})
    if state["light"] not in LIGHTS:
        state["light"] = "off"
    if not isinstance(state["pending"], list):
        state["pending"] = []
    for key in ("last_result", "last_url", "last_attempt_ts"):
        state[key] = str(state[key] or "")
    state["pending"] = [str(name) for name in state["pending"]]
    return state


def save_state(**changes) -> Path:
    """Read-modify-write ``state.json`` atomically (tmp + os.replace)."""
    state = load_state()
    for key in ("light", "last_result", "last_url", "last_attempt_ts"):
        if key in changes:
            state[key] = str(changes[key] or "")
    if state["light"] not in LIGHTS:
        state["light"] = "off"
    if "pending" in changes:
        state["pending"] = [str(name) for name in (changes["pending"] or [])]
    path = state_path()
    try:
        tmp = path.with_suffix(".tmp")
        tmp.write_text(json.dumps(state, ensure_ascii=False, indent=2) + "\n",
                       encoding="utf-8")
        os.replace(tmp, path)
    except OSError:
        pass                              # never block the GUI
    return path


# ------------------------------------------------------------- identity
def _segment(text) -> str:
    """Folder-safe identity segment (Windows-forbidden chars removed)."""
    raw = str(text or "")
    for char in _FORBIDDEN:
        raw = raw.replace(char, "-")
    return clean_name(raw, "")


def identity_folder() -> str:
    """The remote identity segment - never empty, never a path separator."""
    try:
        station = _segment(identity.get_station_id())
        user = _segment(identity.get_user())
        name = "-".join(part for part in (station, user) if part)
        if name:
            return name
        for candidate in (identity.get_user(), identity.get_station_id()):
            name = _segment(candidate)
            if name:
                return name
    except Exception:                     # noqa: BLE001 - never block upload
        pass
    return "operator"


__all__ = [
    "CONFIG_NAME",
    "LEDGER_NAME",
    "LIGHTS",
    "STATE_NAME",
    "config_path",
    "identity_folder",
    "ledger_path",
    "load_config",
    "load_state",
    "migrate_legacy_config",
    "project_dir",
    "save_config",
    "save_state",
    "state_path",
]
