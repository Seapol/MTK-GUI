# -*- coding: utf-8 -*-
"""M12 / M254e: detachable, read-only Test Case Viewer.

The viewer mirrors the four panes of the Test Work Flow page as four
read-only tabs - **ICT**, **DAQ**, **FCT**, **Console** - so the operator
can follow a run without switching the page tabs:

* ICT: the 8-column ICT table (verdict colours included);
* DAQ: one line per power rail - net, nominal and the latest measured
  value / status of the last capture;
* FCT: the 7-column FCT table, EN painted only, with the same triangle
  toggle that opens the full (read-only) step configuration;
* Console: every channel buffer, prefixed with its channel name.

The embedded panes stay the single source of truth: a throttled refresh
mirrors their content while the dialog is open and ``highlight_step``
follows the currently executing test case.  Editing stays exclusively on
the page - the viewer has no edit triggers, no context menu and its EN
items are never user-checkable.
"""
from __future__ import annotations

from PySide6.QtCore import Qt, QTimer
from PySide6.QtGui import QBrush, QColor, QFont
from PySide6.QtWidgets import (
    QDialog,
    QHeaderView,
    QLabel,
    QPlainTextEdit,
    QTableWidget,
    QTableWidgetItem,
    QTabWidget,
    QToolButton,
    QVBoxLayout,
    QWidget,
)

from mtkgui.gui.dialog_sizing import fit_dialog
from mtkgui.style import saved_theme

#: mirrors ``TestWorkFlowPage.ict`` (8 columns)
ICT_HEADERS = ["#", "Test / Operation", "EN", "Unit", "Measured", "Min",
               "Max", "Result"]
#: mirrors ``TestWorkFlowPage.fct`` (7 columns, col 1 = triangle)
FCT_HEADERS = ["#", "", "Test", "What it tests", "EN", "Duration (s)",
               "Result"]
#: the DAQ tab: one row per configured rail
DAQ_HEADERS = ["Net", "Nominal", "Measured", "Status"]

#: theme-aware current-step highlight, identical to the embedded tables
HIGHLIGHT_DARK = "#4a4020"
HIGHLIGHT_LIGHT = "#ffe9a8"

#: refresh throttle while a run writes results cell by cell
REFRESH_MS = 40

#: read-only: no editing AND no user-checkable EN (painting only)
CELL_FLAGS = (
    Qt.ItemFlag.ItemIsEnabled | Qt.ItemFlag.ItemIsSelectable
)

_ICT_COL_NUM = 0
_ICT_COL_NAME = 1
_ICT_COL_EN = 2
_ICT_COL_RESULT = 7
_FCT_COL_NUM = 0
_FCT_COL_TOGGLE = 1
_FCT_COL_TEST = 2
_FCT_COL_EN = 4
_FCT_TOGGLE_W = 26


class TestCaseViewer(QDialog):
    """Detachable, read-only four-tab viewer (non-modal)."""

    def __init__(self, page, parent=None):
        super().__init__(parent if parent is not None else page.window())
        self._page = page
        #: logical FCT row whose detail block is open in THIS viewer
        self._fct_expanded: set[int] = set()
        #: logical FCT row -> table row (open detail rows shift it)
        self._fct_starts: list[int] = []
        #: per-tab current-step highlight (table row, -1 = none)
        self._highlighted: dict[str, int] = {"ict": -1, "fct": -1}
        self._dirty = {"ict": True, "fct": True}

        self.setWindowTitle("Test Case Viewer")
        fit_dialog(self, 1120, 700)
        self.setMinimumSize(760, 440)
        self.setSizeGripEnabled(True)
        self.setModal(False)

        layout = QVBoxLayout(self)
        self.tabs = QTabWidget()
        self.tabs.setDocumentMode(True)
        self.ict_table = self._make_table(ICT_HEADERS)
        self.ict_table.setObjectName("viewerIct")
        self.daq_table = QTableWidget(0, len(DAQ_HEADERS))
        self.daq_table.setHorizontalHeaderLabels(list(DAQ_HEADERS))
        self.daq_table.setObjectName("viewerDaq")
        self._make_read_only(self.daq_table)
        self.daq_table.horizontalHeader().setSectionResizeMode(
            0, QHeaderView.ResizeMode.Stretch)
        self.fct_table = self._make_table(FCT_HEADERS)
        self.fct_table.setObjectName("viewerFct")
        self.console_view = QPlainTextEdit()
        self.console_view.setObjectName("viewerConsole")
        self.console_view.setReadOnly(True)
        self.console_view.setLineWrapMode(QPlainTextEdit.LineWrapMode.NoWrap)
        for widget, label in ((self.ict_table, "ICT"),
                              (self.daq_table, "DAQ"),
                              (self.fct_table, "FCT"),
                              (self.console_view, "Console")):
            self.tabs.addTab(widget, label)
        self.tabs.setCurrentWidget(self.ict_table)
        layout.addWidget(self.tabs)

        # one throttled refresh loop: table changes are flagged dirty by
        # the page signals, DAQ / Console are re-read every tick
        self._timer = QTimer(self)
        self._timer.setInterval(REFRESH_MS)
        self._timer.timeout.connect(self._tick)
        for table, key in ((page.ict, "ict"), (page.fct, "fct")):
            table.itemChanged.connect(
                lambda *_a, k=key: self._schedule_refresh(k))
            table.model().rowsInserted.connect(
                lambda *_a, k=key: self._schedule_refresh(k))
            table.model().rowsRemoved.connect(
                lambda *_a, k=key: self._schedule_refresh(k))

    # ------------------------------------------------------------ build
    def _make_table(self, headers) -> QTableWidget:
        table = QTableWidget(0, len(headers))
        table.setHorizontalHeaderLabels(list(headers))
        table.verticalHeader().setVisible(False)
        self._make_read_only(table)
        header = table.horizontalHeader()
        header.setStretchLastSection(False)
        return table

    @staticmethod
    def _make_read_only(table: QTableWidget) -> None:
        table.setEditTriggers(QTableWidget.EditTrigger.NoEditTriggers)
        table.setSelectionMode(QTableWidget.SelectionMode.SingleSelection)
        # one line per row: long text elides instead of wrapping into a
        # taller row (wrapped text overlapped the next row at min width)
        table.setWordWrap(False)
        table.setTextElideMode(Qt.TextElideMode.ElideRight)

    # ------------------------------------------------------------ sync
    def _schedule_refresh(self, key: str) -> None:
        """Mark one tab dirty; the throttled tick rebuilds it."""
        self._dirty[key] = True

    def showEvent(self, event):
        # every open takes a fresh snapshot (post-run results included)
        self._dirty = {"ict": True, "fct": True}
        self.refresh()
        self._timer.start()
        super().showEvent(event)

    def hideEvent(self, event):
        self._timer.stop()
        super().hideEvent(event)

    def _tick(self) -> None:
        """One throttled refresh: dirty tables + DAQ / Console snapshots."""
        if not self.isVisible():
            return
        if self._dirty["ict"]:
            self._refresh_ict()
        if self._dirty["fct"]:
            self._refresh_fct()
        self._refresh_daq()
        self._refresh_console()

    def refresh(self) -> None:
        """Full snapshot of all four tabs (single source: the page)."""
        self._refresh_ict()
        self._refresh_fct()
        self._refresh_daq()
        self._refresh_console()

    def _cell(self, table: QTableWidget, row, col) -> QTableWidgetItem:
        item = table.item(row, col)
        if item is None:
            item = QTableWidgetItem()
            item.setFlags(CELL_FLAGS)
            table.setItem(row, col, item)
        return item

    def _copy_item(self, table, row, col, src_item, align):
        """Copy text + verdict foreground/background + font + tooltip."""
        item = self._cell(table, row, col)
        text = src_item.text() if src_item is not None else ""
        if item.text() != text:
            item.setText(text)
        item.setTextAlignment(align)
        item.setForeground(src_item.foreground() if src_item
                           else QBrush())
        item.setBackground(src_item.background() if src_item
                           else QBrush())
        item.setFont(src_item.font() if src_item else QFont())
        item.setToolTip(src_item.toolTip() if src_item else "")

    # ------------------------------------------------------------- ICT
    def _refresh_ict(self) -> None:
        self._dirty["ict"] = False
        src = self._page.ict
        table = self.ict_table
        table.setRowCount(src.rowCount())
        for row in range(src.rowCount()):
            for col in range(1, len(ICT_HEADERS)):
                self._copy_item(
                    table, row, col, src.item(row, col),
                    Qt.AlignmentFlag.AlignCenter
                    if col != _ICT_COL_NAME else Qt.AlignmentFlag.AlignLeft)
            num = self._cell(table, row, _ICT_COL_NUM)
            src_num = src.item(row, _ICT_COL_NUM)
            num.setText(src_num.text() if src_num else str(row + 1))
            num.setTextAlignment(Qt.AlignmentFlag.AlignCenter)
            num.setForeground(QBrush())
            num.setBackground(QBrush())
            num.setFont(QFont())
            # EN: painted checked / unchecked, never user-toggleable
            en_src = src.item(row, _ICT_COL_EN)
            en = self._cell(table, row, _ICT_COL_EN)
            en.setText("")
            en.setTextAlignment(Qt.AlignmentFlag.AlignCenter)
            wanted = (en_src.checkState() if en_src is not None
                      else Qt.CheckState.Unchecked)
            if en.checkState() != wanted:
                en.setCheckState(wanted)
            en.setForeground(QBrush())
            en.setBackground(QBrush())
            en.setFont(QFont())
        header = table.horizontalHeader()
        for col in range(len(ICT_HEADERS)):
            header.setSectionResizeMode(
                col, QHeaderView.ResizeMode.Stretch
                if col == _ICT_COL_NAME
                else QHeaderView.ResizeMode.ResizeToContents)
        row = self._highlighted["ict"]
        if row >= table.rowCount():
            self._highlighted["ict"] = -1
        elif row >= 0:
            self._paint_highlight(table, row, _ICT_COL_NAME)

    # ------------------------------------------------------------- FCT
    def _refresh_fct(self) -> None:
        self._dirty["fct"] = False
        src = self._page
        table = self.fct_table
        table.setRowCount(0)
        self._fct_starts = []
        for r in range(len(src.fct_rows)):
            page_row = src._fct_row(r)
            table_row = table.rowCount()
            table.insertRow(table_row)
            self._fct_starts.append(table_row)
            # col 1: this viewer's own (read-only) expand triangle
            toggle = QToolButton(table)
            toggle.setObjectName("fctDetailToggle")
            toggle.setText("▾" if r in self._fct_expanded else "▸")
            toggle.setAutoRaise(True)
            toggle.setFixedSize(22, 22)
            toggle.clicked.connect(lambda _=False, row=r:
                                   self._toggle_details(row))
            table.setCellWidget(table_row, _FCT_COL_TOGGLE, toggle)
            for col in range(len(FCT_HEADERS)):
                if col == _FCT_COL_TOGGLE:
                    continue
                self._copy_item(
                    table, table_row, col, src.fct.item(page_row, col),
                    Qt.AlignmentFlag.AlignCenter
                    if col != _FCT_COL_TEST else Qt.AlignmentFlag.AlignLeft)
            # EN: painted only (no user-checkable flag)
            en_src = src.fct.item(page_row, _FCT_COL_EN)
            en = self._cell(table, table_row, _FCT_COL_EN)
            en.setText("")
            en.setTextAlignment(Qt.AlignmentFlag.AlignCenter)
            wanted = (en_src.checkState() if en_src is not None
                      else Qt.CheckState.Unchecked)
            if en.checkState() != wanted:
                en.setCheckState(wanted)
            if r in self._fct_expanded:
                self._insert_detail(r, table_row + 1)
        header = table.horizontalHeader()
        for col in range(len(FCT_HEADERS)):
            if col == _FCT_COL_TOGGLE:
                header.setSectionResizeMode(
                    col, QHeaderView.ResizeMode.Fixed)
                table.setColumnWidth(col, _FCT_TOGGLE_W)
            elif col == _FCT_COL_TEST or col == 3:
                header.setSectionResizeMode(
                    col, QHeaderView.ResizeMode.Stretch)
            else:
                header.setSectionResizeMode(
                    col, QHeaderView.ResizeMode.ResizeToContents)
        row = self._highlighted["fct"]
        if row >= len(self._fct_starts):
            self._highlighted["fct"] = -1
        elif row >= 0:
            self._paint_highlight(table, self._fct_starts[row],
                                  _FCT_COL_TEST)

    def _toggle_details(self, r: int) -> None:
        """Open / close the read-only detail block of one FCT case."""
        if r in self._fct_expanded:
            self._fct_expanded.discard(r)
        else:
            self._fct_expanded.add(r)
        self._dirty["fct"] = True
        self.refresh()

    def _insert_detail(self, r: int, table_row: int) -> None:
        table = self.fct_table
        table.insertRow(table_row)
        table.setSpan(table_row, 0, 1, len(FCT_HEADERS))
        box = QWidget(table)
        box.setObjectName("fctDetail")
        lay = QVBoxLayout(box)
        lay.setContentsMargins(28, 2, 6, 4)
        label = QLabel(self._page._fct_detail_text(r), box)
        label.setObjectName("fctDetailText")
        label.setWordWrap(True)
        label.setTextInteractionFlags(
            Qt.TextInteractionFlag.TextSelectableByMouse)
        lay.addWidget(label)
        table.setCellWidget(table_row, 0, box)
        table.setRowHeight(table_row, max(24, box.sizeHint().height()))

    # ------------------------------------------------------------- DAQ
    def _daq_rows(self) -> list[tuple[str, str, str, str]]:
        """One (net, nominal, measured, status) line per configured rail."""
        page = self._page
        rails = list(getattr(page, "rails", []) or [])
        samples = getattr(page, "rail_samples", None)
        volts = getattr(page, "rail_volts", None)
        rows: list[tuple[str, str, str, str]] = []
        for index, rail in enumerate(rails):
            label = str(rail[0]) if rail else ""
            nominal = self._number(rail[2]) if len(rail) > 2 else ""
            measured, status = "", "no capture"
            series = None
            if volts is not None and index < len(volts) and volts[index]:
                series = volts[index]
            elif samples is not None and index < len(samples) \
                    and samples[index]:
                series = samples[index]
            if series:
                measured = self._number(series[-1])
                status = "captured"
            rows.append((label, nominal, measured, status))
        return rows

    @staticmethod
    def _number(value) -> str:
        try:
            return f"{float(value):.3f}"
        except (TypeError, ValueError):
            return str(value or "")

    def _refresh_daq(self) -> None:
        rows = self._daq_rows()
        table = self.daq_table
        table.setRowCount(len(rows))
        for index, (net, nominal, measured, status) in enumerate(rows):
            for col, text in enumerate((net, nominal, measured, status)):
                item = self._cell(table, index, col)
                if item.text() != text:
                    item.setText(text)
                item.setTextAlignment(
                    Qt.AlignmentFlag.AlignLeft if col == 0
                    else Qt.AlignmentFlag.AlignCenter)
        if not rows:
            table.setRowCount(1)
            item = self._cell(table, 0, 0)
            item.setText("No power rails configured for this project.")

    # --------------------------------------------------------- Console
    def _console_text(self) -> str:
        channels = getattr(self._page.multi_console, "channels", {}) or {}
        blocks: list[str] = []
        for key, channel in channels.items():
            console = channel.get("console")
            view = getattr(console, "view", None)
            text = view.toPlainText() if view is not None else ""
            title = channel.get("label") or key
            blocks.append(f"===== {title} =====\n{text}")
        return "\n".join(blocks)

    def _refresh_console(self) -> None:
        text = self._console_text()
        if text == self.console_view.toPlainText():
            return
        bar = self.console_view.verticalScrollBar()
        at_bottom = bar.value() >= bar.maximum() - 1
        self.console_view.setPlainText(text)
        if at_bottom:
            bar.setValue(bar.maximum())

    # ------------------------------------------------------- follow run
    def highlight_step(self, kind, row):
        """Follow the executing test case inside its own tab."""
        if not self.isVisible() or kind not in self._highlighted:
            return
        if kind == "ict":
            target = self.ict_table
            table_row = row
            name_col = _ICT_COL_NAME
        else:
            target = self.fct_table
            if not 0 <= row < len(self._fct_starts):
                return
            table_row = self._fct_starts[row]
            name_col = _FCT_COL_TEST
        if self.tabs.currentWidget() in (self.ict_table, self.fct_table):
            self.tabs.setCurrentWidget(target)
        self._clear_highlight(kind)
        if table_row < 0 or table_row >= target.rowCount():
            return
        self._highlighted[kind] = row if kind == "fct" else table_row
        self._paint_highlight(target, table_row, name_col)
        target.setCurrentCell(table_row, _FCT_COL_NUM)
        # scroll only when the row left the visible viewport (mirrors the
        # embedded _highlight_row behaviour)
        viewport = target.viewport().rect()
        rect = target.visualItemRect(target.item(table_row, _FCT_COL_NUM))
        if not rect.isValid() or rect.top() < viewport.top() \
                or rect.bottom() > viewport.bottom():
            target.scrollToItem(target.item(table_row, _FCT_COL_NUM),
                                QTableWidget.ScrollHint.PositionAtCenter)

    def _clear_highlight(self, kind: str) -> None:
        """Repaint the previously highlighted row from the source table."""
        row = self._highlighted[kind]
        self._highlighted[kind] = -1
        if row < 0:
            return
        if kind == "ict":
            self._dirty["ict"] = True
            self._refresh_ict()
        else:
            self._dirty["fct"] = True
            self._refresh_fct()

    def _paint_highlight(self, table, table_row: int, name_col: int) -> None:
        """Theme-aware amber row + bold name cell (strong cue)."""
        hl = QColor(HIGHLIGHT_DARK if saved_theme() == "Dark"
                    else HIGHLIGHT_LIGHT)
        for col in range(table.columnCount()):
            item = table.item(table_row, col)
            if item is not None:
                item.setBackground(hl)
        name = table.item(table_row, name_col)
        if name is not None:
            bold = QFont(name.font())
            bold.setBold(True)
            name.setFont(bold)
