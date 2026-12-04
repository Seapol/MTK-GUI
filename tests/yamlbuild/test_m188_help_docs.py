# -*- coding: utf-8 -*-
"""M188 D: the Help pages describe the single-screen Station Resources node."""
from __future__ import annotations

from pathlib import Path

REPO = Path(__file__).resolve().parents[2]
STEP = REPO / "docs" / "help" / "steps" / "04_equipment_config.md"
YAML_BUILD = REPO / "docs" / "help" / "09_yaml_build.md"


def test_step_page_describes_the_single_screen_grid():
    text = STEP.read_text(encoding="utf-8")
    assert "Station Resources" in text
    assert "ATE FIXTURE" in text
    assert "POWER" in text
    assert "ICT" in text
    assert "CONSOLE" in text
    assert "NETWORKING" in text
    assert "red strip" in text
    assert "seven module cards" not in text
    assert "launcher" not in text


def test_yaml_build_page_drops_the_launcher_wording():
    text = YAML_BUILD.read_text(encoding="utf-8")
    assert "Station Resources" in text
    assert "Equipment Config" not in text
    assert "launcher, not a tab strip" not in text
    assert "seven module cards" not in text
