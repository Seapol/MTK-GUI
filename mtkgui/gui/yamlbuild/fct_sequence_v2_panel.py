# -*- coding: utf-8 -*-
"""v2 node 06 Build FCT Test Sequence — Qt panel (M160).

Qt skin over :mod:`mtkgui.gui.yamlbuild.fct_build`.  Renders the edited
FCT sequence into a six-column step table, exposes a two-level
``category`` + ``type`` selector and a right-side editor split into the
common block plus one page per category (QStackedWidget).

This panel is PURE data editing: it wraps ``FctSequence`` / ``FctStep``
and ``to_project_fct_cases`` / ``from_project_fct_cases`` — no execution
logic, no channel I/O (the P3-B3 red line).
"""
from __future__ import annotations

import copy
import json

from PySide6.QtCore import Qt, QTimer, Signal
from PySide6.QtGui import QBrush, QColor
from PySide6.QtWidgets import (
    QAbstractItemView,
    QApplication,
    QCheckBox,
    QComboBox,
    QDialog,
    QDialogButtonBox,
    QDoubleSpinBox,
    QFileDialog,
    QFormLayout,
    QFrame,
    QGroupBox,
    QHBoxLayout,
    QHeaderView,
    QLabel,
    QLineEdit,
    QMenu,
    QMessageBox,
    QPlainTextEdit,
    QPushButton,
    QScrollArea,
    QSizePolicy,
    QSpinBox,
    QSplitter,
    QStackedWidget,
    QTableWidget,
    QTableWidgetItem,
    QVBoxLayout,
    QWidget,
)

from mtkgui.engine.step_types import (
    CATEGORY_BLUETOOTH,
    CATEGORY_CONSOLE,
    CATEGORY_EXTERNAL_GUI,
    CATEGORY_MEASUREMENT,
    CATEGORY_MESSAGE,
    CATEGORY_OPERATION,
    CATEGORY_TRANSFER,
    CATEGORY_WIFI,
    FCT_CATEGORY_ORDER,
    FCT_STEP_CATEGORIES,
)
from mtkgui.engine.fct_vars import (
    KNOWN_STATIC_VARIABLES,
    RUNTIME_VARIABLES,
    build_static_variables,
    referenced_variables,
    variable_rows,
)
from mtkgui.gui.theme import StyleSpec
from mtkgui.gui.yamlbuild.command_snippet_helper import (
    PAGE_WINDOWS,
    with_snippets,
)
from mtkgui.gui.yamlbuild.fct_build import (
    DEFAULT_KEYWORD_FAIL,
    DEFAULT_KEYWORD_PASS,
    FCT_TEMPLATES,
    OP_TYPE_NAMES,
    STANDARD_OPERATIONS,
    TEMPLATE_BLUETOOTH,
    TEMPLATE_CONSOLE,
    TEMPLATE_CONSOLE_CLI,
    TEMPLATE_EXTERNAL_GUI,
    TEMPLATE_MESSAGE,
    TEMPLATE_OPERATION,
    TEMPLATE_TRANSFER,
    TEMPLATE_WIFI,
    FctSequence,
    FctStep,
    default_fct_step,
    default_fct_step_params,
    fct_template,
    fct_type_label,
)

#: step table columns, in order (M201 Node 06 six-column design)
COLUMNS = ("#", "Step", "Type", "Channel", "Stop on fail", "Not test")

_SPINE_TEXT = "Firmware Flash → FCT body → Teardown"
_SPINE_TEXT_NO_FLASH = "FCT body → Teardown"


def _split_csv(text: str) -> list:
    """Comma-separated keywords -> list (stripped, empties dropped)."""
    return [part.strip() for part in str(text).split(",") if part.strip()]


def _split_lines(text: str) -> list:
    """One keyword/pattern per line -> list; a comma list stays valid."""
    lines = [part.strip() for part in str(text).splitlines()
             if part.strip()]
    if len(lines) == 1 and "," in lines[0]:
        lines = _split_csv(lines[0])
    return lines


def _escape_control(text: str) -> str:
    """Show CR/LF/TAB visibly in a single-line editor."""
    return (str(text).replace("\r", "\\r")
            .replace("\n", "\\n").replace("\t", "\\t"))


def _unescape_control(text: str) -> str:
    """Turn visible escape tokens typed in the editor back into chars."""
    return (str(text).replace("\\r", "\r")
            .replace("\\n", "\n").replace("\\t", "\t"))


def _compact_form(parent=None) -> QFormLayout:
    """A form whose fields stay readable at every dialog width.

Label sits left of the field when the pair fits, and moves above the
field when the right pane is narrow (RowWrapPolicy.WrapLongRows).  A
fixed left label column used to force the editor wider than the pane
at 1000 px and clip the right edge.  Inputs keep a deliberate width via
``_fix_width``; the outer right column scrolls vertically when a tall
template needs the space.
"""
    form = QFormLayout(parent)
    form.setFieldGrowthPolicy(
        QFormLayout.FieldGrowthPolicy.FieldsStayAtSizeHint)
    form.setLabelAlignment(Qt.AlignmentFlag.AlignLeft
                           | Qt.AlignmentFlag.AlignVCenter)
    form.setRowWrapPolicy(QFormLayout.RowWrapPolicy.WrapLongRows)
    form.setHorizontalSpacing(10)
    form.setVerticalSpacing(8)
    return form


def _fix_width(widget, width: int):
    """Give a parameter widget a stable, readable width.

    Fixed widths also keep the M185 layout audit happy: a widget at its
    own cap is never reported as ``input_oversized``.
    """
    widget.setMinimumWidth(width)
    widget.setMaximumWidth(width)
    return widget


def _type_label(step: FctStep) -> str:
    """The left ``Type`` cell - operator-facing label, not the raw atom."""
    return fct_type_label(step.category, step.type)


def _iter_strings(value):
    if isinstance(value, str):
        yield value
    elif isinstance(value, list):
        for item in value:
            yield from _iter_strings(item)
    elif isinstance(value, dict):
        for item in value.values():
            yield from _iter_strings(item)


def _step_variable_refs(step: FctStep) -> list[str]:
    """Every ``{{name}}`` referenced by one FCT step, first-use order."""
    texts = [step.command, *step.expect_pass, *step.expect_fail]
    texts.extend(_iter_strings(step.params))
    out: list[str] = []
    for text in texts:
        for name in referenced_variables(text):
            if name not in out:
                out.append(name)
    return out


class BuildFctSequencePanel(QWidget):
    """Node 06: edit the flat FCT sequence + keyword tables."""

    #: M201: the six-column table + full right-hand editor need room;
    #: below this width the editor becomes a stack of clipped fields.
    PREFERRED_DIALOG_SIZE = (1500, 950)
    MINIMUM_DIALOG_SIZE = (1000, 720)

    content_changed = Signal()

    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self._sequence = FctSequence(name="FCT Sequence")
        self._selected_index = -1
        self._loading = False
        # M159: console-authored steps land here from the shared buffer
        self._capture_buffer = None
        self._dut_type = "linux"
        self._console_channels: list[dict] = []
        #: node 03 flash items (snapshot, source of truth stays on 03)
        self._firmware_items: list[dict] = []
        #: M200: read-only static variables copied from Station Resource
        self._run_vars: dict = {}
        self._station_equipment: dict = {}
        #: M200: live Test Work Flow serial ports (serN -> COMx)
        self._serial_ports: dict[str, str] = {}
        self._console_ssh: dict = {}

        root = QVBoxLayout(self)
        root.setContentsMargins(0, 0, 0, 0)
        self.setMinimumWidth(900)

        # --------------------------------------------------- spine label
        self.lbl_spine = QLabel(_SPINE_TEXT_NO_FLASH)
        self.lbl_spine.setObjectName("strong")
        root.addWidget(self.lbl_spine)

        # ------------------------------------------------- row buttons
        btn_row = QHBoxLayout()
        self.btn_add = QPushButton("Add Step")
        self.btn_add.setMenu(self._build_add_menu())
        # M159: pull the steps drafted from console annotations
        self.btn_import = QPushButton("Import from Console capture")
        self.btn_import.setToolTip(
            "Preview captured batches and append or insert the selected "
            "steps into this FCT sequence")
        self.btn_import.setEnabled(False)
        self.btn_import.clicked.connect(self._import_capture_dialog)
        self.btn_delete = QPushButton("Delete")
        self.btn_duplicate = QPushButton("Duplicate")
        self.btn_move_up = QPushButton("Move up")
        self.btn_move_down = QPushButton("Move down")
        self.btn_insert_flash = QPushButton("Import Flash")
        self.btn_insert_flash.setToolTip(
            "Import every Node 03 firmware Flash item once, in Node 03 "
            "order.  Parameters stay on Node 03.  No single-item insert.")
        self.btn_insert_flash.clicked.connect(self._import_flash_dialog)
        self.btn_delete.clicked.connect(self._delete_step)
        self.btn_duplicate.clicked.connect(self._duplicate_step)
        self.btn_move_up.clicked.connect(lambda: self._move(-1))
        self.btn_move_down.clicked.connect(lambda: self._move(+1))
        btn_row.addWidget(self.btn_add)
        btn_row.addWidget(self.btn_import)
        btn_row.addWidget(self.btn_delete)
        btn_row.addWidget(self.btn_duplicate)
        btn_row.addWidget(self.btn_move_up)
        btn_row.addWidget(self.btn_move_down)
        btn_row.addWidget(self.btn_insert_flash)
        btn_row.addStretch(1)
        root.addLayout(btn_row)

        # -------------------------------------------------------- table
        self.table = QTableWidget(0, len(COLUMNS))
        self.table.setHorizontalHeaderLabels(list(COLUMNS))
        self.table.setEditTriggers(QAbstractItemView.EditTrigger.NoEditTriggers)
        self.table.setSelectionBehavior(
            QAbstractItemView.SelectionBehavior.SelectRows)
        self.table.setSelectionMode(
            QAbstractItemView.SelectionMode.SingleSelection)
        # M201: the first column already carries the order number; hide
        # the QTableWidget row header so the table is exactly six
        # columns and numbers are not printed twice.
        self.table.verticalHeader().setVisible(False)
        header = self.table.horizontalHeader()
        header.setStretchLastSection(False)
        header.setSectionResizeMode(1, QHeaderView.ResizeMode.Stretch)
        for column, width in enumerate((40, 0, 130, 82, 104, 84)):
            if column == 1:
                continue
            self.table.setColumnWidth(column, width)
        self.table.currentCellChanged.connect(self._on_row_selected)

        # M158f: master-detail split - the step table on the left, the
        # selected-step editor and the (collapsed) keyword tables on the
        # right.
        split = QSplitter(Qt.Orientation.Horizontal)
        split.addWidget(self.table)
        # M255: the right column (selected-step editor + run variables +
        # keyword tables) can be taller than a non-maximized dialog.  Put
        # it in its own vertical scroll area so Qt never squeezes the
        # groups below their natural height (which used to overlap the
        # Capture rows with the group underneath).
        right = QScrollArea()
        right.setWidgetResizable(True)
        right.setFrameShape(QFrame.Shape.NoFrame)
        right.setHorizontalScrollBarPolicy(
            Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        right_body = QWidget()
        right_lay = QVBoxLayout(right_body)
        right_lay.setContentsMargins(0, 0, 4, 0)
        self._right_body = right_body
        self._right_layout = right_lay
        self._build_editor(right_lay)
        self._build_run_variables(right_lay)
        self._build_keywords(right_lay)
        right_lay.addStretch(1)
        right.setWidget(right_body)
        split.addWidget(right)
        split.setStretchFactor(0, 54)
        split.setStretchFactor(1, 46)
        # Leave the right editor enough width at the 1000 px dialog
        # minimum so every fixed-width field and its label stay inside
        # the pane (no clipped right edge).
        split.setSizes([560, 480])
        root.addWidget(split, 1)

        # M159: one-line authoring hint (never a block)
        self.lbl_recommend = QLabel()
        # M215: serial deploy misconfiguration is a yellow banner, not a
        # silent missing row
        self.lbl_deploy_warn = QLabel()
        self.lbl_deploy_warn.setWordWrap(True)
        self.lbl_deploy_warn.setStyleSheet(
            "color: #8a6d3b; background: #fcf8e3;"
            " border: 1px solid #faebcc; border-radius: 4px;"
            " padding: 4px 8px;")
        self.lbl_deploy_warn.hide()
        self._deploy_enabled = False
        self._deploy_files: list = []
        root.addWidget(self.lbl_recommend)
        root.addWidget(self.lbl_deploy_warn)
        self.set_dut_type("linux")

        self._render()

    def resizeEvent(self, event) -> None:  # noqa: N802 - Qt override
        super().resizeEvent(event)
        if hasattr(self, "stack"):
            self._sync_editor_height()

    # ------------------------------------------------------------- UI
    def _build_add_menu(self) -> QMenu:
        menu = QMenu(self.btn_add)
        # 9 standard operations: one predictable entry point for the
        # structure rows every sequence needs.
        std = menu.addMenu("Standard operations")
        for label, category, sub_type in STANDARD_OPERATIONS:
            std.addAction(
                label,
                lambda c=category, t=sub_type: self._add_step(c, t))
        menu.addSeparator()
        for category in FCT_CATEGORY_ORDER:
            sub = menu.addMenu(category)
            for sub_type in FCT_STEP_CATEGORIES[category]:
                sub.addAction(
                    fct_type_label(category, sub_type),
                    lambda c=category, t=sub_type: self._add_step(c, t))
        return menu

    def _build_editor(self, root) -> None:
        group = QGroupBox("Selected step")
        self._editor_group = group
        outer = QVBoxLayout(group)

        common = _compact_form()
        self.edit_name = QLineEdit()
        self.edit_name.setPlaceholderText("e.g. Boot wait for prompt")
        self.edit_name.setToolTip(
            "Step name shown in the sequence table, logs and report.\n"
            "Example: Boot wait for prompt")
        self.edit_category = QComboBox()
        self.edit_category.setInsertPolicy(QComboBox.NoInsert)
        self.edit_category.addItems(list(FCT_CATEGORY_ORDER))
        self.edit_category.setToolTip(
            "Step family. Changing it resets the Type and its parameters.\n"
            "Example: Console (serial / SSH / host command).")
        self.edit_type = QComboBox()
        self.edit_type.setInsertPolicy(QComboBox.NoInsert)
        self.edit_type.setToolTip(
            "Exact action this row performs.\n"
            "Example: Console Serial waits for text on a serial channel.")
        self.edit_channel = QComboBox()
        self.edit_channel.setEditable(True)
        self.edit_channel.setInsertPolicy(QComboBox.NoInsert)
        self.edit_channel.lineEdit().setPlaceholderText(
            "e.g. ser1 (serial) / ssh1 (SSH)")
        self._channel_tip = (
            "Configured console / SSH channel key.\n"
            "Examples: ser1 = serial console; ssh1 = SSH session.\n"
            "Transfer rows use ser1 for serial and ssh1 for SFTP.")
        self.edit_channel.setToolTip(self._channel_tip)
        self.edit_channel.lineEdit().setToolTip(self._channel_tip)
        self.edit_stop_on_fail = QCheckBox(
            "Stop run on FAIL / ERROR")
        self.edit_stop_on_fail.setToolTip(
            "Default off: record the FAIL/ERROR and continue the run.\n"
            "On: stop immediately after this row, like the main Stop button.\n"
            "Example: enable on Kernel check to stop before deployment.")
        self.edit_not_tested = QCheckBox(
            "Skip this step (Not test)")
        self.edit_not_tested.setToolTip(
            "Publish this row as disabled / Not test and skip it at run time.\n"
            "Same rule as Node 05 and the Test Work Flow FCT Enable cell.\n"
            "All rows Not test blocks Lock & Next.")
        self._common_form = common
        _fix_width(self.edit_name, 320)
        _fix_width(self.edit_category, 190)
        _fix_width(self.edit_type, 280)
        _fix_width(self.edit_channel, 250)
        common.addRow("Step name", self.edit_name)
        common.addRow("Category", self.edit_category)
        common.addRow("Type", self.edit_type)
        common.addRow("Console channel", self.edit_channel)
        self.edit_resource = QLineEdit()
        self.edit_resource.setPlaceholderText(
            "e.g. fixture-A1 (optional)")
        self.edit_resource.setToolTip(
            "Optional free-form resource / inventory reference for this row.\n"
            "Example: fixture-A1, psu_main.  Leave blank when not needed.")
        _fix_width(self.edit_resource, 320)
        common.addRow("Resource (opt.)", self.edit_resource)
        common.addRow("", self.edit_stop_on_fail)
        common.addRow("", self.edit_not_tested)
        outer.addLayout(common)

        self.stack = QStackedWidget()
        # The stacked page must take its natural height: with flexible
        # height Qt squeezed the capture rows into each other when the
        # window was smaller than the full editor.  The outer dialog is
        # already scrollable, so a taller panel simply scrolls cleanly.
        self.stack.setSizePolicy(QSizePolicy.Policy.Expanding,
                                 QSizePolicy.Policy.Fixed)
        self._pages = {}
        self._phase_widgets: dict[str, dict] = {}
        for template in FCT_TEMPLATES:
            page = self._build_template_page(template)
            self._pages[template] = page
            self.stack.addWidget(page)
        # compatibility aliases for callers/tests that address a category
        for category in FCT_CATEGORY_ORDER:
            self._pages.setdefault(category, self._pages.get(
                fct_template(category, FCT_STEP_CATEGORIES[category][0]),
                self._pages[TEMPLATE_OPERATION]))
        outer.addWidget(self.stack)

        # M201: every field of the step stays reachable in the right
        # editor, including the ones this panel does not expose as
        # widgets (ref / override / future params).  The JSON is
        # read-only and reflects the model after each edit.
        raw_group = QGroupBox("Step data (read-only, all fields)")
        self._raw_group = raw_group
        raw_group.setCheckable(True)
        raw_group.setChecked(False)
        raw_group.setToolTip(
            "Expand to inspect every serialized field of this step.\n"
            "Read-only; useful when debugging YAML parameters.")
        raw_lay = QVBoxLayout(raw_group)
        raw_lay.setContentsMargins(0, 0, 0, 0)
        self.edit_raw = QPlainTextEdit()
        self.edit_raw.setReadOnly(True)
        self.edit_raw.setMaximumHeight(150)
        self.edit_raw.setPlaceholderText(
            "Select a step to inspect its full JSON")
        self.edit_raw.setVisible(False)
        raw_lay.addWidget(self.edit_raw)
        raw_group.toggled.connect(self._on_raw_toggled)
        raw_group.setMaximumHeight(30)
        outer.addWidget(raw_group)

        self.edit_name.textChanged.connect(self._on_editor_edited)
        self.edit_category.currentTextChanged.connect(self._on_category_changed)
        self.edit_type.currentIndexChanged.connect(self._on_type_changed)
        self.edit_channel.currentTextChanged.connect(self._on_editor_edited)
        self.edit_resource.textChanged.connect(self._on_editor_edited)
        self.edit_stop_on_fail.toggled.connect(self._on_editor_edited)
        self.edit_not_tested.toggled.connect(self._on_editor_edited)
        root.addWidget(group)

    def _on_raw_toggled(self, checked: bool) -> None:
        self.edit_raw.setVisible(bool(checked))
        self._raw_group.setMaximumHeight(16777215 if checked else 30)
        self._sync_editor_height()

    def _sync_editor_height(self, *_args) -> None:
        """Size the stacked page to its current content.

        Called after a template switch, field-visibility change, raw
        panel toggle and resize.  Prevents Qt from shrinking the page
        below its layout height when the dialog is not maximized.
        """
        page = self.stack.currentWidget()
        if page is None:
            return
        if getattr(self, "_syncing_height", False):
            return
        self._syncing_height = True
        try:
            page.layout().activate()
            width = max(1, self.stack.width() or page.width())
            hfw = (page.heightForWidth(width)
                   if page.hasHeightForWidth() else 0)
            hint = max(page.sizeHint().height(),
                       page.minimumSizeHint().height(), hfw, 1)
            if self.stack.height() != hint:
                self.stack.setFixedHeight(hint)
            group = getattr(self, "_editor_group", None)
            if group is not None:
                group.layout().activate()
                # Keep the editor group from being squeezed by the run
                # variables / keyword groups underneath it.
                gwidth = max(1, group.width())
                ghfw = (group.heightForWidth(gwidth)
                        if group.hasHeightForWidth() else 0)
                need = max(group.layout().minimumSize().height(),
                           group.layout().sizeHint().height(),
                           group.sizeHint().height(), ghfw)
                if group.minimumHeight() != need:
                    group.setMinimumHeight(need)
            body = getattr(self, "_right_body", None)
            if body is not None:
                self._right_layout.activate()
                body_need = max(
                    self._right_layout.minimumSize().height(),
                    self._right_layout.sizeHint().height())
                if body.minimumHeight() != body_need:
                    body.setMinimumHeight(body_need)
            self.updateGeometry()
        finally:
            self._syncing_height = False

    # --------------------------------------------------- 8 templates
    def _build_template_page(self, template: str) -> QWidget:
        page = QWidget()
        layout = QVBoxLayout(page)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(8)
        if template == TEMPLATE_OPERATION:
            form = _compact_form()
            # The common Type combo is the one authoritative operation
            # selector.  Keeping a second Operation combo here let the
            # table show one op while params.op drove another; it is
            # gone (M201).
            self.edit_args = QLineEdit()
            self.edit_args.setPlaceholderText('e.g. {"rate_hz": 20000}')
            self.edit_args.setToolTip(
                "Optional extra arguments as a JSON object.\n"
                "Example: {\"rate_hz\": 20000}.\n"
                "Leave blank to use the operation defaults.")
            _fix_width(self.edit_args, 320)
            self.edit_delay_ms = QDoubleSpinBox()
            self.edit_delay_ms.setRange(0, 3_600_000)
            self.edit_delay_ms.setDecimals(0)
            self.edit_delay_ms.setSuffix(" ms")
            self.edit_delay_ms.setValue(1000)
            self.edit_delay_ms.setToolTip(
                "Wait duration before the next step, in milliseconds.\n"
                "Example: 1000 = 1 second.")
            _fix_width(self.edit_delay_ms, 170)
            self.edit_op_timeout = self._timeout_box("No timeout")
            self.edit_op_timeout.setToolTip(
                "Maximum time for this operation, in seconds.\n"
                "0 = no timeout.\nExample: 30 = stop/FAIL after 30 s.")
            form.addRow("Extra args (JSON)", self.edit_args)
            form.addRow("Wait duration", self.edit_delay_ms)
            form.addRow("Timeout (s)", self.edit_op_timeout)
            self._wire(self.edit_args,
                       self.edit_delay_ms, self.edit_op_timeout)
            layout.addLayout(form)
            self._op_form = form
        elif template == TEMPLATE_CONSOLE:
            self._build_phase_group(
                layout, "ser", wait=True, send=True, capture=True)
            self.edit_wait = self._phase_widgets["ser"]["wait_text"]
            self.edit_wait_enabled = self._phase_widgets["ser"]["wait_enabled"]
            self.edit_wait_timeout = self._phase_widgets["ser"]["wait_timeout"]
            self.edit_send = self._phase_widgets["ser"]["send_text"]
            self.edit_send_enabled = self._phase_widgets["ser"]["send_enabled"]
            self.edit_send_timeout = self._phase_widgets["ser"]["send_timeout"]
            self.edit_capture_enabled = \
                self._phase_widgets["ser"]["capture_enabled"]
            self.edit_capture_pass = \
                self._phase_widgets["ser"]["capture_pass"]
            self.edit_capture_fail = \
                self._phase_widgets["ser"]["capture_fail"]
            self.edit_capture_timeout = \
                self._phase_widgets["ser"]["capture_timeout"]
            self.edit_capture_regex = \
                self._phase_widgets["ser"]["capture_regex"]
            self.edit_case_sensitive = \
                self._phase_widgets["ser"]["case_sensitive"]
        elif template == TEMPLATE_CONSOLE_CLI:
            self.edit_command = QLineEdit()
            self.edit_command.setPlaceholderText(
                "e.g. python flash.py --port COM4")
            self.edit_command.setToolTip(
                "Command run in a Host PC terminal (CMD / PowerShell).\n"
                "Example: python flash.py --port COM4\n"
                "Use {{name}} to insert a run variable.")
            _fix_width(self.edit_command, 270)
            self._command_box = with_snippets(
                self.edit_command, PAGE_WINDOWS)
            self._command_box.setToolTip(
                "Command run on the Host PC terminal (CMD / PowerShell).\n"
                "Example: python flash.py --port COM4")
            row = _compact_form()
            row.addRow("Host PC command", self._command_box)
            self.edit_cwd = QLineEdit()
            self.edit_cwd.setPlaceholderText(r"e.g. C:\fw\imx93")
            self.edit_cwd.setToolTip(
                "Working folder on the Host PC for this command (optional).\n"
                "Example: C:\\fw\\imx93.  Leave blank for the default folder.")
            _fix_width(self.edit_cwd, 280)
            self.btn_cwd_browse = QPushButton("Browse...")
            self.btn_cwd_browse.setToolTip(
                "Choose the working folder on the Host PC.")
            self.btn_cwd_browse.clicked.connect(self._browse_cwd)
            cwd_row = QHBoxLayout()
            cwd_row.setContentsMargins(0, 0, 0, 0)
            cwd_row.addWidget(self.edit_cwd)
            cwd_row.addWidget(self.btn_cwd_browse)
            cwd_row.addStretch(1)
            row.addRow("Working folder", cwd_row)
            self.edit_cli_timeout = self._timeout_box("No timeout")
            self.edit_cli_timeout.setToolTip(
                "Idle timeout for the command, in seconds.\n"
                "0 = no timeout.\nExample: 60 = stop if no output for 60 s.")
            row.addRow("Idle timeout (s)", self.edit_cli_timeout)
            self.edit_cli_idle = QCheckBox(
                "Reset idle timer on new output")
            self.edit_cli_idle.setChecked(True)
            self.edit_cli_idle.setToolTip(
                "When on, the idle timer restarts whenever the command "
                "prints new output.\nExample: a long build stays alive "
                "while it keeps printing progress.")
            row.addRow("", self.edit_cli_idle)
            layout.addLayout(row)
            self._wire(self.edit_command, self.edit_cwd,
                       self.edit_cli_timeout, self.edit_cli_idle)
            self._build_phase_group(
                layout, "cli", wait=False, send=False, capture=True)
        elif template == TEMPLATE_MESSAGE:
            form = _compact_form()
            self.edit_message = QLineEdit()
            self.edit_message.setPlaceholderText(
                "e.g. Insert the SD card, then click OK")
            self.edit_message.setToolTip(
                "Text shown to the operator in the message dialog.\n"
                "Example: Insert the SD card, then click OK.")
            _fix_width(self.edit_message, 320)
            self.edit_msg_wait = QLineEdit()
            self.edit_msg_wait.setPlaceholderText(
                "e.g. login: (optional)")
            self.edit_msg_wait.setToolTip(
                "Console text to wait for before showing the dialog "
                "(optional).\nExample: login: or root@imx93frdm.")
            _fix_width(self.edit_msg_wait, 320)
            self.edit_msg_send = QLineEdit()
            self.edit_msg_send.setPlaceholderText(
                "e.g. y  (use \\n for Enter, \\r for CR)")
            self.edit_msg_send.setToolTip(
                "Text written back to the console when the operator "
                "confirms.\nExample: y, \\n (newline / Enter) or \\r "
                "(carriage return).\nThe default \\n sends Enter.")
            _fix_width(self.edit_msg_send, 320)
            form.addRow("Operator message", self.edit_message)
            form.addRow("Wait for console text", self.edit_msg_wait)
            form.addRow("Console reply", self.edit_msg_send)
            self._wire(self.edit_message, self.edit_msg_wait,
                       self.edit_msg_send)
            layout.addLayout(form)
            self._message_form = form
        elif template == TEMPLATE_TRANSFER:
            form = _compact_form()
            self.edit_local = QLineEdit()
            self.edit_remote = QLineEdit()
            _fix_width(self.edit_local, 320)
            _fix_width(self.edit_remote, 320)
            # Serial-push asset bundles are authored outside Node 06
            # (Node 03 / YAML).  The editor shows them read-only instead
            # of pretending a single Local/Remote pair describes them.
            self.edit_transfer_bundle = QLabel()
            self.edit_transfer_bundle.setWordWrap(True)
            self.edit_transfer_bundle.setTextInteractionFlags(
                Qt.TextInteractionFlag.TextSelectableByMouse)
            self.edit_transfer_bundle.setStyleSheet(
                f"color: {StyleSpec.TEXT_DIM};")
            _fix_width(self.edit_transfer_bundle, 320)
            self.edit_transfer_bundle.setToolTip(
                "Serial-push bundle configured in YAML / Node 03.\n"
                "Shown read-only because it can contain several files.")
            # Transfer is a fire-and-forget file copy: no timeout field.
            self._lbl_transfer_bundle = QLabel("Asset bundle")
            self._lbl_local = QLabel("Local path")
            self._lbl_remote = QLabel("DUT path")
            form.addRow(self._lbl_transfer_bundle,
                        self.edit_transfer_bundle)
            form.addRow(self._lbl_local, self.edit_local)
            form.addRow(self._lbl_remote, self.edit_remote)
            self._wire(self.edit_local, self.edit_remote)
            layout.addLayout(form)
            self._transfer_form = form
        elif template == TEMPLATE_EXTERNAL_GUI:
            form = _compact_form()
            self.edit_tool = QLineEdit()
            self.edit_tool.setPlaceholderText(
                r"e.g. C:\Tools\flash_gui.exe")
            self.edit_tool.setToolTip(
                "Optional external tool / GUI executable launched before "
                "the prompt.\nExample: C:\\Tools\\flash_gui.exe\n"
                "Leave blank for manual flashing or the Equipment tool path.")
            _fix_width(self.edit_tool, 270)
            self.btn_tool_browse = QPushButton("Browse...")
            self.btn_tool_browse.setToolTip(
                "Choose the external tool / GUI executable.")
            self.btn_tool_browse.clicked.connect(self._browse_tool)
            tool_row = QHBoxLayout()
            tool_row.setContentsMargins(0, 0, 0, 0)
            tool_row.addWidget(self.edit_tool)
            tool_row.addWidget(self.btn_tool_browse)
            tool_row.addStretch(1)
            self.edit_prompt = QLineEdit()
            self.edit_prompt.setPlaceholderText(
                "e.g. Click Go when flashing is finished")
            self.edit_prompt.setToolTip(
                "Message shown in the operator dialog.\n"
                "Example: Click Go when flashing is finished.")
            _fix_width(self.edit_prompt, 320)
            self.edit_slot = QComboBox()
            self.edit_slot.setInsertPolicy(QComboBox.NoInsert)
            self.edit_slot.addItems(["fat", "oobe"])
            self.edit_slot.setToolTip(
                "Firmware slot to flash.\n"
                "fat = main application firmware; oobe = out-of-box setup.\n"
                "Example: fat")
            _fix_width(self.edit_slot, 140)
            form.addRow("Flash slot", self.edit_slot)
            form.addRow("Tool path (opt.)", tool_row)
            form.addRow("Operator prompt", self.edit_prompt)
            self._wire(self.edit_tool, self.edit_prompt, self.edit_slot)
            layout.addLayout(form)
            self._external_form = form
        elif template == TEMPLATE_WIFI:
            form = _compact_form()
            self.edit_rf_wifi = self._json_box(
                'e.g. {"mode": "rssi_only"}',
                "Wi-Fi RF settings as JSON (fct_rf).\n"
                "Example: {\"mode\": \"rssi_only\", \"expected_ssid\": \"MyAP\"}")
            self._lbl_rf_wifi = QLabel("Wi-Fi settings (JSON)")
            self.edit_wifi_timeout = self._timeout_box("No timeout")
            self.edit_wifi_timeout.setToolTip(
                "Maximum time for this Wi-Fi step, in seconds.\n"
                "0 = no timeout.\nExample: 60")
            form.addRow(self._lbl_rf_wifi, self.edit_rf_wifi)
            form.addRow("Timeout (s)", self.edit_wifi_timeout)
            self._wire(self.edit_rf_wifi, self.edit_wifi_timeout)
            layout.addLayout(form)
            self._build_phase_group(
                layout, "wifi", wait=False, send=False, capture=True)
        elif template == TEMPLATE_BLUETOOTH:
            form = _compact_form()
            self.edit_rf_bluetooth = self._json_box(
                'e.g. {"mode": "rssi_only"}',
                "Bluetooth RF settings as JSON (fct_rf).\n"
                "Example: {\"mode\": \"rssi_only\", \"expected_name\": \"FRDM\"}")
            self._lbl_rf_bluetooth = QLabel("Bluetooth settings (JSON)")
            self.edit_bt_timeout = self._timeout_box("No timeout")
            self.edit_bt_timeout.setToolTip(
                "Maximum time for this Bluetooth step, in seconds.\n"
                "0 = no timeout.\nExample: 30")
            form.addRow(self._lbl_rf_bluetooth,
                        self.edit_rf_bluetooth)
            form.addRow("Timeout (s)", self.edit_bt_timeout)
            self._wire(self.edit_rf_bluetooth, self.edit_bt_timeout)
            layout.addLayout(form)
            self._build_phase_group(
                layout, "bt", wait=False, send=False, capture=True)
        else:
            layout.addWidget(QLabel(template))
        layout.addStretch(1)
        return page

    @staticmethod
    def _json_box(placeholder: str, tooltip: str) -> QPlainTextEdit:
        """Multi-line JSON editor: long settings stay fully readable."""
        box = QPlainTextEdit()
        box.setPlaceholderText(placeholder)
        box.setToolTip(tooltip)
        box.setFixedHeight(96)
        box.setTabChangesFocus(True)
        _fix_width(box, 320)
        return box

    @staticmethod
    def _timeout_box(empty_text: str = "No timeout") -> QDoubleSpinBox:
        box = QDoubleSpinBox()
        box.setRange(0.0, 86400.0)
        box.setDecimals(1)
        box.setSingleStep(1.0)
        box.setSpecialValueText(empty_text)
        box.setValue(30.0)
        _fix_width(box, 190)
        return box

    def _build_phase_group(self, layout, prefix: str, *,
                           wait: bool, send: bool,
                           capture: bool) -> None:
        widgets: dict = {}
        if wait:
            group = QGroupBox("Wait for output")
            group.setToolTip(
                "Wait until the console prints the given text before "
                "continuing to the next stage.")
            form = _compact_form(group)
            enabled = QCheckBox("Enable wait stage")
            enabled.setToolTip(
                "Turn the wait stage on/off.\n"
                "Example: enable to wait for the login prompt.")
            text = QLineEdit()
            text.setPlaceholderText("e.g. imx93frdm login:")
            text.setToolTip(
                "Console text to wait for before continuing.\n"
                "Examples: imx93frdm login: (login prompt); "
                "root@imx93frdm (shell prompt).\n"
                "Literal text by default.")
            _fix_width(text, 320)
            timeout = self._timeout_box("0 = wait forever")
            timeout.setToolTip(
                "Seconds to wait for the pattern.\n"
                "0 = wait forever.\nExample: 60")
            form.addRow("", enabled)
            form.addRow("Wait for text", text)
            form.addRow("Wait timeout (s)", timeout)
            self._wire(enabled, text, timeout)
            layout.addWidget(group)
            widgets.update(wait_enabled=enabled, wait_text=text,
                           wait_timeout=timeout)
        if send:
            group = QGroupBox("Send text")
            group.setToolTip(
                "Write text to the console before the capture stage.")
            form = _compact_form(group)
            enabled = QCheckBox("Enable send stage")
            enabled.setToolTip(
                "Turn the send stage on/off.\n"
                "Example: enable to type 'root' at the login prompt.")
            text = QLineEdit()
            text.setPlaceholderText("e.g. root")
            text.setToolTip(
                "Text sent to the console.\n"
                "Examples: root, uname -r.\n"
                "Use \\r for Enter (carriage return), \\n for newline.\n"
                "Use {{name}} to insert a run variable.")
            _fix_width(text, 320)
            timeout = self._timeout_box("0 = no send timeout")
            timeout.setToolTip(
                "Maximum time for the send operation, in seconds.\n"
                "0 = no send timeout.\nExample: 4")
            form.addRow("", enabled)
            form.addRow("Text to send", text)
            form.addRow("Send timeout (s)", timeout)
            self._wire(enabled, text, timeout)
            layout.addWidget(group)
            widgets.update(send_enabled=enabled, send_text=text,
                           send_timeout=timeout)
        if capture:
            group = QGroupBox("Capture and judge")
            group.setToolTip(
                "Capture console output and decide PASS / FAIL from the "
                "pass and fail keywords.")
            form = _compact_form(group)
            enabled = QCheckBox("Enable capture and judge")
            enabled.setToolTip(
                "Turn capture + keyword judging on/off.\n"
                "Example: enable to pass when output contains "
                "'root@imx93frdm'.")
            pass_box = QPlainTextEdit()
            pass_box.setPlaceholderText("e.g. root@imx93frdm\nLinux")
            pass_box.setToolTip(
                "One pass keyword per line.  The captured output PASSES "
                "when it contains one of them.\n"
                "Example:\nroot@imx93frdm\nLinux")
            pass_box.setFixedHeight(64)
            _fix_width(pass_box, 320)
            fail_box = QPlainTextEdit()
            fail_box.setPlaceholderText("e.g. ERROR\nlogin incorrect")
            fail_box.setToolTip(
                "One fail keyword per line.  The captured output FAILS "
                "when it contains one of them.\n"
                "Example:\nERROR\nlogin incorrect")
            fail_box.setFixedHeight(64)
            _fix_width(fail_box, 320)
            timeout = self._timeout_box("0 = wait forever")
            timeout.setToolTip(
                "Seconds to capture output before judging.\n"
                "0 = wait forever.\nExample: 30")
            regex = QCheckBox("Treat keywords as regex")
            regex.setToolTip(
                "Off: keywords are literal text (e.g. root@imx93frdm).\n"
                "On: keywords are regular expressions "
                "(e.g. root@\\w+).")
            case = QCheckBox("Case-sensitive match")
            case.setChecked(True)
            case.setToolTip(
                "On: 'ERROR' does not match 'error'.\n"
                "Off: keywords ignore upper/lower case.")
            form.addRow("", enabled)
            form.addRow("Pass keywords", pass_box)
            form.addRow("Fail keywords", fail_box)
            form.addRow("Capture timeout (s)", timeout)
            form.addRow("", regex)
            form.addRow("", case)
            self._wire(enabled, pass_box, fail_box, timeout, regex, case)
            layout.addWidget(group)
            widgets.update(capture_enabled=enabled,
                           capture_pass=pass_box,
                           capture_fail=fail_box,
                           capture_timeout=timeout,
                           capture_regex=regex,
                           case_sensitive=case)
        self._phase_widgets[prefix] = widgets

    def _apply_param_hints(self, step: FctStep) -> None:
        """Per-subtype labels, grey examples and hover explanations."""
        template = step.template()
        if template == TEMPLATE_TRANSFER:
            pull = step.type in ("sftp_get", "serial_pull")
            if pull:
                self._lbl_local.setText("Local dest. path")
                self.edit_local.setPlaceholderText(
                    "e.g. {{dut_report}}/fat.log")
                self.edit_local.setToolTip(
                    "Destination path on the Host PC.\n"
                    "Example: {{dut_report}}/fat.log or reports/fat.log\n"
                    "Run variables such as {{dut_report}} are expanded.")
                self._lbl_remote.setText("DUT source path")
                self.edit_remote.setPlaceholderText("e.g. /root/fat.log")
                self.edit_remote.setToolTip(
                    "Source file path on the DUT.\n"
                    "Example: /root/fat.log")
            else:
                self._lbl_local.setText("Local source path")
                self.edit_local.setPlaceholderText(
                    "e.g. assets/test_assets.tar.gz")
                self.edit_local.setToolTip(
                    "Source file path on the Host PC.\n"
                    "Example: assets/test_assets.tar.gz\n"
                    "Relative paths are resolved from the project folder.")
                self._lbl_remote.setText("DUT dest. path")
                self.edit_remote.setPlaceholderText(
                    "e.g. /root/test_assets.tar.gz")
                self.edit_remote.setToolTip(
                    "Destination file path on the DUT.\n"
                    "Example: /root/test_assets.tar.gz")
            channel_tip = (
                "Channel used for this transfer: ssh1 for SFTP rows; "
                "ser1 for serial push/pull rows.\nExample: ssh1")
            self.edit_channel.setToolTip(channel_tip)
            self.edit_channel.lineEdit().setToolTip(channel_tip)
        elif template == TEMPLATE_EXTERNAL_GUI:
            if step.type == "flash":
                self.edit_tool.setPlaceholderText(
                    r"e.g. C:\Tools\flash_gui.exe")
                self.edit_tool.setToolTip(
                    "Optional external flashing tool / GUI path.\n"
                    "Example: C:\\Tools\\flash_gui.exe\n"
                    "Leave blank for manual flashing or the Equipment "
                    "tool path.")
                self.edit_prompt.setPlaceholderText(
                    "e.g. Click Go when flashing is finished")
                self.edit_prompt.setToolTip(
                    "Operator message shown in the Go / Stop dialog.\n"
                    "Example: Click Go when flashing is finished.")
                self.edit_slot.setToolTip(
                    "Firmware slot to flash.\n"
                    "fat = main application firmware; oobe = out-of-box setup.\n"
                    "Example: fat")
            else:
                self.edit_tool.setPlaceholderText(
                    r"e.g. C:\Tools\factory_test.exe")
                self.edit_tool.setToolTip(
                    "External test GUI / executable launched before the "
                    "operator prompt.\n"
                    "Example: C:\\Tools\\factory_test.exe")
                self.edit_prompt.setPlaceholderText(
                    "e.g. Did the LED turn green?")
                self.edit_prompt.setToolTip(
                    "Operator question shown in the Yes / No dialog.\n"
                    "Example: Did the LED turn green?")
        elif template == TEMPLATE_WIFI:
            if step.type == "iperf":
                self._lbl_rf_wifi.setText("iPerf settings (JSON)")
                self.edit_rf_wifi.setPlaceholderText(
                    'e.g. {"server_ip": "192.168.1.10", "min_mbps": 10}')
                self.edit_rf_wifi.setToolTip(
                    "iPerf throughput settings as JSON (fct_wifi_iperf).\n"
                    "Keys: tool (iperf3 / iperf), server_ip (blank = auto "
                    "Host LAN IP), min_mbps (pass threshold), duration (s).\n"
                    "Example: {\"tool\": \"iperf3\", \"server_ip\": "
                    "\"192.168.1.10\", \"min_mbps\": 10, \"duration\": 10}")
            else:
                self._lbl_rf_wifi.setText("Wi-Fi settings (JSON)")
                if step.type == "ping":
                    self.edit_rf_wifi.setPlaceholderText(
                        'e.g. {"mode": "full_stack", "expected_ssid": "MyAP"}')
                    self.edit_rf_wifi.setToolTip(
                        "Wi-Fi ping settings as JSON (fct_rf).\n"
                        "Example: {\"mode\": \"full_stack\", "
                        "\"expected_ssid\": \"MyAP\", \"ping_count\": 20}\n"
                        "mode = full_stack checks Host->AP, DUT->AP, "
                        "DUT->Host.")
                else:
                    self.edit_rf_wifi.setPlaceholderText(
                        'e.g. {"mode": "rssi_only"}')
                    self.edit_rf_wifi.setToolTip(
                        "Wi-Fi scan / RSSI settings as JSON (fct_rf).\n"
                        "Example: {\"mode\": \"rssi_only\", "
                        "\"expected_ssid\": \"MyAP\", \"rssi_min\": -70}\n"
                        "Leave blank to use the defaults.")
        elif template == TEMPLATE_BLUETOOTH:
            self._lbl_rf_bluetooth.setText("Bluetooth settings (JSON)")
            if step.type == "pair":
                self.edit_rf_bluetooth.setPlaceholderText(
                    'e.g. {"mode": "pair_connect"}')
                self.edit_rf_bluetooth.setToolTip(
                    "Bluetooth pairing settings as JSON (fct_rf).\n"
                    "Example: {\"mode\": \"pair_connect\", "
                    "\"expected_name\": \"FRDM\"}\n"
                    "Pairs and verifies the connection.")
            elif step.type == "tone":
                self.edit_rf_bluetooth.setPlaceholderText(
                    'e.g. {"mode": "a2dp_sink"}')
                self.edit_rf_bluetooth.setToolTip(
                    "Bluetooth tone / A2DP settings as JSON (fct_rf).\n"
                    "Example: {\"mode\": \"a2dp_sink\", "
                    "\"wav\": \"resources/tones/tone_1khz_6s.wav\"}\n"
                    "wav / test_tone selects the audio file to play.")
            else:
                self.edit_rf_bluetooth.setPlaceholderText(
                    'e.g. {"mode": "rssi_only"}')
                self.edit_rf_bluetooth.setToolTip(
                    "Bluetooth RSSI settings as JSON (fct_rf).\n"
                    "Example: {\"mode\": \"rssi_only\", "
                    "\"expected_name\": \"FRDM\", \"rssi_min\": -70}\n"
                    "Discovers the DUT and checks RSSI when available.")

    def _build_run_variables(self, root) -> None:
        """M200: read-only static run variables (Equipment / YAML)."""
        group = QGroupBox("Run variables (read-only)")
        lay = QVBoxLayout(group)
        hint = QLabel(
            "Copy a variable into a command as {{name}}.  Values come "
            "from the Equipment / YAML snapshot; they are not stored in "
            "this sequence.")
        hint.setWordWrap(True)
        lay.addWidget(hint)

        self.run_vars_table = QTableWidget(0, 3)
        self.run_vars_table.setHorizontalHeaderLabels(
            ["Variable", "Value", "Source"])
        self.run_vars_table.setEditTriggers(
            QAbstractItemView.EditTrigger.NoEditTriggers)
        self.run_vars_table.setSelectionBehavior(
            QAbstractItemView.SelectionBehavior.SelectRows)
        self.run_vars_table.setSelectionMode(
            QAbstractItemView.SelectionMode.SingleSelection)
        header = self.run_vars_table.horizontalHeader()
        header.setStretchLastSection(True)
        self.run_vars_table.setColumnWidth(0, 110)
        self.run_vars_table.setColumnWidth(1, 120)
        self.run_vars_table.setHorizontalScrollBarPolicy(
            Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        self.run_vars_table.setTextElideMode(Qt.TextElideMode.ElideRight)
        self.run_vars_table.setMaximumHeight(170)
        lay.addWidget(self.run_vars_table)

        row = QHBoxLayout()
        self.btn_copy_run_var = QPushButton("Copy {{variable}}")
        self.btn_copy_run_var.clicked.connect(self._copy_run_variable)
        self.btn_insert_run_var = QPushButton("Insert into command")
        self.btn_insert_run_var.clicked.connect(self._insert_run_variable)
        row.addWidget(self.btn_copy_run_var)
        row.addWidget(self.btn_insert_run_var)
        row.addStretch(1)
        lay.addLayout(row)
        root.addWidget(group)
        self.run_vars_group = group

    def set_station_equipment(self, equipment) -> None:
        """Refresh the static variables from an Equipment / station dict."""
        self._station_equipment = dict(equipment or {}) \
            if isinstance(equipment, dict) else {}
        self._rebuild_run_variables()

    def _rebuild_run_variables(self) -> None:
        """Merge Station Resource values and live Console serial ports."""
        self._run_vars = build_static_variables(
            equipment=self._station_equipment,
            console=self._console_ssh,
            serial_ports=self._serial_ports)
        self._fill_run_variables()

    def set_run_variables(self, values: dict) -> None:
        """Bind a prepared variable table (tests / external owners)."""
        self._run_vars = {str(k): str(v or "")
                          for k, v in (values or {}).items()}
        self._fill_run_variables()

    def run_variable_values(self) -> dict:
        return dict(self._run_vars)

    def _fill_run_variables(self) -> None:
        if not hasattr(self, "run_vars_table"):
            return
        self.run_vars_table.setRowCount(0)
        for name, value, source, secret in variable_rows(self._run_vars):
            row = self.run_vars_table.rowCount()
            self.run_vars_table.insertRow(row)
            name_item = QTableWidgetItem(name)
            name_item.setData(Qt.ItemDataRole.UserRole, name)
            self.run_vars_table.setItem(row, 0, name_item)
            shown = ("••••••" if secret and value else value) or \
                "<not configured>"
            value_item = QTableWidgetItem(shown)
            if secret and value:
                value_item.setToolTip("value is masked")
            self.run_vars_table.setItem(row, 1, value_item)
            source_item = QTableWidgetItem(source)
            source_item.setToolTip(source)
            self.run_vars_table.setItem(row, 2, source_item)

    def _selected_run_variable(self) -> str:
        row = self.run_vars_table.currentRow()
        if row < 0:
            return ""
        item = self.run_vars_table.item(row, 0)
        return str(item.data(Qt.ItemDataRole.UserRole) or "") \
            if item is not None else ""

    def _copy_run_variable(self) -> None:
        name = self._selected_run_variable()
        if not name:
            return
        QApplication.clipboard().setText("{{" + name + "}}")

    def _insert_run_variable(self) -> None:
        name = self._selected_run_variable()
        if not name:
            return
        token = "{{" + name + "}}"
        target = None
        category = (self.edit_category.currentText()
                    if hasattr(self, "edit_category") else "")
        sub_type = (self.edit_type.currentText()
                    if hasattr(self, "edit_type") else "").strip().lower()
        if category == CATEGORY_CONSOLE:
            target = self.edit_command if sub_type == "cli" else self.edit_send
        elif category == CATEGORY_TRANSFER:
            target = self.edit_local
        elif category == CATEGORY_EXTERNAL_GUI:
            target = self.edit_prompt
        if target is None:
            self._copy_run_variable()
            return
        target.insert(token)
        target.setFocus()

    def _wire(self, *widgets) -> None:
        for widget in widgets:
            if isinstance(widget, (QLineEdit, QPlainTextEdit)):
                widget.textChanged.connect(self._on_editor_edited)
            elif isinstance(widget, QComboBox):
                widget.currentTextChanged.connect(self._on_editor_edited)
            elif isinstance(widget, QCheckBox):
                widget.toggled.connect(self._on_editor_edited)
            elif isinstance(widget, (QSpinBox, QDoubleSpinBox)):
                widget.valueChanged.connect(self._on_editor_edited)

    def _build_keywords(self, root) -> None:
        group = QGroupBox("Keyword tables (sequence-level)")
        group.setCheckable(True)
        # M158f: sequence-level keywords are not per-row detail - they
        # start collapsed so the selected-step editor keeps the height.
        group.setChecked(False)
        self.keyword_group = group
        lay = QVBoxLayout(group)
        lay.addWidget(QLabel("Positive keywords (one per line)"))
        self.edit_keyword_pass = QPlainTextEdit()
        lay.addWidget(self.edit_keyword_pass)
        lay.addWidget(QLabel("Negative keywords (one per line)"))
        self.edit_keyword_fail = QPlainTextEdit()
        lay.addWidget(self.edit_keyword_fail)
        self.edit_keyword_pass.textChanged.connect(self._on_keywords_edited)
        self.edit_keyword_fail.textChanged.connect(self._on_keywords_edited)
        root.addWidget(group)

    # ----------------------------------------------------------- access
    def set_sequence(self, sequence: FctSequence) -> None:
        """Load a sequence (deep copy), seed the table and the editor."""
        self._sequence = copy.deepcopy(sequence)
        self._selected_index = -1
        self._render()
        if self._sequence.steps:
            # M201: the first row is selected on entry so the detail
            # editor is never an empty pane beside a populated table.
            # Select the whole row (not just a current cell): the theme
            # paints a bare current cell white-on-white.
            self._selected_index = 0
            self.table.selectRow(0)
            self._loading = True
            try:
                self._refresh_editor()
            finally:
                self._loading = False

    def sequence(self) -> FctSequence:
        """The edited sequence (a deep copy)."""
        return copy.deepcopy(self._sequence)

    def insert_power_steps(self, head: list, tail: list) -> None:
        """M179: re-apply the node-04 power steps on every entry.

        Every existing ``power_source == "node04"`` step is dropped from
        anywhere in the list first, then the head goes before the spine
        and the tail after it - re-entering node 06 never duplicates a
        row and a source change always wins.
        """
        head = list(head or [])
        tail = list(tail or [])
        current = list(self._sequence.steps or [])
        kept = [step for step in current
                if str((step.params or {}).get("power_source") or "")
                != "node04"]
        if not current or not kept:
            # Empty sequence (or only node-04 rows left): seed both ends.
            new_steps = [*head, *tail]
        else:
            # Authored Power On / Power Off rows win at their end - do
            # not stack a second Station-Resource pair around them.
            authored = {(step.category, step.type) for step in kept}
            add_head = [] if (CATEGORY_OPERATION, "power_on") in authored \
                else head
            add_tail = [] if (CATEGORY_OPERATION, "power_off") in authored \
                else tail
            new_steps = [*add_head, *kept, *add_tail]
        if new_steps == current:
            return
        self._sequence.steps = new_steps
        self._render()

    # --------------------------------------------------- console capture
    def set_capture_buffer(self, buffer) -> None:
        """Bind the application CaptureBuffer (main window owns it)."""
        self._capture_buffer = buffer
        if buffer is not None:
            buffer.subscribe(self._refresh_import_button)
        self._refresh_import_button()

    def set_dut_type(self, dut_type: str) -> None:
        """One-line authoring hint for the DUT kind (never a block)."""
        self._dut_type = str(dut_type or "linux")
        if self._dut_type == "bare_metal":
            self.lbl_recommend.setText(
                "Recommended: Annotate (listen only)")
        else:
            self.lbl_recommend.setText(
                "Recommended: Record (auto-split on TX)")

    def set_deploy_config(self, enabled, files) -> None:
        """M215: show the yellow banner for a broken serial deploy.

        ``enabled`` mirrors ``console.serial_deploy``; ``files`` is the
        configured local/remote list.  A missing list means the derive
        will produce no Deploy row - say so instead of staying silent.
        """
        self._deploy_enabled = bool(enabled)
        self._deploy_files = [dict(f) for f in (files or [])
                              if isinstance(f, dict)]
        if not self._deploy_enabled:
            self.lbl_deploy_warn.hide()
            return
        if not self._deploy_files:
            self.lbl_deploy_warn.setText(
                "Serial deploy is ON but the file list is empty - no "
                "Deploy row will be generated.  Add the files under "
                "Console > Serial deploy.")
            self.lbl_deploy_warn.show()
            return
        missing = [f for f in self._deploy_files
                   if not str(f.get("local") or "").strip()
                   or not str(f.get("remote") or "").strip()]
        if missing:
            self.lbl_deploy_warn.setText(
                f"Serial deploy has {len(missing)} file entr"
                f"{'y' if len(missing) == 1 else 'ies'} without a Local "
                "or Remote path - the Deploy row cannot run until fixed.")
            self.lbl_deploy_warn.show()
            return
        self.lbl_deploy_warn.hide()

    def set_console_channels(self, channels) -> None:
        """Bind the Console panel's channel keys to the Channel combo.

        ``channels`` is the provider payload (``[{"key": "ser1", ...}]``)
        or a plain list of keys.  An empty / unavailable provider leaves
        the combo editable so a standalone panel still works, but the
        operator no longer has to remember a magic channel name.
        """
        keys: list[str] = []
        serial_ports: dict[str, str] = {}
        ssh_config: dict = {}
        for entry in list(channels or []):
            key = (str(entry.get("key") or "")
                   if isinstance(entry, dict) else str(entry or ""))
            key = key.strip()
            if not key:
                continue
            if key not in keys:
                keys.append(key)
            if isinstance(entry, dict):
                port = str(entry.get("port")
                           or entry.get("runtime_port") or "").strip()
                if port:
                    serial_ports[key] = port
                kind = str(entry.get("kind") or "").lower()
                host = str(entry.get("host") or "").strip()
                user = str(entry.get("username") or "").strip()
                if (kind == "ssh" or key.startswith("ssh")) \
                        and not ssh_config:
                    if host:
                        ssh_config["ssh_host"] = host
                    if user:
                        ssh_config["ssh_username"] = user
        self._console_channels = [{"key": key} for key in keys]
        self._serial_ports = serial_ports
        self._console_ssh = ssh_config
        self._rebuild_run_variables()
        if not hasattr(self, "edit_channel"):
            return
        current = self.edit_channel.currentText().strip()
        self.edit_channel.blockSignals(True)
        self.edit_channel.clear()
        self.edit_channel.addItems(keys)
        if current and current not in keys:
            self.edit_channel.addItem(current)
        self.edit_channel.setCurrentText(current)
        self.edit_channel.blockSignals(False)

    def _channel_text(self) -> str:
        """The current Channel combo text (editable, so free text is OK)."""
        return self.edit_channel.currentText().strip()

    def _set_channel_text(self, value: str) -> None:
        """Show a step's channel even when it is not in the current list."""
        value = str(value or "").strip()
        if value and self.edit_channel.findText(value) < 0:
            self.edit_channel.addItem(value)
        self.edit_channel.setCurrentText(value)

    def _browse_cwd(self) -> None:
        path = QFileDialog.getExistingDirectory(
            self, "Select Host PC working directory",
            self.edit_cwd.text().strip() or "")
        if path:
            self.edit_cwd.setText(path)

    def _browse_tool(self) -> None:
        path, _filter = QFileDialog.getOpenFileName(
            self, "Select external tool / GUI executable",
            self.edit_tool.text().strip() or "")
        if path:
            self.edit_tool.setText(path)


    def _refresh_import_button(self) -> None:
        buffer = self._capture_buffer
        pending = len(buffer.batches()) if buffer is not None else 0
        self.btn_import.setEnabled(buffer is not None and pending > 0)
        self.btn_import.setText(
            "Import from Console capture"
            + (f" ({pending})" if pending else ""))

    def _import_capture_dialog(self) -> None:
        """Preview capture batches and choose which ones to import."""
        if self._capture_buffer is None:
            return
        batches = self._capture_buffer.batches()
        if not batches:
            return
        dlg = QDialog(self)
        dlg.setWindowTitle("Import from Console capture")
        dlg.setMinimumWidth(720)
        layout = QVBoxLayout(dlg)
        info = QLabel(
            "Each Generate on a Console tab is one batch. Tick the batches "
            "to import; unticked batches stay in the buffer.")
        info.setWordWrap(True)
        layout.addWidget(info)

        table = QTableWidget(len(batches), 5)
        table.setHorizontalHeaderLabels(
            ["Import", "Batch", "Steps", "Selection", "Preview"])
        table.setSelectionBehavior(QAbstractItemView.SelectRows)
        table.setEditTriggers(QAbstractItemView.NoEditTriggers)
        table.horizontalHeader().setSectionResizeMode(
            4, QHeaderView.Stretch)
        for row, batch in enumerate(batches):
            check = QTableWidgetItem()
            check.setFlags(Qt.ItemIsUserCheckable | Qt.ItemIsEnabled)
            check.setCheckState(Qt.Checked)
            table.setItem(row, 0, check)
            table.setItem(row, 1, QTableWidgetItem(batch.label))
            table.setItem(row, 2, QTableWidgetItem(str(len(batch.steps)))
                          )
            marks = {
                str(getattr(annotation, "selection", "full"))
                for group in batch.annotations for annotation in group
            }
            selection = ", ".join(sorted(marks)) or "full"
            table.setItem(row, 3, QTableWidgetItem(selection))
            preview = "; ".join(
                f"{step.name}: {step.command or step.expect_pass or ''}"
                for step in batch.steps[:3])
            if len(batch.steps) > 3:
                preview += f"; ... (+{len(batch.steps) - 3})"
            table.setItem(row, 4, QTableWidgetItem(preview))
        table.resizeColumnsToContents()
        layout.addWidget(table, 1)

        row = QHBoxLayout()
        row.addWidget(QLabel("Position"))
        position = QComboBox()
        position.addItems(["Append to end", "Insert after selected step"])
        position.setToolTip(
            "Append is the default; insert places the imported steps "
            "immediately after the currently selected FCT row")
        row.addWidget(position)
        row.addStretch(1)
        layout.addLayout(row)

        buttons = QDialogButtonBox(
            QDialogButtonBox.Ok | QDialogButtonBox.Cancel)
        buttons.accepted.connect(dlg.accept)
        buttons.rejected.connect(dlg.reject)
        layout.addWidget(buttons)

        if dlg.exec() != QDialog.DialogCode.Accepted:
            return
        chosen = [
            batch.batch_id for row, batch in enumerate(batches)
            if table.item(row, 0).checkState() == Qt.Checked
        ]
        if not chosen:
            QMessageBox.information(
                self, "Import", "Select at least one capture batch.")
            return
        mode = "insert" if position.currentIndex() == 1 else "append"
        selected = self.table.currentRow() if mode == "insert" else None
        if mode == "insert" and selected < 0:
            QMessageBox.information(
                self, "Import",
                "Select an FCT row first, or choose Append to end.")
            return
        self._import_capture(chosen, mode, selected)

    def _import_capture(self, batch_ids=None, position="append",
                        selected_index=None) -> None:
        """Import selected capture batches into this sequence.

        ``batch_ids=None`` imports every pending batch (backward
        compatible path).  Only the imported batches leave the buffer.
        """
        if self._capture_buffer is None:
            return
        if batch_ids is None:
            captured = self._capture_buffer.steps()
            self._capture_buffer.clear()
        else:
            captured = self._capture_buffer.take_batches(batch_ids)
        if not captured:
            return
        sequence = self.sequence()
        names = {step.name for step in sequence.steps}
        for step in captured:
            if step.name in names:
                base, index = step.name, 2
                while f"{base} ({index})" in names:
                    index += 1
                step.name = f"{base} ({index})"
            names.add(step.name)
        if position == "insert" and selected_index is not None:
            at = max(0, min(int(selected_index) + 1,
                            len(sequence.steps)))
            sequence.steps[at:at] = list(captured)
            first = at
        else:
            sequence.steps.extend(captured)
            first = len(sequence.steps) - len(captured)
        self.set_sequence(sequence)
        self.content_changed.emit()
        self.table.setCurrentCell(first, 0)

    # ------------------------------------------------------------- gate
    def validate(self) -> tuple[bool, str]:
        errors = self._sequence.validate()
        # Static names are known even before Equipment supplies a value;
        # an unknown {{token}} must never reach the executor just
        # because the variable table happens to be empty.
        known_vars = set(KNOWN_STATIC_VARIABLES) | set(RUNTIME_VARIABLES)
        for index, step in enumerate(self._sequence.steps, start=1):
            p = dict(step.params or {})
            if step.not_tested:
                # A Not test row is intentionally incomplete: it is
                # published disabled and never reaches the executor, so
                # neither its payload nor its tokens can block the lock.
                continue
            refs = _step_variable_refs(step)
            for name in refs:
                if name not in known_vars:
                    errors.append(
                        f"row {index} ({step.name}): unknown run "
                        f"variable {{{{{name}}}}} — choose one from "
                        "the Run variables table")
            if step.category == CATEGORY_CONSOLE:
                if step.type in ("serial", "ssh"):
                    if not str(step.channel or "").strip():
                        errors.append(
                            f"row {index} ({step.name}): console channel "
                            "not selected — pick a configured channel")
                    wait_on = bool(p.get("wait_enabled"))
                    send_on = bool(p.get("send_enabled"))
                    capture_on = bool(p.get("capture_enabled"))
                    if not (wait_on or send_on or capture_on):
                        errors.append(
                            f"row {index} ({step.name}): enable at least "
                            "one of Wait / Send / Capture")
                    if wait_on and not str(
                            p.get("wait_pattern", "") or "").strip():
                        errors.append(
                            f"row {index} ({step.name}): Wait is enabled "
                            "but the pattern is empty")
                    if send_on and not str(p.get("send", "")):
                        errors.append(
                            f"row {index} ({step.name}): Send is enabled "
                            "but the text is empty")
                    if capture_on and not (step.expect_pass
                                           or step.expect_fail):
                        errors.append(
                            f"row {index} ({step.name}): Capture is "
                            "enabled but no Expect pass / fail keyword")
                elif step.type == "cli":
                    if not str(step.command or "").strip():
                        errors.append(
                            f"row {index} ({step.name}): enter the Host PC "
                            "terminal command")
                    if p.get("capture_enabled") and not (
                            step.expect_pass or step.expect_fail):
                        errors.append(
                            f"row {index} ({step.name}): Capture is "
                            "enabled but no Expect pass / fail keyword")
            if step.category == CATEGORY_MESSAGE:
                if not str(p.get("message", "") or "").strip():
                    errors.append(
                        f"row {index} ({step.name}): the operator message "
                        "is empty")
                if step.type.endswith("_console")                         and not str(step.channel or "").strip():
                    errors.append(
                        f"row {index} ({step.name}): console message needs "
                        "a channel")
            if step.category == CATEGORY_OPERATION                     and step.type == "delay":
                if int(p.get("fct_delay_ms", -1)) < 0:
                    errors.append(
                        f"row {index} ({step.name}): set the Delay ms")
            if step.category == CATEGORY_TRANSFER:
                bundle = p.get("fct_serial_push")
                if not (isinstance(bundle, dict) and bundle):
                    nested = p.get("fct_serial_transfer")
                    nested = nested if isinstance(nested, dict) else {}
                    if not str(p.get("local") or nested.get("local")
                               or "").strip() \
                            or not str(p.get("remote")
                                       or nested.get("remote") or "").strip():
                        errors.append(
                            f"row {index} ({step.name}): set both Local "
                            "and Remote paths")
            if step.category in (CATEGORY_WIFI, CATEGORY_BLUETOOTH):
                if p.get("capture_enabled") and not (
                        step.expect_pass or step.expect_fail):
                    errors.append(
                        f"row {index} ({step.name}): Capture is enabled "
                        "but no Expect pass / fail keyword")
        if errors:
            return False, " | ".join(errors)
        return True, ""

    # ----------------------------------------------------------- render
    def _update_spine(self) -> None:
        """Show the flow spine that matches the edited sequence.

        A flash step (ExternalGui.flash) keeps the FAT / OOBE legs; a
        flash-free project (this FRDM-IMX93 flow) drops them instead of
        advertising a firmware burn the operator will never run.
        """
        has_flash = any(
            step.category == CATEGORY_EXTERNAL_GUI and step.type == "flash"
            for step in self._sequence.steps)
        self.lbl_spine.setText(
            _SPINE_TEXT if has_flash else _SPINE_TEXT_NO_FLASH)

    def _render(self) -> None:
        self._loading = True
        try:
            self._update_spine()
            self._render_table()
            self._render_keywords()
            self._refresh_editor()
        finally:
            self._loading = False

    def _render_table(self) -> None:
        steps = self._sequence.steps
        # setRowCount() keeps the old cell widgets alive when the count
        # does not change; they pile up at (0,0) and paint a white box
        # over the first row's #.  Clear the contents first.
        self.table.clearContents()
        self.table.setRowCount(len(steps))
        for row_index, step in enumerate(steps):
            values = (str(row_index + 1), step.name, _type_label(step),
                      step.channel)
            for col, value in enumerate(values):
                item = QTableWidgetItem(value)
                item.setFlags(item.flags() & ~Qt.ItemFlag.ItemIsEditable)
                if col == 1:
                    item.setToolTip(step.name)
                if step.not_tested:
                    item.setForeground(QBrush(QColor("#8a8a8a")))
                self.table.setItem(row_index, col, item)
            self.table.setCellWidget(
                row_index, 4, self._flag_cell(
                    step.stop_on_fail, row_index, "stop_on_fail"))
            self.table.setCellWidget(
                row_index, 5, self._flag_cell(
                    step.not_tested, row_index, "not_tested"))
        # setRowCount() drops the selection; restore the editor's row so
        # a re-render never leaves the table without a highlighted row.
        if 0 <= self._selected_index < len(steps):
            self.table.selectRow(self._selected_index)

    def _flag_cell(self, checked: bool, row: int, field: str) -> QWidget:
        holder = QWidget()
        lay = QHBoxLayout(holder)
        lay.setContentsMargins(0, 0, 0, 0)
        lay.setAlignment(Qt.AlignmentFlag.AlignCenter)
        box = QCheckBox()
        box.setChecked(bool(checked))
        box.setToolTip(
            "Stop the whole run immediately on FAIL / ERROR"
            if field == "stop_on_fail"
            else "Publish this row disabled and skip it")
        box.toggled.connect(
            lambda state, r=row, f=field: self._set_row_flag(r, f, state))
        lay.addWidget(box)
        return holder

    def _set_row_flag(self, row: int, field: str, state: bool) -> None:
        if self._loading or not (0 <= row < len(self._sequence.steps)):
            return
        step = self._sequence.steps[row]
        if field == "stop_on_fail":
            step.stop_on_fail = bool(state)
        elif field == "not_tested":
            step.not_tested = bool(state)
        self.content_changed.emit()
        self._reload_row()

    def _render_keywords(self) -> None:
        self.edit_keyword_pass.setPlainText(
            "\n".join(self._sequence.keyword_pass))
        self.edit_keyword_fail.setPlainText(
            "\n".join(self._sequence.keyword_fail))

    def _current_type(self) -> str:
        data = self.edit_type.currentData()
        return str(data or self.edit_type.currentText() or "")

    def _set_type_combo(self, raw_type: str) -> None:
        index = self.edit_type.findData(str(raw_type))
        if index < 0:
            index = self.edit_type.findText(str(raw_type))
        if index >= 0:
            self.edit_type.setCurrentIndex(index)

    def _refresh_editor(self) -> None:
        step = self._selected_step()
        if step is None:
            self.edit_name.clear()
            self.edit_category.setCurrentText(FCT_CATEGORY_ORDER[0])
            self.edit_type.clear()
            self.edit_raw.clear()
            return
        self._loading = True
        try:
            self.edit_name.setText(step.name)
            self.edit_resource.setText(step.resource)
            self.edit_category.setCurrentText(step.category)
            self._repopulate_types(step.category)
            self._set_type_combo(step.type)
            self.stack.setCurrentWidget(
                self._pages.get(step.template(),
                                self._pages[TEMPLATE_OPERATION]))
            self.edit_stop_on_fail.setChecked(bool(step.stop_on_fail))
            self.edit_not_tested.setChecked(bool(step.not_tested))
            self._load_template_fields(step)
            self._update_common_visibility(step)
            self._refresh_raw(step)
        finally:
            self._loading = False
        self._sync_editor_height()

    def _refresh_raw(self, step: FctStep) -> None:
        self.edit_raw.setPlainText(json.dumps(
            step.to_dict(), indent=2, ensure_ascii=False))

    def _repopulate_types(self, category: str,
                          selected: str | None = None) -> None:
        types = list(FCT_STEP_CATEGORIES.get(category, ()))
        current = selected if selected is not None else self._current_type()
        self.edit_type.blockSignals(True)
        self.edit_type.clear()
        for sub_type in types:
            self.edit_type.addItem(fct_type_label(category, sub_type),
                                   sub_type)
        self._set_type_combo(current)
        self.edit_type.blockSignals(False)

    def _update_common_visibility(self, step: FctStep | None = None) -> None:
        step = step or self._selected_step()
        if step is None:
            return
        category = step.category
        message_console = (category == CATEGORY_MESSAGE
                           and step.type.endswith("_console"))
        channel_needed = (
            (category == CATEGORY_CONSOLE and step.type in ("serial", "ssh"))
            or message_console
            # every Transfer row binds a console (serial_*) or SSH
            # (sftp_*) channel; the executor needs the key.
            or category == CATEGORY_TRANSFER)
        imported_firmware = bool((step.params or {}).get("firmware_item_id"))
        # A Node 03 firmware row is type-locked: its category / type
        # and tool fields are defined by the imported item.
        self.edit_name.setEnabled(not imported_firmware)
        self.edit_category.setEnabled(not imported_firmware)
        self.edit_type.setEnabled(not imported_firmware)
        self._common_form.setRowVisible(self.edit_channel, channel_needed)
        if category == CATEGORY_TRANSFER:
            bundle = (step.params or {}).get("fct_serial_push")
            has_bundle = isinstance(bundle, dict) and bool(bundle)
            self._transfer_form.setRowVisible(
                self.edit_transfer_bundle, has_bundle)
            self._transfer_form.setRowVisible(self.edit_local,
                                              not has_bundle)
            self._transfer_form.setRowVisible(self.edit_remote,
                                              not has_bundle)
        if step.template() == TEMPLATE_OPERATION:
            self._op_form.setRowVisible(self.edit_delay_ms,
                                        step.type == "delay")
            # Delay has neither args nor an operation timeout.
            self._op_form.setRowVisible(self.edit_args,
                                        step.type != "delay")
            self._op_form.setRowVisible(self.edit_op_timeout,
                                        step.type != "delay")
        elif step.template() == TEMPLATE_MESSAGE:
            self._message_form.setRowVisible(
                self.edit_msg_wait, message_console)
            self._message_form.setRowVisible(
                self.edit_msg_send, message_console)
        elif step.template() == TEMPLATE_EXTERNAL_GUI:
            imported = bool((step.params or {}).get("firmware_item_id"))
            self._external_form.setRowVisible(
                self.edit_slot, step.type == "flash" and not imported)
            # A firmware row is item-driven (Node 03 is the source of
            # truth); these two fields are shown but not editable.
            self.edit_tool.setEnabled(not imported)
            self.btn_tool_browse.setEnabled(not imported)
            self.edit_prompt.setEnabled(not imported)
        self._apply_param_hints(step)
        self.edit_name.setToolTip(
            "Step name shown in the sequence table, logs and report.\n"
            "Example: " + (step.name or "Boot wait for prompt"))
        self._sync_editor_height()

    def _load_template_fields(self, step: FctStep) -> None:
        p = dict(step.params or {})
        category = step.category
        template = step.template()
        if template == TEMPLATE_OPERATION:
            self.edit_delay_ms.setValue(
                float(p.get("fct_delay_ms", 1000) or 0))
            args = p.get("args")
            self.edit_args.setText(
                json.dumps(args) if isinstance(args, dict) and args else "")
            self.edit_op_timeout.setValue(float(step.timeout_s or 0.0))
        elif template == TEMPLATE_CONSOLE:
            self._set_channel_text(step.channel)
            self._set_phase_fields("ser", step, p)
        elif template == TEMPLATE_CONSOLE_CLI:
            cmd = str(step.command or "")
            if not cmd:
                host = p.get("fct_host_cmd")
                if isinstance(host, dict):
                    cmd = str(host.get("cmd") or host.get("cmd_windows")
                              or "")
            self.edit_command.setText(cmd)
            self.edit_cwd.setText(str(
                (p.get("fct_host_cmd") or {}).get("cwd")
                or (p.get("args") or {}).get("cwd") or ""))
            self.edit_cli_timeout.setValue(float(step.timeout_s or 0.0))
            self.edit_cli_idle.setChecked(
                bool(p.get("idle_timeout", True)))
            self._set_phase_fields("cli", step, p)
        elif template == TEMPLATE_MESSAGE:
            self.edit_message.setText(str(p.get("message", "") or ""))
            self.edit_msg_wait.setText(str(p.get("wait_pattern", "") or ""))
            self.edit_msg_send.setText(_escape_control(
                str(p.get("send", "\n") if p.get("send") is not None
                    else "\n")))
            self._set_channel_text(step.channel)
        elif template == TEMPLATE_TRANSFER:
            bundle = p.get("fct_serial_push")
            nested = p.get("fct_serial_transfer")
            nested = nested if isinstance(nested, dict) else {}
            if isinstance(bundle, dict) and bundle:
                files = [f for f in (bundle.get("files") or [])
                         if isinstance(f, dict)]
                mode = str(bundle.get("mode") or "serial push")
                self.edit_transfer_bundle.setText(
                    f"{mode}: {len(files)} file(s) from the YAML bundle "
                    "(read-only; edit the source plan)")
                self.edit_local.setText("")
                self.edit_remote.setText("")
                self.edit_local.setEnabled(False)
                self.edit_remote.setEnabled(False)
            else:
                self.edit_transfer_bundle.setText("")
                self.edit_local.setEnabled(True)
                self.edit_remote.setEnabled(True)
                self.edit_local.setText(str(
                    p.get("local") or nested.get("local") or ""))
                self.edit_remote.setText(str(
                    p.get("remote") or nested.get("remote") or ""))
        elif template == TEMPLATE_EXTERNAL_GUI:
            self.edit_tool.setText(str(
                p.get("flash_gui_path") or p.get("tool") or ""))
            self.edit_prompt.setText(
                str(p.get("message", "") or
                    p.get("flash_gui_prompt", "") or ""))
            self.edit_slot.setCurrentText(str(p.get("slot", "fat")))
        elif template in (TEMPLATE_WIFI, TEMPLATE_BLUETOOTH):
            is_wifi = template == TEMPLATE_WIFI
            if is_wifi and step.type == "iperf":
                rf = p.get("fct_wifi_iperf")
            else:
                rf = p.get("fct_rf")
            attr = (self.edit_rf_wifi if is_wifi
                    else self.edit_rf_bluetooth)
            attr.setPlainText(
                json.dumps(rf, indent=2, ensure_ascii=False)
                if isinstance(rf, dict) and rf else "")
            timeout = (self.edit_wifi_timeout
                       if is_wifi else self.edit_bt_timeout)
            timeout.setValue(float(step.timeout_s or 0.0))
            self._set_phase_fields(
                "wifi" if is_wifi else "bt", step, p)

    def _set_phase_fields(self, prefix: str, step: FctStep,
                          p: dict) -> None:
        widgets = self._phase_widgets[prefix]
        if "wait_enabled" in widgets:
            widgets["wait_enabled"].setChecked(bool(
                p.get("wait_enabled", False)))
            widgets["wait_text"].setText(
                str(p.get("wait_pattern", "") or ""))
            widgets["wait_timeout"].setValue(
                float(p.get("wait_timeout", step.timeout_s or 30.0) or 0.0))
        if "send_enabled" in widgets:
            send_default = bool(p.get("send") or step.command)
            widgets["send_enabled"].setChecked(
                bool(p.get("send_enabled", send_default)))
            widgets["send_text"].setText(_escape_control(
                str(p.get("send", step.command) or "")))
            widgets["send_timeout"].setValue(
                float(p.get("send_timeout", 4.0) or 0.0))
        if "capture_enabled" in widgets:
            pass_words = list(step.expect_pass or [])
            fail_words = list(step.expect_fail or [])
            capture_default = bool(pass_words or fail_words)
            widgets["capture_enabled"].setChecked(
                bool(p.get("capture_enabled", capture_default)))
            widgets["capture_pass"].setPlainText("\n".join(pass_words))
            widgets["capture_fail"].setPlainText("\n".join(fail_words))
            widgets["capture_timeout"].setValue(
                float(p.get("capture_timeout", step.timeout_s or 30.0)
                      or 0.0))
            widgets["capture_regex"].setChecked(
                bool(p.get("expect_pass_is_regex", False)
                     or p.get("expect_fail_is_regex", False)))
            widgets["case_sensitive"].setChecked(
                bool(p.get("case_sensitive", True)))

    def _read_phase_fields(self, prefix: str, step: FctStep,
                           p: dict) -> None:
        widgets = self._phase_widgets[prefix]
        if "wait_enabled" in widgets:
            p["wait_enabled"] = widgets["wait_enabled"].isChecked()
            p["wait_pattern"] = widgets["wait_text"].text().strip()
            p["wait_timeout"] = float(widgets["wait_timeout"].value())
        if "send_enabled" in widgets:
            p["send_enabled"] = widgets["send_enabled"].isChecked()
            p["send"] = _unescape_control(widgets["send_text"].text())
            p["send_timeout"] = float(widgets["send_timeout"].value())
        if "capture_enabled" in widgets:
            p["capture_enabled"] = widgets["capture_enabled"].isChecked()
            pass_words = _split_lines(
                widgets["capture_pass"].toPlainText())
            fail_words = _split_lines(
                widgets["capture_fail"].toPlainText())
            step.expect_pass = pass_words
            step.expect_fail = fail_words
            p["capture_timeout"] = float(
                widgets["capture_timeout"].value())
            case = bool(widgets["case_sensitive"].isChecked())
            regex = bool(widgets["capture_regex"].isChecked())
            p["case_sensitive"] = case
            p["expect_pass_is_regex"] = regex
            p["expect_fail_is_regex"] = regex
            p["capture_is_expected"] = True
            p["capture_fail_wins"] = True
            p["expect_pass_re"] = pass_words[0] if len(pass_words) == 1 else ""
            p["expect_fail_re"] = fail_words[0] if len(fail_words) == 1 else ""

    def _selected_step(self) -> FctStep | None:
        if 0 <= self._selected_index < len(self._sequence.steps):
            return self._sequence.steps[self._selected_index]
        return None

    def _on_row_selected(self, row: int, _col: int, _prev_row: int,
                         _prev_col: int) -> None:
        if self._loading:
            return
        self._selected_index = row
        self._loading = True
        try:
            self._refresh_editor()
        finally:
            self._loading = False

    def _on_category_changed(self, category: str) -> None:
        if self._loading:
            return
        step = self._selected_step()
        if step is None:
            return
        step.category = category
        step.type = FCT_STEP_CATEGORIES.get(category, ("",))[0]
        step.params = default_fct_step_params(step.category, step.type)
        self._loading = True
        try:
            self._repopulate_types(category, step.type)
            self._set_type_combo(step.type)
            self.stack.setCurrentWidget(self._pages[step.template()])
            self._load_template_fields(step)
            self._update_common_visibility(step)
        finally:
            self._loading = False
        self.content_changed.emit()
        self._reload_row()

    def _on_type_changed(self, _index: int = -1) -> None:
        if self._loading:
            return
        step = self._selected_step()
        if step is None:
            return
        category = self.edit_category.currentText()
        raw = self._current_type()
        if not raw:
            return
        old_template = step.template()
        old_type = step.type
        step.category = category
        step.type = raw
        reset_payload = step.template() != old_template or (
            category in (CATEGORY_TRANSFER, CATEGORY_EXTERNAL_GUI)
            and raw != old_type)
        if reset_payload:
            # A template switch (or a different Transfer / ExternalGui
            # atom) starts from that atom's skeleton; the common name /
            # Stop on fail / Not test survive.  A serial-push bundle
            # must not leak into an SFTP row.
            step.params = default_fct_step_params(category, raw)
            step.command = ""
            step.expect_pass = []
            step.expect_fail = []
        else:
            for key, value in default_fct_step_params(category, raw).items():
                step.params.setdefault(key, value)
        self._loading = True
        try:
            self.stack.setCurrentWidget(self._pages[step.template()])
            self._load_template_fields(step)
            self._update_common_visibility(step)
        finally:
            self._loading = False
        self._on_editor_edited()

    def _on_editor_edited(self, *_args) -> None:
        if self._loading:
            return
        step = self._selected_step()
        if step is None:
            return
        step.name = self.edit_name.text().strip()
        step.resource = self.edit_resource.text().strip()
        step.category = self.edit_category.currentText()
        step.type = self._current_type()
        step.stop_on_fail = self.edit_stop_on_fail.isChecked()
        step.not_tested = self.edit_not_tested.isChecked()
        self._write_template_fields(step)
        if not self.edit_raw.hasFocus():
            self._refresh_raw(step)
        self.content_changed.emit()
        self._reload_row()

    def _write_template_fields(self, step: FctStep) -> None:
        """Persist ONLY the active template's fields (no cross-leaks)."""
        p = dict(step.params or {})
        category = step.category
        template = step.template()
        if template == TEMPLATE_OPERATION:
            # step.type is the one authoritative operation selector.
            p["op"] = OP_TYPE_NAMES.get(step.type, step.type)
            step.timeout_s = (0.0 if step.type == "delay"
                              else float(self.edit_op_timeout.value()))
            if step.type == "delay":
                p["fct_delay_ms"] = int(self.edit_delay_ms.value())
            else:
                p.pop("fct_delay_ms", None)
            text = self.edit_args.text().strip()
            if text:
                try:
                    args = json.loads(text)
                except ValueError:
                    args = None
                if isinstance(args, dict):
                    p["args"] = args
            else:
                p.pop("args", None)
        elif template == TEMPLATE_CONSOLE:
            step.channel = self._channel_text()
            step.command = ""
            p["fct_console"] = True
            p.pop("fct_host_cmd", None)
            p.pop("setup_only", None)
            p["kind"] = "console"
            self._read_phase_fields("ser", step, p)
            # Each stage owns its own timeout.  A max(Wait, Send,
            # Capture) outer wall would turn a legitimate Wait 30s +
            # Capture 30s row into ERROR after a PASS, so the row has
            # no separate wall.
            step.timeout_s = 0.0
        elif template == TEMPLATE_CONSOLE_CLI:
            step.channel = ""
            step.command = self.edit_command.text().strip()
            p.pop("fct_console", None)
            p.pop("setup_only", None)
            p["fct_host_cmd"] = {
                "cmd": step.command,
                "cmd_windows": step.command,
                "cwd": self.edit_cwd.text().strip()}
            step.timeout_s = float(self.edit_cli_timeout.value())
            p["idle_timeout"] = self.edit_cli_idle.isChecked()
            self._read_phase_fields("cli", step, p)
        elif template == TEMPLATE_MESSAGE:
            style = ("ok" if step.type.startswith("ok")
                     else "gostop" if step.type.startswith("gostop")
                     else "yesno")
            p["style"] = style
            console = bool(step.type.endswith("_console"))
            p["console_dialog"] = console
            p["message"] = self.edit_message.text()
            step.timeout_s = 0.0
            p["message_timeout_s"] = 0.0
            if console:
                step.channel = self._channel_text()
                p["wait_pattern"] = self.edit_msg_wait.text().strip()
                p["wait_enabled"] = bool(p["wait_pattern"])
                p["send"] = _unescape_control(self.edit_msg_send.text())
                p["send_enabled"] = True
            else:
                step.channel = ""
                p.pop("wait_pattern", None)
                p.pop("wait_enabled", None)
                p.pop("send", None)
                p.pop("send_enabled", None)
        elif template == TEMPLATE_TRANSFER:
            step.timeout_s = 0.0
            if isinstance(p.get("fct_serial_push"), dict) \
                    and p["fct_serial_push"]:
                # The bundle is the authoritative payload; there is no
                # single Local/Remote pair to rewrite.
                p.pop("action", None)
                p.pop("kind", None)
                step.params = p
                return
            p["local"] = self.edit_local.text().strip()
            p["remote"] = self.edit_remote.text().strip()
            if step.type in ("sftp_put", "sftp_get"):
                p["kind"] = step.type
                p["action"] = step.type
                p.pop("fct_serial_transfer", None)
            else:
                direction = ("pull" if step.type == "serial_pull"
                             else "push")
                transfer = dict(p.get("fct_serial_transfer") or {})
                transfer.update({
                    "direction": direction,
                    "local": p["local"], "remote": p["remote"],
                    "baud": int(transfer.get("baud", 0) or 0),
                    "console_baud": int(transfer.get("console_baud", 115200)
                                        or 115200)})
                p["fct_serial_transfer"] = transfer
                p.pop("action", None)
                p.pop("kind", None)
        elif template == TEMPLATE_EXTERNAL_GUI:
            tool = self.edit_tool.text().strip()
            p["tool"] = tool
            p["message"] = self.edit_prompt.text()
            p["style"] = "gostop" if step.type == "flash" else "yesno"
            step.timeout_s = 0.0
            if step.type == "flash":
                if p.get("firmware_item_id"):
                    p.pop("slot", None)
                else:
                    p["slot"] = self.edit_slot.currentText()
                    # Blank = operator-confirmed manual flash.  A path
                    # makes the executor launch the third-party GUI
                    # before the Go / Stop prompt (canonical key).
                    # Keep the canonical keys on every flash row.  An
                    # empty flash_gui_path is the documented manual /
                    # Equipment-path fallback; removing the key would
                    # bypass the runner's Equipment Flash Tool Path bridge.
                    p["flash_gui_path"] = tool
                    p["flash_gui_prompt"] = self.edit_prompt.text()
            else:
                p.pop("slot", None)
                p.pop("flash_gui_path", None)
                p.pop("flash_gui_prompt", None)
        elif template in (TEMPLATE_WIFI, TEMPLATE_BLUETOOTH):
            is_wifi = template == TEMPLATE_WIFI
            text = (self.edit_rf_wifi if is_wifi
                    else self.edit_rf_bluetooth).toPlainText().strip()
            if is_wifi and step.type == "iperf":
                defaults = {"tool": "iperf3", "server_ip": "",
                            "min_mbps": 10.0, "duration": 10}
                current = dict(p.get("fct_wifi_iperf") or defaults)
                if text:
                    try:
                        parsed = json.loads(text)
                    except ValueError:
                        parsed = None
                    if isinstance(parsed, dict):
                        current.update(parsed)
                p["fct_wifi_iperf"] = current
                p.pop("fct_rf", None)
            else:
                if text:
                    try:
                        rf = json.loads(text)
                    except ValueError:
                        rf = None
                    if isinstance(rf, dict):
                        p["fct_rf"] = rf
                else:
                    p.setdefault("fct_rf", {})
                rf = dict(p.get("fct_rf") or {})
                rf["mode"] = {"scan": "rssi_only", "ping": "full_stack",
                              "rssi": "rssi_only", "pair": "pair_connect",
                              "tone": "a2dp_sink"}.get(step.type,
                                                       "rssi_only")
                p["fct_rf"] = rf
            p["tool_family"] = "wifi" if is_wifi else "bluetooth"
            step.timeout_s = float(
                (self.edit_wifi_timeout if is_wifi
                 else self.edit_bt_timeout).value())
            self._read_phase_fields("wifi" if is_wifi else "bt", step, p)
        step.params = p

    def _reload_row(self) -> None:
        """Re-render the table so the Type cell follows the editor."""
        self._loading = True
        try:
            self._render_table()
            self.table.setCurrentCell(self._selected_index, 0)
        finally:
            self._loading = False

    def _on_keywords_edited(self) -> None:
        if self._loading:
            return
        self._sequence.keyword_pass = [
            ln.strip() for ln in self.edit_keyword_pass.toPlainText()
            .splitlines() if ln.strip()]
        self._sequence.keyword_fail = [
            ln.strip() for ln in self.edit_keyword_fail.toPlainText()
            .splitlines() if ln.strip()]
        self.content_changed.emit()

    # --------------------------------------------------------- actions
    def _add_step(self, category: str, sub_type: str) -> None:
        # ONE editable skeleton with the routing marker the executor
        # needs.  The command / expectation stays empty: a new row is
        # never a fake PASS; validation refuses to save until the
        # operator supplies the evidence (or marks it Setup only).
        step = default_fct_step(category, sub_type)
        if category == CATEGORY_EXTERNAL_GUI and sub_type == "flash":
            step.params.setdefault("slot", "fat")
        default_channel = ""
        if category == CATEGORY_CONSOLE and sub_type in ("serial", "ssh"):
            default_channel = self._default_channel_for(sub_type)
        elif category == CATEGORY_TRANSFER:
            default_channel = self._default_channel_for(
                "ssh" if sub_type in ("sftp_put", "sftp_get") else "ser")
        elif category == CATEGORY_MESSAGE and sub_type.endswith("_console"):
            default_channel = self._default_channel_for("ser")
        if default_channel:
            step.channel = default_channel
        self._sequence.steps.append(step)
        self.content_changed.emit()
        self._render()
        self.table.setCurrentCell(len(self._sequence.steps) - 1, 0)

    # ------------------------------------------------ node 03 insertion
    def _refresh_flash_step(self, step: FctStep, item: dict) -> None:
        """Refresh one imported row from its Node 03 item snapshot."""
        fresh = self._make_flash_step(item)
        step.name = fresh.name
        step.params = fresh.params
        step.command = fresh.command
        step.expect_pass = list(fresh.expect_pass)
        step.expect_fail = list(fresh.expect_fail)
        step.timeout_s = fresh.timeout_s
        step.resource = fresh.resource

    def set_firmware_items(self, items) -> None:
        """Refresh Node 03's item list; existing rows follow their id.

        M201: never auto-seed a fresh sequence.  Import Flash is an
        explicit one-shot action, so the operator decides when the
        firmware rows enter the FCT body.
        """
        self._firmware_items = [copy.deepcopy(item) for item in items or []
                                if isinstance(item, dict)]
        by_id = {str(item.get("id") or ""): item
                 for item in self._firmware_items}
        for step in self._sequence.steps:
            item_id = str((step.params or {}).get("firmware_item_id") or "")
            if item_id and item_id in by_id:
                self._refresh_flash_step(step, by_id[item_id])
        self._render()

    def _import_flash_dialog(self) -> None:
        """One-shot Import Flash: every Node 03 item, Node 03 order."""
        if not self._firmware_items:
            QMessageBox.information(
                self, "Import Flash",
                "Node 03 has no firmware Flash item.  Add one there first.")
            return
        message = QMessageBox(self)
        message.setWindowTitle("Import Flash")
        message.setText(
            f"Import {len(self._firmware_items)} Node 03 firmware item(s) "
            "once, in Node 03 order?")
        message.setInformativeText(
            "An existing row with the same firmware item id is refreshed "
            "in place; a missing item is appended.  Duplicate keeps "
            "work; Import never duplicates.")
        message.setStandardButtons(
            QMessageBox.StandardButton.Ok | QMessageBox.StandardButton.Cancel)
        message.setDefaultButton(QMessageBox.StandardButton.Ok)
        if message.exec() != QMessageBox.StandardButton.Ok:
            return
        self._import_flash_once()

    def _import_flash_once(self) -> None:
        by_id = {str(step.params.get("firmware_item_id") or ""): step
                 for step in self._sequence.steps
                 if (step.params or {}).get("firmware_item_id")}
        imported = 0
        refreshed = 0
        for item in self._firmware_items:
            item_id = str(item.get("id") or "")
            if item_id and item_id in by_id:
                self._refresh_flash_step(by_id[item_id], item)
                refreshed += 1
                continue
            step = self._make_flash_step(item)
            self._sequence.steps.append(step)
            imported += 1
        self.content_changed.emit()
        self._render()
        if self._sequence.steps:
            self.table.setCurrentCell(len(self._sequence.steps) - 1, 0)
        QMessageBox.information(
            self, "Import Flash",
            f"Imported {imported} new item(s); refreshed {refreshed} "
            "existing item(s).")

    def _make_flash_step(self, item: dict) -> FctStep:
        """One Node 03 item -> one FCT row; all parameters stay on 03."""
        name = str(item.get("name") or "Firmware")
        method = str(item.get("method") or "cli").lower()
        item_id = str(item.get("id") or "")
        if method == "gui":
            gui = item.get("gui") or {}
            return FctStep(
                name=f"Flash {name}", category=CATEGORY_EXTERNAL_GUI,
                type="flash", channel="", timeout_s=0.0,
                resource="operator",
                params={
                    "firmware_item_id": item_id,
                    "firmware_item": copy.deepcopy(item),
                    "tool": str(gui.get("tool_path") or ""),
                    "message": str(item.get("operator_message") or ""),
                    "style": "gostop",
                })
        cli = item.get("cli") or {}
        # M201: a Node 03 CLI flash row is still an ExternalGui.flash
        # row.  Its method (CLI / GUI) and every parameter live in the
        # item snapshot; the shared firmware executor applies the CLI
        # idle timeout and the pass / fail keywords from Node 03.
        return FctStep(
            name=f"Flash {name}", category=CATEGORY_EXTERNAL_GUI,
            type="flash", channel="",
            timeout_s=float(cli.get("timeout_s") or 60.0),
            command=str(cli.get("command") or ""),
            expect_pass=list(cli.get("pass_keywords") or []),
            expect_fail=list(cli.get("fail_keywords") or []),
            resource="operator",
            params={
                "firmware_item_id": item_id,
                "firmware_item": copy.deepcopy(item),
                "message": str(item.get("operator_message") or ""),
            })

    def _insert_flash(self, item: dict, placement: str) -> None:
        """Legacy single-item path, kept for programmatic callers."""
        step = self._make_flash_step(item)
        selected = self.table.currentRow()
        if 0 <= selected < len(self._sequence.steps):
            at = selected if placement == "before" else selected + 1
        else:
            at = len(self._sequence.steps)
        self._sequence.steps.insert(at, step)
        self.content_changed.emit()
        self._render()
        self.table.setCurrentCell(at, 0)

    def _default_channel_for(self, sub_type: str) -> str:
        """First configured channel matching the row transport ('' if none)."""
        prefix = "ssh" if sub_type == "ssh" else "ser"
        for entry in self._console_channels:
            key = str(entry.get("key") or "")
            if key.startswith(prefix):
                return key
        return ""

    def _duplicate_step(self) -> None:
        """Copy the selected row right below it (names stay unique)."""
        step = self._selected_step()
        if step is None:
            return
        new_step = copy.deepcopy(step)
        names = {s.name for s in self._sequence.steps}
        base = f"{step.name} (copy)" if step.name else "Step (copy)"
        name, index = base, 2
        while name in names:
            name = f"{base} {index}"
            index += 1
        new_step.name = name
        self._sequence.steps.insert(self._selected_index + 1, new_step)
        self._selected_index += 1
        self.content_changed.emit()
        self._render()
        self.table.setCurrentCell(self._selected_index, 0)

    def _delete_step(self) -> None:
        if self._selected_index < 0:
            return
        del self._sequence.steps[self._selected_index]
        self._selected_index = -1
        self.content_changed.emit()
        self._render()

    def _move(self, delta: int) -> None:
        steps = self._sequence.steps
        i = self._selected_index
        if not (0 <= i < len(steps)) or not (0 <= i + delta < len(steps)):
            return
        steps[i], steps[i + delta] = steps[i + delta], steps[i]
        self._selected_index = i + delta
        self.content_changed.emit()
        self._render()
        self.table.setCurrentCell(self._selected_index, 0)
