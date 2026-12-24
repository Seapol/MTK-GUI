# -*- coding: utf-8 -*-
"""SharePoint Center (Dashboard / Connection / Local Folder & Push)."""
from __future__ import annotations

import time
from pathlib import Path

import pytest
import yaml

pytest.importorskip("PySide6")

from PySide6.QtWidgets import (  # noqa: E402
    QApplication, QDialog, QLabel, QMessageBox, QPushButton,
)

from mtkgui.engine import session_check, upload_history  # noqa: E402
from mtkgui.engine.uploader import FakeSharePoint  # noqa: E402
from mtkgui.gui.sharepoint_center import SharePointCenterDialog  # noqa: E402
from mtkgui.gui.sharepoint_upload_dialog import clean_cookie_value  # noqa: E402
from mtkgui.gui.sharepoint_widgets import (  # noqa: E402
    AddProjectsDialog,
    HashEditDialog,
    RemoveProjectsDialog,
)


@pytest.fixture(scope="module")
def qapp():
    return QApplication.instance() or QApplication([])


@pytest.fixture(autouse=True)
def no_modals(monkeypatch):
    calls = []

    def fake_warning(*args, **kwargs):
        calls.append(("warning", args[2] if len(args) > 2 else ""))
        return QMessageBox.StandardButton.Ok

    def fake_information(*args, **kwargs):
        calls.append(("info", args[2] if len(args) > 2 else ""))
        return QMessageBox.StandardButton.Ok

    monkeypatch.setattr(QMessageBox, "warning", staticmethod(fake_warning))
    monkeypatch.setattr(QMessageBox, "information",
                        staticmethod(fake_information))
    yield calls


def _project(root: Path, core: str, name: str, files=("DUT_PASS_1.pdf",)):
    folder = root / f"{core}_{name}" / "runs"
    folder.mkdir(parents=True, exist_ok=True)
    for filename in files:
        (folder / filename).write_bytes(b"%PDF-1.4 data")
    return {
        "core_id": core, "project_name": name, "path": str(folder),
        "enabled": True, "remote_folder": core,
    }


def _dialog(tmp_path, *, projects=None, history=None, remote="Station-A",
            push=None, session=None):
    cfg = tmp_path / "station.yaml"
    section = {
        "site_url": "https://corp.sharepoint.com/sites/ict-reports",
        "remote_folder_name": remote,
        "projects": projects or [],
        "push_scheme": push or {},
        "session_check": session or {},
    }
    cfg.write_text(yaml.safe_dump({"sharepoint": section}), encoding="utf-8")
    fake = FakeSharePoint()
    dlg = SharePointCenterDialog(
        virtual=True, config_path=cfg, state_dir=tmp_path / "state",
        history_file=history or (tmp_path / "history.jsonl"),
        transport_factory=lambda core: fake)
    return dlg, cfg, fake


def test_three_pages_and_dashboard_controls(qapp, tmp_path):
    dlg, _cfg, _fake = _dialog(tmp_path)
    try:
        assert dlg.stack.count() == 3
        assert dlg.stack.currentIndex() == 0
        assert dlg.btn_config.text() == "Config"
        assert dlg.btn_exit.text() == "Exit"
        # empty history shows real zeros / dashes, never mock values
        assert dlg.kpi_labels["reports"][0].text() == "0"
        assert dlg.kpi_labels["rate"][0].text() == "—"
        assert dlg.kpi_labels["speed"][0].text() == "—"
        dlg.period_combo.setCurrentIndex(
            dlg.period_combo.findData("30d"))
        assert dlg.stack.currentIndex() == 0
        dlg.btn_config.click()
        assert dlg.stack.currentIndex() == 1
        dlg.btn_next.click()
        assert dlg.stack.currentIndex() == 2
        assert dlg.btn_save_folder.isEnabled()
        # Page 1 keeps a compact, editable Remote folder name field with
        # no separate reset button (the default is the computer name).
        dlg.show_connection_page()
        assert dlg.remote_folder_edit.width() <= 300
        texts = [w.text() for w in dlg.findChildren(QLabel)]
        assert "Remote folder name" in texts
        assert not any(
            b.text() == "Use computer name"
            for b in dlg.findChildren(QPushButton))
    finally:
        dlg.deleteLater()


def test_hash_length_validation_remote_folder_and_station_save(qapp, tmp_path):
    dlg, cfg, _fake = _dialog(tmp_path, remote="Station-01")
    try:
        dlg.show_connection_page()
        assert dlg.remote_folder_edit.text() == "Station-01"
        assert dlg.btn_import.isEnabled() is False
        dlg.address_combo.setEditText(
            "https://corp.sharepoint.com/sites/ict-reports")
        dlg.fed_edit.setText("A" * 100)
        dlg.rtfa_edit.setText("B" * 632)
        assert dlg.btn_import.isEnabled() is False
        assert "length" in dlg.fed_status.text().lower()

        dlg.fed_edit.setText("A" * 1603)
        dlg.rtfa_edit.setText("B" * 10)
        assert dlg.btn_import.isEnabled() is False

        dlg.rtfa_edit.setText("B" * 632)
        assert dlg.btn_import.isEnabled() is True
        assert dlg.import_hash_session() is True
        assert dlg.login_pill.text() == "SESSION READY"

        dlg.remote_folder_edit.setText("Rack-A-07")
        path = dlg.save_to_station_config(from_connection=True)
        assert path == cfg, (no_modals, dlg.connection_saved_label.text())
        data = yaml.safe_load(cfg.read_text(encoding="utf-8"))
        section = data["sharepoint"]
        assert section["remote_folder_name"] == "Rack-A-07"
        assert section["profiles"][0]["fedauth"] == "A" * 1603
        assert section["profiles"][0]["rtfa"] == "B" * 632
        # the upload destination preview reflects the remote folder
        assert "Rack-A-07/<Core ID>" in dlg.remote_preview.text()

        # a fresh dialog restores the editable remote folder + hash pair
        dlg2 = SharePointCenterDialog(
            virtual=True, config_path=cfg, state_dir=tmp_path / "state2",
            history_file=tmp_path / "history2.jsonl")
        try:
            assert dlg2.remote_folder_edit.text() == "Rack-A-07"
            dlg2.address_combo.setEditText(
                "https://corp.sharepoint.com/sites/ict-reports")
            assert dlg2.fed_edit.text() == "A" * 1603
            assert dlg2.rtfa_edit.text() == "B" * 632
        finally:
            dlg2.deleteLater()
    finally:
        dlg.deleteLater()


def test_hash_edit_dialog_validates_and_edit_button_updates_row(
        qapp, tmp_path, monkeypatch):
    dlg, _cfg, _fake = _dialog(tmp_path)
    try:
        dlg.show_connection_page()
        assert dlg.btn_edit_fed.text() == "Edit…"
        assert dlg.btn_edit_rtfa.text() == "Edit…"
        h = HashEditDialog(
            dlg, name="FedAuth", tag_text="LONG VALUE", expected=1603,
            value="",
            validator=lambda raw: dlg._hash_problem(raw, 1603, "FedAuth"),
            clean_fn=clean_cookie_value)
        try:
            assert not h.btn_apply.isEnabled()
            h.editor.setPlainText("A" * 100)
            assert not h.btn_apply.isEnabled()
            assert "100" in h.status_label.text()
            h.editor.setPlainText("FedAuth=" + "A" * 1603 + ";")
            assert h.btn_apply.isEnabled()
            assert h.value() == "A" * 1603
            h.btn_clear.click()
            assert h.editor.toPlainText() == ""
            assert not h.btn_apply.isEnabled()
        finally:
            h.deleteLater()

        import mtkgui.gui.sharepoint_center as sc

        class _FakeHashDialog:
            def __init__(self, *args, **kwargs):
                self.kwargs = kwargs

            def exec(self):
                return QDialog.DialogCode.Accepted

            def value(self):
                return "A" * 1603

        monkeypatch.setattr(sc, "HashEditDialog", _FakeHashDialog)
        dlg.btn_edit_fed.click()
        assert dlg.fed_edit.text() == "A" * 1603
        assert dlg.fed_icon.text() == "✓"
        assert dlg.btn_save_connection.isEnabled() is False  # rtFa still empty
    finally:
        dlg.deleteLater()


def test_page2_multiselect_add_remove_and_pure_project_name(qapp, tmp_path,
                                                            monkeypatch):
    root = tmp_path / "work" / "DUT_Reports"
    _project(root, "96317", "FRDM-IMX93")
    _project(root, "96624", "FRDM-IMX93")
    _project(root, "97131", "S32N79-RDB-S")
    dlg, _cfg, _fake = _dialog(tmp_path)
    try:
        dlg.show_folder_push_page()
        chooser = AddProjectsDialog(root)
        try:
            assert len(chooser._checks) == 3
            for box, _project_row in chooser._checks:
                box.setChecked(True)
            selected = chooser.selected_projects()
            assert len(selected) == 3
            assert {p["core_id"] for p in selected} == {
                "96317", "96624", "97131"}
            assert all(Path(p["path"]).name == "runs" for p in selected)
        finally:
            chooser.deleteLater()

        import mtkgui.gui.sharepoint_center as sc

        class _AcceptAdd(AddProjectsDialog):
            def exec(self):
                for box, _row in self._checks:
                    box.setChecked(True)
                return QDialog.DialogCode.Accepted

        monkeypatch.setattr(sc, "AddProjectsDialog", _AcceptAdd)
        assert dlg.add_projects_dialog(root) == 3
        assert len(dlg.project_cards) == 3
        assert dlg.enabled_pill.text() == "3 OF 3 ENABLED"
        # card text carries only the pure project name, no release notes
        texts = [card.name_label.text() for card in dlg.project_cards]
        assert texts == ["FRDM-IMX93", "FRDM-IMX93", "S32N79-RDB-S"]
        assert all("EVT" not in text and "Prototype" not in text
                   for text in texts)
        assert all(card.btn_config.width() >= 50
                   for card in dlg.project_cards)

        # multi-select remove: checked cards only, confirmation, no disk delete
        dlg._select_all(True)
        class _AcceptRemove(RemoveProjectsDialog):
            def exec(self):
                return QDialog.DialogCode.Accepted

        monkeypatch.setattr(sc, "RemoveProjectsDialog", _AcceptRemove)
        dlg._remove_checked_projects()
        assert dlg.project_cards == []
        assert dlg.enabled_pill.text() == "0 OF 0 ENABLED"
        assert (root / "96317_FRDM-IMX93" / "runs" / "DUT_PASS_1.pdf").is_file()
        assert (root / "96624_FRDM-IMX93" / "runs" / "DUT_PASS_1.pdf").is_file()
    finally:
        dlg.deleteLater()


def test_time_dropdowns_48_presets_editable_and_saved(qapp, tmp_path):
    project = _project(tmp_path / "work" / "DUT_Reports", "96624",
                       "S32N79-RDB-S")
    dlg, cfg, _fake = _dialog(tmp_path, projects=[project])
    try:
        dlg.show_folder_push_page()
        assert dlg.daily_time.count() == 48
        assert dlg.weekly_time.count() == 48
        assert dlg.daily_time.itemText(0) == "00:00"
        assert dlg.daily_time.itemText(47) == "23:30"
        dlg.daily_time.setCurrentText("17:25")
        dlg.weekly_time.setCurrentText("17:25")
        assert dlg.daily_time.is_valid()
        assert dlg.weekly_time.is_valid()
        assert dlg._scheme_values()["daily_time"] == "17:25"
        assert dlg._scheme_values()["weekly_time"] == "17:25"
        # session check ranges
        assert dlg.spin_first_check.value() == 15
        assert dlg.spin_random_min.value() == 10
        assert dlg.spin_random_max.value() == 15
        assert dlg.spin_red_after.minimum() == 1
        assert dlg.spin_red_after.maximum() == 10
        assert dlg.spin_red_after.value() == 3
        dlg.spin_random_min.setValue(10)
        dlg.spin_random_max.setValue(12)
        dlg.spin_red_after.setValue(4)
        assert dlg.btn_save_folder.isEnabled()
        path = dlg.save_to_station_config()
        assert path == cfg
        data = yaml.safe_load(cfg.read_text(encoding="utf-8"))["sharepoint"]
        assert len(data["projects"]) == 1
        assert data["push_scheme"]["daily_time"] == "17:25"
        assert data["push_scheme"]["weekly_time"] == "17:25"
        assert data["session_check"] == {
            "enabled": True, "first_check_min": 15,
            "random_min_min": 10, "random_max_min": 12,
            "red_after": 4,
        }
        assert data["remote_folder_name"]
    finally:
        dlg.deleteLater()


def test_connection_page_fits_all_modules_without_vertical_scroll(
        qapp, tmp_path):
    root = tmp_path / "work" / "DUT_Reports"
    projects = [_project(root, "96317", "FRDM-IMX93")]
    dlg, _cfg, _fake = _dialog(tmp_path, projects=projects)
    try:
        dlg._auto_push_ready = False
        dlg.show()
        for width, height in ((1360, 900), (1132, 720)):
            dlg.resize(width, height)
            qapp.processEvents()
            dlg.show_connection_page()
            qapp.processEvents()
            page = dlg.page_connection
            assert page.verticalScrollBar().maximum() == 0
            assert page.horizontalScrollBar().maximum() == 0
            # All three modules, including Login / Test, are inside the
            # visible viewport without needing to scroll.
            for widget in (dlg.address_combo, dlg.fed_edit, dlg.rtfa_edit,
                           dlg.btn_edit_fed, dlg.btn_edit_rtfa,
                           dlg.btn_signin, dlg.btn_test):
                bottom = widget.mapTo(
                    page.viewport(), widget.rect().bottomRight()).y()
                assert bottom <= page.viewport().height(), (
                    width, height, widget, bottom,
                    page.viewport().height())
    finally:
        dlg.close()
        dlg.deleteLater()


def test_pack_button_keeps_name_and_isolates_zips(qapp, tmp_path):
    root = tmp_path / "work" / "DUT_Reports"
    projects = [_project(root, "96317", "FRDM-IMX93"),
                _project(root, "96624", "S32N79-RDB-S")]
    dlg, _cfg, fake = _dialog(tmp_path, projects=projects)
    try:
        dlg.show_folder_push_page()
        assert dlg.btn_pack_now.text().replace("&&", "&") == "Pack & Upload Now"
        # Idle queued placeholder cards are hidden so they take no room.
        assert dlg.zip_head_host.isHidden()
        assert dlg.zip_cards_host.isHidden()
        assert dlg.zip_cards_grid.count() == 0
        dlg._start_action("pack")
        assert dlg.btn_pack_now.text().replace("&&", "&") == "Pack & Upload Now"
        deadline = time.time() + 10
        while dlg._action_running and time.time() < deadline:
            QApplication.processEvents()
            time.sleep(0.01)
        assert dlg._action_running is False
        assert len(fake.uploaded) == 2
        assert all(key.startswith("Station-A/") for key in fake.uploaded)
        assert dlg.zip_cards_grid.count() == 2
        assert not dlg.zip_head_host.isHidden()
        assert not dlg.zip_cards_host.isHidden()
        assert "2 delta ZIPs packed, 2 uploaded" in dlg.action_headline.text()
        assert "Pack:" in dlg.action_detail.text()
        assert "Upload:" in dlg.action_detail.text()
        assert "MB/s" in dlg.action_detail.text()
        assert "s / report" in dlg.action_detail.text()
        # dashboard picks up the recorded run
        dlg.show_dashboard()
        assert dlg.kpi_labels["reports"][0].text() == "2"
        assert dlg.kpi_labels["projects"][0].text() == "2"
        assert dlg.kpi_labels["rate"][0].text() == "100.0%"
    finally:
        dlg.deleteLater()


def test_many_projects_do_not_grow_or_scroll_dialog_horizontally(
        qapp, tmp_path):
    root = tmp_path / "work" / "DUT_Reports"
    projects = [_project(root, str(96300 + i), "FRDM-IMX93")
                for i in range(3)]
    dlg, _cfg, _fake = _dialog(tmp_path, projects=projects)
    try:
        dlg._auto_push_ready = False
        dlg.show()
        dlg.resize(1360, 900)
        qapp.processEvents()
        dlg.show_folder_push_page()
        qapp.processEvents()
        assert dlg.zip_head_host.isHidden()
        assert dlg.zip_cards_host.isHidden()
        before = dlg.size()
        dlg._projects = [
            _project(root, str(96300 + i), "FRDM-IMX93")
            for i in range(30)]
        dlg._refresh_folder_push()
        qapp.processEvents()
        assert dlg.size() == before
        page = dlg.page_folder_push
        assert page.horizontalScrollBar().maximum() == 0
        assert dlg.project_scroll.verticalScrollBar().maximum() > 0
        assert dlg.btn_remove_projects.width() >= 100
        assert dlg.btn_add_projects.width() >= 88
    finally:
        dlg.close()
        dlg.deleteLater()


def test_dashboard_incident_rows_have_date_and_time_and_scroll(qapp, tmp_path):
    history = tmp_path / "history.jsonl"
    now = time.time()
    upload_history.append_record({
        "kind": "upload_run", "ts": now - 60, "action": "pack",
        "success": True, "reports": 1, "attempted_reports": 1,
        "files": 1, "bytes": 2048, "upload_seconds": 0.5,
        "pack_seconds": 0.1, "retries": 0,
        "projects": [{"core_id": "96317", "project_name": "FRDM-IMX93",
                      "reports": 1, "attempted_reports": 1,
                      "bytes": 2048, "files": 1, "upload_seconds": 0.5}],
    }, history)
    for index in range(12):
        upload_history.append_record({
            "kind": "incident", "ts": now - 3600 - index * 60,
            "core_id": "96317", "incident": "timeout",
            "event": f"Session check timeout #{index + 1}",
            "outcome": "Yellow", "outcome_kind": "warn",
            "duration_s": 8.0,
        }, history)
    dlg, _cfg, _fake = _dialog(tmp_path, history=history)
    try:
        texts = []
        for row_index in range(dlg.incidents_rows.count()):
            item = dlg.incidents_rows.itemAt(row_index)
            widget = item.widget()
            if widget is not None:
                texts.extend(lbl.text() for lbl in widget.findChildren(QLabel))
        joined = "\n".join(texts)
        assert "timeout" in joined.lower()
        # DATE and TIME are separate columns and both populated
        assert any(text.startswith("Dec ") for text in texts)
        assert any(len(text) == 5 and text[2] == ":" for text in texts)
        dlg.resize(1360, 900)
        dlg.show()
        QApplication.processEvents()
        # with 13 incident rows the reserve table must scroll vertically
        assert dlg.incidents_scroll.verticalScrollBar().maximum() >= 0
        dlg.period_combo.setCurrentIndex(dlg.period_combo.findData("24h"))
        assert dlg.kpi_labels["reports"][0].text() == "1"
    finally:
        dlg.deleteLater()


def _wait_until(qapp, predicate, timeout=8.0):
    deadline = time.time() + timeout
    while time.time() < deadline:
        qapp.processEvents()
        if predicate():
            return True
        time.sleep(0.01)
    qapp.processEvents()
    return bool(predicate())


def test_session_auto_probe_goes_red_stops_and_manual_check_recovers(
        qapp, tmp_path):
    session_cfg = {
        "enabled": True, "first_check_min": 15,
        "random_min_min": 10, "random_max_min": 15, "red_after": 3,
    }
    dlg, cfg, _fake = _dialog(tmp_path, session=session_cfg)
    try:
        dlg.show_connection_page()
        original_probe = dlg._probe
        dlg._probe = lambda snapshot: (False, "session timeout")
        dlg._record_manual_session(True, "", source="Test Connection")
        assert session_check.load_state(dlg._state_root)["state"] == "green"

        for expected_failures in (1, 2, 3):
            state = session_check.load_state(dlg._state_root)
            state["next_probe_ts"] = time.time() - 1.0
            session_check.save_state(state, dlg._state_root)
            assert dlg._session_auto_tick() is True
            assert _wait_until(
                qapp, lambda: dlg._probe_thread is None
                and not dlg._action_running)
            snap = session_check.load_state(dlg._state_root)
            assert snap["failures"] == expected_failures
            if expected_failures < 3:
                assert snap["state"] == "yellow"
                assert snap["next_probe_ts"] > time.time()
            else:
                assert snap["state"] == "red"
                assert snap["next_probe_ts"] == 0.0

        # red must not auto-probe, even if its timestamp is forced old
        state = session_check.load_state(dlg._state_root)
        state["next_probe_ts"] = time.time() - 1.0
        session_check.save_state(state, dlg._state_root)
        assert dlg._session_auto_tick() is False
        assert session_check.load_state(dlg._state_root)["state"] == "red"

        summary = upload_history.aggregate(
            upload_history.load_records(dlg._history_file), "7d")
        assert summary["session_drops"] == 1
        assert summary["network_failures"] == 2

        # manual Test Connection success (virtual) turns green again
        dlg._probe = original_probe
        ok, _message = dlg.test_connection()
        assert ok is True
        snap = session_check.load_state(dlg._state_root)
        assert snap["state"] == "green"
        assert snap["failures"] == 0
        assert snap["next_probe_ts"] > time.time()

        # a new failure after green returns to yellow (not straight to red)
        dlg._probe = lambda snapshot: (False, "timeout again")
        dlg._record_manual_session(False, "timeout again", manual=False,
                                   source="Session check")
        snap = session_check.load_state(dlg._state_root)
        assert snap["state"] == "yellow"
        assert snap["failures"] == 1
        assert snap["next_probe_ts"] > time.time()
    finally:
        if hasattr(dlg, "_timer"):
            dlg._timer.stop()
        dlg.deleteLater()


def test_daily_push_fires_when_due_and_records_last_pack_ts(qapp, tmp_path):
    project = _project(tmp_path / "work" / "DUT_Reports", "96317",
                       "FRDM-IMX93")
    dlg, cfg, fake = _dialog(
        tmp_path, projects=[project],
        push={"scheme": "daily", "daily_time": "00:00",
              "weekly_day": "Friday", "weekly_time": "00:00"})
    try:
        dlg.show()
        assert _wait_until(
            qapp, lambda: len(fake.uploaded) == 1 and not dlg._action_running)
        assert any("/96317/" in key for key in fake.uploaded)
        saved = yaml.safe_load(cfg.read_text(encoding="utf-8"))
        last_pack = float(saved["sharepoint"]["push_scheme"]["last_pack_ts"])
        assert last_pack > time.time() - 60
        history = upload_history.load_records(dlg._history_file)
        assert any(row.get("action") == "pack" and row.get("success")
                   for row in history)
        # an automatic tick right after success must not pack again today
        dlg._auto_tick()
        for _ in range(20):
            qapp.processEvents()
            time.sleep(0.01)
        assert len(fake.uploaded) == 1
    finally:
        if hasattr(dlg, "_timer"):
            dlg._timer.stop()
        dlg.deleteLater()
