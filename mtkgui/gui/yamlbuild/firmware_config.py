# -*- coding: utf-8 -*-
"""Node 03 Firmware Flash — Qt-free item model and YAML shape.

The node owns a free list of flash items.  One item is one flash
operation; the operator names it (FAT, OOBE, MCUlink, ...).  A name is
not a key: duplicates are legal and are distinguished by their position
in the list / the FCT sequence.

Each item selects exactly ONE method:

* ``cli``  - a command run on the host PC in a working directory;
* ``gui``  - a third-party GUI executable launched from a working dir.

``operator_message`` is optional.  Empty means "run automatically";
non-empty means "show Go / Stop before flashing".  Go / Stop is part of
the flash step, never a separate sequence row.

The legacy ``fat`` / ``oobe`` slots are read as two items on load and are
never emitted again.
"""

from __future__ import annotations

import re
from copy import deepcopy

#: one item's methods
METHODS: tuple[str, ...] = ("cli", "gui")

#: Windows terminal choices for the CLI branch
TERMINALS: tuple[str, ...] = ("cmd", "powershell")

#: Pass / Fail keyword presets (the last entry asks for free text in the
#: editor; it is stored as the operator's own keyword).
PASS_KEYWORD_PRESETS: tuple[str, ...] = (
    "PASS", "COMPLETE", "COMPLETED", "SUCCESSFUL", "100%")
FAIL_KEYWORD_PRESETS: tuple[str, ...] = (
    "FAIL", "ERROR", "EXCEPTION", "TIMEOUT")

#: the legacy keys, accepted on read only
FIRMWARE_SLOTS: tuple[str, ...] = ("fat", "oobe")

#: pre-v2-5 legacy keys that must still be refused
LEGACY_FIRMWARE_KEYS: tuple[str, ...] = ("fat_image", "oobe_image")

_ID_RE = re.compile(r"^fw_(\d+)$")


def legacy_key_error(key: str) -> str:
    """The named refusal for a retired firmware key."""
    return (f"legacy firmware key {key!r} is not supported — "
            "re-configure flashing in the Firmware Flash node")


def default_cli() -> dict:
    """Factory CLI branch."""
    return {
        "terminal": "cmd",
        "run_as_admin": False,
        "show_window": True,
        "working_dir": "",
        "command": "",
        "pass_keywords": [],
        "fail_keywords": [],
        "timeout_s": 60.0,
    }


def default_gui() -> dict:
    """Factory GUI branch."""
    return {"working_dir": "", "tool_path": "", "arguments": ""}


def default_item() -> dict:
    """One empty item (both branches present so a method flip keeps data)."""
    return {
        "id": "",
        "name": "",
        "method": "cli",
        "operator_message": "",
        "cli": default_cli(),
        "gui": default_gui(),
    }


def default_firmware() -> dict:
    """The node's factory config: an empty item list."""
    return {"items": []}


def _clean_cli(data: dict | None) -> dict:
    cli = default_cli()
    raw = data or {}
    terminal = str(raw.get("terminal") or "cmd")
    cli["terminal"] = terminal if terminal in TERMINALS else "cmd"
    cli["run_as_admin"] = bool(raw.get("run_as_admin", False))
    cli["show_window"] = bool(raw.get("show_window", True))
    cli["working_dir"] = str(raw.get("working_dir") or "")
    cli["command"] = str(raw.get("command") or "")
    cli["pass_keywords"] = _keywords(raw.get("pass_keywords"))
    cli["fail_keywords"] = _keywords(raw.get("fail_keywords"))
    cli["timeout_s"] = _timeout_s(raw.get("timeout_s"))
    return cli


def _clean_gui(data: dict | None) -> dict:
    gui = default_gui()
    raw = data or {}
    gui["working_dir"] = str(raw.get("working_dir") or "")
    gui["tool_path"] = str(raw.get("tool_path") or "")
    gui["arguments"] = str(raw.get("arguments") or "")
    return gui


def _timeout_s(value) -> float:
    """CLI output-idle timeout; 60 s is the factory default."""
    try:
        seconds = float(value)
    except (TypeError, ValueError):
        return 60.0
    return seconds if seconds > 0 else 60.0


def _keywords(value) -> list[str]:
    """One keyword per verdict (legacy lists keep their first entry)."""
    if isinstance(value, str):
        source = [value]
    else:
        source = list(value or [])
    return [str(k).strip() for k in source if str(k).strip()][:1]


def _next_id(items: list[dict]) -> str:
    highest = 0
    for item in items:
        match = _ID_RE.match(str(item.get("id") or ""))
        if match:
            highest = max(highest, int(match.group(1)))
    return f"fw_{highest + 1}"


def _legacy_item(slot: str, data: dict) -> dict:
    """Convert one legacy ``fat`` / ``oobe`` slot into an item."""
    item = default_item()
    item["id"] = f"fw_{1 if slot == 'fat' else 2}"
    item["name"] = slot.upper()
    item["method"] = "gui" if str(data.get("method") or "") == "gui" else "cli"
    item["operator_message"] = str(
        (data.get("gui") or {}).get("prompt") or "")
    item["cli"] = _clean_cli(data.get("cli"))
    item["gui"] = _clean_gui(data.get("gui"))
    return item


def parse_firmware(data) -> tuple[dict, list[str]]:
    """Load the ``firmware`` section.

    New shape ``{"items": [...]}`` wins.  The legacy ``fat`` / ``oobe``
    shape is converted into two items (disabled legacy slots are skipped
    because a disabled slot was never a flash step).  Unknown keys are
    named errors; malformed item entries are named errors.
    """
    if data is None:
        return default_firmware(), []
    if not isinstance(data, dict):
        return default_firmware(), ["firmware: mapping expected"]

    errors: list[str] = []
    raw_items = data.get("items")
    if raw_items is not None:
        if not isinstance(raw_items, list):
            return default_firmware(), ["firmware.items: list expected"]
        items: list[dict] = []
        for index, raw in enumerate(raw_items, start=1):
            if not isinstance(raw, dict):
                errors.append(f"firmware.items[{index}]: mapping expected")
                continue
            item = default_item()
            item["id"] = str(raw.get("id") or "") or _next_id(items)
            item["name"] = str(raw.get("name") or "").strip() or item["id"]
            method = str(raw.get("method") or "cli").lower()
            item["method"] = method if method in METHODS else "cli"
            item["operator_message"] = str(
                raw.get("operator_message") or "")
            item["cli"] = _clean_cli(raw.get("cli"))
            item["gui"] = _clean_gui(raw.get("gui"))
            items.append(item)
        # keep ids unique without rewriting operator-visible names
        seen: set[str] = set()
        for item in items:
            if item["id"] in seen:
                item["id"] = _next_id(items)
            seen.add(item["id"])
        return {"items": items}, errors

    # legacy shape: fat / oobe slots
    items = []
    for slot in FIRMWARE_SLOTS:
        slot_data = data.get(slot)
        if slot_data is None or not isinstance(slot_data, dict):
            if slot in data:
                errors.append(f"firmware.{slot}: mapping expected")
            continue
        if not bool(slot_data.get("enabled", True)):
            continue
        items.append(_legacy_item(slot, slot_data))
    for key in data:
        if key not in FIRMWARE_SLOTS:
            errors.append(legacy_key_error(str(key)))
    return {"items": items}, errors


def emit_firmware(config: dict) -> dict:
    """The locked YAML shape: ``firmware.items`` in list order.

    Only the selected method branch is emitted; the other branch is kept
    in the in-memory config but never pollutes the YAML.
    """
    items = []
    for raw in (config or {}).get("items") or []:
        item = default_item()
        item.update({k: deepcopy(v) for k, v in raw.items()
                     if k in item})
        item["id"] = str(item.get("id") or "")
        item["name"] = str(item.get("name") or "").strip()
        method = str(item.get("method") or "cli").lower()
        item["method"] = method if method in METHODS else "cli"
        item["operator_message"] = str(item.get("operator_message") or "")
        if item["method"] == "gui":
            item["gui"] = _clean_gui(item.get("gui"))
            item.pop("cli", None)
        else:
            item["cli"] = _clean_cli(item.get("cli"))
            item.pop("gui", None)
        items.append(item)
    return {"items": items}


def item_summary(item: dict) -> str:
    """One short left-list line (method + target)."""
    method = str(item.get("method") or "cli")
    if method == "gui":
        target = str((item.get("gui") or {}).get("tool_path") or "")
    else:
        target = str((item.get("cli") or {}).get("command") or "")
    return f"{method.upper()} · {target or '(not set)'}"


def item_errors(item: dict) -> list[str]:
    """Advisory validation for one item (never blocks Add to list)."""
    errors: list[str] = []
    name = str(item.get("name") or "").strip()
    if not name:
        errors.append("Name is required")
    method = str(item.get("method") or "cli")
    if method == "cli":
        cli = item.get("cli") or {}
        if not str(cli.get("command") or "").strip():
            errors.append("CLI command is empty")
        if not str(cli.get("working_dir") or "").strip():
            errors.append("CLI working directory is empty")
        if not (cli.get("pass_keywords") or []):
            errors.append("CLI Pass keyword is empty")
    elif method == "gui":
        gui = item.get("gui") or {}
        if not str(gui.get("tool_path") or "").strip():
            errors.append("GUI tool path is empty")
        if not str(gui.get("working_dir") or "").strip():
            errors.append("GUI working directory is empty")
    else:
        errors.append(f"Unknown method {method!r}")
    return errors
