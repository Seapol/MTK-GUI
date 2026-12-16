# -*- coding: utf-8 -*-
"""M191: per-run identity folders, the read-only HW revision and the
mandatory serial gate on the Test Work Flow page."""
from __future__ import annotations

from datetime import datetime
from pathlib import Path
from types import SimpleNamespace

import pytest

pytest.importorskip("PySide6")

from PySide6.QtWidgets import QApplication, QLabel  # noqa: E402

from mtkgui import report_paths  # noqa: E402
from mtkgui.gui.yamlbuild import project_folder  # noqa: E402
from mtkgui.main_window import MainWindow  # noqa: E402
from mtkgui.test_workflow_page import TestWorkFlowPage  # noqa: E402

MainWindow.__test__ = False
TestWorkFlowPage.__test__ = False

_WHEN = datetime(2026, 12, 6, 10, 15, 30)
_EXPECTED = "SN0001_96411_FRDM-IMXRT700_RevB_MP_20261206-101530"


@pytest.fixture()
def qapp():
    return QApplication.instance() or QApplication([])


@pytest.fixture()
def report_home(tmp_path, monkeypatch):
    monkeypatch.setenv("MTKGUI_REPORT_HOME", str(tmp_path / "reports"))
    monkeypatch.setenv("MTKGUI_PROJECT", "96411")
    report_paths.set_current_project("")
    return tmp_path / "reports"


# --------------------------------------------------------------- run id
def test_build_run_id_full_identity():
    values = {
        "serial": "SN0001", "core_id": "96411",
        "part": "FRDM-IMXRT700", "hw_version": "Rev B", "batch": "MP",
    }
    assert project_folder.build_run_id(values, _WHEN) == _EXPECTED


def test_build_run_id_sanitizes_and_defaults():
    # fallbacks (product_id / part_number), whitespace removed, forbidden
    # characters become ``-`` and an empty component becomes ``NA``
    values = {
        "product_id": "96 411", "part_number": "A/B:C",
        "hw_version": "Rev  B", "batch": "",
    }
    run_id = project_folder.build_run_id(values, _WHEN)
    assert run_id == "NA_96411_A-B-C_RevB_NA_20261206-101530"


# ------------------------------------------------------------ run folder
def test_create_run_folder_under_project_runs(report_home):
    runs_root = report_paths.runs_folder()
    assert runs_root == report_home / "96411" / "runs"
    name, path = project_folder.create_run_folder("SN0001_96411", runs_root)
    assert name == "SN0001_96411"
    assert path == runs_root / "SN0001_96411"
    assert path.is_dir()


def test_create_run_folder_second_call_gets_suffix(tmp_path):
    runs_root = tmp_path / "runs"
    first = project_folder.create_run_folder("SN0001_96411", runs_root)
    second = project_folder.create_run_folder("SN0001_96411", runs_root)
    third = project_folder.create_run_folder("SN0001_96411", runs_root)
    assert first[0] == "SN0001_96411"
    assert second[0] == "SN0001_96411_01"
    assert third[0] == "SN0001_96411_02"
    for _name, path in (first, second, third):
        assert path.is_dir()


# ----------------------------------------------------------- HW revision
def test_hw_revision_shown_read_only(qapp):
    page = TestWorkFlowPage()
    try:
        assert page.hw_edit.isReadOnly() is True
        assert page.hw_edit.validator() is None
        group = page.hw_edit.parentWidget()
        labels = [w.text() for w in group.findChildren(QLabel)]
        assert "700 HW Rev:" in labels
    finally:
        page.deleteLater()


def test_product_info_contains_hw_version(qapp):
    page = TestWorkFlowPage()
    try:
        page.hw_edit.setText("Rev B")
        assert page.product_info()["hw_version"] == "Rev B"
    finally:
        page.deleteLater()


def test_sync_product_identity_sets_hw_revision(qapp):
    from mtkgui.project_config import sync_product_identity

    page = TestWorkFlowPage()
    try:
        page.hw_edit.setText("stale")
        sync_product_identity(
            {"product": {"part_number": "P", "core_id": "C",
                         "batch": "B", "hw_version": "Rev B"}}, page)
        assert page.hw_edit.text() == "Rev B"
        # a project without the key clears the field (no stale value)
        sync_product_identity(
            {"product": {"part_number": "P", "core_id": "C",
                         "batch": "B"}}, page)
        assert page.hw_edit.text() == ""
    finally:
        page.deleteLater()


# ------------------------------------------------------------- serial gate
def _pass_run_gates(page, monkeypatch):
    page.project_path = "dummy.yaml"
    page.set_overall_en([True, False])
    page.ict_steps = [("test", "Static Impedance - 3V3", "Ω",
                       "—", "30", "—")]
    monkeypatch.setattr(page, "_console_precondition_error", lambda: None)
    monkeypatch.setattr(page, "_ensure_rack_for_run", lambda: True)


def test_start_run_fills_a_dummy_serial_for_a_supervisor(
        qapp, monkeypatch, report_home):
    """M254f: a supervisor run never blocks on an empty serial - it
    continues with a DUMMY-… serial (operators get the scan prompt,
    covered by tests/gui/test_m254f_serial_gate.py)."""
    from PySide6.QtWidgets import QMessageBox

    page = TestWorkFlowPage()
    warnings, logs = [], []
    started = {}
    monkeypatch.setattr(
        QMessageBox, "warning",
        lambda *args, **kwargs: warnings.append(args))
    page._log = lambda text: logs.append(text)
    try:
        assert page._supervisor is True
        _pass_run_gates(page, monkeypatch)
        monkeypatch.setattr(page, "_pretest", lambda: True)
        monkeypatch.setattr(
            page._runner, "start",
            lambda *args, **kwargs: started.setdefault("run_dir", page.run_dir))
        page.serial_edit.setText("")
        page.start_run()
        assert warnings == [], "an empty supervisor serial must not warn"
        assert page.serial_edit.text().startswith("DUMMY-")
        assert any("dummy serial DUMMY-" in line for line in logs)
        assert started, "the engine must start with the dummy serial"
        assert Path(page.run_dir).is_dir()
    finally:
        page.deleteLater()


def test_start_run_creates_run_dir_before_engine(qapp, monkeypatch,
                                                 report_home):
    page = TestWorkFlowPage()
    started = {}

    def _start(*args, **kwargs):
        started["run_dir"] = page.run_dir
        started["run_id"] = page.run_id

    try:
        _pass_run_gates(page, monkeypatch)
        monkeypatch.setattr(page, "_pretest", lambda: True)
        monkeypatch.setattr(page._runner, "start", _start)
        page.serial_edit.setText("SN0001")
        page.part_edit.setText("FRDM-IMXRT700")
        page.core_edit.setText("96411")
        page.batch_edit.setText("MP")
        page.hw_edit.setText("Rev B")
        page.start_run()
        assert started, "the engine must start once the run folder exists"
        run_dir = Path(page.run_dir)
        assert run_dir.is_dir()
        assert run_dir.parent == report_paths.runs_folder()
        assert run_dir == started["run_dir"]
        assert page.run_id.startswith("SN0001_96411_FRDM-IMXRT700_RevB_MP_")
    finally:
        page.deleteLater()


# ------------------------------------------------------------- DAQ CSV path
def test_write_csv_uses_page_run_dir(qapp, tmp_path):
    page = TestWorkFlowPage()
    try:
        page.set_rails([("VDD_3V3", "#38bdf8", 3.3, 0.0)])
        page.run_dir = tmp_path / "run"
        page.run_dir.mkdir()
        path = page._write_csv([[0.0, 0.5, 1.0]])
        assert path.parent == page.run_dir
        assert path.is_file()
    finally:
        page.deleteLater()


# --------------------------------------------------------- report path
def _report():
    from mtkgui.engine.report import DutReport, ReportItem

    report = DutReport(serial_no="SN-M191-001", station_id="ST-01",
                       user="tester", overall_result="PASS")
    report.items = [ReportItem(test_name="TEST_1", category="ICT",
                              channel="CH1", measured="1.000",
                              result="PASS")]
    report.console_log = "console line\n"
    return report


def test_report_prefers_page_run_dir(qapp, tmp_path):
    run_dir = tmp_path / "run"
    run_dir.mkdir()
    calls = {"render": []}
    page = SimpleNamespace(
        product_info=lambda: {"part": "P", "core_id": "C", "batch": "B",
                              "hw_version": "RevB", "serial": "SN"},
        run_dir=str(run_dir),
        rail_csv_path=None,
        last_report_artifact="",
        report_artifact_pending=False,
        begin_report=lambda: None,
        last_run_summary={})
    fake = SimpleNamespace(
        workflow_page=page,
        _report_jobs=set(),
        _report_bridge=SimpleNamespace(stage=lambda *a: None),
        _render_client=SimpleNamespace(
            render=lambda *a: calls["render"].append(a) or True),
        _append_event_log=lambda *a, **k: None)
    MainWindow._generate_dut_report_files(fake, _report())
    assert calls["render"], "the report render must be queued"
    assert list(run_dir.glob("DUT_detail_*.csv")), \
        "the CSV must sit in the page run folder"
