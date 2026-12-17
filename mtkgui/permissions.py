# -*- coding: utf-8 -*-
"""Account roles and operator permissions.

Two accounts share one GUI:

* **Supervisor** - full access: every menu, every editor, YAML saving.
* **Operator**   - runs tests and may connect / disconnect instruments,
  but every other right is granted per key by the supervisor
  (Settings > Operator Permissions, persisted in the WRITABLE
  ``<config>/permissions.json`` - see :mod:`mtkgui.app_paths`).

HARD RULE (v2/C3): a package upgrade replaces the whole ``config/``
directory, so EVERY local setting is invalidated and returns to the
factory defaults.  There is no migration code and no "keep my settings"
path - do not add one.

The supervisor password lives only in this source file (SUPERVISOR_PASSWORD
below); it never appears in the UI, the manual or any other document.
"""

import json
from pathlib import Path

from shiboken6 import Shiboken

from PySide6.QtCore import QRectF, Qt
from PySide6.QtGui import QColor, QFont, QPainter, QPen, QShowEvent
from PySide6.QtWidgets import (
    QAbstractButton,
    QApplication,
    QCheckBox,
    QComboBox,
    QDialog,
    QDialogButtonBox,
    QFormLayout,
    QFrame,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QMessageBox,
    QVBoxLayout,
)

from mtkgui.gui import identity
from .version_info import get_version_info
from mtkgui.gui.dialog_sizing import enable_dialog_controls, fit_dialog
from .style import GUI_THEMES, saved_theme

ROLE_SUPERVISOR = "Supervisor"
ROLE_OPERATOR = "Operator"
ROLES = (ROLE_SUPERVISOR, ROLE_OPERATOR)

MODE_REAL = "Real"
MODE_VIRTUAL = "Virtual"

FIXTURE_ATE = "ATE"
FIXTURE_MANUAL = "Manual"
FIXTURE_TYPES = (FIXTURE_ATE, FIXTURE_MANUAL)

# Login window bottom info bar (item 12): station identity + live
# user info + the official copyright line.  Core standard 5.3: the
# Station ID / User are the GLOBAL identity variables (host name +
# OS login, system-derived, never manually editable) - the same
# source the Event-Log entries carry.
COPYRIGHT_TEXT = "\u00a92026 NXP. All Rights Reserved."

# Fixed wording of the Manual-fixture notice (spec item 5): shown once
# after a Manual login and whenever a blocked fixture / IO entry is used.
MANUAL_FIXTURE_NOTICE = (
    "Manual Fixture mode: no automatic IO control. "
    "Perform all fixture actions and hardware operations manually.")

# Fixed wording of the Virtual-mode notice: Virtual mode only simulates
# the ICT instrument measurements; FCT always runs against real
# hardware (real DUT + Host PC Wi-Fi/Bluetooth + Wi-Fi router).
VIRTUAL_MODE_NOTICE = (
    "Virtual mode: only the ICT instrument measurements are simulated "
    "(results show Virtual PASS / Virtual FAIL in yellow-green / "
    "orange-red). FCT always runs against real hardware "
    "(real DUT + Host PC Wi-Fi/Bluetooth + Wi-Fi router) "
    "and shows PASS / FAIL")

# Default supervisor password (source-only by design; do not document it).
SUPERVISOR_PASSWORD = "nxp"

# permission key -> UI label shown in the supervisor dialog.  Defaults are
# what a fresh operator account gets; "connect / disconnect instruments"
# is always allowed and therefore intentionally not a key here.
PERMISSION_LABELS = {
    "save_yaml": "Save YAML (Apply and Save / Save as)",
    "edit_yaml_build": "Edit Yaml Build page (YAML config editor)",
    "edit_ict": "Edit ICT test cases (double-click rows)",
    "edit_fct": "Edit FCT test cases (double-click rows)",
    "edit_run_control": "Edit Long Run / Interval",
    "toggle_stages": "Enable / disable ICT / FCT stages (Overall Flow EN)",
    "edit_serial_params": "Configure serial / SSH channel parameters",
    "manage_channels": "Add / Remove console channels",
    "equipment_config": "Open Equipment page configuration windows",
    "sn_format_check": "Serial Number Format Check (Settings)",
    "run_policy_stop_failure": "Run Policy: Stop if failure",
    "run_policy_stop_short": "Run Policy: Stop if any R-GND short",
    "run_policy_auto_sn":
        "Run Policy: Auto-SN (virtual serial, +1 per run)",
}
DEFAULT_PERMISSIONS = {key: False for key in PERMISSION_LABELS}


def candidate_paths():
    """The writable permissions file (seeded from the factory copy).

    One location only: ``<config>/permissions.json`` (see
    :mod:`mtkgui.app_paths`).  The package's ``_internal/config`` copy is
    the factory default and is never written."""
    from .app_paths import ensure_config

    yield ensure_config() / "permissions.json"


def load_permissions():
    """Return the stored operator permission dict (defaults if missing)."""
    for path in candidate_paths():
        try:
            data = json.loads(path.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            continue
        if isinstance(data, dict):
            perm = dict(DEFAULT_PERMISSIONS)
            for key in perm:
                if key in data:
                    perm[key] = bool(data[key])
            return perm
    return dict(DEFAULT_PERMISSIONS)


def save_permissions(perm):
    """Persist the operator permission dict to the WRITABLE config dir.

    Never the package's ``_internal/config`` copy (factory defaults)."""
    payload = {key: bool(perm.get(key, False)) for key in PERMISSION_LABELS}
    path = next(candidate_paths())
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(payload, indent=2) + "\n", encoding="utf-8")
    return path


class SlideSwitch(QAbstractButton):
    """Generic left/right slide toggle (one control, two options).

    Left = unchecked option (default docking), right = checked
    option.  Single selection is inherent: a checkable button is
    either on one side or the other, never both / neither.

    Args:
        left_label:  Text of the left (unchecked) half.
        right_label: Text of the right (checked) half.
        off_color:   Track color while the left half is active.
        on_color:    Track color while the right half is active.
    """

    def __init__(self, left_label: str, right_label: str,
                 off_color: str, on_color: str, parent=None):
        super().__init__(parent)
        self._left_label = left_label
        self._right_label = right_label
        self._off_color = QColor(off_color)
        self._on_color = QColor(on_color)
        self.setCheckable(True)
        self.setChecked(False)          # left docking by default
        self.setFixedSize(132, 28)
        self.setCursor(Qt.CursorShape.PointingHandCursor)

    # ------------------------------------------------------------------ paint
    def paintEvent(self, event):
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        enabled = self.isEnabled()
        on = self.isChecked()
        bg = (self._on_color if (on and enabled)
              else self._off_color if enabled else QColor("#d1d5db"))
        track = QRectF(0.5, 0.5, self.width() - 1, self.height() - 1)
        p.setPen(QPen(QColor("#9ca3af"), 1))
        p.setBrush(bg)
        p.drawRoundedRect(track, 14, 14)
        # half labels
        p.setPen(QColor("#ffffff") if enabled else QColor("#6b7280"))
        f = QFont(self.font())
        f.setBold(True)
        f.setPointSize(9)
        p.setFont(f)
        # half labels (item 12 fix: keep clear of the sliding knob -
        # the left / right text rects start past the knob travel so
        # no character is ever covered, e.g. "Real" / "ATE")
        p.drawText(QRectF(22, 0, self.width() / 2 - 22, self.height()),
                   Qt.AlignmentFlag.AlignCenter, self._left_label)
        p.drawText(QRectF(self.width() / 2, 0, self.width() / 2 - 22,
                          self.height()),
                   Qt.AlignmentFlag.AlignCenter, self._right_label)
        # sliding knob
        knob_r = self.height() - 8
        x = (self.width() - knob_r - 4) if on else 4
        p.setPen(QPen(QColor("rgba(0,0,0,0.25)"), 1))
        p.setBrush(QColor("#ffffff" if enabled else "#f3f4f6"))
        p.drawEllipse(QRectF(x, 4, knob_r, knob_r))
        p.end()


class ModeSwitch(SlideSwitch):
    """Run-mode slide switch (spec item 2).

    Left = Real (physical hardware, default), right = Virtual
    (simulated, supervisor-only).  Disabled (grayed) until unlocked
    by the login permission logic."""

    def __init__(self, parent=None):
        super().__init__(MODE_REAL, MODE_VIRTUAL,
                         "#1d7a3c", "#7c3aed", parent)


class FixtureSwitch(SlideSwitch):
    """Fixture-type slide switch (M0 sub-task, spec item 4).

    Left = ATE (production fixture auto test, default baseline),
    right = Manual (bench manual debug).  Same look & interaction as
    :class:`ModeSwitch`; single selection, mutually exclusive.  The
    choice is per-login only and is NOT persisted (a restart returns
    to the ATE baseline)."""

    def __init__(self, parent=None):
        super().__init__(FIXTURE_ATE, FIXTURE_MANUAL,
                         "#2563eb", "#b45309", parent)

    # ------------------------------------------------------------- compat
    def fixture_type(self) -> str:
        """Currently selected fixture type (ATE or Manual)."""
        return FIXTURE_MANUAL if self.isChecked() else FIXTURE_ATE

    def set_fixture_type(self, fixture: str) -> None:
        """Programmatic selection (used by tests and state restore)."""
        self.setChecked(fixture == FIXTURE_MANUAL)


# the former two-button selector is now the slide switch itself
FixtureSelector = FixtureSwitch


class LoginDialog(QDialog):
    """Startup / switch-account dialog (spec items 1-4).

    Fixed vertical order: Account -> Password -> Mode switch -> Login
    button.

    The Mode switch starts disabled (grayed, forced Real) and unlocks
    ONLY after a successful supervisor login validation (Supervisor
    account + correct password typed); ordinary accounts stay locked
    on Real mode forever.

    The fixture type is NOT a login choice: it is owned by the Equipment
    page / station file.  :attr:`fixture_type` is therefore ``None`` -
    the caller keeps the station value unchanged."""

    def __init__(self, parent=None, allow_cancel=True):
        super().__init__(parent)
        self.setWindowTitle("MTK GUI - Login")
        self.role = None
        self.mode = MODE_REAL
        self.fixture_type = None
        # item 12: full adaptive layout - no fixed max size; Qt layout
        # rules drive width / height (Windows / macOS high-DPI safe:
        # logical px minimums, widgets grow with the window)
        self.setMinimumSize(480, 540)
        fit_dialog(self, 480, 540)
        self.setSizeGripEnabled(True)

        outer = QVBoxLayout(self)
        outer.setContentsMargins(40, 26, 40, 10)
        outer.setSpacing(8)

        # brand logo (item 12): official mark, adaptive scaling, no
        # distortion / occlusion (aspect ratio locked by the SVG)
        outer.addWidget(self._build_logo(), alignment=Qt.AlignmentFlag
                        .AlignHCenter)

        # welcome header: greeting + version, centered, steady colors.
        # item 12: larger, bolder title + version bound to the ONE
        # global GUI version (status bar source - no duplicate defs)
        welcome = QLabel("Welcome to MTK All-in-One GUI")
        welcome.setObjectName("login_title")
        welcome.setAlignment(Qt.AlignmentFlag.AlignCenter)
        outer.addWidget(welcome)
        version = QLabel(f"Version {get_version_info().display(include_dirty=False)}")
        version.setObjectName("login_version")
        version.setAlignment(Qt.AlignmentFlag.AlignCenter)
        outer.addWidget(version)
        outer.addSpacing(16)

        # form card: the inputs sit on a soft rounded panel, capped at
        # a comfortable width and centered (no edge-to-edge stretch)
        card = QFrame()
        card.setObjectName("login_card")
        card.setMaximumWidth(380)
        form = QFormLayout(card)
        form.setContentsMargins(20, 18, 20, 18)
        form.setHorizontalSpacing(12)
        form.setVerticalSpacing(14)
        form.setLabelAlignment(Qt.AlignmentFlag.AlignRight
                               | Qt.AlignmentFlag.AlignVCenter)

        # 1 ------------------------------------------------------- account
        self.role_combo = QComboBox()
        self.role_combo.addItems(ROLES)
        self.role_combo.setFixedHeight(36)   # uniform control height
        form.addRow("Account:", self.role_combo)

        # 2 ------------------------------------------------------ password
        self.password_edit = QLineEdit()
        self.password_edit.setEchoMode(QLineEdit.EchoMode.Password)
        self.password_edit.setPlaceholderText("Password")
        self.password_edit.setFixedHeight(36)
        form.addRow("Password:", self.password_edit)

        # 3 ---------------------------------------------------- mode switch
        # Left = Real (default), right = Virtual.  Disabled + grayed
        # until the supervisor password validates (spec items 2-3).
        self.mode_switch = ModeSwitch()
        self.mode_switch.setEnabled(False)
        form.addRow("Mode:", self.mode_switch)

        # 4 ------------------------------------------------- fixture choice
        # moved to Equipment > Fixture (station-owned); the login window
        # no longer offers a fixture type.

        # center the capped-width card in the dialog
        card_row = QHBoxLayout()
        card_row.addStretch(1)
        card_row.addWidget(card)
        card_row.addStretch(1)
        outer.addLayout(card_row)

        # descriptive text (item 12): directly under the form card,
        # centered - content clusters at the top, no mid-window hole
        outer.addSpacing(10)
        hint = QLabel("Operator: no password needed.\n"
                      "Supervisor: enter the account password.\n"
                      "Mode switch unlocks for supervisor only.")
        hint.setObjectName("login_hint")
        hint.setAlignment(Qt.AlignmentFlag.AlignHCenter)
        outer.addWidget(hint)

        outer.addStretch(1)

        # 5 --------------------------------------------------- login button
        buttons = QDialogButtonBox(QDialogButtonBox.StandardButton.Ok
                                   | QDialogButtonBox.StandardButton.Cancel)
        ok_btn = buttons.button(QDialogButtonBox.StandardButton.Ok)
        ok_btn.setText("Login")
        ok_btn.setObjectName("login_btn")
        ok_btn.setMinimumHeight(34)
        cancel_btn = buttons.button(QDialogButtonBox.StandardButton.Cancel)
        cancel_btn.setObjectName("login_secondary")
        cancel_btn.setMinimumHeight(34)
        buttons.accepted.connect(self._on_accept)
        buttons.rejected.connect(self.reject)
        if not allow_cancel:
            cancel_btn.setVisible(False)
        outer.addWidget(buttons)

        # bottom FIXED info bar (item 12): station ID + live user info
        # + official copyright - absolute bottom, standardized hierarchy
        outer.addWidget(self._build_footer())

        self._apply_login_style()

        # permission rule: the switch unlocks only when a supervisor
        # account AND the correct password are present (live check)
        self.role_combo.currentTextChanged.connect(
            lambda _t: self._sync_mode_lock())
        self.password_edit.textChanged.connect(
            lambda _t: self._sync_mode_lock())
        self._sync_mode_lock()

    # ------------------------------------------------------------- footer
    def _build_footer(self):
        """Bottom fixed info bar: Station ID + User (left / live) and
        the copyright line (centered underneath)."""
        footer = QFrame()
        footer.setObjectName("login_footer")
        lay = QVBoxLayout(footer)
        lay.setContentsMargins(2, 6, 2, 4)
        lay.setSpacing(2)
        row = QHBoxLayout()
        row.setSpacing(8)
        self.station_label = QLabel(
            f"Station ID: {identity.get_station_id()}")
        self.station_label.setObjectName("login_station")
        self.user_label = QLabel(f"User: {identity.get_user()}")
        self.user_label.setObjectName("login_user")
        row.addWidget(self.station_label)
        row.addStretch(1)
        row.addWidget(self.user_label)
        lay.addLayout(row)
        copyright_label = QLabel(COPYRIGHT_TEXT)
        copyright_label.setObjectName("login_copyright")
        copyright_label.setAlignment(Qt.AlignmentFlag.AlignCenter)
        lay.addWidget(copyright_label)
        return footer

    def _build_logo(self):
        """NXP brand mark (item 12): vector logo rendered at 2x and
        smooth-scaled with the aspect ratio locked (adaptive scaling,
        no distortion); text fallback when the asset is absent."""
        logo_path = Path(__file__).resolve().parent.parent \
            / "resources" / "nxp_logo.svg"
        if logo_path.is_file():
            from PySide6.QtGui import QPixmap
            from PySide6.QtSvg import QSvgRenderer
            renderer = QSvgRenderer(str(logo_path))
            pix = QPixmap(220, 68)           # 2x raster: crisp on HiDPI
            pix.fill(Qt.GlobalColor.transparent)
            painter = QPainter(pix)
            renderer.render(painter)
            painter.end()
            logo = QLabel()
            logo.setObjectName("login_logo")
            logo.setPixmap(pix.scaled(
                110, 34, Qt.AspectRatioMode.KeepAspectRatio,
                Qt.TransformationMode.SmoothTransformation))
            logo.setAlignment(Qt.AlignmentFlag.AlignCenter)
            return logo
        logo = QLabel("NXP")
        logo.setObjectName("login_logo_text")
        logo.setAlignment(Qt.AlignmentFlag.AlignCenter)
        return logo

    # ------------------------------------------------------------- style
    def _apply_login_style(self):
        """Uniform industrial dark styling (SOLO fix batch): scoped to
        this dialog, built from the current GUI theme tokens so the
        login matches the main-window look.  Styling only - no logic."""
        t = dict(GUI_THEMES.get(saved_theme(), GUI_THEMES["Dark"]))
        self.setStyleSheet(
            f"""
            QDialog {{
                background-color: {t['page']};
            }}
            QLabel {{
                color: {t['text']};
                background: transparent;
            }}
            QLabel#login_title {{
                font-size: 21px;
                font-weight: 700;
                color: {t['text']};
            }}
            QLabel#login_version {{
                font-size: 12px;
                color: {t['muted']};
            }}
            QFrame#login_card {{
                background-color: {t['card']};
                border: 1px solid {t['border']};
                border-radius: 12px;
            }}
            QLabel#login_logo_text {{
                font-size: 26px;
                font-weight: 800;
                letter-spacing: 3px;
                color: #004c97;
            }}
            QLabel#login_hint {{
                font-size: 12px;
                line-height: 150%;
                color: {t['muted']};
                background: transparent;
            }}
            QFrame#login_footer {{
                border-top: 1px solid {t['border']};
            }}
            QLabel#login_station, QLabel#login_user {{
                font-size: 11px;
                color: {t['text']};
                background: transparent;
            }}
            QLabel#login_copyright {{
                font-size: 11px;
                color: {t['muted']};
                background: transparent;
            }}
            QLineEdit, QComboBox {{
                background-color: {t['page']};
                color: {t['text']};
                border: 1px solid {t['border']};
                border-radius: 8px;
                padding: 6px 10px;
                min-height: 22px;
                selection-background-color: {t['sel_bg']};
                selection-color: {t['sel_text']};
            }}
            QLineEdit:hover, QComboBox:hover {{
                border: 1px solid {t['accent']};
            }}
            QLineEdit:focus, QComboBox:focus {{
                border: 1px solid {t['accent']};
            }}
            QComboBox::drop-down {{
                border: none;
                width: 22px;
            }}
            QComboBox QAbstractItemView {{
                background-color: {t['card']};
                color: {t['text']};
                border: 1px solid {t['border']};
                selection-background-color: {t['sel_bg']};
                selection-color: {t['sel_text']};
            }}
            QPushButton#login_btn {{
                background-color: {t['accent']};
                color: {t['accent_text']};
                border: none;
                border-radius: 8px;
                padding: 8px 22px;
                font-weight: bold;
                font-size: 14px;
                min-width: 130px;
            }}
            QPushButton#login_btn:hover {{
                background-color: {t['accent']};
            }}
            QPushButton#login_btn:pressed {{
                background-color: {t['accent_press']};
            }}
            QPushButton#login_secondary {{
                background-color: transparent;
                color: {t['muted']};
                border: 1px solid {t['border']};
                border-radius: 8px;
                padding: 8px 18px;
            }}
            QPushButton#login_secondary:hover {{
                border: 1px solid {t['accent']};
                color: {t['text']};
            }}
            """)

    def showEvent(self, event: QShowEvent) -> None:
        """Center the fixed-size dialog on the current screen."""
        super().showEvent(event)
        screen = QApplication.primaryScreen()
        if screen is not None:
            avail = screen.availableGeometry()
            self.move(avail.center() - self.rect().center())

    # ------------------------------------------------------------ helpers
    def _supervisor_unlocked(self) -> bool:
        """True when the supervisor credential pair validates."""
        return (self.role_combo.currentText() == ROLE_SUPERVISOR
                and self.password_edit.text() == SUPERVISOR_PASSWORD)

    def _sync_mode_lock(self):
        """Gray out + force Real until the supervisor login validates."""
        unlocked = self._supervisor_unlocked()
        self.mode_switch.setEnabled(unlocked)
        if not unlocked:
            # ordinary accounts are locked on the Real baseline forever
            self.mode_switch.blockSignals(True)
            self.mode_switch.setChecked(False)
            self.mode_switch.blockSignals(False)
        if unlocked:
            self.password_edit.setFocus()

    # ------------------------------------------------------------- accept
    def _on_accept(self):
        role = self.role_combo.currentText()
        if role == ROLE_SUPERVISOR:
            if self.password_edit.text() != SUPERVISOR_PASSWORD:
                QMessageBox.warning(self, "Login Failed",
                                    "Wrong supervisor password.")
                self.password_edit.selectAll()
                self.password_edit.setFocus()
                return
        self.role = role
        # the switch can only be Virtual if the supervisor unlocked it;
        # keep the defensive fallback for non-supervisor logins
        self.mode = (MODE_VIRTUAL if self.mode_switch.isChecked()
                     else MODE_REAL)
        self.accept()

    @staticmethod
    def login(parent=None, allow_cancel=True):
        """Show the dialog modally.

        Returns (role, mode, fixture_type) or None on cancel.

        #119 (DECO-EXIT-CRASH): the dialog is destroyed explicitly as soon
        as ``exec()`` returns, while the QApplication and the event loop
        are still alive.  If it is left to interpreter shutdown, PySide6's
        ``destroyQCoreApplication()`` deletes the Python-owned object
        wrappers in arbitrary hash order and a child widget ends up in
        ``QObjectPrivate::setParent_helper()`` with an already-freed C++
        parent -> access violation (exit code 0xC0000005) after the window
        has already closed.  ``Shiboken.delete`` runs the C++ destructor
        (and frees the child widgets) at a deterministic, safe point."""
        dlg = LoginDialog(parent, allow_cancel=allow_cancel)
        try:
            if dlg.exec() == QDialog.DialogCode.Accepted:
                return dlg.role, dlg.mode, dlg.fixture_type
            return None
        finally:
            Shiboken.delete(dlg)


class PermissionsDialog(QDialog):
    """Supervisor-only editor for the operator permission set."""

    def __init__(self, perm, parent=None):
        super().__init__(parent)
        self.setWindowTitle("Operator Permissions")
        enable_dialog_controls(self)
        layout = QVBoxLayout(self)

        note = QLabel(
            "Uncheck a right to take it away from Operator accounts.\n"
            "Connecting / disconnecting instruments is always allowed.")
        note.setObjectName("muted")
        layout.addWidget(note)

        self._checks = {}
        for key, label in PERMISSION_LABELS.items():
            check = QCheckBox(label)
            check.setChecked(bool(perm.get(key, False)))
            self._checks[key] = check
            layout.addWidget(check)

        buttons = QDialogButtonBox(QDialogButtonBox.StandardButton.Ok
                                   | QDialogButtonBox.StandardButton.Cancel)
        buttons.accepted.connect(self.accept)
        buttons.rejected.connect(self.reject)
        layout.addWidget(buttons)

    def result_permissions(self):
        return {key: check.isChecked()
                for key, check in self._checks.items()}

    @staticmethod
    def edit(perm, parent=None):
        """Return the new permission dict, or None if cancelled."""
        dlg = PermissionsDialog(perm, parent)
        if dlg.exec() == QDialog.DialogCode.Accepted:
            return dlg.result_permissions()
        return None
