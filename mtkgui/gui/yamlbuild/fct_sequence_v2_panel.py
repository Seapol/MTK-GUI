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

from PySide6.QtCore import Qt, Signal
from PySide6.QtWidgets import (
    QAbstractItemView,
    QCheckBox,
    QComboBox,
    QDialog,
    QDialogButtonBox,
    QDoubleSpinBox,
    QFormLayout,
    QGroupBox,
    QHBoxLayout,
    QHeaderView,
    QLabel,
    QLineEdit,
    QMenu,
    QMessageBox,
    QPlainTextEdit,
    QPushButton,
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
from mtkgui.gui.yamlbuild.command_snippet_helper import (
    PAGE_WINDOWS,
    with_snippets,
)
from mtkgui.gui.yamlbuild.fct_build import (
    DEFAULT_KEYWORD_FAIL,
    DEFAULT_KEYWORD_PASS,
    ON_FAIL_POLICIES,
    OP_TYPE_NAMES,
    FctSequence,
    FctStep,
    default_fct_step,
    default_fct_step_params,
)

#: step table columns, in order (M160)
COLUMNS = ("#", "Name", "Type", "Channel", "Timeout (s)", "Retries")

_SPINE_TEXT = "Firmware Flash → FCT body → Teardown"
_SPINE_TEXT_NO_FLASH = "FCT body → Teardown"


def _split_csv(text: str) -> list:
    """Comma-separated keywords -> list (stripped, empties dropped)."""
    return [part.strip() for part in str(text).split(",") if part.strip()]


def _type_label(step: FctStep) -> str:
    """The left ``Type`` cell — the SAME sub-type the right Type combo
    shows, so the two can never disagree."""
    return step.type


class BuildFctSequencePanel(QWidget):
    """Node 06: edit the flat FCT sequence + keyword tables."""

    content_changed = Signal()
    advanced_requested = Signal()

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
        self.btn_insert_flash = QPushButton("Insert Firmware Flash…")
        self.btn_insert_flash.setToolTip(
            "Insert one node 03 firmware flash item before / after the "
            "selected FCT row.  Parameters stay on node 03.")
        self.btn_insert_flash.clicked.connect(self._insert_flash_dialog)
        self.btn_advanced = QPushButton("Advanced…")
        self.btn_delete.clicked.connect(self._delete_step)
        self.btn_duplicate.clicked.connect(self._duplicate_step)
        self.btn_move_up.clicked.connect(lambda: self._move(-1))
        self.btn_move_down.clicked.connect(lambda: self._move(+1))
        self.btn_advanced.clicked.connect(self.advanced_requested.emit)
        btn_row.addWidget(self.btn_add)
        btn_row.addWidget(self.btn_import)
        btn_row.addWidget(self.btn_delete)
        btn_row.addWidget(self.btn_duplicate)
        btn_row.addWidget(self.btn_move_up)
        btn_row.addWidget(self.btn_move_down)
        btn_row.addWidget(self.btn_insert_flash)
        btn_row.addStretch(1)
        btn_row.addWidget(self.btn_advanced)
        root.addLayout(btn_row)

        # -------------------------------------------------------- table
        self.table = QTableWidget(0, len(COLUMNS))
        self.table.setHorizontalHeaderLabels(list(COLUMNS))
        self.table.setEditTriggers(QAbstractItemView.EditTrigger.NoEditTriggers)
        self.table.setSelectionBehavior(
            QAbstractItemView.SelectionBehavior.SelectRows)
        self.table.setSelectionMode(
            QAbstractItemView.SelectionMode.SingleSelection)
        header = self.table.horizontalHeader()
        header.setStretchLastSection(False)
        header.setSectionResizeMode(1, QHeaderView.ResizeMode.Stretch)
        for column, width in enumerate((32, 0, 110, 90, 100, 70)):
            if column == 1:
                continue
            self.table.setColumnWidth(column, width)
        self.table.currentCellChanged.connect(self._on_row_selected)

        # M158f: master-detail split - the step table on the left, the
        # selected-step editor and the (collapsed) keyword tables on the
        # right.
        split = QSplitter(Qt.Orientation.Horizontal)
        split.addWidget(self.table)
        right = QWidget()
        right_lay = QVBoxLayout(right)
        right_lay.setContentsMargins(0, 0, 0, 0)
        self._build_editor(right_lay)
        self._build_keywords(right_lay)
        right_lay.addStretch(1)
        split.addWidget(right)
        split.setStretchFactor(0, 58)
        split.setStretchFactor(1, 42)
        split.setSizes([620, 480])
        root.addWidget(split, 1)

        # M159: one-line authoring hint (never a block)
        self.lbl_recommend = QLabel()
        root.addWidget(self.lbl_recommend)
        self.set_dut_type("linux")

        self._render()

    # ------------------------------------------------------------- UI
    def _build_add_menu(self) -> QMenu:
        menu = QMenu(self.btn_add)
        for category in FCT_CATEGORY_ORDER:
            sub = menu.addMenu(category)
            for sub_type in FCT_STEP_CATEGORIES[category]:
                sub.addAction(
                    sub_type,
                    lambda c=category, t=sub_type: self._add_step(c, t))
        return menu

    def _build_editor(self, root) -> None:
        group = QGroupBox("Selected step")
        outer = QVBoxLayout(group)

        common = QFormLayout()
        self.edit_name = QLineEdit()
        self.edit_category = QComboBox()
        self.edit_category.setInsertPolicy(QComboBox.NoInsert)
        self.edit_category.addItems(list(FCT_CATEGORY_ORDER))
        self.edit_type = QComboBox()
        self.edit_type.setInsertPolicy(QComboBox.NoInsert)
        self.edit_timeout = QDoubleSpinBox()
        self.edit_timeout.setRange(0.0, 86400.0)
        self.edit_timeout.setDecimals(1)
        self.edit_timeout.setSpecialValueText("no timeout")
        self.edit_retries = QSpinBox()
        self.edit_retries.setRange(0, 99)
        self.edit_on_fail = QComboBox()
        self.edit_on_fail.setInsertPolicy(QComboBox.NoInsert)
        self.edit_on_fail.addItems(list(ON_FAIL_POLICIES))

        common.addRow("Name", self.edit_name)
        common.addRow("Category", self.edit_category)
        common.addRow("Type", self.edit_type)
        common.addRow("Timeout (s)", self.edit_timeout)
        common.addRow("Retries", self.edit_retries)
        common.addRow("On fail", self.edit_on_fail)
        outer.addLayout(common)

        self.stack = QStackedWidget()
        self._pages = {}
        for category in FCT_CATEGORY_ORDER:
            page = QWidget()
            page.setLayout(self._build_category_page(category))
            self._pages[category] = page
            self.stack.addWidget(page)
        outer.addWidget(self.stack)

        for widget in (self.edit_name,):
            widget.textChanged.connect(self._on_editor_edited)
        self.edit_category.currentTextChanged.connect(self._on_category_changed)
        self.edit_type.currentTextChanged.connect(self._on_editor_edited)
        self.edit_timeout.valueChanged.connect(self._on_editor_edited)
        self.edit_retries.valueChanged.connect(self._on_editor_edited)
        self.edit_on_fail.currentTextChanged.connect(self._on_editor_edited)
        root.addWidget(group)

    def _build_category_page(self, category: str) -> QFormLayout:
        """One stack page holding ONLY this category's fields."""
        form = QFormLayout()
        if category == CATEGORY_MEASUREMENT:
            self.edit_unit = QLineEdit()
            self.edit_min = QLineEdit()
            self.edit_max = QLineEdit()
            form.addRow("Unit", self.edit_unit)
            form.addRow("Min", self.edit_min)
            form.addRow("Max", self.edit_max)
            self._wire(self.edit_unit, self.edit_min, self.edit_max)
        elif category == CATEGORY_OPERATION:
            self.edit_op = QComboBox()
            self.edit_op.setInsertPolicy(QComboBox.NoInsert)
            self.edit_op.addItems([
                OP_TYPE_NAMES[sub_type]
                for sub_type in FCT_STEP_CATEGORIES[CATEGORY_OPERATION]
            ])
            self.edit_args = QLineEdit()
            self.edit_args.setPlaceholderText(
                'Operation args JSON, e.g. {"rate_hz": 20000}')
            self.edit_delay_ms = QSpinBox()
            self.edit_delay_ms.setRange(0, 3_600_000)
            self.edit_delay_ms.setSuffix(" ms")
            self.edit_delay_ms.setValue(1000)
            form.addRow("Operation", self.edit_op)
            form.addRow("Args", self.edit_args)
            form.addRow("Delay", self.edit_delay_ms)
            self._wire(self.edit_op, self.edit_args, self.edit_delay_ms)
            form.setRowVisible(self.edit_delay_ms, False)
        elif category == CATEGORY_CONSOLE:
            self.edit_channel = QComboBox()
            self.edit_channel.setEditable(True)
            self.edit_channel.setInsertPolicy(QComboBox.NoInsert)
            self.edit_channel.lineEdit().setPlaceholderText(
                "ser1 / ssh1 (configured console channels)")
            self.edit_wait = QLineEdit()
            self.edit_wait.setPlaceholderText("Wait-for pattern")
            self.edit_send = QLineEdit()
            self.edit_send.setPlaceholderText("Command sent to the console")
            self.edit_send_enabled = QCheckBox("Send this command")
            self.edit_capture_pass = QLineEdit()
            self.edit_capture_pass.setPlaceholderText("Expect pass (comma)")
            self.edit_capture_fail = QLineEdit()
            self.edit_capture_fail.setPlaceholderText("Expect fail (comma)")
            self.edit_setup_only = QCheckBox(
                "Setup only — no verdict (SKIP this row)")
            self.edit_command = QLineEdit()
            self._command_box = with_snippets(
                self.edit_command, PAGE_WINDOWS)
            form.addRow("CLI command", self._command_box)
            form.addRow("Channel", self.edit_channel)
            form.addRow("Wait for", self.edit_wait)
            form.addRow("Send", self.edit_send)
            form.addRow("", self.edit_send_enabled)
            form.addRow("Expect pass", self.edit_capture_pass)
            form.addRow("Expect fail", self.edit_capture_fail)
            form.addRow("", self.edit_setup_only)
            self._wire(self.edit_channel, self.edit_wait, self.edit_send,
                       self.edit_send_enabled, self.edit_capture_pass,
                       self.edit_capture_fail, self.edit_setup_only,
                       self.edit_command)
            form.setRowVisible(self._command_box, False)
            form.setRowVisible(self.edit_setup_only, False)
        elif category == CATEGORY_MESSAGE:
            self.edit_message = QLineEdit()
            self.edit_message.setPlaceholderText("Operator message body")
            form.addRow("Message", self.edit_message)
            self._wire(self.edit_message)
        elif category == CATEGORY_TRANSFER:
            self.edit_local = QLineEdit()
            self.edit_remote = QLineEdit()
            form.addRow("Local path", self.edit_local)
            form.addRow("Remote path", self.edit_remote)
            self._wire(self.edit_local, self.edit_remote)
        elif category == CATEGORY_EXTERNAL_GUI:
            self.edit_tool = QLineEdit()
            self.edit_tool.setPlaceholderText("External tool / GUI name")
            self.edit_prompt = QLineEdit()
            self.edit_prompt.setPlaceholderText("Operator prompt")
            form.addRow("Slot", self._slot_combo())
            form.addRow("Tool", self.edit_tool)
            form.addRow("Prompt", self.edit_prompt)
            self._wire(self.edit_tool, self.edit_prompt, self.edit_slot)
            form.setRowVisible(self.edit_slot, False)
        else:  # Wifi / Bluetooth (one field instance per page)
            field = QLineEdit()
            field.setPlaceholderText(
                'RF config JSON (fct_rf), e.g. {"mode": "rssi_only"}')
            setattr(self, self._rf_attr(category), field)
            form.addRow("RF config", field)
            self._wire(field)
        return form

    @staticmethod
    def _rf_attr(category: str) -> str:
        return f"edit_rf_{str(category).lower()}"

    def _slot_combo(self) -> QComboBox:
        self.edit_slot = QComboBox()
        self.edit_slot.setInsertPolicy(QComboBox.NoInsert)
        self.edit_slot.addItems(["fat", "oobe"])
        return self.edit_slot

    def _wire(self, *widgets) -> None:
        for widget in widgets:
            if isinstance(widget, QLineEdit):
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
        if not head and not tail and len(kept) == len(current):
            return
        self._sequence.steps = [*head, *kept, *tail]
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

    def set_console_channels(self, channels) -> None:
        """Bind the Console panel's channel keys to the Channel combo.

        ``channels`` is the provider payload (``[{"key": "ser1", ...}]``)
        or a plain list of keys.  An empty / unavailable provider leaves
        the combo editable so a standalone panel still works, but the
        operator no longer has to remember a magic channel name.
        """
        keys: list[str] = []
        for entry in list(channels or []):
            key = (str(entry.get("key") or "")
                   if isinstance(entry, dict) else str(entry or ""))
            key = key.strip()
            if key and key not in keys:
                keys.append(key)
        self._console_channels = [{"key": key} for key in keys]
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
        for index, step in enumerate(self._sequence.steps, start=1):
            p = dict(step.params or {})
            if step.category == CATEGORY_CONSOLE \
                    and step.type in ("serial", "ssh"):
                if not str(step.channel or "").strip():
                    errors.append(
                        f"row {index} ({step.name}): console channel not "
                        "selected — pick a configured channel")
                if not (step.expect_pass or step.expect_fail
                        or p.get("setup_only")):
                    errors.append(
                        f"row {index} ({step.name}): add Expect pass / "
                        "Expect fail, or tick Setup only")
            if step.category == CATEGORY_OPERATION and step.type == "delay":
                if int(p.get("fct_delay_ms", -1) or -1) < 0:
                    errors.append(
                        f"row {index} ({step.name}): set the Delay ms")
            if step.category == CATEGORY_TRANSFER:
                if not str(p.get("local", "") or "").strip() \
                        or not str(p.get("remote", "") or "").strip():
                    errors.append(
                        f"row {index} ({step.name}): set both Local and "
                        "Remote paths")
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
        self.table.setRowCount(len(steps))
        for row_index, step in enumerate(steps):
            values = (str(row_index + 1), step.name, _type_label(step),
                      step.channel,
                      "" if step.timeout_s == 0 else f"{step.timeout_s:g}",
                      str(step.retries))
            for col, value in enumerate(values):
                item = QTableWidgetItem(value)
                item.setFlags(item.flags() & ~Qt.ItemFlag.ItemIsEditable)
                if col == 1:
                    item.setToolTip(step.name)
                self.table.setItem(row_index, col, item)

    def _render_keywords(self) -> None:
        self.edit_keyword_pass.setPlainText(
            "\n".join(self._sequence.keyword_pass))
        self.edit_keyword_fail.setPlainText(
            "\n".join(self._sequence.keyword_fail))

    def _refresh_editor(self) -> None:
        step = self._selected_step()
        if step is None:
            self.edit_name.clear()
            self.edit_category.setCurrentText(FCT_CATEGORY_ORDER[0])
            self.edit_type.clear()
            return
        self._loading = True
        try:
            self.edit_name.setText(step.name)
            # set category FIRST, then the type (never a stale label)
            self.edit_category.setCurrentText(step.category)
            self._repopulate_types(step.category)
            self.edit_type.setCurrentText(step.type)
            self.stack.setCurrentWidget(
                self._pages.get(step.category,
                                self._pages[FCT_CATEGORY_ORDER[0]]))
            self.edit_timeout.setValue(float(step.timeout_s or 0.0))
            self.edit_retries.setValue(int(step.retries or 0))
            self.edit_on_fail.setCurrentText(step.on_fail)
            self._load_category_fields(step)
        finally:
            self._loading = False

    def _repopulate_types(self, category: str) -> None:
        types = list(FCT_STEP_CATEGORIES.get(category, ()))
        current = self.edit_type.currentText()
        self.edit_type.blockSignals(True)
        self.edit_type.clear()
        self.edit_type.addItems(types)
        if current in types:
            self.edit_type.setCurrentText(current)
        self.edit_type.blockSignals(False)

    def _load_category_fields(self, step: FctStep) -> None:
        p = dict(step.params or {})
        category = step.category
        if category == CATEGORY_MEASUREMENT:
            self.edit_unit.setText(str(p.get("unit", "")))
            self.edit_min.setText(str(p.get("min", "")))
            self.edit_max.setText(str(p.get("max", "")))
        elif category == CATEGORY_OPERATION:
            self.edit_op.setCurrentText(
                OP_TYPE_NAMES.get(step.type, step.name))
            self.edit_delay_ms.setValue(
                int(p.get("fct_delay_ms", 1000) or 0))
            self._pages[CATEGORY_OPERATION].layout().setRowVisible(
                self.edit_delay_ms, step.type == "delay")
            args = p.get("args")
            self.edit_args.setText(
                json.dumps(args) if isinstance(args, dict) and args else "")
        elif category == CATEGORY_CONSOLE:
            self._set_channel_text(step.channel)
            self.edit_wait.setText(str(p.get("wait_pattern", "") or
                                       p.get("expect_pass_re", "")))
            self.edit_send.setText(str(p.get("send", step.command) or ""))
            self.edit_send_enabled.setChecked(
                bool(p.get("send_enabled", bool(step.command))))
            self.edit_capture_pass.setText(", ".join(step.expect_pass))
            self.edit_capture_fail.setText(", ".join(step.expect_fail))
            self.edit_setup_only.setChecked(
                bool(p.get("setup_only", False)))
            self.edit_command.setText(step.command)
            form = self._pages[CATEGORY_CONSOLE].layout()
            form.setRowVisible(self._command_box, step.type == "cli")
            form.setRowVisible(self.edit_setup_only,
                               step.type in ("serial", "ssh"))
        elif category == CATEGORY_MESSAGE:
            self.edit_message.setText(str(p.get("message", "") or ""))
        elif category == CATEGORY_TRANSFER:
            self.edit_local.setText(str(p.get("local", "") or ""))
            self.edit_remote.setText(str(p.get("remote", "") or ""))
        elif category == CATEGORY_EXTERNAL_GUI:
            self.edit_tool.setText(str(p.get("tool", "") or ""))
            self.edit_prompt.setText(str(p.get("message", "") or
                                         p.get("flash_gui_prompt", "") or ""))
            self.edit_slot.setCurrentText(str(p.get("slot", "fat")))
            form = self._pages[CATEGORY_EXTERNAL_GUI].layout()
            form.setRowVisible(
                self.edit_slot,
                step.type == "flash" and not p.get("firmware_item_id"))
        elif category in (CATEGORY_WIFI, CATEGORY_BLUETOOTH):
            rf = p.get("fct_rf")
            getattr(self, self._rf_attr(category)).setText(
                json.dumps(rf) if isinstance(rf, dict) and rf else "")

    # ------------------------------------------------------------ sync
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
        self._loading = True
        try:
            step.category = category
            self._repopulate_types(category)
            if step.type not in FCT_STEP_CATEGORIES.get(category, ()):
                step.type = FCT_STEP_CATEGORIES[category][0]
                self.edit_type.setCurrentText(step.type)
            self.stack.setCurrentWidget(
                self._pages.get(category, self._pages[FCT_CATEGORY_ORDER[0]]))
            self._load_category_fields(step)
        finally:
            self._loading = False
        self.content_changed.emit()
        self._reload_row()

    def _on_editor_edited(self, *_args) -> None:
        if self._loading:
            return
        step = self._selected_step()
        if step is None:
            return
        step.name = self.edit_name.text().strip()
        step.category = self.edit_category.currentText()
        step.type = self.edit_type.currentText()
        step.timeout_s = float(self.edit_timeout.value())
        step.retries = int(self.edit_retries.value())
        step.on_fail = self.edit_on_fail.currentText()
        self._write_category_fields(step)
        self.content_changed.emit()
        self._reload_row()

    def _write_category_fields(self, step: FctStep) -> None:
        """Persist ONLY the active category's page (no cross-leaks)."""
        p = dict(step.params or {})
        category = step.category
        if category == CATEGORY_MEASUREMENT:
            p["unit"] = self.edit_unit.text().strip()
            p["min"] = self.edit_min.text().strip()
            p["max"] = self.edit_max.text().strip()
        elif category == CATEGORY_OPERATION:
            p["op"] = self.edit_op.currentText()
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
        elif category == CATEGORY_CONSOLE:
            step.channel = self._channel_text()
            if step.type == "cli":
                step.command = self.edit_command.text().strip()
                p["fct_host_cmd"] = {
                    "cmd": step.command,
                    "cmd_windows": step.command,
                    "cwd": str((p.get("fct_host_cmd") or {}).get("cwd")
                               or "")}
                p.pop("fct_console", None)
                p.pop("setup_only", None)
            else:
                step.command = ""
                p["fct_console"] = True
                p.pop("fct_host_cmd", None)
                wait = self.edit_wait.text().strip()
                send_text = self.edit_send.text()
                send_enabled = self.edit_send_enabled.isChecked()
                pass_words = _split_csv(self.edit_capture_pass.text())
                fail_words = _split_csv(self.edit_capture_fail.text())
                setup_only = self.edit_setup_only.isChecked()
                step.expect_pass = pass_words
                step.expect_fail = fail_words
                p["wait_enabled"] = bool(wait)
                p["wait_pattern"] = wait
                p["send"] = send_text
                p["send_enabled"] = send_enabled
                p["setup_only"] = bool(setup_only)
                p["capture_is_expected"] = True
                p["capture_enabled"] = bool(
                    pass_words or fail_words
                    or (wait and not send_enabled)) and not setup_only
                # The panel's fields are exact substrings, so the
                # one-pattern fast path is used only when exactly one
                # keyword was entered; several keywords use the
                # step-level keyword judge (negative wins).
                if not setup_only and not pass_words and not fail_words \
                        and wait and not send_enabled:
                    p["kind"] = "wait"
                    p["expect_pass_re"] = wait
                    p.pop("expect_fail_re", None)
                else:
                    p["kind"] = "send"
                    if len(pass_words) == 1:
                        p["expect_pass_re"] = pass_words[0]
                    else:
                        p.pop("expect_pass_re", None)
                    if len(fail_words) == 1:
                        p["expect_fail_re"] = fail_words[0]
                    else:
                        p.pop("expect_fail_re", None)
        elif category == CATEGORY_MESSAGE:
            style = ("ok" if step.type.startswith("ok")
                     else "gostop" if step.type.startswith("gostop")
                     else "yesno")
            p["style"] = style
            p["console_dialog"] = bool(step.type.endswith("_console"))
            p["message"] = self.edit_message.text()
        elif category == CATEGORY_TRANSFER:
            p["local"] = self.edit_local.text().strip()
            p["remote"] = self.edit_remote.text().strip()
            if step.type in ("sftp_put", "sftp_get"):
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
        elif category == CATEGORY_EXTERNAL_GUI:
            p["tool"] = self.edit_tool.text().strip()
            p["message"] = self.edit_prompt.text()
            p["style"] = "gostop" if step.type == "flash" else "yesno"
            if step.type == "flash":
                # A node 03 item carries all parameters; the legacy
                # fat/oobe slot must never overwrite it.
                if p.get("firmware_item_id"):
                    p.pop("slot", None)
                else:
                    p["slot"] = self.edit_slot.currentText()
            else:
                p.pop("slot", None)
        elif category in (CATEGORY_WIFI, CATEGORY_BLUETOOTH):
            text = getattr(self, self._rf_attr(category)).text().strip()
            if text:
                try:
                    rf = json.loads(text)
                except ValueError:
                    rf = None
                if isinstance(rf, dict):
                    p["fct_rf"] = rf
            elif step.type == "iperf" and category == CATEGORY_WIFI:
                p.setdefault("fct_wifi_iperf", {
                    "tool": "iperf3", "server_ip": "",
                    "min_mbps": 10.0, "duration": 10})
            else:
                p.setdefault("fct_rf", {})
            p.setdefault("tool_family",
                         "wifi" if category == CATEGORY_WIFI
                         else "bluetooth")
            if category == CATEGORY_WIFI and step.type == "iperf":
                p.setdefault("fct_wifi_iperf", {
                    "tool": "iperf3", "server_ip": "",
                    "min_mbps": 10.0, "duration": 10})
            else:
                rf = dict(p.get("fct_rf") or {})
                rf["mode"] = {"scan": "rssi_only", "ping": "full_stack",
                              "rssi": "rssi_only", "pair": "pair_connect",
                              "tone": "a2dp_sink"}.get(step.type,
                                                       "rssi_only")
                p["fct_rf"] = rf
        step.params = p
        # per-type visibility inside the active page
        if category == CATEGORY_OPERATION:
            self._pages[CATEGORY_OPERATION].layout().setRowVisible(
                self.edit_delay_ms, step.type == "delay")
        elif category == CATEGORY_CONSOLE:
            self._pages[CATEGORY_CONSOLE].layout().setRowVisible(
                self._command_box, step.type == "cli")
            self._pages[CATEGORY_CONSOLE].layout().setRowVisible(
                self.edit_setup_only, step.type in ("serial", "ssh"))
        elif category == CATEGORY_EXTERNAL_GUI:
            self._pages[CATEGORY_EXTERNAL_GUI].layout().setRowVisible(
                self.edit_slot,
                step.type == "flash" and not step.params.get(
                    "firmware_item_id"))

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
        if category == CATEGORY_CONSOLE and sub_type in ("serial", "ssh"):
            channel = self._default_channel_for(sub_type)
            if channel:
                step.channel = channel
        self._sequence.steps.append(step)
        self.content_changed.emit()
        self._render()
        self.table.setCurrentCell(len(self._sequence.steps) - 1, 0)

    # ------------------------------------------------ node 03 insertion
    def set_firmware_items(self, items) -> None:
        """Refresh node 03's item list; existing rows follow their id."""
        self._firmware_items = [copy.deepcopy(item) for item in items or []
                                if isinstance(item, dict)]
        by_id = {str(item.get("id") or ""): item
                 for item in self._firmware_items}
        for step in self._sequence.steps:
            params = dict(step.params or {})
            item_id = str(params.get("firmware_item_id") or "")
            if item_id and item_id in by_id:
                params["firmware_item"] = copy.deepcopy(by_id[item_id])
                step.params = params
        # A fresh sequence follows node 03's list order by default; an
        # existing sequence keeps its rows (only their snapshots refresh).
        if self._firmware_items and not any(
                (step.params or {}).get("firmware_item_id")
                for step in self._sequence.steps):
            if not self._sequence.steps:
                for item in self._firmware_items:
                    self._insert_flash(item, "after")
        self._render()

    def _insert_flash_dialog(self) -> None:
        from PySide6.QtWidgets import QInputDialog

        if not self._firmware_items:
            QMessageBox.information(
                self, "Insert Firmware Flash",
                "Node 03 has no firmware flash item.  Add one there first.")
            return
        labels = [f"{item.get('name') or '(unnamed)'} · "
                  f"{str(item.get('method') or 'cli').upper()}"
                  for item in self._firmware_items]
        choice, ok = QInputDialog.getItem(
            self, "Insert Firmware Flash", "Flash item:", labels, 0, False)
        if not ok or not choice:
            return
        index = labels.index(choice)
        box = QMessageBox(self)
        box.setWindowTitle("Insert Firmware Flash")
        box.setText(
            f"Insert “{self._firmware_items[index].get('name')}” "
            "before or after the selected FCT row?")
        before = box.addButton("Insert before this step",
                               QMessageBox.ButtonRole.AcceptRole)
        after = box.addButton("Insert after this step",
                              QMessageBox.ButtonRole.ActionRole)
        cancel = box.addButton("Cancel", QMessageBox.ButtonRole.RejectRole)
        box.exec()
        if box.clickedButton() is before:
            self._insert_flash(self._firmware_items[index], "before")
        elif box.clickedButton() is after:
            self._insert_flash(self._firmware_items[index], "after")

    def _insert_flash(self, item: dict, placement: str) -> None:
        """One 03 item -> one sequence row, before/after the selection."""
        name = str(item.get("name") or "Firmware")
        method = str(item.get("method") or "cli").lower()
        item_id = str(item.get("id") or "")
        if method == "gui":
            cli = item.get("cli") or {}
            gui = item.get("gui") or {}
            step = FctStep(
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
        else:
            cli = item.get("cli") or {}
            step = FctStep(
                name=f"Flash {name}", category=CATEGORY_CONSOLE,
                type="cli", channel="",
                timeout_s=float(cli.get("timeout_s") or 60.0),
                command=str(cli.get("command") or ""),
                expect_pass=list(cli.get("pass_keywords") or []),
                expect_fail=list(cli.get("fail_keywords") or []),
                resource="operator",
                params={
                    "firmware_item_id": item_id,
                    "firmware_item": copy.deepcopy(item),
                })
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
