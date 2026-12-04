# -*- coding: utf-8 -*-
"""M187-C: the User Guide documents the draft resume strip."""
from __future__ import annotations

from mtkgui.gui import help_content as hc


def test_m187_help_documents_resume_strip():
    text = (hc.HELP_ROOT / "09_yaml_build.md").read_text(encoding="utf-8")
    assert "### Resume a saved draft (M187)" in text
    assert "Draft found for this project" in text
    assert "Continue draft" in text
    assert "Start new" in text
    assert "66 px" in text
    assert "state/yamlbuild_state.json" in text
    assert "config/yamlbuild_state.json" not in text
