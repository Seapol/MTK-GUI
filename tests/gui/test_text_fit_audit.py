# -*- coding: utf-8 -*-
"""M163-D3: the headless text-fit audit (labels, inputs, samples).

The audit replaces the M162 prose about text fit with measurements:
a fixed-height label below the font band, a one-line field narrower than
a real sample, and the narrow / oversized input families.
"""
from __future__ import annotations

import pytest

pytest.importorskip("PySide6")

from PySide6.QtWidgets import (  # noqa: E402
    QApplication,
    QLabel,
    QLineEdit,
    QWidget,
)

from mtkgui.gui.text_fit_audit import audit_text_fit  # noqa: E402

LONG_PATH = ("/Users/example/GitHub/Repos/mtk-gui/projects/FRDM-IMX93/"
             "assets_FRDM-IMX93/resources/scripts/connect_wifi.sh")


@pytest.fixture(scope="module")
def qapp():
    return QApplication.instance() or QApplication([])


def test_text_fit_flags_a_label_below_the_font_band(qapp):
    host = QWidget()
    label = QLabel("Status text", host)
    band = label.fontMetrics().height() + 8
    label.setFixedHeight(max(1, band - 4))
    label.move(0, 0)
    normal = QLabel("Normal text", host)      # layout-sized, not fixed
    normal.move(0, 60)
    host.show()
    qapp.processEvents()
    try:
        flagged = [issue for issue in audit_text_fit(host, samples=[])
                   if issue.rule == "label_height"]
        assert len(flagged) == 1, flagged
        assert "fixed height=" in flagged[0].detail
    finally:
        host.close()
        host.deleteLater()


def test_text_fit_flags_an_input_too_narrow_for_its_sample(qapp):
    host = QWidget()
    field = QLineEdit(LONG_PATH, host)
    field.setFixedWidth(96)
    host.show()
    qapp.processEvents()
    try:
        issues = audit_text_fit(host, samples=[LONG_PATH])
        rules = {issue.rule for issue in issues}
        assert "input_text" in rules
        assert "input_narrow" in rules
    finally:
        host.close()
        host.deleteLater()


def test_text_fit_reports_zero_violations_on_the_main_window(qapp):
    """The shell is clean for the three geometry rules.

    ``input_text`` is the sample-corpus family and is measured/reported
    separately: the four Product Information fields sit at 108 px inside
    the M63 top-row splitter (a documented design decision, see the M163
    report's "still owed").
    """
    from mtkgui.gui import layout_audit as audit
    window = audit.main_window(qapp)
    try:
        window.show()
        qapp.processEvents()
        hint = window.sizeHint()
        window.resize(max(window.width(), hint.width()),
                      max(window.height(), hint.height()))
        qapp.processEvents()
        issues = audit_text_fit(window)
        hard = [issue for issue in issues
                if issue.rule in ("label_height", "input_narrow",
                                  "input_oversized")
                # The command line is deliberately elastic: it fills the
                # Send row so a long shell command stays readable.  Its
                # sizeHint describes the placeholder, not a width cap.
                and not (issue.rule == "input_oversized"
                         and issue.widget_type == "CommandLineEdit")
                # M254f: the DUT serial field spans both identity columns
                # on purpose - it is the one field the operator scans into
                # and must be findable at a glance
                and not (issue.rule == "input_oversized"
                         and issue.widget_path.endswith(
                             "QLineEdit#serialHighlight"))]
        assert hard == [], "\n".join(str(issue) for issue in hard)
    finally:
        window.close()
        window.deleteLater()
        qapp.processEvents()
