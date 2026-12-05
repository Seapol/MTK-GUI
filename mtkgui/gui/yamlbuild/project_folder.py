# -*- coding: utf-8 -*-
"""M191: the per-project workspace folder under ``projects/``.

Node 01 owns the folder: the five Design Input identity fields decide
its name, and a newly created folder carries ``project.json`` plus the
``assets/``, ``runs/`` and ``exports/`` sub-folders.  An existing folder
is never touched - not even its ``project.json``.

Qt-free on purpose (importable from the wizard, the panels and tests).
"""
from __future__ import annotations

import hashlib
import json
import os
import re
from datetime import datetime
from pathlib import Path

STATUS_CREATED = "created"
STATUS_EXISTS = "exists"
STATUS_INVALID = "invalid"
STATUS_FAILED = "failed"

#: the exact five identity fields node 01 must supply
REQUIRED_KEYS = ("product_id", "part_number", "sw_version",
                 "hw_version", "batch")

_MISSING_MESSAGE = ("Core ID, Product Part #, FSW Revision, 700 HW Revision "
                    "and Batch # are all required")

#: ``<>:"/\|?*`` plus the control characters Windows forbids
_FORBIDDEN_RE = re.compile(r'[<>:"/\\|?*\x00-\x1f]')
_SPACES_RE = re.compile(r"\s+")
_DASHES_RE = re.compile(r"-+")

_RESERVED_NAMES = frozenset(
    ["CON", "PRN", "AUX", "NUL"]
    + [f"COM{i}" for i in range(1, 10)]
    + [f"LPT{i}" for i in range(1, 10)]
)

_MAX_NAME = 120
_HASH_PREFIX = 111


def _clean_component(value) -> str:
    """One folder-name component: no spaces, safe characters, never empty."""
    text = _SPACES_RE.sub("", str(value or ""))
    text = _FORBIDDEN_RE.sub("-", text)
    text = _DASHES_RE.sub("-", text).strip("-.")
    if not text:
        return "NA"
    if text.upper() in _RESERVED_NAMES:
        text = "_" + text
    return text


def project_folder_name(product_id, part_number, sw_version) -> str:
    """``<product_id>_<part_number>_<sw_version>``, Windows-safe.

    Each component loses its whitespace, forbidden characters become
    ``-``, empty components fall back to ``NA`` and a reserved Windows
    name gets a ``_`` prefix.  A name over 120 characters is capped to
    the first 111 characters plus ``_`` and a deterministic hash.
    """
    name = "_".join((
        _clean_component(product_id),
        _clean_component(part_number),
        _clean_component(sw_version),
    ))
    name = _DASHES_RE.sub("-", name)
    name = re.sub(r"_+", "_", name).strip("-.")
    if not name:
        name = "NA"
    if name.upper() in _RESERVED_NAMES:
        name = "_" + name
    if len(name) > _MAX_NAME:
        digest = hashlib.sha1(name.encode("utf-8")).hexdigest()[:8]
        name = f"{name[:_HASH_PREFIX]}_{digest}"
    return name


def _folder_name(values: dict) -> str:
    return project_folder_name(
        values.get("product_id"), values.get("part_number"),
        values.get("sw_version"))


def _missing(values: dict) -> bool:
    return any(not str(values.get(key) or "").strip() for key in REQUIRED_KEYS)


def _write_project_json(target: Path, values: dict, name: str,
                        when: datetime) -> None:
    payload = {
        "schema_version": 1,
        "created_at": when.isoformat(timespec="seconds"),
        "core_id": str(values.get("product_id") or "").strip(),
        "part_number": str(values.get("part_number") or "").strip(),
        "sw_version": str(values.get("sw_version") or "").strip(),
        "hw_version": str(values.get("hw_version") or "").strip(),
        "batch": str(values.get("batch") or "").strip(),
        "folder_name": name,
    }
    tmp = target / "project.json.tmp"
    tmp.write_text(json.dumps(payload, indent=2) + "\n", encoding="utf-8")
    os.replace(tmp, target / "project.json")


def ensure_project_folder(root, values: dict, now=None) -> dict:
    """Create the project folder for *values* under *root* (idempotent).

    Returns ``{"status", "path", "name", "message"}``.  An existing
    folder yields ``exists`` and receives zero writes; a failed create
    yields ``failed`` and leaves the partial folder in place.
    """
    values = values or {}
    if _missing(values):
        return {"status": STATUS_INVALID, "path": None, "name": "",
                "message": _MISSING_MESSAGE}

    name = _folder_name(values)
    target = Path(root) / name
    if target.exists():
        return {"status": STATUS_EXISTS, "path": target, "name": name,
                "message": f"Project folder already exists: {target}"}

    when = now if now is not None else datetime.now()
    try:
        target.mkdir(parents=True, exist_ok=True)
        for child in ("assets", "runs", "exports"):
            (target / child).mkdir(exist_ok=True)
        _write_project_json(target, values, name, when)
    except OSError as exc:
        return {"status": STATUS_FAILED, "path": target, "name": name,
                "message": str(exc)}
    return {"status": STATUS_CREATED, "path": target, "name": name,
            "message": f"Project folder created: {target}"}
