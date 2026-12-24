# -*- coding: utf-8 -*-
"""Multi-channel serial / SSH console.

Used on the Test Work Flow page, next to the FCT table:

* 1-4 serial channels and 0-1 SSH channel, each hosted in its own tab
* per-channel accent colors identify the channels at a glance
* each tab hosts the ConsoleWidget (log), a Send line, and a toolbar
  Cmd Helper button that opens a non-modal Linux command palette
* a "⧉ Float" control detaches one channel's console into a floating
  window ("Dock back" returns it); channels are managed on the Equipment
  page, so this page is read-only
* the ConsoleWidget keeps receiving data while floated
* RX / TX byte counters are tracked per channel
"""

import shiboken6
from PySide6.QtCore import QSettings, QSize, Qt, QThread, Signal
from PySide6.QtGui import QColor, QFont
from PySide6.QtWidgets import (
    QCheckBox, QComboBox, QDialog, QDialogButtonBox, QFontDialog,
    QFormLayout,
    QFrame, QGroupBox, QHBoxLayout, QLabel, QLineEdit, QMessageBox,
    QGridLayout, QPlainTextEdit, QProgressBar, QPushButton, QScrollArea,
    QSpinBox,
    QTabWidget,
    QVBoxLayout,
    QWidget,
)
from serial.tools import list_ports

from ..at_commands import AT_COMMANDS
from ..app_paths import get_setting, set_setting
from ..command_library import load_command_library
from ..serial_params import BAUDRATES, BYTESIZE_MAP, STOPBITS_MAP, PARITY_MAP
from ..serial_worker import SerialWorker
from ..ssh_worker import SshWorker
from ..style import APP_NAME, APP_ORG
from ..gui.dialog_sizing import enable_dialog_controls
from ..gui.help_launcher import HelpLauncher
from ..virtual_dut import VirtualDutWorker, load_dut_profile
from ..theme import (
    DEFAULT_BACKGROUND,
    THEMES,
    is_dark,
    theme_for,
)
from .console_widget import ConsoleWidget
from .send_panel import SendPanel

MAX_SERIAL = 4
SERIAL_COLORS = ["#33d17a", "#f9f06b", "#ffa348", "#ff7b63"]
SSH_COLOR = "#62a0ea"

DEFAULT_SERIAL_PARAMS = {
    "baudrate": 115200, "bytesize_key": "8",
    "parity_key": "None", "stopbits_key": "1", "flow_control": False,
}
DEFAULT_SSH_PARAMS = {
    "host": "", "port": 22, "username": "", "password": "",
}


def _console_alive(console) -> bool:
    """True while the console's C++ object is still usable.

    A queued worker signal (connection_changed / data_received /
    error_occurred) can be delivered after the window tree was torn
    down at app exit - touching the widget then raises
    "Internal C++ object (_ConsoleOutput) already deleted"."""
    return (console is not None and shiboken6.isValid(console)
            and shiboken6.isValid(console.view))


class SerialConfigDialog(QDialog):
    """Serial connection parameters for one channel."""

    def __init__(self, parent, params=None):
        super().__init__(parent)
        self.setWindowTitle("Serial Connection Settings")
        enable_dialog_controls(self)
        merged = dict(DEFAULT_SERIAL_PARAMS)
        if params:
            merged.update(params)

        form = QFormLayout(self)

        self.combo_port = QComboBox()
        self.combo_port.setEditable(True)
        for p in list_ports.comports():
            self.combo_port.addItem(f"{p.device}  -  {p.description}",
                                    p.device)
        if merged.get("port"):
            self.combo_port.setCurrentText(str(merged["port"]))
        btn_refresh = QPushButton("Refresh")
        btn_refresh.setObjectName("flat")
        btn_refresh.clicked.connect(self._refresh_ports)
        port_row = QHBoxLayout()
        port_row.setContentsMargins(0, 0, 0, 0)
        port_row.addWidget(self.combo_port, 1)
        port_row.addWidget(btn_refresh)
        port_host = QWidget()
        port_host.setLayout(port_row)
        form.addRow("Port:", port_host)

        self.combo_baud = QComboBox()
        self.combo_baud.setEditable(True)
        self.combo_baud.addItems(BAUDRATES)
        self.combo_baud.setCurrentText(str(merged["baudrate"]))
        form.addRow("Baud:", self.combo_baud)

        self.combo_data = QComboBox()
        self.combo_data.addItems(list(BYTESIZE_MAP))
        self.combo_data.setCurrentText(merged["bytesize_key"])
        form.addRow("Data bits:", self.combo_data)

        self.combo_parity = QComboBox()
        self.combo_parity.addItems(list(PARITY_MAP))
        self.combo_parity.setCurrentText(merged["parity_key"])
        form.addRow("Parity:", self.combo_parity)

        self.combo_stop = QComboBox()
        self.combo_stop.addItems(list(STOPBITS_MAP))
        self.combo_stop.setCurrentText(merged["stopbits_key"])
        form.addRow("Stop bits:", self.combo_stop)

        self.check_flow = QCheckBox("HW flow control (RTS/CTS)")
        self.check_flow.setChecked(bool(merged["flow_control"]))
        form.addRow("", self.check_flow)

        buttons = QDialogButtonBox(
            QDialogButtonBox.StandardButton.Ok
            | QDialogButtonBox.StandardButton.Cancel)
        buttons.accepted.connect(self.accept)
        buttons.rejected.connect(self.reject)
        form.addRow(buttons)

    def _refresh_ports(self):
        current = self.get_params().get("port")
        self.combo_port.clear()
        for p in list_ports.comports():
            self.combo_port.addItem(f"{p.device}  -  {p.description}",
                                    p.device)
        if current:
            self.combo_port.setCurrentText(str(current))

    def get_params(self):
        port = self.combo_port.currentData()
        if not port:
            port = self.combo_port.currentText().strip() or None
        try:
            baud = int(self.combo_baud.currentText())
        except ValueError:
            baud = 115200
        return {
            "port": port,
            "baudrate": baud,
            "bytesize_key": self.combo_data.currentText(),
            "parity_key": self.combo_parity.currentText(),
            "stopbits_key": self.combo_stop.currentText(),
            "flow_control": self.check_flow.isChecked(),
        }


class VirtualWorker(QThread):
    """Simulated channel used in Virtual mode.

    No real hardware is behind it: it reports the connection as
    established (with a small banner) and stays idle in its own event
    loop until stopped."""

    data_received = Signal(bytes)
    error_occurred = Signal(str)
    connection_changed = Signal(bool)

    def __init__(self, detail, parent=None):
        super().__init__(parent)
        self._detail = detail

    def run(self):
        self.connection_changed.emit(True)
        banner = (f"Virtual mode: simulated connection to {self._detail}"
                  "\r\n").encode()
        self.data_received.emit(banner)
        self.exec()  # idle in the thread's event loop until quit()
        self.connection_changed.emit(False)

    def stop(self):
        self.quit()
        self.wait(2000)


# ==================================================== float / dock host
class _FloatedHost(QWidget):
    """Top-level window hosting one floated widget (a channel console or
    the Command Helper).  The ``Dock back`` button or the OS close (×)
    re-docks the widget into its tab."""

    def __init__(self, title, dock_callback):
        super().__init__(None, Qt.WindowType.Window)
        self.setWindowTitle(title)
        self._dock_callback = dock_callback
        self.setAttribute(Qt.WidgetAttribute.WA_DeleteOnClose, False)

    def closeEvent(self, event):                    # noqa: N802 - Qt
        self._dock_callback()
        event.accept()


# ==================================================== command helper
class CommandHelper(QWidget):
    """Compact, collapsible Linux command palette for one channel.

    Commands are grouped into Diagnostics (read-only) and Control
    (reversible changes, confirmed before they are placed in the Send
    line).  A category combo and a search box filter the chips; the
    collapsed state keeps only a single compact header line, so the old
    wide empty strip is gone.  Chips only fill the Send line - they
    never send.
    """

    _DOCKED_SCROLL_MAX = 124

    def __init__(self, send_panel, settings_key, parent=None):
        super().__init__(parent)
        self.send_panel = send_panel
        self._settings_key = settings_key
        self.entries = [e for e in load_command_library()
                        if e.get("category") == "linux"]
        self._collapsed = False
        self._float_win = None
        self._home_parent = None
        self._home_index = -1
        self._chips = []
        self._insert_btns = []

        root = QVBoxLayout(self)
        root.setContentsMargins(0, 0, 0, 0)
        root.setSpacing(2)

        header = QHBoxLayout()
        header.setContentsMargins(0, 0, 0, 0)
        header.setSpacing(4)
        self.btn_toggle = QPushButton("\u2304 Cmd Helper: Linux \u25be")
        self.btn_toggle.setObjectName("flat")
        self.btn_toggle.setToolTip(
            "Collapse / expand the Linux command palette")
        self.btn_toggle.clicked.connect(self._toggle)
        header.addWidget(self.btn_toggle)

        self.combo_group = QComboBox()
        self.combo_group.setMinimumWidth(112)
        self.combo_group.addItems(["All", "Diagnostics", "Control"])
        self.combo_group.setToolTip("Filter by command group")
        self.combo_group.currentIndexChanged.connect(
            lambda _index: self._rebuild_chips())
        header.addWidget(self.combo_group)

        self.edit_search = QLineEdit()
        self.edit_search.setPlaceholderText("Search...")
        self.edit_search.setMaximumWidth(150)
        self.edit_search.setToolTip(
            "Filter commands by name or command text")
        self.edit_search.textChanged.connect(
            lambda _text: self._rebuild_chips())
        header.addWidget(self.edit_search)

        self.btn_float = QPushButton("\u29c9")
        self.btn_float.setObjectName("flat")
        self.btn_float.setToolTip(
            "Float the Command Helper into its own window")
        self.btn_float.clicked.connect(self._float_helper)
        header.addStretch(1)
        header.addWidget(self.btn_float)
        root.addLayout(header)

        self.scroll = QScrollArea()
        self.scroll.setWidgetResizable(True)
        self.scroll.setFrameShape(QFrame.NoFrame)
        self.scroll.setHorizontalScrollBarPolicy(
            Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        self.chips = QWidget()
        self.chips_layout = QGridLayout(self.chips)
        self.chips_layout.setContentsMargins(0, 2, 0, 2)
        self.chips_layout.setHorizontalSpacing(4)
        self.chips_layout.setVerticalSpacing(3)
        self.scroll.setWidget(self.chips)
        # Four chip rows maximum; the rest scrolls.  Without the cap the
        # helper eats the whole console height whenever the window is
        # tall (33 commands -> nine rows).
        self.scroll.setMaximumHeight(self._DOCKED_SCROLL_MAX)
        root.addWidget(self.scroll, 1)
        self._rebuild_chips()

    # --------------------------------------------------------- filtering
    def _visible_entries(self):
        group = self.combo_group.currentText()
        needle = self.edit_search.text().strip().lower()
        out = []
        for entry in self.entries:
            if group != "All" and entry.get("group", "Diagnostics") != group:
                continue
            haystack = (entry.get("name", "") + " "
                        + entry.get("command", "")).lower()
            if needle and needle not in haystack:
                continue
            out.append(entry)
        return out

    def _rebuild_chips(self):
        """Rebuild the visible chips for the current group/search."""
        old_rows = self.chips_layout.rowCount()
        while self.chips_layout.count():
            item = self.chips_layout.takeAt(0)
            widget = item.widget()
            if widget is not None:
                widget.deleteLater()
        for row in range(old_rows):
            self.chips_layout.setRowStretch(row, 0)
        self._chips = []
        self._insert_btns = []
        entries = self._visible_entries()
        columns = 4
        for pos, entry in enumerate(entries):
            chip = QPushButton(entry["name"])
            chip.setObjectName("flat")
            chip.setToolTip(entry["command"])
            if entry.get("group") == "Control":
                chip.setStyleSheet("color: rgb(180, 83, 9);")
            chip.clicked.connect(
                lambda checked=False, e=entry: self.fill_send(
                    e["command"], e.get("confirm")))
            self.chips_layout.addWidget(chip, pos // columns,
                                       pos % columns)
            self._chips.append(chip)
            self._insert_btns.append(chip)
        self.chips_layout.setRowStretch(
            (len(entries) + columns - 1) // columns, 1)
        self.chips.setVisible(self._float_win is not None
                              or not self._collapsed)

    # --------------------------------------------------------- fill Send
    def fill_send(self, command: str, confirm=None) -> None:
        """Copy a command into the Send line (never sends)."""
        if confirm:
            answer = QMessageBox.question(
                self, "Control command",
                f"{confirm}\n\nCommand: {command}",
                QMessageBox.Yes | QMessageBox.No,
                QMessageBox.No)
            if answer != QMessageBox.Yes:
                return
        self.send_panel.set_text(command)
        self.send_panel.edit.setFocus()

    # ------------------------------------------------------ strip toggle
    def _toggle(self) -> None:
        self._collapsed = not self._collapsed
        # The single-line header keeps the group and search controls
        # available; only the chip viewport collapses.
        for widget in (self.combo_group, self.edit_search):
            widget.setVisible(True)
        self.scroll.setVisible(not self._collapsed)
        self.btn_toggle.setText(
            "\u25b8 Cmd Helper: Linux \u25be" if self._collapsed
            else "\u2304 Cmd Helper: Linux \u25be")

    # ------------------------------------------------------ float / dock
    def _float_helper(self) -> None:
        """Reparent the helper into its own window."""
        if self._float_win is not None:
            return
        home = self.parentWidget()
        home_layout = home.layout() if home is not None else None
        home_index = (home_layout.indexOf(self)
                      if home_layout is not None else -1)
        self._home_parent = home
        self._home_index = home_index
        if home_layout is not None and home_index >= 0:
            home_layout.removeWidget(self)

        win = _FloatedHost("Command Helper: Linux", self._dock_helper)
        root = QVBoxLayout(win)
        bar = QHBoxLayout()
        btn_dock = QPushButton("Dock back")
        btn_dock.clicked.connect(self._dock_helper)
        bar.addWidget(btn_dock)
        bar.addStretch(1)
        root.addLayout(bar)

        self.setParent(win)
        root.addWidget(self, 1)
        # A floated helper is the full palette, not the docked 4-row
        # viewport, and the group/search controls stay available.
        self.scroll.setMaximumHeight(16777215)
        self.scroll.setVisible(True)
        self.combo_group.setVisible(True)
        self.edit_search.setVisible(True)
        self.chips.setVisible(True)

        settings = QSettings(APP_ORG, APP_NAME)
        geometry = settings.value(f"{self._settings_key}/helper_geometry")
        if geometry is not None:
            win.restoreGeometry(geometry)

        self._float_win = win
        win.show()
        win.raise_()
        win.activateWindow()

    def _dock_helper(self) -> None:
        """Re-insert the helper into its console and close its window."""
        win = self._float_win
        if win is None:
            return
        self._float_win = None
        win.layout().removeWidget(self)
        if self._home_parent is not None:
            self.setParent(self._home_parent)
            home_layout = self._home_parent.layout()
            if home_layout is not None:
                home_layout.insertWidget(self._home_index, self)
        self.scroll.setMaximumHeight(self._DOCKED_SCROLL_MAX)
        self.scroll.setVisible(not self._collapsed)
        self.combo_group.setVisible(True)
        self.edit_search.setVisible(True)
        self.chips.setVisible(not self._collapsed)
        settings = QSettings(APP_ORG, APP_NAME)
        settings.setValue(f"{self._settings_key}/helper_geometry",
                          win.saveGeometry())
        win.close()
        win.deleteLater()


# ==================================================== helper dialog
class CommandHelperDialog(QDialog):
    """Non-modal Linux command palette for one console channel.

    F5: the palette is no longer an embedded strip.  It opens from the
    console toolbar, stays above the console, and lets the operator
    keep typing / opening ports while it is visible.  Chips only fill
    the Send line - they never send.
    """

    def __init__(self, send_panel, settings_key, parent=None):
        super().__init__(parent)
        self.setWindowTitle("Cmd Helper: Linux")
        self.setModal(False)
        self.setWindowFlag(Qt.WindowType.Tool, True)
        self.setAttribute(Qt.WidgetAttribute.WA_DeleteOnClose, False)
        self.resize(560, 420)
        self.setMinimumSize(480, 320)

        self._settings_key = f"{settings_key}/command_helper"
        root = QVBoxLayout(self)
        self.helper = CommandHelper(send_panel, self._settings_key, self)
        # A dialog owns its lifetime: the old collapse / float controls
        # would only duplicate the close button.
        self.helper.btn_toggle.hide()
        self.helper.btn_float.hide()
        self.helper.scroll.setMaximumHeight(16777215)
        root.addWidget(self.helper, 1)

        buttons = QDialogButtonBox(QDialogButtonBox.StandardButton.Close)
        buttons.rejected.connect(self.close)
        root.addWidget(buttons)

        settings = QSettings(APP_ORG, APP_NAME)
        geometry = settings.value(f"{self._settings_key}/geometry")
        if geometry is not None:
            self.restoreGeometry(geometry)

    def closeEvent(self, event):                    # noqa: N802 - Qt
        settings = QSettings(APP_ORG, APP_NAME)
        settings.setValue(f"{self._settings_key}/geometry",
                          self.saveGeometry())
        super().closeEvent(event)


# ============================================================ popup window
class ConsoleWindow(QDialog):
    """Popup per-channel console: hosts the ConsoleWidget and a Send
    line. Closing the window only hides it; the ConsoleWidget keeps
    receiving data in the background."""

    send_requested = Signal(str, str, bool, str)  # key, text, hex, ending

    def __init__(self, key, label, accent, console, theme, bg_color,
                 parent=None):
        super().__init__(parent)
        self.key = key
        self.label = label
        self.accent = accent
        self.theme = theme
        self.bg_color = bg_color
        self.console = console
        self.setWindowTitle(f"{label} Console")
        # 2026-10-29 audit: a fixed 1200x800 minimum made the window
        # unshrinkable on 1366x768 laptop screens (bottom and the resize
        # edges left the screen).  The console only needs the inset; the
        # initial size still comes from the fit_dialog below.
        self.setMinimumSize(760, 480)
        from mtkgui.gui.dialog_sizing import fit_dialog
        fit_dialog(self, 1200, 800)

        layout = QVBoxLayout(self)

        # Console widget (reparented into this dialog by Qt)
        layout.addWidget(console, 1)

        # Send panel
        self.send_panel = SendPanel(key, "Send")
        self.send_panel.send_requested.connect(
            lambda k, text, hex_mode, ending:
                self.send_requested.emit(k, text, hex_mode, ending))
        layout.addWidget(self.send_panel)

        # M132: the Quick Commands row is gone (the AT catalog plus the
        # Send-line Tab completion covers the same need); only the font
        # picker stays, docked at the right end of the Send row.
        self._settings_key = f"console_window/{key}"
        self.btn_font = QPushButton("Font...")
        self.btn_font.setObjectName("flat")
        self.btn_font.setToolTip("Console log font (persisted)")
        self.btn_font.clicked.connect(self._choose_font)
        send_row = self.send_panel.layout()
        if send_row is not None:
            send_row.addWidget(self.btn_font)
        self._refresh_completion_candidates()

        self._restore_window_state()

        # F5: Cmd Helper is a toolbar button that opens a non-modal
        # palette.  The console stays interactive behind it.
        console.cmdHelperRequested.connect(self._show_cmd_helper)
        self._cmd_helper_dialog = CommandHelperDialog(
            self.send_panel, self._settings_key, self)
        self._cmd_helper = self._cmd_helper_dialog.helper

    def _show_cmd_helper(self):
        """Show / raise the non-modal Linux command palette."""
        dialog = self._cmd_helper_dialog
        dialog.show()
        dialog.raise_()
        dialog.activateWindow()

    # --------------------------------------------- window state memory
    def _restore_window_state(self):
        """Restore geometry, log font and color scheme for this
        channel (no-op when nothing was persisted yet)."""
        settings = QSettings(APP_ORG, APP_NAME)
        geometry = settings.value(f"{self._settings_key}/geometry")
        if geometry is not None:
            self.restoreGeometry(geometry)
        font_text = settings.value(f"{self._settings_key}/font")
        if font_text:
            font = QFont()
            if font.fromString(font_text):
                self.console.set_font(font)
        bg = settings.value(f"{self._settings_key}/bg")
        if bg:
            self.set_background(bg)

    def _save_window_state(self):
        """Persist geometry, log font and color scheme for this
        channel (called on hide / close and on font change)."""
        settings = QSettings(APP_ORG, APP_NAME)
        settings.setValue(f"{self._settings_key}/geometry",
                          self.saveGeometry())
        settings.setValue(f"{self._settings_key}/font",
                          self.console.font().toString())
        settings.setValue(f"{self._settings_key}/bg", self.bg_color)

    def _choose_font(self):
        """Pick the console log font (persisted per channel)."""
        ok, font = QFontDialog.getFont(self.console.font(), self)
        if ok:
            self.console.set_font(font)
            self._save_window_state()

    # --------------------------------------------------------- close=hide
    def hideEvent(self, event):
        self._save_window_state()
        super().hideEvent(event)

    def closeEvent(self, event):
        self._save_window_state()
        event.ignore()
        self.hide()

    # ---------------------------------------------------------- background
    def set_background(self, color):
        if isinstance(color, QColor):
            color = color.name()
        self.bg_color = color
        self.theme = THEMES[theme_for(color)]
        self.console.set_background(color)

    # --------------------------------------------------------- completion
    def _refresh_completion_candidates(self):
        """Feed the AT command catalog into the Send-line Tab completer
        (sent history is added by the line edit itself)."""
        candidates = []
        for _label, cmd, _desc in AT_COMMANDS:
            if cmd and cmd not in candidates:
                candidates.append(cmd)
        self.send_panel.edit.set_extra_candidates(candidates)

# ============================================================ compact row
class _CompactPortCombo(QComboBox):
    """Editable serial-port combo with a compact collapsed width.

    The popup list is widened to the longest entry so long
    ``COMxx  -  description`` names render completely while the
    closed widget stays narrow (M0 layout rule)."""

    def __init__(self, parent=None):
        super().__init__(parent)
        self.setEditable(True)          # manual port entry (as before)

    def showPopup(self):
        """Widen the popup container to the widest item before it
        opens (the collapsed widget keeps its compact width)."""
        super().showPopup()
        view = self.view()
        container = view.parentWidget()
        if container is not None:
            hint = view.sizeHint().width() + 24
            container.setMinimumWidth(max(self.width(), hint))


class _RuntimePortCombo(_CompactPortCombo):
    """Read-only runtime COM-port combo.

    Every popup asks the Console page to re-enumerate the host ports;
    the list is never a station/project setting.  Only devices the
    current MTK process has not already opened are offered."""

    refresh_requested = Signal()

    def __init__(self, parent=None):
        super().__init__(parent)
        self.setEditable(False)
        self.setSizeAdjustPolicy(
            QComboBox.SizeAdjustPolicy.AdjustToMinimumContentsLengthWithIcon)
        self.setMinimumContentsLength(10)

    def minimumSizeHint(self) -> QSize:
        """Keep the closed combo narrow even when a port label is long."""
        hint = super().minimumSizeHint()
        return QSize(min(hint.width(), 180), hint.height())

    def showPopup(self):
        self.refresh_requested.emit()
        super().showPopup()


class ChannelRow(QFrame):
    """Compact inline row for one channel: colored label, inline
    connection fields, Open/Close, Console, Configure, Remove
    buttons, and RX/TX counters."""

    open_requested = Signal(str)
    close_requested = Signal(str)
    show_console_requested = Signal(str)
    config_requested = Signal(str)
    remove_requested = Signal(str)
    params_changed = Signal(str)

    def __init__(self, key, kind, label, accent, params, parent=None):
        super().__init__(parent)
        self.key = key
        self.kind = kind
        self.label_text = label
        self.accent = accent
        self.setObjectName("channel_row")
        self.setFrameShape(QFrame.Shape.StyledPanel)
        self.setLineWidth(1)

        layout = QHBoxLayout(self)
        layout.setContentsMargins(6, 4, 6, 4)
        layout.setSpacing(8)

        self.label = QLabel(label)
        self.label.setMinimumWidth(48)
        self.set_accent(accent)
        layout.addWidget(self.label)

        if kind == "serial":
            self.combo_port = _CompactPortCombo()
            self.combo_port.setToolTip("Serial port device")
            self._fill_ports()
            # M68: the compact combo keeps a bounded width - the popup
            # (widened by _CompactPortCombo) shows long device names; the
            # closed box no longer consumes the whole row slack.
            self.combo_port.setMinimumWidth(150)
            self.combo_port.setMaximumWidth(280)
            layout.addWidget(self.combo_port)

            self.combo_baud = QComboBox()
            self.combo_baud.setEditable(True)
            self.combo_baud.addItems(BAUDRATES)
            self.combo_baud.setMaximumWidth(100)
            layout.addWidget(self.combo_baud)
        else:
            self.edit_host = QLineEdit()
            self.edit_host.setPlaceholderText("192.168.1.10")
            layout.addWidget(self.edit_host, 1)

            self.spin_port = QSpinBox()
            self.spin_port.setRange(1, 65535)
            self.spin_port.setValue(22)
            self.spin_port.setMaximumWidth(80)
            layout.addWidget(self.spin_port)

            self.edit_user = QLineEdit()
            self.edit_user.setPlaceholderText("root")
            self.edit_user.setMaximumWidth(120)
            layout.addWidget(self.edit_user)

        self.btn_open = QPushButton("Open")
        self.btn_open.clicked.connect(self._on_open_clicked)
        layout.addWidget(self.btn_open)

        self.btn_console = QPushButton("Console")
        self.btn_console.setToolTip("Show the dedicated console window")
        self.btn_console.clicked.connect(
            lambda: self.show_console_requested.emit(self.key))
        layout.addWidget(self.btn_console)

        # M68: text buttons - the global QSS padding (7px 16px) needs
        # real room; the old 32px glyph buttons clipped every label.
        self.btn_config = QPushButton("Configure")
        self.btn_config.setToolTip("Advanced parameters")
        self.btn_config.clicked.connect(
            lambda: self.config_requested.emit(self.key))
        layout.addWidget(self.btn_config)

        self.btn_remove = QPushButton("Remove")
        self.btn_remove.setToolTip("Remove this channel")
        self.btn_remove.clicked.connect(
            lambda: self.remove_requested.emit(self.key))
        layout.addWidget(self.btn_remove)

        self.label_counts = QLabel("RX: 0  TX: 0")
        self.label_counts.setObjectName("strong")
        layout.addWidget(self.label_counts)

        if params:
            self.update_params(params)

        self._wire_params_changed()

    # ----------------------------------------------------- inline params
    def _wire_params_changed(self):
        if self.kind == "serial":
            self.combo_port.currentTextChanged.connect(
                lambda _: self.params_changed.emit(self.key))
            self.combo_baud.currentTextChanged.connect(
                lambda _: self.params_changed.emit(self.key))
        else:
            self.edit_host.textChanged.connect(
                lambda: self.params_changed.emit(self.key))
            self.spin_port.valueChanged.connect(
                lambda: self.params_changed.emit(self.key))
            self.edit_user.textChanged.connect(
                lambda: self.params_changed.emit(self.key))

    def _fill_ports(self):
        """Enumerate the serial ports into the compact port combo
        (same enumeration and item text as before - layout only)."""
        self.combo_port.clear()
        for p in list_ports.comports():
            self.combo_port.addItem(
                f"{p.device}  -  {p.description}", p.device)

    def update_params(self, params, replace=False):
        """Sync inline fields from a params dict (does not re-emit
        params_changed).

        ``replace=True`` mirrors a complete station snapshot: a blank
        field is written as blank instead of leaving the old text in the
        hidden row (which would re-appear on the next Open).
        """
        if self.kind == "serial":
            self.combo_baud.blockSignals(True)
            baud = params.get("baudrate")
            if baud is not None or replace:
                self.combo_baud.setCurrentText(
                    str(baud) if baud is not None else "")
            self.combo_baud.blockSignals(False)
        else:
            self.edit_host.blockSignals(True)
            self.spin_port.blockSignals(True)
            self.edit_user.blockSignals(True)
            host = params.get("host")
            if host is not None or replace:
                self.edit_host.setText(str(host or ""))
            port = params.get("port")
            if port is not None or replace:
                self.spin_port.setValue(int(port or 22))
            user = params.get("username")
            if user is not None or replace:
                self.edit_user.setText(str(user or ""))
            self.edit_host.blockSignals(False)
            self.spin_port.blockSignals(False)
            self.edit_user.blockSignals(False)

    def get_inline_params(self):
        """Read inline fields, return partial params dict.

        A serial COM port is runtime-only: it never enters the params
        dict that is mirrored into the station file.
        """
        if self.kind == "serial":
            try:
                baud = int(self.combo_baud.currentText())
            except ValueError:
                baud = 115200
            return {"baudrate": baud}
        return {
            "host": self.edit_host.text().strip(),
            "port": self.spin_port.value(),
            "username": self.edit_user.text().strip(),
        }

    # ----------------------------------------------------------- buttons
    def _on_open_clicked(self):
        if self.btn_open.text() == "Open":
            self.open_requested.emit(self.key)
        else:
            self.close_requested.emit(self.key)

    def set_connected(self, connected):
        """Update btn_open text/style for the connected state."""
        self.btn_open.setText("Close" if connected else "Open")
        self.btn_open.setObjectName("danger" if connected else "")
        self.btn_open.style().unpolish(self.btn_open)
        self.btn_open.style().polish(self.btn_open)

    def update_counts(self, tx, rx):
        self.label_counts.setText(f"RX: {rx}  TX: {tx}")

    def set_accent(self, color):
        self.accent = color
        # badge style: accent background + a text color that always
        # reads clearly on it (bright accents like yellow get dark text,
        # dark accents get white text)
        text = "#ffffff" if is_dark(color) else "#1c2430"
        self.label.setStyleSheet(
            f"background: {color}; color: {text}; font-weight: bold;"
            " border-radius: 4px; padding: 2px 8px;")

    # ------------------------------------------------------- permissions
    def apply_permissions(self, can_manage, can_configure):
        self.btn_remove.setEnabled(can_manage)
        self.btn_config.setEnabled(can_configure)
        if self.kind == "serial":
            self.combo_port.setEnabled(can_configure)
            self.combo_baud.setEnabled(can_configure)
        else:
            self.edit_host.setReadOnly(not can_configure)
            self.spin_port.setReadOnly(not can_configure)
            self.edit_user.setReadOnly(not can_configure)
        # operators can still open/close and view the console
        self.btn_open.setEnabled(True)
        self.btn_console.setEnabled(True)


class _InlineChannelView(QWidget):
    """M76/D6: one visible view per CONNECTED channel inside the
    Console panel - a title with the channel key, the scrolled output,
    and a single-line input that sends on Enter."""

    send_text = Signal(str)

    def __init__(self, key, label, accent, theme, parent=None):
        super().__init__(parent)
        self.key = key
        self._theme = dict(theme or {})
        self.setObjectName("inline_console_view")
        layout = QVBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(2)

        self.title = QLabel(f"{key} - {label}")
        self.title.setStyleSheet(
            f"background: {accent}; color: #1c2430; font-weight: bold;"
            " border-radius: 3px; padding: 1px 6px;")
        layout.addWidget(self.title)

        self.view = QPlainTextEdit()
        self.view.setReadOnly(True)
        self.view.setMaximumBlockCount(2000)
        self.view.setMinimumHeight(110)
        self.view.setPlaceholderText("(no output yet)")
        layout.addWidget(self.view, 1)

        self.edit = QLineEdit()
        self.edit.setPlaceholderText(f"Send to {key} - press Enter")
        self.edit.returnPressed.connect(self._emit)
        # v2-16: ready-made DUT-shell blocks inserted at the cursor
        from mtkgui.gui.yamlbuild.command_snippet_helper import (
            PAGE_LINUX, with_snippets)
        edit_box = with_snippets(self.edit, PAGE_LINUX, self)
        self._snippet_box = edit_box

        btn = QPushButton("Send")
        btn.setObjectName("flat")
        btn.clicked.connect(self._emit)
        row = QHBoxLayout()
        row.setContentsMargins(0, 0, 0, 0)
        row.addWidget(edit_box, 1)
        row.addWidget(btn)
        layout.addLayout(row)
        self.setMinimumHeight(150)

    # ---------------------------------------------------------- data in
    def append_rx(self, data) -> None:
        try:
            text = data.decode("utf-8", "replace") if isinstance(
                data, (bytes, bytearray)) else str(data)
        except Exception:                 # noqa: BLE001 - never abort
            return
        self.view.appendPlainText(text.replace("\r\n", "\n").rstrip("\n"))

    def append_tx(self, text: str) -> None:
        self.view.appendPlainText(f"console send: {text!r}")

    # --------------------------------------------------------- data out
    def _emit(self) -> None:
        text = self.edit.text()
        if not text.strip():
            return
        self.send_text.emit(text)
        self.edit.clear()


# =========================================================== container
class MultiConsoleWidget(QGroupBox):
    """Fixed five-tab console container (SER1-SER4 + SSH1).

    The tab set is a station invariant: the Equipment page defines the
    console endpoints, while the project YAML only selects which of
    those channels auto-connect for the run.  Every tab hosts the full
    ConsoleWidget + Send + Command Helper."""

    # emitted whenever a channel is added / removed / connected / dropped
    connection_changed = Signal()
    # a tab's Config button asks the main window to open the matching
    # Equipment console-config group (serial or ssh)
    config_requested = Signal(str)
    # M80-6e: the channel definition changed (add / remove / params) -
    # the workflow page mirrors it into the equipment DUT console/SSH
    channels_changed = Signal()
    # M76/D6: a manual console send line (mirrors "console send: ..."
    # into the Event Log)
    console_log = Signal(str)

    def __init__(self, parent=None):
        super().__init__("Console", parent)
        self.bg_color = DEFAULT_BACKGROUND
        self.theme = THEMES[theme_for(self.bg_color)]
        # M159: application CaptureBuffer (set by the main window; each
        # console receives the same instance so Generate step lands here)
        self.capture_buffer = None

        # key -> {"kind", "label", "accent", "console", "console_window",
        #         "row", "params", "worker", "stats", "read_buffer"}
        self.channels = {}
        self._serial_numbers = []
        self._ssh_open = False
        # device -> channel key for COM ports opened by THIS MTK process.
        # Refresh hides these; it never closes / reopens them.
        self._open_ports: dict[str, str] = {}
        self._port_entries: list[tuple[str, str]] = []
        # account permissions (defaults = supervisor until apply_permissions)
        self._supervisor = True
        self._perm = {}
        self.virtual_mode = False
        # keys of the channels defined by the loaded YAML "console"
        # section (None = no console section loaded)
        self._yaml_channel_keys = None
        # Optional owner hook: bring the full Console popup forward and
        # focus one channel.  The Work Flow page installs this so "Go to
        # Console" works even when the Console pane is not visible.
        self._console_jump_handler = None

        layout = QVBoxLayout(self)
        layout.setContentsMargins(8, 8, 8, 8)
        layout.setSpacing(6)

        # Page-level header: one Help entry shared by every tab (the
        # console chapter covers all channels and capture modes).
        # Port Refresh is per SER tab, immediately right of its combo;
        # it still performs one enumeration shared by all four tabs.
        page_header = QHBoxLayout()
        page_header.setContentsMargins(2, 0, 2, 0)
        self.chk_auto_port = QCheckBox("Auto open/close Selected port")
        self.chk_auto_port.setToolTip(
            "Remember the selected COM port across restarts.\n"
            "Run: auto-open the selected port for the run.\n"
            "End of run: auto-close it after logs/reports are saved so "
            "the board can be swapped. If the COM number changed, MTK "
            "asks you to pick/confirm it on the Console tab.")
        self.chk_auto_port.setChecked(
            bool(get_setting("console_auto_open_close", False)))
        self.chk_auto_port.toggled.connect(self._on_auto_port_toggled)
        page_header.addWidget(self.chk_auto_port)
        page_header.addStretch(1)
        self.btn_help = QPushButton("Help")
        self.btn_help.setObjectName("flat")
        self.btn_help.setToolTip("Open the Console chapter of the User Guide")
        self.btn_help.clicked.connect(self._open_help)
        page_header.addWidget(self.btn_help)
        self.help_progress = QProgressBar()
        self.help_progress.setObjectName("helpProgress")
        self.help_progress.setVisible(False)
        page_header.addWidget(self.help_progress)
        self._help_launcher = HelpLauncher(
            self.btn_help, self.help_progress, self)
        layout.addLayout(page_header)

        # M101-D: the page is read-only - channels are defined on the
        # Equipment page.  Each channel gets one tab hosting its full
        # console (ConsoleWidget + Quick commands + Send + Command Helper).
        self._tabs = QTabWidget()
        self._tabs.setDocumentMode(True)
        layout.addWidget(self._tabs, 1)

        # key -> floated console host window (None while docked) and the
        # per-tab "⧉ Float" button that detaches the console
        self._float_win = {}
        self._float_btn = {}

        # the station owns five fixed channel tabs ser1-ser4 + ssh1
        self.ensure_station_channels()

    # ---------------------------------------------- persistent COM port
    def _on_auto_port_toggled(self, checked):
        set_setting("console_auto_open_close", bool(checked))

    def _saved_selected_ports(self) -> dict:
        raw = get_setting("console_selected_ports", {})
        if not isinstance(raw, dict):
            return {}
        return {str(k): str(v) for k, v in raw.items()
                if str(k).startswith("ser") and str(v)}

    def _save_selected_port(self, key, device):
        if not str(key).startswith("ser"):
            return
        data = self._saved_selected_ports()
        if device:
            data[str(key)] = str(device)
        else:
            data.pop(str(key), None)
        set_setting("console_selected_ports", data)

    def _restore_saved_port(self, key, channel):
        device = self._saved_selected_ports().get(str(key), "")
        if device and not channel.get("runtime_port"):
            channel["runtime_port"] = device

    def auto_open_close_enabled(self) -> bool:
        return bool(self.chk_auto_port.isChecked())

    def auto_open_selected_ports(self, keys=None, parent=None):
        """Open the remembered COM port(s) for the run when the global
        Auto open/close checkbox is on.

        Returns ``(True, "")`` when every selected port is present and
        opened, or ``(False, reason)`` when a remembered port is no
        longer enumerated (the caller must stop the run).  A dialog
        titled 'Selected COM Port Not Available' offers Go to Console.
        """
        if not self.auto_open_close_enabled():
            return True, ""
        if keys is None:
            keys = [k for k, ch in self.channels.items()
                    if ch.get("kind") == "serial"]
        keys = [k for k in keys if k in self.channels
                and self.channels[k].get("kind") == "serial"]
        selected = {}
        for key in keys:
            ch = self.channels[key]
            dev = str(ch.get("runtime_port") or "").strip()
            if not dev:
                dev = self._saved_selected_ports().get(key, "")
                if dev:
                    ch["runtime_port"] = dev
            if dev:
                selected[key] = dev
        if not selected:
            return True, ""

        present = {p.device for p in list_ports.comports() if p.device}
        missing = [(k, dev) for k, dev in selected.items()
                   if dev not in present]
        if missing:
            text = "\n".join(
                f"  {dev}  ({self.channels[k].get('label') or k.upper()})"
                for k, dev in missing)
            note = (
                "Selected COM Port Not Available",
                "Selected port "
                + ", ".join(dev for _k, dev in missing)
                + " was not found on this computer.\n\n"
                + text
                + "\n\nCheck the COM port number (Windows Device Manager "
                "> Ports) after reconnecting the DUT. Re-select the port "
                "on the Console tab, then click Open or Run again.")
            self._show_port_missing_dialog(*note, key=missing[0][0],
                                           parent=parent)
            return False, (f"Selected port(s) not found: "
                           + ", ".join(dev for _k, dev in missing))

        from PySide6.QtCore import QCoreApplication
        import time
        for key, dev in selected.items():
            ch = self.channels[key]
            ch["runtime_port"] = dev
            worker = ch.get("worker")
            if worker is not None and worker.isRunning():
                continue
            self.open_channel(key)
            deadline = time.monotonic() + 4.0
            while time.monotonic() < deadline:
                QCoreApplication.processEvents()
                worker = ch.get("worker")
                if ch.get("connected"):
                    break
                if worker is None or not worker.isRunning():
                    break
                time.sleep(0.02)
            if not ch.get("connected"):
                return False, (f"Could not open selected port {dev} "
                               f"({ch.get('label') or key.upper()})")
        return True, ""

    def set_console_jump_handler(self, handler):
        """Install a callable(key) that opens the Console popup and
        focuses ``key``.  Without it focus_channel() only switches the
        internal tab, which does nothing while the popup is closed."""
        self._console_jump_handler = handler

    def _show_port_missing_dialog(self, title, text, key="", parent=None):
        box = QMessageBox(parent or self)
        box.setIcon(QMessageBox.Icon.Warning)
        box.setWindowTitle(title)
        box.setText(text)
        go = box.addButton("Go to Console", QMessageBox.ButtonRole
                           .AcceptRole)
        box.addButton("Cancel", QMessageBox.ButtonRole.RejectRole)
        box.exec()
        if box.clickedButton() is go and key:
            handler = getattr(self, "_console_jump_handler", None)
            if callable(handler):
                handler(key)
            else:
                self.focus_channel(key)
        return box.clickedButton() is go

    def auto_close_selected_ports(self, keys=None):
        """Close the selected serial port(s) after a finished run so
        the operator can swap the DUT board without touching Console."""
        if not self.auto_open_close_enabled():
            return []
        if keys is None:
            keys = [k for k, ch in self.channels.items()
                    if ch.get("kind") == "serial"]
        closed = []
        for key in list(keys):
            ch = self.channels.get(key)
            if (not ch or ch.get("kind") != "serial"
                    or not str(ch.get("runtime_port") or "")):
                continue
            worker = ch.get("worker")
            if worker is None:
                continue
            port = str(ch.get("runtime_port") or "")
            self.close_channel(key)
            console = ch.get("console")
            if _console_alive(console):
                console.append_message(
                    "SYS", f"Auto-closed {port} after run - swap the DUT "
                    f"board, then press Run to reopen it.",
                    color=self.theme["sys"])
            closed.append(key)
        return closed

    # ------------------------------------------------------- permissions
    def apply_permissions(self, perm, supervisor):
        """Operator role: Open / Close (connect-disconnect) stays allowed;
        adding / removing channels and parameter dialogs follow the keys."""
        self._supervisor = supervisor
        self._perm = dict(perm)
        self._refresh_actions()
        can_manage = self._can_manage_channels()
        can_configure = self._can_configure()
        for channel in self.channels.values():
            channel["row"].apply_permissions(can_manage, can_configure)

    def _can_manage_channels(self):
        return self._supervisor or bool(self._perm.get("manage_channels"))

    def _can_configure(self):
        return self._supervisor or bool(self._perm.get("edit_serial_params"))

    def set_virtual_mode(self, enabled):
        """Virtual mode: Open simulates the connection (no real HW)."""
        self.virtual_mode = bool(enabled)

    def set_capture_buffer(self, buffer):
        """Share one application CaptureBuffer with every console."""
        self.capture_buffer = buffer
        for channel in self.channels.values():
            channel["console"].set_capture_buffer(buffer)

    def _open_help(self):
        """Open the Console chapter without blocking the UI."""
        from ..gui import help_content as hc
        self._help_launcher.open(lambda: hc.render_topic("console"))

    # ---------------------------------------------------------- channels
    def ensure_station_channels(self):
        """Create the five fixed station tabs (ser1-ser4 + ssh1).

        The tab set never depends on a project YAML: the Equipment page
        is the single source of channel configuration, and a project
        only chooses which tabs auto-connect.
        """
        for n in range(1, MAX_SERIAL + 1):
            if f"ser{n}" not in self.channels:
                self.add_serial()
        if "ssh1" not in self.channels:
            self.add_ssh()

    def _next_serial_number(self):
        for n in range(1, MAX_SERIAL + 1):
            if n not in self._serial_numbers:
                return n
        return None

    def add_serial(self):
        """Add a serial channel row (max 4). Returns its key."""
        n = self._next_serial_number()
        if n is None:
            return None
        key = f"ser{n}"
        self._serial_numbers.append(n)
        accent = SERIAL_COLORS[n - 1]
        label = f"SER{n}"
        self._create_channel(key, "serial", label, accent,
                             dict(DEFAULT_SERIAL_PARAMS))
        return key

    def add_serial_interactive(self):
        """Add a serial channel and immediately open its connection
        dialog.  Cancelling the dialog removes the just-added channel
        again (kept for programmatic callers)."""
        if not self._can_manage_channels():
            return None
        key = self.add_serial()
        if key is None or not self._can_configure():
            return key
        channel = self.channels[key]
        dlg = SerialConfigDialog(self, channel["params"])
        if dlg.exec() != QDialog.DialogCode.Accepted:
            self.remove_channel(key)
            return None
        self.set_channel_params(key, dlg.get_params())
        channel["console"].append_message(
            "SYS", f"Settings updated (Open to connect): "
                   f"{self._endpoint(channel)}", color=self.theme["sys"])
        return key

    def add_ssh(self):
        """Add the single optional SSH channel row. Returns its key."""
        if self._ssh_open:
            return None
        key = "ssh1"
        self._ssh_open = True
        self._create_channel(key, "ssh", "SSH1", SSH_COLOR,
                             dict(DEFAULT_SSH_PARAMS))
        return key

    def _create_channel(self, key, kind, label, accent, params):
        console = ConsoleWidget(key, f"{label} Console", f"{key}_log")
        console.set_capture_buffer(self.capture_buffer)
        console.set_accent(accent)
        console.set_background(self.bg_color)
        console.doubleClicked.connect(
            lambda k=key: self.configure_channel(k))

        console_window = ConsoleWindow(
            key, label, accent, console, self.theme, self.bg_color,
            parent=self)
        console_window.send_requested.connect(self.handle_send)

        # The ChannelRow stays as the params-sync holder (its inline
        # fields feed open_channel / set_channel_params) but is not shown:
        # channel management moved to the Equipment page (M101-D).
        row = ChannelRow(key, kind, label, accent, params, parent=self)
        row.open_requested.connect(self.open_channel)
        row.close_requested.connect(self.close_channel)
        row.show_console_requested.connect(self._show_console)
        row.config_requested.connect(self.configure_channel)
        row.remove_requested.connect(self.remove_channel)
        row.params_changed.connect(self._on_row_params_changed)
        row.apply_permissions(self._can_manage_channels(),
                              self._can_configure())
        row.hide()  # params-sync holder only, never shown (M101-fix)

        # one tab per channel: a small header bar (label + ⧉ Float) above
        # the full console (ConsoleWindow hosts log + send + helper)
        tab_page = QWidget()
        tab_layout = QVBoxLayout(tab_page)
        tab_layout.setContentsMargins(0, 0, 0, 0)
        tab_layout.setSpacing(2)

        header = QHBoxLayout()
        header.setContentsMargins(4, 2, 4, 2)
        header.addWidget(QLabel(f"{label} console"))
        port_combo = None
        port_status = None
        btn_refresh = None
        if kind == "serial":
            header.addWidget(QLabel("Port:"))
            port_combo = _RuntimePortCombo()
            port_combo.setToolTip(
                "Runtime COM port. Opening the list re-enumerates the "
                "host; the value is never saved to YAML.")
            port_combo.setMinimumWidth(150)
            port_combo.setMaximumWidth(280)
            port_combo.refresh_requested.connect(self.refresh_ports)
            port_combo.currentIndexChanged.connect(
                lambda _idx, k=key: self._on_port_selected(k))
            header.addWidget(port_combo)
            # A port held by this MTK tab is NOT put back into the
            # dropdown after Refresh.  The combo is replaced by this
            # read-only status label so the operator still sees which
            # port the tab owns without being able to re-pick it.
            port_status = QLabel("")
            port_status.setObjectName("muted")
            port_status.hide()
            header.addWidget(port_status)
            btn_refresh = QPushButton("Refresh")
            btn_refresh.setObjectName("flat")
            btn_refresh.setToolTip(
                "Re-enumerate the host COM ports once; the result is "
                "shared by SER1-SER4. Open MTK ports stay hidden.")
            btn_refresh.clicked.connect(self.refresh_ports)
            header.addWidget(btn_refresh)
        header.addStretch(1)
        btn_config = QPushButton("Config")
        btn_config.setObjectName("flat")
        btn_config.setToolTip(
            "Edit this channel in Equipment > Host PC > Console Config")
        btn_config.clicked.connect(
            lambda checked=False, k=key: self.config_requested.emit(k))
        header.addWidget(btn_config)
        btn_open = QPushButton("Open")
        btn_open.setObjectName("flat")
        btn_open.setToolTip("Open this console channel")
        btn_open.clicked.connect(
            lambda checked=False, k=key: self.open_channel(k))
        header.addWidget(btn_open)
        btn_close = QPushButton("Close")
        btn_close.setObjectName("flat")
        btn_close.setToolTip("Close this console channel")
        btn_close.clicked.connect(
            lambda checked=False, k=key: self.close_channel(k))
        header.addWidget(btn_close)
        btn_float = QPushButton("\u29c9 Float")
        btn_float.setObjectName("flat")
        btn_float.setToolTip(
            "Detach this channel's console into a floating window")
        btn_float.clicked.connect(
            lambda checked=False, k=key: self._float_console(k))
        header.addWidget(btn_float)
        tab_layout.addLayout(header)
        tab_layout.addWidget(console_window, 1)

        idx = self._tabs.addTab(tab_page, label)
        if idx < 0:
            # extremely defensive: never strand the console window
            tab_layout.removeWidget(console_window)
            console_window.setParent(None)

        channel = {
            "kind": kind,
            "label": label,
            "accent": accent,
            "console": console,
            "console_window": console_window,
            "row": row,
            "tab_page": tab_page,
            "placeholder": None,
            "params": params,
            "runtime_port": "",
            "port_combo": port_combo,
            "port_status": port_status,
            "worker": None,
            "connected": False,
            "stats": [0, 0],  # [tx, rx]
            "read_buffer": bytearray(),
            "btn_open": btn_open,
            "btn_close": btn_close,
            "btn_config": btn_config,
            "btn_refresh": btn_refresh,
        }
        self.channels[key] = channel
        self._float_win[key] = None
        self._float_btn[key] = btn_float

        console.append_message(
            "SYS",
            f"{label} ready. Double-click the log to configure "
            + ("serial parameters." if kind == "serial"
               else "SSH parameters."),
            color=self.theme["sys"])
        self._refresh_actions()
        if kind == "serial":
            self._restore_saved_port(key, channel)
            self.refresh_ports()
        self.connection_changed.emit()
        self.channels_changed.emit()

    def remove_channel(self, key):
        """Close and remove a channel row (can remove all)."""
        channel = self.channels.get(key)
        if not channel:
            return
        # M76/D6: Remove must RELEASE the port - always stop the worker
        # (wait() closes the serial handle in its finally block), even
        # when the thread state already reports not-running
        worker = channel.get("worker")
        if worker is not None:
            try:
                worker.stop()
                worker.wait(3000)
            except Exception:             # noqa: BLE001 - never abort
                pass
            channel["worker"] = None
        channel["console_window"].hide()
        # dock the channel's console back into its tab (if floated) and
        # drop the tab page
        win = self._float_win.get(key)
        if win is not None:
            self._dock_console(key)
        tab_page = channel.get("tab_page")
        if tab_page is not None:
            idx = self._tabs.indexOf(tab_page)
            if idx >= 0:
                self._tabs.removeTab(idx)
            tab_page.deleteLater()
        else:                             # backward-compatible fallback
            row = channel["row"]
            row.setParent(None)
            row.deleteLater()
        if channel["kind"] == "ssh":
            self._ssh_open = False
        else:
            n = int(key[3:])
            if n in self._serial_numbers:
                self._serial_numbers.remove(n)
        self._float_win.pop(key, None)
        self._float_btn.pop(key, None)
        self._release_port(key)
        del self.channels[key]
        self._refresh_actions()
        # invalidate cached size hints: with fewer tabs the container's
        # minimum width shrinks, otherwise the splitter keeps the old
        # (large) minimum and can never return to 50:50
        self.updateGeometry()
        self.connection_changed.emit()
        self.channels_changed.emit()

    def remove_current(self):
        """Remove the last channel (backward compat)."""
        key = self.current_key()
        if key is None:
            return
        self.remove_channel(key)

    def _refresh_actions(self):
        """Keep each tab's Open/Close/Config controls in sync.

        Open is available while the channel is down; Close while a
        worker is running or the link is established.  Config follows
        the same permission gate as the Equipment page.
        """
        can_configure = self._can_configure()
        for key, channel in self.channels.items():
            worker = channel.get("worker")
            running = bool(worker and worker.isRunning())
            active = bool(channel.get("connected") or running)
            btn_open = channel.get("btn_open")
            btn_close = channel.get("btn_close")
            btn_config = channel.get("btn_config")
            if btn_open is not None:
                btn_open.setEnabled(not active)
            if btn_close is not None:
                btn_close.setEnabled(active)
            if btn_config is not None:
                btn_config.setEnabled(can_configure)
            combo = channel.get("port_combo")
            if combo is not None:
                combo.setEnabled(not active)

    def current_key(self):
        """Key of the last channel in insertion order (backward compat)."""
        keys = list(self.channels.keys())
        return keys[-1] if keys else None

    def console(self, key):
        return self.channels[key]["console"]

    def _endpoint(self, channel):
        if channel["kind"] == "serial":
            return str(channel.get("runtime_port") or "")
        return channel["params"].get("host") or ""

    # ------------------------------------------------------ configuration
    def configure_channel(self, key):
        """Route channel configuration to the Equipment page.

        The Console page no longer owns a second serial/SSH dialog: the
        tab Config button and a double-click in the log both ask the
        main window to open the matching Equipment console group.
        """
        if not self._can_configure():
            QMessageBox.information(
                self, "Permission",
                "Operator account cannot change channel parameters.\n"
                "Ask the supervisor to grant this permission.")
            return
        if key in self.channels:
            self.config_requested.emit(key)

    def set_channel_params(self, key, params, replace=False):
        """Programmatic parameter set (used by tests / config loading).
        Also syncs the row's inline fields.

        ``replace=True`` is for a complete station snapshot: a blank
        Equipment field must clear the previous tab value, not silently
        keep it through a merge.
        """
        channel = self.channels[key]
        incoming = {k: v for k, v in (params or {}).items()
                    if not (channel["kind"] == "serial" and k == "port")
                    and not (channel["kind"] == "ssh" and k == "password")}
        merged = dict(incoming) if replace else \
            {**channel["params"], **incoming}
        if channel["kind"] == "serial":
            merged.pop("port", None)
        if channel["kind"] == "ssh":
            merged.pop("password", None)
        channel["params"] = merged
        channel["row"].update_params(merged, replace=replace)
        self.channels_changed.emit()

    def _on_row_params_changed(self, key):
        """An inline field in the row changed: merge into channel params."""
        if not self._can_configure():
            return
        row = self.channels[key]["row"]
        partial = row.get_inline_params()
        self.channels[key]["params"].update(partial)
        self.channels_changed.emit()

    # ------------------------------------------------------- YAML channels
    def station_channels(self):
        """Every channel in row order -> the station 'console' entries
        (name + kind + connection parameters)."""
        return [
            {"name": ch["label"], "kind": ch["kind"],
             "params": {k: v for k, v in ch["params"].items()
                        if not (ch["kind"] == "serial" and k == "port")
                        and not (ch["kind"] == "ssh" and k == "password")}}
            for ch in self.channels.values()
        ]

    def yaml_channels(self, names_only=False):
        """The project 'console' section: only the channels selected by
        the loaded YAML (all five when no project section was loaded).

        The tab set is fixed; a project section names which tabs
        auto-connect for this run.  Ports / credentials still stay in
        the station file (M186 C).
        """
        keys = (self._yaml_channel_keys
                if self._yaml_channel_keys is not None
                else list(self.channels))
        if names_only:
            return [{"name": self.channels[k]["label"],
                     "kind": self.channels[k]["kind"]}
                    for k in keys if k in self.channels]
        entries = []
        for key in keys:
            ch = self.channels.get(key)
            if ch is None:
                continue
            entries.append({
                "kind": ch["kind"],
                "params": {k: v for k, v in ch["params"].items()
                           if not (ch["kind"] == "serial" and k == "port")
                           and not (ch["kind"] == "ssh"
                                    and k == "password")},
            })
        return entries

    def apply_station_channels(self, channels):
        """M186 B: apply the station console channels at startup.

        A channel whose name already exists gets its params set; a name
        not present yet is added by kind.  Station ports are the truth
        at startup - a project snapshot never overrides them.
        """
        for entry in channels or []:
            if not isinstance(entry, dict):
                continue
            name = str(entry.get("name") or "")
            if not name:
                continue
            kind = str(entry.get("kind") or "serial")
            params = dict(entry.get("params") or {})
            key = None
            for k, ch in self.channels.items():
                if ch["label"] == name:
                    key = k
                    break
            if key is None:
                if kind == "serial":
                    key = self.add_serial()
                elif kind == "ssh":
                    key = self.add_ssh()
            if not key:
                continue
            self.set_channel_params(key, params, replace=True)

    def _channel_key_by_name(self, name):
        """The key of a channel whose label equals ``name``, else None."""
        for key, ch in self.channels.items():
            if ch["label"] == name:
                return key
        return None

    def _channel_key(self, name, kind):
        """An existing channel by name, else a new one of ``kind``."""
        key = self._channel_key_by_name(name)
        if key is not None:
            return key
        if kind == "serial":
            return self.add_serial()
        if kind == "ssh":
            return self.add_ssh()
        return None

    def apply_yaml_channels(self, entries, station_channels=None):
        """Apply the YAML 'console' section and remember the channel keys
        for the pre-FCT auto connect.  Returns the YAML channel keys.

        When an entry carries a ``name`` (and ``station_channels`` is
        supplied) the channel resolves through the station by name - a
        name missing from the station keeps the local defaults and emits
        a ``console.missing.<NAME>`` warning.  Legacy entries without a
        ``name`` keep the original kind-order reuse path, byte-for-byte.
        """
        reuse = {"serial": [], "ssh": []}
        for key, ch in self.channels.items():
            reuse[ch["kind"]].append(key)
        keys = []
        si = ss = 0
        for entry in entries or []:
            if not isinstance(entry, dict):
                continue
            name = str(entry.get("name") or "")
            if name and station_channels is not None:
                station = next(
                    (c for c in station_channels
                     if isinstance(c, dict) and c.get("name") == name),
                    None)
                kind = str(entry.get("kind")
                           or (station or {}).get("kind")
                           or "serial")
                key = self._channel_key(name, kind)
                if key is None:
                    self.console_log.emit(
                        f"console.missing.{name}: no free station tab for "
                        f"console channel {name}")
                    continue
                if station is None:
                    self.console_log.emit(
                        f"console.missing.{name}: console channel {name} "
                        "is not defined on this station")
                else:
                    self.set_channel_params(
                        key, station.get("params") or {})
                keys.append(key)
                continue
            kind = str(entry.get("kind", "serial"))
            key = None
            if kind == "serial":
                if si < len(reuse["serial"]):
                    key = reuse["serial"][si]
                si += 1
                key = key or self.add_serial()
            elif kind == "ssh":
                if ss < len(reuse["ssh"]):
                    key = reuse["ssh"][ss]
                ss += 1
                key = key or self.add_ssh()
            else:
                continue
            if not key:
                continue  # e.g. a 5th serial channel -> capacity cap
            self.set_channel_params(key, entry.get("params") or {})
            keys.append(key)
        self._yaml_channel_keys = keys
        return keys

    def yaml_channel_keys(self):
        """Keys of the channels defined by the loaded YAML 'console'
        section; None when no console section was loaded."""
        return (None if self._yaml_channel_keys is None
                else list(self._yaml_channel_keys))

    def channel_connected(self, key):
        """True when the channel has an established connection
        (connection_changed(True) received), not merely a worker
        thread that is still starting up / already failing."""
        ch = self.channels.get(key)
        return bool(ch and ch.get("connected"))

    def channel_endpoint(self, key):
        """Configured endpoint of a channel ('' when not configured)."""
        ch = self.channels.get(key)
        return self._endpoint(ch) if ch else ""

    # ------------------------------------------------- port enumeration
    def _enumerate_ports(self):
        """One passive enumeration pass; never opens / closes a port."""
        excluded = set(self._open_ports)
        self._port_entries = [
            (p.device, f"{p.device}  -  {p.description}")
            for p in list_ports.comports()
            if p.device and p.device not in excluded
        ]
        return list(self._port_entries)

    def refresh_ports(self):
        """Refresh near the active SER combo: one enumeration, all four
        SER tabs share it."""
        entries = self._enumerate_ports()
        for key, channel in self.channels.items():
            combo = channel.get("port_combo")
            if combo is None:
                continue
            current = str(channel.get("runtime_port") or "")
            owner = self._open_ports.get(current)
            own_open = bool(current and owner == key)
            if owner is not None and owner != key:
                # another MTK tab owns this port: hide it here
                current = ""
            combo.blockSignals(True)
            combo.clear()
            for device, label in entries:
                combo.addItem(label, device)
            if current:
                idx = combo.findData(current)
                if idx >= 0:
                    combo.setCurrentIndex(idx)
                else:
                    combo.setCurrentIndex(-1)
            else:
                combo.setCurrentIndex(-1)
            combo.blockSignals(False)
            status = channel.get("port_status")
            if status is not None:
                if own_open:
                    # ID 6: an MTK-held port is never an option in the
                    # list; show the active port as read-only status.
                    status.setText(f"{current} (open)")
                    status.setToolTip(
                        f"{current} is held by this MTK tab; Refresh "
                        "never re-adds it to the port list.")
                    status.show()
                    combo.hide()
                else:
                    status.hide()
                    combo.show()
        return entries

    def _on_port_selected(self, key):
        channel = self.channels.get(key) or {}
        combo = channel.get("port_combo")
        if combo is None:
            return
        device = str(combo.currentData() or "")
        channel["runtime_port"] = device
        if device:
            self._save_selected_port(key, device)
        self._refresh_actions()

    def focus_channel(self, key):
        """Bring one fixed Console tab to the front (Go to Console)."""
        channel = self.channels.get(key)
        if channel is None:
            return False
        self._tabs.setCurrentWidget(channel["tab_page"])
        combo = channel.get("port_combo")
        if combo is not None:
            combo.setFocus()
        return True

    def missing_serial_ports(self, keys=None):
        """Keys of serial tabs with no runtime port selected."""
        selected = list(keys) if keys is not None else [
            k for k, ch in self.channels.items() if ch["kind"] == "serial"]
        return [k for k in selected
                if k in self.channels and self.channels[k]["kind"] == "serial"
                and not str(self.channels[k].get("runtime_port") or "")]

    # ------------------------------------------------------------ open/close
    def open_channel(self, key):
        channel = self.channels.get(key)
        if not channel:
            return
        if channel["worker"] and channel["worker"].isRunning():
            return

        # The hidden row still owns baud / framing; the COM port is
        # runtime-only and is never read from station params or YAML.
        partial = channel["row"].get_inline_params()
        channel["params"].update(partial)

        if not self.virtual_mode:
            if channel["kind"] == "serial":
                port = str(channel.get("runtime_port") or "")
                if not port:
                    QMessageBox.warning(
                        self, "Console Port Not Selected",
                        "Select a COM port for this SER tab first.\n\n"
                        "The list is enumerated live from this computer.")
                    combo = channel.get("port_combo")
                    if combo is not None:
                        combo.setFocus()
                    return
            elif (channel["kind"] == "ssh"
                    and not channel["params"].get("host")):
                self.configure_channel(key)
                if not channel["params"].get("host"):
                    return

        if self.virtual_mode:
            # Virtual mode: simulated connection, no real hardware needed.
            # Serial channels get a configurable simulated DUT (boot log,
            # shell prompt, rule-based command replies); SSH keeps the
            # plain idle banner connection.
            p = channel["params"]
            if channel["kind"] == "serial":
                detail = (f"{channel.get('runtime_port') or 'virtual-serial'} "
                          f"@ {p.get('baudrate') or 115200}")
                worker = VirtualDutWorker(load_dut_profile(), detail)
            else:
                detail = (f"{p.get('username') or 'user'}"
                          f"@{p.get('host') or 'virtual-host'}")
                worker = VirtualWorker(detail)
        elif channel["kind"] == "serial":
            p = {**channel["params"],
                 "port": str(channel.get("runtime_port") or "")}
            try:
                worker = SerialWorker(
                    port=p["port"],
                    baudrate=p["baudrate"],
                    bytesize=BYTESIZE_MAP[p["bytesize_key"]],
                    parity=PARITY_MAP[p["parity_key"]],
                    stopbits=STOPBITS_MAP[p["stopbits_key"]],
                    flow_control=p["flow_control"],
                )
            except Exception as exc:      # noqa: BLE001 - operator-facing
                channel["console"].append_message(
                    "SYS", f"Failed to open serial port: {exc}",
                    color=self.theme["err"])
                QMessageBox.warning(
                    self, "Serial Port Error",
                    f"Could not open {p['port']}.\n\n{exc}\n\n"
                    "Another application may already own this port.")
                return
            self._open_ports[p["port"]] = key
        else:
            p = channel["params"]
            password = str(p.get("password") or "")
            if not password:
                ref = str(p.get("credential_ref")
                          or f"station_ssh_{key}")
                try:
                    from ..engine.credentials import get_credential
                    password, warning = get_credential(ref)
                except Exception as exc:      # noqa: BLE001
                    QMessageBox.warning(
                        self, "SSH Credential",
                        f"No SSH credential for {ref}.\n\n{exc}\n\n"
                        "Set it in Equipment > Console Configuration "
                        "or export MTK_CRED_... in the environment.")
                    return
                if warning:
                    channel["console"].append_message(
                        "SYS", warning, color=self.theme["err"])
            worker = SshWorker(
                host=p["host"], port=p["port"],
                username=p["username"], password=password)

        worker.data_received.connect(
            lambda data, k=key: self.on_data(k, data))
        worker.error_occurred.connect(
            lambda msg, k=key: self._on_worker_error(k, msg))
        worker.connection_changed.connect(
            lambda ok, k=key: self.on_connection_changed(k, ok))
        channel["worker"] = worker
        worker.start()
        self.refresh_ports()
        self._refresh_actions()

    def _on_worker_error(self, key, msg):
        channel = self.channels.get(key)
        self._release_port(key)
        if channel is not None and _console_alive(channel["console"]):
            channel["console"].append_message(
                "SYS", msg, color=self.theme["err"])
            QMessageBox.warning(
                self, "Serial Port Error", str(msg))

    def _release_port(self, key):
        for device, owner in list(self._open_ports.items()):
            if owner == key:
                del self._open_ports[device]
        self.refresh_ports()

    def close_channel(self, key):
        channel = self.channels.get(key)
        if channel and channel["worker"]:
            channel["worker"].stop()
        self._release_port(key)
        self._refresh_actions()

    def close_all_channels(self):
        """Disconnect every channel (called on application exit)."""
        for key in list(self.channels):
            self.close_channel(key)

    def clear_channels(self, keep_station=False):
        """Remove channels.

        ``keep_station=True`` is the project-unload path: the five
        station tabs stay available (with empty logs) because the
        Equipment page - not a project YAML - owns the tab set.
        """
        station_keys = {f"ser{n}" for n in range(1, MAX_SERIAL + 1)}
        station_keys.add("ssh1")
        for key in list(self.channels):
            if keep_station and key in station_keys:
                channel = self.channels[key]
                channel["console"].clear_all()
                self.close_channel(key)
                channel["connected"] = False
                self._refresh_actions()
                continue
            self.remove_channel(key)
        self._yaml_channel_keys = None

    def clear_project_channels(self):
        """Project switch: keep the station tabs, drop the project's
        YAML channel selection and clear the visible logs."""
        self.clear_channels(keep_station=True)

    def on_connection_changed(self, key, connected):
        channel = self.channels.get(key)
        if channel is None:  # removed while a queued signal was in flight
            return
        channel["connected"] = bool(connected)
        if not connected:
            self._release_port(key)
        if not _console_alive(channel["console"]):
            return  # widgets gone (app shutdown): state only, no UI
        if connected:
            p = channel["params"]
            if channel["kind"] == "serial":
                detail = (f"{channel.get('runtime_port') or '?'} "
                          f"@ {p['baudrate']}")
            else:
                detail = f"{p['username']}@{p['host']}:{p['port']}"
            channel["console"].append_message(
                "SYS", f"Connected {detail}", color=self.theme["sys"])
        else:
            channel["console"].append_message(
                "SYS", "Channel disconnected", color=self.theme["sys"])
        channel["row"].set_connected(connected)
        # M76/D6: the inline view is visible exactly while connected
        inline = channel.get("inline")
        if inline is not None:
            inline.setVisible(bool(connected))
        self._refresh_actions()
        self.connection_changed.emit()

    # ------------------------------------------------------------ RX data
    def on_data(self, key, data):
        channel = self.channels.get(key)
        if channel is None:  # removed while a queued signal was in flight
            return
        if not _console_alive(channel["console"]):
            return  # widgets gone (app shutdown): drop the queued bytes
        channel["read_buffer"].extend(data)
        channel["stats"][1] += len(data)
        channel["row"].update_counts(channel["stats"][0],
                                     channel["stats"][1])
        inline = channel.get("inline")
        if inline is not None:
            inline.append_rx(data)
        console = channel["console"]
        if console.check_hex.isChecked():
            text = " ".join(f"{b:02X}" for b in data)
            console.append_message("RX", text, color=self.theme["rx"])
        else:
            console.append_rx("RX", data)

    # ------------------------------------------------------------ sending
    def _send_inline(self, key, text):
        """M76/D6: the inline input line of one connected channel."""
        if not str(text or "").strip():
            return
        self.handle_send(key, str(text), False, "crlf")
        channel = self.channels.get(key)
        if channel is not None:
            inline = channel.get("inline")
            if inline is not None:
                inline.append_tx(str(text))
        self.console_log.emit(f"console send: {text!r}")

    @staticmethod
    def ending_bytes(ending) -> bytes:
        """Line ending selector -> payload suffix.

        Accepts the explicit modes ("crlf" / "lf" / "") and the legacy
        bool (True = CR+LF, False = none) used by older callers."""
        if isinstance(ending, bool):
            return b"\r\n" if ending else b""
        return {"crlf": b"\r\n", "lf": b"\n"}.get(str(ending or ""), b"")

    @staticmethod
    def encode_payload(text, hex_mode, crlf):
        if hex_mode:
            cleaned = (text.replace(" ", "").replace(",", "")
                           .replace("0x", "").replace("\n", ""))
            return bytes.fromhex(cleaned)
        payload = text.encode("utf-8")
        payload += MultiConsoleWidget.ending_bytes(crlf)
        return payload

    def handle_send(self, key, text, hex_mode, crlf):
        """Send a payload on a specific channel (key) and mirror the
        send into the Event Log (``console_log``)."""
        try:
            payload = self.encode_payload(text, hex_mode, crlf)
        except ValueError:
            QMessageBox.warning(
                self, "Invalid HEX",
                'Invalid HEX input. Use a format such as "41 54 0D 0A".')
            return

        if hex_mode:
            shown = " ".join(f"{b:02X}" for b in payload)
        else:
            suffix = {b"\r\n": "\\r\\n", b"\n": "\\n"}.get(
                MultiConsoleWidget.ending_bytes(crlf), "")
            shown = text + suffix
        self._write_to_channel(key, payload, shown)
        channel = self.channels.get(key)
        if (channel and channel["worker"]
                and channel["worker"].isRunning()):
            channel["console_window"].send_panel.commit_sent(text)
        self.console_log.emit(f"console send: {text!r}")

    def _write_to_channel(self, key, payload, shown):
        """Send a payload on a channel and show the TX line; updates
        per-row counters."""
        channel = self.channels[key]
        worker = channel["worker"]
        if not worker or not worker.isRunning():
            channel["console"].append_message(
                "SYS", "Channel not connected; data not sent.",
                color=self.theme["sys"])
            return
        n = worker.write(payload)
        if n >= 0:
            channel["stats"][0] += n
            channel["row"].update_counts(channel["stats"][0],
                                         channel["stats"][1])
            channel["console"].append_message(
                "TX", shown, color=self.theme["tx"])

    def write_to_channel(self, key, payload):
        """Programmatic write for FCT tests: silent (no shown text),
        updates stats only. No-op when the channel is offline."""
        channel = self.channels.get(key)
        if not channel:
            return
        worker = channel["worker"]
        if not worker or not worker.isRunning():
            return
        n = worker.write(payload)
        if n >= 0:
            channel["stats"][0] += n
            channel["row"].update_counts(channel["stats"][0],
                                         channel["stats"][1])

    # --------------------------------------------------------- read buffer
    def get_read_buffer(self, key):
        """Bytes accumulated on RX (for FCT console tests to search)."""
        channel = self.channels.get(key)
        return bytes(channel["read_buffer"]) if channel else b""

    def set_channel_baud(self, key, baudrate):
        """Reconfigure an open channel's link speed (FCT deploy).
        Returns True when the worker accepted the new baud."""
        channel = self.channels.get(key)
        if not channel:
            return False
        worker = channel["worker"]
        if not worker or not worker.isRunning():
            return False
        return bool(worker.set_baudrate(baudrate))

    def clear_read_buffer(self, key):
        channel = self.channels.get(key)
        if channel:
            channel["read_buffer"].clear()

    def _show_console(self, key):
        """Bring a channel's console to the front (its tab, or its
        floated window when detached)."""
        channel = self.channels.get(key)
        if not channel:
            return
        win = self._float_win.get(key)
        if win is not None:
            win.show()
            win.raise_()
            win.activateWindow()
            return
        tab_page = channel.get("tab_page")
        if tab_page is not None:
            self._tabs.setCurrentWidget(tab_page)

    # --------------------------------------------- float / dock a console
    def _float_console(self, key):
        """Reparent a channel's whole console (ConsoleWindow) into a
        top-level window; the vacated tab shows a placeholder.  The run
        engine keeps writing into the same ConsoleWidget object."""
        if self._float_win.get(key) is not None:
            return
        channel = self.channels.get(key)
        if not channel:
            return
        console_window = channel["console_window"]
        tab_page = channel["tab_page"]
        tab_layout = tab_page.layout()

        win = _FloatedHost(
            f"{channel['label']} Console",
            lambda k=key: self._dock_console(k))
        root = QVBoxLayout(win)
        bar = QHBoxLayout()
        btn_dock = QPushButton("Dock back")
        btn_dock.clicked.connect(lambda k=key: self._dock_console(k))
        bar.addWidget(btn_dock)
        bar.addStretch(1)
        root.addLayout(bar)

        idx = tab_layout.indexOf(console_window)
        if idx >= 0:
            tab_layout.removeWidget(console_window)
        console_window.setParent(win)
        root.addWidget(console_window, 1)

        placeholder = QLabel(
            f"{channel['label']} console floated — Dock back to return")
        placeholder.setObjectName("muted")
        placeholder.setAlignment(Qt.AlignmentFlag.AlignCenter)
        tab_layout.addWidget(placeholder, 1)
        channel["placeholder"] = placeholder

        settings = QSettings(APP_ORG, APP_NAME)
        geometry = settings.value(
            f"{console_window._settings_key}/float_geometry")
        if geometry is not None:
            win.restoreGeometry(geometry)

        self._float_win[key] = win
        win.show()
        win.raise_()
        win.activateWindow()

    def _dock_console(self, key):
        """Re-insert a floated console into its tab and close the
        window (never orphans the console)."""
        win = self._float_win.get(key)
        if win is None:
            return
        channel = self.channels.get(key)
        if channel is None:
            self._float_win[key] = None
            win.close()
            win.deleteLater()
            return
        console_window = channel["console_window"]
        tab_page = channel["tab_page"]
        tab_layout = tab_page.layout()
        placeholder = channel.get("placeholder")
        if placeholder is not None:
            tab_layout.removeWidget(placeholder)
            placeholder.deleteLater()
            channel["placeholder"] = None
        win.layout().removeWidget(console_window)
        console_window.setParent(tab_page)
        tab_layout.addWidget(console_window, 1)
        settings = QSettings(APP_ORG, APP_NAME)
        settings.setValue(f"{console_window._settings_key}/float_geometry",
                          win.saveGeometry())
        self._float_win[key] = None
        win.close()
        win.deleteLater()

    # ------------------------------------------------------------ theme
    def set_background(self, color):
        """Set the background color (and matching theme) on every
        console and ConsoleWindow."""
        if isinstance(color, QColor):
            color = color.name()
        self.bg_color = color
        self.theme = THEMES[theme_for(color)]
        for channel in self.channels.values():
            channel["console"].set_background(color)
            channel["console_window"].set_background(color)
