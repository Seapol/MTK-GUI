# -*- coding: utf-8 -*-
"""M187-B: the resume strip widget (66 px, non-modal, four actions)."""
from __future__ import annotations

import pytest

pytest.importorskip("PySide6")

from PySide6.QtWidgets import QApplication, QDialog  # noqa: E402

from mtkgui.gui.yamlbuild.resume_strip import ResumeStrip  # noqa: E402


@pytest.fixture(scope="module")
def qapp():
    return QApplication.instance() or QApplication([])


def _candidate():
    return {"path": "/tmp/x_Draft.yaml", "mtime": 100.0, "checks": 3,
            "station_text": "station not configured", "next_label": "none"}


def test_m187_resume_strip_is_66px_and_non_modal(qapp):
    strip = ResumeStrip()
    try:
        assert strip.height() == 66
        assert strip.findChildren(QDialog) == []
        strip.set_candidate(_candidate())
        assert strip.lbl_title.text() == "Draft found for this project"
        detail = strip.lbl_detail.text()
        assert "saved" in detail
        assert "checks passed" in detail
        assert "next:" in detail
    finally:
        strip.deleteLater()


def test_m187_resume_strip_has_four_exact_actions(qapp):
    strip = ResumeStrip()
    try:
        assert strip.btn_continue.text() == "Continue draft"
        assert strip.btn_continue.objectName() == "ResumeContinueButton"
        assert strip.btn_open.text() == "Open folder"
        assert strip.btn_open.objectName() == "ResumeOpenFolderButton"
        assert strip.btn_start_new.text() == "Start new"
        assert strip.btn_start_new.objectName() == "ResumeStartNewButton"
        assert strip.btn_dismiss.text() == "×"
        assert strip.btn_dismiss.objectName() == "ResumeDismissButton"
    finally:
        strip.deleteLater()
