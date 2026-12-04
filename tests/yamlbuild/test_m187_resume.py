# -*- coding: utf-8 -*-
"""M187-B: draft-newer detection (find_newer_draft)."""
from __future__ import annotations

import os
from datetime import datetime

import pytest
import yaml

from mtkgui import app_paths
from mtkgui.gui.yamlbuild.model import YamlBuildModel
from mtkgui.gui.yamlbuild.resume import find_newer_draft


def _model(core="P001", part="MTK12345"):
    model = YamlBuildModel()
    model.set_params("design_input", {
        "product_id": core, "part_number": part})
    return model


def _write_draft(work, core, part, mtime, name, locks=None):
    doc = {
        "plan": {"core_id": core, "part_number": part},
        "yaml_build": {"locks": locks or {}},
    }
    path = work / core / name
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(yaml.safe_dump(doc), encoding="utf-8")
    os.utime(path, (mtime, mtime))
    return path


def _saved_at(mtime):
    return datetime.fromtimestamp(mtime).isoformat()


def test_m187_find_newer_draft_prefers_latest(tmp_path, monkeypatch):
    monkeypatch.setattr(app_paths, "work_dir", lambda: tmp_path)
    model = _model()
    _write_draft(tmp_path, "P001", "MTK12345", 100.0, "a_Draft.yaml")
    p2 = _write_draft(tmp_path, "P001", "MTK12345", 200.0, "b_Draft.yaml")
    result = find_newer_draft(model)
    assert result["path"] == str(p2)
    assert result["mtime"] == pytest.approx(200.0)


def test_m187_find_newer_draft_skips_older_than_state(tmp_path, monkeypatch):
    monkeypatch.setattr(app_paths, "work_dir", lambda: tmp_path)
    model = _model()
    _write_draft(tmp_path, "P001", "MTK12345", 100.0, "a_Draft.yaml")
    state = {"saved_at": _saved_at(200.0)}
    assert find_newer_draft(model, state) is None


def test_m187_find_newer_draft_respects_dismissed(tmp_path, monkeypatch):
    monkeypatch.setattr(app_paths, "work_dir", lambda: tmp_path)
    model = _model()
    p = _write_draft(tmp_path, "P001", "MTK12345", 100.0, "a_Draft.yaml")
    state = {"ui": {"ignored_draft": {"path": str(p), "mtime": 100.0}}}
    assert find_newer_draft(model, state) is None


def test_m187_find_newer_draft_reports_checks_and_next(tmp_path, monkeypatch):
    monkeypatch.setattr(app_paths, "work_dir", lambda: tmp_path)
    model = _model()
    _write_draft(tmp_path, "P001", "MTK12345", 100.0, "a_Draft.yaml",
                 locks={"design_input": True, "parse_ict": True,
                        "firmware": True})
    result = find_newer_draft(model)
    assert result["checks"] == 3
    assert result["next_label"] == "04 · Station Resources"


def test_m187_find_newer_draft_ignores_unrelated_plan(tmp_path, monkeypatch):
    monkeypatch.setattr(app_paths, "work_dir", lambda: tmp_path)
    model = _model(core="P001", part="MTK12345")
    _write_draft(tmp_path, "P001", "OTHER-PART", 100.0, "a_Draft.yaml")
    assert find_newer_draft(model) is None
