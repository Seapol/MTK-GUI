# -*- coding: utf-8 -*-
"""v2 node 02 Parse nets — Qt panel (two tables, four classes).

Qt skin over :mod:`mtkgui.gui.yamlbuild.parse_nets_v2`.  The panel is
read-only about the data it shows: it hosts the four-class collapse for
both routes, moves rows between the two tables on a Category change, and
exposes ``validate()`` so the wizard can block ``[Next >]`` when the
Route B impedance/voltage consistency gate fails.
"""
from __future__ import annotations

from PySide6.QtCore import QLineF, QPointF, QSize, QTimer, Qt, Signal
from PySide6.QtGui import (QColor, QFont, QFontMetrics, QIcon, QPainter,
                           QPen, QPixmap, QPolygonF)
from PySide6.QtWidgets import (
    QAbstractItemView,
    QCheckBox,
    QComboBox,
    QFrame,
    QHBoxLayout,
    QHeaderView,
    QLabel,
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
    NA, PRIMARY_INPUT_CHOICES, PRIMARY_INPUT_LABELS, ROUTE_A, ROUTE_B,
    ROUTE_C, V2_COLUMNS, V2_CATEGORIES, V2ParseState, collapse_route_a,
    collapse_route_b, collapse_route_c)

#: categories shown in the LEFT table (Parsed Nets)
_LEFT_CATEGORIES = (CATEGORY_POWER, CATEGORY_SE_CLOCK, CATEGORY_GND)

#: arrow colours - the buttons sit on the panel background, not on a
#: filled blue bar, so they need a dark glyph
_ARROW_COLOR = "#33455a"


#: disabled arrow colour - a disabled move must not look active
_ARROW_DISABLED_COLOR = "#9aa7b4"


def _arrow_icon(up: bool, color: str = _ARROW_COLOR,
                size: int = 20) -> QIcon:
    """One drawn arrow (stem + head) at *size* px.

    M163-D2: the geometry below is written in Qt's y-down space, so the
    old painter flip (``translate(0, s); scale(1, -1)``) rendered every
    arrow upside down - "Move up" showed a down arrow.  No flip now:
    ``up`` puts the head at the top, ``down`` mirrors it.
    """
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
            head = QPolygonF([QPointF(s / 2, tip),
                              QPointF(s / 2 - head_w / 2, base),
                              QPointF(s / 2 + head_w / 2, base)])
            painter.drawPolygon(head)
            painter.end()
            icon.addPixmap(pixels, mode)
    return icon


#: Route B right-table note (§3.3)
ROUTE_B_OTHER_NOTE = (
    "Route B has no net file, so no net can be enumerated as Other")


class ParseNetsV2Panel(QWidget):
    """Node 02 panel: Parsed Nets + Other Nets with the shared schema."""

    content_changed = Signal()
    #: v2-12a: the operator asked to run a Route A parse from the raw NET text
    parse_requested = Signal()
    #: M172: (level, message) Event-Log mirror for the SPF checks
    task_log = Signal(str, str)
    #: M172: the "Keep auto-generated nets testable" override changed
    spf_override_changed = Signal(bool)

    #: M169: the two-table window (default) and its floor; the wizard
    #: clamps both to 90 % of the available screen.  M175: the eighth
    #: column raises the readable minimum to 738 px per table + the
    #: 132 px rail, so 1500 would raise a horizontal bar.
    PREFERRED_DIALOG_SIZE = (1700, 900)
    MINIMUM_DIALOG_SIZE = (1560, 780)

    #: M169 §2: per-column readable minimums (header + 10 is enforced
    #: on top of these); only the net name stretches
    COLUMN_MINIMUMS = (150, 96, 96, 84, 66, 70, 76, 100)

    #: M169 §3: rail / button geometry
    RAIL_WIDTH = 132
    BUTTON_SIZE = (128, 38)
    #: equal stretch for the two tables, none for the fixed rail
    SPLITTER_STRETCH = (1, 0, 1)

    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self._state = V2ParseState()
        # user category overrides (Route A only) - a change moves the
        # row between the two tables
        self._overrides: dict[str, str] = {}
        #: M172: the SPF-check summary suffix ("" before a check ran)
        self._spf_note = ""
        #: M175: suggestions are hints only - never assigned to a row
        self._primary_suggestions: list[dict] = []
        #: M175: the last exclusivity move ("Primary Input 1 moved ...")
        self._primary_move = ""

        lay = QVBoxLayout(self)
        lay.setContentsMargins(0, 0, 0, 0)
        # M169: the splitter trades width, so the panel no longer needs a
        # 1320 px floor; the tables scroll below the column plan instead.
        self.setMinimumWidth(900)

        # ------------------------------------------ parse control
        # M155: the toolbar keeps one button.  "Re-parse" implied the
        # tables were already filled and only needed refreshing, which is
        # not what the operator sees on a fresh node; the button reads
        # "Parse nets" and the progress dialog reports what it is doing.
        top_row = QHBoxLayout()
        self.btn_parse = QPushButton("Parse nets")
        self.btn_parse.setObjectName("parseNetsButton")
        self.btn_parse.setToolTip(
            "Reads the NET file recorded in 01 Design Input and fills both "
            "tables.  It also runs automatically when 01 locks.")
        self.btn_parse.clicked.connect(self.parse_requested.emit)
        top_row.addWidget(self.btn_parse)
        top_row.addStretch(1)
        lay.addLayout(top_row)

        # ------------------------------------------ splitter + action rail
        # M169: the two tables used to sit in an equal-width grid with a
        # 26 px arrow gutter, so neither could trade width and the header
        # text was clipped below the fitter's floor.  Both tables now
        # live in a horizontal QSplitter around a full-width action rail.
        self.splitter = QSplitter(Qt.Orientation.Horizontal)
        self.splitter.setChildrenCollapsible(False)

        self.table = self._make_table()
        self.table_other = self._make_table()
        (self._pane_left, self.stack_left, self.empty_left,
         self.lbl_left) = self._make_pane(
            self.table, "Recognised · 0 nets",
            "No recognised nets - run Parse nets first")
        (self._pane_right, self.stack_right, self.empty_right,
         self.lbl_right) = self._make_pane(
            self.table_other, "Unclassified · 0 nets",
            "No unclassified nets - every net is recognised")
        self.lbl_other_note = QLabel("")
        self.lbl_other_note.setObjectName("muted")
        self.lbl_other_note.setWordWrap(True)
        # left: a short table keeps its content height (no 500 px blank
        # frame); right: the table takes the pane and the note sits under it
        self._pane_left.layout().addStretch(1)
        self._pane_right.layout().addWidget(self.lbl_other_note)
        self._pane_right.layout().setStretch(1, 1)

        self.rail = self._make_rail()
        self.splitter.addWidget(self._pane_left)
        self.splitter.addWidget(self.rail)
        self.splitter.addWidget(self._pane_right)
        for index, factor in enumerate(self.SPLITTER_STRETCH):
            self.splitter.setStretchFactor(index, factor)
        for index in range(3):
            self.splitter.setCollapsible(index, False)
        self.splitter.splitterMoved.connect(
            lambda *_args: self._fit_columns())
        lay.addWidget(self.splitter, 1)

        # M175: the declaration / suggestion status line, under the tables
        self.lbl_primary = QLabel("Primary inputs: n/a")
        self.lbl_primary.setObjectName("muted")
        self.lbl_primary.setWordWrap(True)
        lay.addWidget(self.lbl_primary)

        # ------------------------------------------ import summary
        self.lbl_summary = QLabel("no parse yet")
        self.lbl_summary.setObjectName("muted")
        lay.addWidget(self.lbl_summary)
        # M172 §2.2: the SPF check lock an operator may override - the
        # flag travels into the YAML as ``spf_check_override``
        self.chk_spf_override = QCheckBox(
            "Keep auto-generated nets testable")
        self.chk_spf_override.setToolTip(
            "Nets the NET export carries but the SPF drawing does not are "
            "Allegro auto-generated and locked Do Not Test.  Tick this to "
            "keep them testable (records spf_check_override in the YAML).")
        self.chk_spf_override.toggled.connect(self.spf_override_changed.emit)
        lay.addWidget(self.chk_spf_override)

        # M142: one deferred column fit per show.  The timer is owned by the
        # panel so a panel closed before the event runs never fires into a
        # deleted widget.  Created before the first render: _render queues
        # a second fit through it (M155 - the immediate fit runs before the
        # tables lay out, when the vertical bar that steals 12 px from the
        # viewport does not exist yet).
        self._fit_timer = QTimer(self)
        self._fit_timer.setSingleShot(True)
        self._fit_timer.timeout.connect(self._fit_columns)

        self.table.itemSelectionChanged.connect(self._update_selection_state)
        self.table_other.itemSelectionChanged.connect(
            self._update_selection_state)

        self._render()

    # ------------------------------------------------------------- table
    def resizeEvent(self, event) -> None:  # noqa: N802 - Qt override
        super().resizeEvent(event)
        self._fit_columns()

    def showEvent(self, event) -> None:  # noqa: N802 - Qt override
        super().showEvent(event)
        # M142: an empty netlist never resized the tables, so their columns
        # kept Qt's 100 px default and both tables carried a horizontal
        # bar inside a dialog that actually fits.  Fit once the panel is
        # shown (the viewport width is only known then).
        self._fit_timer.start(0)

    def _fit_columns(self) -> None:
        """M169: the column plan - every section is at least its header
        text + 10 px, so a header can never be clipped again.

        The net name absorbs the slack; below the plan width the sections
        keep their readable minimum and the table scrolls rather than
        cutting a header word.
        """
        for table in (self.table, self.table_other):
            viewport = table.viewport().width()
            if viewport <= 0:
                continue
            # viewport() already excludes a visible vertical bar - the first
            # fit runs before the tables lay out, which is why _render also
            # queues this method through _fit_timer (M155)
            metrics = QFontMetrics(table.horizontalHeader().font())
            widths = [max(metrics.horizontalAdvance(column) + 10,
                          self.COLUMN_MINIMUMS[index])
                      for index, column in enumerate(V2_COLUMNS)]
            total = sum(widths)
            if viewport > total:
                widths[0] += viewport - total      # only the net name grows
            elif viewport < total:
                # M175: a font whose headers are a few px wider than the
                # plan must not raise a scrollbar at the default window -
                # the net name absorbs the deficit while its own header
                # still fits; below that the tables keep scrolling (M169)
                deficit = total - viewport
                floor = metrics.horizontalAdvance(V2_COLUMNS[0]) + 10
                if widths[0] - deficit >= floor:
                    widths[0] -= deficit
            for column, width in enumerate(widths):
                table.setColumnWidth(column, width)

    def _make_pane(self, table: QTableWidget, title: str,
                   empty_text: str):
        """One table pane: count header, table / empty line."""
        pane = QWidget()
        box = QVBoxLayout(pane)
        box.setContentsMargins(0, 0, 0, 0)
        box.setSpacing(4)
        label = QLabel(title, pane)
        label.setObjectName("strong")
        box.addWidget(label)
        stack = QStackedWidget(pane)
        stack.addWidget(table)
        empty = QLabel(empty_text, stack)
        empty.setObjectName("muted")
        empty.setAlignment(Qt.AlignmentFlag.AlignCenter)
        empty.setWordWrap(True)
        stack.addWidget(empty)
        box.addWidget(stack)
        return pane, stack, empty, label

    def _make_rail(self) -> QWidget:
        """M169 §3: the bordered 132 px action rail between the tables."""
        rail = QFrame(self)
        rail.setObjectName("moveRail")
        rail.setAttribute(Qt.WidgetAttribute.WA_StyledBackground, True)
        rail.setFixedWidth(self.RAIL_WIDTH)
        rail.setStyleSheet(
            "QFrame#moveRail { border: 1px solid #e2e6ec;"
            " border-radius: 10px; background: #fafbfc; }"
            "QToolButton { border: 1px solid #c7cdd6; border-radius: 8px;"
            " background: #ffffff; padding: 8px 12px; }"
            "QToolButton:hover { background: #f4f6f9; }"
            "QToolButton:pressed { background: #e8ecf2; }"
            "QToolButton:disabled { color: #9aa7b4; }")
        box = QVBoxLayout(rail)
        box.setContentsMargins(2, 10, 2, 10)
        box.setSpacing(16)
        caption = QLabel("Adjust classification", rail)
        caption.setObjectName("muted")
        caption.setAlignment(Qt.AlignmentFlag.AlignCenter)
        caption.setWordWrap(True)
        self.btn_up = self._move_button(up=True, text="Move up",
                                        tip="Move the selected net up")
        self.btn_up.clicked.connect(lambda: self._move(-1))
        self.btn_down = self._move_button(up=False, text="Move down",
                                          tip="Move the selected net down")
        self.btn_down.clicked.connect(lambda: self._move(+1))
        self.lbl_selected = QLabel("Selected: -", rail)
        self.lbl_selected.setObjectName("muted")
        self.lbl_selected.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.lbl_selected.setWordWrap(True)
        box.addStretch(1)
        box.addWidget(caption)
        box.addWidget(self.btn_up)
        box.addWidget(self.btn_down)
        box.addWidget(self.lbl_selected)
        box.addStretch(1)
        return rail

    def _move_button(self, up: bool, text: str, tip: str) -> QToolButton:
        """M169: a solid 128x38 button with a 24 px arrow + its words."""
        button = QToolButton(self)
        button.setObjectName("moveRowUp" if up else "moveRowDown")
        button.setText(text)
        button.setToolButtonStyle(
            Qt.ToolButtonStyle.ToolButtonTextBesideIcon)
        button.setIcon(_arrow_icon(up=up, size=24))
        button.setIconSize(QSize(24, 24))
        button.setAutoRaise(False)
        button.setToolTip(tip)
        button.setAccessibleName(tip)
        button.setFixedSize(*self.BUTTON_SIZE)
        button.setEnabled(False)
        return button

    def _make_table(self) -> QTableWidget:
        table = QTableWidget(0, len(V2_COLUMNS))
        table.setHorizontalHeaderLabels(list(V2_COLUMNS))
        # M137: fixed pixel widths summed to 735 px while the side-by-side
        # layout gives each table ~575 px inside the dialog, so both tables
        # carried a horizontal scrollbar on a default window.  The columns
        # now share the table width; long names elide with a tooltip.
        header = table.horizontalHeader()
        header.setSectionResizeMode(QHeaderView.ResizeMode.Interactive)
        header.setStretchLastSection(False)
        table.setEditTriggers(QAbstractItemView.EditTrigger.NoEditTriggers)
        table.setSizePolicy(QSizePolicy.Policy.Expanding,
                            QSizePolicy.Policy.Expanding)
        table.setMinimumHeight(520)
        table.setMinimumWidth(360)
        table.setHorizontalScrollBarPolicy(
            Qt.ScrollBarPolicy.ScrollBarAsNeeded)
        table.setTextElideMode(Qt.TextElideMode.ElideRight)
        # M169: cells 13 px, headers 12 px - the old 11/10 px override
        # fought style.py:133 and was what made the fitter shrink below
        # the header text.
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
        return table

    # ----------------------------------------------------------- loading
    def load_route_a(self, result: ParseNetsResult) -> None:
        """Load a Route A collapse (SPF + NET + BoM)."""
        self._state = collapse_route_a(result)
        self._overrides = {}
        self._spf_note = ""
        self._render()

    def load_route_b(self, path: str) -> tuple[bool, str]:
        """Load a Route B workbook (ICT Excel).  Returns ``(ok, error)``;
        ``ok=False`` means the file could not be read."""
        try:
            result = parse_results_sheet(path)
        except ValueError as exc:
            return False, str(exc)
        self._state = collapse_route_b(result)
        self._overrides = {}
        self._spf_note = ""
        self._render()
        return True, ""

    def load_route_c(self, path: str) -> tuple[bool, str]:
        """Load a Route C MTK ICT Excel Sheet (read-only audit view).

        Returns ``(ok, error)``; ``ok=False`` means the file could not
        be parsed and the applied nets must not be wiped.
        """
        try:
            result = parse_mtk_sheet(path)
        except ValueError as exc:
            return False, str(exc)
        self._state = collapse_route_c(result)
        self._overrides = {}
        self._spf_note = ""
        self._render()
        return True, ""

    def note_parsed_on_lock(self) -> None:
        """Flag the auto-parse from node 01 without touching the table."""
        text = self.lbl_summary.text()
        if "parsed on node 01 lock" not in text:
            self.lbl_summary.setText(text + " · parsed on node 01 lock")

    def set_state(self, state: V2ParseState) -> None:
        self._state = state
        self._overrides = {}
        self._spf_note = ""
        self._render()

    def state(self) -> V2ParseState:
        return self._state

    # ------------------------------------------------------ M172 SPF check
    def spf_override(self) -> bool:
        """The operator keeps auto-generated nets testable."""
        return self.chk_spf_override.isChecked()

    def set_spf_override(self, checked: bool) -> None:
        """Restore the persisted override without re-triggering the
        check while the panel is being built."""
        self.chk_spf_override.blockSignals(True)
        try:
            self.chk_spf_override.setChecked(bool(checked))
        finally:
            self.chk_spf_override.blockSignals(False)

    def note_spf_check(self, count: int, kept: bool = False) -> None:
        """Append the SPF-check result to the summary line (§2.2)."""
        if kept:
            self._spf_note = (f" · SPF check: {count} auto-generated nets "
                              "kept testable (override)")
        else:
            self._spf_note = (f" · SPF check: {count} auto-generated nets "
                              "set Do Not Test")
        self._render()

    # ------------------------------------------------------------- gate
    def validate(self) -> tuple[bool, str]:
        """The Route B consistency gate: ``(False, reason)`` blocks
        ``[Next >]`` until the workbook is fixed and re-imported."""
        # M158a: an empty Route A parse is not a finished node - the
        # padlock must not report "Completed" on an empty table.
        if self._state.route == ROUTE_A and not self._state.rows:
            return False, "Parse found no nets — press Parse nets first"
        if self._state.gate_ok:
            return True, ""
        return False, self._state.gate_error

    # ----------------------------------------------------------- helpers
    def _effective(self, row) -> str:
        if self._state.route == ROUTE_A:
            return self._overrides.get(row.name, row.category)
        return row.category          # Route B: category is read-only

    def _left_rows(self):
        return [r for r in self._state.rows
                if self._effective(r) in _LEFT_CATEGORIES]

    def _right_rows(self):
        return [r for r in self._state.rows
                if self._effective(r) == CATEGORY_OTHER]

    def _render(self) -> None:
        left, right = self._left_rows(), self._right_rows()
        self._fill_table(self.table, left)
        self._fill_table(self.table_other, right)
        self.lbl_left.setText(f"Recognised · {len(left)} nets")
        self.lbl_right.setText(f"Unclassified · {len(right)} nets")
        # M169 §5: an empty table explains itself instead of a blank grid
        self.stack_left.setCurrentWidget(
            self.table if left else self.empty_left)
        self.stack_right.setCurrentWidget(
            self.table_other if right else self.empty_right)
        # Route B / C: the right table is greyed (read-only route)
        read_only = self._state.route in (ROUTE_B, ROUTE_C)
        route_b = self._state.route == ROUTE_B
        self.table_other.setEnabled(not read_only)
        self.lbl_other_note.setText(ROUTE_B_OTHER_NOTE if route_b else "")
        self.lbl_other_note.setVisible(route_b)
        # Keep the mechanics: Route C parses on node 01 (no Parse control)
        self.btn_parse.setVisible(self._state.route != ROUTE_C)
        # M172: the SPF check only runs on Route A (a drawing + a NET)
        self.chk_spf_override.setVisible(self._state.route == ROUTE_A)
        if self._state.rows:
            self.lbl_summary.setText(self._state.summary() + self._spf_note)
        else:
            self.lbl_summary.setText("no parse yet")
        self._refresh_primary_label()
        self._update_selection_state()
        self._fit_columns()
        # and once more after the layout settled, when the row count and
        # the vertical bar are known
        self._fit_timer.start(0)

    def _update_selection_state(self) -> None:
        """M169 §3: the move buttons follow the SELECTION, not the count."""
        read_only = self._state.route in (ROUTE_B, ROUTE_C)
        left = self._left_rows()
        right = self._right_rows()
        row = self.table.currentRow()
        other = self.table_other.currentRow()
        if 0 <= row < len(left):
            name = left[row].name
            category = self._effective(left[row])
            self.lbl_selected.setText(f"Selected: {name} ({category})")
        elif 0 <= other < len(right):
            name = right[other].name
            category = self._effective(right[other])
            self.lbl_selected.setText(f"Selected: {name} ({category})")
        else:
            self.lbl_selected.setText("Selected: -")
        has_selection = (0 <= row < len(left)) or (0 <= other < len(right))
        enabled = (not read_only) and has_selection and len(left) > 1
        self.btn_up.setEnabled(enabled)
        self.btn_down.setEnabled(enabled)
        up_tip = "Move the selected net up" if enabled \
            else "Select a row first"
        down_tip = "Move the selected net down" if enabled \
            else "Select a row first"
        self.btn_up.setToolTip(up_tip)
        self.btn_down.setToolTip(down_tip)
        self.btn_up.setAccessibleName(up_tip)
        self.btn_down.setAccessibleName(down_tip)

    @staticmethod
    def _display(value) -> str:
        """M169: an unknown is a dash ("not available here"), never NA."""
        text = str(value or "").strip()
        return "—" if text in ("", NA) else text

    @staticmethod
    def _cell_tooltip(value) -> str:
        text = str(value or "").strip()
        if text in ("", NA):
            return ("Not available in this parse - the selected route does "
                    "not carry this value")
        return text

    def _fill_table(self, table: QTableWidget, rows) -> None:
        # drop previous cell widgets first (ghost-combo guard)
        for r in range(table.rowCount()):
            for c in range(table.columnCount()):
                old = table.cellWidget(r, c)
                if old is not None:
                    table.removeCellWidget(r, c)
                    old.hide()
                    old.deleteLater()
        table.setRowCount(len(rows))
        read_only = self._state.route in (ROUTE_B, ROUTE_C)
        for row_index, row in enumerate(rows):
            category = self._effective(row)
            values = (row.name, category, row.sub_type, row.test_point,
                      row.nominal, row.limits, row.confidence,
                      PRIMARY_INPUT_LABELS.get(
                          int(getattr(row, "primary_input", 0) or 0),
                          "n/a"))
            for col, value in enumerate(values):
                if col == 1 and not read_only:
                    self._category_cell(table, row_index, row, category)
                    continue
                if col == 7:
                    # M175: the declaration is the operator's on every
                    # route (only the category is route read-only)
                    self._primary_cell(table, row_index, row)
                    continue
                item = QTableWidgetItem(self._display(value))
                item.setFlags(item.flags() & ~Qt.ItemFlag.ItemIsEditable)
                # M137: the columns share the table width, so a long net name
                # is elided - the tooltip carries the full text.  M169: an
                # unknown reads "—" with the reason in the tooltip.
                item.setToolTip(self._cell_tooltip(value))
                table.setItem(row_index, col, item)

    def _category_cell(self, table, row_index, row, current: str) -> None:
        """Route A only: an editable Category combo that moves the row."""
        combo = QComboBox()
        combo.setInsertPolicy(QComboBox.NoInsert)
        # M143: the combo sizes itself to its longest entry ("SE Clock"),
        # not to a fixed 9-character content length - the column is now
        # fitted from the table width, so a wider hint only ate the net
        # name column.
        combo.setSizeAdjustPolicy(
            QComboBox.SizeAdjustPolicy.AdjustToContents)
        combo.setStyleSheet(
            "QComboBox { padding: 0px 2px; }"
            "QComboBox::drop-down { width: 14px; }")
        combo.addItems(list(V2_CATEGORIES))
        combo.setCurrentText(current)
        combo.currentTextChanged.connect(
            lambda value, name=row.name: self._on_category(name, value))
        table.setCellWidget(row_index, 1, combo)

    def _on_category(self, name: str, category: str) -> None:
        self._overrides[name] = category
        self.content_changed.emit()
        self._render()

    # ------------------------------------------- M175 primary inputs
    def _primary_cell(self, table, row_index, row) -> None:
        """One row's ``Primary Input 1/2/3, n/a`` declaration combo."""
        combo = QComboBox()
        combo.setInsertPolicy(QComboBox.NoInsert)
        combo.setSizeAdjustPolicy(
            QComboBox.SizeAdjustPolicy.AdjustToContents)
        combo.setStyleSheet(
            "QComboBox { padding: 0px 2px; }"
            "QComboBox::drop-down { width: 14px; }")
        for label, slot in PRIMARY_INPUT_CHOICES:
            combo.addItem(label, slot)
        current = int(getattr(row, "primary_input", 0) or 0)
        combo.setCurrentIndex(max(0, combo.findData(current)))
        hint = self._primary_hint(row.name)
        if hint:
            combo.setToolTip(hint)
        combo.currentIndexChanged.connect(
            lambda _index, name=row.name, box=combo:
                self._on_primary(name, int(box.currentData() or 0)))
        table.setCellWidget(row_index, 7, combo)

    def _primary_hint(self, name: str) -> str:
        """The suggestion tooltip for one net ("" when none)."""
        for suggestion in self._primary_suggestions:
            if str(suggestion.get("net") or "") != name:
                continue
            slot = int(suggestion.get("slot") or 0)
            label = PRIMARY_INPUT_LABELS.get(slot, "n/a")
            tier = suggestion.get("tier")
            reason = str(suggestion.get("reason") or "")
            if tier is None:
                return (f"algorithm suggests {label} ({reason})"
                        if reason else f"algorithm suggests {label}")
            return (f"algorithm suggests {label} "
                    f"(netlist tier {int(tier)}: {reason})")
        return ""

    def _on_primary(self, name: str, slot: int) -> None:
        """Assign one declaration; the slots are mutually exclusive."""
        slot = int(slot or 0)
        move = ""
        for row in self._state.rows:
            if row.name != name and int(row.primary_input or 0) == slot \
                    and slot != 0:
                row.primary_input = 0
                move = (f"Primary Input {slot} moved from {row.name} "
                        f"to {name}")
        for row in self._state.rows:
            if row.name == name:
                row.primary_input = slot
                break
        self._primary_move = move
        self.content_changed.emit()
        self._render()

    def set_primary_suggestions(self, suggestions) -> None:
        """Show the algorithm's hints (never assigns a value)."""
        self._primary_suggestions = [dict(item) for item in suggestions or []
                                     if isinstance(item, dict)]
        self._refresh_primary_label()
        self._render()

    def apply_primary_inputs(self, mapping) -> None:
        """Restore the operator's declaration after a table rebuild.

        Accepts both ``{slot: net}`` and ``{net: slot}``; no signals.
        """
        from mtkgui.gui.yamlbuild.primary_inputs import (
            normalize_primary_inputs)

        declared = normalize_primary_inputs(mapping)
        by_net = {net: slot for slot, net in declared.items()}
        for row in self._state.rows:
            row.primary_input = int(by_net.get(row.name, 0) or 0)
        self._render()

    def declared_primary_inputs(self) -> dict[int, str]:
        """The current declaration as ``{slot: net}`` (1..3 only)."""
        return {int(row.primary_input): row.name
                for row in self._state.rows
                if int(getattr(row, "primary_input", 0) or 0) in (1, 2, 3)}

    def _refresh_primary_label(self) -> None:
        """Move line + suggestion line + the standing assignment line."""
        lines = [line for line in (
            self._primary_move, self._suggestion_line(),
            self._assignment_line()) if line]
        self.lbl_primary.setText("\n".join(lines) or "Primary inputs: n/a")

    def _suggestion_line(self) -> str:
        if not self._primary_suggestions:
            return ""
        parts = [f"{item.get('net')} → {int(item.get('slot') or 0)}"
                 for item in self._primary_suggestions]
        return ("Primary inputs suggested: " + ", ".join(parts)
                + " (review the dropdowns)")

    def _assignment_line(self) -> str:
        declared = self.declared_primary_inputs()
        if not declared:
            return ""
        return " · ".join(f"Primary Input {slot}: {declared[slot]}"
                          for slot in sorted(declared))

    def _move(self, delta: int) -> None:
        """Move the selected LEFT-table row up (-1) / down (+1)."""
        row_index = self.table.currentRow()
        left = self._left_rows()
        if row_index < 0 or not (0 <= row_index + delta < len(left)):
            return
        # reorder the underlying rows list around the two names
        names = [r.name for r in self._state.rows]
        a = names.index(left[row_index].name)
        b = names.index(left[row_index + delta].name)
        names[a], names[b] = names[b], names[a]
        by_name = {r.name: r for r in self._state.rows}
        self._state.rows = [by_name[n] for n in names]
        self.content_changed.emit()
        self._render()
        self.table.setCurrentCell(row_index + delta, 0)
