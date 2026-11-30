# -*- coding: utf-8 -*-
"""P3-3 resource & path monitor page (pure incremental).

Route key ``resources``: live snapshot of the global ResourceManager
(held exclusive resources: type/name/owner/tenant/token/age) plus the
tenant PathHub canonical directories.  Buttons: refresh, release
selected (token-checked), TTL sweep.  Headless-safe via interactive.
"""
from __future__ import annotations

from PySide6.QtWidgets import (QHBoxLayout, QHeaderView, QLabel,
                               QMessageBox, QPushButton, QTableWidget,
                               QTableWidgetItem, QTreeWidget,
                               QTreeWidgetItem, QVBoxLayout, QWidget)

from mtkgui.engine.resource_hub import (PathHub, ResourceManager,
                                        ResourceBusy)

from .dialog_sizing import wrap_page
from .theme import StyleSpec


class ResourcePage(QWidget):
    """Global resource & path monitor (route ``resources``)."""

    def __init__(self, manager: ResourceManager,
                 hub: PathHub | None = None,
                 spec: StyleSpec = StyleSpec(), parent=None) -> None:
        super().__init__(parent)
        self._spec = spec
        self.manager = manager
        self.hub = hub or PathHub()
        self.interactive = True

        root = QVBoxLayout(self)
        bar = QHBoxLayout()
        self.refresh_btn = QPushButton("Refresh", self)
        self.refresh_btn.clicked.connect(self.refresh)
        self.sweep_btn = QPushButton("TTL sweep", self)
        self.sweep_btn.clicked.connect(self.on_sweep)
        self.release_btn = QPushButton("Release selected", self)
        self.release_btn.clicked.connect(self.on_release)
        self.status_label = QLabel("", self)
        for w in (self.refresh_btn, self.sweep_btn,
                  self.release_btn, self.status_label):
            bar.addWidget(w)
        bar.addStretch(1)
        root.addLayout(bar)

        self.table = QTableWidget(0, 5, self)
        self.table.setHorizontalHeaderLabels(
            ["Type", "Resource", "Owner", "Tenant", "Held (s)"])
        self.table.horizontalHeader().setSectionResizeMode(
            QHeaderView.ResizeMode.Stretch)
        root.addWidget(self.table, 2)

        self.tree = QTreeWidget(self)
        self.tree.setHeaderLabels(["Path hub", "Location"])
        root.addWidget(self.tree, 1)
        # M34: scroll-protect the page on very small windows
        wrap_page(self)
        # M162: the action row + path tree overflow a narrow standalone view
        self.setMinimumWidth(520)
        self.refresh()

    # ------------------------------------------------------------ view
    def refresh(self) -> int:
        rows = self.manager.snapshot()
        self.table.setRowCount(len(rows))
        for r, row in enumerate(rows):
            for c, v in enumerate((row["type"], row["name"],
                                   row["owner"], row["tenant"],
                                   row["age_s"])):
                self.table.setItem(r, c, QTableWidgetItem(str(v)))
        self.tree.clear()
        for cat, loc in self.hub.snapshot().items():
            QTreeWidgetItem(self.tree, [cat, loc])
        self.status_label.setText(f"Held locks: {len(rows)}")
        return len(rows)

    # ---------------------------------------------------------- action
    def on_sweep(self) -> int:
        n = self.manager.sweep()
        self.refresh()
        if self.interactive:
            QMessageBox.information(self, "TTL sweep",
                                    f"Auto-released {n} expired lock(s)")
        return n

    def on_release(self):
        r = self.table.currentRow()
        if r < 0:
            if self.interactive:
                QMessageBox.warning(self, "Release",
                                    "Select a resource row first")
            return None
        rtype = self.table.item(r, 0).text()
        name = self.table.item(r, 1).text()
        try:
            lock = next(lk for lk in self.manager.locks_view()
                        if lk.rtype == rtype and lk.name == name)
        except StopIteration:
            return None
        ok = self.manager.release(lock)
        self.refresh()
        if self.interactive:
            QMessageBox.information(
                self, "Release",
                "Released" if ok else "token mismatch")
        return ok
