# -*- coding: utf-8 -*-
"""M254b: node 03 Firmware/Flash is a compact grid that fits the dialog.

The CLI box used to stack eight QFormLayout rows with the Flash GUI
section below the fold.  The grid keeps the same widgets (same attribute
names, same labels) but puts three controls on the first row and two on
the second.  M254b-fix: the short fields keep their declared caps, so the
M185 1440x900 layout audit stays clean.
"""
from __future__ import annotations

import pytest

pytest.importorskip("PySide6")

from PySide6.QtWidgets import (  # noqa: E402
    QApplication,
    QDialog,
    QLabel,
    QScrollArea,
    QVBoxLayout,
)

from mtkgui.gui.yamlbuild.firmware_config import default_item  # noqa: E402
from mtkgui.gui.yamlbuild.firmware_panel import (  # noqa: E402
    FirmwareConfigPanel,
    FirmwareItemDialog,
    TemplateEditor,
)


@pytest.fixture(scope="module")
def qapp():
    return QApplication.instance() or QApplication([])


def _editor(qapp, width: int = 900):
    dlg = QDialog()
    lay = QVBoxLayout(dlg)
    editor = TemplateEditor()
    editor.set_item(default_item())
    lay.addWidget(editor)
    dlg.resize(width, 700)
    dlg.show()
    qapp.processEvents()
    for _ in range(3):
        qapp.processEvents()
    return dlg, editor


def _grid_row(grid, widget) -> int:
    index = grid.indexOf(widget)
    assert index >= 0
    return grid.getItemPosition(index)[0]


def test_three_cli_controls_share_one_grid_row(qapp):
    dlg, editor = _editor(qapp)
    try:
        grid = editor._cli_grid
        rows = {_grid_row(grid, widget) for widget in
                (editor.combo_terminal, editor.combo_admin,
                 editor.combo_show)}
        assert len(rows) == 1, rows
        # the two Yes/No combos follow the Terminal combo on that row
        assert _grid_row(grid, editor.spin_timeout) == 1
        # Command sits on row 2 inside its Snippets… wrapper
        wrapper = grid.itemAtPosition(2, 1).widget()
        assert wrapper is not None
        assert wrapper.isAncestorOf(editor.edit_command)
    finally:
        dlg.close()
        dlg.deleteLater()
        qapp.processEvents()


def test_short_fields_keep_their_declared_caps(qapp):
    """M254b-fix: a capped field is intent - the keyword combos stay at
    the 180 px design width and the text fields at 320 px, which is what
    keeps the M185 1440x900 audit free of stretched-input findings."""
    dlg, editor = _editor(qapp)
    try:
        for combo in (editor.combo_pass, editor.combo_fail):
            assert combo.maximumWidth() == 180
            assert combo.sizePolicy().horizontalPolicy().name == "Expanding"
            assert combo.width() <= 180
        assert editor.combo_pass.width() == editor.combo_fail.width()
        for field in (editor.edit_command, editor.edit_arguments,
                      editor.edit_tool, editor.edit_dir_cli,
                      editor.edit_dir_gui):
            assert field.maximumWidth() == 320
    finally:
        dlg.close()
        dlg.deleteLater()
        qapp.processEvents()


def test_cli_labels_and_attributes_are_unchanged(qapp):
    dlg, editor = _editor(qapp)
    try:
        texts = {label.text() for label in editor.findChildren(QLabel)}
        for expected in ("Terminal:", "Run as admin:", "Show terminal:",
                         "CLI idle timeout:", "Working dir:", "Command:",
                         "Pass keyword:", "Fail keyword:"):
            assert expected in texts, expected
        for name in ("combo_terminal", "combo_admin", "combo_show",
                     "spin_timeout", "edit_dir_cli", "edit_command",
                     "combo_pass", "combo_fail"):
            assert hasattr(editor, name), name
    finally:
        dlg.close()
        dlg.deleteLater()
        qapp.processEvents()


def test_flash_gui_variant_needs_no_vertical_scroll(qapp):
    for use_gui in (False, True):
        dlg = FirmwareItemDialog(dict(default_item()))
        dlg.show()
        qapp.processEvents()
        try:
            editor = dlg.editor
            if use_gui:
                editor.radio_gui.setChecked(True)
            else:
                editor.radio_cli.setChecked(True)
            qapp.processEvents()
            scroll = dlg.findChild(QScrollArea)
            assert scroll is not None
            assert scroll.verticalScrollBar().maximum() == 0, (
                "GUI" if use_gui else "CLI")
        finally:
            dlg.close()
            dlg.deleteLater()
            qapp.processEvents()


def test_node03_panel_scrolls_nowhere_at_default_size(qapp):
    host = QDialog()
    lay = QVBoxLayout(host)
    panel = FirmwareConfigPanel()
    lay.addWidget(panel)
    host.resize(1100, 760)
    host.show()
    qapp.processEvents()
    try:
        for use_gui in (False, True):
            panel.editor.radio_gui.setChecked(use_gui)
            panel.editor.radio_cli.setChecked(not use_gui)
            qapp.processEvents()
            assert panel.scroll.verticalScrollBar().maximum() == 0, (
                "GUI" if use_gui else "CLI")
        # the operator message keeps its fixed height
        assert panel.editor.edit_message.height() == 58
    finally:
        host.close()
        host.deleteLater()
        qapp.processEvents()
