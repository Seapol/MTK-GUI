# -*- coding: utf-8 -*-
"""M191 commit 1 - project workspace roots and the station config home."""
from __future__ import annotations

import json

from mtkgui import app_paths


def test_projects_dir_defaults_to_program_dir_projects(monkeypatch, tmp_path):
    monkeypatch.delenv("MTKGUI_PROJECTS_DIR", raising=False)
    monkeypatch.setattr(app_paths, "program_dir", lambda: tmp_path)
    assert app_paths.projects_dir() == tmp_path / "projects"


def test_projects_dir_env_override(monkeypatch, tmp_path):
    target = tmp_path / "custom-projects"
    monkeypatch.setenv("MTKGUI_PROJECTS_DIR", str(target))
    assert app_paths.projects_dir() == target


def test_resolve_tenant_base_uses_projects(monkeypatch, tmp_path):
    from mtkgui.gui import shell

    monkeypatch.delenv("MTKGUI_TENANT_BASE", raising=False)
    monkeypatch.delenv("MTKGUI_PROJECTS_DIR", raising=False)
    monkeypatch.setattr(app_paths, "program_dir", lambda: tmp_path)
    assert shell.resolve_tenant_base() == str(tmp_path / "projects")


def test_report_default_root_ignores_legacy_work_setting(monkeypatch,
                                                         tmp_path):
    from mtkgui import report_paths

    monkeypatch.delenv("MTKGUI_REPORT_HOME", raising=False)
    cfg = tmp_path / "config"
    cfg.mkdir()
    projects = tmp_path / "projects"
    work = tmp_path / "work"
    monkeypatch.setattr(report_paths, "config_dir", lambda: cfg)
    monkeypatch.setattr(report_paths, "projects_dir", lambda: projects)
    monkeypatch.setattr(report_paths, "work_dir", lambda: work)

    saved = {"root": str(work / "Reports")}
    cfg_file = cfg / "report_paths.json"
    cfg_file.write_text(json.dumps(saved), encoding="utf-8")

    assert report_paths.report_root() == projects
    # the saved setting is ignored on read, never rewritten
    assert json.loads(cfg_file.read_text(encoding="utf-8")) == saved


def test_assets_default_tenant_base_uses_projects(monkeypatch, tmp_path):
    from mtkgui.engine import assets_config

    monkeypatch.delenv("MTKGUI_TENANT_BASE", raising=False)
    monkeypatch.setattr(app_paths, "program_dir", lambda: tmp_path)
    assert assets_config.default_tenant_base() == str(tmp_path / "projects")


def test_station_path_is_under_config_dir(monkeypatch, tmp_path):
    from mtkgui import station_config

    cfg = tmp_path / "config"
    monkeypatch.setattr(app_paths, "config_dir", lambda: cfg)
    assert station_config.station_path() == cfg / station_config.STATION_FILE_NAME


def test_migrate_legacy_station_copies_and_keeps_old(monkeypatch, tmp_path):
    from mtkgui import station_config

    work = tmp_path / "work"
    work.mkdir()
    cfg = tmp_path / "config"
    old = work / station_config.STATION_FILE_NAME
    old.write_text("legacy: true\n", encoding="utf-8")
    monkeypatch.setattr(app_paths, "work_dir", lambda: work)
    monkeypatch.setattr(app_paths, "config_dir", lambda: cfg)

    result = station_config.migrate_legacy_station()

    new = cfg / station_config.STATION_FILE_NAME
    assert result == new
    assert new.read_text(encoding="utf-8") == "legacy: true\n"
    assert old.exists()


def test_migrate_legacy_station_does_not_overwrite_new(monkeypatch, tmp_path):
    from mtkgui import station_config

    work = tmp_path / "work"
    work.mkdir()
    cfg = tmp_path / "config"
    cfg.mkdir()
    old = work / station_config.STATION_FILE_NAME
    old.write_text("legacy: true\n", encoding="utf-8")
    new = cfg / station_config.STATION_FILE_NAME
    new.write_text("current: true\n", encoding="utf-8")
    monkeypatch.setattr(app_paths, "work_dir", lambda: work)
    monkeypatch.setattr(app_paths, "config_dir", lambda: cfg)

    assert station_config.migrate_legacy_station() is None
    assert new.read_text(encoding="utf-8") == "current: true\n"
    assert old.exists()


def test_performance_log_is_under_logs_performance(monkeypatch, tmp_path):
    from mtkgui import startup_timing as st

    logs = tmp_path / "logs"
    monkeypatch.setattr(app_paths, "logs_dir", lambda: logs)
    monkeypatch.setattr(st, "_LOG", None)
    monkeypatch.setattr(st, "_LOG_RESOLVED", False)

    path = st.log_file_path()

    assert path is not None
    assert path.parent == logs / "performance"
    assert path.parent.is_dir()
