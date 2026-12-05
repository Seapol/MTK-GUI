# -*- coding: utf-8 -*-
"""M191: per-run ``dut.json`` and ``console.log`` evidence files."""
from __future__ import annotations

import json
from datetime import datetime
from pathlib import Path
from types import SimpleNamespace

import pytest

pytest.importorskip("PySide6")

from PySide6.QtWidgets import QApplication  # noqa: E402

from mtkgui import report_paths  # noqa: E402
from mtkgui.gui.report_export import save_console_text  # noqa: E402
from mtkgui.main_window import MainWindow  # noqa: E402
from mtkgui.run_metadata import write_dut_json  # noqa: E402

MainWindow.__test__ = False

_KW = dict(run_id="SN0001_96411_FRDM-IMXRT700_RevB_MP_20261206-101530",
           date="2026-12-06", time="10:15:30", serial="SN0001",
           core_id="96411", part_number="FRDM-IMXRT700",
           hw_version="RevB", batch="MP")


@pytest.fixture()
def qapp():
    return QApplication.instance() or QApplication([])


def _report():
    from mtkgui.engine.report import DutReport, ReportItem

    report = DutReport(serial_no="SN-M191-001", station_id="ST-01",
                       user="tester", overall_result="PASS")
    report.items = [ReportItem(test_name="TEST_1", category="ICT",
                              channel="CH1", measured="1.000",
                              result="PASS")]
    report.console_log = "hello\n"
    return report


# --------------------------------------------------------------- dut.json
def test_write_dut_json_schema(tmp_path):
    path = write_dut_json(tmp_path, verdict="PASS", duration_s=192.34,
                          **_KW)
    assert path.name == "dut.json"
    data = json.loads(path.read_text(encoding="utf-8"))
    assert data == {
        "schema_version": 1,
        "run_id": _KW["run_id"],
        "date": "2026-12-06",
        "time": "10:15:30",
        "serial": "SN0001",
        "core_id": "96411",
        "part_number": "FRDM-IMXRT700",
        "hw_version": "RevB",
        "batch": "MP",
        "verdict": "PASS",
        "duration_s": 192.3,
    }


def test_write_dut_json_atomic_no_tmp_left(tmp_path):
    write_dut_json(tmp_path, verdict="PASS", duration_s=1.0, **_KW)
    assert (tmp_path / "dut.json").is_file()
    assert not list(tmp_path.glob("*.tmp"))


def test_dut_json_error_verdict(tmp_path):
    path = write_dut_json(tmp_path, verdict="BOGUS", duration_s=None,
                          **_KW)
    assert json.loads(path.read_text(encoding="utf-8"))["verdict"] == "ERROR"
    path = write_dut_json(tmp_path, verdict=None, duration_s=0, **_KW)
    data = json.loads(path.read_text(encoding="utf-8"))
    assert data["verdict"] == "ERROR"
    assert data["duration_s"] == 0.0


# ------------------------------------------------------------- console.log
def test_console_log_written_as_exact_name(tmp_path):
    class _R:
        console_log = "line one\nline two\n"

    path = save_console_text(_R(), tmp_path)
    assert path == tmp_path / "console.log"
    assert path.name == "console.log"
    assert path.read_text(encoding="utf-8") == "line one\nline two\n"


# --------------------------------------------------------- report integration
def test_report_writes_dut_json_and_console_log(qapp, tmp_path):
    run_dir = tmp_path / "run"
    run_dir.mkdir()
    started = datetime(2026, 12, 6, 10, 15, 30)
    page = SimpleNamespace(
        product_info=lambda: {"part": "FRDM-IMXRT700", "core_id": "96411",
                              "batch": "MP", "hw_version": "RevB",
                              "serial": "SN0001"},
        run_dir=str(run_dir),
        run_id=_KW["run_id"],
        run_started_at=started,
        rail_csv_path=None,
        last_report_artifact="",
        report_artifact_pending=False,
        begin_report=lambda: None,
        last_run_summary={"cycle_s": 192.3})
    fake = SimpleNamespace(
        workflow_page=page,
        _report_jobs=set(),
        _report_bridge=SimpleNamespace(stage=lambda *a: None),
        _render_client=SimpleNamespace(render=lambda *a: True),
        _append_event_log=lambda *a, **k: None)
    MainWindow._generate_dut_report_files(fake, _report())
    data = json.loads((run_dir / "dut.json").read_text(encoding="utf-8"))
    assert data["run_id"] == _KW["run_id"]
    assert data["date"] == "2026-12-06"
    assert data["time"] == "10:15:30"
    assert data["serial"] == "SN0001"
    assert data["core_id"] == "96411"
    assert data["verdict"] == "PASS"
    assert data["duration_s"] == 192.3
    console = run_dir / "console.log"
    assert console.is_file()
    assert "hello" in console.read_text(encoding="utf-8")


def test_dut_json_skipped_without_run_dir(qapp, tmp_path, monkeypatch):
    monkeypatch.setenv("MTKGUI_REPORT_HOME", str(tmp_path / "reports"))
    monkeypatch.setenv("MTKGUI_PROJECT", "96411")
    report_paths.set_current_project("")
    logs = []
    page = SimpleNamespace(
        product_info=lambda: {"part": "P", "core_id": "C", "batch": "B",
                              "hw_version": "RevB", "serial": "SN"},
        run_dir=None,
        rail_csv_path=None,
        last_report_artifact="",
        report_artifact_pending=False,
        begin_report=lambda: None,
        last_run_summary={})
    fake = SimpleNamespace(
        workflow_page=page,
        _report_jobs=set(),
        _report_bridge=SimpleNamespace(stage=lambda *a: None),
        _render_client=SimpleNamespace(render=lambda *a: True),
        _append_event_log=lambda *a, **k: logs.append(a))
    MainWindow._generate_dut_report_files(fake, _report())
    assert not list(Path(tmp_path).rglob("dut.json"))
    skipped = [entry for entry in logs
               if "dut.json skipped: no run folder" in str(entry)]
    assert len(skipped) == 1
