# -*- coding: utf-8 -*-
"""Non-blocking Help launcher with a 300 ms inline busy indicator.

The Help pages are rendered on a worker thread because a cold Windows
disk / antivirus scan can push the render past 300 ms.  The clicked
control is disabled immediately; an indeterminate progress bar appears
beside it only when rendering has not finished after 300 ms.  The
browser is opened on the GUI thread when the HTML is ready.
"""
from __future__ import annotations

from typing import Callable

from PySide6.QtCore import QObject, QRunnable, QThreadPool, QTimer, QUrl, Signal
from PySide6.QtGui import QDesktopServices
from PySide6.QtWidgets import QMessageBox, QProgressBar, QWidget


class _HelpTaskSignals(QObject):
    ready = Signal(str)
    failed = Signal(str)


class _HelpTask(QRunnable):
    """Render a Help page off the UI thread and report its path."""

    def __init__(self, render_fn: Callable[[], object]) -> None:
        super().__init__()
        self.signals = _HelpTaskSignals()
        self._render_fn = render_fn

    def run(self) -> None:                      # pragma: no cover - thread
        try:
            path = self._render_fn()
            if path is None:
                self.signals.failed.emit("Help topic not found.")
            else:
                self.signals.ready.emit(str(path))
        except Exception as exc:                # noqa: BLE001 - UI message
            self.signals.failed.emit(f"{type(exc).__name__}: {exc}")


class HelpLauncher(QObject):
    """One reusable launcher for a Help control and its progress bar."""

    #: owner decision 2026-12-08: show progress only after this delay
    PROGRESS_DELAY_MS = 300

    def __init__(self, trigger, progress: QProgressBar | None = None,
                 parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self._trigger = trigger
        self._progress = progress
        self._busy = False
        self._task: _HelpTask | None = None
        self._timer = QTimer(self)
        self._timer.setSingleShot(True)
        self._timer.setInterval(self.PROGRESS_DELAY_MS)
        self._timer.timeout.connect(self._show_progress)
        if self._progress is not None:
            self._progress.setRange(0, 0)
            self._progress.setTextVisible(True)
            self._progress.setFormat("Rendering Help …")
            self._progress.setFixedWidth(150)
            self._progress.setVisible(False)

    @property
    def busy(self) -> bool:
        return self._busy

    def open(self, render_fn: Callable[[], object]) -> None:
        """Render Help and open it; repeated clicks are ignored."""
        if self._busy:
            return
        self._busy = True
        self._trigger.setEnabled(False)
        if self._progress is not None:
            self._progress.setVisible(False)
        self._timer.start()
        task = _HelpTask(render_fn)
        task.signals.ready.connect(self._on_ready)
        task.signals.failed.connect(self._on_failed)
        self._task = task
        QThreadPool.globalInstance().start(task)

    def _show_progress(self) -> None:
        if not (self._busy and self._progress is not None):
            return
        try:
            self._progress.setVisible(True)
        except RuntimeError:             # the owning page was destroyed
            self._progress = None

    def _finish(self) -> None:
        self._timer.stop()
        self._busy = False
        self._task = None
        try:
            self._trigger.setEnabled(True)
        except RuntimeError:             # a closed dialog destroyed it
            pass
        if self._progress is not None:
            try:
                self._progress.setVisible(False)
            except RuntimeError:
                self._progress = None

    def _on_ready(self, path: str) -> None:
        self._finish()
        QDesktopServices.openUrl(QUrl.fromLocalFile(path))

    def _on_failed(self, message: str) -> None:
        self._finish()
        QMessageBox.warning(
            self.parent(), "Help",
            f"The Help page could not be rendered.\n{message}")
