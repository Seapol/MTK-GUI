# -*- coding: utf-8 -*-
"""M191 commit 2 - node 01 creates the per-project workspace folder."""
from __future__ import annotations

import hashlib
import json
from datetime import datetime

from mtkgui.gui.yamlbuild import project_folder as pf
from mtkgui.gui.yamlbuild import steps_v2 as sv
from mtkgui.gui.yamlbuild.model import YamlBuildModel

VALUES = {
    "product_id": "96317",
    "part_number": "FRDM-IMXRT700",
    "sw_version": "Rev A",
    "hw_version": "Rev B",
    "batch": "MP (Production)",
}


def _model(values=None) -> YamlBuildModel:
    model = YamlBuildModel()
    model.set_params("design_input", dict(values or VALUES))
    return model


# ------------------------------------------------------------------ naming
def test_project_folder_name_rev_a():
    assert pf.project_folder_name(
        "96317", "FRDM-IMXRT700", "Rev A") == "96317_FRDM-IMXRT700_RevA"


def test_project_folder_name_removes_spaces():
    assert pf.project_folder_name(
        " 96317 ", "FRDM IMXRT 700", "Rev B") == "96317_FRDMIMXRT700_RevB"


def test_project_folder_name_sanitizes_forbidden_chars():
    assert pf.project_folder_name(
        "A:B", "C/D", "E\\F") == "A-B_C-D_E-F"


def test_project_folder_name_reserved_windows_name():
    assert pf.project_folder_name(
        "CON", "PRN", "AUX") == "_CON_PRN_AUX"


def test_project_folder_name_caps_length_deterministically():
    product, part, sw = "A" * 80, "B" * 80, "C" * 20
    raw = f"{product}_{part}_{sw}"
    expected = (raw[:111] + "_"
                + hashlib.sha1(raw.encode("utf-8")).hexdigest()[:8])
    name = pf.project_folder_name(product, part, sw)
    assert name == expected
    assert len(name) == 120
    assert name == pf.project_folder_name(product, part, sw)


# ------------------------------------------------------------------ ensure
def test_ensure_creates_folder_subdirs_and_project_json(tmp_path):
    now = datetime(2026, 12, 6, 10, 15, 30)
    result = pf.ensure_project_folder(tmp_path / "projects", dict(VALUES),
                                      now=now)

    assert result["status"] == pf.STATUS_CREATED
    target = tmp_path / "projects" / "96317_FRDM-IMXRT700_RevA"
    assert result["path"] == target
    assert result["name"] == "96317_FRDM-IMXRT700_RevA"
    for child in ("assets", "exports"):
        assert (target / child).is_dir()
    assert not (target / "runs").exists()
    payload = json.loads(
        (target / "project.json").read_text(encoding="utf-8"))
    assert payload["schema_version"] == 1
    assert payload["created_at"] == "2026-12-06T10:15:30"
    assert payload["core_id"] == "96317"
    assert payload["part_number"] == "FRDM-IMXRT700"
    assert payload["sw_version"] == "Rev A"
    assert payload["hw_version"] == "Rev B"
    assert payload["batch"] == "MP (Production)"
    assert payload["folder_name"] == "96317_FRDM-IMXRT700_RevA"
    assert payload["assets_folder"] == str(target / "assets")
    assert payload["copy_builtin_assets"] is True
    assert payload["dut_report_folder"].endswith("DUT_Reports/96317/runs")


def test_ensure_existing_folder_writes_nothing(tmp_path):
    target = tmp_path / "projects" / "96317_FRDM-IMXRT700_RevA"
    target.mkdir(parents=True)
    marker = target / "marker.txt"
    marker.write_text("keep", encoding="utf-8")

    result = pf.ensure_project_folder(tmp_path / "projects", dict(VALUES))

    assert result["status"] == pf.STATUS_EXISTS
    assert result["path"] == target
    assert marker.read_text(encoding="utf-8") == "keep"
    assert not (target / "project.json").exists()
    assert not (target / "assets").exists()


def test_ensure_invalid_when_one_field_blank(tmp_path):
    values = dict(VALUES)
    values["batch"] = ""
    result = pf.ensure_project_folder(tmp_path / "projects", values)

    assert result["status"] == pf.STATUS_INVALID
    assert result["message"] == (
        "Core ID, Product Part #, FSW Revision, 700 HW Revision and "
        "Batch # are all required")
    assert not (tmp_path / "projects").exists()


def test_project_json_atomic_no_tmp_left(tmp_path):
    result = pf.ensure_project_folder(tmp_path / "projects", dict(VALUES))

    target = result["path"]
    assert (target / "project.json").is_file()
    assert not (target / "project.json.tmp").exists()


# ----------------------------------------------------- wizard integration
def test_ensure_project_tree_uses_projects_root(tmp_path, monkeypatch):
    monkeypatch.setenv("MTKGUI_PROJECTS_DIR", str(tmp_path / "projects"))

    tree = sv.ensure_project_tree(_model())

    assert tree.parent == tmp_path / "projects"
    assert tree.name == "96317_FRDM-IMXRT700_RevA"
    assert (tree / "project.json").is_file()


def test_save_draft_writes_inside_project_folder(tmp_path, monkeypatch):
    monkeypatch.setenv("MTKGUI_PROJECTS_DIR", str(tmp_path / "projects"))

    path = sv.save_draft(_model())

    assert path.is_file()
    assert path.parent.parent == tmp_path / "projects"
    assert path.name.endswith("_Draft.yaml")


def test_default_out_dir_is_project_folder(tmp_path, monkeypatch):
    from mtkgui.gui.yamlbuild.apply_save_panel import default_out_dir

    monkeypatch.setenv("MTKGUI_PROJECTS_DIR", str(tmp_path / "projects"))

    folder = default_out_dir(_model())

    assert folder.parent == tmp_path / "projects"
    assert folder.name == "96317_FRDM-IMXRT700_RevA"


def test_resume_scans_projects(tmp_path, monkeypatch):
    from mtkgui.gui.yamlbuild.resume import find_newer_draft

    projects = tmp_path / "projects"
    monkeypatch.setenv("MTKGUI_PROJECTS_DIR", str(projects))
    values = {"product_id": "PROJRESUME", "part_number": "PART-RESUME"}
    model = _model(values)

    folder = projects / "PROJRESUME_PART-RESUME_NA"
    folder.mkdir(parents=True)
    draft = folder / "PROJRESUME_PART-RESUME_Draft.yaml"
    draft.write_text(
        "plan:\n  core_id: PROJRESUME\n  part_number: PART-RESUME\n",
        encoding="utf-8")

    result = find_newer_draft(model)

    assert result is not None
    assert result["path"] == str(draft)
