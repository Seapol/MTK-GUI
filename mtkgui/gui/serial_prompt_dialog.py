# -*- coding: utf-8 -*-
"""M254f (ISSUE-17): the scan prompt shown when a run has no serial.

A run must carry the DUT serial number.  The operator path opens this
dialog instead of a plain warning: one field, no OK / Cancel pair - the
scan IS the confirmation (Enter accepts a valid serial, the window X or
Esc cancels the run).

The field follows the main serial field rules exactly: only ``A-Z``,
``0-9`` and ``-`` enter it and letters are upper-cased.
"""
from __future__ import annotations

import re

from PySide6.QtCore import QRegularExpression, Qt
from PySide6.QtGui import QRegularExpressionValidator
from PySide6.QtWidgets import QDialog, QLabel, QLineEdit, QVBoxLayout

from mtkgui.gui.dialog_sizing import fit_dialog

#: the serial grammar shared with the main serial field
SERIAL_PATTERN = r"[A-Z0-9\-]*"
#: what a finished serial must look like (non-empty, full match)
SERIAL_FULL_MATCH = re.compile(r"^[A-Z0-9\-]+$")
#: inline error text (the accepted alphabet is spelled out)
INVALID_SERIAL_TEXT = 'Invalid Serial Number - allowed: A-Z, 0-9 and "-"'


class SerialPromptDialog(QDialog):
    """Scan / type the DUT serial (Enter = accept, Esc / X = cancel)."""

    def __init__(self, parent=None) -> None:
        super().__init__(parent)
        self.setWindowTitle("Serial Number Required")
        self.setModal(True)
        fit_dialog(self, 520, 200)
        lay = QVBoxLayout(self)
        hint = QLabel("Serial Number is empty. Scan or type the DUT serial, "
                      "then press Enter.")
        hint.setWordWrap(True)
        lay.addWidget(hint)
        self.edit = QLineEdit()
        self.edit.setObjectName("serialHighlight")
        self.edit.setPlaceholderText("e.g. FS1234567890 or FRDM-IMX93-1104")
        self.edit.setValidator(QRegularExpressionValidator(
            QRegularExpression(SERIAL_PATTERN), self))
        self.edit.textChanged.connect(self._force_upper)
        self.edit.returnPressed.connect(self._submit)
        lay.addWidget(self.edit)
        self.error_label = QLabel("")
        self.error_label.setProperty("tone", "error")
        self.error_label.setWordWrap(True)
        self.error_label.hide()
        lay.addWidget(self.error_label)
        lay.addStretch(1)

    # ------------------------------------------------------------ input
    def _force_upper(self, text: str) -> None:
        upper = text.upper()
        if text != upper:
            self.edit.setText(upper)

    def _submit(self) -> None:
        """Enter: a complete, valid serial accepts; anything else stays."""
        value = self.value()
        if not SERIAL_FULL_MATCH.match(value):
            self.error_label.setText(INVALID_SERIAL_TEXT)
            self.error_label.show()
            return
        self.error_label.hide()
        self.accept()

    def value(self) -> str:
        """The trimmed serial the operator typed ("" when empty)."""
        return self.edit.text().strip()

    # -------------------------------------------------------------- show
    def showEvent(self, event):  # noqa: N802 - Qt naming
        super().showEvent(event)
        self.edit.setFocus(Qt.FocusReason.OtherFocusReason)
