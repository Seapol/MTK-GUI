# -*- coding: utf-8 -*-
"""v2 node 04 Equipment Config — Qt panel (launcher + seven module dialogs).

M131: the old seven-tab strip packed six checkbox rows and a wide table
into one page and left most of the node dialog empty, so the module pages
now live behind seven large tiles.  ``Instruments`` gates the other six:
until the availability check has run the remaining tiles stay grey and
cannot be opened.

The panel still exposes ``validate()`` so the wizard can block
``[Next: 05 >]`` on the completeness gate (§9).
"""
from __future__ import annotations

import re

from PySide6.QtCore import QRect, QSignalBlocker, Qt, Signal
from PySide6.QtGui import QBrush, QColor
from PySide6.QtWidgets import (
    QAbstractItemView,
    QAbstractScrollArea,
    QAbstractSpinBox,
    QApplication,
    QButtonGroup,
    QCheckBox,
    QComboBox,
    QDialog,
    QDialogButtonBox,
    QDoubleSpinBox,
    QFormLayout,
    QFrame,
    QGridLayout,
    QGroupBox,
    QHBoxLayout,
    QHeaderView,
    QLabel,
    QLineEdit,
    QPushButton,
    QRadioButton,
    QSizePolicy,
    QSpinBox,
    QTableWidget,
    QTableWidgetItem,
    QVBoxLayout,
    QWidget,
)

from mtkgui.gui.yamlbuild.dialog_layout import hint
from mtkgui.gui.yamlbuild.equipment_config import (
    COUNTER_MAX_HZ, DEFAULT_PROMPT_OFF, DEFAULT_PROMPT_ON, FIXTURE_SIGNALS,
    FIXTURE_TYPE_ATE, INSTRUMENT_KEYS, INSTRUMENT_LABEL,
    INSTRUMENT_PARENT, RESOURCE_COUNTER,
    RESOURCE_TOTALIZER, SOURCE_ADAPTER, SOURCE_PSU, VOLTAGE_TOLERANCE_PCT,
    ClockRow, EquipmentConfig, PowerRow,
    POWER_INPUT_LABELS, PowerInputWay, adapter_prompt, detect_power_inputs,
    strongest_way,
    RailRow, capacity_line, clock_limits_hz, map_clock_resource,
    looks_like_component_description, power_point_channel,
    power_voltage_window, r_gnd_threshold,
    rail_ai_channel, validate)

TABS_LOCKED_TEXT = "Run an instrument check first (Instruments)"

#: M167: the 80 offered DAQM908A points (node-04 spelling)
POWER_CHANNELS: tuple[str, ...] = tuple(
    power_point_channel(index) for index in range(1, 81))

#: M167: the AI pool offered in the rails combo
AI_CHANNELS: tuple[str, ...] = tuple(
    rail_ai_channel(index) for index in range(1, 13))

#: M167: edit-error paint
_ERROR_BRUSH = QBrush(QColor("#fdecea"))


def _ai_number(channel) -> int | None:
    """The 1-based AI number of ``U2355A AI01`` (None for other text)."""
    text = str(channel or "").strip()
    prefix = "U2355A AI"
    if not text.startswith(prefix):
        return None
    digits = text[len(prefix):]
    return int(digits) if digits.isdigit() else None


def _positive_from(text) -> float | None:
    """The first positive number of a parse rule ("> 10" -> 10.0)."""
    match = re.search(r"(\d+(?:\.\d+)?)", str(text or ""))
    if not match:
        return None
    value = float(match.group(1))
    return value if value > 0 else None


def _wrapped_height(label: QLabel, width: int) -> int:
    """The height a word-wrapped label needs at *width* (+ padding)."""
    rect = label.fontMetrics().boundingRect(
        QRect(0, 0, max(80, int(width)), 10_000),
        Qt.TextFlag.TextWordWrap, label.text() or " ")
    return rect.height() + 8


def dialog_clipping(dlg) -> list:
    """Visible widgets squeezed below their own size hints (M168).

    A correctly sized dialog returns ``[]``: the window is at least its
    layout minimum and every visible widget owns at least
    ``max(sizeHint, minimumSizeHint)`` (a word-wrapped label is measured
    at the width it actually got, since QLabel's sizeHint is width-blind
    for wrapped text).  Scroll-area internals (table viewports, bars,
    headers) and the line edits of spin boxes / combos follow their own
    host widget and are skipped.
    """
    clipped: list = []
    if dlg is None:
        return clipped
    layout = dlg.layout()
    if layout is not None:
        need = max(layout.sizeHint().height(),
                   layout.minimumSize().height())
        if dlg.height() < need:
            clipped.append(dlg)
    for child in dlg.findChildren(QWidget):
        if child is dlg or child.isWindow() or not child.isVisible():
            continue
        parent = child.parentWidget()
        inside_host = False
        while parent is not None and parent is not dlg:
            if isinstance(parent, QAbstractScrollArea):
                inside_host = True
                break
            parent = parent.parentWidget()
        if inside_host:
            continue
        if isinstance(child.parentWidget(), (QAbstractSpinBox, QComboBox)):
            # a spin box / combo line edit follows its host widget
            continue
        if isinstance(child, QLabel) and child.wordWrap():
            # QLabel.sizeHint is width-blind for wrapped text; the real
            # need is the wrapped height at the width it actually got
            need = max(child.minimumSizeHint().height(),
                       child.heightForWidth(child.width()))
        else:
            need = max(child.sizeHint().height(),
                       child.minimumSizeHint().height())
        if need > 0 and child.height() < need:
            clipped.append(child)
    return clipped


#: key, tile title, one-line purpose, dialog width, dialog height
MODULES: tuple[tuple[str, str, str, int, int], ...] = (
    ("instruments", "Instruments",
     "Rack inventory: what is installed, how much capacity is left and "
     "whether every instrument answers.", 760, 470),
    ("power", "Power On/Off DUT",
     "Main input source, current limit, fixture relay and the two operator "
     "prompts.", 1180, 880),
    ("rgnd", "R-GND & Voltage",
     "80-point two-wire R-GND, then the rail voltage window per net.", 1180, 620),
    ("clock", "Clock",
     "Single-ended clock nets with ppm tolerance and counter resource.", 1180, 600),
    ("rails", "Power Rails",
     "Up-sequence capture: sample rate, window and arm lead (record-only).",
     1180, 520),
    ("fixture", "Fixture (ATE)",
     "Probe ports and the control signals the fixture exposes.", 720, 450),
    ("periph", "Peripherals",
     "Bench peripherals the flow may use: Wi-Fi, Bluetooth, router, console.",
     700, 440),
)


_TILE_QSS = "QPushButton#moduleTile {{ min-height: {h}px; }}"
_TILE_DIM_QSS = (" #tileTitle, #tileSub, #tileBadge {{ color: #6b7280; }}")

#: M158b: the four station peripherals node 04 mirrors (exact labels).
PERIPHERAL_LABELS = (
    ("wifi", "Wi-Fi (Host PC Wi-Fi adapter)"),
    ("bt", "Bluetooth (Host PC Bluetooth adapter)"),
    ("router", "Router (bench router)"),
    ("dut_console", "DUT serial console (USB on Host PC)"),
)
#: short forms for the tile badge line
_PERIPHERAL_SHORT = {"wifi": "Wi-Fi", "bt": "Bluetooth",
                     "router": "Router", "dut_console": "Console"}


class ModuleTile(QPushButton):
    """A large clickable card: bold title, badge, muted two-line status."""

    TILE_HEIGHT = 104

    def __init__(self, title: str, subtitle: str,
                 parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.setObjectName("moduleTile")
        self.setCursor(Qt.CursorShape.PointingHandCursor)
        self.setMinimumHeight(self.TILE_HEIGHT)
        # a widget-level min-height wins over an app-level button style
        # (the legacy Light QSS pins QPushButton to 26 px + padding)
        self._restyle(False)
        self.setSizePolicy(QSizePolicy.Policy.Expanding,
                           QSizePolicy.Policy.Fixed)
        lay = QVBoxLayout(self)
        lay.setContentsMargins(18, 14, 18, 14)
        lay.setSpacing(6)

        row = QHBoxLayout()
        row.setSpacing(10)
        self.lbl_title = QLabel(title, self)
        self.lbl_title.setObjectName("tileTitle")
        self.badge = QLabel("", self)
        self.badge.setObjectName("tileBadge")
        self.badge.setAlignment(
            Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter)
        for child in (self.lbl_title, self.badge):
            child.setAttribute(
                Qt.WidgetAttribute.WA_TransparentForMouseEvents, True)
        row.addWidget(self.lbl_title, 1)
        row.addWidget(self.badge, 0)
        lay.addLayout(row)

        self.lbl_sub = QLabel(subtitle, self)
        self.lbl_sub.setObjectName("tileSub")
        self.lbl_sub.setWordWrap(True)
        self.lbl_sub.setAttribute(
            Qt.WidgetAttribute.WA_TransparentForMouseEvents, True)
        lay.addWidget(self.lbl_sub)
        lay.addStretch(1)

    def set_status(self, badge: str, subtitle: str,
                   tone: str = "muted") -> None:
        """Badge text carries the state; the subtitle carries the numbers."""
        self.badge.setText(badge)
        self.badge.setProperty("tone", tone)
        self.badge.style().unpolish(self.badge)
        self.badge.style().polish(self.badge)
        self.lbl_sub.setText(subtitle)

    def _restyle(self, dim: bool) -> None:
        sheet = _TILE_QSS.format(h=self.TILE_HEIGHT)
        if dim:
            sheet += _TILE_DIM_QSS
        self.setStyleSheet(sheet)

    def setEnabled(self, enabled: bool) -> None:  # noqa: N802 (Qt naming)
        super().setEnabled(enabled)
        # child labels do not inherit the disabled palette - dim them here
        self._restyle(not enabled)


class EquipmentConfigPanel(QWidget):
    """Node 04: tile launcher, Instruments gates the rest."""

    content_changed = Signal()
    #: M158b: the fixture / peripheral pages ask for the Equipment tab.
    equipment_page_requested = Signal()

    def __init__(self, parent: QWidget | None = None,
                 equipment_provider=None) -> None:
        super().__init__(parent)
        self._config = EquipmentConfig()
        self._dialogs: dict[str, QDialog] = {}
        #: M158a: callable returning the Equipment-page node (None = the
        #: panel runs standalone and falls back to its own config).
        self.equipment_provider = equipment_provider
        #: M158a: the last Check availability result (read-only text).
        self._check_status: str = ""
        #: M167: seed provenance and the TBD lists shown in the footers
        self._rgnd_note: dict[str, str] = {}
        self._tbd_power: set[str] = set()
        self._tbd_clock: set[str] = set()
        self._tbd_rails: set[str] = set()
        #: M171: the node-02 testable nets + BOM the input ways detect from
        self._power_testable: dict = {}
        self._power_bom_file: str = ""
        #: M172: the ingested drawing (text SPF members / pin types, or
        #: the PDF name index) behind the input-rail evidence
        self._power_spf: dict = {}
        #: M174: net -> NET member tokens (netlist-only inlets)
        self._power_net_members: dict = {}
        self._bom_library_cache: dict | None = None

        root = QVBoxLayout(self)
        root.setContentsMargins(0, 0, 0, 0)
        root.setSpacing(10)

        self.lbl_intro = QLabel(
            "Plan view: assign instrument channels here. Physical ports, "
            "addresses and connection status live on the Equipment page - "
            "click a card to configure that module.")
        self.lbl_intro.setObjectName("muted")
        self.lbl_intro.setWordWrap(True)
        root.addWidget(self.lbl_intro)

        self.setMinimumWidth(980)   # two comfortable card columns
        self.setMinimumHeight(540)  # four card rows, no inner scrollbar
        grid = QGridLayout()
        grid.setHorizontalSpacing(12)
        grid.setVerticalSpacing(12)
        # tiles first: a page handler may call refresh_tiles() while the
        # pages are still being built (M131 regression)
        self.tiles: dict[str, ModuleTile] = {}
        for key, title, blurb, _w, _h in MODULES:
            tile = ModuleTile(title, blurb, self)
            tile.clicked.connect(lambda _=False, k=key: self.open_module(k))
            self.tiles[key] = tile
        self._pages: dict[str, QWidget] = {
            "instruments": self._build_instruments_page(),
            "power": self._build_power_page(),
            "rgnd": self._build_rgnd_page(),
            "clock": self._build_clock_page(),
            "rails": self._build_rails_page(),
            "fixture": self._build_fixture_page(),
            "periph": self._build_peripherals_page(),
        }
        for index, (key, _title, _blurb, _w, _h) in enumerate(MODULES):
            tile = self.tiles[key]
            tile.setMinimumWidth(640 if key == "instruments" else 320)
            # Instruments is the wide banner, the rest form a 2 x 3 grid
            if key == "instruments":
                grid.addWidget(tile, 0, 0, 1, 2)
            else:
                slot = index - 1
                grid.addWidget(tile, 1 + slot // 2, slot % 2)
        # M157: Instruments gates the other six - keep that visible now
        # that a tile is a card (no accent fill), via the `gate` property.
        self.tiles["instruments"].setProperty("gate", True)
        root.addLayout(grid)
        root.addStretch(1)

        self._sync_gating()
        self.refresh_tiles()

    # ------------------------------------------------------------- helpers
    def _changed(self) -> None:
        self.refresh_tiles()
        # M165: the rail caption follows the U2355A enable state
        if hasattr(self, "rails_table"):
            self._refresh_rails_table()
        self.content_changed.emit()
        self._sync_gating()

    def _sync_gating(self) -> None:
        """Every module but Instruments unlocks after the availability check."""
        for key, tile in self.tiles.items():
            if key == "instruments":
                continue
            tile.setEnabled(self._config.check_run)
            tile.setToolTip("" if self._config.check_run else TABS_LOCKED_TEXT)

    def _badge(self, key: str, text: str, tone: str) -> None:
        tile = self.tiles.get(key)
        if tile is not None:
            tile.set_status(text, tile.lbl_sub.text(), tone)

    def refresh_tiles(self) -> None:
        """Refresh tile text / capacity / the M176 PSU availability gate."""
        if hasattr(self, "src_psu"):
            self._apply_psu_availability()
        cfg = self._config
        if not self.tiles:
            return
        on = sum(1 for v in cfg.instruments.values() if v)
        if cfg.check_run:
            self.tiles["instruments"].set_status(
                "CHECKED",
                f"{on} instruments enabled · {self._check_status}",
                "ok")
        else:
            self.tiles["instruments"].set_status(
                "NOT CHECKED",
                f"{on} instruments enabled · availability check still pending",
                "warn")

        src = ("N5747A PSU" if cfg.source == SOURCE_PSU else "DUT adapter")
        psu = (f"{cfg.psu_voltage:g} V / {cfg.psu_current_limit:g} A"
               if cfg.source == SOURCE_PSU else "PSU not used")
        relay = ("relay on" if cfg.fixture.signals["relay"].enabled
                 else "relay off")
        self.tiles["power"].set_status(src, f"{psu} · {relay}", "muted")

        self.tiles["rgnd"].set_status(
            f"{len(cfg.power_rows)} NETS",
            "2-wire R-GND across 80 points, then the rail voltage window",
            "muted")

        self.tiles["clock"].set_status(
            f"{len(cfg.clock_rows)} CLOCKS",
            f"tolerance {self.ppm_spin.value()} ppm · gate "
            f"{self.gate_spin.value():g} s",
            "muted")

        self.tiles["rails"].set_status(
            "RECORD-ONLY",
            f"rate {cfg.rails.rate_hz} Hz · window {cfg.rails.window_ms} ms "
            f"· arm lead {cfg.rails.arm_lead_ms} ms · "
            f"{self._rails_caption()}",
            "muted")

        station = self._station()
        fixture = ("ATE" if cfg.fixture.type == FIXTURE_TYPE_ATE else "manual")
        sig_on = sum(1 for on in station["signals"].values() if on)
        ports = f"{station['port1'] or '-'} / {station['port2'] or '-'}"
        self.tiles["fixture"].set_status(
            fixture, f"ports {ports} · {sig_on} control signals on", "muted")

        names = [_PERIPHERAL_SHORT[key] for key, _label in PERIPHERAL_LABELS
                 if station["peripherals"].get(key)]
        self.tiles["periph"].set_status(
            f"{len(names)} ON",
            " · ".join(names) if names else "no bench peripheral selected",
            "muted")

        if not cfg.check_run:
            # a locked module says so instead of showing stale numbers
            for key in self.tiles:
                if key == "instruments":
                    continue
                self.tiles[key].set_status(
                    "LOCKED", "Run the availability check in Instruments first",
                    "muted")
        lbl_status = getattr(self, "lbl_psu_status", None)
        if lbl_status is not None:
            lbl_status.setText(self._check_status or "Not checked yet")
        self._refresh_mirrors()


    # ------------------------------------------------------------- dialogs
    def page(self, key: str) -> QWidget:
        return self._pages[key]

    def open_module(self, key: str) -> QDialog | None:
        """Open (or raise) the standalone dialog for one module."""
        if key != "instruments" and not self._config.check_run:
            return None
        dlg = self._dialogs.get(key)
        if dlg is None:
            dlg = self._make_dialog(key)
            self._dialogs[key] = dlg
        dlg.show()
        dlg.raise_()
        dlg.activateWindow()
        return dlg

    def _screen_geometry(self):
        """The screen the dialog opens on (tests replace this)."""
        screen = self.screen() or QApplication.primaryScreen()
        return screen.availableGeometry() if screen is not None \
            else QRect(0, 0, 1920, 1080)

    @staticmethod
    def _wrap_label(label: QLabel, width: int) -> QLabel:
        """M168: a wrapped label never gets squeezed below its text.

        The height is computed at a deliberately narrow width (the
        layout may hand the label less than the dialog's full width), so
        the reserved lines cover every real allocation."""
        label.setWordWrap(True)
        label.setMinimumHeight(
            _wrapped_height(label, min(int(width), 420)))
        return label

    def _hint(self, text: str, width: int) -> QLabel:
        """A node-04 hint label with the wrapped minimum height (M168)."""
        return self._wrap_label(hint(text, width), width - 32)

    def _make_dialog(self, key: str) -> QDialog:
        spec = next(m for m in MODULES if m[0] == key)
        _key, title, blurb, width, _height = spec
        # M168: a 1180 px table must still open on a 1280 px laptop
        width = min(int(width), int(self._screen_geometry().width() * 0.9))
        dlg = QDialog(self)
        dlg.setObjectName("moduleDialog")
        dlg.setWindowTitle(f"04 · Equipment Config · {title}")
        dlg.setSizeGripEnabled(True)

        lay = QVBoxLayout(dlg)
        lay.setContentsMargins(20, 18, 20, 16)
        lay.setSpacing(10)

        lbl_title = QLabel(title, dlg)
        lbl_title.setObjectName("dialogTitle")
        lay.addWidget(lbl_title)
        lay.addWidget(self._wrap_label(hint(blurb, width), width - 40))

        line = QFrame(dlg)
        line.setFrameShape(QFrame.Shape.HLine)
        line.setObjectName("dialogRule")
        lay.addWidget(line)

        lay.addWidget(self.page(key), 1)

        foot = QHBoxLayout()
        foot.addStretch(1)
        btn_close = QPushButton("Close", dlg)
        btn_close.setMinimumWidth(110)
        btn_close.setMinimumHeight(32)
        btn_close.clicked.connect(dlg.accept)
        foot.addWidget(btn_close)
        lay.addLayout(foot)

        # M168: size from the BUILT layout - reading the detached page
        # missed wrapped text and the grid, and the old min(..., 480)
        # cap let a dialog open 9 px short of its own minimum.
        lay.activate()
        hint_h = max(lay.sizeHint().height(), lay.minimumSize().height())
        dlg.resize(width, hint_h)
        dlg.setMinimumSize(min(width, 680), lay.minimumSize().height())
        return dlg

    # ------------------------------------------------------------- page 1
    def _build_instruments_page(self) -> QWidget:
        page = QWidget()
        lay = QVBoxLayout(page)
        lay.setContentsMargins(0, 0, 0, 0)
        lay.setSpacing(12)

        self._inst_boxes: dict[str, QCheckBox] = {}
        main = QGroupBox("DAQ973A mainframe", page)
        main_lay = QVBoxLayout(main)
        main_lay.setSpacing(6)
        for key, label, parent_key in (
                ("daq973a", "DAQ973A  mainframe", None),
                ("daqm908a_1", "DAQM908A #1  40 V/Ohm", "daq973a"),
                ("daqm908a_2", "DAQM908A #2  40 V/Ohm", "daq973a"),
                ("daqm907a", "DAQM907A  totalizer + 16 DIO", "daq973a")):
            box = QCheckBox(label, main)
            box.setChecked(self._config.instruments.get(key, True))
            if parent_key:
                box.setContentsMargins(26, 0, 0, 0)
            box.toggled.connect(
                lambda _=False, k=key: self._on_instrument(k))
            self._inst_boxes[key] = box
            main_lay.addWidget(box)
        lay.addWidget(main)

        other = QGroupBox("Other instruments", page)
        other_lay = QVBoxLayout(other)
        other_lay.setSpacing(6)
        for key, label in (("u2355a", INSTRUMENT_LABEL["u2355a"]),
                           ("n5747a", "N5747A  PSU 60 V / 12.5 A")):
            box = QCheckBox(label, other)
            box.setChecked(self._config.instruments.get(key, True))
            box.toggled.connect(
                lambda _=False, k=key: self._on_instrument(k))
            self._inst_boxes[key] = box
            other_lay.addWidget(box)
        lay.addWidget(other)

        card = QFrame(page)
        card.setObjectName("infoCard")
        card_lay = QVBoxLayout(card)
        card_lay.setContentsMargins(14, 10, 14, 10)
        lbl_cap_title = QLabel("Capacity", card)
        lbl_cap_title.setObjectName("muted")
        card_lay.addWidget(lbl_cap_title)
        self.lbl_capacity = self._wrap_label(
            QLabel(capacity_line(self._config.instruments), card), 640)
        card_lay.addWidget(self.lbl_capacity)
        lay.addWidget(card)

        lay.addStretch(1)
        self.btn_check = QPushButton("Check availability", page)
        self.btn_check.setObjectName("primary")
        self.btn_check.setMinimumHeight(44)
        self.btn_check.clicked.connect(self._on_check)
        lay.addWidget(self.btn_check)
        return page

    def _on_instrument(self, key: str) -> None:
        self._config.instruments[key] = self._inst_boxes[key].isChecked()
        # cascade: mainframe off -> children off and grey out
        if key == "daq973a" and not self._config.instruments["daq973a"]:
            for child in ("daqm908a_1", "daqm908a_2", "daqm907a"):
                self._inst_boxes[child].setChecked(False)
                self._config.instruments[child] = False
        # M176: the adapter no longer forces the PSU checkbox off - the
        # availability flag drives the source gate instead (removing the
        # two-way coupling let the adapter be a dead end).
        self.lbl_capacity.setText(capacity_line(self._config.instruments))
        self._changed()

    def _on_check(self) -> None:
        self._config.check_run = True
        self._check_status = self._probe_status()
        self._changed()

    def _equipment_node(self) -> dict:
        """The current Equipment-page node (empty when not wired)."""
        provider = self.equipment_provider
        if not callable(provider):
            return {}
        try:
            data = provider() or {}
        except Exception:                     # noqa: BLE001 - never crash
            return {}
        if isinstance(data, dict) and "equipment" in data:
            data = data.get("equipment") or {}
        return data if isinstance(data, dict) else {}

    def _station(self) -> dict:
        """M158b: the station mirror for fixture / peripherals.

        Reads ``port1`` / ``port2`` / the eight fixture signals / the
        four peripheral flags from the Equipment node and falls back to
        the plan config for anything the station node does not carry
        (standalone panel, older station files).
        """
        node = self._equipment_node()
        fixture = node.get("fixture") if isinstance(
            node.get("fixture"), dict) else {}
        periph = node.get("peripherals") if isinstance(
            node.get("peripherals"), dict) else {}
        signals_node = (fixture.get("signals")
                        if isinstance(fixture.get("signals"), dict) else {})
        port1 = str(fixture.get("port1")
                    or self._config.fixture.port1 or "")
        port2 = str(fixture.get("port2")
                    or self._config.fixture.port2 or "")

        def _flag(entry, default: bool) -> bool:
            if isinstance(entry, dict):
                return bool(entry.get("enabled", entry.get("declared",
                                                           default)))
            if isinstance(entry, bool):
                return entry
            if isinstance(entry, str):
                return entry.strip().lower() in (
                    "on", "true", "yes", "connected", "available")
            return default

        signals = {
            sig.key: _flag(signals_node.get(sig.key),
                           self._config.fixture.signals[sig.key].enabled)
            for sig in FIXTURE_SIGNALS}
        peripherals = {
            key: _flag(periph.get(key),
                       bool(getattr(self._config.peripherals, key, False)))
            for key, _label in PERIPHERAL_LABELS}
        return {"port1": port1, "port2": port2,
                "signals": signals, "peripherals": peripherals}

    def _refresh_mirrors(self) -> None:
        """Paint the read-only fixture / peripheral station mirrors."""
        station = self._station()
        if hasattr(self, "port1"):
            self.port1.setText(station["port1"] or "—")
            self.port2.setText(station["port2"] or "—")
            for sig in FIXTURE_SIGNALS:
                self.signal_states[sig.key].setText(
                    "on" if station["signals"].get(sig.key) else "off")
            for key, _label in PERIPHERAL_LABELS:
                self.periph_states[key].setText(
                    "on" if station["peripherals"].get(key) else "off")

    def _probe_status(self) -> str:
        """One read-only line from the availability check (never raises).

        Reads each enabled instrument's ``Status`` field from the
        Equipment page and keeps the tile / Status row truthful; without
        a provider (or on any error) it reports the local capacity plus
        ``not probed``.
        """
        try:
            node = self._equipment_node()
            if not node:
                return capacity_line(self._config.instruments) + \
                    " · not probed"
            enabled = [key for key, on in self._config.instruments.items()
                       if on]
            parts: list = []
            for key in enabled:
                entry = node.get(key) or {}
                fields = dict(entry.get("fields") or {}) \
                    if isinstance(entry, dict) else {}
                status = str(fields.get("Status") or "").strip()
                if status:
                    parts.append(
                        f"{INSTRUMENT_LABEL.get(key, key)} {status}")
            line = (f"{len(enabled)} of {len(self._config.instruments)} "
                    "instruments enabled")
            if parts:
                line += " · " + " · ".join(parts)
            else:
                line += " · no status reported"
            return line
        except Exception:                     # noqa: BLE001 - never crash
            return capacity_line(self._config.instruments) + \
                " · not probed"

    # ------------------------------------------------------------- page 2
    def _build_power_page(self) -> QWidget:
        page = QWidget()
        lay = QVBoxLayout(page)
        lay.setContentsMargins(0, 0, 0, 0)
        lay.setSpacing(12)

        src = QGroupBox("Main input source", page)
        src_lay = QVBoxLayout(src)
        src_lay.setSpacing(6)
        # M176: the rack PSU is optional - say it right at the group
        chip_row = QHBoxLayout()
        self.lbl_psu_unavailable = QLabel("PSU unavailable", src)
        self.lbl_psu_unavailable.setProperty("tone", "warning")
        self.lbl_psu_unavailable.setVisible(False)
        chip_row.addWidget(self.lbl_psu_unavailable)
        chip_row.addStretch(1)
        src_lay.addLayout(chip_row)
        self.lbl_psu_gate = self._hint(
            "Disabled — N5747A PSU not available on this station.", 640)
        self.lbl_psu_gate.setVisible(False)
        src_lay.addWidget(self.lbl_psu_gate)
        self.src_psu = QRadioButton("PSU N5747A", src)
        self.src_adapter = QRadioButton("External DC power adaptor", src)
        self.src_psu.toggled.connect(self._on_source)
        src_lay.addWidget(self.src_psu)
        src_lay.addWidget(self.src_adapter)
        # M158a: what the adapter route really means for the operator
        self.src_note = QLabel(
            "Power input is controlled by the external supply — plug the DUT in and "
            "out by hand, so the PSU settings below do not apply.", src)
        self.src_note.setWordWrap(True)
        self.src_note.setProperty("tone", "muted")
        src_lay.addWidget(self.src_note)
        group = QButtonGroup(self)
        group.addButton(self.src_psu)
        group.addButton(self.src_adapter)
        # mirror the loaded config right away, otherwise the page opens
        # with both radios empty while the tile already says "N5747A PSU"
        for radio, is_on in ((self.src_psu, self._config.source == SOURCE_PSU),
                             (self.src_adapter,
                              self._config.source == SOURCE_ADAPTER)):
            blocker = QSignalBlocker(radio)
            radio.setChecked(is_on)
            del blocker
        lay.addWidget(src)

        # ------------------------------------------------ M171 main inputs
        # directly under Main input source and above PSU settings: the
        # parse names the candidate ways (DC jack / USB-C inlets), the
        # operator confirms which ones the flow may use
        self.card_inputs = QGroupBox("Main power inputs", page)
        inputs_lay = QVBoxLayout(self.card_inputs)
        inputs_lay.setSpacing(6)
        inputs_top = QHBoxLayout()
        self.btn_detect_inputs = QPushButton("Detect from BOM")
        self.btn_detect_inputs.setToolTip(
            "Re-read node 02's nets + the BOM library and refresh the "
            "candidate input ways")
        self.btn_detect_inputs.clicked.connect(self._detect_power_inputs)
        self.btn_add_way = QPushButton("Add connector…")
        self.btn_add_way.setToolTip(
            "Pick an inlet refdes from the BOM for the selected way")
        self.btn_add_way.clicked.connect(self._on_add_connector)
        self.btn_remove_way = QPushButton("Remove")
        self.btn_remove_way.clicked.connect(self._on_remove_way)
        self.chk_unranked = QCheckBox("Show unranked nets")
        self.chk_unranked.setToolTip(
            "Nets the netlist ranks below an input rail (tier -1)")
        self.chk_unranked.toggled.connect(
            lambda _checked: self._refresh_power_inputs())
        for widget in (self.btn_detect_inputs, self.btn_add_way,
                       self.btn_remove_way, self.chk_unranked):
            inputs_top.addWidget(widget)
        inputs_top.addStretch(1)
        inputs_lay.addLayout(inputs_top)
        # M176 §2.3: ICT / FCT picks, the connector origin and the pin
        self.inputs_table = QTableWidget(0, 10, self.card_inputs)
        self.inputs_table.setHorizontalHeaderLabels(
            ("ICT", "FCT", "Way", "Net", "Connector", "From", "Pin",
             "Volts", "Amps", "Evidence"))
        self.inputs_table.setEditTriggers(
            QAbstractItemView.EditTrigger.NoEditTriggers)
        self.inputs_table.verticalHeader().setVisible(False)
        header = self.inputs_table.horizontalHeader()
        header.setSectionResizeMode(QHeaderView.ResizeMode.ResizeToContents)
        # the evidence column owns the slack - the reasons are the point
        header.setSectionResizeMode(9, QHeaderView.ResizeMode.Stretch)
        header.setStretchLastSection(False)
        self.inputs_table.setMinimumHeight(150)
        inputs_lay.addWidget(self.inputs_table)
        self.lbl_connector_hint = self._hint(
            "No BOM and no SPF match → type the refdes, or use Add "
            "connector… to pick one from the BOM.", 640)
        inputs_lay.addWidget(self.lbl_connector_hint)
        self.lbl_power_drive = self._wrap_label(QLabel("", page), 420)
        self.lbl_power_drive.setProperty("tone", "muted")
        inputs_lay.addWidget(self.lbl_power_drive)
        # M175: a declared slot pointing at a net node 02 does not carry as
        # Power is a non-blocking warning
        self.lbl_primary_warning = QLabel("")
        self.lbl_primary_warning.setObjectName("muted")
        self.lbl_primary_warning.setWordWrap(True)
        self.lbl_primary_warning.setVisible(False)
        inputs_lay.addWidget(self.lbl_primary_warning)
        lay.addWidget(self.card_inputs)

        psu = QGroupBox("PSU settings", page)
        psu_lay = QVBoxLayout(psu)
        psu_form = QFormLayout()
        psu_form.setLabelAlignment(Qt.AlignmentFlag.AlignRight)
        psu_form.setHorizontalSpacing(14)
        psu_form.setVerticalSpacing(8)
        self.psu_voltage = QDoubleSpinBox(psu)
        self.psu_voltage.setRange(0.0, 60.0)
        self.psu_voltage.setSuffix(" V")
        self.psu_voltage.setMaximumWidth(170)
        self.psu_voltage.setValue(self._config.psu_voltage)
        self.psu_voltage.valueChanged.connect(self._on_psu)
        psu_form.addRow("Main input voltage", self.psu_voltage)
        self.psu_current = QDoubleSpinBox(psu)
        self.psu_current.setRange(0.0, 12.5)
        self.psu_current.setSuffix(" A")
        self.psu_current.setMaximumWidth(170)
        self.psu_current.setValue(self._config.psu_current_limit)
        self.psu_current.valueChanged.connect(self._on_psu)
        psu_form.addRow("Current limit", self.psu_current)
        psu_lay.addLayout(psu_form)
        # M171 §6: the two-line availability summary used to be a form row
        # and was painted over the Current limit spin box - it now gets its
        # own full-width, wrapped row with a computed minimum height
        self.lbl_psu_status = self._wrap_label(QLabel("", psu), 420)
        self.lbl_psu_status.setProperty("tone", "muted")
        psu_lay.addWidget(self.lbl_psu_status)
        # M176: the optional GoStop after the readout + the Event-log tag
        self.chk_psu_confirm = QCheckBox(
            "Message · GoStop after the readout (optional)", psu)
        self.chk_psu_confirm.setChecked(
            bool(self._config.psu_confirm_after_readout))
        self.chk_psu_confirm.toggled.connect(self._on_psu_options)
        psu_lay.addWidget(self.chk_psu_confirm)
        self.chk_psu_log = QCheckBox(
            "Record to Event log (default on)", psu)
        self.chk_psu_log.setChecked(bool(self._config.record_psu_to_event_log))
        self.chk_psu_log.toggled.connect(self._on_psu_options)
        psu_lay.addWidget(self.chk_psu_log)
        lay.addWidget(psu)
        self.psu_group = psu
        self.lbl_psu_status.setText(self._check_status or "Not checked yet")
        self.psu_group.setEnabled(self._config.source == SOURCE_PSU)
        self._psu_restyle()
        self.src_note.setVisible(self._config.source == SOURCE_ADAPTER)

        relay = QGroupBox("Fixture relay", page)
        relay_lay = QVBoxLayout(relay)
        self.relay_box = QCheckBox("Fixture Relay Control", relay)
        blocker = QSignalBlocker(self.relay_box)
        self.relay_box.setChecked(
            self._config.fixture.signals["relay"].enabled)
        del blocker
        self.relay_box.toggled.connect(self._on_relay)
        relay_lay.addWidget(self.relay_box)
        lay.addWidget(relay)

        prompts = QGroupBox("Operator prompts", page)
        prom_form = QFormLayout(prompts)
        prom_form.setLabelAlignment(Qt.AlignmentFlag.AlignRight)
        prom_form.setHorizontalSpacing(14)
        prom_form.setVerticalSpacing(8)
        self.prompt_on = QLineEdit(self._config.prompt_on, prompts)
        self.prompt_on.setMaximumWidth(420)
        self.prompt_on.textChanged.connect(self._on_prompt)
        prom_form.addRow("Power-on prompt", self.prompt_on)
        self.prompt_off = QLineEdit(self._config.prompt_off, prompts)
        self.prompt_off.setMaximumWidth(420)
        self.prompt_off.textChanged.connect(self._on_prompt)
        prom_form.addRow("Power-off prompt", self.prompt_off)
        lay.addWidget(prompts)

        lay.addWidget(self._hint(
            "rails are derived by the DUT (LDO / DCDC / PMIC), not set here",
            660))
        # M176 §2.4: the two footer lines say what the flow will generate
        self.lbl_ict_footer = self._hint(
            "ICT: every checked input gets one GoStop row and one voltage "
            "row; the rails stay energised.", 640)
        lay.addWidget(self.lbl_ict_footer)
        self.lbl_fct_footer = self._hint(
            "FCT: the checked inputs are energised once, then the FCT "
            "steps run.", 640)
        lay.addWidget(self.lbl_fct_footer)
        self._apply_psu_availability()
        return page

    def _on_source(self) -> None:
        self._config.source = (
            SOURCE_PSU if self.src_psu.isChecked() else SOURCE_ADAPTER)
        # M176: the source choice no longer mutates the Instruments
        # section - the PSU radio is gated on the n5747a availability
        # flag, and clearing that flag here made the adapter a dead end
        # (the gate re-forced the adapter and disabled the radio).
        self.src_note.setVisible(self._config.source == SOURCE_ADAPTER)
        self.psu_group.setEnabled(self._config.source == SOURCE_PSU)
        self._psu_restyle()
        self._after_way_change()
        self._changed()

    def psu_available(self) -> bool:
        """M176: 04 Instruments says whether the rack PSU exists."""
        return bool(self._config.instruments.get("n5747a", True))

    def _apply_psu_availability(self) -> None:
        """M176 §2.2: gate the PSU radio + block on the instrument flag."""
        available = self.psu_available()
        self.lbl_psu_unavailable.setVisible(not available)
        self.lbl_psu_gate.setVisible(not available)
        self.src_psu.setEnabled(available)
        self.src_psu.setToolTip(
            "" if available
            else "N5747A PSU is not enabled on 04 Instruments")
        if not available:
            self._config.source = SOURCE_ADAPTER
            for radio, checked in ((self.src_adapter, True),
                                   (self.src_psu, False)):
                blocker = QSignalBlocker(radio)
                radio.setChecked(checked)
                del blocker
        self.psu_group.setEnabled(
            available and self._config.source == SOURCE_PSU)
        self.src_note.setVisible(self._config.source == SOURCE_ADAPTER)
        self._psu_restyle()

    def _psu_restyle(self) -> None:
        """Grey the PSU block explicitly when the adapter owns the power.

        Child labels do not inherit the disabled palette (M131 rule), so
        the note / status labels need the colour spelled out; the global
        sheet already greys the spin boxes.
        """
        if self.psu_group.isEnabled():
            self.psu_group.setStyleSheet("")
            return
        self.psu_group.setStyleSheet(
            "QLabel { color: #6b7280; } "
            "QDoubleSpinBox { color: #6b7280; }")

    def _on_relay(self) -> None:
        self._config.fixture.signals["relay"].used = (
            self.relay_box.isChecked())
        self._config.fixture.signals["relay"].enabled = (
            self.relay_box.isChecked())
        self._changed()

    def _on_psu(self) -> None:
        self._config.psu_voltage = self.psu_voltage.value()
        self._config.psu_current_limit = self.psu_current.value()
        self._changed()

    def _on_psu_options(self) -> None:
        """M176: the optional readout GoStop + the Event-log tag."""
        self._config.psu_confirm_after_readout = \
            self.chk_psu_confirm.isChecked()
        self._config.record_psu_to_event_log = self.chk_psu_log.isChecked()
        self._changed()

    def _on_prompt(self) -> None:
        self._config.prompt_on = self.prompt_on.text()
        self._config.prompt_off = self.prompt_off.text()
        self._changed()

    # ------------------------------------------------- M171 power inputs
    def set_power_input_context(self, testable_nets: dict,
                                bom_file: str = "",
                                spf: dict | None = None,
                                net_members: dict | None = None) -> None:
        """Give the Main power inputs card its node-02 / BOM / SPF /
        NET sources (M174 adds the netlist member tokens)."""
        self._power_testable = dict(testable_nets or {})
        self._power_spf = dict(spf or {})
        self._power_net_members = dict(net_members or {})
        if str(bom_file or "") != self._power_bom_file:
            self._bom_library_cache = None
        self._power_bom_file = str(bom_file or "")

    def _bom_library(self) -> dict | None:
        if self._bom_library_cache is not None:
            return self._bom_library_cache
        if not self._power_bom_file:
            return None
        try:
            from mtkgui.ict.netparse.bom import load_bom_library
            library, _report, _bom = load_bom_library(self._power_bom_file)
        except (OSError, ValueError):
            return None
        self._bom_library_cache = library
        return library

    def _parsed_power_nets(self) -> list[str]:
        return [net for net, info in self._power_testable.items()
                if str((info or {}).get("category") or "") == "Power"]

    def _detect_power_inputs(self, library: dict | None = None) -> None:
        """M171 §2: re-read the parse + BOM and refresh the candidates."""
        detected = detect_power_inputs(
            self._power_testable,
            library if library is not None else self._bom_library(),
            self._power_spf, self._power_net_members)
        detected_nets = {way.net for way in detected}
        merged: list = []
        existing = {way.net: way for way in self._config.power_inputs
                    if way.net}
        for way in detected:
            old = existing.get(way.net)
            if old is None:
                merged.append(way)
                continue
            # a confirmed way keeps the operator's label / limits / prompts
            old.tier = way.tier
            old.evidence = way.evidence
            old.evidence_source = way.evidence_source
            if not old.connector:
                old.connector = way.connector
            if not old.test_point:
                old.test_point = way.test_point
            if old.volts <= 0:
                old.volts = way.volts
            merged.append(old)
        # manual ways (no net, or a net the parse did not produce) stay
        merged += [way for way in self._config.power_inputs
                   if not way.net or way.net not in detected_nets]
        self._config.power_inputs = merged
        self._refresh_power_inputs()
        self._after_way_change()

    def _visible_ways(self) -> list:
        """M176: declared slots first (1, 2, 3), then by tier."""
        show_all = self.chk_unranked.isChecked()
        ways = [way for way in self._config.power_inputs
                if way.confirmed or way.tier >= 0 or show_all]
        ways.sort(key=lambda way: (
            0 if way.primary_slot else 1, way.primary_slot or 0,
            way.tier, way.net))
        return ways

    def _refresh_power_inputs(self) -> None:
        """Render the ways (M176 §2.3).

        ICT / FCT phase picks, the connector (editable combo over the
        BOM's inlet refdes), its origin (BOM / SPF / manual) and the
        inlet pin from the NET member.
        """
        table = self.inputs_table
        ways = self._visible_ways()
        candidates = self._connector_candidates()
        table.blockSignals(True)
        try:
            table.setRowCount(len(ways))
            for index, way in enumerate(ways):
                ict_box = QCheckBox(table)
                ict_box.setChecked(bool(way.ict))
                ict_box.toggled.connect(
                    lambda checked, w=way: self._on_way_phase(
                        w, "ict", checked))
                table.setCellWidget(index, 0, ict_box)
                fct_box = QCheckBox(table)
                fct_box.setChecked(bool(way.fct))
                fct_box.toggled.connect(
                    lambda checked, w=way: self._on_way_phase(
                        w, "fct", checked))
                table.setCellWidget(index, 1, fct_box)
                combo = QComboBox(table)
                combo.addItems(POWER_INPUT_LABELS)
                combo.setCurrentText(way.label)
                combo.currentTextChanged.connect(
                    lambda text, w=way: self._on_way_field(
                        w, "label", text))
                table.setCellWidget(index, 2, combo)
                net_combo = QComboBox(table)
                choices = ["", *self._parsed_power_nets()]
                if way.net and way.net not in choices:
                    choices.append(way.net)
                net_combo.addItems(choices)
                net_combo.setCurrentText(way.net or "")
                # M174: a netlist-only inlet says the sheet does not carry it
                if way.evidence_source == "net":
                    net_combo.setToolTip(
                        "netlist only - not in the test sheet")
                net_combo.currentTextChanged.connect(
                    lambda text, w=way: self._on_way_field(w, "net", text))
                table.setCellWidget(index, 3, net_combo)
                connector = QComboBox(table)
                connector.setEditable(True)
                connector.setInsertPolicy(QComboBox.InsertPolicy.NoInsert)
                connector.setSizeAdjustPolicy(
                    QComboBox.SizeAdjustPolicy.AdjustToContents)
                connector.addItem("")
                for ref, text in candidates:
                    connector.addItem(text, ref)
                current = next((text for ref, text in candidates
                                if ref == way.connector), "")
                connector.setEditText(current or way.connector or "")
                line_edit = connector.lineEdit()
                if line_edit is not None:
                    line_edit.setPlaceholderText("type a refdes…")
                connector.currentTextChanged.connect(
                    lambda text, w=way: self._on_way_connector(w, text))
                table.setCellWidget(index, 4, connector)
                source = {"bom": "BOM", "spf": "SPF",
                          "manual": "manual"}.get(
                              str(way.connector_source or ""), "—")
                source_item = QTableWidgetItem(source)
                source_item.setFlags(
                    source_item.flags() & ~Qt.ItemFlag.ItemIsEditable)
                table.setItem(index, 5, source_item)
                pin_item = QTableWidgetItem(way.pin or "—")
                pin_item.setFlags(
                    pin_item.flags() & ~Qt.ItemFlag.ItemIsEditable)
                table.setItem(index, 6, pin_item)
                for column, field, value, limit in (
                        (7, "volts", way.volts, 60.0),
                        (8, "amps", way.amps, 12.5)):
                    spin = QDoubleSpinBox(table)
                    spin.setRange(0.0, limit)
                    spin.setDecimals(3)
                    spin.setSuffix(" V" if column == 7 else " A")
                    spin.setValue(value)
                    spin.valueChanged.connect(
                        lambda number, w=way, f=field: self._on_way_field(
                            w, f, number))
                    table.setCellWidget(index, column, spin)
                evidence = QTableWidgetItem(way.evidence or "—")
                evidence.setFlags(
                    evidence.flags() & ~Qt.ItemFlag.ItemIsEditable)
                evidence.setToolTip(way.evidence)
                table.setItem(index, 9, evidence)
        finally:
            table.blockSignals(False)
        table.setColumnWidth(9, max(220, table.columnWidth(9)))

    def _connector_candidates(self) -> list[tuple[str, str]]:
        """M176: the BOM's inlet refdes (one shared helper)."""
        from mtkgui.gui.yamlbuild.equipment_config import (
            connector_candidates)
        return connector_candidates(self._bom_library())

    def _on_way_phase(self, way, field: str, checked: bool) -> None:
        """The ICT / FCT picks; ICT is also the way's participation flag."""
        setattr(way, field, bool(checked))
        if field == "ict":
            way.confirmed = bool(checked)
        self._changed()

    def _on_way_connector(self, way, text: str) -> None:
        """The operator's connector pick / typing (M176 §2.3)."""
        token = str(text or "").split("·")[0].replace(" ", "").upper()
        way.connector = token
        if not token:
            way.connector_source = ""
        else:
            refs = {ref for ref, _label in self._connector_candidates()}
            way.connector_source = "bom" if token in refs else "manual"
        self._changed()

    def _on_way_field(self, way, field: str, value) -> None:
        if field in ("volts", "amps"):
            setattr(way, field, float(value))
        else:
            setattr(way, field, str(value))
        if field == "net":
            way.prompt_on = (f"Insert the {way.label} ({way.net}), "
                             "then press Go.")
            way.prompt_off = f"Remove the {way.label} ({way.net})."
        self._after_way_change()

    def _on_add_connector(self) -> None:
        """M176: pick an inlet refdes from the BOM for the selected way."""
        candidates = self._connector_candidates()
        if not candidates:
            return
        dialog = QDialog(self)
        dialog.setWindowTitle("Add connector")
        lay = QVBoxLayout(dialog)
        combo = QComboBox(dialog)
        for ref, text in candidates:
            combo.addItem(text, ref)
        lay.addWidget(combo)
        buttons = QDialogButtonBox(
            QDialogButtonBox.StandardButton.Ok
            | QDialogButtonBox.StandardButton.Cancel, dialog)
        buttons.accepted.connect(dialog.accept)
        buttons.rejected.connect(dialog.reject)
        lay.addWidget(buttons)
        if dialog.exec() != QDialog.DialogCode.Accepted:
            return
        ways = self._visible_ways()
        row = self.inputs_table.currentRow()
        target = ways[row] if 0 <= row < len(ways) else None
        if target is None:
            target = PowerInputWay(
                key=f"way{len(self._config.power_inputs) + 1}",
                label="Other")
            self._config.power_inputs.append(target)
        target.connector = str(combo.currentData() or "")
        target.connector_source = "bom"
        self._refresh_power_inputs()
        self._changed()

    def _on_remove_way(self) -> None:
        ways = self._visible_ways()
        row = self.inputs_table.currentRow()
        if not ways:
            return
        target = ways[row] if 0 <= row < len(ways) else ways[-1]
        if target in self._config.power_inputs:
            self._config.power_inputs.remove(target)
        self._refresh_power_inputs()
        self._after_way_change()

    def _after_way_change(self) -> None:
        """Keep the prompt / PSU line / rails footer in step (M171 §5)."""
        self._refresh_power_drive()
        if self._config.source == SOURCE_ADAPTER:
            confirmed = [way for way in self._config.power_inputs
                         if way.confirmed]
            if confirmed:
                self.prompt_on.setText(
                    adapter_prompt(self._config.power_inputs))
                self._config.prompt_on = self.prompt_on.text()
        self._refresh_rails_orphans()
        self.content_changed.emit()
        self.refresh_tiles()

    def _refresh_power_drive(self) -> None:
        label = ""
        if self._config.source == SOURCE_PSU:
            way = strongest_way(self._config.power_inputs)
            if way is not None:
                label = f"PSU drives {way.net} ({way.label})"
        self.lbl_power_drive.setText(label)

    def _refresh_rails_orphans(self) -> None:
        """Name the rails that are input ways the operator left unconfirmed."""
        if not self._config.power_inputs:
            return
        from mtkgui.ict.netparse.rules import input_rail_tier

        confirmed = {way.net for way in self._config.power_inputs
                     if way.confirmed}
        library = self._bom_library()
        orphans: list[str] = []
        for row in self._config.rails.rows:
            info = self._power_testable.get(row.rail) or {}
            members = list(info.get("members") or [])
            if not members:
                continue
            if row.rail in confirmed:
                continue
            if input_rail_tier(members, library) >= 0:
                orphans.append(row.rail)
        base = self.lbl_rails_footer.text().split(" · orphan rail:")[0]
        if not orphans:
            self.lbl_rails_footer.setText(base)
            return
        note = "orphan rail: " + ", ".join(orphans[:3])
        if len(orphans) > 3:
            note += f" (+{len(orphans) - 3} more)"
        self.lbl_rails_footer.setText(f"{base} · {note}")

    # ------------------------------------------------------------- page 3
    def _build_rgnd_page(self) -> QWidget:
        page = QWidget()
        lay = QVBoxLayout(page)
        lay.setContentsMargins(0, 0, 0, 0)
        lay.setSpacing(8)
        self.lbl_rgnd = QLabel("Source: no power nets", page)
        self.lbl_rgnd.setObjectName("muted")
        lay.addWidget(self.lbl_rgnd)
        columns = ("Net", "Test Point", "R-GND min (ohm)", "Nominal (V)",
                   "Min (V)", "Max (V)", "Channel", "Not tested")
        self.rgnd_table = self._table(page, columns)
        self.rgnd_table.itemChanged.connect(self._on_rgnd_item_changed)
        lay.addWidget(self.rgnd_table, 1)
        self.lbl_rgnd_footer = self._wrap_label(QLabel("", page), 1100)
        self.lbl_rgnd_footer.setObjectName("muted")
        lay.addWidget(self.lbl_rgnd_footer)
        lay.addWidget(self._hint(
            "step 1 measures two-wire R-GND on all 80 points; step 2 applies "
            "the rail and judges the voltage window (±0.1 %)", 1140))
        return page

    def _table(self, parent: QWidget, columns: tuple[str, ...]) -> QTableWidget:
        table = QTableWidget(0, len(columns), parent)
        table.setHorizontalHeaderLabels(columns)
        # M167: the parse owns the net name only - every other cell is an
        # operator-editable plan value (double-click / selected-key edit)
        table.setEditTriggers(
            QAbstractItemView.EditTrigger.DoubleClicked
            | QAbstractItemView.EditTrigger.SelectedClicked
            | QAbstractItemView.EditTrigger.EditKeyPressed)
        table.setAlternatingRowColors(True)
        table.verticalHeader().setVisible(False)
        header = table.horizontalHeader()
        header.setSectionResizeMode(QHeaderView.ResizeMode.ResizeToContents)
        header.setStretchLastSection(True)
        table.setMinimumHeight(260)
        return table

    # ------------------------------------------------------------- page 4
    def _build_clock_page(self) -> QWidget:
        page = QWidget()
        lay = QVBoxLayout(page)
        lay.setContentsMargins(0, 0, 0, 0)
        lay.setSpacing(10)
        self.lbl_clock = QLabel("Source: no clock nets", page)
        self.lbl_clock.setObjectName("muted")
        lay.addWidget(self.lbl_clock)

        params = QGridLayout()
        params.setHorizontalSpacing(12)
        params.setVerticalSpacing(6)
        params.addWidget(QLabel("Tolerance (ppm)", page), 0, 0)
        self.ppm_spin = QSpinBox(page)
        self.ppm_spin.setRange(1, 100_000)
        self.ppm_spin.setValue(50)
        self.ppm_spin.valueChanged.connect(self._on_ppm)
        params.addWidget(self.ppm_spin, 0, 1)
        params.addWidget(QLabel("Gate time (totalizer, s)", page), 0, 2)
        self.gate_spin = QDoubleSpinBox(page)
        self.gate_spin.setRange(0.1, 10.0)
        self.gate_spin.setValue(1.0)
        self.gate_spin.valueChanged.connect(self._on_gate)
        params.addWidget(self.gate_spin, 0, 3)
        params.setColumnStretch(4, 1)
        lay.addLayout(params)

        columns = ("Net", "Test Point", "Nominal (kHz)", "Min (kHz)",
                   "Max (kHz)", "Resource", "Not tested")
        self.clock_table = self._table(page, columns)
        self.clock_table.itemChanged.connect(self._on_clock_item_changed)
        lay.addWidget(self.clock_table, 1)
        self.lbl_clock_footer = self._wrap_label(QLabel("", page), 1100)
        self.lbl_clock_footer.setObjectName("muted")
        lay.addWidget(self.lbl_clock_footer)
        lay.addWidget(self._hint(
            "resources map by nominal frequency: U2355A counter below 6 MHz, "
            "DAQM907A totalizer below 100 kHz", 1140))
        return page

    def _on_ppm(self) -> None:
        ppm = self.ppm_spin.value()
        for row in self._config.clock_rows:
            row.ppm = ppm
            if row.nominal_hz:
                row.min_hz, row.max_hz = clock_limits_hz(
                    row.nominal_hz, ppm)
        self._refresh_clock_table()
        self.refresh_tiles()
        self.content_changed.emit()

    def _on_gate(self) -> None:
        self._refresh_clock_table()
        self.refresh_tiles()

    # ------------------------------------------------------------- page 5
    def _build_rails_page(self) -> QWidget:
        page = QWidget()
        lay = QVBoxLayout(page)
        lay.setContentsMargins(0, 0, 0, 0)
        lay.setSpacing(10)

        params = QGridLayout()
        params.setHorizontalSpacing(12)
        params.setVerticalSpacing(6)
        params.addWidget(QLabel("Sample rate (Hz)", page), 0, 0)
        self.rate_spin = QSpinBox(page)
        self.rate_spin.setRange(1000, 250_000)
        self.rate_spin.setValue(self._config.rails.rate_hz)
        self.rate_spin.valueChanged.connect(self._on_rails_param)
        params.addWidget(self.rate_spin, 0, 1)
        params.addWidget(QLabel("Window (ms)", page), 0, 2)
        self.window_spin = QSpinBox(page)
        self.window_spin.setRange(100, 10_000)
        self.window_spin.setValue(self._config.rails.window_ms)
        self.window_spin.valueChanged.connect(self._on_rails_param)
        params.addWidget(self.window_spin, 0, 3)
        params.addWidget(QLabel("Arm lead (ms)", page), 0, 4)
        self.arm_spin = QSpinBox(page)
        self.arm_spin.setRange(0, 10_000)
        self.arm_spin.setValue(self._config.rails.arm_lead_ms)
        self.arm_spin.valueChanged.connect(self._on_rails_param)
        params.addWidget(self.arm_spin, 0, 5)
        params.setColumnStretch(6, 1)
        lay.addLayout(params)

        columns = ("Rail", "Nominal (V)", "Min (V)", "Max (V)",
                   "AI channel (U2355A)", "Order", "Not tested")
        self.lbl_rails_caption = self._wrap_label(
            QLabel(self._rails_caption(), page), 1100)
        self.lbl_rails_caption.setObjectName("muted")
        lay.addWidget(self.lbl_rails_caption)
        self.rails_table = self._table(page, columns)
        self.rails_table.itemChanged.connect(self._on_rail_item_changed)
        lay.addWidget(self.rails_table, 1)
        self.lbl_rails_footer = self._wrap_label(QLabel("", page), 1100)
        self.lbl_rails_footer.setObjectName("muted")
        lay.addWidget(self.lbl_rails_footer)
        lay.addWidget(self._hint(
            "record-only: samples are written to the CSV log and plotted on "
            "the Test Work Flow page; MTK judges nothing", 1140))
        return page

    def _on_rails_param(self) -> None:
        self._config.rails.rate_hz = self.rate_spin.value()
        self._config.rails.window_ms = self.window_spin.value()
        self._config.rails.arm_lead_ms = self.arm_spin.value()
        self._changed()

    # ------------------------------------------------------------- page 6
    def _build_fixture_page(self) -> QWidget:
        page = QWidget()
        lay = QVBoxLayout(page)
        lay.setContentsMargins(0, 0, 0, 0)
        lay.setSpacing(12)
        lay.addWidget(self._hint(
            "Station-level settings — configured on the Equipment page.",
            660))

        ports = QGroupBox("Probe ports", page)
        port_form = QFormLayout(ports)
        port_form.setLabelAlignment(Qt.AlignmentFlag.AlignRight)
        port_form.setHorizontalSpacing(14)
        port_form.setVerticalSpacing(8)
        self.port1 = QLabel("", ports)
        port_form.addRow("Port 1", self.port1)
        self.port2 = QLabel("", ports)
        port_form.addRow("Port 2", self.port2)
        lay.addWidget(ports)

        signals = QGroupBox("Control signals", page)
        sig_grid = QGridLayout(signals)
        sig_grid.setHorizontalSpacing(24)
        sig_grid.setVerticalSpacing(8)
        self.signal_labels: dict[str, QLabel] = {}
        self.signal_states: dict[str, QLabel] = {}
        for index, sig in enumerate(FIXTURE_SIGNALS):
            name = QLabel(sig.label, signals)
            state = QLabel("off", signals)
            state.setProperty("tone", "muted")
            self.signal_labels[sig.key] = name
            self.signal_states[sig.key] = state
            sig_grid.addWidget(name, index // 2, (index % 2) * 2)
            sig_grid.addWidget(state, index // 2, (index % 2) * 2 + 1)
        lay.addWidget(signals)

        btn = QPushButton("Open Equipment page", page)
        btn.clicked.connect(lambda: self.equipment_page_requested.emit())
        lay.addWidget(btn, 0, Qt.AlignmentFlag.AlignLeft)
        return page

    # ------------------------------------------------------------- page 7
    def _build_peripherals_page(self) -> QWidget:
        page = QWidget()
        lay = QVBoxLayout(page)
        lay.setContentsMargins(0, 0, 0, 0)
        lay.setSpacing(12)
        lay.addWidget(self._hint(
            "Station-level settings — configured on the Equipment page.",
            660))

        found = QGroupBox("Benched peripherals", page)
        grid = QGridLayout(found)
        grid.setHorizontalSpacing(24)
        grid.setVerticalSpacing(8)
        self.periph_labels: dict[str, QLabel] = {}
        self.periph_states: dict[str, QLabel] = {}
        for index, (key, label) in enumerate(PERIPHERAL_LABELS):
            name = self._wrap_label(QLabel(label, found), 640)
            name.setMinimumHeight(30)
            state = QLabel("off", found)
            state.setProperty("tone", "muted")
            state.setAlignment(Qt.AlignmentFlag.AlignRight
                               | Qt.AlignmentFlag.AlignVCenter)
            self.periph_labels[key] = name
            self.periph_states[key] = state
            grid.addWidget(name, index // 2, (index % 2) * 2)
            grid.addWidget(state, index // 2, (index % 2) * 2 + 1)
            grid.setRowMinimumHeight(index // 2, 30)
        grid.setColumnStretch(1, 1)
        grid.setColumnStretch(3, 1)
        lay.addWidget(found)

        btn = QPushButton("Open Equipment page", page)
        btn.clicked.connect(lambda: self.equipment_page_requested.emit())
        lay.addWidget(btn, 0, Qt.AlignmentFlag.AlignLeft)
        return page

    # ------------------------------------------------------------- load
    def set_power_nets(self, nets: list[dict]) -> None:
        """Populate the R-GND table from node 02's parsed power nets."""
        self._config.power_rows = []
        for i, net in enumerate(nets, start=1):
            from mtkgui.gui.yamlbuild.equipment_config import PowerRow
            self._config.power_rows.append(PowerRow(
                net=net.get("name", ""), tp=net.get("test_point", ""),
                channel=power_point_channel(i)))
        self._refresh_rgnd_table()

    def set_clock_nets(self, nets: list[dict]) -> None:
        """Populate the Clock table from node 02's parsed clock nets."""
        from mtkgui.gui.yamlbuild.equipment_config import ClockRow
        self._config.clock_rows = []
        for net in nets:
            self._config.clock_rows.append(ClockRow(
                net=net.get("name", ""), tp=net.get("test_point", ""),
                nominal_hz=net.get("nominal_hz", 0.0)))
        self._refresh_clock_table()

    # ------------------------------------------------- M164 net hand-off
    def apply_parsed_nets(self, parsed: dict | None) -> None:
        """Fill node 04 from node 02's parse (M164/M167/M173).

        The three tables follow the parsed nets: power rows (and one rail
        per power net) plus clock rows.  A fresh row is seeded with the
        parser's lookup (test point, nominal, R-GND rule) so a new
        project never opens with zeros (M167); an operator choice already
        stored in the persisted config wins for the nets that survive.
        M173: the lookup is ``power`` / ``clock`` (``{net, test_point,
        impedance_expect}``); the older ``power_nets`` + ``net_details``
        shape keeps working.  An empty parse dict (no net list at all) is
        a fresh project and leaves the tables alone; a parse that
        produced zero nets replaces them with zero rows (never stale).
        """
        if not isinstance(parsed, dict):
            return
        if "power_nets" not in parsed and "power" not in parsed:
            return
        power_entries = parsed.get("power")
        clock_entries = parsed.get("clock")
        power = [str(name).strip() for name in parsed.get("power_nets") or []
                 if str(name).strip()]
        clock = [str(name).strip() for name in parsed.get("clock_nets") or []
                 if str(name).strip()]
        if not power and isinstance(power_entries, list):
            power = [str(entry.get("net") or "").strip()
                     for entry in power_entries
                     if isinstance(entry, dict)
                     and str(entry.get("net") or "").strip()]
        if not clock and isinstance(clock_entries, list):
            clock = [str(entry.get("net") or "").strip()
                     for entry in clock_entries
                     if isinstance(entry, dict)
                     and str(entry.get("net") or "").strip()]
        details = parsed.get("net_details")
        if not isinstance(details, dict):
            details = {}
        # M173 §1: the lookup entries carry the test point and the
        # workbook's impedance expectation per net
        for entries in (power_entries, clock_entries):
            for entry in entries or []:
                if not isinstance(entry, dict):
                    continue
                net = str(entry.get("net") or "").strip()
                if not net:
                    continue
                merged = dict(details.get(net) or {})
                for key in ("test_point", "impedance_expect"):
                    value = entry.get(key)
                    if value not in (None, ""):
                        merged[key] = value
                details[net] = merged
        self._rgnd_note = {}
        self._tbd_power = set()
        self._tbd_clock = set()
        self._tbd_rails = set()
        # M165: the gate compares these counts against the allocated rows
        self._config.parsed_power_nets = len(power)
        self._config.parsed_clock_nets = len(clock)
        self._merge_power_nets(power, details)
        self._merge_clock_nets(clock, details)
        self._merge_rail_nets(power, details)
        # M175: node 02's declaration drives the card's primary slots
        self._seed_primary_ways(parsed.get("primary_inputs"))
        self._refresh_rgnd_table()
        self._refresh_clock_table()
        self._refresh_rails_table()
        self.refresh_tiles()
        self._seed_footer(len(power), len(clock))
        self._refresh_rails_orphans()

    def _seed_footer(self, power: int, clock: int) -> None:
        """Name where the seeded values came from and what is still TBD."""
        note = (f"Seeded {power} power nets from 02: test point, nominal "
                "and the ±0.1 % window")
        tbd = sorted(self._tbd_power)
        if tbd:
            note += "; nominal (TBD): " + ", ".join(tbd)
        self._set_footer(self.lbl_rgnd_footer, note)
        note = f"Seeded {clock} clock nets from 02: nominal and resource"
        tbd = sorted(self._tbd_clock)
        if tbd:
            note += "; nominal (TBD): " + ", ".join(tbd)
        self._set_footer(self.lbl_clock_footer, note)
        self._set_footer(
            self.lbl_rails_footer,
            "Seeded rails in up-sequence order: Order n <-> U2355A AI<n> "
            "for the 12 captured rails")

    def _merge_power_nets(self, names: list[str], details: dict) -> None:
        from mtkgui.gui.yamlbuild.ict_sequence import expected_voltage

        #: M173 §4: I_allow = the Power On/Off current limit
        current = float(self._config.psu_current_limit or 0.0)
        previous = {r.net: r for r in self._config.power_rows}
        rows: list = []
        for name in names:
            info = details.get(name) or {}
            expect = _positive_from(info.get("impedance_expect"))
            if expect is None and "impedance_expect" not in info:
                # legacy lookup (M167): the expectation lived in the
                # limits text ("> 10"); a voltage window never counts
                limits = str(info.get("limits") or "")
                if "V" not in limits.upper():
                    expect = _positive_from(limits)
            old = previous.get(name)
            if old is not None:
                # operator/config values win (M164 merge rule); only the
                # blanks a pre-M167 project carries are back-filled
                if not old.tp:
                    old.tp = str(info.get("test_point") or "")
                if not old.nominal_v:
                    volts = expected_voltage(name)
                    if volts is not None:
                        old.nominal_v = volts
                    else:
                        self._tbd_power.add(name)
                if old.nominal_v and not old.min_v and not old.max_v:
                    old.min_v, old.max_v = power_voltage_window(
                        old.nominal_v)
                if expect is not None and not old.impedance_expect:
                    old.impedance_expect = expect
                self._rgnd_note[name] = self._rgnd_note_for(old, current)
                rows.append(old)
                continue
            row = PowerRow(net=name)
            row.tp = str(info.get("test_point") or "")
            row.impedance_expect = expect or 0.0
            volts = expected_voltage(name)
            if volts is not None:
                row.nominal_v = volts
                row.min_v, row.max_v = power_voltage_window(volts)
            else:
                self._tbd_power.add(name)
            # M173 §4: the threshold comes from the rail, never from a
            # constant nor from the workbook's expectation
            row.r_gnd_min_ohm, note = r_gnd_threshold(row.nominal_v,
                                                      current)
            self._rgnd_note[name] = note
            rows.append(row)
        self._assign_power_channels(rows)
        self._config.power_rows = rows

    def _rgnd_note_for(self, row, current: float) -> str:
        """The R-GND cell tooltip: derived source or the kept value."""
        value, note = r_gnd_threshold(row.nominal_v, current)
        if abs(float(row.r_gnd_min_ohm or 0.0) - value) < 1e-9:
            return note
        return f"kept {row.r_gnd_min_ohm:g} Ω (operator value)"

    @staticmethod
    def _assign_power_channels(rows: list) -> None:
        """Give every unallocated row the next free 908A point.

        Kept operator channels stay untouched; the defaults are unique
        and follow the row order (``daqm908a_1:1..40`` then ``_2``).
        """
        used = {r.channel for r in rows if r.channel}
        index = 1
        for row in rows:
            if row.channel:
                continue
            while index <= 80:
                candidate = power_point_channel(index)
                index += 1
                if candidate not in used:
                    row.channel = candidate
                    used.add(candidate)
                    break

    def _merge_clock_nets(self, names: list[str], details: dict) -> None:
        from mtkgui.gui.yamlbuild.ict_sequence import expected_hz

        ppm = self.ppm_spin.value() if hasattr(self, "ppm_spin") else 50
        library = self._bom_library()
        previous = {r.net: r for r in self._config.clock_rows}
        # M173 §2: a description entry may only take a candidate that no
        # normal entry of the same parse already owns
        normal_names = {
            name for name in names
            if not looks_like_component_description(name, library)}
        used: set[str] = set(normal_names)
        rows: list = []
        for name in names:
            info = details.get(name) or {}
            if looks_like_component_description(name, library):
                rows.append(self._merge_clock_description(
                    name, info, previous, used, ppm))
                continue
            old = previous.get(name)
            if old is not None:
                if not old.tp:
                    old.tp = str(info.get("test_point") or "")
                if not old.nominal_hz:
                    hz = expected_hz(name)
                    if hz:
                        old.nominal_hz = hz
                    else:
                        self._tbd_clock.add(name)
                if old.nominal_hz and not old.min_hz and not old.max_hz:
                    old.min_hz, old.max_hz = clock_limits_hz(
                        old.nominal_hz, ppm)
                if not old.resource and old.nominal_hz:
                    old.resource = map_clock_resource(old.nominal_hz)
                rows.append(old)
                continue
            row = ClockRow(net=name)
            row.tp = str(info.get("test_point") or "")
            hz = expected_hz(name)
            if hz:
                row.nominal_hz = hz
                row.min_hz, row.max_hz = clock_limits_hz(hz, ppm)
                row.resource = map_clock_resource(hz)
            else:
                self._tbd_clock.add(name)
            rows.append(row)
        self._config.clock_rows = rows

    def _merge_clock_description(self, text: str, info: dict,
                                 previous: dict, used: set,
                                 ppm: float):
        """M173 §2: resolve a component description to a real net.

        The source line never becomes a net name.  When a single-ended
        clock candidate exists, the row carries it (marked unverified);
        otherwise the row stays unresolved with an empty net and the
        completeness gate names the source line.
        """
        from mtkgui.gui.yamlbuild.ict_sequence import expected_hz

        target = ""
        for candidate in self._clock_candidates():
            if candidate not in used:
                target = candidate
                break
        row = previous.get(target) if target else None
        if row is None:
            row = ClockRow(net=target)
        row.unverified = True
        row.source_text = str(text)
        if target:
            used.add(target)
            if not row.tp:
                row.tp = str(info.get("test_point") or "")
            hz = expected_hz(target)
            if hz and not row.nominal_hz:
                row.nominal_hz = hz
            if row.nominal_hz and not row.min_hz and not row.max_hz:
                row.min_hz, row.max_hz = clock_limits_hz(row.nominal_hz,
                                                         ppm)
            if not row.resource and row.nominal_hz:
                row.resource = map_clock_resource(row.nominal_hz)
        return row

    def _clock_candidates(self) -> list[str]:
        """M173 §2: the netlist's single-ended clock candidates.

        ``classify_net`` -> ``SE Clock`` over the node-02 testable nets -
        node 04 never invents a clock from a description string.
        """
        from mtkgui.ict.netparse.rules import (CATEGORY_SE_CLOCK,
                                               classify_net)
        candidates: list[str] = []
        for net, info in (self._power_testable or {}).items():
            if str((info or {}).get("category") or "") != "Clock":
                continue
            if classify_net(net) == CATEGORY_SE_CLOCK:
                candidates.append(str(net))
        return candidates

    def _merge_rail_nets(self, names: list[str], details: dict) -> None:
        """One rail row per power net, in up-sequence order (M164/M167)."""
        from mtkgui.gui.yamlbuild.ict_sequence import expected_voltage

        previous = {r.rail: r for r in self._config.rails.rows}
        rows: list = []
        for name in names:
            old = previous.get(name)
            if old is not None:
                if not old.nominal_v:
                    volts = expected_voltage(name)
                    if volts is not None:
                        old.nominal_v = volts
                    else:
                        self._tbd_rails.add(name)
                if old.nominal_v and not old.min_v and not old.max_v:
                    old.min_v, old.max_v = power_voltage_window(
                        old.nominal_v)
                rows.append(old)
                continue
            row = RailRow(rail=name)
            volts = expected_voltage(name)
            if volts is not None:
                row.nominal_v = volts
                row.min_v, row.max_v = power_voltage_window(volts)
            else:
                self._tbd_rails.add(name)
            rows.append(row)
        self._assign_rail_channels(rows)
        self._normalize_rail_orders(rows)
        self._config.rails.rows = rows

    @staticmethod
    def _assign_rail_channels(rows: list) -> None:
        """``U2355A AI01..AI12`` unique; overflow rows stay unallocated.

        The U2355A AI pool holds 12 rails; a 13th rail cannot be captured,
        so it keeps an empty channel, is marked not-tested and carries the
        note that names the limit (M165) - the operator never chose it.
        """
        used = {r.ai_channel for r in rows if r.ai_channel}
        index = 1
        for row in rows:
            if row.ai_channel:
                continue
            while index <= 12:
                candidate = rail_ai_channel(index)
                index += 1
                if candidate and candidate not in used:
                    row.ai_channel = candidate
                    used.add(candidate)
                    break
            else:
                row.not_tested = True
                row.note = "no U2355A AI channel (12 AI limit)"
        for row in rows:
            if row.ai_channel and row.not_tested:
                # an allocated rail is testable again after a refresh
                row.not_tested = False
                row.note = ""
            if row.nominal_v and not row.min_v and not row.max_v:
                row.min_v, row.max_v = power_voltage_window(row.nominal_v)

    @staticmethod
    def _normalize_rail_orders(rows: list) -> None:
        """Order n <-> U2355A AI<n> for every captured rail (M167 §4).

        A captured rail takes its AI number as the up-sequence order, so
        a re-parse can never leave an input rail on AI07 with Order 1;
        the uncaptured rails continue after the captured orders.
        """
        used: set[int] = set()
        for row in rows:
            number = _ai_number(row.ai_channel)
            if number is not None:
                row.order = number
                used.add(number)
        nxt = 1
        for row in rows:
            if _ai_number(row.ai_channel) is not None:
                continue
            while nxt in used:
                nxt += 1
            row.order = nxt
            used.add(nxt)

    # ------------------------------------------- M175 primary declarations
    def _seed_primary_ways(self, mapping) -> None:
        """Turn node 02's declarations into confirmed card ways.

        The dropdown IS the declaration: a declared slot creates (or
        reuses) one way labelled ``Primary Input <slot>`` and confirms it.
        The operator can still clear the checkbox to skip an inlet; a
        declared net node 02 does not carry as Power only warns
        (Primary Input 2 points at J45 which node 02 does not classify
        as Power).
        """
        from mtkgui.gui.yamlbuild.primary_inputs import (
            normalize_primary_inputs)

        declared = normalize_primary_inputs(mapping)
        ways = self._config.power_inputs
        # drop the previous declarations first - a net removed from node
        # 02 must not keep a Primary Input label
        for way in ways:
            if way.primary_slot:
                way.primary_slot = 0
                if str(way.label or "").startswith("Primary Input"):
                    way.label = "Other"
        warnings: list[str] = []
        for slot in sorted(declared):
            net = declared[slot]
            way = next((item for item in ways if item.net == net), None)
            if way is None:
                way = PowerInputWay(key=f"primary{slot}", net=net)
                ways.append(way)
            way.net = net
            way.label = f"Primary Input {slot}"
            way.primary_slot = slot
            way.confirmed = True
            info = (self._power_testable or {}).get(net) or {}
            if str(info.get("category") or "") != "Power":
                warnings.append(
                    f"Primary Input {slot} points at {net} which node 02 "
                    "does not classify as Power")
        text = "\n".join(warnings)
        self.lbl_primary_warning.setText(text)
        self.lbl_primary_warning.setVisible(bool(text))
        self._refresh_power_inputs()
        self._refresh_power_drive()

    # ------------------------------------------------- editable plan cells
    @staticmethod
    def _fmt(value: float) -> str:
        """A limit with 3 decimals and at least one ("5.0", "4.995")."""
        text = f"{value:.3f}".rstrip("0").rstrip(".")
        return text if "." in text else text + ".0"

    @staticmethod
    def _parse_float(text: str) -> float | None:
        try:
            return float(str(text).strip())
        except (TypeError, ValueError):
            return None

    @staticmethod
    def _mark(widget, error: bool) -> None:
        if widget is None:
            return
        widget.setStyleSheet(
            "border: 1px solid #b91c1c;" if error else "")

    def _set_footer(self, label, text: str) -> None:
        if label is not None:
            label.setText(text)

    def _accept(self, target, label, text: str) -> None:
        """A committed edit: clear the paint, name the result, persist."""
        if hasattr(target, "setBackground"):
            target.setBackground(QBrush())
        else:
            self._mark(target, False)
        self._set_footer(label, text)
        self.content_changed.emit()
        self.refresh_tiles()

    def _reject(self, item, label, reason: str) -> None:
        """An edit that never reaches the model: paint + name the reason."""
        item.setBackground(_ERROR_BRUSH)
        self._set_footer(label, reason)

    def _channel_owners(self, exclude_net: str = "") -> dict[str, tuple]:
        """Every allocated resource channel -> (table, net) (M167).

        The power Channel column and the rails AI channel share one rack,
        so a free-text DAQM908A cell may collide with an AI channel; the
        check spans BOTH tables.  The row under test is excluded so its
        own (tentative) value never shadows the real owner."""
        owners: dict[str, tuple] = {}
        for row in self._config.rails.rows:
            channel = str(row.ai_channel or "").strip()
            if channel and channel not in owners:
                owners[channel] = ("rail", row.rail)
        for row in self._config.power_rows:
            if row.net == exclude_net:
                continue
            channel = str(row.channel or "").strip()
            if channel and channel not in owners:
                owners[channel] = ("power", row.net)
        return owners

    def _power_issues(self, row) -> list[str]:
        """The per-row power rules, reusing the export-gate vocabulary."""
        net = row.net
        issues: list[str] = []
        channel = str(row.channel or "").strip()
        if not channel:
            issues.append(f"row {net}: channel not allocated")
        else:
            owner = self._channel_owners(exclude_net=net).get(channel)
            if owner and owner != ("power", net):
                issues.append(
                    f"row {net}: channel {channel} already used by "
                    f"{owner[1]}")
            elif channel not in POWER_CHANNELS:
                issues.append(
                    f"row {net}: channel {channel} not in the DAQM908A pool")
        if row.r_gnd_min_ohm <= 0:
            issues.append(f"row {net}: R-GND min must be > 0")
        if row.nominal_v > 0:
            lo, hi = power_voltage_window(row.nominal_v)
            if not (lo - 1e-9 <= row.min_v < row.nominal_v < row.max_v
                    <= hi + 1e-9):
                issues.append(
                    f"row {net}: limits outside the "
                    f"±{VOLTAGE_TOLERANCE_PCT:g} % band")
        return issues

    def _clock_issues(self, row) -> list[str]:
        """The per-row clock rules: frequency -> resource + ppm window."""
        net = row.net
        issues: list[str] = []
        if row.nominal_hz > COUNTER_MAX_HZ:
            issues.append(
                f"clock {net}: > 6 MHz is not measurable on this rack")
        elif row.nominal_hz > 0:
            expected = map_clock_resource(row.nominal_hz)
            if row.resource and row.resource != expected:
                issues.append(
                    f"clock {net}: resource {row.resource} does not "
                    f"match {expected}")
            lo, hi = clock_limits_hz(row.nominal_hz, row.ppm)
            if row.min_hz or row.max_hz:
                if not (lo - 1e-6 <= row.min_hz < row.nominal_hz
                        < row.max_hz <= hi + 1e-6):
                    issues.append(
                        f"clock {net}: limits outside the "
                        f"±{row.ppm:g} ppm window")
        return issues

    def _rail_issues(self) -> list[str]:
        """Order n <-> U2355A AI<n>; unique channels and orders."""
        issues: list[str] = []
        channels: dict[str, str] = {}
        orders: dict[int, str] = {}
        power_channels = {str(r.channel or "").strip()
                          for r in self._config.power_rows}
        for row in self._config.rails.rows:
            channel = str(row.ai_channel or "").strip()
            if channel:
                number = _ai_number(channel)
                if number is None or number != row.order:
                    issues.append(
                        f"rail {row.rail}: channel/order mismatch")
                if channel in channels or channel in power_channels:
                    issues.append(
                        f"rail {row.rail}: channel/order mismatch")
                channels[channel] = row.rail
            if row.order in orders:
                issues.append(f"rail {row.rail}: channel/order mismatch")
            orders[row.order] = row.rail
        return issues

    # ---- power table (R-GND & Voltage)
    def _refresh_rgnd_table(self) -> None:
        rows = self._config.power_rows
        self.lbl_rgnd.setText(
            f"Source: {len(rows)} power nets from 02")
        table = self.rgnd_table
        table.blockSignals(True)
        try:
            table.setRowCount(len(rows))
            for i, r in enumerate(rows):
                net = QTableWidgetItem(r.net)
                net.setFlags(net.flags() & ~Qt.ItemFlag.ItemIsEditable)
                table.setItem(i, 0, net)
                # M173 §1: a missing test point reads "—" with the reason
                # in the tooltip instead of a silent blank cell
                tp_text = r.tp or "—"
                for col, text in ((1, tp_text),
                                  (2, self._fmt(r.r_gnd_min_ohm)),
                                  (3, self._fmt(r.nominal_v)),
                                  (4, self._fmt(r.min_v)),
                                  (5, self._fmt(r.max_v))):
                    item = QTableWidgetItem(text)
                    item.setFlags(item.flags() | Qt.ItemFlag.ItemIsEditable)
                    if col == 1 and not r.tp:
                        item.setToolTip(
                            "No test point in the parsed source - "
                            "double-click to type one")
                    if col == 2:
                        item.setToolTip(
                            self._rgnd_note.get(
                                r.net, "default 30 Ω (no rail current set)"))
                    if col == 3 and not r.nominal_v:
                        item.setToolTip("nominal (TBD)")
                    table.setItem(i, col, item)
                combo = QComboBox(table)
                combo.setEditable(True)
                combo.addItems(("",) + POWER_CHANNELS)
                combo.setCurrentText(r.channel or "")
                combo.activated.connect(
                    lambda _index, row=i: self._on_power_channel(row))
                combo.lineEdit().editingFinished.connect(
                    lambda row=i: self._on_power_channel(row))
                table.setCellWidget(i, 6, combo)
                box = QCheckBox(table)
                box.setChecked(r.not_tested)
                box.toggled.connect(
                    lambda checked, row=i: self._on_power_not_tested(
                        row, checked))
                table.setCellWidget(i, 7, box)
        finally:
            table.blockSignals(False)
        self.refresh_tiles()

    def _on_rgnd_item_changed(self, item) -> None:
        col = item.column()
        index = item.row()
        rows = self._config.power_rows
        if col not in (1, 2, 3, 4, 5) or not (0 <= index < len(rows)):
            return
        row = rows[index]
        text = item.text().strip()
        if col == 1:
            row.tp = text
            self._accept(item, self.lbl_rgnd_footer,
                         f"Saved {row.net} test point {text or '(none)'}")
            return
        value = self._parse_float(text)
        if value is None:
            self._reject(item, self.lbl_rgnd_footer,
                         f"row {row.net}: not a number")
            return
        if col == 3:
            if value < 0:
                self._reject(item, self.lbl_rgnd_footer,
                             f"row {row.net}: nominal must be >= 0")
                return
            row.nominal_v = value
            if row.nominal_v > 0:
                row.min_v, row.max_v = power_voltage_window(row.nominal_v)
                self._tbd_power.discard(row.net)
            else:
                row.min_v = row.max_v = 0.0
                self._tbd_power.add(row.net)
            self._write_power_limits(index)
            self._accept(
                item, self.lbl_rgnd_footer,
                f"Saved {row.net} nominal {self._fmt(row.nominal_v)} V")
            return
        field = {2: "r_gnd_min_ohm", 4: "min_v", 5: "max_v"}[col]
        old = getattr(row, field)
        setattr(row, field, value)
        issues = self._power_issues(row)
        if issues:
            setattr(row, field, old)
            self._reject(item, self.lbl_rgnd_footer, issues[0])
            return
        self._accept(item, self.lbl_rgnd_footer,
                     f"Saved {row.net} {text}")

    def _write_power_limits(self, index: int) -> None:
        """Render the recomputed Min/Max without re-entering the handler."""
        table = self.rgnd_table
        row = self._config.power_rows[index]
        table.blockSignals(True)
        try:
            for col, value in ((4, row.min_v), (5, row.max_v)):
                item = table.item(index, col)
                if item is not None:
                    item.setText(self._fmt(value))
                    item.setBackground(QBrush())
        finally:
            table.blockSignals(False)

    def _on_power_channel(self, index: int) -> None:
        rows = self._config.power_rows
        combo = self.rgnd_table.cellWidget(index, 6)
        if combo is None or not (0 <= index < len(rows)):
            return
        row = rows[index]
        text = combo.currentText().strip()
        if text == str(row.channel or ""):
            return
        old = row.channel
        row.channel = text
        issues = self._power_issues(row)
        if issues:
            row.channel = old
            combo.setCurrentText(old)
            self._mark(combo, True)
            self._set_footer(self.lbl_rgnd_footer, issues[0])
            return
        self._mark(combo, False)
        self._accept(combo, self.lbl_rgnd_footer,
                     f"Saved {row.net} channel {text or '(none)'}")

    def _on_power_not_tested(self, index: int, checked: bool) -> None:
        rows = self._config.power_rows
        if not (0 <= index < len(rows)):
            return
        rows[index].not_tested = checked
        self._set_footer(
            self.lbl_rgnd_footer,
            f"Saved {rows[index].net} not tested {checked}")
        self.content_changed.emit()
        self.refresh_tiles()

    # ---- clock table
    def _refresh_clock_table(self) -> None:
        rows = self._config.clock_rows
        self.lbl_clock.setText(
            f"Source: {len(rows)} single-ended clock nets from 02")
        ppm = self.ppm_spin.value()
        table = self.clock_table
        table.blockSignals(True)
        try:
            table.setRowCount(len(rows))
            for i, r in enumerate(rows):
                r.ppm = ppm
                if r.nominal_hz and not r.min_hz and not r.max_hz:
                    r.min_hz, r.max_hz = clock_limits_hz(r.nominal_hz, ppm)
                if not r.resource and r.nominal_hz:
                    r.resource = map_clock_resource(r.nominal_hz)
                # M173 §2: a resolved description keeps the marker so the
                # operator knows the source line was not a net name
                net_text = r.net or ""
                if r.unverified:
                    net_text = (f"{net_text} (unverified: source text is a "
                                "component description)").strip()
                net = QTableWidgetItem(net_text)
                net.setFlags(net.flags() & ~Qt.ItemFlag.ItemIsEditable)
                if r.unverified:
                    net.setToolTip(
                        f"Source line: {r.source_text or '(none)'}")
                table.setItem(i, 0, net)
                for col, text in ((1, r.tp),
                                  (2, self._fmt(r.nominal_hz / 1000.0)),
                                  (3, self._fmt(r.min_hz / 1000.0)),
                                  (4, self._fmt(r.max_hz / 1000.0))):
                    item = QTableWidgetItem(text)
                    item.setFlags(item.flags() | Qt.ItemFlag.ItemIsEditable)
                    if col == 2 and not r.nominal_hz:
                        item.setToolTip("nominal (TBD)")
                    table.setItem(i, col, item)
                combo = QComboBox(table)
                for choice in ("", RESOURCE_TOTALIZER, RESOURCE_COUNTER):
                    combo.addItem(choice)
                if r.resource and r.resource not in (
                        "", RESOURCE_TOTALIZER, RESOURCE_COUNTER):
                    combo.addItem(r.resource)
                combo.setCurrentText(r.resource or "")
                combo.activated.connect(
                    lambda _index, row=i: self._on_clock_resource(row))
                table.setCellWidget(i, 5, combo)
                box = QCheckBox(table)
                box.setChecked(r.not_tested)
                box.toggled.connect(
                    lambda checked, row=i: self._on_clock_not_tested(
                        row, checked))
                table.setCellWidget(i, 6, box)
        finally:
            table.blockSignals(False)

    def _on_clock_item_changed(self, item) -> None:
        col = item.column()
        index = item.row()
        rows = self._config.clock_rows
        if col not in (1, 2, 3, 4) or not (0 <= index < len(rows)):
            return
        row = rows[index]
        text = item.text().strip()
        if col == 1:
            row.tp = text
            self._accept(item, self.lbl_clock_footer,
                         f"Saved {row.net} test point {text or '(none)'}")
            return
        value = self._parse_float(text)
        if value is None:
            self._reject(item, self.lbl_clock_footer,
                         f"clock {row.net}: not a number")
            return
        old = (row.nominal_hz, row.min_hz, row.max_hz, row.resource)
        if col == 2:
            row.nominal_hz = value * 1000.0 if value > 0 else 0.0
            if row.nominal_hz:
                row.min_hz, row.max_hz = clock_limits_hz(
                    row.nominal_hz, row.ppm)
                row.resource = map_clock_resource(row.nominal_hz)
                self._tbd_clock.discard(row.net)
            else:
                row.min_hz = row.max_hz = 0.0
                row.resource = ""
                self._tbd_clock.add(row.net)
        elif col == 3:
            row.min_hz = value * 1000.0
        else:
            row.max_hz = value * 1000.0
        issues = self._clock_issues(row)
        if issues:
            (row.nominal_hz, row.min_hz, row.max_hz,
             row.resource) = old
            self._reject(item, self.lbl_clock_footer, issues[0])
            return
        if col == 2:
            self._write_clock_derived(index)
        self._accept(item, self.lbl_clock_footer,
                     f"Saved {row.net} {text}")

    def _write_clock_derived(self, index: int) -> None:
        table = self.clock_table
        row = self._config.clock_rows[index]
        table.blockSignals(True)
        try:
            for col, value in ((3, row.min_hz), (4, row.max_hz)):
                item = table.item(index, col)
                if item is not None:
                    item.setText(self._fmt(value / 1000.0))
                    item.setBackground(QBrush())
        finally:
            table.blockSignals(False)
        combo = table.cellWidget(index, 5)
        if combo is not None:
            if row.resource and combo.findText(row.resource) < 0:
                combo.addItem(row.resource)
            combo.blockSignals(True)
            combo.setCurrentText(row.resource or "")
            combo.blockSignals(False)

    def _on_clock_resource(self, index: int) -> None:
        rows = self._config.clock_rows
        combo = self.clock_table.cellWidget(index, 5)
        if combo is None or not (0 <= index < len(rows)):
            return
        row = rows[index]
        chosen = combo.currentText().strip()
        old = row.resource
        row.resource = chosen
        issues = self._clock_issues(row)
        if issues:
            row.resource = old
            combo.setCurrentText(old)
            self._mark(combo, True)
            self._set_footer(self.lbl_clock_footer, issues[0])
            return
        self._mark(combo, False)
        self._accept(combo, self.lbl_clock_footer,
                     f"Saved {row.net} resource {chosen or '(none)'}")

    def _on_clock_not_tested(self, index: int, checked: bool) -> None:
        rows = self._config.clock_rows
        if not (0 <= index < len(rows)):
            return
        rows[index].not_tested = checked
        self._set_footer(
            self.lbl_clock_footer,
            f"Saved {rows[index].net} not tested {checked}")
        self.content_changed.emit()
        self.refresh_tiles()

    def _rails_caption(self) -> str:
        """The 12-AI reality, named instead of hidden (M165 §5)."""
        rows = self._config.rails.rows
        total = len(rows)
        if not self._config.instruments.get("u2355a", True):
            return "0 waveform channels - U2355A disabled"
        captured = sum(1 for r in rows if r.ai_channel)
        if captured < total:
            return (f"{captured} of {total} rails waveform-captured - "
                    "U2355A AI limit")
        return f"{captured} rails waveform-captured"

    # ---- rails table
    def _refresh_rails_table(self) -> None:
        """Render the editable rail plan (nominal / window / AI / order)."""
        rows = self._config.rails.rows
        table = self.rails_table
        table.blockSignals(True)
        try:
            table.setRowCount(len(rows))
            for i, r in enumerate(rows):
                rail = QTableWidgetItem(r.rail)
                rail.setFlags(rail.flags() & ~Qt.ItemFlag.ItemIsEditable)
                table.setItem(i, 0, rail)
                for col, value in ((1, r.nominal_v), (2, r.min_v),
                                   (3, r.max_v)):
                    item = QTableWidgetItem(self._fmt(value))
                    item.setFlags(item.flags() | Qt.ItemFlag.ItemIsEditable)
                    if r.note:
                        item.setToolTip(r.note)
                    if col == 1 and not r.nominal_v:
                        item.setToolTip("nominal (TBD)")
                    table.setItem(i, col, item)
                combo = QComboBox(table)
                for choice in ("",) + AI_CHANNELS:
                    combo.addItem(choice)
                combo.setCurrentText(r.ai_channel or "")
                combo.activated.connect(
                    lambda _index, row=i: self._on_rail_channel(row))
                table.setCellWidget(i, 4, combo)
                spin = QSpinBox(table)
                spin.setRange(1, max(1, len(rows)))
                spin.setValue(r.order)
                spin.valueChanged.connect(
                    lambda value, row=i: self._on_rail_order(row, value))
                table.setCellWidget(i, 5, spin)
                box = QCheckBox(table)
                box.setChecked(r.not_tested)
                box.setEnabled(bool(r.ai_channel))
                box.setToolTip(r.note)
                box.toggled.connect(
                    lambda checked, row=i: self._on_rail_not_tested(
                        row, checked))
                table.setCellWidget(i, 6, box)
        finally:
            table.blockSignals(False)
        caption = getattr(self, "lbl_rails_caption", None)
        if caption is not None:
            caption.setText(self._rails_caption())

    def _rail_snapshot(self) -> list[tuple]:
        return [(r.order, r.ai_channel, r.not_tested, r.note)
                for r in self._config.rails.rows]

    def _rail_restore(self, snapshot: list[tuple]) -> None:
        for row, (order, channel, not_tested, note) in zip(
                self._config.rails.rows, snapshot):
            row.order = order
            row.ai_channel = channel
            row.not_tested = not_tested
            row.note = note

    @staticmethod
    def _rail_set_channel(row, channel: str) -> None:
        row.ai_channel = channel
        number = _ai_number(channel)
        row.not_tested = not channel
        row.note = "" if channel else "no U2355A AI channel (12 AI limit)"
        if number is not None:
            row.order = number

    def _on_rail_channel(self, index: int) -> None:
        rows = self._config.rails.rows
        combo = self.rails_table.cellWidget(index, 4)
        if combo is None or not (0 <= index < len(rows)):
            return
        row = rows[index]
        chosen = combo.currentText().strip()
        if chosen == str(row.ai_channel or ""):
            return
        snapshot = self._rail_snapshot()
        target = _ai_number(chosen)
        old_order = row.order
        self._rail_set_channel(row, chosen)
        if target is not None:
            other = next((r for r in rows
                          if r is not row and r.order == target), None)
            if other is not None:
                self._rail_set_channel(other, rail_ai_channel(old_order))
        issues = self._rail_issues()
        if issues:
            self._rail_restore(snapshot)
            self._refresh_rails_table()
            self._mark(self.rails_table.cellWidget(index, 4), True)
            self._set_footer(self.lbl_rails_footer, issues[0])
            return
        self._refresh_rails_table()
        self._accept(self.rails_table.cellWidget(index, 4),
                     self.lbl_rails_footer,
                     f"Saved {row.rail} AI channel {chosen or '(none)'}")

    def _on_rail_order(self, index: int, value: int) -> None:
        rows = self._config.rails.rows
        if not (0 <= index < len(rows)):
            return
        row = rows[index]
        if value == row.order:
            return
        snapshot = self._rail_snapshot()
        old_order = row.order
        other = next((r for r in rows
                      if r is not row and r.order == value), None)
        self._rail_set_channel(row, rail_ai_channel(value))
        if other is not None:
            self._rail_set_channel(other, rail_ai_channel(old_order))
        issues = self._rail_issues()
        if issues:
            self._rail_restore(snapshot)
            self._refresh_rails_table()
            self._mark(self.rails_table.cellWidget(index, 5), True)
            self._set_footer(self.lbl_rails_footer, issues[0])
            return
        self._refresh_rails_table()
        self._accept(self.rails_table.cellWidget(index, 5),
                     self.lbl_rails_footer,
                     f"Saved {row.rail} order {value}")

    def _on_rail_item_changed(self, item) -> None:
        col = item.column()
        index = item.row()
        rows = self._config.rails.rows
        if col not in (1, 2, 3) or not (0 <= index < len(rows)):
            return
        row = rows[index]
        text = item.text().strip()
        value = self._parse_float(text)
        if value is None:
            self._reject(item, self.lbl_rails_footer,
                         f"rail {row.rail}: not a number")
            return
        old = (row.nominal_v, row.min_v, row.max_v)
        if col == 1:
            row.nominal_v = value if value > 0 else 0.0
            if row.nominal_v:
                row.min_v, row.max_v = power_voltage_window(row.nominal_v)
                self._tbd_rails.discard(row.rail)
            else:
                row.min_v = row.max_v = 0.0
                self._tbd_rails.add(row.rail)
            issues = self._rail_issues()
            if issues:
                (row.nominal_v, row.min_v, row.max_v) = old
                self._reject(item, self.lbl_rails_footer, issues[0])
                return
            self._write_rail_limits(index)
            self._accept(item, self.lbl_rails_footer,
                         f"Saved {row.rail} nominal "
                         f"{self._fmt(row.nominal_v)} V")
            return
        if col == 2:
            row.min_v = value
        else:
            row.max_v = value
        if row.nominal_v > 0:
            lo, hi = power_voltage_window(row.nominal_v)
            if not (lo - 1e-9 <= row.min_v < row.nominal_v < row.max_v
                    <= hi + 1e-9):
                (row.nominal_v, row.min_v, row.max_v) = old
                self._reject(
                    item, self.lbl_rails_footer,
                    f"rail {row.rail}: limits outside the "
                    f"±{VOLTAGE_TOLERANCE_PCT:g} % band")
                return
        self._accept(item, self.lbl_rails_footer,
                     f"Saved {row.rail} {text}")

    def _write_rail_limits(self, index: int) -> None:
        table = self.rails_table
        row = self._config.rails.rows[index]
        table.blockSignals(True)
        try:
            for col, value in ((2, row.min_v), (3, row.max_v)):
                item = table.item(index, col)
                if item is not None:
                    item.setText(self._fmt(value))
                    item.setBackground(QBrush())
        finally:
            table.blockSignals(False)

    def _on_rail_not_tested(self, index: int, checked: bool) -> None:
        rows = self._config.rails.rows
        if not (0 <= index < len(rows)):
            return
        row = rows[index]
        row.not_tested = checked
        self._set_footer(self.lbl_rails_footer,
                         f"Saved {row.rail} not tested {checked}")
        self.content_changed.emit()
        self.refresh_tiles()

    # ------------------------------------------------------------- model io
    def set_values(self, config: EquipmentConfig) -> None:
        self._config = config
        for key, box in self._inst_boxes.items():
            box.setChecked(config.instruments.get(key, True))
        self.src_psu.setChecked(config.source == SOURCE_PSU)
        self.src_adapter.setChecked(config.source == SOURCE_ADAPTER)
        self.src_note.setVisible(config.source == SOURCE_ADAPTER)
        self.psu_group.setEnabled(config.source == SOURCE_PSU)
        self._psu_restyle()
        self.relay_box.setChecked(config.fixture.signals["relay"].enabled)
        self.psu_voltage.setValue(config.psu_voltage)
        self.psu_current.setValue(config.psu_current_limit)
        self.prompt_on.setText(config.prompt_on)
        self.prompt_off.setText(config.prompt_off)
        self.lbl_capacity.setText(capacity_line(config.instruments))
        self._refresh_rgnd_table()
        self._refresh_clock_table()
        self._refresh_rails_table()
        self._refresh_power_inputs()
        self._refresh_power_drive()
        self._sync_gating()
        self.refresh_tiles()

    def values(self) -> EquipmentConfig:
        return self._config

    def validate(self) -> tuple[bool, str]:
        ok, item = validate(self._config)
        if not ok:
            return False, f"Not complete: {item}"
        # M171 §3: a manually added way must exist in node 02's parse
        parsed = set(self._parsed_power_nets())
        if parsed:
            for way in self._config.power_inputs:
                if way.confirmed and way.net and way.net not in parsed:
                    return False, (
                        f"Not complete: way {way.label}: {way.net} is not "
                        "in the parsed netlist")
        return True, ""
