# -*- coding: utf-8 -*-
"""M249: 2026-12-14 DUT-report review - three rules.

1. **TEST TIME** - every certificate (ICT / FCT / full) carries the
   whole-unit cycle: Run pressed -> Overall Result, i.e. the moment the
   next DUT may be loaded.  Read from the engine's cycle timer, never
   estimated, and a run that never started prints a dash.
2. **Verdict inks** - only ``ERROR`` (deep red) and ``FAIL`` /
   ``TIMEOUT`` (red) may be red.  ``INFO`` uses the console blue of the
   FAT transcript, ``WARN`` amber, ``DONE`` dark grey, ``IGNORE`` light
   grey, and none of those four is bold.
3. **Virtual three values** - a Virtual ICT run reports only
   ``Virtual PASS`` / ``Virtual FAIL`` / ``Ignore`` for judged rows.  A
   virtual reading without limits is a PASS and a completed operation
   row is a PASS; the DAQ AI Start / End rows are plain unjudged
   operations and show Done / Error in both modes; there is no
   ``Virtual TBD`` and no ``Virtual Done``.  Real mode keeps the richer
   vocabulary.
"""
from __future__ import annotations

import pytest

pytest.importorskip("PySide6")

from mtkgui.engine.report import DutReport, ReportItem  # noqa: E402
from mtkgui.engine.runner import TestRunner  # noqa: E402
from mtkgui.engine.steps import StepStatus  # noqa: E402
from mtkgui.gui import dut_pdf  # noqa: E402

from tests.engine.conftest import make_env  # noqa: E402

TestRunner.__test__ = False

META = {"part": "FRDM-iMX93", "core_id": "96624", "batch": "B20261214"}


# ------------------------------------------------------------ status_of
@pytest.mark.parametrize("text, kind", [
    ("PASS", "PASS"),
    ("Virtual PASS", "PASS"),
    ("FAIL", "FAIL"),
    ("Virtual FAIL", "FAIL"),
    ("TIMEOUT", "FAIL"),
    ("ERROR", "ERROR"),
    ("WARN", "WARN"),
    ("INFO", "INFO"),
    ("Done", "DONE"),
    ("Virtual Done", "DONE"),
    ("Recorded", "DONE"),
    ("Ignore", "IGNORE"),
    ("Virtual TBD", "PENDING"),
    ("Pending", "PENDING"),
])
def test_status_of_classification(text, kind):
    assert dut_pdf.status_of(text) == kind


def test_info_and_warn_are_never_red():
    """The bug the user saw: INFO / WARN printed in red like a failure."""
    for text in ("INFO", "WARN", "Done", "Ignore"):
        cell = dut_pdf._result_cell(text)
        assert dut_pdf.RED not in cell, text
        assert dut_pdf.DEEP_RED not in cell, text


def test_only_error_and_fail_use_red_ink():
    assert dut_pdf.DEEP_RED in dut_pdf._result_cell("ERROR")
    assert dut_pdf.RED in dut_pdf._result_cell("FAIL")
    assert dut_pdf.RED in dut_pdf._result_cell("TIMEOUT")
    assert dut_pdf.RED not in dut_pdf._result_cell("PASS")
    assert dut_pdf.AMBER in dut_pdf._result_cell("WARN")
    assert dut_pdf.BLUE in dut_pdf._result_cell("INFO")


def test_bookkeeping_rows_are_grey_and_not_bold():
    done = dut_pdf._result_cell("Done")
    ignored = dut_pdf._result_cell("Ignore")
    assert dut_pdf.GREY_DARK in done and "<b>" not in done
    assert dut_pdf.GREY_LIGHT in ignored and "<b>" not in ignored


def test_virtual_prefix_does_not_turn_a_pass_red():
    cell = dut_pdf._result_cell("Virtual PASS")
    assert dut_pdf.GREEN in cell
    assert dut_pdf.RED not in cell


def test_info_cell_matches_the_fat_console_blue():
    # the appendix replays ANSI 34 (fg blue) as #0000ee; the table agrees
    from mtkgui import ansi
    assert dut_pdf.BLUE == ansi.ANSI_16[34 - 30] == "#0000ee"


# ------------------------------------------------------- format_duration
@pytest.mark.parametrize("seconds, text", [
    (0, "—"),
    (None, "—"),
    (0.4, "0.4 s"),
    (42.34, "42.3 s"),
    (59.94, "59.9 s"),
    (252, "4 m 12 s"),
    (3600 + 4 * 60 + 9, "1 h 04 m 09 s"),
])
def test_format_duration(seconds, text):
    assert dut_pdf.format_duration(seconds) == text


# --------------------------------------------------- TEST TIME on paper
def _dut(result="PASS", items=None, duration=42.34):
    report = DutReport(
        serial_no="SN96624-000123", station_id="STN-01", user="op01",
        overall_result=result,
        items=items or [ReportItem(
            test_name="R-GND TP1", category="ICT", measured="0.312",
            low="0.001", high="1.500", unit="ohm", result="PASS")])
    report.duration_s = duration
    return report


def test_certificate_carries_test_time():
    html = dut_pdf.dut_report_html(_dut(), META)
    assert "TEST TIME" in html
    assert "42.3 s" in html


def test_certificate_prints_a_dash_when_the_run_never_started():
    html = dut_pdf.dut_report_html(_dut(duration=0.0), META)
    assert "TEST TIME" in html
    assert ">—<" in html


def test_test_time_changes_the_trace_hash():
    """The cycle length is part of the certified data, so two runs of the
    same DUT with different cycle times must not share a digest."""
    import re

    def digest(html):
        found = re.findall(r"[0-9a-f]{64}", html)
        assert found, "no sha256 digest in the certificate"
        return found[0]

    html_a = dut_pdf.dut_report_html(_dut(duration=42.3), META)
    html_b = dut_pdf.dut_report_html(_dut(duration=55.0), META)
    assert "42.3 s" in html_a and "55.0 s" in html_b
    assert digest(html_a) != digest(html_b)


def test_summary_counts_ignore_info_and_warn():
    """INFO / WARN / Ignore must not inflate either count (they used to
    print as red rows and be counted as failures)."""
    import re

    items = [
        ReportItem(test_name="a", category="ICT", result="PASS"),
        ReportItem(test_name="b", category="FCT", result="INFO"),
        ReportItem(test_name="c", category="FCT", result="WARN"),
        ReportItem(test_name="d", category="FCT", result="Ignore"),
        ReportItem(test_name="e", category="ICT", result="FAIL"),
    ]
    html = dut_pdf.dut_report_html(_dut("FAIL", items), META)
    strip = html.split("2 · TEST SUMMARY")[1].split("OVERALL")[0]
    counts = re.findall(r"font-size:24px'>([0-9]+)</font>", strip)
    assert counts == ["5", "1", "1"]      # items / PASS / FAIL


# ------------------------------------------------ report.duration_s hook
def test_from_session_reads_the_cycle_timer(tmp_path):
    from mtkgui.engine.report import DutReport as R

    class Page:
        last_run_summary = {"cycle_s": 61.2, "pass": 3, "fail": 0}

        class result_label:
            @staticmethod
            def text():
                return "PASS"

    report = R.from_session(Page())
    assert report.duration_s == pytest.approx(61.2)


def test_from_session_without_a_summary_leaves_zero(tmp_path):
    from mtkgui.engine.report import DutReport as R

    class Page:
        last_run_summary = {}

        class result_label:
            @staticmethod
            def text():
                return "PASS"

    report = R.from_session(Page())
    assert report.duration_s == 0.0


# -------------------------------------------- virtual three-value folding
def test_virtual_ict_folds_done_tbd_recorded():
    from mtkgui.test_workflow_page import TestWorkFlowPage as P

    fold = P._virtual_ict_text
    assert fold("Done") == "PASS"
    assert fold("TBD") == "PASS"
    assert fold("PASS") == "PASS"
    assert fold("FAIL") == "FAIL"
    assert fold("Error") == "Error"
    assert fold("Recorded") == "IGNORE"
    assert fold("Ignore") == "IGNORE"


def test_real_ict_keeps_done_tbd_recorded():
    """Real mode must still show an unjudged reading as TBD."""
    from mtkgui.engine.steps import display_text
    from mtkgui.engine.results import StepStatus

    assert display_text(StepStatus.TBD) == "TBD"
    assert display_text(StepStatus.DONE, "op") == "Done"
    assert display_text(StepStatus.PASS, "op") == "Done"


def test_virtual_run_daq_ops_are_done_and_other_cells_stay_virtual(
        tmp_path, monkeypatch):
    """M270: DAQ AI Start / End report Done in Virtual mode; every other
    ICT row keeps the Virtual PASS / FAIL / IGNORE vocabulary."""
    import os

    os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
    # monkeypatch, not os.environ: a leaked flag makes every later counted
    # run skip its report and fail in another file
    monkeypatch.setenv("MTK_SMOKE_NO_REPORT", "1")
    from PySide6.QtWidgets import QApplication

    from mtkgui.main_window import MainWindow

    app = QApplication.instance() or QApplication([])
    window = MainWindow()
    page = window.workflow_page
    plan = ("examples/ict_96624/"
            "S32N79-RDB-S_96624_EVT-Proto-1_HW-A_SW-A_rev-1.0.0.yaml")
    # M254h: a release plan loads through the real staged path (it has no
    # legacy `test_workflow` section for apply_config)
    window._begin_yaml_load(plan)
    while getattr(window, "_yaml_loading", False):
        app.processEvents()
    page.set_mode("Virtual")
    page.run_demo()
    daq_rows = {
        i for i, step in enumerate(page.ict_steps)
        if step[1] in ("DAQ AI Start", "DAQ AI End")
    }
    assert len(daq_rows) == 2, page.ict_steps
    words = set()
    for r in range(page.ict.rowCount()):
        item = page.ict.item(r, 7)
        text = item.text() if item is not None else ""
        if r in daq_rows:
            assert text == "Done", (r, text)
        elif text:
            words.add(text)
    assert words <= {"Virtual PASS", "Virtual FAIL", "Virtual IGNORE",
                     "Virtual Error"}, words
    assert "Virtual PASS" in words
    # a failed DAQ operation is also plain Error in Virtual mode
    from mtkgui.engine.results import StepStatus
    row = sorted(daq_rows)[0]
    page._render_step("ict", row, StepStatus.ERROR,
                      "Rails capture already armed", None)
    assert page.ict.item(row, 7).text() == "Error"
    window.close()
