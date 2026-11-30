# -*- coding: utf-8 -*-
"""M163-D3: the status-bar progress bar never overlaps a status label.

At <= 1280 px the fixed 350 px bar intersected the permanent widgets
(the "Shopfloor:" label by 12-13 px; the sweep reported it as a high
overlap).  The bar is now bounded (160..350 px) and stretchable.
"""
from __future__ import annotations

import pytest

pytest.importorskip("PySide6")

from PySide6.QtWidgets import QApplication, QLabel  # noqa: E402

from mtkgui.main_window import MainWindow  # noqa: E402
from mtkgui.permissions import ROLE_SUPERVISOR  # noqa: E402


@pytest.fixture(scope="module")
def qapp():
    return QApplication.instance() or QApplication([])


def test_status_bar_progress_and_label_do_not_overlap(qapp):
    window = MainWindow(role=ROLE_SUPERVISOR)
    try:
        bar = window.statusBar()
        for width in (1064, 1100, 1280, 1344):
            window.resize(width, 900)
            window.show()
            qapp.processEvents()
            progress = window.status_progress
            for label in bar.findChildren(QLabel):
                if label.parentWidget() is not bar:
                    continue
                assert not progress.geometry().intersects(
                    label.geometry()), (
                    f"at {width}px the progress bar "
                    f"{progress.geometry()} overlaps "
                    f"{label.text()!r} {label.geometry()}")
    finally:
        window.close()
        window.deleteLater()
