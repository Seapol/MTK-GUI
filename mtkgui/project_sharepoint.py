# -*- coding: utf-8 -*-
"""M254c: project-scoped SharePoint settings that live in the project YAML.

The SharePoint *connection* is station scoped (``Station_Equipment_config
.yaml``), but the folder to upload belongs to the project: two projects
upload from two different report folders on one station.

The release YAML is a plain, hand-editable document, so this module edits
it at the TEXT level (replace / append the one root key) instead of
re-dumping the parsed document - a dump would reformat every other key.

Qt-free, atomic write, tolerates a missing file / key / non-string value.
"""
from __future__ import annotations

import json
import os
from pathlib import Path

import yaml

#: the root-level key this module owns (sibling of ``plan:`` / ``yaml_build:``)
LOCAL_FOLDER_KEY = "local_folder"


def read_local_folder(yaml_path) -> str:
    """The project's local upload folder ("" when absent or unreadable)."""
    path = Path(yaml_path)
    try:
        data = yaml.safe_load(path.read_text(encoding="utf-8"))
    except (OSError, yaml.YAMLError):
        return ""
    if not isinstance(data, dict):
        return ""
    value = data.get(LOCAL_FOLDER_KEY)
    return value.strip() if isinstance(value, str) else ""


def write_local_folder(yaml_path, folder) -> Path:
    """Set the root ``local_folder`` key of a project YAML, atomically.

    Only that one line changes: an existing root key is replaced in place,
    otherwise one line is appended.  The edited text is parsed once and
    compared against the original document + the new value, so a broken
    edit can never reach the file.

    Raises:
        FileNotFoundError: the project YAML does not exist.
        ValueError: the file is not a YAML mapping, or the edit would
            change anything besides ``local_folder``.
    """
    path = Path(yaml_path)
    if not path.is_file():
        raise FileNotFoundError(str(path))
    text = path.read_text(encoding="utf-8")
    try:
        before = yaml.safe_load(text) if text.strip() else {}
    except yaml.YAMLError as exc:
        raise ValueError(f"project YAML is not valid YAML: {exc}") from exc
    if not isinstance(before, dict):
        raise ValueError("project YAML must be a mapping")
    value = str(folder or "").strip()
    line = f"{LOCAL_FOLDER_KEY}: {json.dumps(value)}"

    lines = text.splitlines()
    replaced = False
    for index, raw in enumerate(lines):
        if raw.startswith(f"{LOCAL_FOLDER_KEY}:"):
            lines[index] = line
            replaced = True
            break
    if replaced:
        new_text = "\n".join(lines) + ("\n" if text.endswith("\n") else "")
    else:
        base = text if (not text or text.endswith("\n")) else text + "\n"
        new_text = base + line + "\n"

    after = yaml.safe_load(new_text)
    expected = dict(before)
    expected[LOCAL_FOLDER_KEY] = value
    if after != expected:
        raise ValueError("local_folder edit changed more than that key")

    tmp = path.with_name(path.name + ".tmp")
    tmp.write_text(new_text, encoding="utf-8")
    os.replace(tmp, path)
    return path


__all__ = ["LOCAL_FOLDER_KEY", "read_local_folder", "write_local_folder"]
