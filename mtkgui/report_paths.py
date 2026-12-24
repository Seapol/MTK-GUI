# -*- coding: utf-8 -*-
"""Report output folders (user direction 2026-10-17; M96 rework; v2/C3).

A run writes into

    <reports root>/<PROJECT>/runs/<run-id>/
        power_rails_<...>.csv          (DAQ capture, when enabled)
        DUT_PASS_<...>.pdf             (certificate, auto after the run)
        DUT_detail_<...>.csv           (MES rows)

    <station root>/logs/event/event_<PROJECT>_<yyyyMMddTHHmmss>.log
                                                     (one per GUI session)

``<PROJECT>`` is ``MTKGUI_PROJECT`` when the station launcher sets it, else the
loaded project's folder name (``.../work/96317/plan.yaml`` -> ``96317``),
else ``No_Project``.

Reports ROOT resolution order:

1. the folder saved from Settings > Report Folders… (``config/report_paths.json``)
2. ``MTKGUI_REPORT_HOME`` (station launcher / tests - a default, not a lock)
3. the project workspace root (<program dir>/projects; MTKGUI_PROJECTS_DIR
   overrides it) - so a package upgrade keeps the reports with the settings

The run evidence lives under ``runs/<run-id>/``; ``dut_folder()`` is a
legacy alias for the ``runs`` root (a saved ``DUT Report`` value is read as
``runs``).  The EVENT LOG is NOT part of the report tree: it lives
outside the work dir (``<station root>/logs/event``) so a package upgrade
never touches it, and no DUT report quotes it.

``MTKGUI_WORK_DIR`` overrides the work folder (tests).
"""
from __future__ import annotations

import json
import os
from pathlib import Path

from .app_paths import (config_dir, event_log_dir, program_dir,  # noqa: F401
                        projects_dir, timestamp, work_dir)

CFG_NAME = "report_paths.json"
ENV_PROJECT = "MTKGUI_PROJECT"
DEFAULT_DUT = "runs"
NO_PROJECT = "No_Project"

# project identity of the loaded document - set by main_window on load /
# close; M86 (SharePoint) keys its folders on the same value
_current_project = ""
#: project YAML override for the DUT report ``runs`` folder (Node 01)
_project_report_folder = ""


def default_root() -> Path:
    """The root used when nothing is saved: ``MTKGUI_REPORT_HOME`` else the
    project workspace root."""
    env = os.environ.get("MTKGUI_REPORT_HOME")
    if env:
        return Path(env)
    return projects_dir()


def _is_legacy_work_root(value) -> bool:
    """True when *value* is the legacy ``work_dir()`` or sits inside it."""
    try:
        root = Path(str(value)).expanduser().resolve()
        legacy = work_dir().resolve()
    except (OSError, ValueError):
        return False
    return root == legacy or legacy in root.parents


def _cfg_path() -> Path:
    """The saved folder settings - owned by the writable config dir (C3).

    A missing file simply means "nothing saved" (the defaults apply);
    the first write creates it."""
    return config_dir() / CFG_NAME


def _raw() -> dict:
    try:
        data = json.loads(_cfg_path().read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {}
    if not isinstance(data, dict):
        return {}
    saved = str(data.get("root") or "").strip()
    if saved and projects_dir() != work_dir() and _is_legacy_work_root(saved):
        data = dict(data)
        data.pop("root", None)      # read-only ignore; never rewrite the file
    return data


def clean_name(value, default: str) -> str:
    """A folder name the GUI can safely join to a path.

    Blank, a path separator or a bare ``.`` / ``..`` falls back to
    *default* - a typo must never move the output somewhere else.
    """
    name = str(value or "").strip()
    if not name:
        return default
    if any(sep in name for sep in ("/", "\\")):
        return default
    if name in (".", ".."):
        return default
    return name


def _dut_name(value) -> str:
    """The configured DUT sub-folder.

    ``DEFAULT_DUT`` (and the legacy ``DUT Report`` name) now resolve to
    the per-run root ``runs``; a custom name is kept for the settings
    dialog only.
    """
    name = clean_name(value, DEFAULT_DUT)
    return "runs" if name == "DUT Report" else name


def project_label_for(path) -> str:
    """Folder name that identifies the project a yaml file belongs to.

    ``.../projects/96317/plan.yaml`` -> ``96317``.  A yaml that sits
    directly in a generic folder (``config`` / ``plans`` / ``archive``)
    uses its own stem instead of that folder's name.  A yaml loaded from
    ``<project>/exports`` or ``<project>/runs`` still resolves to the
    project folder, not to the archive/run file's stem.
    """
    if not path:
        return ""
    p = Path(str(path))
    parent = p.parent
    if parent.name in ("exports", "runs"):
        project = parent.parent.name
        if project and project not in ("work", "projects"):
            return project
    elif parent.name and parent.name not in ("config", "plans", "archive"):
        return parent.name
    return p.stem


def set_current_project(name) -> None:
    """Remember which project the GUI has loaded ('' = none)."""
    global _current_project
    _current_project = str(name or "").strip()


def set_project_report_folder(value) -> None:
    """Use the project YAML's Node 01 DUT report folder ('' = default)."""
    global _project_report_folder
    text = str(value or "").strip()
    if text:
        try:
            text = str(Path(text).expanduser())
        except (OSError, ValueError):
            text = ""
    _project_report_folder = text


def project_report_folder() -> str:
    """The active project-level DUT report folder override ('' = none)."""
    return _project_report_folder


def default_dut_report_folder(core_id) -> Path:
    """``<work>/DUT_Reports/<Core ID>/runs`` - the Node 01 default."""
    return (work_dir() / "DUT_Reports"
            / clean_name(core_id, NO_PROJECT) / "runs")


def dut_report_folder_from_plan(path) -> str:
    """Read ``design_input.dut_report_folder`` from a saved plan/YAML."""
    if not path:
        return ""
    try:
        import yaml
        data = yaml.safe_load(Path(str(path)).read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return ""
    if not isinstance(data, dict):
        return ""
    design = ((data.get("yaml_build") or {}).get("modules") or {}).get(
        "design_input") or data.get("design_input") or {}
    if not isinstance(design, dict):
        return ""
    return str(design.get("dut_report_folder") or "").strip()


def project_key() -> str:
    """The per-project folder name under the reports root."""
    env = os.environ.get(ENV_PROJECT)
    if env and env.strip():
        return clean_name(env, NO_PROJECT)
    return clean_name(_current_project, NO_PROJECT)


def project_folder() -> Path:
    """<reports root>/<PROJECT> (or the project YAML override's parent)."""
    if _project_report_folder:
        return Path(_project_report_folder).parent
    return report_root() / project_key()


def runs_folder() -> Path:
    """Per-run evidence root; project YAML override wins over the default.

    Created on demand at the write sites, never here.
    """
    if _project_report_folder:
        return Path(_project_report_folder)
    return project_folder() / "runs"


def report_root() -> Path:
    """Where the report tree starts (see the module docstring)."""
    saved = str(_raw().get("root") or "").strip()
    if saved:
        return Path(saved).expanduser()
    return default_root()


def folder_settings() -> dict:
    """Current ``{root, project, dut}`` - for the settings dialog."""
    data = _raw()
    return {
        "root": str(report_root()),
        "project": project_key(),
        "dut": _dut_name(data.get("dut")),
    }


def set_folder_settings(root=None, dut=None) -> Path:
    """Persist the DUT report values (Settings > Report Folders…).

    An empty *root* is stored empty, which means "unsaved" - the
    resolution order then falls back to the environment / work folder.
    """
    payload = {
        "root": str(root or "").strip(),
        "dut": _dut_name(dut),
    }
    path = _cfg_path()
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(payload, indent=2) + "\n", encoding="utf-8")
    return path


def reset_folder_settings() -> None:
    """Forget the saved values (back to the defaults)."""
    try:
        _cfg_path().unlink()
    except OSError:
        pass                                  # never block the GUI


def dut_folder() -> Path:
    """Legacy alias for the runs root (``runs_folder()``)."""
    return runs_folder()


def event_log_path(project=None) -> Path:
    """``<station root>/logs/event/event_<PROJECT>_<yyyyMMddTHHmmss>.log``.

    Deliberately OUTSIDE the report root / work dir: a package upgrade
    never touches it and no DUT report quotes it (the report's own
    "last 20 lines" section is about CLI output, a different file)."""
    key = clean_name(project, NO_PROJECT) if project else project_key()
    return event_log_dir() / f"event_{key}_{timestamp()}.log"
