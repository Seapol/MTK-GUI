# -*- coding: utf-8 -*-
"""M187-A: the Yaml Build state store lives under work/state and restores
marks / locks / visited (plus the ignored resume draft record)."""
from __future__ import annotations

import pytest

pytest.importorskip("PySide6")

from PySide6.QtWidgets import QApplication  # noqa: E402

from mtkgui.gui.yamlbuild import store  # noqa: E402
from mtkgui.gui.yamlbuild.model import YamlBuildModel  # noqa: E402


@pytest.fixture(scope="module")
def qapp():
    return QApplication.instance() or QApplication([])


def test_m187_state_dir_is_work_state():
    assert store.STATE_DIR.name == "state"
    assert store.STATE_FILE.name == "yamlbuild_state.json"


def test_m187_state_roundtrip_marks_locks_visited(tmp_path):
    store.save_project_state("P001", {
        "marks": {"design_input": "star"},
        "locks": {"design_input": True},
        "visited": ["design_input", "firmware"],
    })
    entry = store.load_project_state("P001")
    assert entry["marks"] == {"design_input": "star"}
    assert entry["locks"] == {"design_input": True}
    assert entry["visited"] == ["design_input", "firmware"]


def test_m187_state_preserves_ignored_draft_ui(tmp_path):
    assert store.set_resume_ignored(
        "P001_MTK12345", "/tmp/x_Draft.yaml", 123.0) is True
    store.save_project_state("P001_MTK12345", {"plan_version": "1.0.0"})
    ignored = store.resume_ignored("P001_MTK12345")
    assert ignored == {"path": "/tmp/x_Draft.yaml", "mtime": 123.0}


def test_m187_state_write_failure_is_silent(tmp_path, monkeypatch):
    blocker = tmp_path / "blocked"
    blocker.write_text("x")           # a file, not a directory
    monkeypatch.setattr(store, "STATE_DIR", blocker)
    monkeypatch.setattr(store, "STATE_FILE",
                        blocker / "yamlbuild_state.json")
    assert store.save_project_state("P001", {"plan_version": "1.0"}) is False
    assert store.set_resume_ignored("P001", "/tmp/x", 1.0) is False
    assert store.resume_ignored("P001") is None


def test_m187_model_visited_roundtrip():
    model = YamlBuildModel()
    model.visited = {"design_input", "firmware", "parse_ict"}
    state = model.to_dict()
    assert state["visited"] == ["design_input", "firmware", "parse_ict"]
    model2 = YamlBuildModel()
    model2.apply_state(state)
    assert model2.visited == {"design_input", "firmware", "parse_ict"}


def test_m187_wizard_visited_roundtrip(qapp):
    from mtkgui.gui.yamlbuild.wizard_shell import YamlBuildWizard
    wizard = YamlBuildWizard()
    try:
        wizard._mark_visited("firmware")
        assert "firmware" in wizard.visited
        assert "firmware" in wizard.model.visited
    finally:
        wizard.deleteLater()
