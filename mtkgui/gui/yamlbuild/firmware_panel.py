# -*- coding: utf-8 -*-
"""Node 03 Firmware Flash panel — list of arbitrary flash items.

The left side lists every flash item the operator added; the right side
is the shared template editor.  The node only CONFIGURES.  ``Test this
step`` proves the current item can run, but it never writes a DUT report
and never blocks ``Add to list``.

The item list order is node 06's default insertion order.  Node 06 may
insert before/after a sequence row and reorder afterwards; parameters
always come from node 03.
"""
from __future__ import annotations

import copy
import os

from PySide6.QtCore import QEvent, QThread, Qt, Signal
from PySide6.QtWidgets import (
    QAbstractItemView,
    QButtonGroup,
    QComboBox,
    QDialog,
    QDialogButtonBox,
    QDoubleSpinBox,
    QFileDialog,
    QGridLayout,
    QGroupBox,
    QHBoxLayout,
    QInputDialog,
    QLabel,
    QLineEdit,
    QListWidget,
    QListWidgetItem,
    QMessageBox,
    QPlainTextEdit,
    QPushButton,
    QRadioButton,
    QScrollArea,
    QSizePolicy,
    QSplitter,
    QVBoxLayout,
    QWidget,
)

from mtkgui.engine.firmware_flash import (
    VERDICT_ERROR,
    VERDICT_FAIL,
    VERDICT_PASS,
    gui_process_running,
    item_snapshot,
    run_item,
)
from mtkgui.gui.yamlbuild.command_snippet_helper import (
    PAGE_WINDOWS,
    with_snippets,
)
from mtkgui.gui.yamlbuild.firmware_config import (
    FAIL_KEYWORD_PRESETS,
    METHODS,
    PASS_KEYWORD_PRESETS,
    TERMINALS,
    default_firmware,
    default_item,
    item_errors,
    item_summary,
    parse_firmware,
)

_CUSTOM = "Customized…"
#: M244 / M254b-fix: declared cap of every short dropdown in the flash
#: template editor.  The cap is the design width of the field column (the
#: Terminal / keyword rows need the room); a capped combo is intentionally
#: as wide as it is, so the layout audit treats "width == cap" as intent
#: instead of an unbounded form stretch.
_COMBO_MAX_W = 180
#: M254b-fix: declared cap of the long text fields.  The editor is a
#: two-pane form, so without a cap every line edit stretches to the dialog
#: body; 320 px keeps the short fields at their design width and stays
#: below the audit's "oversized" ceiling (2.5 x sizeHint + 50).
_FIELD_MAX_W = 320
NO_SLOT_FOOTER = ("No firmware flash item — no firmware slot enabled; "
                   "FCT will run without flashing.")

_GREY_STYLE = ("QLineEdit, QComboBox, QLabel, QCheckBox, QRadioButton, "
               "QGroupBox, QPushButton, QPlainTextEdit, QTextEdit "
               "{ color: #9aa0a6; }")


def _yes_no(value: bool) -> str:
    return "Yes" if bool(value) else "No"


def _bool_text(text: str) -> bool:
    return str(text or "").strip().lower() in ("yes", "true", "1")


class KeywordCombo(QComboBox):
    """Preset keyword dropdown; the last entry asks for free text."""

    def __init__(self, presets, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.setInsertPolicy(QComboBox.NoInsert)
        self.addItems(list(presets))
        self.addItem(_CUSTOM)
        self._custom = ""
        self.activated.connect(self._on_activated)

    def _on_activated(self, index: int) -> None:
        if self.itemText(index) != _CUSTOM:
            self._custom = ""
            return
        text, ok = QInputDialog.getText(
            self, "Customized keyword", "Keyword:", text=self._custom)
        if not ok or not text.strip():
            self.setCurrentIndex(0)
            return
        self._custom = text.strip()
        self.setItemText(index, f"{_CUSTOM} {self._custom}")
        self.setCurrentIndex(index)

    def keyword(self) -> str:
        text = self.currentText()
        if text.startswith(_CUSTOM):
            return self._custom or ""
        return text.strip()

    def set_keyword(self, value: str) -> None:
        value = str(value or "").strip()
        if not value:
            self.setCurrentIndex(-1)
            return
        for index in range(self.count()):
            text = self.itemText(index)
            if text == value or text == f"{_CUSTOM} {value}":
                if text.startswith(_CUSTOM):
                    self._custom = value
                self.setCurrentIndex(index)
                return
        self._custom = value
        self.setItemText(self.count() - 1, f"{_CUSTOM} {value}")
        self.setCurrentIndex(self.count() - 1)


class TemplateEditor(QWidget):
    """The shared right-side flash item editor."""

    changed = Signal()

    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self._id = ""
        lay = QVBoxLayout(self)
        lay.setContentsMargins(0, 0, 0, 0)
        # M254b: compact spacing so the whole editor fits the node dialog
        # without a vertical scrollbar.
        lay.setSpacing(4)

        name_row = QHBoxLayout()
        name_row.addWidget(QLabel("Name:"))
        self.edit_name = QLineEdit()
        self.edit_name.setPlaceholderText(
            "Operator name, e.g. FAT / OOBE / MCUlink")
        self.edit_name.setMinimumWidth(260)
        self.edit_name.setMaximumWidth(320)
        name_row.addWidget(self.edit_name, 1)
        lay.addLayout(name_row)

        self._method_group = QButtonGroup(self)
        self._cli_box = self._build_cli_box()
        self._gui_box = self._build_gui_box()
        lay.addWidget(self._cli_box)
        lay.addWidget(self._gui_box)

        opts = QGroupBox("Operator message · Go / Stop (optional)")
        opts_lay = QVBoxLayout(opts)
        self.edit_message = QPlainTextEdit()
        self.edit_message.setPlaceholderText(
            "Leave empty to run automatically.  Fill in when the operator "
            "must prepare jumpers, switches, the programmer or the fixture; "
            "the flash step then shows Go / Stop before it runs.")
        self.edit_message.setFixedHeight(58)
        opts_lay.addWidget(self.edit_message)
        opts.setSizePolicy(QSizePolicy.Preferred, QSizePolicy.Maximum)
        lay.addWidget(opts)
        lay.addStretch(1)

        self.edit_name.textChanged.connect(self._changed)
        self.edit_message.textChanged.connect(self._changed)
        self.radio_cli.toggled.connect(self._refresh)
        self.radio_gui.toggled.connect(self._refresh)
        self._refresh()

    # ------------------------------------------------------------- build
    def _build_cli_box(self) -> QGroupBox:
        box = QGroupBox("CLI command")
        lay = QVBoxLayout(box)
        lay.setContentsMargins(8, 6, 8, 6)
        lay.setSpacing(4)
        self.radio_cli = QRadioButton("Use CLI command")
        self.radio_cli.setChecked(True)
        self._method_group.addButton(self.radio_cli)
        lay.addWidget(self.radio_cli)

        self._cli_body = QWidget()
        # M254b: eight stacked form rows became a five-row grid - three
        # controls share row 0, timeout + working dir share row 1, and the
        # three long fields own one row each.  Object names, attribute
        # names and label texts are unchanged.
        grid = self._cli_grid = QGridLayout(self._cli_body)
        grid.setContentsMargins(0, 0, 0, 0)
        grid.setHorizontalSpacing(8)
        grid.setVerticalSpacing(4)
        self.combo_terminal = QComboBox()
        self.combo_terminal.setInsertPolicy(QComboBox.NoInsert)
        self.combo_terminal.setMaximumWidth(_COMBO_MAX_W)
        self.combo_terminal.addItems(list(TERMINALS))
        self.combo_terminal.setSizePolicy(QSizePolicy.Policy.Expanding,
                                          QSizePolicy.Policy.Fixed)
        grid.addWidget(QLabel("Terminal:"), 0, 0)
        grid.addWidget(self.combo_terminal, 0, 1)
        self.combo_admin = QComboBox()
        self.combo_admin.setInsertPolicy(QComboBox.NoInsert)
        self.combo_admin.setMaximumWidth(_COMBO_MAX_W)
        self.combo_admin.addItems(["No", "Yes"])
        self.combo_admin.setSizePolicy(QSizePolicy.Policy.Maximum,
                                       QSizePolicy.Policy.Fixed)
        grid.addWidget(QLabel("Run as admin:"), 0, 2)
        grid.addWidget(self.combo_admin, 0, 3)
        self.combo_show = QComboBox()
        self.combo_show.setInsertPolicy(QComboBox.NoInsert)
        self.combo_show.setMaximumWidth(_COMBO_MAX_W)
        self.combo_show.addItems(["Yes", "No"])
        self.combo_show.setSizePolicy(QSizePolicy.Policy.Maximum,
                                      QSizePolicy.Policy.Fixed)
        grid.addWidget(QLabel("Show terminal:"), 0, 4)
        grid.addWidget(self.combo_show, 0, 5)
        self.spin_timeout = QDoubleSpinBox()
        self.spin_timeout.setRange(1.0, 86400.0)
        self.spin_timeout.setDecimals(0)
        self.spin_timeout.setSingleStep(1.0)
        self.spin_timeout.setValue(60.0)
        self.spin_timeout.setSuffix(" s")
        self.spin_timeout.setMaximumWidth(120)
        self.spin_timeout.setToolTip(
            "FAIL when the CLI window prints no new character for this "
            "long.  Continuous output resets the timer.")
        grid.addWidget(QLabel("CLI idle timeout:"), 1, 0)
        grid.addWidget(self.spin_timeout, 1, 1,
                       Qt.AlignmentFlag.AlignLeft)
        grid.addWidget(QLabel("Working dir:"), 1, 2)
        grid.addWidget(self._dir_row("cli"), 1, 3, 1, 3)
        self.edit_command = QLineEdit()
        self.edit_command.setMaximumWidth(_FIELD_MAX_W)
        self.edit_command.setPlaceholderText(
            "Command to flash this item (run in the working dir)")
        grid.addWidget(QLabel("Command:"), 2, 0)
        grid.addWidget(with_snippets(self.edit_command, PAGE_WINDOWS),
                       2, 1, 1, 5)
        self.combo_pass = KeywordCombo(PASS_KEYWORD_PRESETS)
        self.combo_pass.setMaximumWidth(_COMBO_MAX_W)
        self.combo_pass.setSizePolicy(QSizePolicy.Policy.Expanding,
                                      QSizePolicy.Policy.Fixed)
        grid.addWidget(QLabel("Pass keyword:"), 3, 0)
        grid.addWidget(self.combo_pass, 3, 1, 1, 5)
        self.combo_fail = KeywordCombo(FAIL_KEYWORD_PRESETS)
        self.combo_fail.setMaximumWidth(_COMBO_MAX_W)
        self.combo_fail.setSizePolicy(QSizePolicy.Policy.Expanding,
                                      QSizePolicy.Policy.Fixed)
        grid.addWidget(QLabel("Fail keyword:"), 4, 0)
        grid.addWidget(self.combo_fail, 4, 1, 1, 5)
        # the Terminal combo absorbs the spare width; the rest share it
        grid.setColumnStretch(1, 3)
        grid.setColumnStretch(3, 1)
        lay.addWidget(self._cli_body)

        self.combo_terminal.currentTextChanged.connect(self._changed)
        self.combo_admin.currentTextChanged.connect(self._changed)
        self.combo_show.currentTextChanged.connect(self._changed)
        self.spin_timeout.valueChanged.connect(self._changed)
        self.edit_dir_cli.textChanged.connect(self._changed)
        self.edit_command.textChanged.connect(self._changed)
        self.combo_pass.currentTextChanged.connect(self._changed)
        self.combo_fail.currentTextChanged.connect(self._changed)
        return box

    def _build_gui_box(self) -> QGroupBox:
        box = QGroupBox("Flash GUI")
        lay = QVBoxLayout(box)
        lay.setContentsMargins(8, 6, 8, 6)
        lay.setSpacing(4)
        self.radio_gui = QRadioButton("Use 3rd-party GUI")
        self._method_group.addButton(self.radio_gui)
        lay.addWidget(self.radio_gui)

        self._gui_body = QWidget()
        # M254b: same compact grid as the CLI box (three rows, the field
        # column stretches) instead of a stacked form.
        grid = self._gui_grid = QGridLayout(self._gui_body)
        grid.setContentsMargins(0, 0, 0, 0)
        grid.setHorizontalSpacing(8)
        grid.setVerticalSpacing(4)
        grid.addWidget(QLabel("Working dir:"), 0, 0)
        grid.addWidget(self._dir_row("gui"), 0, 1)
        self.edit_tool = QLineEdit()
        self.edit_tool.setMaximumWidth(_FIELD_MAX_W)
        self.edit_tool.setPlaceholderText("Third-party flash tool (.exe)")
        tool_row = QWidget()
        tool_lay = QHBoxLayout(tool_row)
        tool_lay.setContentsMargins(0, 0, 0, 0)
        tool_lay.setSpacing(4)
        tool_lay.addWidget(self.edit_tool, 1)
        btn_tool = QPushButton("Browse…")
        btn_tool.clicked.connect(self._browse_tool)
        tool_lay.addWidget(btn_tool)
        grid.addWidget(QLabel("Tool path:"), 1, 0)
        grid.addWidget(tool_row, 1, 1)
        self.edit_arguments = QLineEdit()
        self.edit_arguments.setMaximumWidth(_FIELD_MAX_W)
        self.edit_arguments.setPlaceholderText("Arguments (optional)")
        grid.addWidget(QLabel("Arguments:"), 2, 0)
        grid.addWidget(self.edit_arguments, 2, 1)
        grid.setColumnStretch(1, 1)
        lay.addWidget(self._gui_body)

        self.edit_dir_gui.textChanged.connect(self._changed)
        self.edit_tool.textChanged.connect(self._changed)
        self.edit_arguments.textChanged.connect(self._changed)
        return box

    def _dir_row(self, branch: str) -> QWidget:
        row = QWidget()
        lay = QHBoxLayout(row)
        lay.setContentsMargins(0, 0, 0, 0)
        edit = QLineEdit()
        edit.setMaximumWidth(_FIELD_MAX_W)
        edit.setPlaceholderText("Working directory")
        lay.addWidget(edit, 1)
        button = QPushButton("Browse…")
        button.clicked.connect(lambda: self._browse_dir(edit))
        lay.addWidget(button)
        if branch == "cli":
            self.edit_dir_cli = edit
        else:
            self.edit_dir_gui = edit
        return row

    def _browse_dir(self, edit: QLineEdit) -> None:
        start = edit.text().strip() or os.getcwd()
        path = QFileDialog.getExistingDirectory(
            self, "Select working directory", start)
        if path:
            edit.setText(path)

    def _browse_tool(self) -> None:
        start = self.edit_dir_gui.text().strip() or os.getcwd()
        path, _ = QFileDialog.getOpenFileName(
            self, "Select third-party flash tool", start,
            "Executables (*.exe *.bat *.cmd);;All files (*.*)")
        if path:
            self.edit_tool.setText(path)

    def _changed(self, *_args) -> None:
        self.changed.emit()

    def _refresh(self) -> None:
        cli = self.radio_cli.isChecked()
        self._cli_body.setEnabled(cli)
        self._gui_body.setEnabled(not cli)
        self._cli_body.setStyleSheet("" if cli else _GREY_STYLE)
        self._gui_body.setStyleSheet("" if not cli else _GREY_STYLE)

    # ------------------------------------------------------------- values
    def item(self) -> dict:
        item = default_item()
        item["id"] = self._id
        item["name"] = self.edit_name.text().strip()
        item["method"] = "gui" if self.radio_gui.isChecked() else "cli"
        item["operator_message"] = self.edit_message.toPlainText().strip()
        item["cli"] = {
            "terminal": self.combo_terminal.currentText(),
            "run_as_admin": _bool_text(self.combo_admin.currentText()),
            "show_window": _bool_text(self.combo_show.currentText()),
            "working_dir": self.edit_dir_cli.text().strip(),
            "command": self.edit_command.text().strip(),
            "pass_keywords": [self.combo_pass.keyword()]
            if self.combo_pass.keyword() else [],
            "fail_keywords": [self.combo_fail.keyword()]
            if self.combo_fail.keyword() else [],
            "timeout_s": float(self.spin_timeout.value()),
        }
        item["gui"] = {
            "working_dir": self.edit_dir_gui.text().strip(),
            "tool_path": self.edit_tool.text().strip(),
            "arguments": self.edit_arguments.text().strip(),
        }
        return item

    def set_item(self, item: dict) -> None:
        item = item or {}
        self._id = str(item.get("id") or "")
        self.edit_name.setText(str(item.get("name") or ""))
        method = str(item.get("method") or "cli")
        self.radio_gui.setChecked(method == "gui")
        self.radio_cli.setChecked(method != "gui")
        self.edit_message.setPlainText(str(item.get("operator_message") or ""))
        cli = item.get("cli") or {}
        self.combo_terminal.setCurrentText(
            str(cli.get("terminal") or "cmd")
            if str(cli.get("terminal") or "cmd") in TERMINALS else "cmd")
        self.combo_admin.setCurrentText(_yes_no(cli.get("run_as_admin", False)))
        self.combo_show.setCurrentText(_yes_no(cli.get("show_window", True)))
        self.edit_dir_cli.setText(str(cli.get("working_dir") or ""))
        self.edit_command.setText(str(cli.get("command") or ""))
        pass_kw = list(cli.get("pass_keywords") or [])
        self.combo_pass.set_keyword(str(pass_kw[0]) if pass_kw else "")
        fail_kw = list(cli.get("fail_keywords") or [])
        self.combo_fail.set_keyword(str(fail_kw[0]) if fail_kw else "")
        try:
            self.spin_timeout.setValue(float(cli.get("timeout_s") or 60.0))
        except (TypeError, ValueError):
            self.spin_timeout.setValue(60.0)
        gui = item.get("gui") or {}
        self.edit_dir_gui.setText(str(gui.get("working_dir") or ""))
        self.edit_tool.setText(str(gui.get("tool_path") or ""))
        self.edit_arguments.setText(str(gui.get("arguments") or ""))
        self._refresh()

    def reset(self) -> None:
        self._id = ""
        self.set_item(default_item())


class _TestWorker(QThread):
    """Run one item off the GUI thread; the result is a plain dict."""

    finished_result = Signal(object)

    def __init__(self, item: dict, confirm=None, guard=None,
                 parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self._item = copy.deepcopy(item)
        self._confirm = confirm
        self._guard = guard

    def run(self) -> None:
        try:
            result = run_item(self._item, confirm=self._confirm,
                              guard=self._guard)
        except Exception as exc:      # noqa: BLE001 - a test never crashes
            result = {
                "verdict": VERDICT_ERROR,
                "reason": f"{type(exc).__name__}: {exc}",
                "command": "", "working_dir": "", "lines": [],
                "stdout": "", "stderr": "", "exit_code": None,
                "matched_keyword": "", "duration_s": 0.0,
                "timestamp": "",
            }
        self.finished_result.emit(result)


class FirmwareItemDialog(QDialog):
    """Edit one item in a modal; Save replaces the row, Cancel discards."""

    def __init__(self, item: dict, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.setWindowTitle("Edit Firmware Flash item")
        # M254b: the compact editor needs ~700 px; the old 720 px default
        # forced a scroll to reach the bottom control of the GUI variant.
        self.resize(920, 780)
        lay = QVBoxLayout(self)
        scroll = QScrollArea()
        scroll.setWidgetResizable(True)
        self.editor = TemplateEditor()
        self.editor.set_item(item)
        scroll.setWidget(self.editor)
        lay.addWidget(scroll, 1)
        buttons = QDialogButtonBox(
            QDialogButtonBox.StandardButton.Save
            | QDialogButtonBox.StandardButton.Cancel)
        buttons.accepted.connect(self.accept)
        buttons.rejected.connect(self.reject)
        lay.addWidget(buttons)

    def item(self) -> dict:
        return self.editor.item()


class FirmwareConfigPanel(QWidget):
    """Node 03: free list + shared template + Test this step."""

    #: M254b-fix: the two-pane editor needs this width - the left list
    #: keeps its 330 px and the right template editor's grid floor is
    #: ~518 px, so a narrower dialog put a horizontal scrollbar under the
    #: editor (M185 1440x900 audit).
    PREFERRED_DIALOG_SIZE = (920, 660)

    content_changed = Signal()

    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self._items: list[dict] = []
        self._selected_id = ""
        self._last_log = ""
        self._last_verdict = ""
        self._worker = None
        self._tested_signature = ""
        self._loading = False

        root = QVBoxLayout(self)
        root.setContentsMargins(0, 0, 0, 0)
        root.setSpacing(8)
        title = QLabel("Firmware Flash")
        title.setObjectName("strong")
        root.addWidget(title)
        hint = QLabel(
            "One item = one flash operation.  Add any number of items; "
            "node 06 inserts them before/after a selected FCT row.  "
            "Test this step is advisory only and its log never enters the "
            "DUT report.")
        hint.setObjectName("muted")
        hint.setWordWrap(True)
        root.addWidget(hint)

        split = QSplitter(Qt.Orientation.Horizontal)
        split.setChildrenCollapsible(False)
        left = QWidget()
        left_lay = QVBoxLayout(left)
        left_lay.setContentsMargins(0, 0, 0, 0)
        lbl = QLabel("Flash items")
        lbl.setObjectName("strong")
        left_lay.addWidget(lbl)
        self.list = QListWidget()
        self.list.setSelectionMode(
            QAbstractItemView.SelectionMode.SingleSelection)
        self.list.setContextMenuPolicy(
            Qt.ContextMenuPolicy.CustomContextMenu)
        self.list.customContextMenuRequested.connect(self._show_menu)
        self.list.itemSelectionChanged.connect(self._on_selected)
        self.list.itemDoubleClicked.connect(lambda _item: self._edit())
        left_lay.addWidget(self.list, 1)
        split.addWidget(left)

        right = QWidget()
        right_lay = QVBoxLayout(right)
        right_lay.setContentsMargins(0, 0, 0, 0)
        self.editor = TemplateEditor()
        self.editor.changed.connect(self._on_editor_changed)
        self.scroll = QScrollArea()
        self.scroll.setWidgetResizable(True)
        self.scroll.setWidget(self.editor)
        right_lay.addWidget(self.scroll, 1)

        self.lbl_status = QLabel("NOT TESTED")
        self.lbl_status.setObjectName("muted")
        right_lay.addWidget(self.lbl_status)

        btn_row = QHBoxLayout()
        self.btn_reset = QPushButton("Reset")
        self.btn_add = QPushButton("Add to list")
        self.btn_test = QPushButton("Test this step")
        self.btn_view = QPushButton("View log")
        self.btn_view.setEnabled(False)
        for button in (self.btn_reset, self.btn_add, self.btn_test,
                       self.btn_view):
            btn_row.addWidget(button)
        btn_row.addStretch(1)
        right_lay.addLayout(btn_row)
        split.addWidget(right)
        split.setStretchFactor(0, 0)
        split.setStretchFactor(1, 1)
        split.setSizes([330, 720])
        root.addWidget(split, 1)

        self.lbl_footer = QLabel("")
        self.lbl_footer.setObjectName("muted")
        self.lbl_footer.setWordWrap(True)
        root.addWidget(self.lbl_footer)

        self.btn_reset.clicked.connect(self._reset_template)
        self.btn_add.clicked.connect(self._add_item)
        self.btn_test.clicked.connect(self._test_item)
        self.btn_view.clicked.connect(self._show_log)
        self._refresh_footer()
        self._render_list()

    # ----------------------------------------------------------- data
    def values(self) -> dict:
        return {"items": [copy.deepcopy(item) for item in self._items]}

    def set_values(self, config: dict) -> None:
        config = config or {}
        # normalize both shapes (items / legacy fat-oobe) and keep one
        # keyword per verdict
        config, _errors = parse_firmware(config)
        items = (config or {}).get("items") or []
        self._items = [copy.deepcopy(item) for item in items
                       if isinstance(item, dict)]
        self._selected_id = self._items[0]["id"] if self._items else ""
        self._loading = True
        try:
            self._render_list()
            self._sync_editor()
        finally:
            self._loading = False
        self._refresh_footer()
        self._last_log = ""
        self._set_status("NOT TESTED")

    def items(self) -> list[dict]:
        return [copy.deepcopy(item) for item in self._items]

    def any_enabled(self) -> bool:
        return bool(self._items)

    def _set_status(self, verdict: str) -> None:
        self._last_verdict = verdict
        colour = {"PASS": "#1f7a3f", "FAIL": "#b3261e",
                  "ERROR": "#b3261e"}.get(verdict, "#66707a")
        self.lbl_status.setText(f"Test status: {verdict}")
        self.lbl_status.setStyleSheet(f"color:{colour};")

    # ---------------------------------------------------------- list
    def _render_list(self) -> None:
        self.list.blockSignals(True)
        try:
            self.list.clear()
            for item in self._items:
                entry = QListWidgetItem(
                    f"{item.get('name') or '(unnamed)'}\n"
                    f"{item_summary(item)}")
                entry.setData(Qt.ItemDataRole.UserRole, item.get("id"))
                entry.setToolTip(
                    f"Name: {item.get('name') or '-'}\n"
                    f"{item_summary(item)}\n"
                    f"Operator message: "
                    f"{item.get('operator_message') or '(none)'}")
                self.list.addItem(entry)
                if item.get("id") == self._selected_id:
                    self.list.setCurrentItem(entry)
        finally:
            self.list.blockSignals(False)

    def _selected_item(self) -> dict | None:
        for item in self._items:
            if item.get("id") == self._selected_id:
                return item
        return None

    def _on_selected(self) -> None:
        entry = self.list.currentItem()
        if entry is None:
            return
        self._selected_id = str(entry.data(Qt.ItemDataRole.UserRole) or "")
        self._sync_editor()

    def _sync_editor(self) -> None:
        item = self._selected_item()
        self._loading = True
        try:
            if item is None:
                self.editor.reset()
            else:
                self.editor.set_item(item)
        finally:
            self._loading = False
        self._tested_signature = self._signature(self.editor.item())
        self._set_status("NOT TESTED" if self._last_verdict not in (
            "PASS",) else "NOT TESTED")

    # -------------------------------------------------------- template
    def _on_editor_changed(self) -> None:
        if self._loading:
            return
        signature = self._signature(self.editor.item())
        if signature != self._tested_signature:
            self._set_status("NOT TESTED")
            self.btn_view.setEnabled(False)
        self.content_changed.emit()

    @staticmethod
    def _signature(item: dict) -> str:
        import json
        return json.dumps({k: item.get(k) for k in
                           ("name", "method", "operator_message",
                            "cli", "gui")}, sort_keys=True)

    def _reset_template(self) -> None:
        self._selected_id = ""
        self._loading = True
        try:
            self.editor.reset()
            self.list.blockSignals(True)
            try:
                self.list.clearSelection()
                self.list.setCurrentRow(-1)
            finally:
                self.list.blockSignals(False)
        finally:
            self._loading = False
        self._tested_signature = self._signature(self.editor.item())
        self._set_status("NOT TESTED")
        self.btn_view.setEnabled(False)
        self._refresh_footer()

    def _add_item(self) -> None:
        item = self.editor.item()
        if not str(item.get("name") or "").strip():
            QMessageBox.warning(self, "Add to list",
                                "Give the item a name first.")
            return
        errors = item_errors(item)
        if errors:
            # advisory: the operator may add a step that is not runnable
            # yet; the FCT run will report ERROR on it.
            QMessageBox.information(
                self, "Add to list",
                "The item was added, but it may not run in FCT:\n\n"
                + "\n".join(f"• {error}" for error in errors))
        if not item.get("id"):
            item["id"] = self._next_id()
        # replace the selected item when it is the same id, else append
        existing = next((i for i, value in enumerate(self._items)
                         if value.get("id") == item.get("id")), None)
        if existing is None:
            self._items.append(copy.deepcopy(item))
            self._selected_id = item["id"]
        else:
            self._items[existing] = copy.deepcopy(item)
            self._selected_id = item["id"]
        self._render_list()
        # The template is a scratch pad: after Add the right side returns
        # to an empty template (user direction 2026-12-08).
        self._reset_template()
        self.content_changed.emit()
        self._refresh_footer()
        self._set_status("NOT TESTED")
        self.btn_view.setEnabled(False)

    def _next_id(self) -> str:
        highest = 0
        for item in self._items:
            text = str(item.get("id") or "")
            if text.startswith("fw_"):
                try:
                    highest = max(highest, int(text[3:]))
                except ValueError:
                    pass
        return f"fw_{highest + 1}"

    def _edit(self) -> None:
        item = self._selected_item()
        if item is None:
            return
        dialog = FirmwareItemDialog(item, self)
        if dialog.exec() != QDialog.DialogCode.Accepted:
            return
        new_item = dialog.item()
        if not str(new_item.get("name") or "").strip():
            QMessageBox.warning(self, "Edit item",
                                "The item name cannot be empty.")
            return
        new_item["id"] = item["id"]
        index = self._items.index(item)
        self._items[index] = copy.deepcopy(new_item)
        self._selected_id = new_item["id"]
        self._render_list()
        self._sync_editor()
        self.content_changed.emit()

    def _duplicate(self) -> None:
        item = self._selected_item()
        if item is None:
            return
        duplicate = copy.deepcopy(item)
        duplicate["id"] = self._next_id()
        duplicate["name"] = f"{item.get('name') or 'item'} copy"
        index = self._items.index(item)
        self._items.insert(index + 1, duplicate)
        self._selected_id = duplicate["id"]
        self._render_list()
        self._sync_editor()
        self.content_changed.emit()

    def _delete(self) -> None:
        item = self._selected_item()
        if item is None:
            return
        index = self._items.index(item)
        del self._items[index]
        self._selected_id = (self._items[min(index, len(self._items) - 1)]
                             ["id"] if self._items else "")
        self._render_list()
        self._sync_editor()
        self.content_changed.emit()
        self._refresh_footer()

    def _show_menu(self, pos) -> None:
        from PySide6.QtWidgets import QMenu
        entry = self.list.itemAt(pos)
        if entry is None:
            return
        self.list.setCurrentItem(entry)
        menu = QMenu(self)
        menu.addAction("Edit", self._edit)
        menu.addAction("Duplicate", self._duplicate)
        menu.addAction("Delete", self._delete)
        menu.exec(self.list.mapToGlobal(pos))

    # ------------------------------------------------------------- test
    def _test_item(self) -> None:
        item = self.editor.item()
        if not str(item.get("name") or "").strip():
            QMessageBox.warning(self, "Test this step",
                                "Give the item a name first.")
            return
        errors = item_errors(item)
        if errors:
            QMessageBox.warning(
                self, "Test this step",
                "Fix these before testing:\n\n"
                + "\n".join(f"• {error}" for error in errors))
            return
        if self._worker is not None and self._worker.isRunning():
            QMessageBox.information(self, "Test this step",
                                    "A test is already running.")
            return

        confirm = None
        message = str(item.get("operator_message") or "").strip()
        if message:
            answer = self._ask_go_stop(message)
            if answer != "go":
                self._last_log = "Operator STOP before flashing."
                self._set_status("FAIL")
                self.btn_view.setEnabled(True)
                return
            confirm = lambda _item: True

        guard = None
        if str(item.get("method") or "") == "gui":
            tool = str((item.get("gui") or {}).get("tool_path") or "")
            if gui_process_running(tool):
                action = self._ask_gui_guard(tool)
                if not action:
                    self._last_log = "Operator cancelled the GUI relaunch."
                    self._set_status("FAIL")
                    self.btn_view.setEnabled(True)
                    return
                guard = lambda _item, a=action: a

        self.btn_test.setEnabled(False)
        self._set_status("RUNNING")
        self._worker = _TestWorker(item, confirm=confirm, guard=guard,
                                   parent=self)
        self._worker.finished_result.connect(self._on_test_done)
        self._worker.start()

    def _on_test_done(self, result: dict) -> None:
        self.btn_test.setEnabled(True)
        verdict = str(result.get("verdict") or VERDICT_ERROR)
        self._set_status(verdict)
        self._last_log = self._format_log(result)
        self._tested_signature = self._signature(self.editor.item())
        self.btn_view.setEnabled(True)
        if verdict != VERDICT_PASS:
            QMessageBox.warning(
                self, "Test this step",
                f"Test {verdict}: {result.get('reason') or ''}\n\n"
                "The step was not added to the report and may not run in FCT.")

    @staticmethod
    def _format_log(result: dict) -> str:
        lines = [
            f"Verdict: {result.get('verdict')}",
            f"Reason: {result.get('reason')}",
            f"Command: {result.get('command')}",
            f"Working dir: {result.get('working_dir')}",
            f"Exit code: {result.get('exit_code')}",
            f"Matched keyword: {result.get('matched_keyword')}",
            f"Duration: {result.get('duration_s')} s",
            f"Timestamp: {result.get('timestamp')}",
            "",
            "Output:",
        ]
        lines.extend(str(line) for line in (result.get("lines") or []))
        return "\n".join(lines)

    def _show_log(self) -> None:
        if not self._last_log:
            return
        dialog = QDialog(self)
        dialog.setWindowTitle("Firmware Flash — Test log")
        dialog.resize(900, 600)
        lay = QVBoxLayout(dialog)
        view = QPlainTextEdit()
        view.setReadOnly(True)
        view.setPlainText(self._last_log)
        lay.addWidget(view)
        buttons = QDialogButtonBox(QDialogButtonBox.StandardButton.Close)
        buttons.rejected.connect(dialog.reject)
        buttons.accepted.connect(dialog.accept)
        lay.addWidget(buttons)
        dialog.exec()

    def _ask_go_stop(self, message: str) -> str:
        box = QMessageBox(self)
        box.setWindowTitle("Firmware Flash · Go / Stop")
        box.setText(message)
        box.setIcon(QMessageBox.Icon.Question)
        go = box.addButton("Go", QMessageBox.ButtonRole.AcceptRole)
        stop = box.addButton("Stop", QMessageBox.ButtonRole.RejectRole)
        box.exec()
        return "go" if box.clickedButton() is go else "stop"

    def _ask_gui_guard(self, tool: str) -> str:
        """Three-way GUI guard: continue existing / wait+relaunch."""
        box = QMessageBox(self)
        box.setWindowTitle("Third-party GUI already open")
        box.setText(
            f"The third-party GUI is already running:\n{tool}\n\n"
            "Continue in the existing window, or close it manually and "
            "let MTK launch a fresh one.  MTK never closes it for you.")
        box.setIcon(QMessageBox.Icon.Warning)
        keep = box.addButton("Continue in existing GUI",
                             QMessageBox.ButtonRole.AcceptRole)
        relaunch = box.addButton("Close GUI, then MTK relaunches",
                                 QMessageBox.ButtonRole.ActionRole)
        cancel = box.addButton("Cancel", QMessageBox.ButtonRole.RejectRole)
        box.exec()
        if box.clickedButton() is keep:
            return "continue"
        if box.clickedButton() is relaunch:
            return "relaunch"
        return ""

    def _refresh_footer(self) -> None:
        if not self._items:
            self.lbl_footer.setText(
                "No firmware flash item — FCT will run without flashing.")
        else:
            self.lbl_footer.setText(
                f"{len(self._items)} flash item(s).  Node 06 inserts them "
                "before/after the selected FCT row; the list order is the "
                "default insertion order.")

    def changeEvent(self, event) -> None:  # noqa: N802 - Qt override
        if event.type() == QEvent.Type.EnabledChange:
            self.setStyleSheet("" if self.isEnabled() else _GREY_STYLE)
        super().changeEvent(event)


__all__ = [
    "FirmwareConfigPanel", "FirmwareItemDialog", "KeywordCombo",
    "TemplateEditor",
]

# explicit unused aliases kept for older imports
_ = (default_firmware, METHODS, item_snapshot, VERDICT_ERROR,
     VERDICT_FAIL)
