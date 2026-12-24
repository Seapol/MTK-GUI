# -*- coding: utf-8 -*-
"""MTK GUI main window.

Two independent serial channels:

* DUT  - the Device Under Test, UART1
* AUX  - either the DUT UART2 or a companion / test board

Each channel has its own connection settings, console and send line.
The console background is adjustable (View menu) and defaults to black;
received ANSI color sequences are rendered in place.
"""

import getpass
import re
import socket
from datetime import datetime
from pathlib import Path

from PySide6.QtCore import (QEvent, QObject, QSettings, QSize, Qt, QThread,
                            QTimer, Signal)
from PySide6.QtGui import (QAction, QActionGroup, QColor, QFontMetrics,
                           QKeySequence)
from PySide6.QtWidgets import QTextBrowser
from PySide6.QtWidgets import (
    QApplication,
    QColorDialog,
    QAbstractSpinBox,
    QComboBox,
    QDialog,
    QDialogButtonBox,
    QFileDialog,
    QFormLayout,
    QHBoxLayout,
    QInputDialog,
    QLabel,
    QLineEdit,
    QMainWindow,
    QMenu,
    QMessageBox,
    QPlainTextEdit,
    QProgressBar,
    QPushButton,
    QSplitter,
    QTabBar,
    QTabWidget,
    QToolButton,
    QVBoxLayout,
    QWidget,
)

from . import app_paths
from . import project_config
from .engine.yaml_validation import (blocking_issues, format_issues,
                                     validate_project_yaml)
from .equipment_page import EquipmentPage
from .gui.shell import resolve_tenant_base
from .gui.event_log_levels import (
    DETAILED,
    IMPORTANT,
    SIMPLIFIED,
    resolve_level,
    should_display,
    strip_leading_stamp,
)
from .gui.dialog_sizing import fit_dialog
from .gui.progress_dialog import ProgressBridge, ProgressDialog, busy_progress
from .gui.render_client import ReportRenderClient
from .gui.shopfloor_worker import ShopfloorUploadWorker, light_ui
from . import report_paths
from . import sharepoint_store
from .permissions import (
    FIXTURE_ATE,
    FIXTURE_MANUAL,
    MANUAL_FIXTURE_NOTICE,
    ROLE_OPERATOR,
    ROLE_SUPERVISOR,
    LoginDialog,
    PermissionsDialog,
    load_permissions,
    save_permissions,
)
from .gui.yamlbuild.fct_capture import CaptureBuffer
from .qt_guard import qt_safe
from .startup_timing import (
    begin as _startup_begin,
    end as _startup_end,
    install_stall_watchdog as _install_stall_watchdog,
    is_enabled as perf_timing_enabled,
    mark as _startup_mark,
    saved_enabled as perf_timing_saved_enabled,
    save_enabled as perf_timing_save_enabled,
    set_runtime_enabled as perf_timing_set_runtime,
    write_session_summary as _perf_timing_summary,
)
from .test_workflow_page import TestWorkFlowPage
from .version_info import get_version_info
from .yaml_build_page import YamlBuildPage
from .gui.help_launcher import HelpLauncher
from .style import (
    APP_NAME,
    APP_ORG,
    GUI_THEMES,
    build_qss,
    apply_theme,
    saved_theme,
)
from .theme import DEFAULT_BACKGROUND, THEMES, theme_for
from .virtual_dut import (
    VirtualDutDialog,
    load_dut_profile,
    save_dut_profile,
)
from .virtual_mode import (
    VirtualFaultDialog,
    load_fault_config,
    save_fault_config,
)
from .virtual_dut import (
    VirtualDutDialog,
    load_dut_profile,
    save_dut_profile,
)

# Event Log auto-save lives under <station root>/logs/event
# (mtkgui.report_paths) - resolved at session start

# Doubled default size; clamped to the screen at runtime.
DEFAULT_WIDTH = 2560
DEFAULT_HEIGHT = 1600

# Instruments shown in the status bar, as (abbreviation, full name).
# Abbreviations match the badges on the Equipment block diagram:
#   DAQM = DAQ973A + 2x DAQM908A + DAQM907A
#   DAQ  = U2355A
#   PSU  = N5747A
INSTRUMENTS = (
    ("DAQM", "DAQ973A + 2x DAQM908A + DAQM907A"),
    ("DAQ", "U2355A"),
    ("PSU", "N5747A"),
)

LED_COLORS = {
    "connected": "#22c55e",      # green: config + connection + self-test OK
    "disconnected": "#9ca3af",   # gray: not connected
    "untested": "#facc15",       # yellow: connected, self-test not run/passed
    "error": "#ef4444",           # red
}
LED_TEXT = {
    "connected": "Connected - self-test OK",
    "disconnected": "Disconnected",
    "untested": "Connected - self-test not run / not passed",
    "error": "Error",
}

#: Event Log verdict highlighting (user direction): PASS green,
#: FAIL red, Error orange - easy to spot the matching lines
_VERDICT_COLORS = {
    "pass": "#22c55e", "passed": "#22c55e",
    "fail": "#ef4444", "failed": "#ef4444",
    "error": "#f59e0b",
}
_VERDICT_RE = re.compile(
    r"\b(pass|passed|fail|failed|error)\b", re.IGNORECASE)


def _colorize_verdicts(escaped_text):
    """Wrap PASS / FAIL / Error words in colored spans (input must
    already be HTML-escaped)."""

    def _span(match):
        word = match.group(0)
        color = _VERDICT_COLORS[word.lower()]
        return (f'<span style="color:{color};'
                f'font-weight:bold;">{word}</span>')

    return _VERDICT_RE.sub(_span, escaped_text)


#: settings.json key of the Event Log display level (M11; v2/C3)
EVENT_LOG_LEVEL_KEY = "event_log_level"
#: tooltip of the (disabled) Event Log entries on Operator accounts
OPERATOR_EVENT_LOG_TIP = "Operator accounts use the simplified event log"


def load_event_log_level(role):
    """Display level of the Event Log for ``role`` (M11 F3).

    Operator accounts ALWAYS get the simplified log - their Settings
    entries are disabled, so Detailed can never be enabled for them.
    A Supervisor keeps the persisted choice (``event_log_level`` in
    ``<config>/settings.json``); without a saved value the detailed log
    is the default.

    Args:
        role: ``ROLE_OPERATOR`` or ``ROLE_SUPERVISOR``.

    Returns:
        ``"simplified"`` or ``"detailed"``.
    """
    if role == ROLE_OPERATOR:
        return SIMPLIFIED
    saved = str(app_paths.get_setting(EVENT_LOG_LEVEL_KEY, DETAILED)
                or "").strip().lower()
    return saved if saved in (SIMPLIFIED, DETAILED) else DETAILED


def save_event_log_level(level):
    """Persist the Supervisor's Event Log choice (next login keeps it).

    Args:
        level: ``"simplified"`` or ``"detailed"``.
    """
    app_paths.set_setting(
        EVENT_LOG_LEVEL_KEY,
        level if level in (SIMPLIFIED, DETAILED) else DETAILED)


#: M78-3: application-level FCT stall watchdog (Tools > FCT Watchdog).
#: NOT a YAML field - one value for the whole application, persisted
#: across sessions; 0 disables the watchdog.
FCT_WATCHDOG_KEY = "fct/watchdog_s"
FCT_WATCHDOG_DEFAULT = 8.0
FCT_WATCHDOG_MAX = 300.0


def load_fct_watchdog_s(settings=None) -> float:
    """The SAVED watchdog window in seconds (default 8.0; 0 disables)."""
    if settings is None:
        settings = QSettings(APP_ORG, APP_NAME)
    try:
        raw = settings.value(FCT_WATCHDOG_KEY, FCT_WATCHDOG_DEFAULT)
    except Exception:                       # noqa: BLE001 - headless
        return FCT_WATCHDOG_DEFAULT
    try:
        value = float(raw)
    except (TypeError, ValueError):
        return FCT_WATCHDOG_DEFAULT
    return max(0.0, min(FCT_WATCHDOG_MAX, value))


def save_fct_watchdog_s(value, settings=None) -> float:
    """Persist the Tools > FCT Watchdog value; returns the clamped one."""
    try:
        value = max(0.0, min(FCT_WATCHDOG_MAX, float(value)))
    except (TypeError, ValueError):
        value = FCT_WATCHDOG_DEFAULT
    if settings is None:
        settings = QSettings(APP_ORG, APP_NAME)
    settings.setValue(FCT_WATCHDOG_KEY, value)
    settings.sync()
    return value


#: M271: the three top-level workspace tabs share the stage-tab
#: treatment - one fixed size for every label and the same light-blue
#: theme fill exposed by ``@tab_bg`` / ``@tab_bg_sel``.
MAIN_TAB_WIDTH = 220
MAIN_TAB_HEIGHT = 40


class MainTabBar(QTabBar):
    """North workspace tabs with a fixed width and height.

    The default QTabBar sizes each tab from its label, so ``Equipment``
    and ``Yaml Build`` ended up narrower than ``Test Work Flow``.  A
    fixed hint keeps the three buttons equal and stable across fonts
    and themes.
    """

    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.setExpanding(False)

    def tabSizeHint(self, index: int) -> QSize:
        """Every workspace tab occupies the same fixed cell."""
        return QSize(MAIN_TAB_WIDTH, MAIN_TAB_HEIGHT)

    def minimumTabSizeHint(self, index: int) -> QSize:
        """Prevent the layout from squeezing a tab below its fixed cell."""
        return QSize(MAIN_TAB_WIDTH, MAIN_TAB_HEIGHT)


class FctWatchdogDialog(QDialog):
    """M83/C13: the Tools > FCT Watchdog dialog explains itself.

    Same application-level setting as M78-3 (no YAML key): the window
    is the maximum silence tolerated per step; 0 turns it off."""

    def __init__(self, value: float, parent=None):
        super().__init__(parent)
        from PySide6.QtWidgets import (QDoubleSpinBox, QFormLayout,
                                       QVBoxLayout, QWidget)
        from .gui.dialog_sizing import apply_scroll_to_dialog
        from .gui.yamlbuild import dialog_layout as dlayout
        self.setWindowTitle("FCT Watchdog")
        dlayout.apply_fixed_width(self, dlayout.WIDTH_FORM)
        outer = QVBoxLayout(self)
        body = QWidget()
        lay = QVBoxLayout(body)
        lay.setContentsMargins(0, 0, 0, 0)
        self.spin = QDoubleSpinBox()
        self.spin.setRange(0.0, FCT_WATCHDOG_MAX)
        self.spin.setSingleStep(0.5)
        self.spin.setDecimals(1)
        self.spin.setSuffix(" s")
        self.spin.setSpecialValueText(
            "Off — every step waits its own Timeout")
        self.spin.setValue(float(value or 0.0))
        self.preview = QLabel()
        self.preview.setWordWrap(True)
        self.preview.setProperty("tone", "muted")
        self.spin.valueChanged.connect(lambda _v: self._sync_preview())
        form = QFormLayout()
        form.addRow("Stall watchdog window:", self.spin)
        lay.addLayout(form)
        lay.addWidget(self.preview)
        lay.addWidget(self._explanation())
        dlayout.disable_horizontal_scroll(
            getattr(body, "_m34_scroll_wrapper", None))
        apply_scroll_to_dialog(self, body)
        self._buttons = QDialogButtonBox(
            QDialogButtonBox.Ok | QDialogButtonBox.Cancel, parent=self)
        self._buttons.accepted.connect(self.accept)
        self._buttons.rejected.connect(self.reject)
        outer.addWidget(self._buttons)
        self._buttons.button(QDialogButtonBox.Ok).setDefault(True)
        self._sync_preview()

    def _sync_preview(self) -> None:
        value = float(self.spin.value())
        if value <= 0:
            self.preview.setText(
                "Off — every step waits for its own Timeout (Message and "
                "Flash_GUI dialogs still wait for the operator).")
        else:
            self.preview.setText(
                f"{value:g} s — a step that goes silent fails after about "
                f"{value:g} s; its own Timeout stays the hard upper limit.")

    def _explanation(self) -> QLabel:
        text = (
            "<p><b>What it does</b><br>"
            "While a step waits for the DUT to print something (a "
            "console/SSH prompt, a script's OK line, a host command's "
            "output), this window is the maximum silence tolerated. If "
            "that many seconds pass with <b>no new output at all</b>, the "
            "step is failed immediately instead of sitting until its own "
            "Timeout.</p>"
            "<p><b>Why it exists</b><br>"
            "A dead board, a dropped serial line or a hung script shows "
            "up in ~8 s instead of 30–60 s, so the operator learns about "
            "it while it still matters.</p>"
            "<p><b>What it never affects</b><br>"
            "• Operator message dialogs (Message / Flash_GUI / Confirm) — "
            "a human may take minutes to answer, so it never fails those.<br>"
            "• Steps that expect silence or only look for absence of "
            "errors.<br>"
            "• 0 turns it off entirely — then only each step's own Timeout "
            "applies.</p>"
            "<p><b>Where it lives</b><br>"
            "An application setting, not part of the project YAML. It is "
            "saved with the GUI and re-read at every Run start, so a change "
            "applies to the next run.</p>")
        label = QLabel(text)
        label.setWordWrap(True)
        label.setTextFormat(Qt.TextFormat.RichText)
        return label

    def value(self) -> float:
        return float(self.spin.value())


class StatusLed(QLabel):
    """Round connection-state indicator light."""

    def __init__(self, parent=None):
        super().__init__(parent)
        self.setFixedSize(13, 13)
        self.set_state("disconnected")

    def set_state(self, state):
        color = LED_COLORS[state]
        self.setStyleSheet(
            f"background:{color}; border-radius:6px;"
            f"border:1px solid rgba(0,0,0,0.25);")


class DialogCenterer(QObject):
    """QApplication event filter: every dialog window (config dialogs,
    message boxes, the login box, ...) shows up centered on the screen
    it appears on - re-centered each time it is re-shown.

    On its FIRST show a dialog is also enlarged to 1.5x its natural
    sizeHint (never shrunk, capped to 92% of the screen) - the dialogs
    were all too small. Manual resizes after that first show are kept."""

    def eventFilter(self, obj, event):
        if (event.type() == QEvent.Type.Show
                and isinstance(obj, QDialog) and obj.isWindow()):
            screen = obj.screen() or QApplication.primaryScreen()
            if screen is not None:
                avail = screen.availableGeometry()
                # QMessageBox sizes itself to its content by design:
                # only center it, do not force-enlarge.  M158c: the node
                # 04 module dialogs size to their own page content, so the
                # 1.5x enlargement only added dead space below the form.
                if (not isinstance(obj, QMessageBox)
                        and obj.objectName() != "moduleDialog"):
                    if obj.property("_dlg_enlarged") is None:
                        obj.setProperty("_dlg_enlarged", True)
                        hint = obj.sizeHint()
                        target_w = min(int(hint.width() * 1.5),
                                       int(avail.width() * 0.92))
                        target_h = min(int(hint.height() * 1.5),
                                       int(avail.height() * 0.85))
                        if (obj.width() < target_w
                                or obj.height() < target_h):
                            obj.resize(max(obj.width(), target_w),
                                       max(obj.height(), target_h))
                fg = obj.frameGeometry()
                fg.moveCenter(avail.center())
                obj.move(fg.topLeft())
        return False


class _ComboWheelGuard(QObject):
    """App-wide guard (user direction): the mouse wheel must NOT
    change a CLOSED dropdown OR a numeric spin box - scrolling over
    either changed the value / selection by accident (e.g. over the
    Channel Allocation Nominal / Limit cells or the run-interval /
    failure-rate boxes).  Wheel events are swallowed for both; the
    popup list of a combo keeps its own wheel scrolling."""

    def eventFilter(self, obj, event) -> bool:
        if event.type() != QEvent.Type.Wheel:
            return False
        if isinstance(obj, QComboBox) and not obj.view().isVisible():
            event.ignore()
            return True
        if isinstance(obj, QAbstractSpinBox):
            event.ignore()
            return True
        return False


#: M60: one-click placeholders for an FCT-only project whose product
#: information is genuinely not available yet ("No Product Info" button)
NO_PRODUCT_INFO = {"part_number": "No_Name", "core_id": "No_ID",
                   "batch": "No_Batch"}


def ask_product_information(parent, product: dict) -> "dict | None":
    """M45c: modal Product Information prompt for the SAVE paths.

    "Missing" = no ``product:`` section or an empty Part Number.  Part
    Number is required (OK stays disabled until it is non-empty); Core
    ID / Batch are optional.  Returns ``{part_number, core_id, batch}``
    or None when the operator cancelled - the save is then aborted and
    nothing is written.
    """
    product = dict(product or {})
    dlg = QDialog(parent)
    dlg.setWindowTitle("Product Information")
    dlg.setModal(True)
    form = QFormLayout(dlg)
    ed_part = QLineEdit(str(product.get("part_number") or ""))
    ed_part.setPlaceholderText("Part Number (required)")
    ed_core = QLineEdit(str(product.get("core_id") or ""))
    ed_core.setPlaceholderText("Core ID (optional)")
    ed_batch = QLineEdit(str(product.get("batch") or ""))
    ed_batch.setPlaceholderText("Batch (optional)")
    form.addRow("Part Number:", ed_part)
    form.addRow("Core ID:", ed_core)
    form.addRow("Batch:", ed_batch)
    buttons = QDialogButtonBox(QDialogButtonBox.StandardButton.Ok
                               | QDialogButtonBox.StandardButton.Cancel)
    form.addRow(buttons)

    def _use_placeholders() -> None:
        """M60: one click = fill the placeholders AND accept the dialog."""
        ed_part.setText(NO_PRODUCT_INFO["part_number"])
        ed_core.setText(NO_PRODUCT_INFO["core_id"])
        ed_batch.setText(NO_PRODUCT_INFO["batch"])
        dlg.accept()

    no_info_btn = buttons.addButton(
        "No Product Info", QDialogButtonBox.ButtonRole.ActionRole)
    no_info_btn.clicked.connect(_use_placeholders)

    ok_btn = buttons.button(QDialogButtonBox.StandardButton.Ok)
    ok_btn.setEnabled(bool(ed_part.text().strip()))
    ed_part.textChanged.connect(
        lambda text: ok_btn.setEnabled(bool(text.strip())))
    buttons.accepted.connect(dlg.accept)
    buttons.rejected.connect(dlg.reject)
    try:
        if dlg.exec() != QDialog.DialogCode.Accepted:
            return None
        part = ed_part.text().strip()
        if not part:
            return None
        return {"part_number": part,
                "core_id": ed_core.text().strip(),
                "batch": ed_batch.text().strip() or "freebatch"}
    finally:
        dlg.deleteLater()


class MainWindow(QMainWindow):
    #: Background Session Check result (emitted from the worker thread;
    #: Qt queues it onto the GUI thread before the lamp refreshes).
    session_check_changed = Signal(dict)


    #: theme name whose QSS is CURRENTLY active app-wide (dedup guard
    #: for apply_gui_theme - see the docstring there)
    _applied_theme = None

    def __init__(self, role=ROLE_SUPERVISOR, mode="Real",
                 fixture=FIXTURE_ATE):
        super().__init__()
        self._session_check_daemon = None
        self.session_check_changed.connect(self._on_session_check_changed)
        # GUI-wide: the wheel never changes a closed dropdown
        self._wheel_guard = _ComboWheelGuard(self)
        QApplication.instance().installEventFilter(self._wheel_guard)
        self.setWindowTitle("MTK - Manufacturing Test Kit")
        self._init_size()

        # every dialog window pops up centered on the primary screen
        app = QApplication.instance()
        if app is not None and not app.property("_dialog_centerer"):
            centerer = DialogCenterer(app)
            app.installEventFilter(centerer)
            app.setProperty("_dialog_centerer", True)
            # Python reference (not a Qt property): M13 suspends this
            # filter while the WebEngine sign-in window is on screen
            app._dialog_centerer = centerer
            self._dialog_centerer = centerer

        self.bg_color = DEFAULT_BACKGROUND
        self.theme = THEMES[theme_for(self.bg_color)]

        # account role (Supervisor / Operator) and operator permissions
        self.role = role
        self.permissions = load_permissions()
        # Real (physical HW required) / Virtual (simulated HW) mode;
        # Virtual mode is supervisor-only, operators always run Real
        self.mode = mode if role == ROLE_SUPERVISOR else "Real"
        # Fixture type from the login dialog (ATE / Manual, ATE is the
        # restart baseline): Manual globally disables fixture hardware
        # configuration, IO control and fixture-linked entries
        self.fixture_type = fixture
        self.fault_config = load_fault_config()
        # Event Log display level (M11): role default, only a supervisor
        # may switch it (persisted in settings.json); it must exist
        # before _build_ui writes the first log lines
        self._event_log_level = load_event_log_level(role)

        # path of the currently loaded / saved project YAML (None = new)
        self._project_path = None
        # Module B report session batch (auto-captured per product)
        self._session_reports: list = []
        self._report_workers: set = set()
        self._report_jobs: set = set()
        # M81: the certificate renders in a CHILD process, so the foreground
        # progress bar actually repaints (an in-process render holds the GIL)
        self._report_bridge = ProgressBridge(self, "Generating DUT report")
        self._render_client = ReportRenderClient(self)
        self._render_client.progress.connect(self._on_render_progress)
        self._render_client.finished.connect(qt_safe(self._on_render_finished))
        self._render_client.failed.connect(qt_safe(self._on_render_failed))
        # M86: off-thread SharePoint uploads (never the GUI thread)
        self._shopfloor_workers: set = set()
        self._shopfloor_started = False
        self._last_batch = None

        # M14 F1: apply the GUI theme BEFORE any widget is created.  A
        # global setStyleSheet re-polishes every already-built widget
        # (18 s on the Windows frozen build); applying it first lets the
        # widgets adopt the stylesheet incrementally while they are
        # created.
        # M14 F2 state: the secondary pages are built lazily after the
        # window is shown (see _build_secondary_ui).
        self._secondary_built = False
        self._secondary_scheduled = False
        self._can_yaml_build = True
        self._can_equipment_config = True
        self._manual_fixture = False
        # M103 run-state lock: active = running / paused (contract §8.3)
        self._run_active = False
        #: a save performed during a run is reloaded only after a prompt
        self._pending_reload_path: str | None = None
        self.apply_gui_theme(saved_theme())
        _startup_mark("ui: theme applied")

        # M186 B: load the station equipment config before the first paint.
        # The load runs before _build_ui (the pages read the result); the
        # log lines are buffered and flushed once the Event Log exists.
        self._station_startup_logs: list[str] = []
        self._station_config = None
        self._station_readonly = False
        self._yaml_station_issues: list = []
        self._load_station_config()

        self._build_ui()
        _startup_mark("ui: _build_ui done")
        for line in self._station_startup_logs:
            self._append_event_log(line)
        self._station_startup_logs = []
        # M103: the runner's single transition funnel feeds the lock
        self.workflow_page._runner.state_changed.connect(
            self._on_run_state_changed)
        # M254g (ISSUE-14): the fresh Yaml Build model is marked clean
        # where the page is BUILT (see _build_secondary_ui) - touching
        # self.yaml_build_page here built the whole page during
        # construction and defeated its M14 lazy build (~0.3 s of startup
        # the first paint never needed).
        self._build_menus()
        _startup_mark("ui: _build_menus done")
        self.apply_permissions()
        _startup_mark("ui: permissions applied")

    # ---------------------------------------------------------------- size
    def _init_size(self):
        """Window sizing (V4.0 rule 6.7): a user-defined size from a
        previous session always wins; only without any saved geometry
        the window auto-fits the current screen (optimal size,
        centered, never oversized) ."""
        settings = QSettings(APP_ORG, APP_NAME)
        saved = settings.value("window/geometry")
        if saved is not None and self.restoreGeometry(saved):
            # clamp a restored size to the CURRENT screen (a geometry
            # saved on a larger display must never overflow the
            # present one) and keep the window centered
            avail = (self.screen()
                     or QApplication.primaryScreen()).availableGeometry()
            if (self.frameGeometry().width() > avail.width()
                    or self.frameGeometry().height() > avail.height()):
                self.resize(min(self.width(), avail.width() - 40),
                            min(self.height(), avail.height() - 40))
            self.move(
                avail.x() + max(0, (avail.width() - self.width()) // 2),
                avail.y() + max(0, (avail.height() - self.height()) // 2))
            return
        screen = self.screen() or QApplication.primaryScreen()
        available = screen.availableGeometry()
        width = min(DEFAULT_WIDTH, available.width() - 40)
        height = min(DEFAULT_HEIGHT, available.height() - 40)
        self.resize(width, height)
        self.move(
            available.x() + (available.width() - width) // 2,
            available.y() + (available.height() - height) // 2)

    def _lock_vertical_minimums(self):
        """Lock the post-polish vertical minimums (window height floor
        + Event Log pane floor) - scheduled after the first layout
        pass, see the setCentralWidget comment."""
        # M14 F1: the theme is applied before the UI exists, so its
        # scheduled first pass can run while _build_ui is still in
        # flight (the startup progress handler pumps events).  Nothing
        # to lock until the Event Log exists; paint / show re-lock it.
        log = getattr(self, "event_log", None)
        if log is None:
            return
        # recompute the 9-row floor with the CURRENT font (the
        # construction-time value predates the global stylesheet, so
        # its metrics can be far smaller than the polished reality)
        fm = QFontMetrics(log.font())
        rows = (fm.lineSpacing() * 6 + 2 * log.frameWidth() + 6) * 1.5
        log.setMinimumHeight(max(log.minimumHeight(), int(rows)))
        log_group = getattr(self, "_log_group", None)
        if log_group is not None:
            log_group.setMinimumHeight(
                max(log_group.minimumHeight(),
                    log_group.minimumSizeHint().height()))
        # monotonic: the floor may grow (fonts, polished styles) but
        # never shrink back below an already-proven requirement
        self.setMinimumHeight(max(self.minimumHeight(),
                                  self.minimumSizeHint().height()))
        # a window already shown smaller than the fresh floor is
        # bumped up so the bottom region is never clipped
        if self.isVisible() and self.height() < self.minimumHeight():
            self.resize(self.width(), self.minimumHeight())

    def paintEvent(self, event):
        """First real paint == stylesheet polish is complete: lock the
        vertical minimums exactly once (a construction- or show-time
        snapshot still sees pre-polish font metrics)."""
        if not self._vmin_locked:
            self._vmin_locked = True
            QTimer.singleShot(0, self, qt_safe(self._lock_vertical_minimums))
        super().paintEvent(event)

    def showEvent(self, event):
        """Re-lock the vertical minimums on every show - GUI theme
        switches change fonts, so the floor must follow the current
        metrics, not a construction-time snapshot."""
        super().showEvent(event)
        # M125: the UI heartbeat starts with the first real event loop -
        # it is the only way to notice "the window stopped answering"
        _install_stall_watchdog()
        QTimer.singleShot(0, self, qt_safe(self._lock_vertical_minimums))
        # M14 F2: build the secondary tabs exactly once, after the
        # window is actually on screen (QTimer.singleShot(0) runs on
        # the first event-loop turn, i.e. before any user input is
        # processed - every menu action reaching those pages is safe).
        self._ensure_secondary_ui_deferred()
        # the Manual-fixture notice pops once the project UI is visible
        if getattr(self, "_manual_notice_pending", False):
            self._manual_notice_pending = False
            QTimer.singleShot(0, self, qt_safe(self._show_manual_notice))
        # same one-shot pattern for the Virtual-mode notice
        if getattr(self, "_virtual_notice_pending", False):
            self._virtual_notice_pending = False
            QTimer.singleShot(0, self, qt_safe(self._show_virtual_notice))

    def _remember_geometry(self):
        """Persist the user's manually chosen window geometry so the
        next start reuses it (restore falls back to screen-fit)."""
        QSettings(APP_ORG, APP_NAME).setValue(
            "window/geometry", self.saveGeometry())

    # -------------------------------------------------------- M186 B station
    def _load_station_config(self):
        """Load the station equipment config at startup (FV-22).

        Runs before ``_build_ui`` so the pages read the result; the log
        lines are buffered into ``self._station_startup_logs`` and flushed
        once the Event Log exists.  A missing file builds a template; an
        invalid file starts read-only instead of crashing.
        """
        from . import station_config
        from .equipment_page import _mock_configs

        migrated = station_config.migrate_legacy_station()
        if migrated is not None:
            self._station_startup_logs.append(
                f"Station config migrated from "
                f"{station_config.legacy_station_path()} to {migrated}")

        try:
            data = station_config.load_station()
        except FileNotFoundError:
            path = station_config.station_path()
            # the template equipment is stored in the same YAML shape the
            # save slot writes (fields as dict), so the startup load can
            # round-trip it through _equipment_from_yaml.
            equipment = project_config.equipment_to_yaml(_mock_configs())
            data = station_config.default_station(
                equipment, [], self.fixture_type)
            try:
                saved = station_config.save_station(data)
                self._station_config = data
                self._station_startup_logs.append(
                    f"Station config not found - created at {saved}")
            except station_config.StationConfigError:
                self._station_config = None
            except Exception as exc:      # noqa: BLE001 - never crash startup
                self._station_config = None
                self._station_readonly = True
                self._station_startup_logs.append(
                    f"Station config could not be created: {exc}")
                return
            return
        except station_config.StationConfigError as exc:
            self._station_config = None
            self._station_readonly = True
            self._station_startup_logs.append(
                f"Station config invalid: {exc}; Equipment is read-only "
                "and Run is disabled")
            return

        self._station_config = data
        self.fixture_type = station_config.station_fixture_type(data)
        station = data.get("station") or {}
        sid = str(station.get("id") or "")
        host = str(station.get("host") or "")
        instruments = (data.get("capabilities") or {}).get("instruments") or {}
        present = sum(1 for entry in instruments.values()
                      if isinstance(entry, dict) and entry.get("present"))
        self._station_startup_logs.append(
            f"Station config loaded: {sid} @ {host}, {present} instruments")

    def save_station_config(self):
        """M186 B: write the station equipment file from the Equipment
        page + console + fixture type.  Never touches the project YAML."""
        from . import station_config

        try:
            self.fixture_type = self.equipment_page.fixture_type()
            equipment = project_config.equipment_to_yaml(
                self.equipment_page.configs, include_identified=True)
            console = self.workflow_page.multi_console.station_channels()
            station_id = None
            if self._station_config:
                existing = (self._station_config.get("station") or {}).get("id")
                if existing:
                    station_id = str(existing)
            host = socket.gethostname()
            if station_id is None:
                station_id = f"STN-{host}"
            data = station_config.default_station(
                equipment, console, self.fixture_type,
                station_id=station_id, host=host)
            path = station_config.save_station(data)
        except station_config.StationConfigError as exc:
            QMessageBox.critical(
                self, "Station Config",
                f"Station config NOT saved: {exc}")
            return
        self._station_config = data
        self._append_event_log(f"Station config saved -> {path}")
        self.equipment_page.set_dirty(False)
        self.equipment_page.set_status(
            f"Saved: {station_config.STATION_FILE_NAME}")

    def _on_page_switched(self, index: int) -> None:
        """ID 30: measure the real paint cost of a page switch."""
        import time
        t0 = time.perf_counter()
        name = str(self.tabs.tabText(index) or f"tab {index}")

        def _done() -> None:
            delta = time.perf_counter() - t0
            _startup_mark(f"page switch -> {name} ({delta:.3f}s)",
                          category="ui")

        QTimer.singleShot(0, self, qt_safe(_done))

    def _sync_console_channels(self):
        """Push the Equipment Host PC console groups into the tabs.

        Equipment > Host PC > Console Config is the single source for
        SER1-SER4 + SSH1 parameters; Save writes the same values back
        through ``station_channels()``.
        """
        from . import station_config
        page = getattr(self, "equipment_page", None)
        if page is None:
            return
        self.workflow_page.multi_console.apply_station_channels(
            station_config.console_channels_from_equipment(
                project_config.equipment_to_yaml(page.configs)))

    def _open_console_config(self, key):
        """Open the Equipment page's Console Config for a Console tab."""
        self._build_secondary_ui()
        self.tabs.setCurrentWidget(self.equipment_page)
        group = "ssh" if str(key).startswith("ssh") else "serial"
        self.equipment_page.open_console_config(group)

    # ---------------------------------------------------------------- UI
    def _build_ui(self):
        central = QWidget()
        root = QVBoxLayout(central)
        root.setContentsMargins(6, 6, 6, 6)
        root.setSpacing(0)

        # vertical splitter: common header | tabs | event log
        self.splitter = QSplitter(Qt.Orientation.Vertical)
        self.splitter.setChildrenCollapsible(False)
        root.addWidget(self.splitter)

        # --- tabs (built first so the common groups can be pulled out of
        #     the Test Work Flow page into the top area) -------------------
        self.tabs = QTabWidget()
        self.tabs.setObjectName("mainTabs")
        self.tabs.setTabBar(MainTabBar(self.tabs))
        self.tabs.setDocumentMode(True)
        self.tabs.currentChanged.connect(self._on_page_switched)

        self.workflow_page = TestWorkFlowPage()
        # M159: ONE application-level capture buffer for console-authored
        # FCT steps (shared by every console and node 06; never written
        # to the project YAML until node 07 applies the sequence)
        self.capture_buffer = CaptureBuffer()
        self.workflow_page.multi_console.set_capture_buffer(
            self.capture_buffer)
        # F4: a Console tab's Config button must work before the lazy
        # Equipment page exists; this handler builds it on demand.
        self.workflow_page.multi_console.config_requested.connect(
            self._open_console_config)
        # M78-3: the Tools > FCT Watchdog value (persisted app setting)
        self.workflow_page.fct_watchdog_s = load_fct_watchdog_s()
        # M83/C14: the Run press opens the instrument rack itself
        self.workflow_page.equipment_configs_provider = (
            lambda: self.equipment_page.configs)
        # M188 C: the Run preflight refuses on a plan-vs-station error
        self.workflow_page.station_issues_provider = (
            lambda: getattr(self, "_yaml_station_issues", []) or [])
        _startup_mark("ui: TestWorkFlowPage built")
        self.tabs.addTab(self.workflow_page, "Test Work Flow")

        # M14 F2: Equipment / Yaml Build are only built after the
        # window is shown (_build_secondary_ui).  Empty placeholders
        # keep the fixed tab order (0 workflow, 1 equipment, 2 yaml)
        # visible from the first paint.
        self._equipment_placeholder = QWidget()
        self.tabs.addTab(self._equipment_placeholder, "Equipment")
        self._yaml_build_placeholder = QWidget()
        self.tabs.addTab(self._yaml_build_placeholder, "Yaml Build")
        # M10-FIX2 F7: make the tab switch immediate on the press and
        # idempotent - a first click that lands while a page is still
        # settling no longer gets swallowed (same index is a no-op)
        self.tabs.tabBarClicked.connect(self._on_tab_clicked)

        # NOTE: the dedicated Channel Allocation tab is GONE (user
        # direction 2026-10-13: single-page vertical workflow) - the
        # allocation tables are EMBEDDED in the Yaml Build page below
        # the block cards (yaml_build_page.channel_alloc); its task
        # log funnels through the page's own task_log signal below
        # (M11: ONE connection only - a second wiring doubled every
        # Event-Log line)

        # M14 F2: every Yaml Build / Equipment signal wiring lives in
        # _build_secondary_ui (the pages do not exist yet).  Only the
        # workflow-side hooks are set up here.
        # Power Rails config (Test Work Flow properties) -> Yaml Build
        # model: the configured rails land in the YAML preview / Apply
        self.workflow_page.rail_config_changed.connect(
            self._sync_rails_to_yaml)

        # jump back to the Test Work Flow page when a test completes
        self.workflow_page.run_finished.connect(
            lambda: self.tabs.setCurrentWidget(self.workflow_page))
        self.tabs.setCurrentWidget(self.workflow_page)

        # --- top: common parts pulled out of the Test Work Flow page ----
        # Product Information / Run Control / Overall Flow / Overall Result.
        # All rows visible by default (no scrollbar); the vertical splitter
        # handle above the tabs lets the operator adjust the ratio.
        top = QWidget()
        top_row = QHBoxLayout(top)
        top_row.setContentsMargins(0, 0, 0, 0)
        top_row.setSpacing(10)
        top_row.addWidget(self.workflow_page.product_group, 1)
        top_row.addWidget(self.workflow_page.run_control_group, 0)
        top_row.addWidget(self.workflow_page.overall_group, 1)
        top_row.addWidget(self.workflow_page.result_group, 1)

        # The serial / SSH console lives on the Test Work Flow page,
        # beside the FCT table (self.workflow_page.multi_console).

        # --- bottom: Event Log (slim flat header, collapsible) --------
        # renamed from "Test Log"; moved out of the Test Work Flow page.
        # 2026-10-13 (user direction): the macOS QGroupBox chrome wasted
        # vertical space - a flat one-row header (title + flat arrow
        # toggle) replaces it, margins stay minimal
        log_group = QWidget()
        log_layout = QVBoxLayout(log_group)
        log_layout.setContentsMargins(6, 2, 6, 2)
        log_layout.setSpacing(2)
        log_header = QHBoxLayout()
        log_title = QLabel("Event Log")
        log_title.setStyleSheet(
            "font-weight: bold; font-size: 11px;")
        log_header.addWidget(log_title)
        log_header.addStretch(1)
        self._log_toggle = QToolButton()
        self._log_toggle.setArrowType(Qt.ArrowType.DownArrow)
        self._log_toggle.setAutoRaise(True)     # flat, native look
        # M62: 24 px = the arrow's minimum size hint (18 clipped it)
        self._log_toggle.setFixedSize(24, 16)
        self._log_toggle.setToolTip("Collapse Event Log")
        self._log_toggle.clicked.connect(self._toggle_event_log)
        log_header.addWidget(self._log_toggle)
        log_layout.addLayout(log_header)
        self.event_log = QPlainTextEdit()
        self.event_log.setReadOnly(True)
        # right-click menu: Copy / Clear / Save as
        self.event_log.setContextMenuPolicy(
            Qt.ContextMenuPolicy.CustomContextMenu)
        self.event_log.customContextMenuRequested.connect(
            self._event_log_menu)
        fm = QFontMetrics(self.event_log.font())
        # M254f (ISSUE-16): four text rows instead of six - the log is a
        # glance strip, and the freed height goes to the tabbed workspace
        self._log_rows = 4
        self._log_row_h = fm.lineSpacing()
        self._log_frame = self.event_log.frameWidth()
        four_rows = (fm.lineSpacing() * self._log_rows
                     + 2 * self._log_frame + 6)
        # 2026-10-13 (user direction): the log pane shrank 30 % (1.5x
        # of the original 6-row design -> 1.05x) and is collapsible
        self._log_expanded_h = int(four_rows * 1.05)
        self.event_log.setMinimumHeight(self._log_expanded_h)
        log_layout.addWidget(self.event_log)

        # one auto-saved session log file per GUI run (start -> exit)
        self._event_log_file = None
        self._start_event_log()

        # route the workflow page log signals into the central Event Log
        self.workflow_page.log_line.connect(self._append_event_log)
        self.workflow_page.log_cleared.connect(self._clear_event_log)

        # --- status bar, flat left -> right:
        # Version | Role | Mode | User | Progress (adaptive)
        # | Instruments | Date
        sb = self.statusBar()

        # THE single GUI version (user directive 2026-10-14): every
        # label renders the release version mtkgui.__version__
        # (starting v1.0.0.0) - develop commits never change it; the
        # build facts (branch / commit) come from version_info.
        self.version_info = get_version_info()
        from .gui_version import load_gui_version
        self.gui_version, self.gui_version_warning = load_gui_version()
        self.status_version = QLabel(
            f"GUI version: {self.version_info.display(include_dirty=False)}")
        self.status_version.setObjectName("muted")
        self.status_version.setStyleSheet("padding: 0 6px;")
        # display-only: not selectable / not editable
        self.status_version.setTextInteractionFlags(
            Qt.TextInteractionFlag.NoTextInteraction)
        self.status_version.setToolTip(
            f"GUI build {self.gui_version} | "
            f"build info: {self.version_info.display()} "
            f"(source: {self.version_info.source})")
        sb.addWidget(self.status_version)
        self._append_event_log(
            f"GUI version: {self.gui_version}")
        if self.gui_version_warning:
            self._append_event_log(
                f"WARNING: {self.gui_version_warning}", level="WARNING")
        self._append_event_log(
            f"Build: {self.version_info.display()} "
            f"(source: {self.version_info.source})")

        # Role / Mode badges: colored background + bold white text,
        # refreshed on File > Switch Account
        self.status_role = QLabel()
        self.status_mode = QLabel()
        sb.addWidget(self.status_role)
        sb.addWidget(self.status_mode)
        self._update_identity_status()

        self.status_user = QLabel(f"User: {getpass.getuser()}")
        self.status_user.setObjectName("muted")
        self.status_user.setStyleSheet("padding: 0 6px;")
        sb.addWidget(self.status_user)
        # M196: Help menu progress (only visible when rendering exceeds
        # the 300 ms delay); page-level Help buttons use their own inline bar.
        self.help_progress = QProgressBar()
        self.help_progress.setObjectName("helpProgress")
        self.help_progress.setVisible(False)
        sb.addWidget(self.help_progress)

        # global test-task progress: gray/empty when idle, live
        # 0-100% while running, fills full then auto-resets to 0 when
        # the job finishes (M0 layout optimization; the freed Station
        # ID space flows into the stretch here)
        self.status_progress = QProgressBar()
        self.status_progress.setTextVisible(True)
        self.status_progress.setFormat("Idle")
        self.status_progress.setRange(0, 1)
        self.status_progress.setValue(0)
        # M163-D3: a fixed 350 px bar (M101-E) overflowed the permanent
        # widgets once the window was <= 1280 px wide - the bar and the
        # "Shopfloor:" label intersected by 12-13 px.  Bounded and
        # stretchable: 350 px at normal widths, shrinking to 160 px before
        # anything can overlap.
        self.status_progress.setMinimumWidth(160)
        self.status_progress.setMaximumWidth(350)
        sb.addWidget(self.status_progress, 1)
        self._last_progress = (0, 1)
        self._progress_args = (0, 0)
        self._progress_reset_pending = False
        # 2026-10-17 user direction: the bar carries the ELAPSED task
        # time while a run is active (1 s clock tick)
        self._run_started_at = None
        self._run_clock = QTimer(self)
        self._run_clock.setInterval(1000)
        self._run_clock.timeout.connect(self._tick_run_clock)

        # M86: Shopfloor light - the SharePoint upload state, persisted in
        # state.json, so it is correct on the next launch too
        self.shopfloor_label = QLabel("Shopfloor:")
        self.shopfloor_label.setObjectName("muted")
        sb.addPermanentWidget(self.shopfloor_label)
        self.shopfloor_led = StatusLed()
        sb.addPermanentWidget(self.shopfloor_led)
        # M254g (ISSUE-14): the light reads state.json from disk - it is
        # not needed for the first paint, so it runs in the deferred
        # startup batch (see _run_deferred_startup).
        # M86 startup retry: once, after the window is up (non-blocking)
        QTimer.singleShot(0, self, qt_safe(self._startup_shopfloor_retry))
        QTimer.singleShot(0, self, qt_safe(self._start_session_check_daemon))

        # M95: the Console LED group was removed from the status bar (the
        # console window shows each channel's own state).  The console log
        # hook below stays.
        mcw = self.workflow_page.multi_console
        # M76/D6: a manual console send is mirrored into the Event Log
        mcw.console_log.connect(self._append_event_log)

        # current date (far right)
        self.status_date = QLabel(
            f"{datetime.now():%Y-%m-%d}")
        self.status_date.setObjectName("muted")
        self.status_date.setStyleSheet("padding: 0 6px;")
        sb.addPermanentWidget(self.status_date)

        # instrument connection lights are wired to the Equipment page
        # in _build_secondary_ui (M14 F2)
        # wire run progress to the status bar progress bar
        self.workflow_page.run_progress.connect(self._update_run_progress)
        # background phases (console connect, ...) -> busy progress bar
        self.workflow_page.phase_changed.connect(self._on_run_phase)
        self.workflow_page.instrument_error.connect(self._on_instrument_error)
        # task complete: fill the progress bar full then auto-reset
        self.workflow_page.run_finished.connect(
            self._finish_run_progress)
        # Module B: every counted product is captured into the session
        # batch (automatic report trigger, B4 §8.3)
        self.workflow_page.run_finished.connect(
            lambda: self._on_run_report_auto(
                getattr(self.workflow_page, "last_run_summary", {})))
        # long-task progress + Event-Log detail from the Yaml Build
        # page (Excel import / publish, T6) are wired in
        # _build_secondary_ui (M14 F2)
        if self.mode == "Virtual":
            # simulated instruments come up shortly after the GUI starts
            QTimer.singleShot(800, self, qt_safe(self._connect_virtual_instruments))

        # --- assemble the splitter: top | middle (tabs) | bottom --------
        self.splitter.addWidget(top)
        self.splitter.addWidget(self.tabs)
        self.splitter.addWidget(log_group)
        # layout priority hardening (B1 final rule 4): no pane may
        # ever collapse - the Event Log and the status bar above it
        # are permanent system UI, the tabbed workspace only fills
        # the middle viewport and can never push them out
        self.splitter.setChildrenCollapsible(False)
        self.splitter.setCollapsible(0, False)
        self.splitter.setCollapsible(1, False)
        self.splitter.setCollapsible(2, False)
        # hard vertical floors: the bottom region keeps at least the
        # full 4-row log plus caption under every sizing scenario
        log_group.setMinimumHeight(log_group.minimumSizeHint().height())
        self._log_group = log_group
        # top and bottom keep their natural size; the tabs take the rest
        self.splitter.setStretchFactor(0, 0)
        self.splitter.setStretchFactor(1, 1)
        self.splitter.setStretchFactor(2, 0)
        # initial sizes: top = all rows, bottom = the shrunken log
        # (1.05x of the 4 rows), middle = rest.  Enforced
        # again after the first layout pass - construction-time
        # sizeHints distort the distribution (same lesson as the P3
        # 1:1 splitter fix).
        top_h = max(top.sizeHint().height(), 180)
        bottom_h = self._log_expanded_h + 40
        middle_h = max(300, self.height() - top_h - bottom_h)
        initial = [top_h, middle_h, bottom_h]
        self.splitter.setSizes(initial)
        QTimer.singleShot(
            0, self, qt_safe(lambda: self.splitter.setSizes(initial)))

        self.setCentralWidget(central)
        # hard vertical threshold (B1 final rule 2): lock the window
        # height minimum AFTER the first layout pass (stylesheets and
        # fonts only reach full size at polish time) so neither
        # programmatic resize nor user dragging can ever squeeze the
        # Event Log / status bar out of the visible area.  Width stays
        # flexible - horizontal squeeze is absorbed by internal
        # scrollbars.
        QTimer.singleShot(0, self, qt_safe(self._lock_vertical_minimums))

        # M254g (ISSUE-14): everything that is not needed for the first
        # paint runs after the window is up - the visible window never
        # waits for it (< 300 ms rule).
        self._deferred_startup_done = False
        QTimer.singleShot(0, self, qt_safe(self._run_deferred_startup))

        # No YAML loaded yet -> clear ICT/FCT tables to 1 empty row each
        self.workflow_page.clear_tables()

    def _run_deferred_startup(self) -> None:
        """M254g (ISSUE-14): post-first-paint startup work.

        Nothing here is visible in the first frame: the console channels
        get their background and the shopfloor light reads its persisted
        state from disk.  Keeping them out of ``__init__`` is what makes
        the window appear without waiting for file I/O.
        """
        if getattr(self, "_deferred_startup_done", True):
            return
        self._deferred_startup_done = True
        _startup_begin("startup: deferred work")
        try:
            self.apply_background(self.bg_color)
            self._refresh_shopfloor_light()
        finally:
            _startup_end("startup: deferred work")

    # ------------------------------------------- M14 F2 lazy pages
    def _ensure_secondary_ui_deferred(self) -> None:
        """Schedule the one-shot secondary-page build (showEvent)."""
        if self._secondary_built or self._secondary_scheduled:
            return
        self._secondary_scheduled = True
        QTimer.singleShot(0, self, qt_safe(self._build_secondary_ui))

    def _ensure_secondary_ui(self) -> None:
        """Build the secondary pages on demand (tests / early access).

        In the running application ``showEvent`` schedules the build,
        so nothing here runs during MainWindow construction; property
        access before that (test suite) builds them immediately.
        """
        if not self._secondary_built:
            self._build_secondary_ui()

    @property
    def equipment_page(self):
        """Equipment tab page (built lazily, M14 F2)."""
        self._ensure_secondary_ui()
        return self._equipment_page

    @property
    def yaml_build_page(self):
        """Yaml Build tab page (built lazily, M14 F2)."""
        self._ensure_secondary_ui()
        return self._yaml_build_page

    def _replace_secondary_tab(self, placeholder, page, title: str) -> None:
        """Swap a placeholder tab for the real page, keeping the index
        (and therefore the fixed tab order) and visibility."""
        idx = self.tabs.indexOf(placeholder)
        visible = self.tabs.isTabVisible(idx) if idx >= 0 else True
        if idx >= 0:
            self.tabs.removeTab(idx)
            self.tabs.insertTab(idx, page, title)
        else:  # pragma: no cover - defensive
            self.tabs.addTab(page, title)
        self.tabs.setTabVisible(self.tabs.indexOf(page), visible)
        placeholder.deleteLater()

    def _build_secondary_ui(self) -> None:
        """Build the Equipment / Yaml Build tabs after the window is up.

        M14 F2: these two pages cost ~4.4 s on the Windows build and the
        operator only sees the Test Work Flow tab first.  All signal
        wiring that touches them lives here; the workflow-side lambdas
        (net catalog / DAQ AI rail count) are evaluated at CALL time and
        are re-bound once the pages exist.
        """
        if self._secondary_built:
            return
        self._secondary_built = True
        self._secondary_scheduled = False

        self._equipment_page = EquipmentPage()
        self._equipment_page.fixture_type_changed.connect(
            self._on_equipment_fixture_changed)
        self._equipment_page.set_fixture_type(self.fixture_type)
        from . import station_config
        _startup_mark("ui: EquipmentPage built")
        # M186 B: a loaded station file is the startup truth for the
        # equipment configs.  Console tabs and ports come from the
        # Equipment page's Host PC groups (five fixed channels).
        if self._station_config:
            # Host PC is a mandatory Equipment layer (F4 Console Config
            # opens host_pc.serial / host_pc.ssh).  A hand-written or
            # legacy station file may omit it; seed the factory group
            # without resurrecting any optional instrument.
            from .equipment_page import _mock_configs
            station_equipment = dict(
                self._station_config.get("equipment") or {})
            station_equipment.setdefault(
                "host_pc",
                project_config.equipment_to_yaml(
                    _mock_configs())["host_pc"])
            self._equipment_page.configs = \
                project_config._equipment_from_yaml(station_equipment)
            self._equipment_page.set_fixture_type(self.fixture_type)
            self._equipment_page.refresh_from_configs()
            # Migrate the legacy station ``console`` list into the Equipment
            # groups before the tabs are filled, otherwise the first Config
            # save would blank a port that only lived in that legacy list.
            legacy = station_config.console_groups_from_station(
                self._station_config)
            host = self._equipment_page.configs.setdefault(
                "host_pc", {"title": "Host PC", "groups": {}})
            groups = host.setdefault("groups", {})
            for group_name in ("serial", "ssh"):
                target = groups.setdefault(group_name, {})
                for name, fields in (legacy.get(group_name) or {}).items():
                    current = target.setdefault(name, {})
                    for field, value in fields.items():
                        if value and not str(
                                current.get(field) or "").strip():
                            current[field] = value
        self.workflow_page.multi_console.apply_station_channels(
            station_config.console_channels_from_equipment(
                project_config.equipment_to_yaml(
                    self._equipment_page.configs),
                fallback=(station_config.station_channels(
                    self._station_config) if self._station_config else None)))
        self._equipment_page.console_config_changed.connect(
            self._sync_console_channels)
        self._replace_secondary_tab(
            self._equipment_placeholder, self._equipment_page,
            "Equipment")

        self._yaml_build_page = YamlBuildPage()
        # M254g: a freshly built model is not "dirty" (Close / Load stay
        # quiet) - set here, where the page really is built, instead of in
        # __init__ (which forced the eager build).
        self._yaml_build_page.model.changed = False
        _startup_mark("ui: YamlBuildPage built")

        yb = self._yaml_build_page
        # M50: FCT step runtime references resolve against the CURRENT
        # project Equipment configuration (shared params live there).
        from .project_config import _equipment_to_yaml
        yb.equipment_provider = (
            lambda: _equipment_to_yaml(self._equipment_page.configs))
        # M83: the Console panel's channels feed the per-row channel combo
        # (keys follow the Console panel's own add order)
        yb.console_channels_provider = (
            lambda: [{"key": key, "kind": str(ch.get("kind") or ""),
                      "connected": bool(ch.get("connected")),
                      "port": str(ch.get("runtime_port") or ""),
                      "host": str(ch.get("host")
                                  or (ch.get("params") or {}).get("host")
                                  or ""),
                      "username": str(ch.get("username")
                                      or (ch.get("params") or {})
                                      .get("username") or "")}
                     for key, ch in self.workflow_page.multi_console
                     .channels.items()])
        # navigation: merged "Build ICT Test Work Flow Sequence" card
        # -> Test Work Flow tab, cursor on the ICT Test Cases table
        yb.test_workflow_requested.connect(self._goto_test_workflow)
        # M81/C4: FCT dialog "Config DUT Console" -> the console panel
        yb.console_config_requested.connect(self._goto_console)
        # the page-level "Close Yaml" / "Load current yaml" buttons
        # run the SAME slots as the File menu actions
        yb.close_yaml_requested.connect(self.close_yaml)
        yb.load_yaml_requested.connect(self._load_current_yaml)
        # the step edit dialog offers the nets PER TEST METHOD from
        # the Yaml Build model (parse result = single data source)
        self.workflow_page.net_catalog_provider = (
            lambda: yb.model.imported.get("testable_nets") or {})
        # the DAQ AI Net cell is read-only: its count comes from the
        # Channel Allocation tables (U2355A AI power rails)
        self.workflow_page.daq_ai_rail_count_provider = (
            lambda: len(self._rails_from_allocation(
                yb.model.channel_allocation)))
        # bidirectional sync (user direction 2026-10-14): the Build ICT
        # dialog seeds from the CURRENT ICT result rows (page -> dialog);
        # on OK the whole sequence flows back through ict_sequence_ready
        yb.current_ict_cases_provider = \
            self.workflow_page.current_ict_case_tuples
        # single sequence source (task): double-clicking a result row
        # asks the ONE Build dialog to open
        self.workflow_page.ict_build_requested.connect(yb.open_ict_sequence)
        self.workflow_page.fct_build_requested.connect(yb.open_fct_sequence)
        # block-04 sequence builder accepted: merge the standard
        # operations on the Test Work Flow page, then apply to yaml
        yb.ict_sequence_ready.connect(self._on_ict_sequence_ready)
        # P3-B5: block-07 FCT config accepted -> replace the FCT Test
        # Cases table with the generated sequence, then apply to yaml
        yb.fct_sequence_ready.connect(self._on_fct_sequence_ready)
        # M22b: the block-07 dialog's in-place "Apply & Save yaml" -
        # repaint every sequence view and save the project yaml at once
        yb.fct_sequence_applied.connect(self._on_fct_sequence_applied)
        # reverse sync: the Build FCT dialog seeds its console commands
        # from the CURRENT FCT Test Cases rows whenever it opens
        yb.current_fct_cases_provider = \
            self.workflow_page.current_fct_case_dicts
        # valid Apply on the Yaml Build page -> offer the file save
        yb.yaml_apply_committed.connect(self._on_yaml_apply_committed)
        # M44: a config page's Exit prompt chose "Save as new yaml"
        yb.save_as_yaml_requested.connect(self.save_yaml_as)
        # M186 B: page-level Apply Save Station Config -> station file slot
        self._equipment_page.station_save_requested.connect(
            self.save_station_config)
        self._equipment_page.log_line.connect(self._append_event_log)
        # Event-Log detail from the Yaml Build page (T6); the long-task
        # progress now drives the page's own FOREGROUND dialog
        # (ProgressBridge, M15) - the status-bar progress bar no longer
        # receives page tasks (user direction 2026-10-25)
        yb.task_log.connect(
            lambda level, msg:
                self._append_event_log(f"[{level}] {msg}"))

        # v2-3e: mount the seven-step wizard on the SAME model.  The v1
        # page stays alive (unparented) as the owner of Excel import /
        # export, the ICT / FCT dialogs and every provider wired above.
        from .gui.yamlbuild.wizard_shell import YamlBuildWizard
        self._yaml_wizard = YamlBuildWizard(model=yb.model)
        # M158b: node 04 mirrors the live Equipment node and its
        # "Open Equipment page" button switches tabs
        self._yaml_wizard.equipment_provider = yb.equipment_provider
        # M187: the resume strip reads the station through this provider.
        self._yaml_wizard.station_provider = lambda: self._station_config
        self._yaml_wizard.set_virtual_mode(
            self.role == ROLE_SUPERVISOR and self.mode == "Virtual")
        self._yaml_wizard.refresh_draft_actions()
        # M159: node 06 imports the steps captured in the console
        self._yaml_wizard.capture_buffer = self.capture_buffer
        # M83: node 06 picks the same console channels the Console panel owns
        self._yaml_wizard.set_console_channels_provider(
            yb.console_channels_provider)
        self._yaml_wizard.equipment_page_requested.connect(
            self._goto_equipment)
        # Node 07: a release is written, loaded, then the Test Work Flow
        # page opens ready to run it.
        self._yaml_wizard.test_workflow_requested.connect(
            self._run_released_plan)
        # M172: node panels' warnings (SPF checks, ingest findings) reach
        # the Event Log through the wizard's single mirror
        self._yaml_wizard.task_log.connect(
            lambda level, msg:
                self._append_event_log(f"[{level}] {msg}"))
        yb.setParent(None)
        yb.hide()

        host = QWidget()
        host.setObjectName("YamlBuildWizardHost")
        host_lay = QVBoxLayout(host)
        host_lay.setContentsMargins(0, 0, 0, 0)
        # M127: the in-page "Export to Excel" strip is gone - the page
        # shows nothing but the flowchart.  The workbook export stays
        # reachable through File > "Export Config Workbook..." (same
        # slot: yb._export_excel_menu -> yb._export_excel).
        host_lay.addWidget(self._yaml_wizard, 1)
        self._yaml_build_host = host
        self._replace_secondary_tab(
            self._yaml_build_placeholder, host, "Yaml Build")

        # the FCT launcher node opens the v1 page's dialog owner
        self._yaml_wizard.build_fct_requested.connect(yb.open_fct_sequence)
        # M272: Discard Draft asks the main window to delete the loaded draft
        # and reset the whole GUI to Node 01.
        self._yaml_wizard.discard_draft_requested.connect(
            self._discard_yaml_draft)

        # M103: mounting the wizard seeds derived sequences into the
        # model - that is initialisation, not a user edit
        self.yaml_build_page.model.changed = False
        self._apply_page_permissions()
        # restore the power-rails capture from the persisted Yaml Build
        # model state (channel allocation / previous rail config)
        QTimer.singleShot(0, self, qt_safe(self._sync_rails_to_workflow))

    def _apply_page_permissions(self) -> None:
        """Apply the role / mode / fixture state to the secondary pages
        (called once they exist; M14 F2)."""
        idx = self.tabs.indexOf(self._yaml_build_host)
        if idx >= 0:
            self.tabs.setTabVisible(idx, self._can_yaml_build)
        # M37: Virtual mode offers every standard operation in the
        # sequence editors (no hardware configuration needed)
        self._yaml_build_page.set_virtual(self.mode == "Virtual")
        # M103: one decision owns the Excel items + the whole editor
        self._apply_yaml_guards()
        self._equipment_page.set_config_allowed(
            self._can_equipment_config and not self._station_readonly)
        self._equipment_page.set_mode(self.mode)
        self._equipment_page.set_manual_fixture(self._manual_fixture)
        if self._station_readonly:
            # M186 B: an invalid station file disables the run entirely
            self.workflow_page.btn_run.setEnabled(False)

    def _on_tab_clicked(self, index: int) -> None:
        """M10-FIX2 F7: apply the tab click immediately and idempotently.

        ``QTabWidget`` switches on the mouse release; if the first
        press lands while the page is still settling (layout / focus
        hand-off) the switch can be lost.  Setting the index on the
        press makes it deterministic; clicking the current tab is a
        no-op.
        """
        if index >= 0 and index != self.tabs.currentIndex():
            _startup_mark(
                f"page switch -> {self.tabs.tabText(index)}",
                category="page")
            self.tabs.setCurrentIndex(index)

    def _build_menus(self):
        # macOS: keep the menus inside the window - the native macOS menu
        # bar moves them to the top of the screen and the window shows none
        self.menuBar().setNativeMenuBar(False)
        file_menu = self.menuBar().addMenu("File")
        # a Python reference keeps the wrapper (and its submenus) alive
        self._file_menu = file_menu
        self.act_load_yaml = file_menu.addAction(
            "Load Yaml…", self.load_yaml)
        self.act_load_yaml.setShortcut(QKeySequence("Ctrl+O"))
        # M103: the menu (write to the current file) and node 07
        # (publish Draft + archive) had one label for two behaviours
        self.act_save_yaml = file_menu.addAction(
            "Save Yaml (current file)", self.apply_and_save_yaml)
        self.act_save_yaml.setShortcut(QKeySequence("Ctrl+S"))
        self.act_save_yaml.setToolTip(
            "No current file yet - this opens Save Yaml As…")
        self.act_save_yaml_as = file_menu.addAction(
            "Save Yaml As… (current file)", self.save_yaml_as)
        self.act_save_yaml_as.setShortcut(QKeySequence("Ctrl+Shift+S"))
        self.act_close_yaml = file_menu.addAction(
            "Close Yaml", self.close_yaml)
        file_menu.addSeparator()
        # M103: one Excel submenu (contract §7).  The four items keep
        # the _can_yaml_build gate; Export MTK ICT Sheet also needs a
        # loaded YAML whose validate_all() is empty (re-checked on
        # every submenu open - contract §8.1 item 12).
        self._excel_menu = file_menu.addMenu("Excel")
        self.act_export_excel = self._excel_menu.addAction(
            "Export Config Workbook…", self._export_excel_menu)
        self.act_import_ict_plan = self._excel_menu.addAction(
            "Import Traditional ICT Test Plan…",
            self._import_traditional_plan_menu)
        self.act_import_excel = self._excel_menu.addAction(
            "Import MTK ICT Sheet (Route C)…",
            self._import_mtk_sheet_menu)
        self.act_export_ict_plan = self._excel_menu.addAction(
            "Export MTK ICT Sheet (Route C)…",
            self._export_mtk_sheet_menu)
        self._excel_menu.aboutToShow.connect(self._refresh_excel_menu)
        file_menu.addSeparator()
        self.act_switch = file_menu.addAction(
            "Switch Account…", self.switch_account)
        file_menu.addSeparator()
        self.act_restart = file_menu.addAction(
            "Restart GUI", self._restart_gui)
        self.act_restart.setToolTip(
            "Close this window cleanly and start a new GUI process "
            "(same account, same command line)")
        self.act_exit = file_menu.addAction("Exit", self.close)

        view_menu = self.menuBar().addMenu("View")
        view_menu.addAction(
            "Console Background Color…", self.choose_background)
        # selectable GUI colour themes (whole application restyled)
        theme_menu = view_menu.addMenu("GUI Theme")
        self._theme_group = QActionGroup(self)
        self._theme_group.setExclusive(True)
        current = saved_theme()
        for name in GUI_THEMES:
            act = theme_menu.addAction(name)
            act.setCheckable(True)
            act.setChecked(name == current)
            self._theme_group.addAction(act)
            act.triggered.connect(
                lambda _checked=False, n=name: self.apply_gui_theme(n))

        settings_menu = self.menuBar().addMenu("Settings")
        self.settings_menu = settings_menu  # keep the wrapper alive
        # supervisor-only: configure which rights operator accounts get
        self.act_permissions = settings_menu.addAction(
            "Operator Permissions…", self._open_permissions_dialog)
        # item 15: Auto-SN is a configuration function -> its entry
        # moved from the main running toolbar to the Settings menu
        # (checkable action owned by the workflow page).
        settings_menu.addAction(self.workflow_page.act_auto_sn)
        # Serial Number format rule: {"prefix": str, "length": str};
        # both optional, empty means that part is not checked.
        self.sn_config = {"prefix": "", "length": ""}
        act_serial_check = QAction("Serial Number Format Check...", self)
        act_serial_check.triggered.connect(self._open_serial_format_dialog)
        self.act_serial_check = act_serial_check
        settings_menu.addAction(act_serial_check)
        # Virtual mode only (supervisor): random fault-injection config
        self.act_fault_inject = settings_menu.addAction(
            "Virtual Fault Injection...", self._open_fault_dialog)
        # M96: where the reports land is a configuration function - the
        # entry lives here, not in the Report menu.
        self.act_report_folders = settings_menu.addAction(
            "Report Folders…", self._open_report_folders_dialog)
        # M11: Event Log display level - exclusive pair, the choice is
        # persisted and re-applied on the next login.  Operators keep
        # the entries VISIBLE but disabled (simplified only).
        settings_menu.addSeparator()
        # M90: the two display levels live in one compact submenu, so the
        # Settings menu keeps a single row for them.  Behaviour is
        # unchanged: exclusive pair, persisted, role gated.
        self.event_log_menu = settings_menu.addMenu("Event Log")
        self._event_log_group = QActionGroup(self)
        self._event_log_group.setExclusive(True)
        self.act_event_log_simplified = self.event_log_menu.addAction(
            "Simplified")
        self.act_event_log_simplified.setCheckable(True)
        self._event_log_group.addAction(self.act_event_log_simplified)
        self.act_event_log_simplified.triggered.connect(
            lambda _checked=False: self._set_event_log_level(SIMPLIFIED))
        self.act_event_log_detailed = self.event_log_menu.addAction(
            "Detailed")
        self.act_event_log_detailed.setCheckable(True)
        self._event_log_group.addAction(self.act_event_log_detailed)
        self.act_event_log_detailed.triggered.connect(
            lambda _checked=False: self._set_event_log_level(DETAILED))
        # the Test Work Flow page queries this in its pre-test phase
        self.workflow_page.sn_format = lambda: dict(self.sn_config)

        # ------------------------------------------- V4.0: Tools menu
        # final menu order (fixed): File / View / Settings -> Tools ->
        # Report -> Help (rightmost).  The menu bar is built once and
        # never reordered by page, project or window state.
        tools_menu = self.menuBar().addMenu("Tools")
        # M51 §3: full-lifecycle performance log switch.  The checkbox
        # reflects the SAVED setting (next start), never the running
        # session - toggling must not open / close the log mid-session.
        self.act_perf_timing = tools_menu.addAction(
            "Record performance timing (this session)")
        self.act_perf_timing.setCheckable(True)
        self.act_perf_timing.setChecked(bool(perf_timing_enabled()))
        self.act_perf_timing.setToolTip(
            "M125: on by default while the GUI is being developed. "
            "Toggling applies IMMEDIATELY - the log file is created on "
            "the first line and a freeze is logged as a [STALL] line.")
        self.act_perf_timing.toggled.connect(self._set_perf_timing_enabled)
        self.act_show_perf_log = tools_menu.addAction(
            "Show Performance Timing Log…")
        self.act_show_perf_log.setToolTip(
            "Open the live timing window: every node / page action with "
            "its duration, plus [STALL] lines naming the freeze")
        self.act_show_perf_log.triggered.connect(self._show_perf_timing_log)
        tools_menu.addSeparator()
        # M78-3: one application-level stall watchdog value (no YAML field)
        self.act_fct_watchdog = tools_menu.addAction("FCT Watchdog…")
        self.act_fct_watchdog.setToolTip(
            "Fail a step early when the DUT stops talking (0 = off; "
            "applies to the next run)")
        self.act_fct_watchdog.triggered.connect(self._configure_fct_watchdog)
        # shared instrument session reused by the Instruments panel and
        # published to the workflow page (M83/C14: the Run press opens
        # its own rack when no session exists)
        self._tools_gateway = None
        # one-shot paint-time vertical floor lock (see paintEvent)
        self._vmin_locked = False
        # File > Restart GUI: close normally, then start a fresh process
        self._restart_requested = False

        # ------------------- item 15: VS style Run menu -------------
        # All run / debug control entries moved here from the workflow
        # page Run Control panel; every item carries the standard
        # Visual Studio shortcut (bound on the shared QAction objects,
        # so the shortcuts work application-wide in real time).
        # item 17 rollback: the main top toolbar was removed - Run /
        # Stop returned to the Run Control panel as the primary
        # operation entrance; the Run menu keeps the VS shortcuts.
        run_menu = self.menuBar().addMenu("Run")
        self.run_menu = run_menu  # keep the Python wrapper alive
        wf = self.workflow_page
        run_menu.addAction(wf.btn_run)                  # F5
        run_menu.addAction(wf.act_run_without_debug)    # Ctrl+F5
        run_menu.addAction(wf.btn_stop)                 # Shift+F5
        run_menu.addAction(wf.act_restart)              # Ctrl+Shift+F5
        run_menu.addSeparator()
        run_menu.addAction(wf.btn_step)                 # F10
        run_menu.addAction(wf.act_step_into)            # F11
        run_menu.addAction(wf.btn_continue)             # Shift+F11
        run_menu.addSeparator()
        run_menu.addAction(wf.act_toggle_breakpoint)    # F9
        run_menu.addAction(wf.act_clear_breakpoints)    # Ctrl+Shift+F9
        run_menu.addAction(wf.act_run_to_cursor)        # Ctrl+F10

        # ---------------------------------------------- V4.0: Report menu
        # 2026-10-17 user direction: the menu items OPEN the output
        # folders - the reports themselves are generated automatically
        # after every counted test run
        self.report_menu = self.menuBar().addMenu("Report")
        self.act_dut_report = self.report_menu.addAction(
            "DUT Report", self._open_dut_report_folder)
        self.act_dut_report.setShortcut(QKeySequence("Ctrl+Shift+D"))
        self.act_report_event_log = self.report_menu.addAction(
            "Event Log Folder…", self._open_report_event_log)
        self.act_report_event_log.setShortcut(QKeySequence("Ctrl+Shift+E"))
        # M96: 'DAQ CSV Data' opened the very same folder as 'DUT Report'
        # (the DAQ captures live inside the per-DUT identity folders) and
        # the folder configuration moved to Settings > Report Folders….
        self.act_statistics = self.report_menu.addAction(
            "Statistics", self._open_statistics)
        self.act_statistics.setShortcut(QKeySequence("Ctrl+Shift+T"))
        # 2026-11 user direction: SharePoint upload is re-enabled for the
        # Supervisor (the browser-session import is an engineer/setup task).
        # The enabled state and tooltip are set in apply_permissions.
        self.sp_upload_action = self.report_menu.addAction(
            "SharePoint Upload…", self._open_sharepoint_upload)

        # ------------------------------------------------ V4.0: Help menu
        # Help stays the rightmost menu of the fixed final order; the
        # User Guide opens ONE web page containing every chapter and
        # Version History opens the release log (releases only).
        self.help_menu = self.menuBar().addMenu("Help")
        self.help_action = self.help_menu.addAction(
            "User Guide", self._open_help)
        self._help_launcher = None
        self.help_menu.addAction("Version History",
                                 self._open_version_history)
        self.help_menu.addSeparator()
        self.help_menu.addAction("About", self._open_about)

    def _set_perf_timing_enabled(self, checked: bool) -> None:
        """M125: switch the probe for THIS session and persist the choice.

        A restart is no longer needed: the log file is created on the
        first line, and the stall watchdog starts / stops with the
        switch.  The Event Log says which way it went - no modal dialog
        on a menu toggle during development.
        """
        enabled = perf_timing_set_runtime(bool(checked))
        perf_timing_save_enabled(bool(checked))
        self._append_event_log(
            f"[Tools] performance timing log: "
            f"{'ON' if enabled else 'OFF'} (this session, saved for next start)")

    def _show_perf_timing_log(self) -> None:
        """Tools > Show Performance Timing Log - the live window (M125)."""
        from .gui.perf_log_view import show_log
        dlg = show_log(self)
        self._perf_log_dialog = dlg
        try:
            dlg.setMinimumWidth(min(900, self.width()))
        except Exception:                                   # pragma: no cover
            pass

    # ---------------------------------------------- File > Restart GUI
    def _restart_gui(self) -> None:
        """Close this process and start a clean one (M125b).

        The restart goes through the SAME guards as Exit: a run in
        progress blocks it, and unsaved configuration asks first.  The
        new process inherits the account and the command line, so a
        Supervisor restart stays a Supervisor restart.
        """
        if self._run_active:
            QMessageBox.information(
                self, "Restart GUI",
                "Stop the run before exiting or restarting - the "
                "fixture is still driving the DUT.")
            return
        self._restart_requested = True
        self._append_event_log("[File] restart GUI requested")
        self.close()
        if self._restart_requested:
            # the close was refused (unsaved config, active run) - drop
            # the request so a later plain Exit does not restart the GUI
            self._restart_requested = False

    def _spawn_new_instance(self) -> None:
        """Start the same program again, detached from this process."""
        import sys

        from PySide6.QtCore import QProcess

        try:
            if getattr(sys, "frozen", False):
                program = sys.executable
                args = [str(a) for a in sys.argv[1:]]
            else:
                program = sys.executable
                args = [str(a) for a in sys.argv]
            # the new process starts in the program directory (repo root
            # in development, the exe folder when frozen) - never in the
            # interpreter's bin directory
            ok = QProcess.startDetached(
                program, args, str(app_paths.program_dir()))
            self._append_event_log(
                f"[File] new GUI process started "
                f"({'ok' if ok else 'FAILED'}) - this one exits now")
        except Exception as exc:                    # pragma: no cover
            QMessageBox.critical(
                self, "Restart GUI",
                f"Could not start a new GUI process:\n{exc}")

    # ------------------------------------------------- V4.0 Help/Report
    def _open_help(self):
        """Help > User Guide: render the guide without blocking the UI."""
        from .gui import help_content as hc
        if self._help_launcher is None:
            self._help_launcher = HelpLauncher(
                self.help_action, self.help_progress, self)
        self._help_launcher.open(hc.render_guide)

    def _open_version_history(self):
        """Help > Version History: render the release log (one entry
        per Release; develop commits are not recorded) into a styled
        HTML page and open it in the system web browser."""
        from .gui.help_content import open_version_history
        open_version_history()

    def _open_about(self):
        """Help > About: version, branch, build info (Module C)."""
        from .gui.help_content import about_html
        dlg = QDialog(self)
        dlg.setWindowTitle("About MTK GUI")
        lay = QVBoxLayout(dlg)
        browser = QTextBrowser()
        browser.setHtml(about_html())
        browser.setOpenExternalLinks(False)
        lay.addWidget(browser)
        buttons = QDialogButtonBox(QDialogButtonBox.StandardButton.Ok)
        buttons.accepted.connect(dlg.accept)
        lay.addWidget(buttons)
        fit_dialog(dlg, 460, 360)
        dlg.exec()

    def _generate_dut_report_files(self, report) -> None:
        """Write one DUT's certificate PDF + MES CSV into its IDENTITY
        folder under the DUT Report root (2026-10-17 user direction:
        folder AND file names carry Part# / Core ID / Batch# / Serial#
        / timestamp).  When this run captured a DAQ CSV, the report
        joins THAT folder; otherwise an identity folder is created.
        The CSV is written synchronously (fast file IO); the heavy
        1200-dpi PDF rasterization runs on a WORKER THREAD - the GUI
        stays responsive while the report renders (the user can start
        testing the next DUT immediately).  Failures are logged, never
        raised into the run path."""
        from mtkgui import report_paths
        try:
            from mtkgui.engine.report import save_dut_csv
            from mtkgui.gui import dut_pdf
            meta = self.workflow_page.product_info()
            # M191: THIS run's evidence folder wins; a DAQ capture folder
            # and the legacy identity folder are fallbacks (tests only).
            page_run_dir = getattr(self.workflow_page, "run_dir", None)
            capture_csv = getattr(self.workflow_page, "rail_csv_path", None)
            if page_run_dir:
                run_dir = Path(page_run_dir)
            elif capture_csv and Path(capture_csv).is_file():
                run_dir = Path(capture_csv).parent
            else:
                out = report_paths.dut_folder()
                run_dir = out / (
                    "_".join(dut_pdf.safe_name(v) for v in
                             (meta.get("part") or "NA",
                              meta.get("core_id") or "NA",
                              meta.get("batch") or "NA",
                              report.serial_no or "DUT"))
                    + f"_{datetime.now():%Y%m%d_%H%M%S}")
            run_dir.mkdir(parents=True, exist_ok=True)
            csv = save_dut_csv(report, run_dir, batch=meta.get("batch", ""),
                               core_id=meta.get("core_id", ""),
                               part=meta.get("part", ""))
            # M191: the full run transcript as console.log (UTF-8); the
            # PDF-side ASCII dump stays separate.
            from mtkgui.gui.report_export import (save_console_dump,
                                                  save_console_text)
            save_console_text(report, run_dir)
            meta["console_log"] = "console.log"
            pdf_path = run_dir / dut_pdf.dut_pdf_name(report, meta)
            # M80-F: the FULL transcript always lands next to the PDF as an
            # ASCII dump; the PDF appendix is capped at 10 pages instead.
            dump_path = save_console_dump(report, run_dir, pdf_path.stem)
            meta["console_dump"] = dump_path.name
            # M191: dut.json - the run identity + verdict (never raises)
            page = self.workflow_page
            if getattr(page, "run_dir", None):
                try:
                    from mtkgui.run_metadata import write_dut_json
                    started = getattr(page, "run_started_at", None)
                    info = page.product_info()
                    write_dut_json(
                        run_dir,
                        run_id=getattr(page, "run_id", ""),
                        date=(started.strftime("%Y-%m-%d")
                              if started else ""),
                        time=(started.strftime("%H:%M:%S")
                              if started else ""),
                        serial=(info.get("serial")
                                or getattr(report, "serial_no", "") or "DUT"),
                        core_id=info.get("core_id", ""),
                        part_number=info.get("part", ""),
                        hw_version=info.get("hw_version", ""),
                        batch=info.get("batch", ""),
                        verdict=getattr(report, "overall_result", "ERROR"),
                        duration_s=(
                            getattr(page, "last_run_summary", None)
                            or {}).get("cycle_s", 0.0))
                except Exception as exc:         # noqa: BLE001 - never raise
                    self._append_event_log(
                        f"WARNING: dut.json write failed: {exc}",
                        level=IMPORTANT)
            else:
                self._append_event_log("dut.json skipped: no run folder")
            # M78-4: remember the artifact this run expects; the next
            # Run press warns (never blocks) when it was never written.
            self.workflow_page.last_report_artifact = str(pdf_path)
            self.workflow_page.report_artifact_pending = True
            # dedup guard: the same run must never be rendered twice
            # (double run_finished / retried trigger would race two
            # workers on the same file)
            if str(pdf_path) in self._report_jobs:
                return
            self._report_jobs.add(str(pdf_path))
            # M81: the render runs in a child process so this window never
            # freezes; the foreground bridge stays repaintable meanwhile.
            self.workflow_page.begin_report()
            self._report_bridge.stage(0, "DUT report: preparing")
            self._append_event_log(
                f"[{datetime.now():%H:%M:%S}] DUT report: rendering "
                f"{report.serial_no or 'n/a'}")
            from dataclasses import asdict
            self._render_client.render(asdict(report), meta, str(pdf_path))
        except Exception as e:                   # noqa: BLE001
            self._append_event_log(
                f"[{datetime.now():%H:%M:%S}] DUT report generation "
                f"failed: {e}")

    def _on_dut_pdf_done(self, path: str) -> None:
        self.workflow_page.report_artifact_pending = False
        self._append_event_log(
            f"[{datetime.now():%H:%M:%S}] DUT report generated: "
            f"{Path(path).name}")

    def _on_dut_pdf_failed(self, error: str) -> None:
        # M78-4: the artifact was never written -> the next Run will
        # warn (never block) before clearing the console evidence.
        self.workflow_page.report_artifact_pending = False
        self._append_event_log(
            f"[{datetime.now():%H:%M:%S}] DUT report generation "
            f"failed: {error}")

    def _on_dut_pdf_fitted(self, pt: float) -> None:
        """AUTO-FIT observability: when wide content forced the body
        font below 8 pt, say so - a recurring shrink means the report
        layout needs a proper fix for that content shape."""
        if pt < 8.0:
            self._append_event_log(
                f"[{datetime.now():%H:%M:%S}] DUT report auto-fit: body "
                f"font reduced to {pt} pt (content wider than A4)")

    def _on_render_progress(self, done: int, total: int) -> None:
        """Child render progress -> the foreground dialog (5 … 95 %)."""
        self._report_bridge.stage(
            5 + int(90 * done / max(1, total)),
            f"DUT report: page {done}/{total}")

    def _on_render_finished(self, path: str) -> None:
        self._report_jobs.discard(str(path))
        self._report_bridge.stage(100, "DUT report: done")
        self.workflow_page.end_report()
        self._on_dut_pdf_fitted(self._render_client.last_font_pt)
        self._on_dut_pdf_done(path)
        # M86 retry moment 1: end of run - publish this run's own folder
        try:
            folder = Path(path).parent
            self._shopfloor_upload(
                [str(item) for item in folder.iterdir() if item.is_file()])
        except OSError:
            pass

    def _on_render_failed(self, message: str) -> None:
        artifact = str(getattr(self.workflow_page, "last_report_artifact",
                               "") or "")
        if artifact:
            self._report_jobs.discard(artifact)
        self._report_bridge.stage(100, "DUT report: failed")
        self.workflow_page.end_report()
        self._on_dut_pdf_failed(message)

    # ------------------------------------------------- M86 shopfloor light
    def _refresh_shopfloor_light(self) -> None:
        """The light mirrors state.json only - closeEvent never writes it."""
        key, tip = light_ui(sharepoint_store.load_state())
        self.shopfloor_led.set_state(key)
        self.shopfloor_led.setToolTip(tip)
        self.shopfloor_label.setToolTip(tip)

    def _start_session_check_daemon(self) -> None:
        """Start the non-blocking Session Check worker if configured."""
        if self._session_check_daemon is not None:
            return
        try:
            from mtkgui.engine import session_check
            from mtkgui.engine.station_upload import (
                probe_connection, session_check_config,
            )
            section = sharepoint_store.load_config()
            cfg = session_check_config(section)
            if not cfg.get("enabled") or not str(
                    section.get("site_url") or "").strip():
                return
            state_root = app_paths.work_dir() / "sharepoint_state"
            virtual = self.mode == "Virtual"

            def probe():
                return probe_connection(
                    sharepoint_store.load_config(), state_root,
                    virtual=virtual)

            daemon = session_check.SessionCheckDaemon(
                cfg, probe, state_dir=state_root,
                on_change=self.session_check_changed.emit)
            self._session_check_daemon = daemon
            daemon.start()
        except Exception:                 # noqa: BLE001 - never break startup
            self._session_check_daemon = None

    def _stop_session_check_daemon(self) -> None:
        daemon = getattr(self, "_session_check_daemon", None)
        self._session_check_daemon = None
        if daemon is None:
            return
        try:
            daemon.stop()
            daemon.join(timeout=2.0)
        except Exception:                 # noqa: BLE001 - teardown only
            pass

    def _reload_session_check_config(self, _section=None) -> None:
        """Save-triggered reload: enabled/disabled takes effect now."""
        try:
            from mtkgui.engine.station_upload import session_check_config
            section = sharepoint_store.load_config()
            cfg = session_check_config(section)
            if self._session_check_daemon is None:
                return
            self._session_check_daemon.reload_config(cfg)
        except Exception:                 # noqa: BLE001 - never break save
            pass

    def _on_session_check_changed(self, snap: dict) -> None:
        state = str((snap or {}).get("state") or "")
        light = {"green": "ok", "yellow": "busy",
                 "red": "fail", "grey": "off"}.get(state, "off")
        try:
            sharepoint_store.save_state(light=light)
        except Exception:                 # noqa: BLE001 - UI only
            pass
        self._refresh_shopfloor_light()

    def _shopfloor_upload(self, files) -> None:
        """Hand one batch to the worker (never blocks the GUI thread)."""
        paths = [str(path) for path in (files or []) if str(path)]
        if not paths:
            return
        worker = ShopfloorUploadWorker(paths, sharepoint_store.load_config(),
                                       parent=self)
        worker.done.connect(qt_safe(self._on_shopfloor_done))
        worker.finished.connect(
            lambda w=worker: self._shopfloor_workers.discard(w))
        self._shopfloor_workers.add(worker)
        if self._session_check_daemon is not None:
            self._session_check_daemon.upload_active = True
        sharepoint_store.save_state(light="busy")
        self._refresh_shopfloor_light()
        worker.start()

    def _on_shopfloor_done(self, ok: bool, uploaded: int, pending: int,
                           reason: str) -> None:
        self._record_session_from_upload(ok, reason)
        self._refresh_shopfloor_light()
        stamp = f"[{datetime.now():%H:%M:%S}] "
        if ok and uploaded:
            from mtkgui.engine.station_upload import station_folder_name
            self._append_event_log(
                f"{stamp}SharePoint: uploaded {uploaded} file(s) to "
                f"{station_folder_name(sharepoint_store.load_config())}/"
                f"{report_paths.project_key()}")
        elif pending:
            self._append_event_log(
                f"{stamp}SharePoint: {pending} file(s) pending - "
                f"{reason or 'upload failed'}")

    def _record_session_from_upload(self, ok: bool, error: str = "") -> None:
        """An upload result is equivalent to one Session Check probe."""
        try:
            daemon = getattr(self, "_session_check_daemon", None)
            if daemon is not None:
                daemon.upload_active = False
                snap = daemon.manual_result(ok, error or "upload failed")
                self._on_session_check_changed(snap)
                return
            from mtkgui.engine import session_check
            from mtkgui.engine.station_upload import session_check_config
            section = sharepoint_store.load_config()
            cfg = session_check_config(section)
            state_root = app_paths.work_dir() / "sharepoint_state"
            state = session_check.load_state(state_root)
            machine = session_check.SessionCheckMachine(
                cfg, state, now=time.time())
            if state.get("state") == session_check.STATE_GREY:
                machine.arm()
            snap = (machine.record_success(manual=True) if ok
                    else machine.record_failure(error=error or "upload failed"))
            session_check.save_state(snap, state_root)
            state_name = str(snap.get("state") or "")
            light = {"green": "ok", "yellow": "busy",
                     "red": "fail", "grey": "off"}.get(state_name, "off")
            sharepoint_store.save_state(light=light)
        except Exception:                 # noqa: BLE001 - never break upload
            pass

    def _startup_shopfloor_retry(self) -> None:
        """Once, after the window is up: retry the previous queue."""
        if self._shopfloor_started:
            return
        self._shopfloor_started = True
        pending = [str(name) for name in
                   (sharepoint_store.load_state().get("pending") or [])
                   if str(name)]
        if pending:
            self._shopfloor_upload(pending)

    def _on_run_report_auto(self, summary: dict) -> None:
        """Automatic report capture (B4 §8.3 trigger): every counted
        product appends to the session batch AND gets its certificate
        report generated immediately (2026-10-17 user direction).
        2026-10-17 refinement: the start is announced in the Event Log
        right away and the (heavier) rendering is DEFERRED a beat onto
        the event loop so the finished-run UI never freezes."""
        if not summary.get("counted"):
            return
        # M10-FIX4 F1: persist the finished unit into the statistics
        # history BEFORE any counter reset (Close Yaml).  Statistics
        # must never break a run: a failure only logs a WARNING.
        try:
            from mtkgui.gui.statistics_store import (
                append_run,
                record_from_page,
            )
            page = self.workflow_page
            runs = getattr(page, "cycle_times", None) or []
            if runs and append_run(record_from_page(page)) is None:
                raise OSError("run history is not writable")
        except Exception as exc:                # noqa: BLE001
            self._append_event_log(
                f"WARNING: statistics record not saved: {exc}",
                level=IMPORTANT)
        from mtkgui.engine.report import BatchSummary, DutReport
        report = DutReport.from_session(self.workflow_page)
        self._session_reports.append(report)
        # keep the latest batch on hand for Report > Batch Summary
        self._last_batch = BatchSummary(reports=list(self._session_reports))
        if report.items:
            import os
            if os.environ.get("MTK_SMOKE_NO_REPORT") == "1":
                # Headless smoke only: no user can acknowledge the render
                # dialog and each PDF render takes ~10 s, which would
                # strand application-modal dialogs across later sections.
                # The PDF/render path itself has dedicated pytest
                # coverage (tests/gui/test_dut_report_pdf,
                # test_m81_report_render_proc, test_report_menu_folders);
                # keep only an Event Log line.
                self._append_event_log(
                    f"[{datetime.now():%H:%M:%S}] DUT report render "
                    f"skipped in smoke mode ({len(report.items)} items, "
                    f"serial {report.serial_no or 'n/a'})")
                return
            self._append_event_log(
                f"[{datetime.now():%H:%M:%S}] DUT report generating "
                f"({len(report.items)} items, serial "
                f"{report.serial_no or 'n/a'})...")
            QTimer.singleShot(
                150, self,
                qt_safe(lambda: self._generate_dut_report_files(report)))

    def _open_dut_report_folder(self):
        """Report > DUT Report: open the folder where the automatic
        DUT reports (PDF + MES CSV) land - <reports root>/DUT Report.
        The root and the name come from Settings > Report Folders… (M96)."""
        from mtkgui import report_paths
        self._open_report_dir(
            report_paths.dut_folder(), "DUT Report")

    def _configure_fct_watchdog(self):
        """M78-3/M83/C13: Tools > FCT Watchdog - ONE app-level numeric
        setting explained in a small dialog (width tier 560).

        The stall watchdog window (seconds) applies to console / SSH
        steps and host-command stdout; 0 disables it.  The value is
        persisted across sessions and takes effect on the next run."""
        current = float(getattr(self.workflow_page, "fct_watchdog_s",
                                FCT_WATCHDOG_DEFAULT) or 0.0)
        dlg = FctWatchdogDialog(current, self)
        if dlg.exec() != QDialog.DialogCode.Accepted:
            return
        saved = save_fct_watchdog_s(dlg.value())
        self.workflow_page.fct_watchdog_s = saved
        shown = "off" if saved <= 0 else f"{saved:g}s"
        self._append_event_log(
            f"[Tools] FCT Watchdog: {shown} (applies to the next run)")

    def _open_report_dir(self, path: Path, title: str) -> None:
        """Create-if-missing and open a report folder in the system
        file manager."""
        from PySide6.QtGui import QDesktopServices
        from PySide6.QtCore import QUrl
        try:
            path.mkdir(parents=True, exist_ok=True)
        except OSError as e:
            QMessageBox.warning(self, title,
                                f"Cannot create the folder:\n{path}\n\n{e}")
            return
        QDesktopServices.openUrl(QUrl.fromLocalFile(str(path)))
        self._append_event_log(
            f"[{datetime.now():%H:%M:%S}] Opened {title} folder: {path}")

    def _open_report_folders_dialog(self):
        """Settings > Report Folders…: choose the reports root folder
        (Browse) and the DUT sub-folder name.  Defaults: the station work
        folder + ``DUT Report``; the event log has its own folder."""
        from .gui.report_settings_dialog import ReportFoldersDialog
        from mtkgui import report_paths

        dlg = ReportFoldersDialog(self)
        if not dlg.exec():
            return
        self._append_event_log(
            f"Report folders updated - DUT reports: "
            f"{report_paths.dut_folder()} | event logs: "
            f"{report_paths.event_log_path().parent}", "IMPORTANT")

    def _open_report_event_log(self):
        """Report > Event Log Folder…: open the Event Log folder - the
        session .log auto-save files land in <station root>/logs/event
        (v2/C3)."""
        from mtkgui import report_paths
        self._open_report_dir(
            report_paths.event_log_path().parent, "Event Log Folder")

    def _open_sharepoint_upload(self):
        """Report > SharePoint Upload…: site link + connectivity test +
        local folder + upload mode (real-time sync / packaged upload
        with a period).  Virtual mode drives the FakeSharePoint
        transport (demo), Real mode talks HTTP to the configured site.
        The 30 s auto-drive runs while the dialog is open."""
        from .gui.sharepoint_center import SharePointCenterDialog
        # The dialog drives its own Session Check / Test Connection while
        # open; pause the background daemon so both never race on state.
        self._stop_session_check_daemon()
        dlg = SharePointCenterDialog(
            self, virtual=self.workflow_page.virtual_mode,
            project_yaml_path=self._project_path)
        if hasattr(dlg, "config_saved"):
            dlg.config_saved.connect(self._reload_session_check_config)
        # M11: the dialog stamps its own lines - the level marks the
        # upload result as an important event (shown in Simplified too)
        dlg.action_logged.connect(
            lambda msg: self._append_event_log(msg, level=IMPORTANT))
        # M86 retry moment 2: opening the dialog retries the queue
        pending = [str(name) for name in
                   (sharepoint_store.load_state().get("pending") or [])
                   if str(name)]
        if pending:
            self._shopfloor_upload(pending)
        # M13: PySide 6.10.3 segfaults (SIGSEGV in sbk_o_eventFilter ->
        # PySide::getWrapperForQObject) when a Python QApplication
        # event filter is installed while a QWebEngineView is alive -
        # i.e. the embedded SharePoint sign-in window.  Suspend the
        # app-wide Python filters for the dialog lifetime; they are
        # restored when it closes.
        suspended = self._suspend_app_filters()
        try:
            dlg.exec()
        finally:
            self._restore_app_filters(suspended)
            self._reload_session_check_config()
            self._start_session_check_daemon()

    # ------------------------------------------------- event filters
    def _suspend_app_filters(self):
        """Remove the app-wide Python event filters (combo-wheel guard +
        dialog centerer) and return them so they can be restored."""
        app = QApplication.instance()
        filters = [self._wheel_guard,
                   getattr(app, "_dialog_centerer",
                           getattr(self, "_dialog_centerer", None))]
        installed = []
        for f in filters:
            if f is not None:
                app.removeEventFilter(f)
                installed.append(f)
        return installed

    def _restore_app_filters(self, filters):
        app = QApplication.instance()
        for f in filters:
            app.installEventFilter(f)

    def _open_statistics(self):
        """Report > Statistics: quality statistics dashboard (Yield /
        Avg Cycle Time / UPH / CpK / failure classification) fed from
        the live session or the append-only run history
        (work/statistics/<PROJECT>/<YYYY-MM>.jsonl), M10-FIX4 F1."""
        from .gui.statistics_dialog import StatisticsDialog
        dlg = StatisticsDialog(self.workflow_page, self)
        dlg.exec()

    # -------------------------------------------------------- permissions
    def apply_permissions(self):
        """Enable / disable menus and pages for the current account role."""
        supervisor = self.role == ROLE_SUPERVISOR
        perm = self.permissions
        can_save = supervisor or perm.get("save_yaml", False)
        self.act_save_yaml.setEnabled(can_save)
        self.act_save_yaml_as.setEnabled(can_save)
        self.act_serial_check.setEnabled(
            supervisor or perm.get("sn_format_check", False))
        self.act_permissions.setVisible(supervisor)
        self.act_report_folders.setEnabled(supervisor)
        self.act_report_folders.setToolTip(
            "" if supervisor else "Supervisor only")
        # M104: SharePoint upload is a supervisor setup task
        self.sp_upload_action.setEnabled(supervisor)
        self.sp_upload_action.setToolTip(
            "" if supervisor else "Supervisor only")
        self.workflow_page.apply_permissions(perm, supervisor)
        # Yaml Build page (the YAML config editor): operator accounts
        # can view the generated YAML but not edit / apply it (T5);
        # T10 Channel Allocation (embedded there): operators view only.
        # M14 F2: stored here, applied by _apply_page_permissions once
        # the lazy pages exist.
        self._can_yaml_build = supervisor or perm.get(
            "edit_yaml_build", False)
        self._can_equipment_config = supervisor or perm.get(
            "equipment_config", False)
        # Virtual mode (supervisor only): fault-injection menu + pages
        virtual = supervisor and self.mode == "Virtual"
        self.act_fault_inject.setEnabled(virtual)
        self.workflow_page.set_mode(self.mode)
        self.workflow_page.set_virtual_fault(self.fault_config)
        self.workflow_page.multi_console.set_virtual_mode(virtual)
        # M11 F3: Event Log level follows the role (Operator always
        # simplified); the two Settings entries stay visible but are
        # supervisor-only, so an Operator can never enable Detailed
        operator = self.role != ROLE_SUPERVISOR
        self._event_log_level = load_event_log_level(self.role)
        for act in (self.act_event_log_simplified,
                    self.act_event_log_detailed):
            act.setEnabled(not operator)
            act.setToolTip(OPERATOR_EVENT_LOG_TIP if operator else "")
        self._sync_event_log_menu()
        # Virtual mode only simulates the ICT instruments - FCT always
        # runs on real hardware: one fixed notice per login (same
        # pattern as the Manual-fixture notice)
        self._virtual_notice_pending = virtual
        if virtual:
            self._append_event_log(
                "Mode: Virtual - only ICT instrument measurements are "
                "simulated; FCT always runs on real hardware",
                level=IMPORTANT)
            if self.isVisible():
                QTimer.singleShot(0, self, qt_safe(self._show_virtual_notice))
        self._apply_fixture_mode()
        # account switch (pages already built) re-applies the page bits
        if self._secondary_built:
            self._apply_page_permissions()
        self._append_event_log(
            f"Logged in: {self.role}", level=IMPORTANT)

    def _on_equipment_fixture_changed(self, value: str) -> None:
        """Equipment owns the fixture type; apply it immediately."""
        self.fixture_type = str(value or FIXTURE_ATE)
        if self._secondary_built:
            self._apply_fixture_mode()

    def _apply_fixture_mode(self):
        """Fixture-type linkage (spec item 5): Manual mode globally
        disables every fixture hardware configuration entry, IO control
        and fixture-linked operation; a fixed friendly notice pops up
        once per login (non-blocking, manually closable)."""
        manual = self.fixture_type == FIXTURE_MANUAL
        # M38: the runner reads the fixture type from its environment
        self.workflow_page.fixture_type = self.fixture_type
        # M14 F2: remembered here, pushed into the lazy Equipment page
        # by _apply_page_permissions
        self._manual_fixture = manual
        # notice pops once the window becomes visible (showEvent); a
        # pending flag survives mode switches without leaking timers
        self._manual_notice_pending = manual
        if manual:
            self._append_event_log(
                "Fixture: Manual mode - fixture hardware / IO control "
                "disabled", level=IMPORTANT)
            if self.isVisible():
                QTimer.singleShot(0, self, qt_safe(self._show_manual_notice))

    def _show_manual_notice(self):
        """One-shot Manual-fixture notice (fixed wording, closable)."""
        QMessageBox.information(
            self, "Manual Fixture", MANUAL_FIXTURE_NOTICE)

    def _show_virtual_notice(self):
        """One-shot Virtual-mode notice (fixed wording, closable)."""
        import os
        if (os.environ.get("QT_QPA_PLATFORM") == "offscreen"
                or os.environ.get("MTKGUI_NO_MODAL_NOTICE") == "1"):
            # headless runs (smoke / CI) and the screenshot run have no
            # user to acknowledge a modal dialog - the Event-Log entry
            # carries the notice
            self._append_event_log(
                "[Virtual] only ICT instrument measurements are "
                "simulated; FCT always runs on real hardware")
            return
        from .permissions import VIRTUAL_MODE_NOTICE
        QMessageBox.information(self, "Virtual Mode", VIRTUAL_MODE_NOTICE)

    def _update_identity_status(self):
        """Status bar identity badges: Role + Mode with distinct
        background colors (File > Switch Account refreshes both)."""
        badge = ("padding: 1px 10px; border-radius: 9px;"
                 "font-weight: bold; font-size: 12px;")
        role_colors = {
            ROLE_SUPERVISOR: "background:#2f6fb3; color:#ffffff;",
            ROLE_OPERATOR: "background:#b45309; color:#ffffff;",
        }
        mode_colors = {
            "Real": "background:#1d7a3c; color:#ffffff;",
            "Virtual": "background:#7c3aed; color:#ffffff;",
        }
        self.status_role.setText(f"Role: {self.role}")
        self.status_role.setStyleSheet(
            badge + role_colors.get(self.role, ""))
        self.status_mode.setText(f"Mode: {self.mode}")
        self.status_mode.setStyleSheet(
            badge + mode_colors.get(self.mode, ""))

    def switch_account(self):
        """File ▸ Switch Account: re-login without restarting the GUI.

        M103: refused while a run is active; a dirty model is confirmed
        once; a successful Supervisor → Operator switch closes the
        project so an unpublished Draft never stays reachable under an
        Operator account (contract §8.1 item 9 / §8.3a D-b).
        """
        if self._run_active:
            QMessageBox.information(
                self, "Run Active",
                "A test run is active - stop it before switching "
                "accounts.")
            return
        previous_role = self.role
        result = LoginDialog.login(self, allow_cancel=True)
        if result is None:
            return
        role, mode, fixture = result
        self.role = role
        # Virtual mode is supervisor-only; operators fall back to Real
        self.mode = mode if role == ROLE_SUPERVISOR else "Real"
        # Fixture type is station-owned (Equipment page).  A login never
        # overrides it - keep the value loaded from the station file.
        if fixture:
            self.fixture_type = fixture
        self.permissions = load_permissions()
        self.apply_permissions()
        self._update_identity_status()
        dirty = bool(getattr(self.yaml_build_page.model, "changed", False))
        if dirty:
            answer = QMessageBox.question(
                self, "Switch Account",
                "The current configuration is not saved. Discard it?")
            if answer != QMessageBox.StandardButton.Yes:
                return
        if (previous_role == ROLE_SUPERVISOR
                and self.role == ROLE_OPERATOR):
            self._reset_to_factory(auto=True)
            self._append_event_log(
                "Account switched to Operator - current project closed",
                level=IMPORTANT)

    def _open_fault_dialog(self):
        """Settings > Virtual Fault Injection (Virtual mode + supervisor)."""
        if self.mode != "Virtual" or self.role != ROLE_SUPERVISOR:
            return
        cfg = VirtualFaultDialog.edit(self.fault_config, self)
        if cfg is None:
            return
        self.fault_config = cfg
        try:
            save_fault_config(cfg)
        except OSError as exc:
            QMessageBox.warning(self, "Virtual Fault Injection",
                                f"Failed to save configuration: {exc}")
        self.workflow_page.set_virtual_fault(cfg)
        self._append_event_log(
            "Virtual Fault Injection updated "
            f"(fail {cfg['test_fail_ratio']:.2f} %, "
            f"equipment error {cfg['equipment_error_ratio']:.2f} %)",
            level=IMPORTANT)

    def _set_event_log_level(self, level):
        """Settings > Event Log submenu (Simplified / Detailed) (M11 F3).

        Supervisor-only: the choice is persisted so the next login
        keeps it.  An Operator trigger (programmatic or a stale menu)
        only re-syncs the menu to the forced simplified state.

        Args:
            level: ``"simplified"`` or ``"detailed"``.
        """
        if self.role != ROLE_SUPERVISOR:
            self._sync_event_log_menu()
            return
        self._event_log_level = (
            level if level in (SIMPLIFIED, DETAILED) else DETAILED)
        save_event_log_level(self._event_log_level)
        self._sync_event_log_menu()
        self._append_event_log(
            f"Event log level: {self._event_log_level.capitalize()}",
            level=IMPORTANT)

    def _sync_event_log_menu(self):
        """Check the Settings action matching the active level."""
        simplified = self._event_log_level == SIMPLIFIED
        self.act_event_log_simplified.setChecked(simplified)
        self.act_event_log_detailed.setChecked(not simplified)

    def _open_permissions_dialog(self):
        """Settings > Operator Permissions (supervisor only)."""
        if self.role != ROLE_SUPERVISOR:
            return
        perm = PermissionsDialog.edit(self.permissions, self)
        if perm is None:
            return
        self.permissions = perm
        try:
            save_permissions(perm)
        except OSError as exc:
            QMessageBox.warning(self, "Permissions",
                                f"Failed to save permissions: {exc}")
        self.apply_permissions()

    def _open_serial_format_dialog(self):
        """Config dialog for the pre-test serial number format rule."""
        dlg = QDialog(self)
        dlg.setWindowTitle("Serial Number Format Check")
        form = QFormLayout(dlg)
        desc = QLabel(
            "Rule: Serial Number = <prefix> + <SN Length digits>.\n"
            "SN Length counts the digits only, excluding the prefix.\n"
            "Both fields are optional; leave both empty to skip checking.")
        desc.setWordWrap(True)
        desc.setObjectName("muted")
        form.addRow(desc)
        prefix_edit = QLineEdit(self.sn_config["prefix"])
        prefix_edit.setPlaceholderText("e.g. VS (empty = not checked)")
        length_edit = QLineEdit(self.sn_config["length"])
        length_edit.setPlaceholderText("e.g. 10 (empty = not checked)")
        form.addRow("Prefix:", prefix_edit)
        form.addRow("SN Length:", length_edit)
        buttons = QDialogButtonBox(QDialogButtonBox.StandardButton.Ok
                                   | QDialogButtonBox.StandardButton.Cancel)
        buttons.accepted.connect(dlg.accept)
        buttons.rejected.connect(dlg.reject)
        form.addRow(buttons)
        if dlg.exec() == QDialog.DialogCode.Accepted:
            self.sn_config["prefix"] = prefix_edit.text().strip()
            self.sn_config["length"] = length_edit.text().strip()

    # ------------------------------------------------------------ File menu
    def load_yaml(self):
        """File > Load Yaml: pick a project YAML file and apply it.

        The load runs as a QTimer-driven stage chain in FRONT of a
        foreground modal progress dialog (2026-10-26: the big ICT plans
        used to show only a status-bar progress; the front dialog keeps
        the window responsive and visible) - see _begin_yaml_load."""
        # M103 (contract §8.2 item 13): refuse BEFORE the file dialog -
        # the operator must not pick a file only to be told no.  Active
        # means running / paused; aborted / frozen are terminal.
        if self._run_active:
            QMessageBox.information(
                self, "Run Active",
                "A test run is active - stop it before loading "
                "another project.")
            return
        _startup_begin("load yaml: file pick", category="ui",
                       wait=True)
        try:
            path, _ = QFileDialog.getOpenFileName(
                self, "Load Yaml", "", "YAML files (*.yaml *.yml)")
        finally:
            _startup_end("load yaml: file pick")
        if not path:
            return
        if not self._confirm_frozen_evidence():
            return
        # M39: validate the file BEFORE the previous project is closed -
        # a blocking issue stops the load (the current project stays
        # usable) and the error list states which section to fix
        try:
            candidate = project_config.load_config(path)
        except Exception as exc:      # noqa: BLE001 - report, never crash
            QMessageBox.critical(self, "Load Failed", str(exc))
            return
        issues = validate_project_yaml(candidate)
        blocking = blocking_issues(issues)
        if blocking:
            self._append_event_log(
                f"Yaml load blocked: {len(blocking)} error(s) in {path}")
            QMessageBox.critical(self, "YAML Validation Failed",
                                 format_issues(issues))
            return
        for issue in issues:          # warnings only: load proceeds
            self._append_event_log(issue.as_line())
        self._begin_yaml_load(path, prompt_product_info=True)

    # ----------------------------------------------------- staged yaml load
    def _begin_yaml_load(self, path: str,
                         prompt_product_info: bool = False) -> None:
        """Non-blocking YAML load (user direction 2026-10-15):

        1. a previously loaded project is closed FIRST - two test
           projects must never blend in the tables (silent auto-close,
           the manual File > Close Yaml keeps its confirm dialog);
        2. Run Control (Run/Stop, Long Run, Interval) and the
           double-click table editing are disabled while loading;
        3. a FOREGROUND modal progress dialog tracks the stages
           (2026-10-26: front progress bar replaces the status-bar-only
           progress for big plans like 96624);
        4. every control is restored once the load completes."""
        if getattr(self, "_yaml_loading", False):
            return
        # M103 (contract §8.2 item 14 / D-a): a pathless session that
        # already carries content would otherwise blend into the loaded
        # file (apply_yaml_dict keeps missing modules' current state).
        if self._project_path is None and self._model_has_content():
            answer = QMessageBox.question(
                self, "Load Yaml",
                "The build in progress was never saved. Discard it and "
                f"load {Path(path).name}?")
            if answer != QMessageBox.StandardButton.Yes:
                return
        self._yaml_loading = True
        self._prompt_product_info_after_load = bool(prompt_product_info)
        self._yaml_config = None
        self._yaml_plan_errors = None
        _startup_begin("yaml load", category="io")
        self._yaml_load_dlg = ProgressDialog(
            self, "Loading project…", 0, 100, delay=0.3)
        self._yaml_load_dlg.show_delayed()
        self._yaml_load_queue = [
            ("Close previous project", 5,
             lambda: self._reset_to_factory(auto=True)
             if (self._project_path or self._model_has_content()) else None),
            ("Reading file", 25, lambda: self._yaml_parse(path)),
            ("Applying project", 45, lambda: self._yaml_apply(path)),
            ("Station compatibility", 70, lambda: self._yaml_station_check()),
            ("Yaml Build refresh", 95, lambda: self._yaml_finish(path)),
            ("Done", 100, lambda: self._yaml_done()),
        ]
        self._yaml_loading_ui(True)
        # M254g (ISSUE-14): the FIRST stage (Closing the previous project)
        # can block for a while - start the chain on the next event-loop
        # turn so the progress dialog / stage label paints first.
        QTimer.singleShot(0, self, qt_safe(self._yaml_load_next))

    def _yaml_load_next(self) -> None:
        """Run one load stage, then hand control back to the event
        loop before the next one (the GUI stays alive throughout).

        M250: each stage paints its progress label and shows the busy
        cursor BEFORE it starts blocking, so a stage that still needs a
        few hundred ms reads as work in progress instead of a frozen
        window."""
        if not getattr(self, "_yaml_load_queue", None):
            return
        label, weight, fn = self._yaml_load_queue.pop(0)
        self._yaml_progress(weight, label)
        QApplication.setOverrideCursor(Qt.CursorShape.WaitCursor)
        try:
            QApplication.processEvents()      # paint the stage label
            fn()
        except Exception as exc:      # noqa: BLE001 - a failed load
            # must never wedge the GUI in the loading state
            self._yaml_load_queue = []
            self._yaml_done()
            self._append_event_log(
                f"[{datetime.now():%H:%M:%S}] Yaml load FAILED: {exc}")
            QMessageBox.critical(self, "Load Failed", str(exc))
            return
        finally:
            QApplication.restoreOverrideCursor()
        if self._yaml_load_queue:
            QTimer.singleShot(0, self, qt_safe(self._yaml_load_next))

    def _yaml_progress(self, value: int, label: str) -> None:
        self.status_progress.setRange(0, 100)
        self.status_progress.setValue(value)
        self.status_progress.setFormat(f"Loading project: {label}")
        # the FOREGROUND modal dialog carries the same stage (2026-10-26)
        dlg = getattr(self, "_yaml_load_dlg", None)
        if dlg is not None:
            dlg.set_stage(value, f"Loading project: {label}")

    def _yaml_loading_ui(self, loading: bool) -> None:
        """Disable / restore Run Control + table editing during the
        staged load (the double-click handlers check the flag too)."""
        page = self.workflow_page
        page._yaml_loading = loading
        page.btn_run.setEnabled(not loading)
        page.btn_stop.setEnabled(not loading)
        page.longrun_spin.setEnabled(not loading)
        page.interval_spin.setEnabled(not loading)

    def _yaml_parse(self, path: str) -> None:
        self._yaml_config = project_config.load_config(path)

    def _yaml_apply(self, path: str) -> None:
        config = self._yaml_config
        if isinstance(config, dict) and \
                ("yaml_build" in config or "plan" in config):
            # published plan file (plan + yaml_build sections, the
            # Yaml Build page output) -> restore into the build model;
            # machine-generated plans load silently (the no-UI legacy
            # modules rails/clocks/gpios are not validated)
            self._yaml_plan_errors = self.yaml_build_page.model.\
                apply_yaml_dict(config, validate_no_ui=False)
        else:
            self._yaml_plan_errors = None
            from . import station_config
            from .functions import validate_project
            function_errors = validate_project(
                config, self._station_config or {})
            if function_errors:
                QMessageBox.critical(
                    self, "Project Functions",
                    "\n\n".join(function_errors))
                return
            project_config.apply_config(
                config, self.workflow_page, self.equipment_page,
                self.yaml_build_page.model,
                station_channels=(
                    station_config.console_channels_from_equipment(
                        project_config.equipment_to_yaml(
                            self.equipment_page.configs),
                        fallback=(station_config.station_channels(
                            self._station_config)
                            if self._station_config else None))))

    def _refresh_yaml_build(self) -> None:
        """Rebuild the Yaml Build node panels from the model (M250)."""
        wizard = getattr(self, "_yaml_wizard", None)
        if wizard is None:
            return
        QApplication.setOverrideCursor(Qt.CursorShape.WaitCursor)
        try:
            QApplication.processEvents()      # paint the busy cursor
            wizard.refresh_from_model()
        finally:
            QApplication.restoreOverrideCursor()

    def _yaml_finish(self, path: str) -> None:
        self._sync_rails_to_workflow()
        self.yaml_build_page.refresh_all()
        # M272: record the loaded path before the wizard repaints so the
        # Handle Draft button sees Draft / Release / none in the same frame.
        self._project_path = path
        wizard = getattr(self, "_yaml_wizard", None)
        if wizard is not None:
            wizard.set_project_path(path)
        # M128: the wizard reloads its own node panels from the model and
        # picks up the file's lock state (yaml_build.locks)
        if wizard is not None:
            self._refresh_yaml_build()
        # M45b: modules re-validate sequentially 01 -> 04 - passing
        # levels get their star (and unlock the next one), the first
        # failing level stops the chain
        self.yaml_build_page.apply_load_gating()
        from mtkgui import report_paths
        report_paths.set_current_project(
            report_paths.project_label_for(path))
        report_paths.set_project_report_folder(
            report_paths.dut_report_folder_from_plan(path))
        # captures belong to the project they were made in
        self.capture_buffer.bind_project(path)
        # a published plan file ("yaml_build" section) is just as
        # runnable as a legacy project yaml - register it for the Run
        # gate in BOTH branches (GUI-FIX2 F3: plan loads used to show
        # "Project File: (none)" and block Run)
        self.workflow_page.set_project_file(path)
        if self._yaml_plan_errors is not None:
            self._append_event_log(
                f"[{datetime.now():%H:%M:%S}] Plan yaml loaded: {path}")
        else:
            self._append_event_log(
                f"[{datetime.now():%H:%M:%S}] Yaml loaded: {path}")

    def _yaml_station_check(self) -> None:
        """M186 C: diff the loaded plan against the station file (FV-21).

        Only reports and stores the findings; M188 owns the Run preflight
        refusal, so M186 never blocks Run here.
        """
        if self._station_config is None:
            self._yaml_station_issues = []
            self._append_event_log(
                "Station compat: skipped (no station config)")
            return
        from . import station_config
        plan = self.yaml_build_page.model.get_station_resource()
        config = self._yaml_config or {}
        console_names = [
            str(entry.get("name") or "")
            for entry in (config.get("console") or [])
            if isinstance(entry, dict) and entry.get("name")]
        issues = station_config.check_plan(
            plan, console_names, self._station_config)
        self._yaml_station_issues = issues
        errors = sum(1 for i in issues if i.severity == "error")
        warns = sum(1 for i in issues if i.severity == "warn")
        station_names = set(
            station_config.station_channel_names(self._station_config))
        ok = sum(1 for name in console_names if name in station_names)
        self._append_event_log(
            f"Station compat: {ok} ok / {warns} warn / {errors} error")

    def _station_issue_lines(self) -> list[str]:
        """One human-readable line per stored station issue."""
        return [f"{i.code}: {i.message}"
                for i in (getattr(self, "_yaml_station_issues", []) or [])]

    def _show_station_compat_box(self) -> None:
        """One Station Compatibility box, errors only (warnings stay in
        the Event Log)."""
        issues = getattr(self, "_yaml_station_issues", []) or []
        if any(i.severity == "error" for i in issues):
            QMessageBox.warning(
                self, "Station Compatibility",
                "\n".join(self._station_issue_lines()))

    def _yaml_done(self) -> None:
        self._yaml_loading = False
        _startup_end("yaml load")
        self._yaml_loading_ui(False)
        # the plan-branch identity sync + warnings happen here, after
        # the UI is restored (a modal warning box must not sit inside
        # the stage chain)
        if self._yaml_plan_errors is not None:
            # user direction 2026-10-14: the plan's Design Input
            # identity lands in Product Information too
            project_config.sync_product_identity(
                self._yaml_config, self.workflow_page,
                self.yaml_build_page.model)
            # M254h: a loaded release must be RUNNABLE - project the
            # plan's sequences / rails onto the run page (same derivation
            # as Load current yaml, without the dialogs).
            self._project_plan_to_workflow()
            if self._yaml_plan_errors:
                # the plan branch already opens a Load Warnings box - fold
                # the station issues into it
                self._yaml_plan_errors.extend(self._station_issue_lines())
                QMessageBox.warning(self, "Load Warnings",
                                    "\n".join(self._yaml_plan_errors))
            else:
                self._show_station_compat_box()
        else:
            self._prompt_product_information()
            self._show_station_compat_box()
        self.status_progress.setRange(0, 1)
        self.status_progress.setValue(0)
        self.status_progress.setFormat("Idle")
        # close the front progress dialog on EVERY exit path
        dlg = getattr(self, "_yaml_load_dlg", None)
        if dlg is not None:
            self._yaml_load_dlg = None
            dlg.close_done()
        self._yaml_config = None
        self._yaml_plan_errors = None
        self.yaml_build_page.model.changed = False
        if getattr(self, "_goto_workflow_after_load", False):
            self._goto_workflow_after_load = False
            self.tabs.setCurrentWidget(self.workflow_page)
            self._append_event_log(
                "Released plan loaded - Test Work Flow ready: "
                f"{Path(self._project_path or '').name}")

    def _apply_plan_station_to_equipment(self) -> None:
        """M254h-fix: a release plan's station_resource owns the PSU
        setpoints the Run page drives; project them onto the Equipment
        page so a freshly opened example powers the DUT without any
        manual entry."""
        plan_station = self.yaml_build_page.model.get_station_resource()
        configs = self.equipment_page.configs
        psu = configs.get("psu")
        if not isinstance(psu, dict):
            return
        params = dict(psu.get("params") or {})
        params["Voltage set (V)"] = f"{float(plan_station.psu_voltage):.1f}"
        params["Current limit (A)"] = (
            f"{float(plan_station.psu_current_limit):.1f}")
        psu["params"] = params

    def _project_plan_to_workflow(self) -> None:
        """M254h: push a loaded plan's sequences onto the run page."""
        model = self.yaml_build_page.model
        page = self.workflow_page
        self._apply_plan_station_to_equipment()
        design = model.get_params("design_input") or {}

        def _on(name):
            return str(design.get(name, "true")).lower() not in \
                ("false", "0", "no")

        ict_on, fct_on = _on("ict_block_enabled"), _on("fct_block_enabled")
        page.set_overall_en([ict_on, fct_on])
        self._sync_rails_to_workflow()
        saved = model.get_ict_test_cases()
        if ict_on and saved:
            # M254h-fix: the release carries the authored sequence - run
            # exactly those rows (enable / wait / timeout preserved)
            from mtkgui.project_config import _ict_step_from_yaml
            steps = [_ict_step_from_yaml(case) for case in saved]
            enables = [bool(case.get("enable", True)) for case in saved]
            waits = [int(case.get("wait_ms") or 100) for case in saved]
            timeouts = [int(case.get("timeout_ms") or 5000)
                        for case in saved]
            self._fill_ict_sequence(steps, enables, waits, timeouts)
        elif ict_on and model.allocated_testable():
            try:
                rows = self._ict_rows_from_model(model, list(page.ict_steps))
            except Exception:             # noqa: BLE001 - never block a load
                rows = []
            if rows:
                self._fill_ict_sequence(rows)
        elif not ict_on:
            page.ict_steps = []
            page.ict_enables = []
            page.ict_waits = []
            page.ict_timeouts = []
            page.ict.setRowCount(0)
        if fct_on:
            fct_params = model.get_params("fct_build") or {}
            try:
                cases, errors = self.yaml_build_page._emit_fct_sequence(
                    fct_params)
            except Exception:             # noqa: BLE001
                cases, errors = [], ["fct sequence invalid"]
            page.load_fct_cases(cases if not errors else [])
        else:
            page.load_fct_cases([])

    def _run_released_plan(self, path: str) -> None:
        """Node 07 [Go to Test Workflow]: load the release, open the run page.

        The release file on disk is the single source of truth: node 07 has
        already applied the wizard's state to the model, and this reload
        proves the written YAML can be read back before the workflow page
        offers [Start].
        """
        target = str(path or "").strip()
        if not target or not Path(target).is_file():
            QMessageBox.warning(
                self, "Go to Test Workflow",
                "The release file was not written - release the plan first.")
            return
        if getattr(self, "_yaml_loading", False):
            return
        self._goto_workflow_after_load = True
        self._begin_yaml_load(target)

    def _prompt_product_information(self) -> None:
        """M44: a legacy project loaded without Product Information (no
        Design Input / parsed nets) asks the operator to fill it in
        manually; OK opens the Product Information editor and the values
        go through the unified apply save yaml."""
        model = self.yaml_build_page.model
        if not getattr(self, "_prompt_product_info_after_load", False):
            return
        self._prompt_product_info_after_load = False
        if not self._project_path or self._yaml_config is None:
            return
        params = model.get_params("design_input") or {}
        if str(params.get("part_number") or "").strip() or str(
                params.get("product_id") or "").strip():
            return
        if (model.imported or {}).get("testable_nets"):
            return
        answer = QMessageBox.question(
            self, "Product Information",
            "This YAML has no Product Information (Design Input).\n\n"
            "Fill it manually now?  The values are saved through "
            "apply save yaml.")
        if answer != QMessageBox.StandardButton.Yes:
            return
        self.yaml_build_page._open_block("design_input")
        self.apply_and_save_yaml()

    def _discard_yaml_draft(self, path: str) -> None:
        """M272: Discard Draft - delete the loaded draft YAML, forget its
        saved state and reset every page so the build restarts at node 01."""
        if self._run_active:
            QMessageBox.information(
                self, "Discard Draft",
                "A test run is active - stop it before discarding the "
                "draft.")
            return
        if not self._can_yaml_build:
            QMessageBox.information(
                self, "Permission",
                "Operator account cannot modify the YAML configuration.")
            return
        from .gui.yamlbuild.draft_actions import delete_draft_file
        model = self.yaml_build_page.model
        ok, message = delete_draft_file(
            path, str(getattr(model, "plan_kind", "") or ""))
        if not ok:
            QMessageBox.critical(
                self, "Discard Draft",
                f"Could not delete the draft file:\n{path}\n\n{message}")
            self._append_event_log(
                f"[{datetime.now():%H:%M:%S}] Draft discard failed: {message}")
            return
        from .gui.progress_dialog import busy_progress
        with busy_progress(self, "Discarding draft…", delay=0.3,
                           maximum=100) as stage:
            self._reset_to_factory(progress=stage)
        self._append_event_log(
            f"[{datetime.now():%H:%M:%S}] Draft discarded - restarted at "
            f"Node 01: {path}")

    def close_yaml(self):
        """File ▸ Close Yaml: drop the current project and reset the
        GUI to the factory no-yaml state (blank product info, default
        stop policies, EMPTY ICT/FCT tables - zero rows since the
        2026-10-15 direction - no rails / consoles, equipment
        defaults, fresh Yaml Build model).

        M103: refused while a run is active, gated by ``_can_yaml_build``
        and confirmed when the model is dirty even without a path
        (contract §8 / §8.1 items 1–2).
        """
        if self._run_active:
            QMessageBox.information(
                self, "Run Active",
                "A test run is active - stop it before closing the "
                "project.")
            return
        if not self._can_yaml_build:
            QMessageBox.information(
                self, "Permission",
                "Operator account cannot modify the YAML configuration.")
            return
        dirty = bool(getattr(self.yaml_build_page.model, "changed", False))
        if self._project_path or dirty:
            text = ("The current configuration is not saved. Discard it?"
                    if dirty else
                    "Close the current YAML and reset to the factory "
                    "state?\n\nUnsaved changes are kept on disk only if "
                    "you saved before.")
            answer = QMessageBox.question(self, "Close Yaml", text)
            if answer != QMessageBox.StandardButton.Yes:
                return
        if not self._confirm_frozen_evidence():
            return
        # M254g (ISSUE-14): a reset that stays under 300 ms shows no
        # dialog at all; a slow one reports its stage instead of looking
        # frozen.  One progress path only (mtkgui.gui.progress_dialog).
        from .gui.progress_dialog import busy_progress
        with busy_progress(self, "Closing project…", delay=0.3,
                           maximum=100) as stage:
            self._reset_to_factory(progress=stage)

    def _reset_to_factory(self, auto: bool = False, progress=None) -> None:
        """Factory reset shared by Close Yaml (confirmed) and the
        auto-close before loading a different project (silent).

        M254g (ISSUE-14): every stage is timed (``close yaml: …`` in the
        timing log) and ``progress`` is the delayed ``busy_progress``
        stage callback Close Yaml passes in - a fast reset never shows a
        dialog, a slow one reports where it is.
        """
        def _stage(value: int, label: str) -> None:
            if progress is not None:
                progress(value, label)

        page = self.workflow_page
        _stage(5, "Closing project: product info")
        _startup_begin("close yaml: product info")
        # M141: the draft store is restart-safe, so Close Yaml has to
        # forget this project's entry - otherwise the next launch
        # reloaded the project the operator just closed.
        yaml_page = getattr(self, "_yaml_build_page", None)
        draft_key = (yaml_page.model.project_key()
                     if yaml_page is not None else "")
        # product info + stop policies back to the factory defaults
        page.part_edit.setText("")
        page.core_edit.setText("")
        page.batch_edit.setText("")
        page.serial_edit.setText("")
        page.stop_if_fail_cb.setChecked(False)
        page.stop_if_short_cb.setChecked(True)
        page.auto_sn.setChecked(False)
        page._runner.set_retry(0, source="factory")
        _startup_end("close yaml: product info")
        # user direction 2026-10-14: Close Yaml also clears the last
        # RUN state - Overall Flow statuses / durations, the Overall
        # Result verdict and the per-product statistics (the screenshot
        # showed a stale "Virtual PASS" panel next to Project File:
        # (none))
        _stage(20, "Closing project: run state")
        _startup_begin("close yaml: run state")
        page.products_passed = 0
        page.products_failed = 0
        page.cycle_times = []
        page.clear_results(keep_log=True)   # keep the session log
        _startup_end("close yaml: run state")
        # overall flow EN + tables / rails / consoles -> no-yaml state
        # (no YAML -> both stages disabled, EN is read-only from YAML)
        _stage(40, "Closing project: tables")
        _startup_begin("close yaml: tables")
        page.set_overall_en([False, False])
        page.clear_tables()
        page.set_project_file(None)
        # console captures are project-scoped: close clears them
        self.capture_buffer.bind_project("")
        _startup_end("close yaml: tables")
        # equipment defaults (same shape apply_config restores into).
        # M254g: the lazy page attribute, never the property - a reset must
        # not build Equipment + Yaml Build just to reset hidden widgets
        # (they come up from the station config / a clean model anyway).
        _stage(60, "Closing project: equipment")
        _startup_begin("close yaml: equipment")
        equipment = getattr(self, "_equipment_page", None)
        if equipment is not None:
            from mtkgui.equipment_page import _mock_configs
            equipment.configs = _mock_configs()
            refresh = getattr(equipment, "refresh_from_configs", None)
            if callable(refresh):
                refresh()
        _startup_end("close yaml: equipment")
        # Yaml Build model -> fresh (apply_state of an empty state
        # clears imported nets / allocation / rail config, keeps the
        # factory parameter defaults).  When the page was never built it
        # comes up factory-fresh by itself - rebuilding widgets nobody
        # can see is exactly the Close-Yaml stall (M254g).
        _stage(75, "Closing project: Yaml Build")
        _startup_begin("close yaml: yaml build")
        if yaml_page is not None:
            yaml_page.model.apply_state({})
            if draft_key:
                from mtkgui.gui.yamlbuild.store import forget_project_state
                forget_project_state(draft_key)
            # M103: the factory state is the clean baseline (no dirty prompt)
            yaml_page.model.changed = False
            # M128: Close Yaml unlocks and empties every node of the wizard
            wizard = getattr(self, "_yaml_wizard", None)
            if wizard is not None:
                wizard.set_project_path(None)
                wizard.refresh_from_model()
            # the node reload must not leave the factory state dirty
            yaml_page.model.changed = False
        _startup_end("close yaml: yaml build")
        _stage(90, "Closing project: pages")
        _startup_begin("close yaml: pages")
        if yaml_page is not None:
            self._sync_rails_to_workflow()
            yaml_page.refresh_all()
            # the preview pane must NOT keep showing the stale document
            # (user direction: Close Yaml clears the Yaml Preview)
            yaml_page.clear_preview()
        _startup_end("close yaml: pages")
        self._project_path = None
        from mtkgui import report_paths
        report_paths.set_current_project("")
        report_paths.set_project_report_folder("")
        _stage(100, "Closing project: done")
        self._append_event_log(
            f"[{datetime.now():%H:%M:%S}] "
            + ("Previous project auto-closed (project switch)"
               if auto else
               "Yaml closed - GUI reset to the factory state"))

    def _goto_test_workflow(self):
        """Merged 'Build ICT Test Work Flow Sequence' card: switch to
        the Test Work Flow tab and focus the ICT Test Cases table
        (cursor on the first case row)."""
        _startup_mark("page switch -> Test Work Flow", category="page")
        self.tabs.setCurrentWidget(self.workflow_page)
        table = self.workflow_page.ict
        table.setFocus()
        table.setCurrentCell(0, 1)
        table.scrollToTop()

    def _goto_equipment(self):
        """M158b: node 04 "Open Equipment page" -> the Equipment tab.

        Navigation only: the station settings are edited there, never in
        the node-04 mirror pages."""
        _startup_mark("page switch -> Equipment", category="page")
        self.tabs.setCurrentWidget(self._equipment_page)

    def _goto_console(self):
        """M81/C4: switch to the Test Work Flow page and open the FCT
        Console popup (M269: no longer a bare child-widget show).
        Navigation only."""
        _startup_mark("page switch -> Console", category="page")
        self.tabs.setCurrentWidget(self.workflow_page)
        dlg = self.workflow_page.open_console_channel()
        dlg.raise_()
        dlg.activateWindow()
        target = getattr(self.workflow_page.multi_console,
                         "btn_add_serial", None)
        (target or dlg).setFocus()
        self._append_event_log(
            "Console: configure the DUT serial/SSH channel here "
            "(Add Serial / Add SSH)")

    def _fill_ict_sequence(self, steps, enables=None, waits=None,
                           timeouts=None):
        """Write the WHOLE sequence returned by the Build ICT dialog
        verbatim into the ICT result table (task: single sequence
        source).

        The dialog now owns the standard operations, the flash
        operations and the Delay steps, so NOTHING is injected here any
        more: the rows land exactly as the operator ordered them.  The
        optional enable / wait / timeout lists carry the dialog's
        per-step settings; when absent (the Load-current-yaml and demo
        build paths) the defaults apply.
        """
        page = self.workflow_page
        # the DAQ AI row and the rails capture share the same resource
        # set: sync the page rails from the Yaml Build model (Channel
        # Allocation) BEFORE the table refresh - without this a dialog
        # OK on a fresh page (empty rail set) silently DROPPED the
        # user-added DAQ AI test (root cause of the "not saved to yaml"
        # report)
        if not page.rails:
            self._sync_rails_to_workflow()
        seq = list(steps)
        n = len(seq)
        page.ict_steps = seq
        page.ict_enables = (list(enables) if enables is not None
                            else [True] * n)
        page.ict_waits = (list(waits) if waits is not None
                          else [100] * n)
        page.ict_timeouts = (list(timeouts) if timeouts is not None
                             else [5000] * n)
        page.ict.setRowCount(n)
        page._ict_edit_guard = True
        page._fill_ict(placeholder=True)
        page._ict_edit_guard = False

    def _on_ict_sequence_ready(self, result):
        """Block-04 sequence builder accepted: write the WHOLE sequence
        (test items + standard operations + flash + Delay) into the ICT
        result table verbatim, jump to the Test Work Flow page and offer
        the YAML save (apply)."""
        steps, enables, waits, timeouts = result
        self._fill_ict_sequence(steps, enables, waits, timeouts)
        self._goto_test_workflow()
        self._append_event_log(
            f"ICT test sequence applied: {len(steps)} steps",
            level=IMPORTANT)
        # apply to yaml: the same save dialog as the preview Apply
        self._on_yaml_apply_committed()

    def _on_fct_sequence_ready(self, cases):
        """P3-B5 block-07 FCT config accepted: replace the FCT Test
        Cases table with the generated sequence and offer the YAML
        save (same apply flow as the ICT sequence builder)."""
        page = self.workflow_page
        page.load_fct_cases(cases)
        self._goto_test_workflow()
        self._append_event_log(
            f"FCT test sequence applied: {len(cases)} cases",
            level=IMPORTANT)
        self._on_yaml_apply_committed()

    def _on_fct_sequence_applied(self, cases):
        """M22b: block-07 "Apply & Save yaml" inside the dialog.

        ONE path: repaint the Test Work Flow FCT table + the Yaml Build
        page from the model, then save the project yaml in place (no
        overwrite prompt - the operator asked for exactly that).  The
        dialog stays open, so its own sequence table is already current.
        """
        self.workflow_page.load_fct_cases(cases)
        self.yaml_build_page.refresh_all()
        self._append_event_log(
            f"FCT test sequence applied: {len(cases)} cases",
            level=IMPORTANT)
        if self._project_path:
            self._save_yaml_to(self._project_path)
        else:
            # never nest a save-file dialog inside the block-07 dialog:
            # with no project file yet the standard-name auto-save is
            # the dialog-free equivalent (same rule as Load current yaml)
            self._auto_save_project()

    def _refresh_sequence_views(self):
        """M22b: repaint every view that reads the FCT sequence from the
        Yaml Build model.  Called by the single save path
        (``_save_yaml_to``) so a save can never leave a stale table."""
        model = self.yaml_build_page.model
        fct_params = model.get_params("fct_build") or {}
        if model.is_enabled("fct_build") and str(
                fct_params.get("fct_steps_yaml")
                or fct_params.get("fct_test_config_yaml") or "").strip():
            cases, errors = self.yaml_build_page._emit_fct_sequence(
                fct_params)
            if not errors:
                self.workflow_page.load_fct_cases(cases)
        self.yaml_build_page.refresh_all()

    def _ict_rows_from_model(self, model, previous) -> list:
        """One ICT sequence source: the node-05 v2 generator.

        Falls back to the legacy canonical builder only when the project
        carries no node-04 rows (nothing to join limits or prompts
        against).
        """
        from mtkgui.gui.yamlbuild import power_paths
        from mtkgui.gui.yamlbuild.ict_sequence import (
            canonical_ict_sequence,
            daq_ai_rail_count,
        )
        from mtkgui.gui.yamlbuild.ict_sequence_v2 import (
            generate_sequence as generate_v2,
            to_engine_cases,
        )
        from mtkgui.project_config import _ict_step_from_yaml

        cfg = model.get_station_resource()
        if not (cfg.power_rows or cfg.clock_rows or cfg.rails.rows):
            return canonical_ict_sequence(
                model.imported.get("testable_nets") or {}, previous,
                daq_ai_rail_count(model.channel_allocation),
                allocation=model.channel_allocation)
        steps = generate_v2(
            [r.net for r in cfg.power_rows],
            [r.net for r in cfg.clock_rows],
            rails_enabled=bool(cfg.rails.rows),
            fixture_type=cfg.fixture.type,
            instruments=[k for k, on in cfg.instruments.items() if on],
            power=power_paths.ict_power(cfg))
        return [_ict_step_from_yaml(c) for c in to_engine_cases(steps, cfg)]

    def _load_current_yaml(self):
        """Load current yaml (user direction 2026-10-13): derive the
        ICT / FCT sequences from the CURRENT Yaml Build model and push
        them into the Test Work Flow page, then jump there.

        Readiness gate (blocks 01-04 / 01-05 / 05): ICT is usable when
        parsed nets are fully channel-allocated and the rails / clocks
        / gpios modules are enabled; FCT is usable when the fct_build
        module carries a configured fct_test_config.  Without either a
        warning is shown and NOTHING is executed."""
        model = self.yaml_build_page.model
        ict_ready = bool(model.allocated_testable()) and all(
            model.is_enabled(k) for k in ("rails", "clocks", "gpios"))
        fct_params = model.get_params("fct_build") or {}
        fct_ready = model.is_enabled("fct_build") and bool(
            str(fct_params.get("fct_steps_yaml")
                or fct_params.get("fct_test_config_yaml") or "").strip())
        if not ict_ready and not fct_ready:
            QMessageBox.warning(
                self, "Load current yaml",
                "No usable ICT / FCT configuration.\n\nComplete the "
                "blocks 01-04 (ICT), 01-05 or 05 (FCT) first.")
            return
        loaded = []
        page = self.workflow_page
        # M10-FIX3 F3: the derivation blocks the GUI on a big project -
        # drive a delayed foreground progress dialog and disable the
        # triggering page button for the whole run
        try:
            with busy_progress(self, "Load current yaml…") as stage:
                # the power-rails capture set feeds the DAQ AI test row
                # inserted by _fill_ict_sequence - sync it model -> page
                # BEFORE building
                stage(0, "Load current yaml: syncing rails")
                self._sync_rails_to_workflow()
                if ict_ready:
                    # user direction 2026-10-14: the regeneration only
                    # re-derives what Auto can - previously filled
                    # Expected / Min / Max cells (manual corrections)
                    # win over the fresh derivation
                    previous = list(page.ict_steps)
                    # M182: one ICT sequence source - Load current yaml
                    # builds through the same node-05 v2 generator (with
                    # its prompt rows and the clock test point), keeping
                    # the legacy builder only as the no-config fallback
                    stage(25, "Load current yaml: building ICT tests")
                    rows = self._ict_rows_from_model(model, previous)
                    self._fill_ict_sequence(rows)
                    loaded.append(f"ICT {len(rows)} tests")
                if fct_ready:
                    stage(60, "Load current yaml: building FCT cases")
                    cases, errors = self.yaml_build_page._emit_fct_sequence(
                        fct_params)
                    if errors:
                        QMessageBox.warning(
                            self, "Load current yaml",
                            "The FCT configuration is invalid:\n"
                            + "\n".join(errors[:10]))
                    else:
                        self.workflow_page.load_fct_cases(cases)
                        loaded.append(f"FCT {len(cases)} cases")
                if not fct_ready:
                    # ICT-only load (user direction 2026-10-13): clear
                    # the FCT placeholder row - with the Overall Flow FCT
                    # stage enabled a stale MessageOK step would stop the
                    # run on an operator dialog that has no place in an
                    # ICT-only project
                    self.workflow_page.load_fct_cases([])
                # user direction 2026-10-14: carry the Design Input
                # identity into the Product Information group (it
                # previously stayed empty after a Load; the serial
                # number stays manual)
                stage(80, "Load current yaml: product information")
                project_config.sync_product_identity({}, page, model)
                loaded.append("Product Info")
                self._goto_test_workflow()
                self._append_event_log(
                    f"[{datetime.now():%H:%M:%S}] Current yaml loaded - "
                    + "; ".join(loaded))
                # user direction 2026-10-14: a Load must leave the GUI
                # runnable - without a project file the Run button
                # blocks ("No YAML file is loaded"), so the fresh state
                # is saved automatically
                if not self._project_path:
                    self._auto_save_project()
                stage(100, "Load current yaml: done")
        finally:
            pass

    def _auto_save_project(self):
        """Dialog-free project save after Load current yaml: the
        derived configuration lands in the station WORK dir with the
        standard name (Part#_CoreID_Batch_rev_<plan version>_Draft.yaml)
        so the Run gate cannot hit right after a Load."""
        # v2/C3: the auto-save lands in the resolved workspace
        # (MTKGUI_TENANT_BASE override -> the station work dir)
        out_dir = Path(resolve_tenant_base())
        path = out_dir / project_config.default_filename(
            self._build_project_config())
        try:
            out_dir.mkdir(parents=True, exist_ok=True)
        except OSError as exc:
            self._append_event_log(
                f"[{datetime.now():%H:%M:%S}] Auto-save skipped: {exc}")
            return
        self._save_yaml_to(str(path))

    def _sync_rails_to_workflow(self):
        """Feed the Test Work Flow page's power-rails capture from the
        Yaml Build model (user report: 'no rails defined' - the rail
        set was empty unless a project file carried it).  Priority:
        the model's power_rails_up_sequence rail set, else DERIVED
        from the Channel Allocation power rows (every net with an
        assigned U2355A AI power-rails channel becomes a rail; the
        nominal is parsed from the net name)."""
        model = self.yaml_build_page.model
        seq = model.power_rails_up_sequence or {}
        rails = [dict(r) for r in (seq.get("rails") or [])]
        if not rails:
            rails = self._rails_from_allocation(
                model.get_channel_allocation())
        if not rails:
            return
        palette = ("#ef4444", "#22c55e", "#3b82f6", "#f59e0b",
                   "#a855f7", "#06b6d4", "#84cc16", "#f97316")
        page_rails = []
        for i, r in enumerate(rails):
            name = str(r.get("name") or "").strip()
            if not name:
                continue
            nominal = r.get("nominal_v")
            if nominal in (None, "", 0, "0"):
                from mtkgui.gui.yamlbuild.ict_sequence import \
                    expected_voltage
                nominal = expected_voltage(name) or 0.0
            page_rails.append((
                name, r.get("color") or palette[i % len(palette)],
                float(nominal or 0.0),
                float(r.get("ramp_offset_s") or 0.0)))
        if not page_rails:
            return
        self.workflow_page.set_rails(page_rails)
        if seq.get("sample_rate_hz"):
            self.workflow_page.cap_rate = int(seq["sample_rate_hz"])
        if seq.get("pre_trigger_s") is not None:
            self.workflow_page.cap_start = float(seq["pre_trigger_s"])
        if seq.get("post_trigger_s"):
            self.workflow_page.cap_end = float(seq["post_trigger_s"])
        self.workflow_page.rail_widget.t_start = \
            self.workflow_page.cap_start
        self._append_event_log(
            f"Power rails: {len(page_rails)} rails configured "
            f"from the Yaml Build model.")

    @staticmethod
    def _rails_from_allocation(alloc):
        """Derive rail dicts from the Channel Allocation power rows:
        every net with an assigned 'U2355A AI..' power-rails channel,
        ordered by channel number."""
        rows = (alloc or {}).get("power") or []
        derived = []
        for row in rows:
            channel = str(row.get("power_rails") or "")
            net = str(row.get("net") or "").strip()
            if not net or "U2355A AI" not in channel:
                continue
            digits = "".join(ch for ch in channel if ch.isdigit())
            derived.append((int(digits) if digits else 999,
                            {"name": net, "ramp_offset_s": 0.0}))
        derived.sort(key=lambda item: item[0])
        return [r for _ch, r in derived]

    def _on_yaml_apply_committed(self):
        """Unified "apply save yaml" (M44): the configuration was applied
        to the model - write it straight to the current file (no
        overwrite prompt); without a current file this becomes Save as
        new yaml.  After the save takes effect the project is reloaded so
        the GUI state equals the file state."""
        self.apply_and_save_yaml()

    def _export_excel_menu(self):
        """File ▸ Excel ▸ Export Config Workbook… (export only, M103)."""
        self.yaml_build_page._export_excel()

    #: contract §8.1 item 11 - the import close confirmation
    IMPORT_CLOSE_TEXT = (
        "This closes the current Yaml. The new project starts from an "
        "empty build; cancelling the import does not restore the "
        "previous one.")

    def _import_traditional_plan_menu(self):
        """File ▸ Excel ▸ Import Traditional ICT Test Plan… (Route B).

        One-way into a NEW build: close → factory reset → node 01 with
        Route B preselected.  Never applies the workbook to an
        existing model (contract §7).
        """
        self._start_import_build("excel")

    def _import_mtk_sheet_menu(self):
        """File ▸ Excel ▸ the Route C import entry."""
        self._start_import_build("mtk_sheet")

    def _start_import_build(self, route: str) -> None:
        """Shared Import flow: close-confirm → reset → node 01 + route."""
        if getattr(self, "_run_active", False):
            QMessageBox.warning(
                self, "Run Active",
                "A test run is active - stop it before loading another "
                "project.")
            return
        if self._project_path or self._model_has_content():
            answer = QMessageBox.question(
                self, "Import ICT Workbook", self.IMPORT_CLOSE_TEXT)
            if answer != QMessageBox.StandardButton.Yes:
                return
        if not self._confirm_frozen_evidence():
            return
        self._reset_to_factory(auto=True)
        idx = self.tabs.indexOf(self._yaml_build_host)
        if idx >= 0:
            self.tabs.setCurrentIndex(idx)
        wizard = self._yaml_wizard
        wizard.goto("design_input")
        wizard.select_route(route)
        wizard.open_step("design_input")

    def _export_mtk_sheet_menu(self):
        """File ▸ Excel ▸ Export MTK ICT Sheet (Route C)….

        Rule R14a: jump to node 07 and call its export handler - the
        writer is never re-implemented here.
        """
        if not self._project_path:
            QMessageBox.information(
                self, "Export MTK ICT Sheet",
                "Load a project YAML before exporting the MTK ICT Sheet.")
            return
        errors = list(self.yaml_build_page.model.validate_all())
        if errors:
            QMessageBox.warning(self, "Cannot export", "\n".join(errors))
            return
        self._yaml_wizard.goto("apply_save")
        panel = self._yaml_wizard._panels.get("apply_save")
        handler = getattr(panel, "export_sheet_dialog", None)
        if callable(handler):
            handler()

    def _refresh_excel_menu(self):
        """Contract §8.1 item 12: re-evaluate the gates on every open."""
        self._apply_yaml_guards()

    def _apply_yaml_guards(self) -> None:
        """The single Yaml lock: permission **and** active-run state.

        Contract §8.3: one ``editable = _can_yaml_build and not
        _run_active`` value feeds the imports and the whole Yaml Build
        editor; the two exports are read-only, so they follow the
        permission alone (plus "a YAML is loaded").  Nothing else sets
        these actions.
        """
        editable = self._can_yaml_build and not self._run_active
        # _build_secondary_ui can be triggered before _build_menus creates
        # these QActions (the Yaml Build page is built lazily on first
        # access); the later _build_menus pass re-applies the guards.
        for attr in ("act_import_excel", "act_import_ict_plan"):
            action = getattr(self, attr, None)
            if action is not None:
                action.setEnabled(editable)
        # exports are read-only: allowed under a live run (§8.3 table)
        export_excel = getattr(self, "act_export_excel", None)
        if export_excel is not None:
            export_excel.setEnabled(
                self._can_yaml_build and self._project_path is not None)
        export_plan = getattr(self, "act_export_ict_plan", None)
        if export_plan is not None:
            export_plan.setEnabled(
                self._can_yaml_build and self._project_path is not None
                and not self.yaml_build_page.model.validate_all())
        self.yaml_build_page.set_edit_allowed(editable)
        self.yaml_build_page.channel_alloc.set_edit_allowed(editable)
        wizard = getattr(self, "_yaml_wizard", None)
        if wizard is not None:
            wizard.set_run_active(self._run_active)

    def _on_run_state_changed(self, state: str) -> None:
        """M103: ``running`` / ``paused`` lock the configuration.

        ``aborted`` counts as idle; ``frozen`` counts as idle after the
        per-action confirmation (``_confirm_frozen_evidence``), so the
        terminal states never extend the lock (contract §8.3).
        """
        was_active = self._run_active
        self._run_active = state in ("running", "paused")
        self._apply_yaml_guards()
        if was_active and not self._run_active:
            self._ask_pending_reload()

    def _ask_pending_reload(self) -> None:
        """Ask once about a save performed during the run (never auto).

        An automatic reload would clear the verdict, the per-product
        counters and the rail capture the operator still has to read
        (contract §8.3 item 6).
        """
        path = self._pending_reload_path
        if not path:
            return
        self._pending_reload_path = None
        answer = QMessageBox.question(
            self, "Reload Yaml",
            "Saved during the run. Reload now? The results on screen will "
            "be cleared.")
        if answer == QMessageBox.StandardButton.Yes:
            self._reload_saved_yaml(path)
        else:
            self._append_event_log(
                f"Reload skipped - use Load Yaml… to pick up {path}")

    def _confirm_frozen_evidence(self) -> bool:
        """One confirmation before discarding a safety-frozen run."""
        if self.workflow_page._runner.state != "frozen":
            return True
        answer = QMessageBox.question(
            self, "Run Ended Abnormally",
            "The last run ended abnormally. Loading another project "
            "discards the evidence on screen - continue?")
        return answer == QMessageBox.StandardButton.Yes

    def _model_has_content(self) -> bool:
        """True when the Yaml Build model carries anything worth keeping.

        The startup skeleton (empty net lists + the ``column_widths``
        UI preference) is NOT content, otherwise every first Load would
        prompt (contract §8.2 item 14 counts real net / allocation rows).
        """
        model = self.yaml_build_page.model
        nets = model.get_parsed_nets() or {}
        if any(nets.get(key) for key in ("power_nets", "clock_nets",
                                         "gnd_nets", "other_nets")):
            return True
        alloc = model.get_channel_allocation() or {}
        if any(alloc.get(kind) for kind in ("power", "clock", "gpio")):
            return True
        return bool(getattr(model, "changed", False))

    def apply_and_save_yaml(self):
        """File ▸ Save Yaml (current file): save back to the current
        file, then reload it so the GUI state equals the file state
        (M44).  Without a current file this falls back to Save Yaml
        As… (contract §8.2 item 15)."""
        if not self._project_path:
            self.save_yaml_as()
            return
        path = self._project_path
        if self._save_yaml_to(path):
            self._after_save_reload(path)

    def _after_save_reload(self, path: str) -> None:
        """Reload after a save - deferred (never silent) during a run.

        The reload starts with ``_reset_to_factory`` → ``clear_results``,
        so doing it under a live run would wipe the run in progress
        (contract §8.3 item 6).  The pending path is asked about once
        the run leaves the active state.
        """
        if self._run_active:
            self._pending_reload_path = path
            self._append_event_log(
                f"Saved during the run - reload deferred: {path}")
            return
        self._reload_saved_yaml(path)

    def _reload_saved_yaml(self, path: str) -> None:
        """M44: close the current project, clear the GUI, then load the
        just-saved file again - the tables, model and preview are then
        rebuilt from the file (GUI == file)."""
        self._yaml_config = None
        self._reset_to_factory(auto=True)
        self._begin_yaml_load(path)

    def _build_project_config(self):
        """The full project configuration dict: the workflow/equipment
        pages PLUS the Yaml Build model state (parse result, channel
        allocation, power tree draft) so a reload restores the edited
        state instead of re-running the automatic analysis."""
        return project_config.build_config(
            self.workflow_page, self.equipment_page,
            self.yaml_build_page.model.to_dict())

    def _sync_rails_to_yaml(self):
        """The Power Rails properties were confirmed on the Test Work
        Flow page: push the capture config into the Yaml Build model so
        it shows up in the YAML preview and survives the Apply."""
        self.yaml_build_page.apply_power_rails(
            project_config.rails_up_sequence_config(self.workflow_page))

    def save_yaml_as(self):
        """File > Save as Yaml: always ask for a (new) file name.

        The suggested name follows
        ProductPartNumber_CoreID_Batch_rev1.0.yaml."""
        config = self._build_project_config()
        _startup_begin("save yaml: file pick", category="ui",
                       wait=True)
        try:
            path, _ = QFileDialog.getSaveFileName(
                self, "Save as Yaml",
                project_config.default_filename(config),
                "YAML files (*.yaml *.yml)")
        finally:
            _startup_end("save yaml: file pick")
        if not path:
            return
        if self._save_yaml_to(path):
            # M44: save-as-new takes effect -> reload the new file so the
            # GUI state equals the file state (deferred during a run)
            self._after_save_reload(path)

    def _ensure_product_information(self, config: dict) -> bool:
        """M45c: Product Information prompt on apply-save / save-as-new.

        Project identity is project-level (ICT and FCT-only projects
        alike): when the ``product:`` section carries no Part Number the
        operator is asked to fill it in manually.  OK writes the values
        into the Product Information group (and therefore the YAML);
        Cancel aborts the save (nothing is written).
        """
        product = dict(config.get("product") or {})
        if str(product.get("part_number") or "").strip():
            return True
        values = ask_product_information(self, product)
        if values is None:
            self._append_event_log(
                f"[{datetime.now():%H:%M:%S}] Yaml save cancelled: "
                "Product Information missing")
            return False
        page = self.workflow_page
        page.part_edit.setText(values["part_number"])
        page.core_edit.setText(values["core_id"])
        page.batch_edit.setText(values["batch"])
        self._append_event_log(
            f"[{datetime.now():%H:%M:%S}] Product Information set: "
            f"{values['part_number']}")
        # M60: the "No Product Info" button result is visible in the log
        if dict(values) == NO_PRODUCT_INFO:
            self._append_event_log(
                f"[{datetime.now():%H:%M:%S}] Product Information set to "
                "No Product Info placeholders (No_Name/No_ID/No_Batch)")
        return True

    def _save_yaml_to(self, path):
        """Write the project config to *path*.

        Returns True when the file was written (False: the save was
        cancelled / failed) so the apply-save flow knows whether the
        reload step is safe (M44)."""
        _startup_begin("save yaml: write", category="io")
        try:
            # M44: the file must carry exactly the panel rows - derive the
            # sequence views from the model BEFORE the config is built
            self._refresh_sequence_views()
            # user direction 2026-10-14: each stage may legally be empty,
            # but a YAML with NO test items at all (ICT and FCT both
            # empty) is warned about at save time (working files may still
            # be checkpointed on purpose)
            ict_n, fct_n = self.workflow_page.test_item_counts()
            if not ict_n and not fct_n:
                answer = QMessageBox.question(
                    self, "No Test Items",
                    "The YAML contains no usable test items (ICT and FCT "
                    "are both empty).\n\nSave anyway?")
                if answer != QMessageBox.StandardButton.Yes:
                    self._append_event_log(
                        f"[{datetime.now():%H:%M:%S}] Yaml save "
                        "cancelled: no test items")
                    return False
            config = self._build_project_config()
            # M45b: the M39 validation runs on EVERY write path (apply
            # save yaml + save as new yaml) - a blocking rule stops the
            # save with the fix-hint dialog and nothing is written
            # M83/C7: the console panel knows which channels are really
            # connected - the SFTP rule warns when the SSH one is not.
            mc = getattr(self.workflow_page, "multi_console", None)
            connected = None
            if mc is not None and hasattr(mc, "channel_connected"):
                channels = getattr(mc, "channels", None) or {}
                connected = {key for key in channels
                             if mc.channel_connected(key)}
            all_issues = validate_project_yaml(config,
                                               connected_keys=connected)
            for issue in all_issues:
                if issue.severity != "error":
                    self._append_event_log(issue.as_line())
            issues = blocking_issues(all_issues)
            if issues:
                QMessageBox.warning(self, "Yaml validation failed",
                                    format_issues(issues))
                self._append_event_log(
                    f"[{datetime.now():%H:%M:%S}] Yaml save blocked: "
                    + "; ".join(issue.as_line() for issue in issues))
                return False
            # M45c: module + M39 validation passed - a project without
            # Product Information is prompted BEFORE the file is written
            # (OK fills product: and the save proceeds; Cancel aborts)
            if not self._ensure_product_information(config):
                return False
            config = self._build_project_config()
            try:
                project_config.save_config(config, path)
            except OSError as exc:
                QMessageBox.critical(self, "Save Failed", str(exc))
                return False
            self._project_path = path
            wizard = getattr(self, "_yaml_wizard", None)
            if wizard is not None:
                wizard.set_project_path(path)
            self.workflow_page.set_project_file(path)
            self.capture_buffer.bind_project(path)
            # M103: the file now equals the model - the dirty flag clears
            self.yaml_build_page.model.changed = False
            self._append_event_log(
                f"[{datetime.now():%H:%M:%S}] Yaml saved: {path}")
            # M22b: the ONE save path also repaints every view that reads
            # the sequence - no caller can bypass the refresh
            self._refresh_sequence_views()
            return True
        finally:
            _startup_end("save yaml: write")

    # ------------------------------------------------------------ theme
    def apply_gui_theme(self, name):
        """Apply one of the selectable GUI colour themes to the whole
        application (all windows and dialogs) and remember the choice.

        Re-setting an IDENTICAL app stylesheet is skipped: Qt re-polishes
        every widget of every live window on each setStyleSheet call,
        which is pathological with many windows alive (the test suite
        spawns dozens of MainWindow instances - each redundant re-apply
        cost seconds of 100 % CPU, appearing as a hung run)."""
        if name not in GUI_THEMES:
            return
        if MainWindow._applied_theme != name:
            apply_theme(QApplication.instance(), name)
            MainWindow._applied_theme = name
        app_paths.set_setting("theme", name)
        # theme fonts restyle every metric: re-prove the vertical
        # floor once the new stylesheet is polished
        QTimer.singleShot(0, self, qt_safe(self._lock_vertical_minimums))

    def choose_background(self):
        color = QColorDialog.getColor(
            QColor(self.bg_color), self, "Console background color")
        if color.isValid():
            self.apply_background(color)

    def apply_background(self, color):
        if isinstance(color, QColor):
            color = color.name()
        self.bg_color = color
        self.theme = THEMES[theme_for(color)]
        self.workflow_page.multi_console.set_background(color)

    # -------------------------------------------------------- Event Log
    def _start_event_log(self):
        """Open the per-session auto-save log file under the station
        event-log folder (<station root>/logs/event, v2/C3).

        One file covers a whole GUI run, from startup to exit; every log
        line is appended (and flushed) immediately so a crash still leaves
        the record on disk.  The file is deliberately outside the work
        dir, so a package upgrade never touches it."""
        try:
            from mtkgui import report_paths
            path = report_paths.event_log_path()
            path.parent.mkdir(parents=True, exist_ok=True)
            stamp = datetime.now().strftime("%Y%m%d_%H%M%S")
            self._event_log_path = path
            self._event_log_file = open(path, "a", encoding="utf-8")
            self._event_log_file.write(
                f"=== mtk-gui session started {stamp} ===\n")
            self._event_log_file.flush()
        except OSError:
            # logging must never block the GUI from starting
            self._event_log_path = None
            self._event_log_file = None

    def _append_event_log(self, text, level="INFO"):
        """Show a line in the Event Log and mirror it into the session
        auto-save file.

        M11: exactly ONE ``YYYY-MM-DD HH:MM:SS`` stamp per line (an
        embedded LEADING stamp from the caller / producer signal is
        stripped first), and the entry carries a level.  The UI honours
        the Simplified / Detailed filter; the auto-save file ALWAYS
        records every line (full audit), regardless of the UI level.
        PASS / FAIL / Error verdicts are highlighted in their own color.

        Args:
            text: The message; a leading ``[YYYY-MM-DD HH:MM:SS]`` or
                  ``[HH:MM:SS]`` prefix and a leading ``[LEVEL]`` tag
                  are tolerated.
            level: Producer level (DEBUG / INFO / WARNING / ERROR) or
                   the display classes TEST / IMPORTANT.
        """
        from html import escape
        entry = strip_leading_stamp(text)
        entry_level = resolve_level(entry, level)
        stamp = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
        plain = f"{stamp} {entry}"
        if should_display(entry_level,
                          self._event_log_level == DETAILED):
            colored = _colorize_verdicts(escape(entry))
            self.event_log.appendHtml(
                f'<span style="color:#9ca3af;">{stamp}</span> {colored}')
        if self._event_log_file is not None:
            try:
                self._event_log_file.write(plain + "\n")
                self._event_log_file.flush()
            except OSError:
                pass

    def _clear_event_log(self):
        """Clear the visible log. The session file keeps the full run and
        gets a separator so the audit trail stays complete."""
        self.event_log.clear()
        if self._event_log_file is not None:
            try:
                self._event_log_file.write(
                    "----- event log cleared on screen "
                    f"{datetime.now():%Y-%m-%d %H:%M:%S} -----\n")
                self._event_log_file.flush()
            except OSError:
                pass

    # ------------------------------------------------ instrument lights
    @staticmethod
    def _fmt_elapsed(delta) -> str:
        """Seconds -> MM:SS (H:MM:SS past one hour)."""
        total = max(0, int(delta.total_seconds()))
        h, rem = divmod(total, 3600)
        m, s = divmod(rem, 60)
        return f"{h}:{m:02d}:{s:02d}" if h else f"{m:02d}:{s:02d}"

    def _update_run_progress(self, current, total):
        """Update the status-bar progress bar during a test run.

        A running test cancels any pending finish-reset (a new job may
        start within the reset grace window).  2026-10-17: the bar also
        carries the ELAPSED run time, and the Event Log records the
        run process (started / finished lines)."""
        self._progress_reset_pending = False
        self._progress_args = (current, total)
        if total > 1:
            self._last_progress = (current, total)  # restore point after
        if total <= 0:                              # a busy phase
            self.status_progress.setRange(0, 1)
            self.status_progress.setValue(0)
            self.status_progress.setFormat("Idle")
        else:
            if self._run_started_at is None:
                # first progress of this run: start the elapsed clock
                # and note the process in the Event Log
                self._run_started_at = datetime.now()
                self._run_clock.start()
                self._append_event_log(
                    f"[{datetime.now():%H:%M:%S}] Test run started "
                    f"({total} steps)")
            elapsed = self._fmt_elapsed(
                datetime.now() - self._run_started_at)
            self.status_progress.setRange(0, total)
            self.status_progress.setValue(current)
            self.status_progress.setFormat(
                f"{current}/{total} ({current * 100 // total}%)"
                f" · {elapsed}")

    def _tick_run_clock(self):
        """1 s heartbeat: refresh the elapsed time in the progress bar
        (keeps the same current/total values)."""
        if self._run_started_at is None or self._progress_reset_pending:
            return
        current, total = self._progress_args
        if total <= 0:
            return
        elapsed = self._fmt_elapsed(datetime.now() - self._run_started_at)
        self.status_progress.setFormat(
            f"{current}/{total} ({current * 100 // total}%) · {elapsed}")

    def _finish_run_progress(self):
        """Task complete: fill the bar full, then auto-reset to the
        gray empty Idle state (grace window so the 100% is visible)."""
        started = getattr(self, "_run_started_at", None)
        if started is not None:
            elapsed = self._fmt_elapsed(datetime.now() - started)
            self.status_progress.setFormat(f"Complete (100%) · {elapsed}")
            # the Event Log carries the run process: started -> finished
            self._append_event_log(
                f"[{datetime.now():%H:%M:%S}] Test run finished · "
                f"elapsed {elapsed}")
        else:
            self.status_progress.setFormat("Complete (100%)")
        self.status_progress.setRange(0, 100)
        self.status_progress.setValue(100)
        clock = getattr(self, "_run_clock", None)
        if clock is not None:
            clock.stop()
        self._run_started_at = None
        self._progress_reset_pending = True
        QTimer.singleShot(800, self, qt_safe(self._reset_run_progress))

    def _reset_run_progress(self):
        """Auto-reset the progress bar to gray empty Idle (honours the
        pending flag so a newly started run is never clobbered)."""
        if not self._progress_reset_pending:
            return
        self._progress_reset_pending = False
        self.status_progress.setRange(0, 1)
        self.status_progress.setValue(0)
        self.status_progress.setFormat("Idle")

    # --------------------------------------- long-task progress (T6)
    def _on_task_progress(self, percent, label):
        """Global status-bar progress for page long tasks (Excel
        import, YAML publish, design parse, ...): percent 0 starts the
        task, stages update it, 100 fills it and auto-resets.  GUI
        rendering only - the task kernels are untouched."""
        if percent <= 0:
            # a new task cancels any pending reset and shows its label
            self._progress_reset_pending = False
            self.status_progress.setRange(0, 100)
            self.status_progress.setValue(0)
            self.status_progress.setFormat(label or "Working...")
        elif percent >= 100:
            self._finish_run_progress()
        else:
            self._progress_reset_pending = False
            self.status_progress.setRange(0, 100)
            self.status_progress.setValue(percent)
            self.status_progress.setFormat(f"{label} ({percent}%)")

    def _on_run_phase(self, text):
        """Reflect background run phases on the progress bar: a busy
        (indeterminate) pulse while e.g. console channels connect, the
        numeric position once the sequence steps again."""
        if text == "Connecting console...":
            self.status_progress.setRange(0, 0)   # busy pulse
            self.status_progress.setFormat("Connecting console...")
        elif text:
            cur, total = self._last_progress
            if total > 1:
                self.status_progress.setRange(0, total)
                self.status_progress.setValue(cur)
                self.status_progress.setFormat(
                    f"{cur}/{total} ({cur * 100 // total}%)")
        else:
            self._update_run_progress(0, 0)

    def _connect_virtual_instruments(self):
        """Virtual mode: the simulated instruments are READY; the operator
        connects on the Equipment page and the per-row LEDs follow that
        state (no force-green)."""
        self._append_event_log(
            "Virtual mode: simulated instruments ready - connect on "
            "the Equipment page; the row LEDs follow that state.",
            level=IMPORTANT)

    def _on_instrument_error(self, abbr):
        """Virtual equipment fault: report it in the Event Log only (the
        per-instrument LEDs now live on the Equipment page)."""
        self._append_event_log(
            f"Instrument {abbr}: equipment fault "
            f"(virtual fault injection, auto-recover).")

    def _toggle_event_log(self):
        """Collapse / expand the Event Log pane (user direction
        2026-10-13): collapsed shows only the pane title bar, the
        freed height goes to the tabbed workspace."""
        self._log_collapsed = not getattr(self, "_log_collapsed", False)
        self.event_log.setVisible(not self._log_collapsed)
        if self._log_collapsed:
            self._log_toggle.setArrowType(Qt.ArrowType.UpArrow)
            self._log_toggle.setToolTip("Expand Event Log")
            # the pane floor drops to the title bar height, the freed
            # space flows into the tabbed workspace
            self._log_group.setMinimumHeight(0)
            slim = max(34, self._log_group.minimumSizeHint().height())
            sizes = self.splitter.sizes()
            if len(sizes) == 3:
                freed = sizes[2] - slim
                self.splitter.setSizes(
                    [sizes[0], sizes[1] + max(0, freed), slim])
        else:
            self._log_toggle.setArrowType(Qt.ArrowType.DownArrow)
            self._log_toggle.setToolTip("Collapse Event Log")
            self._log_group.setMinimumHeight(
                max(self._log_group.minimumSizeHint().height(),
                    self._log_expanded_h))
            sizes = self.splitter.sizes()
            if len(sizes) == 3:
                self.splitter.setSizes(
                    [sizes[0], max(300, sizes[1] - self._log_expanded_h),
                     self._log_expanded_h + 40])

    def _event_log_menu(self, pos):
        """Right-click menu: Copy / Clear / Save as."""
        menu = QMenu(self)
        act_copy = menu.addAction("Copy")
        act_clear = menu.addAction("Clear")
        menu.addSeparator()
        act_save = menu.addAction("Save as…")
        chosen = menu.exec(self.event_log.viewport().mapToGlobal(pos))
        if chosen is act_copy:
            self._copy_event_log()
        elif chosen is act_clear:
            self._clear_event_log()
        elif chosen is act_save:
            self._save_event_log_as()

    def _copy_event_log(self):
        """Copy selected text; with no selection copy the whole log."""
        cursor = self.event_log.textCursor()
        if cursor.hasSelection():
            QApplication.clipboard().setText(cursor.selectedText())
        else:
            QApplication.clipboard().setText(
                self.event_log.toPlainText())

    def _save_event_log_as(self):
        """Save all currently visible log content to a user-chosen file."""
        default = f"event_{datetime.now():%Y%m%d_%H%M%S}.log"
        path, _ = QFileDialog.getSaveFileName(
            self, "Save Event Log", default,
            "Log files (*.log);;Text files (*.txt);;All files (*)")
        if not path:
            return
        try:
            Path(path).write_text(
                self.event_log.toPlainText(), encoding="utf-8")
        except OSError as exc:
            QMessageBox.critical(self, "Save Failed", str(exc))
            return
        self._append_event_log(
            f"[{datetime.now():%H:%M:%S}] Event log saved: {path}")

    # ------------------------------------------------------------ close
    def closeEvent(self, event):
        # M103: Exit is refused while the rack is still driving the DUT
        if self._run_active:
            QMessageBox.information(
                self, "Run Active",
                "Stop the run before exiting or restarting - the "
                "fixture is still driving the DUT.")
            event.ignore()
            return
        # M103 (contract §8 item 3): one unsaved-changes confirmation.
        # Only a visible window prompts - a programmatic teardown /
        # test close with no UI on screen must not block on a modal.
        if self.isVisible() and getattr(
                self.yaml_build_page.model, "changed", False):
            answer = QMessageBox.question(
                self, "Restart GUI" if self._restart_requested else "Exit",
                "The current configuration is not saved. Discard it and "
                + ("restart?" if self._restart_requested else "exit?"))
            if answer != QMessageBox.StandardButton.Yes:
                event.ignore()
                return
        # disconnect every serial / SSH console channel BEFORE child-dialog
        # cleanup: the M267 Console popup hosts multi_console, so deleting
        # the dialog first would invalidate its port combos.
        self.workflow_page.multi_console.close_all_channels()
        # M0 ordered cleanup: tear down child-dialog bindings and
        # instances, flush the Qt event queue (mitigates the harmless
        # macOS IMKCFRunLoopWakeUpReliable mach-port noise on exit)
        self._cleanup_child_dialogs()
        # M81: no report renderer child may outlive the window
        self._render_client.shutdown()
        # Equipment auto-detect owns a QThread; cancel and join it before
        # the page tree is destroyed.
        self.equipment_page.shutdown_background_workers()
        # Session Check worker must not outlive the window.
        self._stop_session_check_daemon()
        # M86-F1: no upload may outlive the window - a running QThread
        # destroyed with its parent can abort the process on exit
        for worker in list(self._shopfloor_workers):
            if worker.isRunning():
                if not worker.wait(3000):
                    worker.terminate()
                    worker.wait(1000)
            self._shopfloor_workers.discard(worker)
        # M83/C14: release the Run-owned instrument rack
        self.workflow_page._release_rack()
        # --- original close workflow (preserved verbatim) -----------
        # remember the user's window geometry for the next start
        self._remember_geometry()
        # M125b: File > Restart GUI - start the replacement as soon as
        # the shutdown work is done, so the desktop never sits with no
        # window; this process then exits normally (never killed)
        if self._restart_requested:
            self._restart_requested = False
            self._spawn_new_instance()
        if self._event_log_file is not None:
            try:
                self._event_log_file.write(
                    f"=== session ended "
                    f"{datetime.now():%Y-%m-%d %H:%M:%S} ===\n")
                self._event_log_file.close()
            except OSError:
                pass
            self._event_log_file = None
        # M51 §4: append the session summary (TOP-N slowest + captured
        # exceptions).  Crash-safe and once-only; a session that started
        # with logging OFF emits nothing.
        _perf_timing_summary()
        # accept the close
        event.accept()

    def _cleanup_child_dialogs(self):
        """Ordered resource cleanup before the window goes away.

        Step 1: explicitly destroy all child dialog instances; Step 2:
        flush the pending Qt event queue so no queued callback
        outlives the window.
        """
        # step 1 - destroy every child dialog instance explicitly
        for dialog in self.findChildren(QDialog):
            dialog.deleteLater()
        # step 2 - flush ONLY the deferred deletes.  A full
        # QApplication.processEvents() pump here activates pending
        # timers whose context-less callbacks touch widgets destroyed
        # in this same flush -> SIGSEGV on close (5/5 identical macOS
        # crash stacks: Sbk_QCoreApplicationFunc_processEvents ->
        # QTimerInfoList::activateTimers -> EXC_BAD_ACCESS @ NULL).
        # sendPostedEvents(DeferredDelete) drains the deleteLater
        # queue without running timers / input / queued signals.
        QApplication.sendPostedEvents(None, QEvent.DeferredDelete)
