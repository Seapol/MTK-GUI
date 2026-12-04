# -*- coding: utf-8 -*-
"""M187-B: the wizard resume strip wiring (continue signal, goto next)."""
from __future__ import annotations

import os

import pytest

pytest.importorskip("PySide6")

import yaml  # noqa: E402

from PySide6.QtWidgets import QApplication  # noqa: E402

from mtkgui import app_paths  # noqa: E402
from mtkgui.gui.yamlbuild import store  # noqa: E402
from mtkgui.gui.yamlbuild.wizard_shell import YamlBuildWizard  # noqa: E402


@pytest.fixture(scope="module")
def qapp():
    return QApplication.instance() or QApplication([])


def _wizard_with_draft(qapp, tmp_path, monkeypatch):
    monkeypatch.setattr(app_paths, "work_dir", lambda: tmp_path)
    wizard = YamlBuildWizard()
    wizard.model.set_params("design_input", {
        "product_id": "P001", "part_number": "MTK12345"})
    doc = {"plan": {"core_id": "P001", "part_number": "MTK12345"},
           "yaml_build": {"locks": {"design_input": True}}}
    path = tmp_path / "P001" / "x_Draft.yaml"
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(yaml.safe_dump(doc), encoding="utf-8")
    os.utime(path, (100.0, 100.0))
    return wizard, path


def test_m187_wizard_resume_strip_continue_signal(qapp, tmp_path,
                                                  monkeypatch):
    monkeypatch.setattr(app_paths, "work_dir", lambda: tmp_path)
    monkeypatch.setattr(store, "STATE_DIR", tmp_path / "state")
    monkeypatch.setattr(store, "STATE_FILE",
                        tmp_path / "state" / "yamlbuild_state.json")
    wizard = YamlBuildWizard()
    try:
        wizard.model.set_params("design_input", {
            "product_id": "P001", "part_number": "MTK12345"})
        doc = {"plan": {"core_id": "P001", "part_number": "MTK12345"},
               "yaml_build": {"locks": {"design_input": True}}}
        path = tmp_path / "P001" / "x_Draft.yaml"
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(yaml.safe_dump(doc), encoding="utf-8")
        os.utime(path, (100.0, 100.0))

        seen = []
        wizard.resume_continue_requested.connect(seen.append)
        wizard.refresh_resume_strip()
        assert wizard.resume_strip.candidate() is not None
        wizard.resume_strip.btn_continue.click()
        assert seen == [str(path)]
    finally:
        wizard.deleteLater()


def test_m187_wizard_goto_next_unlocked(qapp):
    wizard = YamlBuildWizard()
    try:
        for key in ("design_input", "parse_ict", "firmware"):
            wizard.model.set_locked(key, True)
        wizard._refresh()
        assert wizard.goto_next_unlocked() == "equipment"
        assert wizard.current == "equipment"
    finally:
        wizard.deleteLater()


def test_m187_wizard_persists_visited_state(qapp, tmp_path, monkeypatch):
    """The mounted wizard is the visible editor: a node visit must reach
    work/state, not only the in-memory model."""
    monkeypatch.setattr(store, "STATE_DIR", tmp_path / "state")
    monkeypatch.setattr(store, "STATE_FILE",
                        tmp_path / "state" / "yamlbuild_state.json")
    wizard = YamlBuildWizard()
    try:
        wizard.model.set_params("design_input", {
            "product_id": "P001", "part_number": "MTK12345"})
        wizard._mark_visited("firmware")
        entry = store.load_project_state("P001_MTK12345")
        assert entry is not None
        assert "firmware" in entry["visited"]
    finally:
        wizard.deleteLater()
