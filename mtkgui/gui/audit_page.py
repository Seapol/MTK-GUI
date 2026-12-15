# -*- coding: utf-8 -*-
"""P2-11 login & audit-trail page (pure incremental).

Route key ``audit``:

  * login box       — username/password -> AccessControl.login,
                      current session + role shown (operator sees a
                      restricted-role badge; admin full)
  * guarded demo    — a "修改配置" button that calls
                      access.require(session, "edit_config") so the
                      operator denial is visible and audited
  * audit board     — ledger table (time/user/action/target/before/
                      after/detail) with action/user/text filters
  * export          — CSV / JSON one-click export of the ledger

Headless-safe via the usual ``interactive`` flag.
"""
from __future__ import annotations

from PySide6.QtCore import Signal
from PySide6.QtWidgets import (QComboBox, QHBoxLayout, QLabel,
                               QLineEdit, QMessageBox, QPushButton,
                               QTableWidget, QTableWidgetItem,
                               QVBoxLayout, QWidget)

from mtkgui.engine.auth_audit import AccessControl, AuditLog, Role

from .dialog_sizing import wrap_page
from .theme import StyleSpec


class AuditPage(QWidget):
    """Permission & audit trail (route ``audit``)."""

    #: emitted on every successful login with the role value
    logged_in = Signal(str)

    def __init__(self, access: AccessControl, audit: AuditLog,
                 spec: StyleSpec = StyleSpec(), parent=None) -> None:
        super().__init__(parent)
        self._spec = spec
        self.access = access
        self.audit = audit
        self.session = None                 # Session | None
        self.interactive = True

        root = QVBoxLayout(self)

        # login bar ----------------------------------------------------
        bar = QHBoxLayout()
        self.user_edit = QLineEdit(self)
        self.user_edit.setPlaceholderText("Account")
        self.pwd_edit = QLineEdit(self)
        self.pwd_edit.setPlaceholderText("Password")
        self.pwd_edit.setEchoMode(QLineEdit.EchoMode.Password)
        self.login_btn = QPushButton("Sign in", self)
        self.login_btn.clicked.connect(self.on_login)
        self.session_label = QLabel("Signed out", self)
        for w in (self.user_edit, self.pwd_edit, self.login_btn,
                  self.session_label):
            bar.addWidget(w)
        bar.addStretch(1)
        # M251: page-level Help for the Audit & Security chapter
        from .help_entry import help_entry
        (self.btn_help, self.help_progress,
         self._help_launcher) = help_entry(self, "audit_security")
        bar.addWidget(self.btn_help)
        bar.addWidget(self.help_progress)
        root.addLayout(bar)

        # guard demo ----------------------------------------------------
        self.guard_btn = QPushButton("Edit config (permission-guarded)", self)
        self.guard_btn.clicked.connect(self.on_edit_config)
        self.filter_action = QComboBox(self)
        self.filter_action.addItem("All actions")
        for a in ("login", "edit_config", "edit_case", "import",
                  "export", "upload", "report_delete", "audit_export"):
            self.filter_action.addItem(a)
        self.filter_user = QLineEdit(self)
        self.filter_user.setPlaceholderText("Filter by operator")
        self.filter_user.setMinimumWidth(140)
        self.filter_text = QLineEdit(self)
        self.filter_text.setPlaceholderText("Search content…")
        self.filter_text.setMinimumWidth(140)
        self.query_btn = QPushButton("Query", self)
        self.query_btn.clicked.connect(self.refresh)
        self.csv_btn = QPushButton("Export CSV", self)
        self.csv_btn.clicked.connect(lambda: self.on_export("csv"))
        self.json_btn = QPushButton("Export JSON", self)
        self.json_btn.clicked.connect(lambda: self.on_export("json"))
        # M162: the single 7-widget filter row overflowed the scroll viewport
        # (1066px) and squeezed the two text filters to 18px.  Split it into a
        # query row (filters stretch) and an action row so the page stays
        # readable at its natural width.
        filter_row = QHBoxLayout()
        filter_row.addWidget(self.filter_action)
        filter_row.addWidget(self.filter_user, 1)
        filter_row.addWidget(self.filter_text, 1)
        filter_row.addWidget(self.query_btn)
        root.addLayout(filter_row)
        action_row = QHBoxLayout()
        action_row.addWidget(self.guard_btn)
        action_row.addWidget(self.csv_btn)
        action_row.addWidget(self.json_btn)
        action_row.addStretch(1)
        root.addLayout(action_row)

        self.table = QTableWidget(0, 7, self)
        self.table.setHorizontalHeaderLabels(
            ["Time", "Operator", "Action", "Target", "Before", "After",
             "Notes"])
        root.addWidget(self.table, 1)

        # M34: scroll-protect the page on very small windows
        wrap_page(self)
        # M162: the two filter/action rows must stay readable standalone
        self.setMinimumWidth(640)
        self.refresh()

    # ------------------------------------------------------------ login
    def on_login(self) -> None:
        session = self.access.login(self.user_edit.text().strip(),
                                    self.pwd_edit.text())
        if session is None:
            if self.interactive:
                QMessageBox.warning(self, "Sign-in failed",
                                    "Wrong account or password (audited)")
            self.session_label.setText("Signed out")
            self.session = None
        else:
            self.session = session
            badge = "Admin (full)" if session.role is Role.ADMIN \
                else "Operator (restricted)"
            self.session_label.setText(
                f"{session.username} | {badge}")
            self.logged_in.emit(session.role.value)
        self.refresh()

    # ------------------------------------------------------------ guard
    def on_edit_config(self) -> None:
        """Permission-guarded operation (operator gets denied)."""
        try:
            self.access.require(self.session, "edit_config",
                                "project.yaml")
        except PermissionError:
            self.session_label.setText(
                (self.session.username if self.session else "Signed out")
                + " | No permission (audited)")
            self.refresh()
            return                  # denial audited, nothing changed
        # admin path reaches here — record the change
        self.audit.log(self.session.username, "edit_config",
                       "project.yaml", before={"retry": 2},
                       after={"retry": 3}, detail="submitted from GUI")
        self.refresh()

    # ------------------------------------------------------------- view
    def _rows(self) -> list[dict]:
        action = None
        if self.filter_action.currentIndex() > 0:
            action = self.filter_action.currentText()
        return self.audit.query(
            action=action,
            user=self.filter_user.text().strip() or None,
            text=self.filter_text.text().strip() or None)

    def refresh(self) -> None:
        rows = self._rows()
        self.table.setRowCount(len(rows))
        for r, e in enumerate(rows):
            vals = [e["ts"], e["user"], e["action"], e["target"],
                    e["before"], e["after"], e["detail"]]
            for c, v in enumerate(vals):
                self.table.setItem(r, c, QTableWidgetItem(str(v)))

    # ----------------------------------------------------------- export
    def on_export(self, fmt: str):
        name = f"audit_{fmt}.{fmt if fmt == 'json' else 'csv'}"
        path = self.audit.path.parent / name
        path = self.audit.export(path, fmt=fmt)
        if self.interactive:
            QMessageBox.information(self, "Audit export", str(path))
        return path
