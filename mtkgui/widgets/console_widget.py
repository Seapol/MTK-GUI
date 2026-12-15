# -*- coding: utf-8 -*-
"""Read-only serial console with ANSI colors and an adjustable background.

The default background is black. Received data is parsed for ANSI SGR
sequences (see :mod:`mtkgui.ansi`) and rendered with a
:class:`QTextCursor`; plain SYS / TX messages use the same rendering
path with a single color.
"""

import datetime
import re

from PySide6.QtCore import Qt, Signal
from PySide6.QtGui import QColor, QFont, QTextCharFormat, QTextCursor
from PySide6.QtWidgets import (
    QButtonGroup,
    QCheckBox,
    QFileDialog,
    QGroupBox,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QMenu,
    QPushButton,
    QTextEdit,
    QVBoxLayout,
)

from ..ansi import AnsiDecoder
from ..gui.yamlbuild.fct_authoring import (
    annotations_to_recorded_steps,
    annotations_to_steps,
)
from ..gui.yamlbuild.fct_capture import (
    ANNOTATION_COMMAND,
    ANNOTATION_EXPECT_FAIL,
    ANNOTATION_EXPECT_PASS,
    ANNOTATION_INTERACTION,
    ANNOTATION_KINDS,
    CaptureAnnotation,
)
from ..theme import DEFAULT_BACKGROUND, THEMES

# keyword highlight rules (P3-B2 log enhancement): case-insensitive,
# matched per output line
_ERROR_RE = re.compile(r"\berror\b", re.IGNORECASE)
_WARN_RE = re.compile(r"\bwarn(?:ing)?\b", re.IGNORECASE)
ERROR_COLOR = "#ff5555"
WARN_COLOR = "#ffb454"

# M159: annotation highlights.  Pass / fail stay visible on the RX text;
# a TX selection marked as the command gets a blue tint.
PASS_HIGHLIGHT = QColor(46, 125, 50, 90)
FAIL_HIGHLIGHT = QColor(198, 40, 40, 90)
COMMAND_HIGHLIGHT = QColor(25, 118, 210, 70)
INTERACTION_HIGHLIGHT = QColor(123, 31, 162, 90)
_ANNOTATION_HIGHLIGHTS = {ANNOTATION_EXPECT_PASS: PASS_HIGHLIGHT,
                          ANNOTATION_EXPECT_FAIL: FAIL_HIGHLIGHT,
                          ANNOTATION_COMMAND: COMMAND_HIGHLIGHT,
                          ANNOTATION_INTERACTION: INTERACTION_HIGHLIGHT}


def _blend(color_a, color_b, ratio):
    """Blend two hex colors; ratio is the weight of color_b."""
    a = color_a.lstrip("#")
    b = color_b.lstrip("#")
    out = []
    for i in (0, 2, 4):
        va = int(a[i:i + 2], 16)
        vb = int(b[i:i + 2], 16)
        out.append(int(va * (1 - ratio) + vb * ratio))
    return f"#{out[0]:02x}{out[1]:02x}{out[2]:02x}"


class _ConsoleOutput(QTextEdit):
    """Read-only output area that reports double-clicks."""

    double_clicked = Signal()

    def mouseDoubleClickEvent(self, event):
        self.double_clicked.emit()
        super().mouseDoubleClickEvent(event)


#: Visible scrollback budget per channel (M250).  A production shift
#: pushes tens of thousands of lines through the Serial / SSH tabs; the
#: QTextEdit document keeps every one of them, so memory and the cost of
#: each new layout grow with the shift instead of staying flat.  The
#: DUT report appendix does NOT read this widget (it is built from the
#: per-channel RX byte buffer), so trimming the VIEW loses no evidence.
MAX_SCROLLBACK_BLOCKS = 5000
_TRIM_CHUNK = 500              # drop in batches, not on every line


class ConsoleWidget(QGroupBox):
    # emitted on a double-click inside the receive window (used to open
    # the per-channel connection configuration dialog)
    doubleClicked = Signal()
    # the toolbar Cmd Helper button asks its ConsoleWindow to show the
    # non-modal Linux command palette
    cmdHelperRequested = Signal()

    def __init__(self, role_key, title, default_filename, parent=None):
        super().__init__(title, parent)
        self.role_key = role_key
        self.default_filename = default_filename

        self.bg_color = DEFAULT_BACKGROUND
        self.palette = THEMES["dark"]
        self.decoder = AnsiDecoder()
        self.filter_text = ""
        # optional per-channel accent color for the SYS tag
        self.tag_color = None
        # Streaming RX state (Tera Term-style): serial data arrives in
        # arbitrary chunks that must be stitched together. A new line is
        # started ONLY on '\n'; a lone '\r' moves the cursor back to the
        # start of the current line and overwrites it (progress bars such
        # as fat.py's "Progress: [###] 51%" then stay on one line instead
        # of being concatenated into a huge line). Chunk boundaries never
        # start new lines, which removes the fragmented/blank-line noise.
        self._rx_own_line = False       # current block is an open RX line
        self._rx_line_empty = True
        self._rx_want_timestamp = False
        self._rx_pending_cr = False     # lone CR seen, overwrite pending
        # M159: annotate mode - per-channel annotations plus the
        # block provenance (tx / rx / sys) needed to classify a
        # selection.  Only "Generate step" writes the shared buffer.
        self._annotations = []
        self._block_kinds = {}
        self._capture_buffer = None

        layout = QVBoxLayout(self)
        layout.setContentsMargins(4, 4, 4, 4)
        bar = QHBoxLayout()
        bar.setSpacing(3)

        self.check_timestamp = QCheckBox("Timestamp")
        self.check_timestamp.setChecked(False)
        self.check_hex = QCheckBox("HEX")
        self.check_autoscroll = QCheckBox("Auto scroll")
        self.check_autoscroll.setChecked(True)

        # log filter (P3-B2): when set, only incoming lines containing
        # the text (case-insensitive) are appended to the log
        self.edit_filter = QLineEdit()
        self.edit_filter.setPlaceholderText("Filter...")
        self.edit_filter.setMinimumWidth(128)
        self.edit_filter.setMaximumWidth(140)
        self.edit_filter.setToolTip(
            "Log filter: only incoming lines containing this text are "
            "applied to the log (empty = show everything)")
        self.edit_filter.textChanged.connect(self._on_filter_changed)

        btn_clear = QPushButton("Clear")
        btn_clear.setObjectName("flat")
        btn_clear.clicked.connect(self.clear_all)
        btn_save = QPushButton("Save")
        btn_save.setObjectName("flat")
        btn_save.clicked.connect(self.save_log)

        # M159: annotate the log to author FCT steps.  While checked, a
        # right-click on a selection tags it (TX -> command, RX ->
        # expected pass / fail); Generate step drafts one FctStep.
        self.btn_annotate = QPushButton("Annotate")
        self.btn_annotate.setObjectName("flat")
        self.btn_annotate.setCheckable(True)
        self.btn_annotate.setToolTip(
            "Annotate the log: right-click a TX selection to mark it as "
            "the command, or an RX selection as expected PASS / FAIL. "
            "Generate step combines this console's annotations into one "
            "draft FCT step")
        self.btn_record = QPushButton("Record")
        self.btn_record.setObjectName("flat")
        self.btn_record.setCheckable(True)
        self.btn_record.setToolTip(
            "Record a console session: every TX becomes its own FCT step; "
            "the RX after each TX is attached to that step. A Yes/No "
            "prompt becomes an operator-confirm step boundary")

        # F5: a single button opens the Linux command palette in a
        # non-modal window, so the operator can keep working in the
        # console while the palette stays open.
        self.btn_cmd_helper = QPushButton("Cmd Helper")
        self.btn_cmd_helper.setObjectName("flat")
        self.btn_cmd_helper.setToolTip(
            "Open the Linux command helper (non-modal): Diagnostics are "
            "read-only, Control commands ask before filling the Send line")
        self.btn_cmd_helper.clicked.connect(
            lambda: self.cmdHelperRequested.emit())

        # Annotate and Record are two capture modes; exactly one may be
        # active.  Both accept the same right-click annotations; the
        # generator decides whether to combine (Annotate) or split per
        # TX (Record).
        self._capture_group = QButtonGroup(self)
        self._capture_group.setExclusive(True)
        self._capture_group.addButton(self.btn_annotate)
        self._capture_group.addButton(self.btn_record)
        self._capture_group.buttonToggled.connect(
            self._on_capture_mode_toggled)

        # Two rows keep every control readable in the narrow Console
        # column: view options above, capture / helper / file actions
        # below.  A single row clipped Timestamp / Auto scroll / Cmd
        # Helper once the fifth action button joined it.
        bar.addWidget(self.check_timestamp)
        bar.addWidget(self.check_hex)
        bar.addWidget(self.check_autoscroll)
        bar.addWidget(self.edit_filter)
        bar.addStretch(1)
        layout.addLayout(bar)

        action_bar = QHBoxLayout()
        action_bar.setSpacing(3)
        action_bar.addStretch(1)
        action_bar.addWidget(self.btn_annotate)
        action_bar.addWidget(self.btn_record)
        action_bar.addWidget(self.btn_cmd_helper)
        action_bar.addWidget(btn_clear)
        action_bar.addWidget(btn_save)
        layout.addLayout(action_bar)

        # F6: Generate lives only in the log's right-click menu; this
        # one-line hint tells the operator what a right-click will do in
        # the active mode.
        self.lbl_capture_hint = QLabel("")
        self.lbl_capture_hint.setObjectName("hint")
        self.lbl_capture_hint.setWordWrap(True)
        layout.addWidget(self.lbl_capture_hint)

        self.view = _ConsoleOutput()
        self.view.setObjectName("console")
        self.view.setReadOnly(True)
        # a log view has no use for undo history; keeping it doubles the
        # memory of every line and is never reachable from the UI
        self.view.document().setUndoRedoEnabled(False)
        self.view.setMinimumHeight(50)
        self.view.setContextMenuPolicy(Qt.CustomContextMenu)
        self.view.customContextMenuRequested.connect(
            self._on_view_context_menu)
        self.view.double_clicked.connect(self.doubleClicked)
        layout.addWidget(self.view, 1)

        self.set_background(self.bg_color)
        self._update_capture_hint()

    def set_accent(self, color):
        """Set the per-channel tag color (RX>> / TX>> / SYS>> prefix)."""
        self.tag_color = color

    # -------------------------------------------------------------- font
    def set_font(self, font):
        """Apply a QFont to the log view (persisted per channel)."""
        self.view.setFont(font)

    def font(self) -> QFont:
        """Current log view font (for persistence)."""
        return self.view.font()

    # ------------------------------------------------------------- filter
    def _on_filter_changed(self, text):
        """Store the active filter (applies to INCOMING lines; the
        already-rendered history stays untouched)."""
        self.filter_text = text.strip()

    def _line_allowed(self, line: str) -> bool:
        """True when the line passes the active log filter."""
        needle = self.filter_text.lower()
        return not needle or needle in line.lower()

    @staticmethod
    def _line_color(line: str, base: str):
        """Keyword highlight (P3-B2): Error -> red, Warning -> orange;
        other lines keep their base color."""
        if _ERROR_RE.search(line):
            return ERROR_COLOR, True          # bold error
        if _WARN_RE.search(line):
            return WARN_COLOR, False
        return base, False

    # ---------------------------------------------------------- background
    def set_background(self, color):
        """Set the console background (QColor or hex) and its palette."""
        if isinstance(color, QColor):
            color = color.name()
        self.bg_color = color
        from ..theme import theme_for
        self.palette = THEMES[theme_for(color)]
        border = self.palette["border"]
        self.view.setStyleSheet(
            f'QTextEdit#console {{'
            f' background-color: {color};'
            f' border: 1px solid {border};'
            f' border-radius: 4px;'
            f'}}')

    # ------------------------------------------------------------ output
    def _end_cursor(self):
        cursor = QTextCursor(self.view.document())
        cursor.movePosition(QTextCursor.End)
        return cursor

    def _start_new_line(self, cursor):
        """Move to a fresh block before a TX/SYS message: insert one only
        when the current block already holds text (a streamed RX line
        ending in '\\n' has already opened an empty block)."""
        if self._current_block_has_text(cursor):
            cursor.insertBlock()

    def _insert_timestamp(self, cursor):
        if self.check_timestamp.isChecked():
            stamp = datetime.datetime.now().strftime("%H:%M:%S.%f")[:-3]
            fmt = QTextCharFormat()
            fmt.setForeground(QColor(self.palette["timestamp"]))
            cursor.insertText(f"[{stamp}] ", fmt)

    def _insert_prefix(self, cursor, tag):
        """Timestamp (optional) on every line; only SYS keeps a text
        tag. RX and TX are told apart by color alone (Tera Term style),
        so no RX>> / TX>> prefix is drawn."""
        self._insert_timestamp(cursor)
        if tag == "SYS":
            fmt = QTextCharFormat()
            fmt.setForeground(QColor(self.tag_color or self.palette["tag"]))
            cursor.insertText("SYS>> ", fmt)

    def _current_block_has_text(self, cursor):
        probe = QTextCursor(cursor)
        probe.movePosition(QTextCursor.StartOfBlock)
        probe.movePosition(QTextCursor.EndOfBlock, QTextCursor.KeepAnchor)
        return bool(probe.selectedText())

    def _rx_ensure_line(self, cursor):
        """Continue the open RX line, or start a new block when the
        current line belongs to a TX/SYS message (or is freshly ended)."""
        cursor.movePosition(QTextCursor.End)
        if self._rx_own_line:
            return
        if self._current_block_has_text(cursor):
            cursor.insertBlock()
        self._rx_own_line = True
        self._rx_line_empty = True
        self._rx_want_timestamp = self.check_timestamp.isChecked()

    def _rx_overwrite_line(self, cursor):
        """Lone CR: arm the overwrite but do NOT clear anything yet.

        The line is only cleared when fresh RX text actually arrives on
        it (:meth:`_rx_apply_pending_cr`).  A line that ENDS right after
        the CR - systemd terminates every status line with ``\\r\\r\\n``
        - keeps its text, exactly like on a real terminal; clearing on
        the CR itself blanked every status line and flooded the boot log
        with empty lines."""
        self._rx_pending_cr = True
        self._rx_want_timestamp = False

    def _rx_apply_pending_cr(self, cursor):
        """Carry out the deferred CR overwrite: clear the current line
        so the arriving text rewrites it in place (progress refresh)."""
        cursor.movePosition(QTextCursor.StartOfBlock)
        cursor.movePosition(QTextCursor.EndOfBlock, QTextCursor.KeepAnchor)
        cursor.removeSelectedText()
        self._rx_line_empty = True
        self._rx_own_line = True

    def _insert_plain(self, cursor, text, color, highlight=False):
        """Insert text line-by-line; with highlight=True every line is
        keyword-checked (Error -> red bold, Warning -> orange) and
        lines failing the active filter are dropped."""
        text = text.replace("\r\n", "\n").replace("\r", "") \
                   .replace("\t", "    ")
        parts = text.split("\n")
        for index, part in enumerate(parts):
            if index:
                cursor.insertBlock()
            if not part:
                continue
            if highlight and not self._line_allowed(part):
                continue
            if highlight:
                line_color, bold = ConsoleWidget._line_color(part, color)
                fmt = QTextCharFormat()
                fmt.setForeground(QColor(line_color))
                if bold:
                    fmt.setFontWeight(QFont.Bold)
                cursor.insertText(part, fmt)
            else:
                fmt = QTextCharFormat()
                fmt.setForeground(QColor(color))
                cursor.insertText(part, fmt)

    def append_message(self, tag, text, color=None):
        """Append a plain colored message (SYS / TX / HEX RX).

        TX and RX carry no text prefix (color identifies them); only
        SYS keeps a ``SYS>>`` tag. The log filter drops non-matching
        lines and Error/Warning keywords are highlighted per line."""
        color = color or self.palette["base"]
        if not self._text_allowed(text):
            return
        cursor = self._end_cursor()
        self._start_new_line(cursor)
        first_block = self.view.document().findBlock(
            cursor.position()).blockNumber()
        self._insert_prefix(cursor, tag)
        self._insert_plain(cursor, text, color, highlight=True)
        self._tag_blocks(first_block, "sys" if tag == "SYS" else "tx")
        self._scroll()
        # the TX/SYS line now owns the block; the next streamed RX byte
        # starts on a fresh line rather than being glued to it
        self._rx_own_line = False
        self._rx_line_empty = True
        self._rx_pending_cr = False    # a pending CR must not wipe the TX/SYS line
        self._rx_want_timestamp = self.check_timestamp.isChecked()
        self._trim_scrollback()

    def append_rx(self, tag, data):
        """Append received bytes as a STREAM, honoring ANSI SGR colors.

        Chunk boundaries never start a new line (a shell line can arrive
        in many reads); lines split only on ``\\n``. A lone ``\\r`` arms
        an in-place overwrite (progress bars): the line is cleared only
        when fresh text arrives on it, so systemd's ``\\r\\r\\n`` line
        endings keep their text instead of turning into blank lines.
        There is no RX>> prefix; keyword highlighting applies to plain
        (uncolored) text."""
        if not self._text_allowed(data):
            return
        cursor = self._end_cursor()
        first_block = None
        base_fg = self.palette["rx"]
        for text, attrs in self.decoder.feed(data):
            # CRLF is one line ending; a lone CR that remains is an
            # in-place progress refresh (handled below as overwrite).
            text = text.replace("\r\n", "\n").replace("\t", "    ")
            tokens = re.split(r"([\r\n])", text)
            i = 0
            while i < len(tokens):
                tok = tokens[i]
                if tok == "\r":
                    self._rx_overwrite_line(cursor)
                elif tok == "\n":
                    self._rx_pending_cr = False
                    cursor.movePosition(QTextCursor.End)
                    cursor.insertBlock()
                    self._rx_own_line = False
                    self._rx_line_empty = True
                    self._rx_want_timestamp = \
                        self.check_timestamp.isChecked()
                elif tok:
                    if self._rx_pending_cr:
                        self._rx_pending_cr = False
                        self._rx_apply_pending_cr(cursor)
                    else:
                        self._rx_ensure_line(cursor)
                    if first_block is None:
                        first_block = self.view.document().findBlock(
                            cursor.position()).blockNumber()
                    if self._rx_want_timestamp:
                        self._insert_timestamp(cursor)
                        self._rx_want_timestamp = False
                    if attrs["fg"] is None:
                        line_color, bold = \
                            ConsoleWidget._line_color(tok, base_fg)
                        fmt = QTextCharFormat()
                        fmt.setForeground(QColor(line_color))
                        if bold:
                            fmt.setFontWeight(QFont.Bold)
                    else:
                        fmt = self._char_format(attrs, base_fg)
                    cursor.insertText(tok, fmt)
                    self._rx_line_empty = False
                i += 1
        if first_block is None:
            first_block = self.view.document().blockCount() - 1
        self._tag_blocks(first_block, "rx")
        self._scroll()
        self._trim_scrollback()

    def _text_allowed(self, text: str) -> bool:
        """Filter gate for a whole chunk (fast reject before parsing)."""
        if not self.filter_text:
            return True
        return any(self._line_allowed(ln)
                   for ln in text.splitlines())

    def _char_format(self, attrs, base_fg):
        fg = attrs["fg"] or base_fg
        bg = attrs["bg"]
        if attrs["reverse"]:
            fg, bg = bg or self.bg_color, attrs["fg"] or base_fg
        if attrs["dim"]:
            fg = _blend(fg, self.bg_color, 0.55)

        fmt = QTextCharFormat()
        fmt.setForeground(QColor(fg))
        if bg:
            fmt.setBackground(QColor(bg))
        if attrs["bold"]:
            fmt.setFontWeight(QFont.Bold)
        fmt.setFontItalic(attrs["italic"])
        fmt.setFontUnderline(attrs["underline"])
        return fmt

    def _scroll(self):
        if self.check_autoscroll.isChecked():
            bar = self.view.verticalScrollBar()
            bar.setValue(bar.maximum())

    # ------------------------------------------------------------ annotate
    def set_capture_buffer(self, buffer):
        """Bind the application-level CaptureBuffer (one main-window
        instance shared by every console and node 06)."""
        self._capture_buffer = buffer
        self._update_capture_hint()

    def annotations(self):
        """This console's annotations, in selection order (copy)."""
        return list(self._annotations)

    def _capture_active(self) -> bool:
        """True while either capture mode (Annotate / Record) is on."""
        return bool(self.btn_annotate.isChecked()
                    or self.btn_record.isChecked())

    def _record_active(self) -> bool:
        """True while Record (one step per TX) is the active mode."""
        return bool(self.btn_record.isChecked())

    def _on_capture_mode_toggled(self, _button, _checked) -> None:
        """Refresh the right-click hint for the active capture mode."""
        self._update_capture_hint()

    def _update_capture_hint(self):
        """One-line mode hint; Generate has no toolbar button."""
        label = getattr(self, "lbl_capture_hint", None)
        if label is None:
            return
        if not self._capture_active():
            label.setText(
                "Select Annotate or Record, then right-click the log to "
                "build steps.")
        elif self._record_active():
            label.setText(
                "Right-click TX/RX -> Mark -> Generate N steps.")
        else:
            label.setText(
                "Right-click TX/RX -> Mark -> Generate 1 step.")
        label.setStyleSheet("color: rgb(102, 102, 102);")

    def _on_annotate_toggled(self, checked):
        """Backward-compatible entry point used by callers/tests."""
        self._on_capture_mode_toggled(self.btn_annotate, bool(checked))

    def _tag_blocks(self, first_block, kind):
        """Record the provenance of every block an append touched."""
        for number in range(max(first_block, 0),
                            self.view.document().blockCount()):
            self._block_kinds[number] = kind

    def _trim_scrollback(self):
        """Keep at most MAX_SCROLLBACK_BLOCKS lines on screen (M250).

        Trimming the top of the document renumbers every remaining
        block, so the provenance map and the annotation positions are
        shifted by the same amount; annotations that lived in the
        dropped text are forgotten (their text is already captured)."""
        document = self.view.document()
        excess = document.blockCount() - MAX_SCROLLBACK_BLOCKS
        if excess < _TRIM_CHUNK:
            return
        keep_from = document.findBlockByNumber(excess)
        if not keep_from.isValid():
            return
        cut = keep_from.position()
        if cut <= 0:
            return
        cursor = QTextCursor(document)
        cursor.setPosition(0)
        cursor.setPosition(cut, QTextCursor.MoveMode.KeepAnchor)
        cursor.removeSelectedText()
        self._block_kinds = {
            number - excess: kind
            for number, kind in self._block_kinds.items()
            if number >= excess}
        if self._annotations:
            for note in self._annotations:
                if note.position >= 0:
                    note.position -= cut
            self._annotations = [note for note in self._annotations
                                 if note.position >= 0]

    def _selection(self):
        """``(text, source, position)`` of the current selection.

        F8: a TX selection always expands to the complete command block;
        a TX/RX mix, a cross-TX selection or a cross-RX-block selection
        is rejected (return empty).  RX substrings inside one RX block
        are allowed because boot logs often need a keyword, not the whole
        line.
        """
        cursor = self.view.textCursor()
        if not cursor.hasSelection():
            return "", "", -1
        start = min(cursor.selectionStart(), cursor.selectionEnd())
        end = max(cursor.selectionStart(), cursor.selectionEnd())
        document = self.view.document()
        start_block = document.findBlock(start).blockNumber()
        # selectionEnd is an exclusive boundary: when it sits exactly at
        # the start of the next block that block is not selected.
        end_block = document.findBlock(max(start, end - 1)).blockNumber()
        if start_block != end_block:
            return "", "", -1
        block = document.findBlock(start)
        source = self._block_kinds.get(block.blockNumber(), "")
        if source not in ("tx", "rx"):
            return "", "", -1
        if source == "tx":
            text = block.text().strip()
            # an optional timestamp prefix is display-only, never part
            # of the command
            text = re.sub(
                r"^\[[0-9]{2}:[0-9]{2}:[0-9]{2}\.[0-9]{3}\]\s*", "",
                text)
            if not text:
                return "", "", -1
            return text, "tx", block.position()
        text = cursor.selectedText().replace("\u2029", "\n").strip()
        if not text:
            return "", "", -1
        return text, "rx", start

    def _tx_selection_cursor(self, position):
        """A cursor selecting the complete TX command block."""
        block = self.view.document().findBlock(position)
        cursor = QTextCursor(self.view.document())
        cursor.setPosition(block.position())
        cursor.setPosition(block.position() + len(block.text()),
                           QTextCursor.KeepAnchor)
        return cursor

    def selection_kind(self):
        """``command`` for a TX selection, ``rx`` for RX, ``""`` otherwise
        (SYS lines and empty selections are not annotatable)."""
        _text, source, _position = self._selection()
        if source == "tx":
            return ANNOTATION_COMMAND
        if source == "rx":
            return "rx"
        return ""

    def annotate_selection(self, kind):
        """Tag the current selection and paint its highlight.

        TX selections accept ``command`` only; RX selections accept
        ``expect_pass`` / ``expect_fail`` / ``interaction``.  Returns
        True when applied.
        """
        if not self._capture_active() or kind not in ANNOTATION_KINDS:
            return False
        text, source, position = self._selection()
        if not text or source not in ("tx", "rx"):
            return False
        if source == "tx" and kind != ANNOTATION_COMMAND:
            return False
        if source == "rx" and kind not in (ANNOTATION_EXPECT_PASS,
                                           ANNOTATION_EXPECT_FAIL,
                                           ANNOTATION_INTERACTION):
            return False
        cursor = self.view.textCursor()
        if source == "tx":
            # F8: annotate the full command block, not the partial drag
            cursor = self._tx_selection_cursor(position)
            selection = "full_tx"
        else:
            block = self.view.document().findBlock(position)
            whole = re.sub(
                r"^\[[0-9]{2}:[0-9]{2}:[0-9]{2}\.[0-9]{3}\]\s*", "",
                block.text()).strip()
            selection = "full_rx" if text == whole else "partial_rx"
            if kind == ANNOTATION_INTERACTION:
                selection = "interaction"
        fmt = QTextCharFormat()
        fmt.setBackground(_ANNOTATION_HIGHLIGHTS[kind])
        cursor.mergeCharFormat(fmt)
        self.view.setTextCursor(cursor)
        self._annotations.append(CaptureAnnotation(
            text, kind, self.role_key, position=position,
            selection=selection))
        return True

    def _on_view_context_menu(self, pos):
        if not self._capture_active():
            menu = self.view.createStandardContextMenu()
            menu.exec(self.view.mapToGlobal(pos))
            return
        _text, source, _position = self._selection()
        menu = QMenu(self.view)
        mark_menu = menu.addMenu("Mark")
        if source == "tx":
            mark_menu.addAction(
                "Command (full TX line)",
                lambda: self.annotate_selection(ANNOTATION_COMMAND))
        elif source == "rx":
            mark_menu.addAction(
                "Expected PASS (RX selection)",
                lambda: self.annotate_selection(ANNOTATION_EXPECT_PASS))
            mark_menu.addAction(
                "Expected FAIL (RX selection)",
                lambda: self.annotate_selection(ANNOTATION_EXPECT_FAIL))
            mark_menu.addAction(
                "Yes/No interaction (RX selection)",
                lambda: self.annotate_selection(ANNOTATION_INTERACTION))
        else:
            mark_menu.setEnabled(False)
            action = mark_menu.addAction("Select TX / RX text first")
            action.setEnabled(False)
        menu.addSeparator()
        if not self._annotations:
            action = menu.addAction("Generate steps (No annotations yet)")
            action.setEnabled(False)
        else:
            factory = (annotations_to_recorded_steps
                       if self._record_active() else annotations_to_steps)
            try:
                count = len(factory(
                    self._annotations, self.role_key,
                    name_prefix="preview"))
            except Exception:            # noqa: BLE001 - menu must open
                count = 1
            action = menu.addAction(
                f"Generate {count} step" + ("" if count == 1 else "s"))
            action.setEnabled(self._capture_buffer is not None
                              and count > 0)
            if self._capture_buffer is None:
                action.setToolTip("No capture buffer bound")
            else:
                action.triggered.connect(self._generate_step)
        menu.exec(self.view.mapToGlobal(pos))

    def _generate_step(self, _checked=False):
        """Draft FCT steps from this console's annotations.

        Annotate mode combines the whole console into one step; Record
        mode uses ``annotations_to_recorded_steps`` so every TX becomes
        its own step and RX stays with its command.  The steps are
        appended to the application CaptureBuffer; the console
        annotations are consumed.  Nothing touches the project YAML
        (only node 07 applies the sequence).
        """
        if self._capture_buffer is None or not self._annotations:
            return None
        factory = (annotations_to_recorded_steps if self._record_active()
                   else annotations_to_steps)
        steps = factory(
            self._annotations, self.role_key,
            name_prefix=(f"Console {self.role_key} record"
                         if self._record_active()
                         else f"Console {self.role_key} capture"))
        if not steps:
            return None
        label = (f"Console {self.role_key} record"
                 if self._record_active()
                 else f"Console {self.role_key} capture")
        groups = [self._annotations] + [[] for _ in steps[1:]]
        self._capture_buffer.add_batch(steps, groups, label=label)
        self._annotations = []
        return steps[-1]

    # ------------------------------------------------------------ actions
    def clear_all(self):
        self.view.clear()
        self.decoder.reset()
        self._rx_own_line = False
        self._rx_line_empty = True
        self._rx_want_timestamp = False
        self._rx_pending_cr = False
        self._annotations = []
        self._block_kinds = {}

    def save_log(self):
        stamp = datetime.datetime.now().strftime("%Y%m%d_%H%M%S")
        suggested = f"{self.default_filename}_{stamp}.txt"
        path, _ = QFileDialog.getSaveFileName(
            self, "Save console log", suggested,
            "Text files (*.txt);;All files (*)")
        if path:
            with open(path, "w", encoding="utf-8") as f:
                f.write(self.view.toPlainText())
            self.append_message(
                "SYS", f"Log saved: {path}", color=self.palette["sys"])
