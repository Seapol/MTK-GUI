# -*- coding: utf-8 -*-
"""M186 D: the User Guide travels with the station feature - the Station
Equipment chapter documents the file, the Equipment chapter stops claiming
equipment values save with the project YAML, the Yaml Build chapter names
the station source, and no stale ``Apply Save YAML`` string remains."""
from __future__ import annotations

from pathlib import Path

from mtkgui.gui import help_content

REPO = Path(__file__).resolve().parents[2]
HELP = REPO / "docs" / "help"


def _text(name: str) -> str:
    return (HELP / name).read_text(encoding="utf-8")


def test_station_chapter_names_file_and_path():
    chapter = _text("07_station_equipment.md")
    assert "Station_Equipment_config.yaml" in chapter
    assert "config_dir()" in chapter


def test_station_chapter_documents_button_and_startup_states():
    chapter = _text("07_station_equipment.md")
    assert "Apply Save Station Config" in chapter
    assert "created at" in chapter
    assert "read-only" in chapter
    assert "Station config invalid" in chapter


def test_equipment_chapter_no_longer_says_project_yaml():
    chapter = _text("05_equipment.md")
    assert "saved with the project YAML" not in chapter
    assert "Station_Equipment_config.yaml" in chapter


def test_yaml_build_chapter_names_station_source():
    chapter = _text("09_yaml_build.md")
    assert "Station_Equipment_config.yaml" in chapter
    assert "station file" in chapter


def test_help_topic_station_equipment_exists():
    assert "station_equipment" in help_content.HELP_TOPICS
    assert help_content.HELP_TOPICS["station_equipment"] == \
        "07_station_equipment.md"


def test_no_stale_apply_save_yaml_string():
    for root in (REPO / "mtkgui", HELP):
        for path in root.rglob("*"):
            if not path.is_file():
                continue
            if path.suffix not in (".py", ".md"):
                continue
            assert "Apply Save YAML" not in path.read_text(
                encoding="utf-8", errors="ignore"), path
