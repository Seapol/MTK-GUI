# -*- coding: utf-8 -*-
"""Node 02 Parse nets — Qt panel (Power / Clock & GND / Other).

The node is the ICT classification + nominal step.  It never defines
limits, test methods or impedance thresholds.  Route A is editable
(Parse nets + Auto sort power nets); Route B / C are read-only previews.

``POWER IN`` and ``Test Point`` dropdowns expose only legal pin types.
A net without a legal point still shows 4-5 grey fallback pins as a
warning — no value is written and Lock & Next is never blocked.
"""
from __future__ import annotations

from PySide6.QtCore import QLineF, QPointF, QSize, QTimer, Qt, Signal
from PySide6.QtGui import (QColor, QFont, QFontMetrics, QIcon, QPainter,
                           QPen, QPixmap, QPolygonF, QStandardItemModel)
from PySide6.QtWidgets import (
    QAbstractItemView,
    QCheckBox,
    QComboBox,
    QDialog,
    QDialogButtonBox,
    QDoubleSpinBox,
    QFrame,
    QHBoxLayout,
    QHeaderView,
    QLabel,
    QListWidget,
    QListWidgetItem,
    QMenu,
    QPushButton,
    QSizePolicy,
    QSplitter,
    QStackedWidget,
    QTableWidget,
    QTableWidgetItem,
    QToolButton,
    QVBoxLayout,
    QWidget,
)

from mtkgui.ict.netparse import ParseNetsResult
from mtkgui.ict.netparse.model import (CATEGORY_GND, CATEGORY_OTHER,
                                       CATEGORY_POWER,
                                       CATEGORY_SE_CLOCK)
from mtkgui.ict.netparse.route_b import parse_results_sheet
from mtkgui.ict.netparse.route_c import parse_mtk_sheet
from mtkgui.gui.yamlbuild.parse_nets_v2 import (
    CLOCK_GND_COLUMNS, GREY_FALLBACK_PREFIXES, NA, OTHER_COLUMNS,
    POWER_COLUMNS, PRIMARY_INPUT_CHOICES, PRIMARY_INPUT_LABELS, ROUTE_A,
    ROUTE_B, ROUTE_C, TEST_POINT_PREFIXES, V2_CATEGORIES, V2ParseState,
    _is_power_in, _is_test_point, auto_sort_power, collapse_route_a,
    collapse_route_b, collapse_route_c)

ROUTE_B_OTHER_NOTE = ("Route B has no NET file, so no net can be enume"
                    "rated as Other")
#: M254b: the summary line's resting tooltip (a table selection replaces
#: it temporarily - see ``_update_selection_state``).
SUMMARY_TIP = ("Tip: totals of the current parse; 'no parse yet' means this "
               "route has not imported anything.")

_ARROW_COLOR = "#33455a"
_ARROW_DISABLED_COLOR = "#9aa7b4"
_LEFT_CATEGORIES = (CATEGORY_POWER, CATEGORY_SE_CLOCK, CATEGORY_GND)


def _arrow_icon(up: bool, color: str = _ARROW_COLOR, size: int = 20) -> QIcon:
    icon = QIcon()
    for mode, shade in ((QIcon.Mode.Normal, color),
                        (QIcon.Mode.Disabled, _ARROW_DISABLED_COLOR)):
        for scale in (1, 2):
            pixels = QPixmap(size * scale, size * scale)
            pixels.fill(Qt.GlobalColor.transparent)
            pixels.setDevicePixelRatio(scale)
            painter = QPainter(pixels)
            painter.setRenderHint(QPainter.RenderHint.Antialiasing)
            s = size * scale
            pen = QPen(QColor(shade))
            pen.setWidthF(max(2.6, s / 7.0))
            pen.setCapStyle(Qt.PenCapStyle.FlatCap)
            pen.setJoinStyle(Qt.PenJoinStyle.MiterJoin)
            painter.setPen(pen)
            painter.setBrush(QColor(shade))
            head_h, head_w = s * 0.34, s * 0.30
            if up:
                tip, base = s * 0.10, s * 0.10 + head_h
                tail = s * 0.86
            else:
                tip, base = s * 0.90, s * 0.90 - head_h
                tail = s * 0.14
            painter.drawLine(QLineF(s / 2, tail, s / 2, base))
            painter.drawPolygon(QPolygonF([
                QPointF(s / 2, tip), QPointF(s / 2 - head_w / 2, base),
                QPointF(s / 2 + head_w / 2, base)]))
            painter.end()
            icon.addPixmap(pixels, mode)
    return icon


class PowerInDialog(QDialog):
    """Multi-point POWER IN editor: check every legal inlet pin."""

    def __init__(self, pins: list[str], selected: str,
                 parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.setWindowTitle("POWER IN — multiple pins")
        lay = QVBoxLayout(self)
        info = QLabel(
            "Only Connector / Jumper / Test Point / CP pins are selectable. "
            "Grey entries are R / C / L / IC pins and cannot be chosen.")
        info.setObjectName("muted")
        info.setWordWrap(True)
        lay.addWidget(info)
        self.list = QListWidget()
        chosen = {p.strip() for p in str(selected or "").split(",")
                  if p.strip()}
        for pin in pins:
            entry = QListWidgetItem(pin)
            entry.setFlags(entry.flags() | Qt.ItemFlag.ItemIsUserCheckable)
            entry.setCheckState(
                Qt.CheckState.Checked if pin in chosen
                else Qt.CheckState.Unchecked)
            self.list.addItem(entry)
        if not pins:
            for pin in ("R12.1", "C34.2", "L5.1", "U7.3", "D2.1"):
                entry = QListWidgetItem(f"{pin} (not selectable)")
                entry.setFlags(Qt.ItemFlag.NoItemFlags)
                entry.setForeground(QColor("#9aa7b4"))
                self.list.addItem(entry)
        lay.addWidget(self.list, 1)
        buttons = QDialogButtonBox(
            QDialogButtonBox.StandardButton.Ok
            | QDialogButtonBox.StandardButton.Cancel)
        buttons.accepted.connect(self.accept)
        buttons.rejected.connect(self.reject)
        lay.addWidget(buttons)

    def selected(self) -> str:
        pins = []
        for index in range(self.list.count()):
            entry = self.list.item(index)
            if entry.flags() & Qt.ItemFlag.ItemIsUserCheckable and \
                    entry.checkState() == Qt.CheckState.Checked:
                pins.append(entry.text())
        return ", ".join(pins) if pins else NA


class ParseNetsV2Panel(QWidget):
    """Node 02: Power / Clock & GND / Other with advisory warnings."""

    content_changed = Signal()
    parse_requested = Signal()
    task_log = Signal(str, str)
    spf_override_changed = Signal(bool)

    PREFERRED_DIALOG_SIZE = (1700, 900)
    MINIMUM_DIALOG_SIZE = (1560, 780)
    POWER_MINIMUMS = (150, 84, 84, 78, 88, 120)
    CLOCK_MINIMUMS = (150, 96, 84, 78, 88)
    OTHER_MINIMUMS = (180, 120, 100)
    RAIL_WIDTH = 46
    BUTTON_SIZE = (42, 34)

    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self._state = V2ParseState()
        self._overrides: dict[str, str] = {}
        self._spf_note = ""
        self._route_label = "ICT source: Route A · SPF + NET + BoM"
        self._move_line = ""
        self._loading = False
        self._fit_timer = QTimer(self)
        self._fit_timer.setSingleShot(True)
        self._fit_timer.timeout.connect(self._fit_columns)

        lay = QVBoxLayout(self)
        lay.setContentsMargins(0, 0, 0, 0)
        lay.setSpacing(6)
        self.setMinimumWidth(980)

        top = QHBoxLayout()
        self.btn_parse = QPushButton("Parse nets")
        self.btn_parse.setObjectName("parseNetsButton")
        self.btn_parse.setToolTip(
            "Tip: re-read the NET file recorded in node 01 and refill the "
            "tables (Route A only).")
        self.btn_parse.clicked.connect(self.parse_requested.emit)
        self.btn_auto_sort = QPushButton("Auto sort power nets")
        self.btn_auto_sort.setToolTip(
            "Tip: sort the POWER block by the schematic power tree "
            "(input → DCDC/LDO → chip rails); manual moves still work.")
        self.btn_auto_sort.clicked.connect(self._auto_sort)
        top.addWidget(self.btn_parse)
        top.addWidget(self.btn_auto_sort)
        top.addStretch(1)
        lay.addLayout(top)
        self.lbl_source = QLabel(self._route_label)
        self.lbl_source.setObjectName("muted")
        lay.addWidget(self.lbl_source)
        self.lbl_source.setToolTip(
            "Tip: which node-01 import route produced these tables.")

        self.splitter = QSplitter(Qt.Orientation.Horizontal)
        self.splitter.setChildrenCollapsible(False)

        left = QSplitter(Qt.Orientation.Vertical)
        left.setChildrenCollapsible(False)
        self.table = self._make_table(POWER_COLUMNS, self.POWER_MINIMUMS)
        self.table_clock = self._make_table(
            CLOCK_GND_COLUMNS, self.CLOCK_MINIMUMS)
        (self._pane_power, self.empty_power,
         self.lbl_power) = self._make_pane(
            self.table, "Power · 0 nets", "No power nets")
        (self._pane_clock, self.empty_clock,
         self.lbl_clock) = self._make_pane(
            self.table_clock, "Clock & GND · 0 nets", "No clock / GND nets")
        left.addWidget(self._pane_power)
        left.addWidget(self._pane_clock)
        left.setStretchFactor(0, 3)
        left.setStretchFactor(1, 2)

        self.table_other = self._make_table(OTHER_COLUMNS,
                                            self.OTHER_MINIMUMS)
        (self._pane_other, self.empty_other,
         self.lbl_other) = self._make_pane(
            self.table_other, "Other · 0 nets", "No other nets")
        self.lbl_other_note = QLabel("")
        self.lbl_other_note.setObjectName("muted")
        self.lbl_other_note.setWordWrap(True)
        self._pane_other.layout().addWidget(self.lbl_other_note)
        self._pane_other.layout().setStretch(1, 1)

        self._pane_left = left
        self._pane_right = self._pane_other
        self.SPLITTER_STRETCH = (1, 0, 1)
        self.lbl_power.setToolTip(
            "Tip: power rails - node 05 builds one R-GND test per row.")
        self.lbl_clock.setToolTip(
            "Tip: single-ended clocks and GND nets.")
        self.lbl_other.setToolTip(
            "Tip: nets the parser could not classify.")
        self.table.setToolTip(
            "Tip: pick the test point and POWER IN from the dropdowns in "
            "each row.")
        self.table_clock.setToolTip(
            "Tip: the nominal clock value seeds the frequency limits in "
            "node 05.")
        self.table_other.setToolTip(
            "Tip: move a row into Power / Clock with the arrows on the "
            "right; nothing here is tested automatically.")

        self.rail = self._make_rail()
        self.splitter.addWidget(left)
        self.splitter.addWidget(self.rail)
        self.splitter.addWidget(self._pane_other)
        self.splitter.setStretchFactor(0, 1)
        self.splitter.setStretchFactor(1, 0)
        self.splitter.setStretchFactor(2, 1)
        # M254b-fix: the Other column carries the long evidence text, so
        # the starting split leans 45/55 towards it; the stretch factors
        # stay symmetric (the operator can still trade width either way).
        self.splitter.setSizes([660, 46, 800])
        for index in range(3):
            self.splitter.setCollapsible(index, False)
        self.splitter.splitterMoved.connect(lambda *_: self._fit_columns())
        lay.addWidget(self.splitter, 1)

        self.lbl_summary = QLabel("no parse yet")
        self.lbl_summary.setObjectName("muted")
        self.lbl_summary.setWordWrap(True)
        self.lbl_summary.setToolTip(SUMMARY_TIP)
        lay.addWidget(self.lbl_summary)
        self.chk_spf_override = QCheckBox(
            "Keep auto-generated nets testable")
        self.chk_spf_override.setToolTip(
            "Tip: keep Allegro auto-generated nets testable instead of "
            "locking them Do Not Test (spf_check_override in the YAML).")
        self.chk_spf_override.toggled.connect(self.spf_override_changed.emit)
        lay.addWidget(self.chk_spf_override)

        for table in (self.table, self.table_clock, self.table_other):
            table.itemSelectionChanged.connect(self._update_selection_state)
        self._render()

    # ------------------------------------------------------------- table
    def resizeEvent(self, event) -> None:  # noqa: N802
        super().resizeEvent(event)
        self._fit_columns()

    def showEvent(self, event) -> None:  # noqa: N802
        super().showEvent(event)
        self._fit_timer.start(0)

    def _fit_columns(self) -> None:
        for table, columns, minimums in (
                (self.table, POWER_COLUMNS, self.POWER_MINIMUMS),
                (self.table_clock, CLOCK_GND_COLUMNS, self.CLOCK_MINIMUMS),
                (self.table_other, OTHER_COLUMNS, self.OTHER_MINIMUMS)):
            viewport = table.viewport().width()
            if viewport <= 0:
                continue
            metrics = QFontMetrics(table.horizontalHeader().font())
            widths = [max(metrics.horizontalAdvance(column) + 10,
                          minimums[index])
                      for index, column in enumerate(columns)]
            total = sum(widths)
            if viewport > total:
                widths[0] += viewport - total
            for column, width in enumerate(widths):
                table.setColumnWidth(column, width)

    def _make_pane(self, table: QTableWidget, title: str,
                   empty_text: str):
        pane = QWidget()
        box = QVBoxLayout(pane)
        box.setContentsMargins(0, 0, 0, 0)
        box.setSpacing(4)
        label = QLabel(title, pane)
        label.setObjectName("strong")
        box.addWidget(label)
        # M254b: the table (frame + column header) is ALWAYS the visible
        # widget.  The former QStackedWidget swapped the whole table for
        # a centred grey line, so an empty category looked like a broken
        # panel instead of an empty table.  The hint is now one line
        # under the still-visible empty table.
        box.addWidget(table, 1)
        empty = QLabel(empty_text, pane)
        empty.setObjectName("muted")
        empty.setWordWrap(True)
        box.addWidget(empty)
        return pane, empty, label

    def _make_rail(self) -> QWidget:
        rail = QFrame(self)
        rail.setObjectName("moveRail")
        rail.setAttribute(Qt.WidgetAttribute.WA_StyledBackground, True)
        rail.setFixedWidth(self.RAIL_WIDTH)
        rail.setStyleSheet(
            "QFrame#moveRail { border: 1px solid #e2e6ec;"
            " border-radius: 8px; background: #fafbfc; }"
            "QToolButton { border: 1px solid #c7cdd6; border-radius: 6px;"
            " background: #ffffff; }"
            "QToolButton:hover { background: #f4f6f9; }"
            "QToolButton:disabled { color: #9aa7b4; }")
        box = QVBoxLayout(rail)
        box.setContentsMargins(2, 8, 2, 8)
        box.setSpacing(12)
        self.btn_up = self._move_button(True, "", "Move selected net up")
        self.btn_down = self._move_button(False, "", "Move selected net down")
        self.btn_up.clicked.connect(lambda: self._move(-1))
        self.btn_down.clicked.connect(lambda: self._move(+1))
        box.addStretch(1)
        box.addWidget(self.btn_up)
        box.addWidget(self.btn_down)
        box.addStretch(1)
        return rail

    def _move_button(self, up: bool, text: str, tip: str) -> QToolButton:
        button = QToolButton(self)
        button.setObjectName("moveRowUp" if up else "moveRowDown")
        button.setText(text)
        button.setToolTip(tip)
        button.setAccessibleName(tip)
        button.setFixedSize(*self.BUTTON_SIZE)
        button.setEnabled(False)
        button.setIcon(_arrow_icon(up=up, size=18))
        button.setIconSize(QSize(18, 18))
        button.setToolButtonStyle(
            Qt.ToolButtonStyle.ToolButtonTextBesideIcon)
        return button

    def _make_table(self, columns, minimums) -> QTableWidget:
        table = QTableWidget(0, len(columns))
        # M254b: QSS hook - the frame stays visible in every theme, also
        # for a category with zero rows.
        table.setObjectName("netsTable")
        table.setHorizontalHeaderLabels(list(columns))
        header = table.horizontalHeader()
        header.setSectionResizeMode(QHeaderView.ResizeMode.Interactive)
        header.setStretchLastSection(False)
        table.setEditTriggers(QAbstractItemView.EditTrigger.NoEditTriggers)
        table.setSizePolicy(QSizePolicy.Policy.Expanding,
                            QSizePolicy.Policy.Expanding)
        table.setMinimumHeight(220)
        table.setMinimumWidth(300)
        table.setHorizontalScrollBarPolicy(
            Qt.ScrollBarPolicy.ScrollBarAsNeeded)
        table.setTextElideMode(Qt.TextElideMode.ElideRight)
        table.setStyleSheet(
            "QHeaderView::section { padding: 4px 6px; }"
            "QTableWidget::item { padding: 2px 4px; }")
        cell_font = QFont(table.font())
        cell_font.setPixelSize(13)
        table.setFont(cell_font)
        header_font = QFont(cell_font)
        header_font.setPixelSize(12)
        header_font.setBold(True)
        table.horizontalHeader().setFont(header_font)
        table.verticalHeader().setVisible(False)
        table.setColumnWidth(0, minimums[0])
        return table

    # ----------------------------------------------------------- loading
    def set_route_label(self, text: str) -> None:
        """Show which 01 route is the source of this table."""
        self._route_label = str(text or self._route_label)
        self.lbl_source.setText(self._route_label)

    def load_route_a(self, result: ParseNetsResult) -> None:
        self._state = collapse_route_a(result)
        self._overrides = {}
        self._spf_note = ""
        self._render()

    def load_route_b(self, path: str) -> tuple[bool, str]:
        try:
            result = parse_results_sheet(path)
        except ValueError as exc:
            return False, str(exc)
        if not result.validation_ok:
            for check in result.checks:
                if not check.ok:
                    detail = f" ({check.detail})" if check.detail else ""
                    self.task_log.emit(
                        "ERROR", f"Route B validation: {check.name}{detail}")
            return False, result.validation_error
        for check in result.checks:
            if check.ok:
                self.task_log.emit(
                    "INFO", f"Route B validation: {check.name}")
        self._state = collapse_route_b(result)
        self._overrides = {}
        self._spf_note = ""
        self._render()
        return True, ""

    def load_route_c(self, path: str) -> tuple[bool, str]:
        try:
            result = parse_mtk_sheet(path)
        except ValueError as exc:
            return False, str(exc)
        self._state = collapse_route_c(result)
        self._overrides = {}
        self._spf_note = ""
        self._render()
        return True, ""

    def set_state(self, state: V2ParseState) -> None:
        self._state = state
        self._overrides = {}
        self._spf_note = ""
        self._render()

    def state(self) -> V2ParseState:
        return self._state

    def refresh(self) -> None:
        """Public re-render after a caller edits a row in place."""
        self._render()

    def note_parsed_on_lock(self) -> None:
        text = self.lbl_summary.text()
        if "parsed on node 01 lock" not in text:
            self.lbl_summary.setText(text + " · parsed on node 01 lock")

    # -------------------------------------------------- SPF override
    def spf_override(self) -> bool:
        return self.chk_spf_override.isChecked()

    def set_spf_override(self, checked: bool) -> None:
        self.chk_spf_override.blockSignals(True)
        try:
            self.chk_spf_override.setChecked(bool(checked))
        finally:
            self.chk_spf_override.blockSignals(False)

    def note_spf_check(self, count: int, kept: bool = False) -> None:
        if kept:
            self._spf_note = (f" · SPF check: {count} auto-generated nets "
                              "kept testable (override)")
        else:
            self._spf_note = (f" · SPF check: {count} auto-generated nets "
                              "set Do Not Test")
        self._render()

    # ------------------------------------------------------------- gate
    def validate(self) -> tuple[bool, str]:
        if self._state.route == ROUTE_A and not self._state.rows:
            return False, "Parse found no nets — press Parse nets first"
        if self._state.gate_ok:
            return True, ""
        return False, self._state.gate_error

    # ----------------------------------------------------------- helpers
    def _visible_category(self, row) -> str:
        if self._state.route == ROUTE_A:
            return self._overrides.get(row.name, row.category)
        return row.category

    def _left_rows(self):
        return [r for r in self._state.rows
                if self._visible_category(r) in _LEFT_CATEGORIES]

    def _other_rows(self):
        return [r for r in self._state.rows
                if self._visible_category(r) == CATEGORY_OTHER]

    def _render(self) -> None:
        self._loading = True
        try:
            left = self._left_rows()
            other = self._other_rows()
            power = [r for r in left if self._visible_category(r)
                     == CATEGORY_POWER]
            clock = [r for r in left if self._visible_category(r)
                     in (CATEGORY_SE_CLOCK, CATEGORY_GND)]
            self._fill_power(power)
            self._fill_clock(clock)
            self._fill_other(other)
            self.lbl_power.setText(f"Power · {len(power)} nets")
            self.lbl_clock.setText(
                f"Clock & GND · {len(clock)} nets")
            self.lbl_other.setText(f"Other · {len(other)} nets")
            # M254b: the empty hint is a line, the table never goes away
            self.empty_power.setVisible(not power)
            self.empty_clock.setVisible(not clock)
            self.empty_other.setVisible(not other)
            read_only = self._state.route in (ROUTE_B, ROUTE_C)
            self.table_other.setEnabled(self._state.route == ROUTE_A)
            self.btn_parse.setVisible(self._state.route == ROUTE_A)
            self.btn_auto_sort.setVisible(self._state.route == ROUTE_A)
            self.chk_spf_override.setVisible(self._state.route == ROUTE_A)
            self.lbl_other_note.setText(
                ROUTE_B_OTHER_NOTE if self._state.route == ROUTE_B else
                ("Route C is the applied MTK sheet — only limits can be "
                 "edited, on node 05" if self._state.route == ROUTE_C
                 else ""))
            self.lbl_other_note.setVisible(self._state.route != ROUTE_A)
            status = self._state.summary() + self._spf_note
            if (self._state.route == ROUTE_B and self._state.gate_error
                    and self._state.rows):
                # Route B imports the minimum common set; the operator
                # must see how many rows were dropped and why.
                status += " · " + self._state.gate_error
            self.lbl_summary.setText(
                status if self._state.rows else "no parse yet")
            if self._move_line:
                self.lbl_summary.setText(self.lbl_summary.text()
                                         + " · " + self._move_line)
            self._update_selection_state()
            self._fit_columns()
        finally:
            self._loading = False
        self._fit_timer.start(0)

    @staticmethod
    def _display(value) -> str:
        text = str(value or "").strip()
        return "—" if text in ("", NA) else text

    @staticmethod
    def _tooltip(value) -> str:
        text = str(value or "").strip()
        if text in ("", NA):
            return "Not available in this parse route"
        return text

    def _style_row(self, table, index: int, row) -> None:
        if not row.warnings:
            return
        for column in range(table.columnCount()):
            cell = table.item(index, column)
            if cell is not None:
                cell.setBackground(QColor("#fdecea"))
                cell.setToolTip(row.warning_text())
            widget = table.cellWidget(index, column)
            if widget is not None:
                widget.setStyleSheet(
                    widget.styleSheet() + "\nbackground-color: #fdecea;")
                widget.setToolTip(row.warning_text())
        first = table.item(index, 0)
        if first is not None:
            first.setText("! " + first.text())
            first.setForeground(QColor("#b3261e"))

    def _add_item(self, table, index: int, column: int, text: str,
                  row) -> QTableWidgetItem:
        item = QTableWidgetItem(self._display(text))
        item.setFlags(item.flags() & ~Qt.ItemFlag.ItemIsEditable)
        item.setToolTip(row.warning_text() or self._tooltip(text))
        table.setItem(index, column, item)
        return item

    def _fill_power(self, rows) -> None:
        self._clear_widgets(self.table)
        self.table.setRowCount(len(rows))
        read_only = self._state.route in (ROUTE_B, ROUTE_C)
        for index, row in enumerate(rows):
            self._add_item(self.table, index, 0, row.name, row)
            self._add_item(self.table, index, 1, row.tree_position, row)
            if read_only:
                self._add_item(self.table, index, 2, row.test_point, row)
                self._add_item(self.table, index, 3, row.nominal, row)
            else:
                self._test_point_cell(self.table, index, row, 2)
                self._nominal_cell(self.table, index, row, 3)
            self._add_item(self.table, index, 4, row.evidence, row)
            if read_only:
                self._add_item(self.table, index, 5, row.power_in, row)
            else:
                self._power_in_cell(self.table, index, row, 5)
            self._style_row(self.table, index, row)

    def _fill_clock(self, rows) -> None:
        self._clear_widgets(self.table_clock)
        self.table_clock.setRowCount(len(rows))
        read_only = self._state.route in (ROUTE_B, ROUTE_C)
        for index, row in enumerate(rows):
            self._add_item(self.table_clock, index, 0, row.name, row)
            self._add_item(self.table_clock, index, 1,
                           self._visible_category(row), row)
            if read_only:
                self._add_item(self.table_clock, index, 2, row.test_point,
                               row)
                self._add_item(self.table_clock, index, 3, row.nominal, row)
            else:
                self._test_point_cell(self.table_clock, index, row, 2)
                self._nominal_cell(self.table_clock, index, row, 3,
                                   frequency=row.category
                                   == CATEGORY_SE_CLOCK)
            self._add_item(self.table_clock, index, 4, row.evidence, row)
            self._style_row(self.table_clock, index, row)

    def _fill_other(self, rows) -> None:
        self._clear_widgets(self.table_other)
        self.table_other.setRowCount(len(rows))
        for index, row in enumerate(rows):
            self._add_item(self.table_other, index, 0, row.name, row)
            self._add_item(self.table_other, index, 1, row.category, row)
            self._add_item(self.table_other, index, 2, row.evidence, row)
            self._style_row(self.table_other, index, row)

    @staticmethod
    def _clear_widgets(table) -> None:
        for r in range(table.rowCount()):
            for c in range(table.columnCount()):
                old = table.cellWidget(r, c)
                if old is not None:
                    table.removeCellWidget(r, c)
                    old.hide()
                    old.deleteLater()

    # ------------------------------------------------------------- cells
    def _pin_options(self, row, legal: list[str], prefixes,
                     fallback_prefixes=None) -> tuple[list[str], list[str]]:
        if legal:
            return list(legal), []
        fallback = fallback_prefixes or GREY_FALLBACK_PREFIXES
        grey = [m for m in row.members
                if any(str(m).upper().startswith(p) for p in fallback)
                and not any(str(m).upper().startswith(p)
                           for p in TEST_POINT_PREFIXES)]
        return [], grey[:5]

    def _test_point_cell(self, table, index: int, row, column: int) -> None:
        combo = QComboBox()
        combo.setInsertPolicy(QComboBox.NoInsert)
        combo.setSizeAdjustPolicy(
            QComboBox.SizeAdjustPolicy.AdjustToContents)
        combo.setStyleSheet(
            "QComboBox { padding: 0px 2px; }"
            "QComboBox::drop-down { width: 14px; }")
        model = QStandardItemModel(combo)
        model.appendRow(self._combo_item("NA"))
        legal = list(row.test_point_pins)
        current_point = str(row.test_point or NA)
        if current_point not in (NA, "") and \
                _is_test_point(current_point) and \
                current_point not in legal:
            legal.insert(0, current_point)
        legal, grey = self._pin_options(
            row, legal, TEST_POINT_PREFIXES,
            ("J", "JP", "SJ", "P", "R", "C", "L", "U", "D", "Q", "Y"))
        for pin in legal:
            model.appendRow(self._combo_item(pin))
        for pin in grey:
            entry = self._combo_item(f"{pin} (not selectable)")
            entry.setEnabled(False)
            model.appendRow(entry)
        combo.setModel(model)
        current = str(row.test_point or NA)
        combo.setCurrentText(current if current in legal else "NA")
        if grey:
            combo.setToolTip(
                "No TP / CP on this net.  R / C / L / IC pins are listed "
                "grey as a warning; choose NA or add a test point.")
        combo.currentTextChanged.connect(
            lambda value, name=row.name: self._on_test_point(name, value))
        table.setCellWidget(index, column, combo)

    def _nominal_cell(self, table, index: int, row, column: int,
                      frequency: bool = False) -> None:
        spin = QDoubleSpinBox()
        spin.setDecimals(3)
        spin.setRange(0.0, 99999.0)
        spin.setSingleStep(0.001)
        spin.setSpecialValueText("—")
        spin.setSuffix(" kHz" if frequency else " V")
        spin.setStyleSheet("QDoubleSpinBox { padding: 0px 2px; }")
        value = self._number(row.nominal)
        spin.setValue(value)
        spin.valueChanged.connect(
            lambda number, name=row.name, f=frequency:
                self._on_nominal(name, number, f))
        table.setCellWidget(index, column, spin)

    def _power_in_cell(self, table, index: int, row, column: int) -> None:
        combo = QComboBox()
        combo.setInsertPolicy(QComboBox.NoInsert)
        combo.setSizeAdjustPolicy(
            QComboBox.SizeAdjustPolicy.AdjustToContents)
        combo.setStyleSheet(
            "QComboBox { padding: 0px 2px; }"
            "QComboBox::drop-down { width: 14px; }")
        model = QStandardItemModel(combo)
        model.appendRow(self._combo_item("NA"))
        legal = list(row.power_in_pins)
        current_pin = str(row.power_in or NA)
        if (current_pin not in (NA, "") and "," not in current_pin
                and _is_power_in(current_pin)
                and current_pin not in legal):
            legal.insert(0, current_pin)
        legal, grey = self._pin_options(row, legal,
                                        ("J", "JP", "SJ", "P", "TP", "CP"))
        for pin in legal:
            model.appendRow(self._combo_item(pin))
        if legal:
            model.appendRow(self._combo_item("Multi-point input…"))
        current = str(row.power_in or NA)
        multi_display = ""
        if "," in current:
            multi_display = current.split(",")[0].strip() + " …"
            model.appendRow(self._combo_item(multi_display))
        for pin in grey:
            entry = self._combo_item(f"{pin} (not selectable)")
            entry.setEnabled(False)
            model.appendRow(entry)
        combo.setModel(model)
        if multi_display:
            combo.setCurrentText(multi_display)
            combo.setToolTip(current)
        else:
            combo.setCurrentText(current if current in legal else "NA")
        combo.currentTextChanged.connect(
            lambda value, name=row.name, r=row:
                self._on_power_in(name, value, r))
        table.setCellWidget(index, column, combo)

    @staticmethod
    def _combo_item(text: str):
        from PySide6.QtGui import QStandardItem
        item = QStandardItem(text)
        item.setEditable(False)
        return item

    @staticmethod
    def _number(text) -> float:
        import re
        match = re.search(r"(\d+(?:\.\d+)?)", str(text or ""))
        return float(match.group(1)) if match else 0.0

    def _on_test_point(self, name: str, value: str) -> None:
        if self._loading:
            return
        if value.startswith("NA"):
            value = NA
        for row in self._state.rows:
            if row.name == name:
                row.test_point = value
                row.warnings = [w for w in row.warnings
                                if not w.startswith("no test point")]
                break
        self.content_changed.emit()
        self._render()

    def _on_nominal(self, name: str, value: float, frequency: bool) -> None:
        if self._loading:
            return
        text = (f"{value:.3f} kHz" if frequency else f"{value:.3f} V") \
            if value > 0 else NA
        for row in self._state.rows:
            if row.name == name:
                row.nominal = text
                row.warnings = [w for w in row.warnings
                                if w != "nominal missing"]
                break
        self.content_changed.emit()

    def _on_power_in(self, name: str, value: str, row) -> None:
        if self._loading:
            return
        if value.endswith(" …") and "Multi-point" not in value:
            return
        if value == "Multi-point input…":
            dialog = PowerInDialog(row.power_in_pins, row.power_in, self)
            if dialog.exec() == QDialog.DialogCode.Accepted:
                row.power_in = dialog.selected()
        elif value.startswith("NA"):
            row.power_in = NA
        elif "not selectable" not in value:
            row.power_in = value
        row.warnings = [w for w in row.warnings
                        if not w.startswith("no POWER IN")]
        self.content_changed.emit()
        self._render()

    # -------------------------------------------------------------- move
    def _current_rows(self):
        if self.table.currentRow() >= 0:
            return self._left_rows(), self.table
        if self.table_clock.currentRow() >= 0:
            return ([r for r in self._left_rows()
                     if self._visible_category(r) in (CATEGORY_SE_CLOCK,
                                                     CATEGORY_GND)],
                    self.table_clock)
        if self.table_other.currentRow() >= 0:
            return self._other_rows(), self.table_other
        return [], None

    def _update_selection_state(self) -> None:
        rows, table = self._current_rows()
        index = table.currentRow() if table is not None else -1
        enabled = (self._state.route == ROUTE_A and 0 <= index < len(rows)
                   and len(rows) > 1)
        self.btn_up.setEnabled(enabled)
        self.btn_down.setEnabled(enabled)
        if 0 <= index < len(rows):
            self.lbl_summary.setToolTip(
                f"Tip: selected {rows[index].name} "
                f"({self._visible_category(rows[index])}).")
        else:
            self.lbl_summary.setToolTip(SUMMARY_TIP)

    def _move(self, delta: int) -> None:
        rows, table = self._current_rows()
        index = table.currentRow() if table is not None else -1
        if not (0 <= index + delta < len(rows)):
            return
        row = rows[index]
        other = rows[index + delta]
        all_names = [r.name for r in self._state.rows]
        a, b = all_names.index(row.name), all_names.index(other.name)
        self._state.rows[a], self._state.rows[b] = \
            self._state.rows[b], self._state.rows[a]
        self._move_line = f"manual order: {row.name} ↔ {other.name}"
        self.content_changed.emit()
        self._render()
        table.setCurrentCell(index + delta, 0)

    def _auto_sort(self) -> None:
        if not auto_sort_power(self._state):
            return
        self._move_line = "power block sorted by schematic tree"
        self.content_changed.emit()
        self._render()

    # -------------------------------------- legacy primary declarations
    def set_primary_suggestions(self, suggestions) -> None:
        """Compatibility no-op: node 02 no longer has 1/2/3 slots."""
        _ = suggestions

    def apply_primary_inputs(self, mapping) -> None:
        """Compatibility: restore legacy slots without touching POWER IN."""
        from mtkgui.gui.yamlbuild.primary_inputs import (
            normalize_primary_inputs)
        declared = normalize_primary_inputs(mapping)
        by_net = {net: slot for slot, net in declared.items()}
        for row in self._state.rows:
            row.primary_input = int(by_net.get(row.name, 0) or 0)
        self._render()

    def declared_primary_inputs(self) -> dict[int, str]:
        return {int(row.primary_input): row.name
                for row in self._state.rows
                if int(getattr(row, "primary_input", 0) or 0) in (1, 2, 3)}

    def _refresh_primary_label(self) -> None:
        return None
