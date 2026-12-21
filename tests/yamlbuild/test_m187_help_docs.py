# -*- coding: utf-8 -*-
"""M272: the User Guide documents the Handle Draft menu button."""
from __future__ import annotations

from mtkgui.gui import help_content as hc


def test_help_documents_handle_draft_menu():
    text = (hc.HELP_ROOT / "09_yaml_build.md").read_text(encoding="utf-8")
    assert "## Handle a draft" in text
    assert "Handle Draft" in text
    assert "Continue Draft" in text
    assert "Discard Draft" in text
    assert "Open Folder" in text
    assert "Dismiss" in text
    assert "right of the" in text and "Help" in text
    assert "Release is a finished plan, not a draft" in text
    assert "Node 01" in text
    assert "state/yamlbuild_state.json" in text
    assert "config/yamlbuild_state.json" not in text
    assert "ResumeStrip" not in text
    assert "Draft found for this project" not in text
    assert "Start new" not in text