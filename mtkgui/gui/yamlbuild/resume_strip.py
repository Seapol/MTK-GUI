# -*- coding: utf-8 -*-
"""M187: the inline "resume a saved draft" banner on the Yaml Build page.

A 66 px non-modal strip - never a dialog, never a modal progress - that
offers to continue a newer saved draft or start a fresh project.
"""
from __future__ import annotations

from datetime import datetime
from pathlib import Path

from PySide6.QtCore import QUrl, Signal
from PySide6.QtGui import QDesktopServices
from PySide6.QtWidgets import (
    QFrame,
    QHBoxLayout,
    QLabel,
    QPushButton,
    QVBoxLayout,
)

TITLE_TEXT = "Draft found for this project"


class ResumeStrip(QFrame):
    """The inline resume banner (66 px tall)."""

    continue_requested = Signal(str)
    start_new_requested = Signal()
    dismissed = Signal()

    def __init__(self, parent=None) -> None:
        super().__init__(parent)
        self.setFixedHeight(66)
        self._candidate: dict | None = None

        root = QVBoxLayout(self)
        root.setContentsMargins(12, 8, 12, 8)
        root.setSpacing(4)

        self.lbl_title = QLabel(TITLE_TEXT)
        self.lbl_title.setObjectName("strong")
        root.addWidget(self.lbl_title)

        row = QHBoxLayout()
        row.setSpacing(8)
        self.lbl_detail = QLabel("")
        self.lbl_detail.setObjectName("muted")
        self.lbl_detail.setWordWrap(False)
        row.addWidget(self.lbl_detail, 1)

        self.btn_continue = QPushButton("Continue draft")
        self.btn_continue.setObjectName("ResumeContinueButton")
        self.btn_continue.setDefault(True)
        self.btn_continue.clicked.connect(self._on_continue)
        row.addWidget(self.btn_continue)

        self.btn_open = QPushButton("Open folder")
        self.btn_open.setObjectName("ResumeOpenFolderButton")
        self.btn_open.clicked.connect(self._on_open_folder)
        row.addWidget(self.btn_open)

        self.btn_start_new = QPushButton("Start new")
        self.btn_start_new.setObjectName("ResumeStartNewButton")
        self.btn_start_new.clicked.connect(self.start_new_requested.emit)
        row.addWidget(self.btn_start_new)

        self.btn_dismiss = QPushButton("×")
        self.btn_dismiss.setObjectName("ResumeDismissButton")
        self.btn_dismiss.setFixedWidth(28)
        self.btn_dismiss.clicked.connect(self.dismissed.emit)
        row.addWidget(self.btn_dismiss)

        root.addLayout(row)
        self.setVisible(False)

    def set_candidate(self, candidate: dict | None) -> None:
        self._candidate = candidate
        if candidate is None:
            self.setVisible(False)
            return
        path = str(candidate.get("path") or "")
        name = Path(path).name if path else ""
        mtime = candidate.get("mtime") or 0.0
        saved = datetime.fromtimestamp(float(mtime)).strftime(
            "%Y-%m-%d %H:%M")
        self.lbl_detail.setText(
            f"{name} · saved {saved} · "
            f"{candidate.get('checks', 0)} checks passed · "
            f"{candidate.get('station_text', '')} · "
            f"next: {candidate.get('next_label', 'none')}")
        self.setVisible(True)

    def candidate(self) -> dict | None:
        return self._candidate

    def _on_continue(self) -> None:
        if self._candidate is not None:
            self.continue_requested.emit(str(self._candidate.get("path") or ""))

    def _on_open_folder(self) -> None:
        if self._candidate is None:
            return
        path = str(self._candidate.get("path") or "")
        if path:
            QDesktopServices.openUrl(
                QUrl.fromLocalFile(str(Path(path).parent)))
