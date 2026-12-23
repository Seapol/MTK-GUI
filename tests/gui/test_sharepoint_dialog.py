# -*- coding: utf-8 -*-
"""Report > SharePoint Upload dialog (user direction 2026-10-14):
site link + connectivity test, local folder picker, real-time sync vs
packaged upload with a period, persisted config.

M254c: the connection section is stored in the STATION config (the
injected ``config_path`` is a plain YAML file in these tests) and the
local folder in the loaded project YAML.
"""
from __future__ import annotations

import pytest
import yaml

pytest.importorskip("PySide6")

from PySide6.QtWidgets import QApplication  # noqa: E402

from mtkgui.engine.uploader import (  # noqa: E402
    MODE_PACKAGED,
    MODE_SYNC,
    FakeSharePoint,
    SharePointUploader,
)
from mtkgui.gui.sharepoint_upload_dialog import (  # noqa: E402
    SharePointUploadDialog,
)


@pytest.fixture(scope="module")
def qapp():
    return QApplication.instance() or QApplication([])


@pytest.fixture(autouse=True)
def no_modals(monkeypatch):
    """Dialog tests never block on a real QMessageBox (the no-folder
    guard warns via _warn -> information -> modal exec)."""
    from PySide6.QtWidgets import QMessageBox
    calls = []

    def fake_information(*args, **kwargs):
        calls.append(args[2] if len(args) > 2 else kwargs.get("text"))
        return QMessageBox.StandardButton.Ok

    monkeypatch.setattr(QMessageBox, "information", fake_information)
    yield calls


def _project_yaml(tmp_path):
    """A minimal release-shaped project YAML (root keys only)."""
    path = tmp_path / "project.yaml"
    path.write_text("plan:\n  kind: release\n", encoding="utf-8")
    return path


def make_dialog(qapp, tmp_path, project_yaml=None, **kwargs):
    """A dialog with an injected fake-transport uploader (no network,
    dedicated state dir, tmp station-config YAML)."""
    outbox = tmp_path / "outbox"
    outbox.mkdir(exist_ok=True)
    uploader = SharePointUploader(
        outbox, state_dir=tmp_path / "state", transport=FakeSharePoint())
    dlg = SharePointUploadDialog(
        None, virtual=True, config_path=tmp_path / "sp_cfg.yaml",
        state_dir=tmp_path / "state", uploader=uploader,
        project_yaml_path=project_yaml, **kwargs)
    return dlg


def test_dialog_defaults_and_field_collection(qapp, tmp_path):
    dlg = make_dialog(qapp, tmp_path)
    try:
        assert dlg.windowTitle() == "SharePoint Upload"
        assert dlg.rb_sync.isChecked()          # default: real-time sync
        assert not dlg.period_combo.isEnabled()
        dlg.site_edit.setText("https://corp.sharepoint.com/ict")
        dlg.folder_edit.setText(str(tmp_path))
        dlg.rb_packaged.setChecked(True)
        dlg.period_combo.setCurrentIndex(
            dlg.period_combo.findData("biweekly"))
        section = dlg.current_section()
        assert section["enabled"] is True
        assert section["site_url"] == "https://corp.sharepoint.com/ict"
        assert section["upload_mode"] == MODE_PACKAGED
        assert section["pack_period"] == "biweekly"
        # packaged mode: pack enabled, sync disabled
        assert dlg.btn_pack.isEnabled() and not dlg.btn_sync.isEnabled()
    finally:
        dlg.deleteLater()


def test_save_config_round_trip(qapp, tmp_path):
    project = _project_yaml(tmp_path)
    dlg = make_dialog(qapp, tmp_path, project_yaml=project)
    try:
        dlg.site_edit.setText("https://corp.sharepoint.com/ict")
        dlg.folder_edit.setText(str(tmp_path))
        dlg.rb_packaged.setChecked(True)
        saved = {}
        dlg.config_saved.connect(saved.update)
        path = dlg.save_config()
        assert path == tmp_path / "sp_cfg.yaml"
        assert path.exists()
        data = yaml.safe_load(path.read_text(encoding="utf-8"))
        assert data["sharepoint"]["site_url"] == \
            "https://corp.sharepoint.com/ict"
        # the folder belongs to the project YAML, never to the station file
        assert "local_folder" not in data["sharepoint"]
        project_doc = yaml.safe_load(project.read_text(encoding="utf-8"))
        assert project_doc["local_folder"] == str(tmp_path)
        assert project_doc["plan"] == {"kind": "release"}
        assert saved["site_url"] == data["sharepoint"]["site_url"]
        # a fresh dialog restores the fields from the same section
        dlg2 = make_dialog(qapp, tmp_path, project_yaml=project)
        try:
            dlg2._apply_section(data["sharepoint"])
            assert dlg2.site_edit.text() == \
                "https://corp.sharepoint.com/ict"
            assert dlg2.folder_edit.text() == str(tmp_path)
            assert dlg2.rb_packaged.isChecked()
        finally:
            dlg2.deleteLater()
    finally:
        dlg.deleteLater()


def test_save_keeps_the_other_station_keys(qapp, tmp_path):
    """M254c: the section goes into the station file - the station's own
    ``station`` / ``equipment`` / ``console`` keys must survive."""
    cfg = tmp_path / "sp_cfg.yaml"
    cfg.write_text(yaml.safe_dump({
        "schema_version": 1,
        "station": {"id": "STN-DEMO-01", "host": "bench", "saved_at": "",
                    "revision": 3},
        "equipment": {"host_pc": {"label": "Host PC"}},
        "sections": {},
        "console": [{"name": "SER1", "kind": "serial", "params": {}}],
        "capabilities": {},
    }, sort_keys=False), encoding="utf-8")
    outbox = tmp_path / "outbox"
    outbox.mkdir(exist_ok=True)
    dlg = SharePointUploadDialog(
        None, virtual=True, config_path=cfg,
        state_dir=tmp_path / "state",
        uploader=SharePointUploader(outbox, state_dir=tmp_path / "state",
                                    transport=FakeSharePoint()))
    try:
        dlg.site_edit.setText("https://corp.sharepoint.com/ict")
        dlg.save_config()
        data = yaml.safe_load(cfg.read_text(encoding="utf-8"))
        assert data["station"]["id"] == "STN-DEMO-01"
        assert data["equipment"] == {"host_pc": {"label": "Host PC"}}
        assert data["console"][0]["name"] == "SER1"
        assert data["sharepoint"]["site_url"] == \
            "https://corp.sharepoint.com/ict"
    finally:
        dlg.deleteLater()


def test_folder_row_is_disabled_without_a_project(qapp, tmp_path):
    dlg = make_dialog(qapp, tmp_path)
    try:
        assert dlg.folder_edit.isEnabled() is False
        assert dlg.btn_browse.isEnabled() is False
        assert dlg.folder_hint.text() == \
            "Open a project YAML to set its local folder."
    finally:
        dlg.deleteLater()


def test_folder_row_is_editable_with_a_project(qapp, tmp_path):
    project = _project_yaml(tmp_path)
    project.write_text(project.read_text(encoding="utf-8")
                       + 'local_folder: "/tmp/reports"\n', encoding="utf-8")
    dlg = make_dialog(qapp, tmp_path, project_yaml=project)
    try:
        assert dlg.folder_edit.isEnabled() is True
        assert dlg.btn_browse.isEnabled() is True
        assert dlg.folder_edit.text() == "/tmp/reports"
        assert dlg.folder_hint.isVisible() is False
    finally:
        dlg.deleteLater()


def test_test_connection_reports_ok(qapp, tmp_path):
    """The connectivity probe runs the engine precheck against the
    injected fake transport: reachable + writable -> OK."""
    dlg = make_dialog(qapp, tmp_path)
    try:
        dlg.site_edit.setText("https://corp.sharepoint.com/ict")
        problems = dlg.test_connection()
        assert problems == []
        assert dlg.conn_status.text().startswith("OK")
        assert "virtual" in dlg.conn_status.text()
    finally:
        dlg.deleteLater()


def test_test_connection_failure(qapp, tmp_path):
    """An offline / denied site reports the honest problem list."""
    outbox = tmp_path / "outbox"
    outbox.mkdir(exist_ok=True)
    fake = FakeSharePoint()
    fake.fail_probe = True
    uploader = SharePointUploader(outbox, state_dir=tmp_path / "state",
                                  transport=fake)
    dlg = SharePointUploadDialog(
        None, virtual=True, config_path=tmp_path / "sp_cfg.yaml",
        state_dir=tmp_path / "state", uploader=uploader)
    try:
        dlg.site_edit.setText("https://corp.sharepoint.com/ict")
        problems = dlg.test_connection()
        # M254d: the stage is named (read = reachability, write = folder)
        assert problems and problems[0].startswith("read failed: HEAD ")
        assert dlg.conn_status.text().startswith("FAIL")
    finally:
        dlg.deleteLater()


def test_sync_now_uploads_folder(qapp, tmp_path, no_modals):
    dlg = make_dialog(qapp, tmp_path)
    try:
        src = tmp_path / "reports"
        src.mkdir()
        # M86: sync carries the certificate manifest only
        (src / "DUT_detail_a.csv").write_text("1,2,3")
        dlg.site_edit.setText("https://corp.sharepoint.com/ict")
        dlg.folder_edit.setText(str(src))
        logs = []
        dlg.action_logged.connect(logs.append)
        results = dlg.sync_now()
        assert len(results) == 1 and results[0].status == "UPLOADED"
        assert any("sharepoint sync" in ln for ln in logs)
        # no folder selected -> the guard warns (mocked) + no upload
        dlg.folder_edit.setText("")
        assert dlg.sync_now() == []
        assert any("Select a local folder" in str(c) for c in no_modals)
    finally:
        dlg.deleteLater()


def test_pack_now_uploads_zip(qapp, tmp_path):
    dlg = make_dialog(qapp, tmp_path)
    try:
        src = tmp_path / "reports"
        src.mkdir()
        (src / "a.csv").write_text("1,2,3")
        dlg.site_edit.setText("https://corp.sharepoint.com/ict")
        dlg.folder_edit.setText(str(src))
        dlg.rb_packaged.setChecked(True)
        result, zpath = dlg.pack_now()
        assert result is not None and result.status == "UPLOADED"
        assert zpath is not None and zpath.exists()
        assert zpath.name.startswith("reports_")
        assert dlg._uploader.config.last_pack_ts > 0
    finally:
        dlg.deleteLater()


# -------------------------------------------------------------------------
# M10-FIX4 F2: virtual mode + empty Site link (placeholder only)
# -------------------------------------------------------------------------


def test_virtual_pack_with_empty_site_succeeds(qapp, tmp_path):
    """Virtual mode: the Site link field only shows a placeholder, so an
    empty value must still pack + upload through FakeSharePoint and
    Test Connection must pass (M10-FIX4 F2)."""
    dlg = make_dialog(qapp, tmp_path)
    try:
        src = tmp_path / "reports"
        src.mkdir()
        (src / "a.csv").write_text("1,2,3")
        assert dlg.site_edit.text() == ""          # placeholder only
        dlg.folder_edit.setText(str(src))
        dlg.rb_packaged.setChecked(True)
        logs = []
        dlg.action_logged.connect(logs.append)
        assert dlg.test_connection() == []
        result, zpath = dlg.pack_now()
        assert result is not None and result.status == "UPLOADED"
        assert zpath is not None and zpath.exists()
        assert any("UPLOADED" in line for line in logs)
        # the saved config still stores the EMPTY field (no fake leak)
        path = dlg.save_config()
        data = yaml.safe_load(path.read_text(encoding="utf-8"))
        assert data["sharepoint"]["site_url"] == ""
    finally:
        dlg.deleteLater()


def test_pack_failure_surfaces_reason(qapp, tmp_path):
    """A failed pack/upload names the real reason in the status log,
    never a bare '-> FAILED' (M10-FIX4 F2)."""
    outbox = tmp_path / "outbox"
    outbox.mkdir(exist_ok=True)
    fake = FakeSharePoint()
    fake.online = False
    uploader = SharePointUploader(outbox, state_dir=tmp_path / "state",
                                  transport=fake)
    dlg = SharePointUploadDialog(
        None, virtual=True, config_path=tmp_path / "sp_cfg.yaml",
        state_dir=tmp_path / "state", uploader=uploader)
    try:
        src = tmp_path / "reports"
        src.mkdir()
        (src / "a.csv").write_text("1,2,3")
        dlg.folder_edit.setText(str(src))
        dlg.rb_packaged.setChecked(True)
        logs = []
        dlg.action_logged.connect(logs.append)
        result, _zpath = dlg.pack_now()
        assert result is not None and result.status == "FAILED"
        failed_lines = [ln for ln in logs if "-> FAILED" in ln]
        assert failed_lines
        assert "upload failed:" in failed_lines[0]
        assert "network down" in failed_lines[0]
    finally:
        dlg.deleteLater()


def test_menu_action_wired(qapp, tmp_path, monkeypatch):
    """Report > SharePoint Upload… is Supervisor-only (M104, 2026-11):
    enabled for Supervisor, disabled for Operator, and the handler opens
    the upload dialog."""
    from PySide6.QtCore import Signal
    from PySide6.QtWidgets import QDialog
    from mtkgui.main_window import MainWindow
    import mtkgui.gui.sharepoint_upload_dialog as sud
    MainWindow.__test__ = False

    class _StubDialog(QDialog):
        action_logged = Signal(str)

        def __init__(self, *args, **kwargs):
            super().__init__()
            created.append(self)

        def exec(self):  # never block the test
            return 0

    win = MainWindow(role="Supervisor", mode="Virtual", fixture="ATE")
    try:
        action = win.report_menu.actions()[-1]
        assert action.text() == "SharePoint Upload…"
        assert action.isEnabled()          # M104: Supervisor-only
        assert "Supervisor only" not in action.toolTip()

        created = []
        monkeypatch.setattr(sud, "SharePointUploadDialog", _StubDialog)
        win._open_sharepoint_upload()
        assert created
    finally:
        win.close()
        win.deleteLater()

    win2 = MainWindow(role="Operator", mode="Virtual", fixture="ATE")
    try:
        action = win2.report_menu.actions()[-1]
        assert action.text() == "SharePoint Upload…"
        assert not action.isEnabled()
        assert action.toolTip() == "Supervisor only"
    finally:
        win2.close()
        win2.deleteLater()


def test_test_connection_ignores_a_second_press_while_probing(qapp, tmp_path):
    """M123: the probe is synchronous on the UI thread, so a queued
    second press would only stack HTTP calls and freeze the window."""
    uploader = SharePointUploader(tmp_path / "outbox",
                                  state_dir=tmp_path / "state",
                                  transport=FakeSharePoint())
    dlg = SharePointUploadDialog(virtual=True, uploader=uploader,
                                 state_dir=tmp_path / "state")
    calls = []

    def fake_probe():
        calls.append(1)
        # a nested press arrives while the first probe is still running
        dlg.test_connection()
        assert not dlg.btn_test.isEnabled()
        return []

    dlg._test_connection = fake_probe
    dlg.test_connection()
    assert len(calls) == 1
    assert dlg.btn_test.isEnabled()      # restored after the probe


# ------------------------------------------------- M254d station save
def _station_with_sections(path):
    path.write_text(yaml.safe_dump({
        "schema_version": 1,
        "station": {"id": "STN-DEMO-01", "host": "bench", "saved_at": "",
                    "revision": 2},
        "equipment": {"host_pc": {"label": "Host PC"}},
        "sections": {},
        "console": [{"name": "SER1", "kind": "serial", "params": {}}],
        "capabilities": {},
    }, sort_keys=False), encoding="utf-8")
    return path


def _dialog_on(qapp, tmp_path, cfg, project=None):
    outbox = tmp_path / "outbox"
    outbox.mkdir(exist_ok=True)
    return SharePointUploadDialog(
        None, virtual=True, config_path=cfg, state_dir=tmp_path / "state",
        uploader=SharePointUploader(outbox, state_dir=tmp_path / "state",
                                    transport=FakeSharePoint()),
        project_yaml_path=project)


def test_save_to_station_config_writes_the_section(qapp, tmp_path):
    cfg = _station_with_sections(tmp_path / "sp_cfg.yaml")
    project = _project_yaml(tmp_path)
    dlg = _dialog_on(qapp, tmp_path, cfg, project)
    try:
        dlg.site_edit.setText("https://corp.sharepoint.com/ict")
        dlg.folder_edit.setText("/tmp/reports")
        dlg._section_cookies = {"fedauth": "F1", "rtfa": "R1"}
        logs = []
        dlg.action_logged.connect(logs.append)
        dlg.btn_save_station.click()
        data = yaml.safe_load(cfg.read_text(encoding="utf-8"))
        section = data["sharepoint"]
        assert section["site_url"] == "https://corp.sharepoint.com/ict"
        assert section["fedauth"] == "F1"
        assert section["rtfa"] == "R1"
        assert section["upload_mode"] in ("sync", "packaged")
        assert "local_folder" not in section
        # the station's own sections survive
        assert data["station"]["id"] == "STN-DEMO-01"
        assert data["equipment"]
        assert data["console"][0]["name"] == "SER1"
        assert any("saved to station config" in line for line in logs)
        # the folder went to the project YAML instead
        assert yaml.safe_load(project.read_text(encoding="utf-8"))[
            "local_folder"] == "/tmp/reports"
    finally:
        dlg.deleteLater()


def test_save_to_station_config_refuses_an_invalid_link(qapp, tmp_path,
                                                        no_modals):
    cfg = tmp_path / "sp_cfg.yaml"
    dlg = _dialog_on(qapp, tmp_path, cfg)
    try:
        dlg.site_edit.setText("not-a-link")
        dlg.btn_save_station.click()
        assert not cfg.exists()
        assert any("Invalid SharePoint link" in str(c) for c in no_modals)
    finally:
        dlg.deleteLater()


def test_guide_page_explains_each_action(qapp, tmp_path):
    dlg = make_dialog(qapp, tmp_path)
    try:
        texts = [label.text() for label in dlg.guide_labels]
        assert len(texts) == 4
        assert "reachable" in texts[0] and "write" in texts[0]
        assert "immediately" in texts[1]
        assert "upload mode" in texts[2]
        assert "keeps running" in texts[3]
        assert dlg.btn_a_test.text() == "Test connection"
        assert dlg.btn_a_upload.text() == "Upload pending now"
        assert dlg.btn_a_advanced.text() == "Advanced…"
        assert dlg.btn_a_close.text() == "Close"
        assert dlg.status_label.text()
    finally:
        dlg.deleteLater()


def test_test_connection_failure_names_stage_and_code(qapp, tmp_path):
    """ISSUE-11 diagnostics: the FAIL line names the stage, the request and
    the HTTP status (a read 200 + write 403 is the SharePoint permission
    case the field report is about)."""
    from mtkgui.engine.uploader import TransportError

    class FakeTransport:
        def head(self, path="", *args, **kwargs):
            return None                     # read: 200

        def mkdirs(self, path="", *args, **kwargs):
            raise TransportError("http 403: https://corp.sharepoint.com/ict")

        def exists(self, path=""):
            return False

    outbox = tmp_path / "outbox"
    outbox.mkdir(exist_ok=True)
    uploader = SharePointUploader(outbox, state_dir=tmp_path / "state",
                                  transport=FakeTransport())
    dlg = SharePointUploadDialog(
        None, virtual=True, config_path=tmp_path / "sp_cfg.yaml",
        state_dir=tmp_path / "state", uploader=uploader)
    try:
        dlg.site_edit.setText("https://corp.sharepoint.com/ict")
        logs = []
        dlg.action_logged.connect(logs.append)
        problems = dlg.test_connection()
        assert problems
        assert "write failed" in problems[0]
        assert "MKCOL" in problems[0]
        assert "403" in problems[0]
        assert "write failed" in dlg.conn_status.text()
        assert "403" in dlg.conn_status.text()
        fail_lines = [line for line in logs
                      if "test connection: FAIL" in line]
        assert fail_lines and "write failed" in fail_lines[0]
        assert "403" in fail_lines[0]
    finally:
        dlg.deleteLater()


def test_sharepoint_state_root_under_work_dir(qapp, tmp_path, monkeypatch):
    """M262: the session store lives in work/, outside _internal."""
    from mtkgui.gui import shopfloor_worker

    work = tmp_path / "work"
    monkeypatch.setenv("MTKGUI_WORK_DIR", str(work))
    assert shopfloor_worker.state_root() == work / "sharepoint_state"
    dlg = SharePointUploadDialog(virtual=True,
                                 config_path=tmp_path / "station.yaml")
    try:
        assert dlg._state_root == work / "sharepoint_state"
    finally:
        dlg.deleteLater()


def test_site_combo_is_editable_and_keeps_url_history(qapp, tmp_path):
    project = _project_yaml(tmp_path)
    dlg = make_dialog(qapp, tmp_path, project_yaml=project)
    try:
        assert dlg.site_combo.isEditable() is True
        assert dlg.site_edit is dlg.site_combo.lineEdit()
        dlg.site_edit.setText("https://corp.sharepoint.com/a")
        dlg.save_config()
        dlg.site_edit.setText("https://corp.sharepoint.com/b")
        dlg.save_config()
        section = dlg.current_section()
        assert section["site_url"] == "https://corp.sharepoint.com/b"
        assert section["site_urls"][:2] == [
            "https://corp.sharepoint.com/b",
            "https://corp.sharepoint.com/a"]
    finally:
        dlg.deleteLater()


def test_local_folder_and_upload_mode_share_one_row(qapp, tmp_path):
    dlg = make_dialog(qapp, tmp_path)
    try:
        assert dlg.upload_row.count() == 2
        first = dlg.upload_row.itemAt(0).widget()
        second = dlg.upload_row.itemAt(1).widget()
        assert first is not None and second is not None
        assert first is not second
        assert first.title() == "Local Folder"
        assert second.title() == "Upload Mode"
    finally:
        dlg.deleteLater()
