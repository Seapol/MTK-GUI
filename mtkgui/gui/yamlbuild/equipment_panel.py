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

from PySide6.QtCore import QSignalBlocker, Qt, Signal
from PySide6.QtWidgets import (
    QAbstractItemView,
    QButtonGroup,
    QCheckBox,
    QComboBox,
    QDialog,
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
    DEFAULT_PROMPT_OFF, DEFAULT_PROMPT_ON, FIXTURE_SIGNALS,
    FIXTURE_TYPE_ATE, INSTRUMENT_KEYS, INSTRUMENT_LABEL,
    INSTRUMENT_PARENT, RESOURCE_COUNTER, RESOURCE_OUT_OF_RANGE,
    RESOURCE_TOTALIZER, SOURCE_ADAPTER, SOURCE_PSU, EquipmentConfig,
    RailRow, capacity_line, map_clock_resource, power_point_channel,
    rail_ai_channel, rail_limits_v, validate)

TABS_LOCKED_TEXT = "Run an instrument check first (Instruments)"

#: key, tile title, one-line purpose, dialog width, dialog height
MODULES: tuple[tuple[str, str, str, int, int], ...] = (
    ("instruments", "Instruments",
     "Rack inventory: what is installed, how much capacity is left and "
     "whether every instrument answers.", 760, 470),
    ("power", "Power On/Off DUT",
     "Main input source, current limit, fixture relay and the two operator "
     "prompts.", 700, 560),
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
        """Keep each tile's badge and one-line status in step with the config."""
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

    def _make_dialog(self, key: str) -> QDialog:
        spec = next(m for m in MODULES if m[0] == key)
        _key, title, blurb, width, _height = spec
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
        lay.addWidget(hint(blurb, width))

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

        # M158c: the height follows the page content (+130 px chrome)
        # instead of the MODULES hint, which left ~400 px of dead space.
        content_h = max(self.page(key).minimumSizeHint().height(),
                        self.page(key).minimumSize().height(),
                        self.page(key).sizeHint().height())
        dlg.resize(width, content_h + 130)
        dlg.setMinimumSize(min(width, 680), min(content_h + 110, 480))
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
        self.lbl_capacity = QLabel(capacity_line(self._config.instruments), card)
        self.lbl_capacity.setWordWrap(True)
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
        # adapter forces the PSU off
        if (key == "n5747a" and self._config.source == SOURCE_ADAPTER
                and self._config.instruments["n5747a"]):
            self._inst_boxes["n5747a"].setChecked(False)
            self._config.instruments["n5747a"] = False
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

        psu = QGroupBox("PSU settings", page)
        psu_form = QFormLayout(psu)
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
        # M158a: read-only outcome of Check availability
        self.lbl_psu_status = QLabel("", psu)
        self.lbl_psu_status.setWordWrap(True)
        self.lbl_psu_status.setProperty("tone", "muted")
        psu_form.addRow("Status", self.lbl_psu_status)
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

        lay.addWidget(hint(
            "rails are derived by the DUT (LDO / DCDC / PMIC), not set here",
            660))
        return page

    def _on_source(self) -> None:
        self._config.source = (
            SOURCE_PSU if self.src_psu.isChecked() else SOURCE_ADAPTER)
        if self._config.source == SOURCE_ADAPTER:
            self._inst_boxes["n5747a"].setChecked(False)
            self._config.instruments["n5747a"] = False
        self.src_note.setVisible(self._config.source == SOURCE_ADAPTER)
        self.psu_group.setEnabled(self._config.source == SOURCE_PSU)
        self._psu_restyle()
        self._changed()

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

    def _on_prompt(self) -> None:
        self._config.prompt_on = self.prompt_on.text()
        self._config.prompt_off = self.prompt_off.text()
        self._changed()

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
        lay.addWidget(self.rgnd_table, 1)
        lay.addWidget(hint(
            "step 1 measures two-wire R-GND on all 80 points; step 2 applies "
            "the rail and judges the voltage window (±0.1 %)", 1140))
        return page

    def _table(self, parent: QWidget, columns: tuple[str, ...]) -> QTableWidget:
        table = QTableWidget(0, len(columns), parent)
        table.setHorizontalHeaderLabels(columns)
        table.setEditTriggers(QAbstractItemView.EditTrigger.NoEditTriggers)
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
        lay.addWidget(self.clock_table, 1)
        lay.addWidget(hint(
            "resources map by nominal frequency: U2355A counter below 6 MHz, "
            "DAQM907A totalizer below 100 kHz", 1140))
        return page

    def _on_ppm(self) -> None:
        self._refresh_clock_table()
        self.refresh_tiles()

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
        self.lbl_rails_caption = QLabel(self._rails_caption(), page)
        self.lbl_rails_caption.setObjectName("muted")
        self.lbl_rails_caption.setWordWrap(True)
        lay.addWidget(self.lbl_rails_caption)
        self.rails_table = self._table(page, columns)
        lay.addWidget(self.rails_table, 1)
        lay.addWidget(hint(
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
        lay.addWidget(hint(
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
        lay.addWidget(hint(
            "Station-level settings — configured on the Equipment page.",
            660))

        found = QGroupBox("Benched peripherals", page)
        grid = QGridLayout(found)
        grid.setHorizontalSpacing(24)
        grid.setVerticalSpacing(8)
        self.periph_labels: dict[str, QLabel] = {}
        self.periph_states: dict[str, QLabel] = {}
        for index, (key, label) in enumerate(PERIPHERAL_LABELS):
            name = QLabel(label, found)
            state = QLabel("off", found)
            state.setProperty("tone", "muted")
            self.periph_labels[key] = name
            self.periph_states[key] = state
            grid.addWidget(name, index // 2, (index % 2) * 2)
            grid.addWidget(state, index // 2, (index % 2) * 2 + 1)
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
        """Fill node 04 from node 02's parse (M164).

        The three tables follow the parsed nets: power rows (and one rail
        per power net) plus clock rows.  Operator choices already stored
        in the persisted config win for the nets that survive; a net the
        operator never touched gets the deterministic default channel.
        An empty parse dict (no ``power_nets`` key at all) is a fresh
        project and leaves the tables alone; a parse that produced zero
        nets replaces them with zero rows (never stale rows).
        """
        if not isinstance(parsed, dict) or "power_nets" not in parsed:
            return
        power = [str(name).strip() for name in parsed.get("power_nets") or []
                 if str(name).strip()]
        clock = [str(name).strip() for name in parsed.get("clock_nets") or []
                 if str(name).strip()]
        # M165: the gate compares these counts against the allocated rows
        self._config.parsed_power_nets = len(power)
        self._config.parsed_clock_nets = len(clock)
        self._merge_power_nets(power)
        self._merge_clock_nets(clock)
        self._merge_rail_nets(power)
        self._refresh_rgnd_table()
        self._refresh_clock_table()
        self._refresh_rails_table()
        self.refresh_tiles()

    def _merge_power_nets(self, names: list[str]) -> None:
        from mtkgui.gui.yamlbuild.equipment_config import PowerRow
        previous = {r.net: r for r in self._config.power_rows}
        rows: list = []
        for name in names:
            old = previous.get(name)
            rows.append(old if old is not None else PowerRow(net=name))
        self._assign_power_channels(rows)
        self._config.power_rows = rows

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

    def _merge_clock_nets(self, names: list[str]) -> None:
        from mtkgui.gui.yamlbuild.equipment_config import ClockRow
        previous = {r.net: r for r in self._config.clock_rows}
        rows: list = []
        for name in names:
            old = previous.get(name)
            rows.append(old if old is not None else ClockRow(net=name))
        for row in rows:
            if not row.resource:
                row.resource = map_clock_resource(row.nominal_hz)
        self._config.clock_rows = rows

    def _merge_rail_nets(self, names: list[str]) -> None:
        """One rail row per power net, in up-sequence order (M164)."""
        previous = {r.rail: r for r in self._config.rails.rows}
        rows: list = []
        for name in names:
            old = previous.get(name)
            if old is not None:
                rows.append(old)
            else:
                rows.append(RailRow(rail=name))
        self._assign_rail_channels(rows)
        for order, row in enumerate(rows, start=1):
            row.order = order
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
                row.min_v, row.max_v = rail_limits_v(row.nominal_v)

    def _refresh_rgnd_table(self) -> None:
        rows = self._config.power_rows
        self.lbl_rgnd.setText(
            f"Source: {len(rows)} power nets from 02")
        self.rgnd_table.setRowCount(len(rows))
        for i, r in enumerate(rows):
            vals = (r.net, r.tp, str(r.r_gnd_min_ohm),
                    f"{r.nominal_v:g}", f"{r.min_v:g}", f"{r.max_v:g}",
                    r.channel or "", str(r.not_tested))
            for col, v in enumerate(vals):
                item = QTableWidgetItem(v)
                item.setFlags(item.flags() & ~Qt.ItemFlag.ItemIsEditable)
                self.rgnd_table.setItem(i, col, item)
        self.refresh_tiles()

    def _refresh_clock_table(self) -> None:
        from mtkgui.gui.yamlbuild.equipment_config import (
            clock_limits_hz)
        rows = self._config.clock_rows
        self.lbl_clock.setText(
            f"Source: {len(rows)} single-ended clock nets from 02")
        ppm = self.ppm_spin.value()
        self.clock_table.setRowCount(len(rows))
        for i, r in enumerate(rows):
            r.ppm = ppm
            lo, hi = clock_limits_hz(r.nominal_hz, ppm) if r.nominal_hz \
                else (0.0, 0.0)
            if r.resource == "":
                r.resource = map_clock_resource(r.nominal_hz)
            vals = (r.net, r.tp, f"{r.nominal_hz / 1000:g}",
                    f"{lo / 1000:g}", f"{hi / 1000:g}",
                    r.resource or "", str(r.not_tested))
            for col, v in enumerate(vals):
                item = QTableWidgetItem(v)
                item.setFlags(item.flags() & ~Qt.ItemFlag.ItemIsEditable)
                self.clock_table.setItem(i, col, item)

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

    def _refresh_rails_table(self) -> None:
        """Render the rail rows (M164: they were never filled before)."""
        rows = self._config.rails.rows
        self.rails_table.setRowCount(len(rows))
        for i, r in enumerate(rows):
            vals = (r.rail, f"{r.nominal_v:g}", f"{r.min_v:g}",
                    f"{r.max_v:g}", r.ai_channel or "", str(r.order),
                    "yes" if r.not_tested else "")
            for col, v in enumerate(vals):
                item = QTableWidgetItem(v)
                item.setFlags(item.flags() & ~Qt.ItemFlag.ItemIsEditable)
                if r.note:
                    item.setToolTip(r.note)
                if col == 6 and r.note:
                    # the operator did not choose this skip: the cell is
                    # visibly disabled and carries the reason
                    item.setFlags(item.flags()
                                  & ~Qt.ItemFlag.ItemIsEnabled)
                self.rails_table.setItem(i, col, item)
        caption = getattr(self, "lbl_rails_caption", None)
        if caption is not None:
            caption.setText(self._rails_caption())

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
        self._sync_gating()
        self.refresh_tiles()

    def values(self) -> EquipmentConfig:
        return self._config

    def validate(self) -> tuple[bool, str]:
        ok, item = validate(self._config)
        if not ok:
            return False, f"Not complete: {item}"
        return True, ""
