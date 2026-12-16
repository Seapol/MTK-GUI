# -*- coding: utf-8 -*-
"""M254c: the upload folder is a project setting (root ``local_folder``).

The release YAML is hand-editable, so the module edits it at the text
level: only that one line changes, everything else keeps its formatting.
"""
from __future__ import annotations

import pytest
import yaml

from mtkgui import project_sharepoint as ps
from mtkgui.engine.yaml_validation import validate_project_yaml

PROJECT = """\
# M254 example project (hand written)
plan:
  kind: release
  plan_version: "1.0.0"
yaml_build:
  modules: {}
test_workflow:
  fct_test_cases: []
"""


def _write(tmp_path, text=PROJECT):
    path = tmp_path / "S32N79-RDB-S_96624_plan.yaml"
    path.write_text(text, encoding="utf-8")
    return path


def test_missing_file_or_key_reads_as_empty(tmp_path):
    assert ps.read_local_folder(tmp_path / "absent.yaml") == ""
    path = _write(tmp_path)
    assert ps.read_local_folder(path) == ""


def test_non_string_value_reads_as_empty(tmp_path):
    path = _write(tmp_path, "local_folder: 42\n" + PROJECT)
    assert ps.read_local_folder(path) == ""


def test_append_keeps_the_document_text(tmp_path):
    path = _write(tmp_path)
    ps.write_local_folder(path, "/tmp/reports")
    text = path.read_text(encoding="utf-8")
    assert text.startswith(PROJECT)
    assert text.endswith('local_folder: "/tmp/reports"\n')
    assert ps.read_local_folder(path) == "/tmp/reports"
    # still parses, and only that key was added
    data = yaml.safe_load(text)
    assert data["plan"] == {"kind": "release", "plan_version": "1.0.0"}
    assert data["local_folder"] == "/tmp/reports"


def test_replace_updates_exactly_one_line(tmp_path):
    path = _write(tmp_path, 'local_folder: "/old"\n' + PROJECT)
    ps.write_local_folder(path, "/new")
    text = path.read_text(encoding="utf-8")
    assert text.count("local_folder:") == 1
    assert 'local_folder: "/new"' in text
    assert text.endswith(PROJECT)
    assert "# M254 example project (hand written)" in text


def test_windows_style_path_is_json_escaped(tmp_path):
    path = _write(tmp_path)
    ps.write_local_folder(path, r"C:\Reports\ICT")
    assert yaml.safe_load(path.read_text(encoding="utf-8"))["local_folder"] \
        == r"C:\Reports\ICT"


def test_write_refuses_a_missing_file(tmp_path):
    with pytest.raises(FileNotFoundError):
        ps.write_local_folder(tmp_path / "absent.yaml", "/tmp")


def test_write_refuses_a_non_mapping_document(tmp_path):
    path = _write(tmp_path, "- one\n- two\n")
    with pytest.raises(ValueError):
        ps.write_local_folder(path, "/tmp")
    assert path.read_text(encoding="utf-8") == "- one\n- two\n"


def test_validate_project_yaml_ignores_the_root_key():
    doc = yaml.safe_load(PROJECT)
    without = validate_project_yaml(doc)
    with_folder = validate_project_yaml(dict(doc, local_folder="/tmp/r"))
    assert with_folder == without
    assert not [issue for issue in with_folder
                if "local_folder" in issue.message]
