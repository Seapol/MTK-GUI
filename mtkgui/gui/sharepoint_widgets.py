# -*- coding: utf-8 -*-
"""Reusable widgets for the SharePoint Center dialog (Ocean clean style)."""
from __future__ import annotations

from pathlib import Path

from PySide6.QtCore import QPointF, QRectF, Qt, Signal
from PySide6.QtGui import QColor, QFont, QFontMetrics, QLinearGradient, QPainter, QPainterPath, QPen
from PySide6.QtWidgets import (
    QCheckBox,
    QComboBox,
    QCompleter,
    QDialog,
    QFileDialog,
    QFrame,
    QGridLayout,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QPlainTextEdit,
    QPushButton,
    QScrollArea,
    QSizePolicy,
    QVBoxLayout,
    QWidget,
)

from mtkgui.gui.dialog_sizing import fit_dialog

from mtkgui.engine.station_upload import (
    hhmm_valid,
    normalize_hhmm,
    parse_project_folder_name,
    time_presets,
)

SP_CENTER_QSS = """
QDialog#spCenter { background-color: #eaf1f7; }
QWidget#spPage { background-color: #eaf1f7; }
QFrame#spCard { background-color: #ffffff; border: 1px solid #c3d4e2; border-radius: 8px; }
QFrame#spSubCard { background-color: #f4f8fc; border: 1px solid #d3e4f2; border-radius: 6px; }
QFrame#spThinLine { background-color: #dbe6ef; border: none; min-height: 1px; max-height: 1px; }
QFrame#spProjectCard { background-color: #f8fbfe; border: 1px solid #c3d4e2; border-radius: 6px; }
QFrame#spProjectCard[selected="true"] { background-color: #edf5fc; border: 1px solid #6fa9d2; }
QPushButton#primaryBtn { background-color: #1f6fa8; color: #ffffff; border: none; border-radius: 5px; padding: 8px 18px; font-weight: 700; }
QPushButton#primaryBtn:disabled { background-color: #dfe7ee; color: #8b99a8; }
QPushButton#ghostBtn { background-color: #ffffff; color: #173049; border: 1px solid #c3d4e2; border-radius: 5px; padding: 7px 18px; }
QPushButton#ghostBtn:disabled { background-color: #eef3f7; color: #8b99a8; }
QPushButton#dangerBtn { background-color: #ffffff; color: #b54a44; border: 1px solid #d7a29e; border-radius: 5px; padding: 7px 18px; font-weight: 600; }
QPushButton#stepActive { background-color: #1f6fa8; color: #ffffff; border: 1px solid #1f6fa8; border-radius: 6px; padding: 9px 10px; font-weight: 700; font-size: 13px; }
QPushButton#stepDone { background-color: #ffffff; color: #1a5d8f; border: 1px solid #c3d4e2; border-radius: 6px; padding: 9px 10px; font-weight: 600; font-size: 13px; }
QPushButton#stepIdle { background-color: #f2f6fa; color: #4f6a83; border: 1px solid #c3d4e2; border-radius: 6px; padding: 9px 10px; font-weight: 500; font-size: 13px; }
QPushButton#cardConfigBtn { background-color: #ffffff; color: #173049; border: 1px solid #c3d4e2; border-radius: 4px; padding: 2px 8px; font-size: 10px; }
QComboBox { background-color: #ffffff; color: #173049; border: 1px solid #c3d4e2; border-radius: 5px; padding: 4px 8px; min-height: 22px; }
QComboBox:focus { border: 1px solid #1f6fa8; }
QLineEdit { background-color: #ffffff; color: #173049; border: 1px solid #c3d4e2; border-radius: 5px; padding: 5px 8px; min-height: 22px; }
QLineEdit:focus { border: 1px solid #1f6fa8; }
QLineEdit[invalid="true"] { border: 1px solid #b54a44; background-color: #fff7f6; }
QLineEdit[valid="true"] { border: 1px solid #2a7fb8; }
QPlainTextEdit { background-color: #ffffff; color: #173049; border: 1px solid #c3d4e2; border-radius: 5px; padding: 8px; }
QPlainTextEdit:focus { border: 1px solid #1f6fa8; }
QPlainTextEdit[invalid="true"] { border: 1px solid #b54a44; background-color: #fff7f6; }
QPlainTextEdit[valid="true"] { border: 1px solid #2a7fb8; }
QSpinBox { background-color: #ffffff; color: #173049; border: 1px solid #c3d4e2; border-radius: 5px; padding: 4px 6px; min-height: 22px; }
QCheckBox { color: #173049; }
QTabWidget::pane { border: 1px solid #c3d4e2; background-color: #ffffff; border-radius: 6px; }
QScrollArea { border: none; background: transparent; }
QScrollArea > QWidget > QWidget { background-color: transparent; }
QScrollBar:vertical { background-color: #eef3f7; width: 10px; margin: 0; }
QScrollBar::handle:vertical { background-color: #b7c8d8; min-height: 28px; border-radius: 5px; }
QScrollBar::add-line:vertical, QScrollBar::sub-line:vertical { height: 0; }
QLabel#hintText { color: #4f6a83; font-size: 12px; }
QLabel#muted { color: #6b7e91; font-size: 11px; }
QLabel#sectionTitle { color: #173049; font-size: 16px; font-weight: 700; }
QLabel#okText { color: #1e7a46; font-size: 12px; font-weight: 600; }
QLabel#errText { color: #b54a44; font-size: 12px; font-weight: 600; }
"""


def label(text: str, *, object_name: str = "", size: int | None = None,
          bold: bool = False, color: str | None = None, wrap: bool = False,
          align=None) -> QLabel:
    widget = QLabel(str(text))
    if object_name:
        widget.setObjectName(object_name)
    if wrap:
        widget.setWordWrap(True)
    if align is not None:
        widget.setAlignment(align)
    styles = []
    if size:
        styles.append(f"font-size: {size}px")
    if bold:
        styles.append("font-weight: 700")
    if color:
        styles.append(f"color: {color}")
    if styles:
        widget.setStyleSheet("QLabel { " + "; ".join(styles) + "; background: transparent; }")
    return widget


def pill(text: str, bg: str, fg: str, border: str | None = None,
         size: int = 10) -> QLabel:
    widget = QLabel(str(text))
    widget.setAlignment(Qt.AlignmentFlag.AlignCenter)
    widget.setSizePolicy(QSizePolicy.Policy.Fixed, QSizePolicy.Policy.Fixed)
    widget.setStyleSheet(
        f"QLabel {{ background-color: {bg}; color: {fg}; "
        f"border: 1px solid {border or bg}; border-radius: 9px; "
        f"padding: 2px 8px; font-size: {size}px; font-weight: 700; }}")
    return widget


def _fit_button(button: QPushButton, text: str,
                width: int | None) -> QPushButton:
    """Lock a button to a width that always fits its label.

    The requested width is a design minimum; the actual fixed width is
    expanded by the current font metrics (+ horizontal button padding) so
    a label such as "Remove" or "Save to station config" can never be
    clipped under a different Windows font / DPI setting.
    """
    if not width:
        return button
    text_width = QFontMetrics(button.font()).horizontalAdvance(
        text.replace("&&", "&"))
    button.setFixedWidth(max(int(width), text_width + 42))
    return button


def primary_btn(text: str, width: int | None = None) -> QPushButton:
    button = QPushButton(text)
    button.setObjectName("primaryBtn")
    return _fit_button(button, text, width)


def ghost_btn(text: str, width: int | None = None) -> QPushButton:
    button = QPushButton(text)
    button.setObjectName("ghostBtn")
    return _fit_button(button, text, width)


def danger_btn(text: str, width: int | None = None) -> QPushButton:
    button = QPushButton(text)
    button.setObjectName("dangerBtn")
    return _fit_button(button, text, width)


def hline() -> QFrame:
    line = QFrame()
    line.setObjectName("spThinLine")
    line.setFixedHeight(1)
    return line


def card_frame(object_name: str = "spCard") -> tuple[QFrame, QVBoxLayout]:
    frame = QFrame()
    frame.setObjectName(object_name)
    layout = QVBoxLayout(frame)
    layout.setContentsMargins(18, 13, 18, 13)
    layout.setSpacing(8)
    return frame, layout


def section_header(layout: QVBoxLayout, number: str, title: str,
                   right_hint: str = "") -> None:
    row = QHBoxLayout()
    row.setSpacing(9)
    row.addWidget(pill(number, "#e2ecf4", "#1a5d8f", "#c3d4e2", 10))
    row.addWidget(label(title, object_name="sectionTitle"))
    row.addStretch(1)
    if right_hint:
        row.addWidget(label(right_hint, object_name="hintText"))
    layout.addLayout(row)


class ElidedLabel(QLabel):
    """A one-line QLabel that middle-elides when its width shrinks."""

    def __init__(self, text: str = "", parent=None):
        super().__init__(parent)
        self._full_text = str(text or "")
        self.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Fixed)
        self.setMinimumWidth(20)
        self.setText(self._full_text)

    def set_full_text(self, text: str) -> None:
        self._full_text = str(text or "")
        self.setToolTip(self._full_text)
        self._apply_elide()

    def resizeEvent(self, event):  # noqa: N802 - Qt override
        super().resizeEvent(event)
        self._apply_elide()

    def _apply_elide(self) -> None:
        metrics = QFontMetrics(self.font())
        text = metrics.elidedText(self._full_text,
                                  Qt.TextElideMode.ElideMiddle,
                                  max(12, self.width()))
        if text != self.text():
            self.setText(text)


class VolumeSpeedChart(QWidget):
    """Daily/period report bars with an average-speed overlay line."""

    def __init__(self, parent=None):
        super().__init__(parent)
        self.rows: list[dict] = []
        self.setMinimumHeight(190)
        self.setSizePolicy(QSizePolicy.Policy.Expanding,
                           QSizePolicy.Policy.Expanding)

    def set_rows(self, rows: list[dict]) -> None:
        self.rows = list(rows or [])
        self.update()

    def paintEvent(self, event):  # noqa: N802 - Qt override
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing, True)
        width, height = self.width(), self.height()
        left, right, top, bottom = 40, 38, 14, 27
        plot_w = max(40, width - left - right)
        plot_h = max(30, height - top - bottom)
        font = QFont()
        font.setPixelSize(9)
        painter.setFont(font)
        if not self.rows:
            painter.setPen(QColor("#6b7e91"))
            painter.drawText(QRectF(0, 0, width, height),
                             Qt.AlignmentFlag.AlignCenter,
                             "No upload history in this period yet.")
            painter.end()
            return
        max_reports = max([1.0] + [float(r.get("reports") or 0)
                                   + float(r.get("failed") or 0)
                                   for r in self.rows])
        # round up to a friendly step
        step = 1.0
        for candidate in (1, 2, 5, 10, 20, 25, 50, 100, 200, 250, 500,
                          1000, 2000, 5000):
            if max_reports <= candidate * 5:
                step = float(candidate)
                break
        else:
            step = max_reports / 5.0
        axis_max = step * 5.0
        max_speed = max([0.5] + [float(r.get("avg_speed_mbps") or 0)
                                 for r in self.rows])
        speed_step = max_speed / 5.0 or 0.5

        def y_rep(value: float) -> float:
            return top + plot_h * (1.0 - min(axis_max, value) / axis_max)

        def y_speed(value: float) -> float:
            return top + plot_h * (1.0 - min(max_speed, value) / max_speed)

        for index in range(6):
            y = y_rep(step * index)
            painter.setPen(QPen(QColor("#dbe6ef"), 1))
            painter.drawLine(int(left), int(y), int(left + plot_w), int(y))
            painter.setPen(QColor("#7a8794"))
            rep_label = f"{step * index:g}"
            painter.drawText(QRectF(0, y - 7, left - 6, 14),
                             Qt.AlignmentFlag.AlignRight
                             | Qt.AlignmentFlag.AlignVCenter, rep_label)
            speed_label = "0" if index == 0 else f"{speed_step * index:.1f}"
            painter.drawText(QRectF(left + plot_w + 6, y - 7, right - 6, 14),
                             Qt.AlignmentFlag.AlignLeft
                             | Qt.AlignmentFlag.AlignVCenter, speed_label)
        painter.setPen(QPen(QColor("#a9bdce"), 1))
        painter.drawLine(int(left), int(top + plot_h),
                         int(left + plot_w), int(top + plot_h))

        slot = plot_w / max(1, len(self.rows))
        bar_w = min(26.0, max(8.0, slot * 0.45))
        points: list[QPointF] = []
        for index, row in enumerate(self.rows):
            center_x = left + slot * (index + 0.5)
            reports = float(row.get("reports") or 0)
            failed = float(row.get("failed") or 0)
            base_y = top + plot_h
            top_y = y_rep(reports)
            painter.setPen(Qt.PenStyle.NoPen)
            gradient = QLinearGradient(0, top_y, 0, base_y)
            gradient.setColorAt(0.0, QColor("#2f8ac9"))
            gradient.setColorAt(1.0, QColor("#1f6fa8"))
            painter.setBrush(gradient)
            x = center_x - bar_w / 2.0
            if reports > 0:
                painter.drawRoundedRect(
                    QRectF(x, top_y, bar_w, base_y - top_y), 2.5, 2.5)
            if failed > 0:
                fail_h = max(3.0, plot_h * failed / axis_max)
                painter.setBrush(QColor("#b54a44"))
                painter.drawRect(QRectF(x, top_y - fail_h, bar_w, fail_h))
            speed = row.get("avg_speed_mbps")
            if speed is not None:
                points.append(QPointF(center_x, y_speed(float(speed))))
            painter.setPen(QColor("#5f7388"))
            painter.drawText(
                QRectF(center_x - 30, top + plot_h + 5, 60, 15),
                Qt.AlignmentFlag.AlignHCenter | Qt.AlignmentFlag.AlignTop,
                str(row.get("label") or ""))
        if len(points) >= 2:
            path = QPainterPath(points[0])
            for point in points[1:]:
                path.lineTo(point)
            painter.setBrush(Qt.BrushStyle.NoBrush)
            painter.setPen(QPen(QColor("#0f8b8d"), 2.2,
                                Qt.PenStyle.SolidLine,
                                Qt.PenCapStyle.RoundCap,
                                Qt.PenJoinStyle.RoundJoin))
            painter.drawPath(path)
        for point in points:
            painter.setPen(QPen(QColor("#0f8b8d"), 1.8))
            painter.setBrush(QColor("#ffffff"))
            painter.drawEllipse(point, 3.2, 3.2)
        painter.setPen(QColor("#7a8794"))
        painter.drawText(QRectF(left + plot_w - 24, 0, 32, 12),
                         Qt.AlignmentFlag.AlignRight
                         | Qt.AlignmentFlag.AlignVCenter, "MB/s")
        painter.end()


class SpeedHistogram(QWidget):
    """Share-of-files histogram across effective speed buckets."""

    def __init__(self, parent=None):
        super().__init__(parent)
        self.buckets: list[dict] = []
        self.setMinimumHeight(178)
        self.setSizePolicy(QSizePolicy.Policy.Expanding,
                           QSizePolicy.Policy.Expanding)

    def set_buckets(self, buckets: list[dict]) -> None:
        self.buckets = list(buckets or [])
        self.update()

    def paintEvent(self, event):  # noqa: N802 - Qt override
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing, True)
        width, height = self.width(), self.height()
        left, right, top, bottom = 12, 12, 22, 26
        plot_w = max(40, width - left - right)
        plot_h = max(20, height - top - bottom)
        font = QFont()
        font.setPixelSize(9)
        painter.setFont(font)
        if not self.buckets or all(float(b.get("share") or 0) <= 0
                                   for b in self.buckets):
            painter.setPen(QColor("#6b7e91"))
            painter.drawText(QRectF(0, 0, width, height),
                             Qt.AlignmentFlag.AlignCenter,
                             "No speed samples yet.")
            painter.end()
            return
        max_share = max([1.0] + [float(b.get("share") or 0)
                                 for b in self.buckets])
        slot = plot_w / len(self.buckets)
        bar_w = min(38.0, max(12.0, slot * 0.52))
        for index, bucket in enumerate(self.buckets):
            share = float(bucket.get("share") or 0)
            center_x = left + slot * (index + 0.5)
            bar_h = plot_h * share / max_share if share > 0 else 0
            top_y = top + plot_h - bar_h
            x = center_x - bar_w / 2.0
            painter.setPen(Qt.PenStyle.NoPen)
            gradient = QLinearGradient(0, top_y, 0, top + plot_h)
            gradient.setColorAt(0.0, QColor("#3f97d1"))
            gradient.setColorAt(1.0, QColor("#1f6fa8"))
            painter.setBrush(gradient)
            if share > 0:
                painter.drawRoundedRect(
                    QRectF(x, top_y, bar_w, bar_h), 2.5, 2.5)
            painter.setPen(QColor("#173049"))
            if share > 0:
                painter.drawText(QRectF(center_x - 24, top_y - 15, 48, 13),
                                 Qt.AlignmentFlag.AlignCenter,
                                 f"{share:.0f}%")
            painter.setPen(QColor("#5f7388"))
            painter.drawText(
                QRectF(center_x - 26, top + plot_h + 4, 52, 15),
                Qt.AlignmentFlag.AlignHCenter
                | Qt.AlignmentFlag.AlignTop,
                str(bucket.get("label") or ""))
        painter.end()


class HashEditDialog(QDialog):
    """Full-value editor for a long SharePoint session cookie hash.

    The compact row on Page 1 only shows a symbolic slice of the value;
    this dialog gives the operator a multi-line editor with live length /
    format validation.  Apply is enabled only when the value is valid.
    """

    def __init__(self, parent=None, *, name: str, tag_text: str,
                 expected: int, value: str = "", validator=None,
                 clean_fn=None):
        super().__init__(parent)
        self.setObjectName("spCenter")
        self.setWindowTitle(f"Edit {name}")
        self.setModal(True)
        self._name = str(name)
        self._expected = int(expected)
        self._validator = validator or (lambda _raw: "")
        self._clean_fn = clean_fn or (lambda raw: str(raw or "").strip())
        if parent is not None and parent.styleSheet():
            self.setStyleSheet(parent.styleSheet())
        layout = QVBoxLayout(self)
        layout.setContentsMargins(20, 16, 20, 14)
        layout.setSpacing(10)

        head = QHBoxLayout()
        head.setSpacing(9)
        head.addWidget(label(f"Edit {name}", size=16, bold=True))
        head.addWidget(pill(tag_text, "#e8f1fa", "#1a5d8f",
                            "#c3d4e2", 8))
        head.addStretch(1)
        head.addWidget(label(
            f"Expected length: {expected:,} characters",
            size=10, color="#6b7e91"))
        layout.addLayout(head)
        layout.addWidget(label(
            f"Paste the complete {name} cookie value. Line breaks and "
            f"spaces are ignored; a full {name}=… line is accepted.",
            size=11, color="#4f6a83", wrap=True))

        self.editor = QPlainTextEdit()
        self.editor.setPlaceholderText(
            f"Paste the full {name} value here…")
        self.editor.setLineWrapMode(
            QPlainTextEdit.LineWrapMode.WidgetWidth)
        self.editor.setMinimumHeight(170)
        self.editor.setStyleSheet(
            'QPlainTextEdit { font-family: "Menlo", "Consolas", '
            '"Courier New", monospace; font-size: 11px; }')
        self.editor.setPlainText(str(value or ""))
        self.editor.textChanged.connect(self._on_changed)
        layout.addWidget(self.editor, 1)

        foot = QHBoxLayout()
        self.status_label = label("", size=11, color="#6b7e91")
        foot.addWidget(self.status_label, 1)
        self.count_label = label("", size=10, color="#6b7e91")
        foot.addWidget(self.count_label)
        layout.addLayout(foot)

        buttons = QHBoxLayout()
        self.btn_clear = ghost_btn("Clear", 84)
        self.btn_clear.clicked.connect(self._clear_editor)
        buttons.addWidget(self.btn_clear)
        buttons.addStretch(1)
        self.btn_cancel = ghost_btn("Cancel", 92)
        self.btn_cancel.clicked.connect(self.reject)
        self.btn_apply = primary_btn("Apply", 104)
        self.btn_apply.setDefault(True)
        self.btn_apply.clicked.connect(self.accept)
        buttons.addWidget(self.btn_cancel)
        buttons.addWidget(self.btn_apply)
        layout.addLayout(buttons)

        fit_dialog(self, 760, 380)
        self.editor.setFocus()
        self._on_changed()

    def cleaned_value(self) -> str:
        return self._clean_fn(self.editor.toPlainText())

    value = cleaned_value

    def _clear_editor(self) -> None:
        self.editor.clear()
        self.editor.setFocus()

    def _on_changed(self) -> None:
        raw = self.editor.toPlainText()
        value = self._clean_fn(raw) if raw.strip() else ""
        self.count_label.setText(
            f"Length {len(value):,} / {self._expected:,}")
        problem = self._validator(raw)
        if not raw.strip():
            self.status_label.setText(
                f"Paste the complete {self._name} value.")
            self.status_label.setStyleSheet(
                "QLabel { color: #6b7e91; font-size: 11px; }")
            self.editor.setProperty("invalid", False)
            self.editor.setProperty("valid", False)
            enabled = False
        elif problem:
            self.status_label.setText("⚠ " + problem)
            self.status_label.setStyleSheet(
                "QLabel { color: #b54a44; font-size: 11px; "
                "font-weight: 600; }")
            self.editor.setProperty("invalid", True)
            self.editor.setProperty("valid", False)
            enabled = False
        else:
            self.status_label.setText(
                "✓ Format OK · Length matched — ready to apply.")
            self.status_label.setStyleSheet(
                "QLabel { color: #1e7a46; font-size: 11px; "
                "font-weight: 600; }")
            self.editor.setProperty("invalid", False)
            self.editor.setProperty("valid", True)
            enabled = True
        self.editor.style().unpolish(self.editor)
        self.editor.style().polish(self.editor)
        self.btn_apply.setEnabled(enabled)


class TimeDropdown(QComboBox):
    """Editable 48-preset (30 min) HH:MM selector, typed times accepted."""

    def __init__(self, value: str = "17:00", parent=None):
        super().__init__(parent)
        self.setEditable(True)
        self.setInsertPolicy(QComboBox.InsertPolicy.NoInsert)
        self.addItems(time_presets())
        self.setMaximumWidth(104)
        self.setToolTip("Pick a 30-minute preset or type any HH:MM time "
                        "(for example 17:25).")
        completer = self.completer()
        if completer is not None:
            completer.setCompletionMode(
                QCompleter.CompletionMode.PopupCompletion)
            completer.setFilterMode(Qt.MatchFlag.MatchContains)
        self.set_time(value)
        self.editTextChanged.connect(self._validate)

    def set_time(self, value: str) -> None:
        text = normalize_hhmm(value, "17:00")
        index = self.findText(text)
        if index >= 0:
            self.setCurrentIndex(index)
        else:
            self.setEditText(text)
        self._validate(text)

    def time_value(self) -> str:
        raw = self.currentText().strip()
        return normalize_hhmm(raw, "17:00") if hhmm_valid(raw) else ""

    def is_valid(self) -> bool:
        return hhmm_valid(self.currentText().strip())

    def _validate(self, text: str) -> None:
        valid = hhmm_valid(text.strip())
        self.setProperty("invalid", not valid)
        self.style().unpolish(self)
        self.style().polish(self)


# ============================================================ project cards
class ProjectCard(QFrame):
    """Compact project card: checkbox / Core ID / small name / path / Config."""

    changed = Signal()
    configure = Signal(object)

    def __init__(self, project: dict, parent=None):
        super().__init__(parent)
        self.project = dict(project)
        self.setObjectName("spProjectCard")
        self.setMinimumSize(160, 94)
        self.setSizePolicy(QSizePolicy.Policy.Expanding,
                           QSizePolicy.Policy.Fixed)
        layout = QVBoxLayout(self)
        layout.setContentsMargins(8, 7, 8, 6)
        layout.setSpacing(2)
        top = QHBoxLayout()
        top.setSpacing(5)
        self.checkbox = QCheckBox()
        self.checkbox.setChecked(bool(self.project.get("enabled", True)))
        self.checkbox.setToolTip("Checked = upload this project; "
                                 "unchecked = configured but skipped")
        self.checkbox.toggled.connect(self._on_toggled)
        top.addWidget(self.checkbox)
        self.core_label = label(self.project.get("core_id") or "",
                                size=12, bold=True)
        top.addWidget(self.core_label)
        top.addStretch(1)
        self.btn_config = QPushButton("Config…")
        self.btn_config.setObjectName("cardConfigBtn")
        self.btn_config.setFixedWidth(72)
        self.btn_config.clicked.connect(lambda: self.configure.emit(self))
        top.addWidget(self.btn_config)
        layout.addLayout(top)
        self.name_label = label(self.project.get("project_name") or "",
                                size=9, color="#3f5d78")
        self.name_label.setToolTip("Project name")
        layout.addWidget(self.name_label)
        self.path_label = ElidedLabel(self.project.get("path") or "")
        self.path_label.setStyleSheet(
            "QLabel { color: #6b7e91; font-size: 9px; "
            "background: transparent; }")
        layout.addWidget(self.path_label)
        self._refresh_style()

    def _on_toggled(self, checked: bool) -> None:
        self.project["enabled"] = bool(checked)
        self._refresh_style()
        self.changed.emit()

    def _refresh_style(self) -> None:
        self.setProperty("selected", "false")
        self.style().unpolish(self)
        self.style().polish(self)

    def is_checked(self) -> bool:
        return self.checkbox.isChecked()

    def set_checked(self, checked: bool) -> None:
        self.checkbox.setChecked(bool(checked))

    def update_project(self, project: dict) -> None:
        self.project = dict(project)
        self.checkbox.blockSignals(True)
        self.checkbox.setChecked(bool(self.project.get("enabled", True)))
        self.checkbox.blockSignals(False)
        self.name_label.setText(self.project.get("project_name") or "")
        self.path_label.set_full_text(self.project.get("path") or "")
        self._refresh_style()

    def current(self) -> dict:
        data = dict(self.project)
        data["enabled"] = self.is_checked()
        return data


class ProjectConfigDialog(QDialog):
    """Edit one project card's report folder + enabled flag."""

    def __init__(self, project: dict, parent=None):
        super().__init__(parent)
        self.setWindowTitle("Project card configuration")
        self.setModal(True)
        self.resize(560, 240)
        self._project = dict(project)
        layout = QVBoxLayout(self)
        layout.setContentsMargins(18, 16, 18, 14)
        layout.setSpacing(9)
        layout.addWidget(label(
            f"{project.get('core_id') or ''}  ·  "
            f"{project.get('project_name') or ''}", size=15, bold=True))
        layout.addWidget(label(
            "Local DUT report folder for this Core ID. Uploads go to "
            "<remote folder>/"
            f"{project.get('core_id') or '<Core ID>'}/ on SharePoint.",
            object_name="hintText", wrap=True))
        path_row = QHBoxLayout()
        self.path_edit = QLineEdit(str(project.get("path") or ""))
        self.path_edit.setPlaceholderText(r"C:\MTK_Station\work\DUT_Reports\96624\runs")
        path_row.addWidget(self.path_edit, 1)
        browse = ghost_btn("Browse…")
        browse.clicked.connect(self._browse)
        path_row.addWidget(browse)
        layout.addLayout(path_row)
        self.enabled_box = QCheckBox("Enabled for Sync Now / Pack & Upload Now")
        self.enabled_box.setChecked(bool(project.get("enabled", True)))
        layout.addWidget(self.enabled_box)
        self.error_label = label("", object_name="errText", wrap=True)
        layout.addWidget(self.error_label)
        layout.addStretch(1)
        buttons = QHBoxLayout()
        buttons.addStretch(1)
        cancel = ghost_btn("Cancel")
        cancel.clicked.connect(self.reject)
        save = primary_btn("Save card")
        save.clicked.connect(self._save)
        buttons.addWidget(cancel)
        buttons.addWidget(save)
        layout.addLayout(buttons)

    def _browse(self) -> None:
        start = self.path_edit.text().strip() or str(Path.home())
        chosen = QFileDialog.getExistingDirectory(
            self, "Select DUT report folder", start)
        if chosen:
            self.path_edit.setText(chosen)

    def _save(self) -> None:
        path = self.path_edit.text().strip()
        if not path:
            self.error_label.setText("A local DUT report folder is required.")
            return
        self._project["path"] = path
        self._project["enabled"] = self.enabled_box.isChecked()
        self.accept()

    def result_project(self) -> dict:
        return dict(self._project)


class AddProjectsDialog(QDialog):
    """Multi-select browser rooted at the station's DUT report folder."""

    def __init__(self, root, existing_core_ids: set[str] | None = None,
                 parent=None):
        super().__init__(parent)
        self.setWindowTitle("Add DUT report folders")
        self.setModal(True)
        self.resize(680, 460)
        self.root = Path(root).expanduser()
        self.existing = {str(item) for item in (existing_core_ids or set())}
        self._checks: list[tuple[QCheckBox, dict]] = []

        layout = QVBoxLayout(self)
        layout.setContentsMargins(18, 16, 18, 14)
        layout.setSpacing(9)
        layout.addWidget(label("Add DUT report folders", size=16, bold=True))
        layout.addWidget(label(
            "Choose one or more project folders under DUT_Reports. The "
            "leading digits become the Core ID; the rest is the project "
            "name. Nothing is created or copied on disk.",
            object_name="hintText", wrap=True))
        root_row = QHBoxLayout()
        self.root_label = ElidedLabel(str(self.root))
        self.root_label.setStyleSheet("QLabel { color: #3f5d78; font-size: 12px; }")
        root_row.addWidget(self.root_label, 1)
        change = ghost_btn("Change root…")
        change.clicked.connect(self._choose_root)
        root_row.addWidget(change)
        layout.addLayout(root_row)
        self.scroll = QScrollArea()
        self.scroll.setWidgetResizable(True)
        self.scroll.setFrameShape(QFrame.Shape.StyledPanel)
        self.scroll.setStyleSheet(
            "QScrollArea { background: #ffffff; border: 1px solid #c8d9e6; "
            "border-radius: 6px; } "
            "QScrollArea > QWidget > QWidget { background: #ffffff; }")
        self.list_host = QWidget()
        self.list_host.setStyleSheet("background: transparent;")
        self.list_layout = QVBoxLayout(self.list_host)
        self.list_layout.setContentsMargins(8, 8, 8, 8)
        self.list_layout.setSpacing(4)
        self.scroll.setWidget(self.list_host)
        layout.addWidget(self.scroll, 1)
        self.summary = label("0 selected", object_name="hintText")
        layout.addWidget(self.summary)
        buttons = QHBoxLayout()
        buttons.addStretch(1)
        cancel = ghost_btn("Cancel")
        cancel.clicked.connect(self.reject)
        self.add_btn = primary_btn("Add selected folders")
        self.add_btn.setEnabled(False)
        self.add_btn.clicked.connect(self.accept)
        buttons.addWidget(cancel)
        buttons.addWidget(self.add_btn)
        layout.addLayout(buttons)
        self._populate()

    def _choose_root(self) -> None:
        chosen = QFileDialog.getExistingDirectory(
            self, "Choose DUT_Reports folder", str(self.root))
        if chosen:
            self.root = Path(chosen)
            self.root_label.set_full_text(str(self.root))
            self._populate()

    def _populate(self) -> None:
        while self.list_layout.count():
            item = self.list_layout.takeAt(0)
            widget = item.widget()
            if widget is not None:
                widget.deleteLater()
        self._checks = []
        try:
            children = sorted(
                (p for p in self.root.iterdir() if p.is_dir()
                 and not p.name.startswith(".")),
                key=lambda p: p.name.lower())
        except OSError:
            children = []
        if not children:
            hint = label(
                f"No project folders found in:\n{self.root}\n\n"
                "Use Change root… to pick the DUT_Reports directory.",
                object_name="hintText", wrap=True)
            self.list_layout.addWidget(hint)
            self.list_layout.addStretch(1)
            self._refresh_summary()
            return
        for folder in children:
            core_id, project_name = parse_project_folder_name(folder.name)
            report_folder = folder
            # Node 01 default: <work>/DUT_Reports/<Core ID>/runs - a pure
            # numeric core folder whose runs sub-folder holds the reports.
            if (core_id and not project_name
                    and (folder / "runs").is_dir()):
                report_folder = folder / "runs"
                project_name = self._project_name_for_core(core_id)
            elif (folder / "runs").is_dir():
                report_folder = folder / "runs"
            row_host = QWidget()
            row_host.setStyleSheet("background: transparent;")
            row = QHBoxLayout(row_host)
            row.setContentsMargins(4, 3, 4, 3)
            row.setSpacing(8)
            box = QCheckBox(folder.name)
            valid = bool(core_id)
            duplicate = core_id in self.existing
            if not valid:
                box.setEnabled(False)
                box.setToolTip("Folder name must start with a numeric Core ID")
            elif duplicate:
                box.setEnabled(False)
                box.setToolTip(f"Core ID {core_id} is already in the grid")
            row.addWidget(box)
            if valid:
                row.addWidget(pill(core_id, "#e2ecf4", "#1a5d8f",
                                   "#c3d4e2", 10))
                row.addWidget(label(project_name or "Unnamed project",
                                    size=11, color="#3f5d78"))
            else:
                row.addWidget(label("No Core ID prefix", size=11,
                                    color="#b54a44"))
            if duplicate:
                row.addWidget(label("Already added", size=10,
                                    color="#6b7e91"))
            row.addStretch(1)
            self.list_layout.addWidget(row_host)
            if valid and not duplicate:
                project = {
                    "core_id": core_id,
                    "project_name": project_name or core_id,
                    "path": str(report_folder),
                    "enabled": True,
                    "remote_folder": core_id,
                }
                self._checks.append((box, project))
                box.toggled.connect(self._refresh_summary)
        self.list_layout.addStretch(1)
        self._refresh_summary()

    @staticmethod
    def _project_name_for_core(core_id: str) -> str:
        """Best-effort project name from the Node 01 project workspace."""
        try:
            from mtkgui import app_paths
            import json
            for child in app_paths.projects_dir().iterdir():
                if not child.is_dir() or not child.name.startswith(
                        f"{core_id}_"):
                    continue
                meta = child / "project.json"
                if meta.is_file():
                    data = json.loads(meta.read_text(encoding="utf-8"))
                    part = str(data.get("part_number") or "").strip()
                    if part:
                        return part
                rest = child.name[len(core_id) + 1:]
                if rest:
                    return rest
        except (OSError, ValueError):
            pass
        return core_id

    def _refresh_summary(self) -> None:
        chosen = [project for box, project in self._checks if box.isChecked()]
        self.summary.setText(
            f"{len(chosen)} selected — each selected folder becomes one "
            "project card")
        self.add_btn.setEnabled(bool(chosen))
        self.add_btn.setText(
            f"Add {len(chosen)} folders" if chosen else "Add selected folders")

    def selected_projects(self) -> list[dict]:
        return [dict(project) for box, project in self._checks
                if box.isChecked()]


class RemoveProjectsDialog(QDialog):
    """Confirmation dialog for removing one or more project cards."""

    def __init__(self, projects: list[dict], parent=None):
        super().__init__(parent)
        self.setWindowTitle("Remove project cards")
        self.setModal(True)
        self.resize(520, 320)
        self._projects = [dict(item) for item in projects]
        layout = QVBoxLayout(self)
        layout.setContentsMargins(18, 16, 18, 14)
        layout.setSpacing(9)
        layout.addWidget(label(
            f"Remove {len(self._projects)} project card"
            f"{'s' if len(self._projects) != 1 else ''}?",
            size=16, bold=True))
        layout.addWidget(label(
            "The cards below are removed from the station config only. "
            "No report files or folders are deleted from disk.",
            object_name="hintText", wrap=True))
        scroll = QScrollArea()
        scroll.setWidgetResizable(True)
        host = QWidget()
        host_layout = QVBoxLayout(host)
        host_layout.setContentsMargins(8, 8, 8, 8)
        host_layout.setSpacing(5)
        for project in self._projects:
            line = QLabel(
                f"{project.get('core_id') or ''}  ·  "
                f"{project.get('project_name') or ''}\n"
                f"{project.get('path') or ''}")
            line.setWordWrap(True)
            line.setStyleSheet(
                "QLabel { background-color: #f4f8fc; border: 1px solid "
                "#d3e4f2; border-radius: 5px; padding: 6px 8px; "
                "color: #173049; font-size: 11px; }")
            host_layout.addWidget(line)
        host_layout.addStretch(1)
        scroll.setWidget(host)
        layout.addWidget(scroll, 1)
        buttons = QHBoxLayout()
        buttons.addStretch(1)
        cancel = ghost_btn("Cancel")
        cancel.clicked.connect(self.reject)
        self.remove_btn = danger_btn(
            f"Remove {len(self._projects)} project card"
            f"{'s' if len(self._projects) != 1 else ''}")
        self.remove_btn.clicked.connect(self.accept)
        buttons.addWidget(cancel)
        buttons.addWidget(self.remove_btn)
        layout.addLayout(buttons)

    def projects(self) -> list[dict]:
        return [dict(item) for item in self._projects]


class DeltaZipCard(QFrame):
    """One per-Core-ID delta ZIP status card."""

    def __init__(self, index: int, total: int, project: dict,
                 result: dict | None = None, *, running: bool = False,
                 parent=None):
        super().__init__(parent)
        self.setObjectName("spSubCard")
        self.setMinimumHeight(92)
        layout = QVBoxLayout(self)
        layout.setContentsMargins(10, 7, 10, 7)
        layout.setSpacing(2)
        top = QHBoxLayout()
        top.setSpacing(6)
        top.addWidget(pill(f"ZIP {index} OF {total}", "#e2ecf4",
                           "#1a5d8f", "#c3d4e2", 8))
        top.addWidget(label(str(project.get("core_id") or ""),
                            size=11, bold=True))
        top.addWidget(label(str(project.get("project_name") or ""),
                            size=9, color="#3f5d78"))
        top.addStretch(1)
        status = "PACKING…" if running else "QUEUED"
        bg, fg = "#fdf3dc", "#8a5a12"
        if result:
            raw_status = str(result.get("status") or "").upper()
            if raw_status == "UPLOADED":
                status, bg, fg = "✓ UPLOADED", "#e3f3e8", "#1e7a46"
            elif raw_status == "UP_TO_DATE":
                status, bg, fg = "UP TO DATE", "#edf2f6", "#5f7388"
            elif raw_status == "FAILED":
                status, bg, fg = "FAILED", "#fbe6e4", "#b54a44"
            else:
                status, bg, fg = (raw_status or "QUEUED"), "#e8f1fa", "#1a5d8f"
        top.addWidget(pill(status, bg, fg, bg, 8))
        layout.addLayout(top)
        if result:
            filename = result.get("zip_name") or "—"
            reports = int(result.get("attempted_reports") or 0)
            core = str(result.get("core_id") or "")
            manifest = (f"manifest.txt: {core} — {reports} report"
                        f"{'s' if reports != 1 else ''} · only folder "
                        f"{core}/")
            if str(result.get("status") or "").upper() == "UP_TO_DATE":
                manifest = "No new or changed files since last successful push."
            metrics = self._metrics(result)
        elif running:
            filename = "Packing delta files…"
            manifest = "One Delta ZIP per Core ID — projects never mixed."
            metrics = "Pack running…"
        else:
            filename = "Waiting for Pack & Upload Now"
            manifest = "One Delta ZIP per Core ID — projects never mixed."
            metrics = "Pack + upload metrics appear after the run."
        name_label = ElidedLabel(filename)
        name_label.setStyleSheet(
            "QLabel { color: #173049; font-size: 10px; font-weight: 600; }")
        layout.addWidget(name_label)
        manifest_label = ElidedLabel(manifest)
        manifest_label.setStyleSheet(
            "QLabel { color: #5f7388; font-size: 9px; }")
        layout.addWidget(manifest_label)
        metric_label = ElidedLabel(metrics)
        tone = "#b54a44" if result and result.get("error") else "#1e7a46"
        metric_label.setStyleSheet(
            f"QLabel {{ color: {tone}; font-size: 9px; font-weight: 600; }}")
        layout.addWidget(metric_label)

    @staticmethod
    def _metrics(result: dict) -> str:
        if result.get("error"):
            return f"Error: {result.get('error')}"
        if str(result.get("status") or "").upper() == "UP_TO_DATE":
            return "0 new reports · no upload needed"
        pack_s = float(result.get("pack_seconds") or 0.0)
        upload_s = float(result.get("upload_seconds") or 0.0)
        byte_count = int(result.get("bytes") or 0)
        speed = (byte_count / upload_s / (1024 * 1024)
                 if upload_s > 0 else 0.0)
        parts = [f"Pack {pack_s:.1f} s"]
        if upload_s > 0:
            parts.append(f"Upload {upload_s:.1f} s")
            parts.append(f"{speed:.2f} MB/s ({speed * 8:.1f} Mbit/s)")
        else:
            parts.append("Upload queued")
        return " · ".join(parts)


__all__ = [
    "AddProjectsDialog", "DeltaZipCard", "ElidedLabel", "ProjectCard",
    "ProjectConfigDialog", "RemoveProjectsDialog", "SP_CENTER_QSS",
    "SpeedHistogram", "TimeDropdown", "VolumeSpeedChart", "card_frame",
    "danger_btn", "ghost_btn", "hline", "label", "pill", "primary_btn",
    "section_header",
]