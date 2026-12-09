# -*- coding: utf-8 -*-
"""Node 03 Firmware Flash — item list, YAML shape, legacy refusal.

2026-12-08: node 03 is a free list of flash items (name + one method),
not the fixed FAT / OOBE slots.  One item is CLI or GUI; names are
operator-defined and duplicates are legal.
"""
from __future__ import annotations

from mtkgui.gui.yamlbuild import firmware_config as fc
from mtkgui.gui.yamlbuild import steps_v2 as sv
from mtkgui.gui.yamlbuild.firmware_panel import NO_SLOT_FOOTER
from mtkgui.gui.yamlbuild.model import YamlBuildModel


def _item(name: str = "FAT", method: str = "cli", **cli) -> dict:
    item = fc.default_item()
    item["name"] = name
    item["method"] = method
    item["cli"].update({
        "working_dir": r"C:\FW",
        "command": "flash.bat",
        "pass_keywords": ["PASS"],
        "fail_keywords": ["FAIL"],
    })
    item["cli"].update(cli)
    return item


def test_firmware_stage_registered():
    assert sv.STEP_KEYS.index("firmware") == sv.STEP_KEYS.index("parse_ict") + 1
    assert sv.STEP_KEYS.index("firmware") == sv.STEP_KEYS.index("equipment") - 1
    assert "firmware" not in sv.PLACEHOLDER_STEPS
    assert sv.STEP_BY_KEY["firmware"].kind == "panel"


def _walk_keys(node, path=""):
    keys = []
    if isinstance(node, dict):
        for key, value in node.items():
            keys.append(f"{path}.{key}")
            keys.extend(_walk_keys(value, f"{path}.{key}"))
    elif isinstance(node, list):
        for i, value in enumerate(node):
            keys.extend(_walk_keys(value, f"{path}[{i}]"))
    return keys


def test_firmware_cli_timeout_defaults_to_60s():
    assert fc.default_cli()["timeout_s"] == 60.0
    out = fc.emit_firmware({"items": [_item("FAT")]})
    assert out["items"][0]["cli"]["timeout_s"] == 60.0
    parsed, errors = fc.parse_firmware(out)
    assert not errors
    assert parsed["items"][0]["cli"]["timeout_s"] == 60.0
    assert fc.default_gui().get("timeout_s") is None


def test_firmware_empty_list_is_legal():
    out = fc.emit_firmware(fc.default_firmware())
    assert out == {"items": []}
    assert "no firmware slot enabled" in NO_SLOT_FOOTER


def test_firmware_cli_and_gui_items_keep_one_method():
    cli = _item("FAT", "cli", command="fat_flash.bat --port COM4")
    cli["cli"]["pass_keywords"] = ["FAT_FLASH_OK"]
    gui = fc.default_item()
    gui.update({"id": "fw_2", "name": "OOBE", "method": "gui"})
    gui["gui"] = {"working_dir": r"C:\Tools",
                  "tool_path": r"C:\Tools\OobeFlasher.exe",
                  "arguments": ""}
    out = fc.emit_firmware({"items": [cli, gui]})
    assert [i["name"] for i in out["items"]] == ["FAT", "OOBE"]
    assert out["items"][0]["method"] == "cli"
    assert out["items"][0]["cli"]["command"] == "fat_flash.bat --port COM4"
    assert "gui" not in out["items"][0]
    assert out["items"][1]["method"] == "gui"
    assert "cli" not in out["items"][1]


def test_firmware_legacy_keys_refused():
    _config, errors = fc.parse_firmware({"fat_image": "fat.bin"})
    assert any("legacy firmware key 'fat_image'" in e for e in errors)
    _config, errors = fc.parse_firmware({"oobe_image": "oobe.bin"})
    assert any("legacy firmware key 'oobe_image'" in e for e in errors)


def test_legacy_fat_oobe_slots_become_items():
    config, errors = fc.parse_firmware({
        "fat": {"enabled": True, "method": "cli",
                "cli": {"command": "fat.bat", "pass_keywords": ["OK"]}},
        "oobe": {"enabled": False},
    })
    assert errors == []
    assert [item["name"] for item in config["items"]] == ["FAT"]


def test_firmware_model_yaml_round_trip():
    model = YamlBuildModel()
    cli = _item("FAT", "cli", command="fat_flash.bat --image fat.bin")
    gui = fc.default_item()
    gui.update({"id": "fw_2", "name": "OOBE", "method": "gui"})
    gui["gui"] = {"working_dir": r"C:\Tools",
                  "tool_path": r"C:\Tools\Flasher.exe"}
    model.set_firmware_config({"items": [cli, gui]})
    section = model.to_effective_dict()["yaml_build"]
    assert section["firmware"]["items"][0]["cli"]["command"] == \
        "fat_flash.bat --image fat.bin"
    assert section["firmware"]["items"][1]["gui"]["tool_path"] == \
        r"C:\Tools\Flasher.exe"
    loaded = YamlBuildModel()
    errors = loaded.apply_yaml_dict(
        {"yaml_build": {"firmware": section["firmware"]}})
    assert errors == []
    assert loaded.get_firmware_config()["items"][0]["name"] == "FAT"
    assert loaded.get_firmware_config()["items"][1]["method"] == "gui"
