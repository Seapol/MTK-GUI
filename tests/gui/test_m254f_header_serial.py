# -*- coding: utf-8 -*-
"""M254f (ISSUE-16): shorter header + a serial field the operator sees.

The Event Log keeps four text rows, Product Information is a 3-row grid
(two identity pairs per row, the serial spanning both) and the serial
field carries the accent border of the ``serialHighlight`` object name.
"""
from __future__ import annotations

import pytest

pytest.importorskip("PySide6")

from PySide6.QtWidgets import (  # noqa: E402
    QApplication,
    QGridLayout,
    QLabel,
)


@pytest.fixture(scope="module")
def qapp():
    return QApplication.instance() or QApplication([])


@pytest.fixture()
def window(qapp):
    from mtkgui.main_window import MainWindow
    w = MainWindow(role="Supervisor", mode="Virtual", fixture="ATE")
    yield w
    w.close()
    w.deleteLater()
    qapp.processEvents()


def test_event_log_keeps_four_text_rows(window):
    """The pane is measured from 4 text rows (was 6), with the metrics
    captured at build time (the QSS font arrives at polish time)."""
    assert window._log_rows == 4
    four_rows = (window._log_row_h * window._log_rows
                 + 2 * window._log_frame + 6)
    assert window._log_expanded_h == int(four_rows * 1.05)
    six_rows = (window._log_row_h * 6 + 2 * window._log_frame + 6)
    assert window._log_expanded_h < int(six_rows * 1.05)
    assert window.event_log.minimumHeight() <= window._log_expanded_h


def test_product_info_is_a_three_row_grid(window):
    page = window.workflow_page
    group = page.product_group
    grid = group.findChild(QGridLayout)
    assert isinstance(grid, QGridLayout)

    def position(widget):
        index = grid.indexOf(widget)
        assert index >= 0, widget
        return grid.getItemPosition(index)

    assert position(page.part_edit)[:2] == (0, 1)
    assert position(page.core_edit)[:2] == (0, 3)
    assert position(page.batch_edit)[:2] == (1, 1)
    assert position(page.hw_edit)[:2] == (1, 3)
    serial_row, serial_col, _row_span, serial_cols = \
        position(page.serial_edit)
    assert (serial_row, serial_col) == (2, 1)
    assert serial_cols == 3          # spans both identity columns
    # the labels follow their fields
    texts = [label.text() for label in group.findChildren(QLabel)]
    for expected in ("Product Part#:", "Core ID:", "Batch#:",
                     "700 HW Rev:", "Serial Number:"):
        assert expected in texts


def test_serial_field_carries_the_highlight_object_name(window):
    edit = window.workflow_page.serial_edit
    assert edit.objectName() == "serialHighlight"
    # the validator / upper-case rule are untouched
    edit.setText("frdm-imx93-1104")
    assert edit.text() == "FRDM-IMX93-1104"
