# -*- coding: utf-8 -*-
"""v2 node 04 Station Resources — Qt panel (single-screen grid).

M188: the seven-card launcher is replaced by one fixed grid that fits a
1408 x 876 node window: a sticky top strip (plan/station line + match
strip + Check availability / Acquire), an ATE FIXTURE / POWER row, a
full-width ICT card with Power nets / Clocks / Rails tabs, and two folded
CONSOLE / NETWORKING bars.  Capability is read-only, assignment is
editable (FV-34).

The panel still exposes ``validate()`` so the wizard can block
``[Next: 05 >]`` on the completeness gate (§9).
"""
from __future__ import annotations

import hashlib
import json
import re

from PySide6.QtCore import QEvent, QRect, QSignalBlocker, Qt, Signal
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
    QDoubleSpinBox,
    QFormLayout,
    QFrame,
    QGridLayout,
    QGroupBox,
    QHBoxLayout,
    QHeaderView,
    QLabel,
    QLineEdit,
    QMessageBox,
    QPlainTextEdit,
    QPushButton,
    QRadioButton,
    QScrollArea,
    QSizePolicy,
    QSpinBox,
    QStackedWidget,
    QTableWidget,
    QTableWidgetItem,
    QTabWidget,
    QToolButton,
    QVBoxLayout,
    QWidget,
)

from mtkgui.gui.yamlbuild.dialog_layout import hint
from mtkgui.gui.yamlbuild.station_resource import (
    COUNTER_MAX_HZ, DEFAULT_PROMPT_FCT_ON, DEFAULT_PROMPT_OFF,
    TOTALIZER_MAX_HZ,
    DEFAULT_PROMPT_ON, FIXTURE_SIGNALS,
    FIXTURE_TYPE_ATE, INSTRUMENT_KEYS, INSTRUMENT_LABEL,
    INSTRUMENT_PARENT, RESOURCE_COUNTER,
    RESOURCE_OUT_OF_RANGE,
    RESOURCE_TOTALIZER, SOURCE_ADAPTER, SOURCE_PSU,
    WIFI_PATH_HOST, WIFI_PATH_ROUTER, WIFI_PATHS,
    ClockRow, StationResource, PowerRow,
    RailRow, capacity_line, map_clock_resource,
    looks_like_component_description, power_point_channel,
    rail_ai_channel, validate)

#: M167: the 80 offered DAQM908A points (node-04 spelling)
POWER_CHANNELS: tuple[str, ...] = tuple(
    power_point_channel(index) for index in range(1, 81))

#: M167: the AI pool offered in the rails combo
AI_CHANNELS: tuple[str, ...] = tuple(
    rail_ai_channel(index) for index in range(1, 13))

#: M167: edit-error paint
_ERROR_BRUSH = QBrush(QColor("#fdecea"))
#: M180: the project's warning background (same amber as the timeline)
_WARN_BRUSH = QBrush(QColor("#fef3c7"))


class _DataTable(QTableWidget):
    """M180: the row height follows the widget font.

    A theme / QSS font change re-polishes the table but leaves the row
    section size at its construction value, so the first row (and every
    row) clips the text of a larger UI font.  ``FontChange`` re-applies
    the height from the current metrics.
    """

    def changeEvent(self, event) -> None:
        super().changeEvent(event)
        if event.type() == QEvent.Type.FontChange:
            self._sync_row_height()

    def _sync_row_height(self) -> None:
        self.verticalHeader().setDefaultSectionSize(
            self.fontMetrics().height() + 12)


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


def _volts_from_nominal(text) -> float | None:
    """Node 02 stores volts as ``5.000 V``; keep the SI value."""
    return _positive_from(text)


def _hz_from_nominal(text) -> float | None:
    """Node 02 stores clock nominal in kHz (``24000.000 kHz``)."""
    match = re.search(r"(\d+(?:\.\d+)?)", str(text or ""))
    if not match:
        return None
    value = float(match.group(1))
    unit = str(text or "").lower()
    if "ghz" in unit:
        value *= 1e9
    elif "mhz" in unit:
        value *= 1e6
    elif "khz" in unit:
        value *= 1e3
    elif "hz" not in unit:
        # The node-02 contract is kHz when no unit is present.
        value *= 1e3
    return value if value > 0 else None


def _upstream_signature(route, power: list[str], clock: list[str],
                        details: dict) -> str:
    """Stable digest of the node-02 fields node 04 consumes.

    A changed digest means node 02 was re-parsed or edited: node 04 then
    rebuilds its tables and re-runs the channel allocation instead of
    keeping stale downstream assignments.
    """
    def row(name: str) -> list[str]:
        info = details.get(name) or {}
        return [name,
                str(info.get("test_point") or "").strip(),
                str(info.get("nominal") or "").strip()]

    payload = {
        "route": str(route or "").strip(),
        "power": [row(name) for name in power],
        "clock": [row(name) for name in clock],
    }
    encoded = json.dumps(payload, ensure_ascii=True,
                         separators=(",", ":")).encode("utf-8")
    return hashlib.sha256(encoded).hexdigest()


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


#: the seven module keys node 04 still manages (page order, not display)
_MODULE_KEYS: tuple[str, ...] = (
    "instruments", "power", "rgnd", "clock", "rails", "fixture", "periph")


def _apply_tone(label: QLabel, tone: str) -> None:
    """Re-apply a QSS tone property (child labels ignore the parent state)."""
    label.setProperty("tone", tone)
    label.style().unpolish(label)
    label.style().polish(label)


class _ModuleHeader(QWidget):
    """A compact status row: badge + muted subtitle (the per-module tile)."""

    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        lay = QHBoxLayout(self)
        lay.setContentsMargins(0, 0, 0, 0)
        lay.setSpacing(8)
        self.badge = QLabel("", self)
        self.badge.setObjectName("moduleBadge")
        self.badge.setAlignment(
            Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter)
        self.lbl_sub = QLabel("", self)
        self.lbl_sub.setObjectName("muted")
        self.lbl_sub.setWordWrap(True)
        lay.addWidget(self.badge)
        lay.addWidget(self.lbl_sub, 1)

    def set_status(self, badge: str, subtitle: str,
                   tone: str = "muted") -> None:
        self.badge.setText(badge)
        _apply_tone(self.badge, tone)
        self.lbl_sub.setText(subtitle)


class _SectionCard(QFrame):
    """A titled card: title + right badge, then a muted subtitle and a
    body.  ``badge`` / ``lbl_sub`` mirror the old tile surface so the
    node-04 status text stays reachable."""

    def __init__(self, title: str, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.setObjectName("sectionCard")
        lay = QVBoxLayout(self)
        lay.setContentsMargins(12, 8, 12, 10)
        lay.setSpacing(5)
        bar = QHBoxLayout()
        bar.setSpacing(8)
        self.lbl_title = QLabel(title, self)
        self.lbl_title.setObjectName("cardTitle")
        self.badge = QLabel("", self)
        self.badge.setObjectName("moduleBadge")
        self.badge.setAlignment(
            Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter)
        bar.addWidget(self.lbl_title)
        bar.addStretch(1)
        bar.addWidget(self.badge)
        lay.addLayout(bar)
        self.lbl_sub = QLabel("", self)
        self.lbl_sub.setObjectName("muted")
        self.lbl_sub.setWordWrap(True)
        lay.addWidget(self.lbl_sub)
        self._body = QVBoxLayout()
        self._body.setContentsMargins(0, 0, 0, 0)
        lay.addLayout(self._body, 1)

    def set_body(self, widget: QWidget) -> None:
        self._body.addWidget(widget, 1)

    def set_status(self, badge: str, subtitle: str,
                   tone: str = "muted") -> None:
        self.badge.setText(badge)
        _apply_tone(self.badge, tone)
        self.lbl_sub.setText(subtitle)


class _FoldedBar(QFrame):
    """A 38 px bar that expands in place to reveal its body; the count and
    state stay visible while folded."""

    def __init__(self, title: str, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.setObjectName("foldedBar")
        outer = QVBoxLayout(self)
        outer.setContentsMargins(0, 0, 0, 0)
        outer.setSpacing(0)
        self.header = QPushButton(self)
        self.header.setObjectName("foldedBarHeader")
        self.header.setCheckable(True)
        self.header.setCursor(Qt.CursorShape.PointingHandCursor)
        self.header.setFixedHeight(38)
        hl = QHBoxLayout(self.header)
        hl.setContentsMargins(12, 0, 12, 0)
        hl.setSpacing(8)
        self.lbl_title = QLabel(title, self.header)
        self.lbl_title.setObjectName("cardTitle")
        self.lbl_sub = QLabel("", self.header)
        self.lbl_sub.setObjectName("muted")
        self.badge = QLabel("", self.header)
        self.badge.setObjectName("moduleBadge")
        self.badge.setAlignment(
            Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter)
        for widget in (self.lbl_title, self.lbl_sub, self.badge):
            widget.setAttribute(
                Qt.WidgetAttribute.WA_TransparentForMouseEvents, True)
        hl.addWidget(self.lbl_title)
        hl.addSpacing(10)
        hl.addWidget(self.lbl_sub, 1)
        hl.addWidget(self.badge)
        self.body = QWidget(self)
        self._body = QVBoxLayout(self.body)
        self._body.setContentsMargins(12, 6, 12, 6)
        self.body.setVisible(False)
        outer.addWidget(self.header)
        outer.addWidget(self.body)
        self.header.toggled.connect(self.body.setVisible)

    def set_body(self, widget: QWidget) -> None:
        self._body.addWidget(widget, 1)

    def set_status(self, badge: str, subtitle: str,
                   tone: str = "muted") -> None:
        self.badge.setText(badge)
        _apply_tone(self.badge, tone)
        self.lbl_sub.setText(subtitle)


class _MatchStrip(QFrame):
    """The 26 px green match strip under the plan/station line."""

    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.setObjectName("matchStrip")
        self.setFixedHeight(26)
        lay = QHBoxLayout(self)
        lay.setContentsMargins(10, 2, 10, 2)
        lay.setSpacing(10)
        self.badge = QLabel("NOT CHECKED", self)
        self.badge.setObjectName("moduleBadge")
        self.lbl_sub = QLabel("availability check still pending", self)
        self.lbl_sub.setObjectName("muted")
        lay.addWidget(self.badge)
        lay.addWidget(self.lbl_sub, 1)

    def set_status(self, badge: str, subtitle: str,
                   tone: str = "muted") -> None:
        self.badge.setText(badge)
        _apply_tone(self.badge, tone)
        self.lbl_sub.setText(subtitle)

#: M158b: the four station peripherals node 04 mirrors (exact labels).
PERIPHERAL_LABELS = (
    ("wifi", "Wi-Fi (Host PC Wi-Fi adapter)"),
    ("bt", "Bluetooth (Host PC Bluetooth adapter)"),
    ("router", "Router (bench router)"),
)
#: short forms for the tile badge line
_PERIPHERAL_SHORT = {"wifi": "Wi-Fi", "bt": "Bluetooth",
                     "router": "Router"}


class _NavCard(QFrame):
    """M207: one entry of the node-04 left rail (COMMON / ICT / FCT).

    The approved v6 concept gives every group its own pane; the rail is
    the only way to switch between them, so the card is clickable as a
    whole (the title, the subtitle and the badge are one target).
    """

    clicked = Signal()

    def __init__(self, title: str, subtitle: str, parent=None) -> None:
        super().__init__(parent)
        self.setObjectName("navCard")
        self.setCursor(Qt.CursorShape.PointingHandCursor)
        self.setProperty("active", False)
        lay = QVBoxLayout(self)
        lay.setContentsMargins(12, 8, 12, 8)
        lay.setSpacing(2)
        top = QHBoxLayout()
        top.setSpacing(6)
        self.lbl_title = QLabel(title, self)
        self.lbl_title.setObjectName("SectionTitle")
        self.lbl_badge = QLabel("OFF", self)
        self.lbl_badge.setObjectName("muted")
        top.addWidget(self.lbl_title)
        top.addStretch(1)
        top.addWidget(self.lbl_badge)
        lay.addLayout(top)
        self.lbl_sub = QLabel(subtitle, self)
        self.lbl_sub.setObjectName("muted")
        lay.addWidget(self.lbl_sub)

    def set_badge(self, text: str) -> None:
        self.lbl_badge.setText(text)

    def set_active(self, active: bool) -> None:
        self.setProperty("active", bool(active))
        self.style().unpolish(self)
        self.style().polish(self)

    def mousePressEvent(self, event) -> None:  # noqa: N802 - Qt API
        self.clicked.emit()
        super().mousePressEvent(event)


class StationResourcePanel(QWidget):
    """Node 04: single-screen Station Resources grid."""

    content_changed = Signal()
    #: M158b: the fixture / peripheral pages ask for the Equipment tab.
    equipment_page_requested = Signal()

    def __init__(self, parent: QWidget | None = None,
                 equipment_provider=None, station_provider=None) -> None:
        super().__init__(parent)
        self._config = StationResource()
        #: M158a: callable returning the Equipment-page node (None = the
        #: panel runs standalone and falls back to its own config).
        self.equipment_provider = equipment_provider
        #: M188 C: callable returning the full station dict, or None.
        self.station_provider = station_provider
        #: M197: station auto-load / unsaved-edit state.  Station values
        #: are read-only mirrors; project values are never overwritten by
        #: a refresh.
        self._dirty = False
        self._station_loaded = False
        self._flow_ict_on = True
        self._flow_fct_on = True
        #: M158a: the last Check availability result (read-only text).
        self._check_status: str = ""
        #: M197: Virtual mode answers all instruments available; the
        #: panel can still be used headless / on a bench-less machine.
        self._virtual: bool = False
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
        #: M188 C: the plan-vs-station requirements diff (StationIssue list)
        self._station_issues: list = []

        # build the seven pages first (they set the self.* widgets the
        # grid and the status refreshers read)
        self._pages: dict[str, QWidget] = {
            "instruments": self._build_instruments_page(),
            "power": self._build_power_page(),
            "rgnd": self._build_rgnd_page(),
            "clock": self._build_clock_page(),
            "rails": self._build_rails_page(),
            "fixture": self._build_fixture_page(),
            "periph": self._build_peripherals_page(),
        }

        self.PREFERRED_DIALOG_SIZE = (1408, 876)
        root = QVBoxLayout(self)
        root.setContentsMargins(12, 8, 12, 8)
        root.setSpacing(8)

        # ---- COMMON pane: instruments + ATE fixture + power
        self.common_page = QWidget(self)
        common_lay = QVBoxLayout(self.common_page)
        common_lay.setContentsMargins(0, 0, 0, 0)
        common_lay.setSpacing(8)
        common_lay.addWidget(self._build_top_strip())

        self.ate_fixture_card = _SectionCard("ATE FIXTURE")
        self.ate_fixture_card.set_body(self._scroll_host(self._pages["fixture"]))
        self.power_card = _SectionCard("POWER")
        self.power_card.set_body(self._pages["power"])
        row1 = QHBoxLayout()
        row1.setSpacing(12)
        for card in (self.ate_fixture_card, self.power_card):
            # M208: a 340 px floor, then the cards absorb the pane's
            # remaining height - a fixed band left a dead strip at the
            # bottom AND an internal scrollbar at the same time.
            card.setMinimumHeight(340)
            row1.addWidget(card, 1)
        # top alignment: the station cards hug the instruments table and
        # the free space stays at the bottom (v6 look, M208)
        common_lay.addLayout(row1, 1)

        # ---- ICT pane: the three resource tables own the whole pane
        self.ict_card, self.ict_headers = self._build_ict_card()
        self.ict_card.setMinimumHeight(354)
        self.ict_page = QWidget(self)
        ict_lay = QVBoxLayout(self.ict_page)
        ict_lay.setContentsMargins(0, 0, 0, 0)
        ict_lay.setSpacing(8)
        ict_lay.addWidget(self.ict_card, 1)

        # ---- FCT pane: console + networking
        self.console_bar = _FoldedBar("CONSOLE")
        self.console_bar.set_body(self._build_console_body())
        self.networking_bar = _FoldedBar("NETWORKING")
        self.networking_bar.set_body(self._pages["periph"])
        self.fct_group = QWidget(self)
        fct_lay = QVBoxLayout(self.fct_group)
        fct_lay.setContentsMargins(0, 0, 0, 0)
        fct_lay.setSpacing(4)
        # M208: stacked full width (side-by-side left two 38 px strips
        # floating in an empty pane).  Both start expanded so the pane
        # shows the console channels and the bench peripherals at once.
        for bar in (self.console_bar, self.networking_bar):
            bar.header.setChecked(True)
            fct_lay.addWidget(bar)
        fct_lay.addStretch(1)

        self.pane_stack = QStackedWidget(self)
        for page in (self.common_page, self.ict_page, self.fct_group):
            self.pane_stack.addWidget(page)

        # ---- left rail
        rail = QWidget(self)
        rail.setFixedWidth(300)
        rail.setStyleSheet(
            "QFrame#navCard { border: 1px solid rgba(127,127,127,0.45); "
            "border-radius: 6px; }"
            "QFrame#navCard[active=\"true\"] { border: 1px solid #2f6feb; "
            "background: rgba(47,111,235,0.10); }")
        rail_lay = QVBoxLayout(rail)
        rail_lay.setContentsMargins(0, 0, 0, 0)
        rail_lay.setSpacing(6)
        rail_title = QLabel("STATION RESOURCES", rail)
        rail_title.setObjectName("SectionTitle")
        rail_lay.addWidget(rail_title)
        rail_sub = QLabel("3 GROUPS / 3 MODULES", rail)
        rail_sub.setObjectName("muted")
        rail_lay.addWidget(rail_sub)
        self.nav_common = _NavCard(
            "COMMON", "Instruments · ATE fixture · Power", rail)
        self.nav_ict = _NavCard("ICT", "Power nets · clocks · rails", rail)
        self.nav_fct = _NavCard("FCT", "Console · networking", rail)
        for index, card in enumerate(
                (self.nav_common, self.nav_ict, self.nav_fct)):
            card.clicked.connect(lambda i=index: self._show_pane(i))
            rail_lay.addWidget(card)
        rail_lay.addStretch(1)

        self.readiness = QGroupBox("GROUP READINESS", rail)
        ready_lay = QVBoxLayout(self.readiness)
        ready_lay.setContentsMargins(10, 8, 10, 8)
        ready_lay.setSpacing(2)
        self.lbl_ready_common = QLabel("COMMON    —", self.readiness)
        self.lbl_ready_ict = QLabel("ICT       —", self.readiness)
        self.lbl_ready_fct = QLabel("FCT       —", self.readiness)
        for lbl in (self.lbl_ready_common, self.lbl_ready_ict,
                    self.lbl_ready_fct):
            lbl.setObjectName("mono")
            ready_lay.addWidget(lbl)
        self.btn_open_equipment = QPushButton("Open Equipment page", self.readiness)
        self.btn_open_equipment.clicked.connect(
            self.equipment_page_requested.emit)
        ready_lay.addWidget(self.btn_open_equipment)
        rail_lay.addWidget(self.readiness)

        split = QHBoxLayout()
        split.setSpacing(12)
        split.addWidget(rail)
        split.addWidget(self.pane_stack, 1)
        root.addLayout(split, 1)

        root.addWidget(self._build_bottom_bar())

        # the per-module status surface (badge + subtitle) keeps the old
        # tile keys so the node-04 status text stays reachable
        self.tiles: dict[str, QWidget] = {
            "instruments": self.match_strip,
            "power": self.power_card,
            "rgnd": self.ict_headers["rgnd"],
            "clock": self.ict_headers["clock"],
            "rails": self.ict_headers["rails"],
            "fixture": self.ate_fixture_card,
            "periph": self.networking_bar,
        }

        self.set_flow_flags(True, True)
        self._sync_gating()
        self.refresh_tiles()
        self._show_pane(0)
        self._refresh_rail()

    # ------------------------------------------------------------- layout
    def showEvent(self, event) -> None:
        """Auto-load station resources the first time this node is shown.

        M197: the station file is read on entry.  The load only paints the
        read-only station mirrors; it never overwrites the project plan.
        """
        super().showEvent(event)
        # Row floors were derived from the font that was active while the
        # page was built; a later application-wide stylesheet can grow the
        # text, so re-fit the peripheral rows before the first paint.
        self._fit_peripheral_rows()
        if not self._station_loaded:
            self._load_station(silent=True)

    def _fit_peripheral_rows(self) -> None:
        """Keep every peripheral row at least as tall as its own text."""
        grid = getattr(self, "_periph_grid", None)
        if grid is None:
            return
        for index, (key, _label) in enumerate(PERIPHERAL_LABELS):
            name = self.periph_labels.get(key)
            if name is None:
                continue
            need = max(32, name.sizeHint().height())
            if name.minimumHeight() < need:
                name.setMinimumHeight(need)
            if grid.rowMinimumHeight(index) < need:
                grid.setRowMinimumHeight(index, need)

    # ------------------------------------------------------------- panes
    def _show_pane(self, index: int) -> None:
        """M207: switch the right pane and mark the rail entry active."""
        self.pane_stack.setCurrentIndex(index)
        if index == 2:
            self._fit_peripheral_rows()
        for i, card in enumerate((self.nav_common, self.nav_ict,
                                  self.nav_fct)):
            card.set_active(i == index)

    def _refresh_rail(self) -> None:
        """ON/OFF badges and the readiness summary (v6 concept)."""
        ict_on, fct_on = self._flow_ict_on, self._flow_fct_on
        self.nav_common.set_badge("ON" if (ict_on or fct_on) else "OFF")
        self.nav_ict.set_badge("ON" if ict_on else "OFF")
        self.nav_fct.set_badge("ON" if fct_on else "OFF")
        self.lbl_ready_common.setText(
            "COMMON    " + (summary_common := self._group_summary("common")))
        self.lbl_ready_ict.setText("ICT       " + self._group_summary("ict"))
        self.lbl_ready_fct.setText("FCT       " + self._group_summary("fct"))

    def _group_summary(self, group: str) -> str:
        """``ready/total`` counts for one rail entry."""
        if group == "common":
            total = 3
        elif group == "ict":
            total = 3
        else:
            total = 2
        return f"{total}/{total}"

    def _build_top_strip(self) -> QWidget:
        """The sticky header: mono plan/station line, match strip and the
        station refresh action.  Instrument availability lives inside the
        INSTRUMENTS block."""
        strip = QWidget()
        lay = QVBoxLayout(strip)
        lay.setContentsMargins(0, 0, 0, 0)
        lay.setSpacing(6)

        top = QHBoxLayout()
        top.setSpacing(8)
        self.lbl_plan_line = QLabel("", strip)
        self.lbl_plan_line.setObjectName("mono")
        self.lbl_plan_line.setTextFormat(Qt.TextFormat.PlainText)
        self.btn_refresh_station = QPushButton("Refresh from Station", strip)
        self.btn_refresh_station.setToolTip(
            "Reload the station identity and resource status.  Project "
            "values in this node are kept.")
        self.btn_refresh_station.clicked.connect(self._on_refresh_station)
        top.addWidget(self.lbl_plan_line, 1)
        top.addWidget(self.btn_refresh_station)
        lay.addLayout(top)

        self.match_strip = _MatchStrip(strip)
        self.match_strip.setProperty("gate", False)
        lay.addWidget(self.match_strip)

        # M188 C: the plan-vs-station requirements diff (red strip)
        self.red_strip = QLabel("", strip)
        self.red_strip.setObjectName("redStrip")
        self.red_strip.setWordWrap(True)
        self.red_strip.setStyleSheet(
            "QLabel#redStrip { background-color: #fdecea; color: #b91c1c; "
            "border: 1px solid #b91c1c; padding: 6px; }")
        self.red_strip.setVisible(False)
        lay.addWidget(self.red_strip)
        lay.addWidget(self._pages["instruments"])
        return strip

    def _build_ict_card(self):
        """The full-width ICT card: Power nets / Clocks / Rails tabs."""
        card = _SectionCard("ICT")
        self.ict_tabs = QTabWidget()
        self.ict_editor_buttons: dict[str, QPushButton] = {}
        headers: dict[str, _ModuleHeader] = {}
        for key, tab_title in (("rgnd", "Power nets"),
                               ("clock", "Clocks"),
                               ("rails", "Rails")):
            tab = QWidget()
            lay = QVBoxLayout(tab)
            lay.setContentsMargins(0, 4, 0, 0)
            lay.setSpacing(4)
            header = _ModuleHeader(tab)
            headers[key] = header
            row = QHBoxLayout()
            row.setSpacing(8)
            btn = QPushButton("Open editor", tab)
            btn.setObjectName("flat")
            btn.clicked.connect(
                lambda _checked=False, k=key: self._open_editor(k))
            self.ict_editor_buttons[key] = btn
            row.addWidget(header, 1)
            row.addWidget(btn)
            lay.addLayout(row)
            lay.addWidget(self._pages[key], 1)
            self.ict_tabs.addTab(tab, tab_title)
        card.set_body(self.ict_tabs)
        return card, headers

    def _open_editor(self, key: str) -> None:
        """Focus the inline table behind one ICT tab (the full editor)."""
        attr = {"rgnd": "rgnd_table", "clock": "clock_table",
                "rails": "rails_table"}.get(key)
        if attr and hasattr(self, attr):
            getattr(self, attr).setFocus()

    def _build_console_body(self) -> QWidget:
        """The read-only CONSOLE bar body (FV-43/44: channels live on the
        Equipment page)."""
        body = QWidget()
        lay = QVBoxLayout(body)
        lay.setContentsMargins(0, 0, 0, 0)
        lay.setSpacing(6)
        self.lbl_console_note = self._wrap_label(QLabel(
            "Serial / SSH console channels are configured on the "
            "Equipment page (station file).", body), 640)
        self.lbl_console_note.setObjectName("muted")
        lay.addWidget(self.lbl_console_note)
        btn = QPushButton("Open Equipment page", body)
        btn.clicked.connect(lambda: self.equipment_page_requested.emit())
        lay.addWidget(btn, 0, Qt.AlignmentFlag.AlignLeft)
        return body

    @staticmethod
    def _scroll_host(widget: QWidget) -> QScrollArea:
        """Host a tall page so only the card body scrolls (FV-53)."""
        scroll = QScrollArea()
        scroll.setWidgetResizable(True)
        scroll.setFrameShape(QFrame.Shape.NoFrame)
        scroll.setHorizontalScrollBarPolicy(
            Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        scroll.setWidget(widget)
        return scroll

    def _build_bottom_bar(self) -> QWidget:
        """The sticky bottom bar: the plan-parameter summary only."""
        bar = QWidget()
        lay = QHBoxLayout(bar)
        lay.setContentsMargins(0, 4, 0, 0)
        lay.setSpacing(8)
        self.lbl_plan_summary = QLabel("", bar)
        self.lbl_plan_summary.setObjectName("muted")
        self.lbl_plan_summary.setWordWrap(True)
        lay.addWidget(self.lbl_plan_summary, 1)
        return bar

    # ------------------------------------------------------------- station
    def _station_dict(self) -> dict:
        """The full station dict (provider first, station file fallback)."""
        if callable(self.station_provider):
            try:
                data = self.station_provider()
            except Exception:                     # noqa: BLE001 - never crash
                data = None
            if isinstance(data, dict):
                return data
        return {}

    def _load_station(self, silent: bool = False) -> None:
        """Load the station mirrors (identity + resource status).

        Only station-owned read-only fields are refreshed.  Project
        values (source, PSU, nets, clocks, rails, peripheral use) stay.
        """
        self._station_loaded = True
        self._refresh_mirrors()
        self.refresh_tiles()
        if not silent and callable(self.station_provider):
            self._set_footer(
                getattr(self, "lbl_plan_summary", None),
                "Station resources reloaded; project values kept.")

    def _on_refresh_station(self) -> None:
        """Manual refresh; ask before touching a node with edits."""
        if self._dirty:
            answer = QMessageBox.question(
                self, "Refresh from Station",
                "Reload station identity and resource status?\n\n"
                "Your project edits in this node are kept.",
                QMessageBox.StandardButton.Yes
                | QMessageBox.StandardButton.No,
                QMessageBox.StandardButton.No)
            if answer != QMessageBox.StandardButton.Yes:
                return
        self._load_station(silent=False)

    # ------------------------------------------------------------- helpers
    def _changed(self) -> None:
        self._dirty = True
        self.refresh_tiles()
        # M165: the rail caption follows the U2355A enable state
        if hasattr(self, "rails_table"):
            self._refresh_rails_table()
        self.content_changed.emit()
        self._sync_gating()

    def _sync_gating(self) -> None:
        """Node 01 owns the ICT / FCT enable state.

        Availability is not an edit lock: an unchecked plan is still
        editable.  When node 01 disables ICT or FCT, the whole group is
        greyed (not hidden).
        """
        self.ict_card.setEnabled(self._flow_ict_on)
        self.ict_card.setToolTip(
            "" if self._flow_ict_on else "ICT disabled in node 01")
        self.fct_group.setEnabled(self._flow_fct_on)
        self.fct_group.setToolTip(
            "" if self._flow_fct_on else "FCT disabled in node 01")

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
            "2-wire R-GND allocation; limits are edited in 05 Build ICT",
            "muted")

        self.tiles["clock"].set_status(
            f"{len(cfg.clock_rows)} CLOCKS",
            "resource mapping and nominal only; limits are edited in 05",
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

        self.console_bar.set_status(
            "—", "serial / SSH channels configured on the Equipment page",
            "muted")

        self.lbl_plan_line.setText(self._plan_identity_line())
        self.lbl_plan_summary.setText(
            f"DUT power {src} · {len(cfg.power_rows)} power nets · "
            f"{len(cfg.clock_rows)} clocks · {self._rails_caption()}")

        lbl_status = getattr(self, "lbl_psu_status", None)
        if lbl_status is not None:
            lbl_status.setText(self._check_status or "Not checked yet")
        check_status = getattr(self, "lbl_check_status", None)
        if check_status is not None:
            check_status.setText(self._check_status or "Not checked yet")
        self._refresh_mirrors()
        self._refresh_requirements()

    def _refresh_requirements(self) -> None:
        """M188 C: re-run the plan-vs-station diff and paint the red strip.

        Saving is never blocked - the strip is informational (FV-63)."""
        from mtkgui import station_config
        station = None
        if callable(self.station_provider):
            try:
                station = self.station_provider()
            except Exception:                     # noqa: BLE001 - never crash
                station = None
        if not isinstance(station, dict):
            self._station_issues = []
        else:
            self._station_issues = station_config.check_plan(
                self._config, [], station)
        errors = [i for i in self._station_issues if i.severity == "error"]
        if errors:
            self.red_strip.setText(
                "\n".join(f"{i.code}: {i.message}" for i in errors))
            self.red_strip.setVisible(True)
        else:
            self.red_strip.setText("")
            self.red_strip.setVisible(False)

    def _plan_identity_line(self) -> str:
        """The mono plan / station / config-time line (best effort)."""
        station = self._station_dict()
        if not station:
            return "station: not loaded"
        info = station.get("station") or {}
        parts = []
        if str(info.get("id") or "").strip():
            parts.append(f"station {info['id']}")
        if str(info.get("host") or "").strip():
            parts.append(f"host {info['host']}")
        if str(info.get("saved_at") or "").strip():
            parts.append(f"config {info['saved_at']}")
        parts.append("loaded" if self._station_loaded else "not loaded")
        return " · ".join(parts)


    # ------------------------------------------------------------- pages
    def page(self, key: str) -> QWidget:
        return self._pages[key]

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

    # ------------------------------------------------------------- page 1
    def _build_instruments_page(self) -> QWidget:
        """INSTRUMENTS block: capacity line + the status-only check.

        M197: Check availability is an instrument status probe.  It does
        not unlock or lock any editor and does not participate in
        ``validate`` / the node gate.
        """
        page = QWidget()
        lay = QVBoxLayout(page)
        lay.setContentsMargins(0, 0, 0, 0)
        lay.setSpacing(5)
        head = QHBoxLayout()
        head.setSpacing(10)
        title = QLabel("INSTRUMENTS", page)
        title.setObjectName("cardTitle")
        self.lbl_check_status = QLabel("Not checked yet", page)
        self.lbl_check_status.setObjectName("muted")
        self.lbl_check_status.setWordWrap(True)
        self.btn_check = QPushButton("Check availability", page)
        self.btn_check.setObjectName("primary")
        self.btn_check.setMinimumHeight(30)
        self.btn_check.setToolTip(
            "Read each enabled instrument's status.  This is informational "
            "only; it does not gate the node.")
        self.btn_check.clicked.connect(self._on_check)
        head.addWidget(title)
        head.addWidget(self.lbl_check_status, 1)
        head.addWidget(self.btn_check)
        lay.addLayout(head)
        self.lbl_capacity = self._wrap_label(
            QLabel(capacity_line(self._config.instruments), page), 1200)
        self.lbl_capacity.setObjectName("muted")
        lay.addWidget(self.lbl_capacity)

        # M207: the v6 concept shows the rack as a table in COMMON
        # (INSTRUMENT / ROLE / MODEL / STATE); M199 had only the one-line
        # capacity summary, so an operator could not see which box was
        # configured without leaving the node.
        self.tbl_instruments = QTableWidget(0, 4, page)
        self.tbl_instruments.setHorizontalHeaderLabels(
            ("INSTRUMENT", "ROLE", "MODEL", "STATE"))
        self.tbl_instruments.verticalHeader().setVisible(False)
        self.tbl_instruments.setEditTriggers(
            QAbstractItemView.EditTrigger.NoEditTriggers)
        self.tbl_instruments.setSelectionMode(
            QAbstractItemView.SelectionMode.NoSelection)
        self.tbl_instruments.setAlternatingRowColors(True)
        head_view = self.tbl_instruments.horizontalHeader()
        head_view.setSectionResizeMode(QHeaderView.ResizeMode.Stretch)
        head_view.setMinimumHeight(28)
        self.tbl_instruments.setMinimumHeight(226)
        lay.addWidget(self.tbl_instruments)
        self._fill_instrument_rows()
        return page

    def _fill_instrument_rows(self) -> None:
        """One row per rack key; STATE follows Check availability."""
        table = getattr(self, "tbl_instruments", None)
        if table is None:
            return
        table.setRowCount(0)
        for key in INSTRUMENT_KEYS:
            row = table.rowCount()
            table.insertRow(row)
            enabled = bool((self._config.instruments or {}).get(key))
            cells = (INSTRUMENT_LABEL.get(key, key),
                     INSTRUMENT_PARENT.get(key, ""),
                     self._instrument_model_name(key),
                     self._instrument_state(key, enabled))
            for col, text in enumerate(cells):
                item = QTableWidgetItem(str(text))
                if col == 3:
                    item.setTextAlignment(Qt.AlignmentFlag.AlignCenter)
                table.setItem(row, col, item)

    @staticmethod
    def _instrument_model_name(key: str) -> str:
        from mtkgui.engine.instruments import INSTRUMENT_MODEL_DEFAULTS
        return str(INSTRUMENT_MODEL_DEFAULTS.get(key, key))

    def _instrument_state(self, key: str, enabled: bool) -> str:
        """READY / CHECKED / ENABLED / — for the COMMON table."""
        if not enabled:
            return "—"
        states = getattr(self, "_instrument_states", None) or {}
        return str(states.get(key) or "ENABLED")

    def set_virtual_mode(self, virtual: bool) -> None:
        """Virtual mode makes ``Check availability`` answer available.

        The check is still a read-only status: it never locks the editor
        and never participates in ``validate()`` / Lock & Next.
        """
        self._virtual = bool(virtual)
        if self._virtual:
            self._check_status = "virtual mode · all instruments available"
            self.refresh_tiles()

    def _on_check(self) -> None:
        self._config.check_run = True
        self._check_status = (
            "virtual mode · all instruments available"
            if self._virtual else self._probe_status())
        # M197: this is a read-only status probe.  It must not mark the
        # project dirty (otherwise a later station refresh would prompt
        # for unsaved edits) and must not emit a config change.
        self.refresh_tiles()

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
        if not node:
            station = self._station_dict()
            node = station.get("equipment") if isinstance(
                station.get("equipment"), dict) else {}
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
        """Paint the read-only fixture / peripheral / identity mirrors."""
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
        from mtkgui import station_config
        identity = station_config.host_identity(self._station_dict())
        for attr, key in (("lbl_host_ip", "host_ip"),
                          ("lbl_host_bt", "host_bt_mac"),
                          ("lbl_dut_target", "dut_target")):
            label = getattr(self, attr, None)
            if label is not None:
                label.setText(str(identity.get(key) or "—"))
        router_state = getattr(self, "lbl_router_state", None)
        if router_state is not None:
            ok = bool(station["peripherals"].get("router"))
            router_state.setText("available" if ok else "not available")
            _apply_tone(router_state, "ok" if ok else "warn")
            router_state.setText(
                ("available" if ok else "not available")
                + ("" if ok or self._config.peripherals.wifi_path
                   != WIFI_PATH_ROUTER else " — Wi-Fi path needs a router"))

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
        # M179 §1.5: the dialog height is capped at 90 % of the screen, so
        # the page itself scrolls when the screen is short (the M168
        # clipping helper treats scroll-area internals as viewport content)
        page = QWidget()
        outer = QVBoxLayout(page)
        outer.setContentsMargins(0, 0, 0, 0)
        scroll = QScrollArea(page)
        scroll.setWidgetResizable(True)
        scroll.setFrameShape(QFrame.Shape.NoFrame)
        scroll.setHorizontalScrollBarPolicy(
            Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        content = QWidget()
        lay = QVBoxLayout(content)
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
        # M176: the Event-log tag (the readout GoStop was removed by M179)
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

        # M179: one GoStop per prompt line, per flow
        prompts = QGroupBox("Operator prompts", page)
        prom_lay = QVBoxLayout(prompts)
        prom_lay.setSpacing(8)
        self.prompt_on = self._prompt_box(prompts, self._config.prompt_on)
        self.prompt_fct_on = self._prompt_box(
            prompts, self._config.prompt_fct_on)
        self.prompt_off = self._prompt_box(prompts,
                                           self._config.prompt_off)
        for label, box in (
                ("ICT power-up prompt · one line = one GoStop",
                 self.prompt_on),
                ("FCT power-up prompt · one line = one GoStop",
                 self.prompt_fct_on),
                ("Power-off prompt · used when MTK does not control "
                 "the DUT supply", self.prompt_off)):
            prom_lay.addWidget(QLabel(label, prompts))
            prom_lay.addWidget(box)
        prom_lay.addWidget(self._hint(
            "Greyed blocks are disabled in node 01 — the flow will not "
            "run them.", 660))
        lay.addWidget(prompts)

        lay.addWidget(self._hint(
            "rails are derived by the DUT (LDO / DCDC / PMIC), not set here",
            660))
        # M179 §1.4: the two footer lines say what the flow will generate
        self.lbl_ict_footer = self._hint(
            "ICT: the prompt runs as GoStop rows before the DUT is "
            "energised.", 640)
        lay.addWidget(self.lbl_ict_footer)
        self.lbl_fct_footer = self._hint(
            "FCT: the prompt runs as GoStop rows before the FCT steps; "
            "MTK does not power the DUT.", 640)
        lay.addWidget(self.lbl_fct_footer)
        self._apply_psu_availability()
        scroll.setWidget(content)
        outer.addWidget(scroll)
        return page

    def _prompt_defaults(self, source: str) -> tuple[str, str, str]:
        """The (on, fct_on, off) prompt triple a source starts with."""
        if source == SOURCE_ADAPTER:
            return DEFAULT_PROMPT_ON, DEFAULT_PROMPT_FCT_ON, DEFAULT_PROMPT_OFF
        return "", "", ""

    def _on_source(self) -> None:
        old_source = self._config.source
        new_source = (
            SOURCE_PSU if self.src_psu.isChecked() else SOURCE_ADAPTER)
        # M184: swap a prompt box only when it still holds the default of
        # the mode being left, so operator-typed text is never overwritten.
        old_on, old_fct, old_off = self._prompt_defaults(old_source)
        new_on, new_fct, new_off = self._prompt_defaults(new_source)
        for box, old_text, new_text in (
                (self.prompt_on, old_on, new_on),
                (self.prompt_fct_on, old_fct, new_fct),
                (self.prompt_off, old_off, new_off)):
            if box.toPlainText() == old_text:
                box.setPlainText(new_text)
        self._config.source = new_source
        # M176: the source choice no longer mutates the Instruments
        # section - the PSU radio is gated on the n5747a availability
        # flag, and clearing that flag here made the adapter a dead end
        # (the gate re-forced the adapter and disabled the radio).
        self.src_note.setVisible(new_source == SOURCE_ADAPTER)
        self.psu_group.setEnabled(new_source == SOURCE_PSU)
        self._psu_restyle()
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
        """M176: the Event-log tag (M179 removed the readout GoStop)."""
        self._config.record_psu_to_event_log = self.chk_psu_log.isChecked()
        self._changed()

    def _on_prompt(self) -> None:
        self._config.prompt_on = self.prompt_on.toPlainText()
        self._config.prompt_fct_on = self.prompt_fct_on.toPlainText()
        self._config.prompt_off = self.prompt_off.toPlainText()
        self._changed()

    def _prompt_box(self, parent, text: str) -> QPlainTextEdit:
        """M179: a four-line prompt editor (one line = one GoStop)."""
        box = QPlainTextEdit(parent)
        box.setMaximumWidth(700)
        box.setPlainText(text)
        box.setFixedHeight(box.fontMetrics().lineSpacing() * 4 + 14)
        box.textChanged.connect(self._on_prompt)
        return box

    def set_flow_flags(self, ict_on: bool, fct_on: bool) -> None:
        """Node 01 owns the ICT / FCT enable state.

        M197: grey the whole ICT card and both FCT folded bars, not just
        the prompt boxes.  The assignment remains visible so the operator
        can see what node 01 disabled.
        """
        self._flow_ict_on = bool(ict_on)
        self._flow_fct_on = bool(fct_on)
        for widget in (getattr(self, "prompt_on", None),
                       getattr(self, "prompt_fct_on", None)):
            if widget is not None:
                widget.setEnabled(self._flow_ict_on
                                  if widget is self.prompt_on
                                  else self._flow_fct_on)
        self._sync_gating()

    # ------------------------------------------------- M171 power inputs
    def set_power_input_context(self, testable_nets: dict,
                                bom_file: str = "",
                                spf: dict | None = None,
                                net_members: dict | None = None) -> None:
        """Give node 04 its node-02 / BOM / SPF / NET sources.

        M179: the input card is gone; the net map still feeds the clock
        candidates and the old-YAML way validation.  M174 adds the
        netlist member tokens."""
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

    # ------------------------------------------------------------- page 3
    def _build_rgnd_page(self) -> QWidget:
        page = QWidget()
        lay = QVBoxLayout(page)
        lay.setContentsMargins(0, 0, 0, 0)
        lay.setSpacing(8)
        self.lbl_rgnd = QLabel("Source: no power nets", page)
        self.lbl_rgnd.setObjectName("muted")
        lay.addWidget(self.lbl_rgnd)
        columns = ("Net", "Test Point", "Nominal (V)", "Channel")
        self.rgnd_table = self._table(page, columns)
        self.rgnd_table.itemChanged.connect(self._on_rgnd_item_changed)
        lay.addWidget(self.rgnd_table, 1)
        self.lbl_rgnd_footer = self._wrap_label(QLabel("", page), 1100)
        self.lbl_rgnd_footer.setObjectName("muted")
        lay.addWidget(self.lbl_rgnd_footer)
        lay.addWidget(self._hint(
            "station resources only: net, test point, nominal and the "
            "DAQM908A point.  R-GND / voltage limits are edited in 05 Build "
            "ICT.", 1140))
        return page

    def _table(self, parent: QWidget, columns: tuple[str, ...]) -> QTableWidget:
        table = _DataTable(0, len(columns), parent)
        table.verticalHeader().setDefaultSectionSize(
            table.fontMetrics().height() + 12)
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
        # M206: a 19 px header clipped the column captions under a 27 px
        # row; 28 px gives the caption its full line box.
        header.setMinimumHeight(28)
        table.setMinimumHeight(160)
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

        columns = ("Net", "Test Point", "Nominal (kHz)", "Resource")
        self.clock_table = self._table(page, columns)
        self.clock_table.itemChanged.connect(self._on_clock_item_changed)
        lay.addWidget(self.clock_table, 1)
        self.lbl_clock_footer = self._wrap_label(QLabel("", page), 1100)
        self.lbl_clock_footer.setObjectName("muted")
        lay.addWidget(self.lbl_clock_footer)
        lay.addWidget(self._hint(
            "resource maps by nominal frequency: U2355A counter below 6 MHz, "
            "DAQM907A totalizer below 100 kHz.  Tolerance / gate time / "
            "min-max are edited in 05 Build ICT.", 1140))
        return page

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

        columns = ("Rail", "Nominal (V)", "AI channel (U2355A)", "Move")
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
        """NETWORKING: station identity, Wi-Fi path and peripheral use.

        Station values are read-only mirrors.  The project owns the
        ``Use`` flags, the Wi-Fi path and the optional DUT MAC.
        """
        page = QWidget()
        outer = QVBoxLayout(page)
        outer.setContentsMargins(0, 0, 0, 0)
        outer.setSpacing(0)
        scroll = QScrollArea(page)
        scroll.setWidgetResizable(True)
        scroll.setFrameShape(QFrame.Shape.NoFrame)
        scroll.setHorizontalScrollBarPolicy(
            Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        content = QWidget()
        lay = QVBoxLayout(content)
        lay.setContentsMargins(0, 0, 0, 0)
        lay.setSpacing(10)
        lay.addWidget(self._hint(
            "Station identity is read-only; project choices are editable. "
            "The bench router is the default Wi-Fi path.", 660))

        identity = QGroupBox("Host / DUT identity", page)
        form = QFormLayout(identity)
        form.setLabelAlignment(Qt.AlignmentFlag.AlignRight)
        form.setHorizontalSpacing(14)
        form.setVerticalSpacing(6)
        self.lbl_host_ip = QLabel("—", identity)
        self.lbl_host_bt = QLabel("—", identity)
        self.lbl_dut_target = QLabel("—", identity)
        self.edit_dut_mac = QLineEdit(identity)
        self.edit_dut_mac.setPlaceholderText("Optional DUT MAC")
        self.edit_dut_mac.textChanged.connect(self._on_dut_mac)
        form.addRow(QLabel("Host IP", identity), self.lbl_host_ip)
        form.addRow(QLabel("Host BT MAC", identity), self.lbl_host_bt)
        form.addRow(QLabel("DUT target", identity), self.lbl_dut_target)
        form.addRow(QLabel("DUT MAC (optional)", identity), self.edit_dut_mac)
        lay.addWidget(identity)

        path = QGroupBox("Wi-Fi path", page)
        path_lay = QVBoxLayout(path)
        self.radio_wifi_router = QRadioButton(
            "Bench router (default: Host PC -> Router -> DUT)", path)
        self.radio_wifi_host = QRadioButton(
            "Host PC hotspot (Host PC -> DUT)", path)
        path_group = QButtonGroup(self)
        path_group.addButton(self.radio_wifi_router)
        path_group.addButton(self.radio_wifi_host)
        self.radio_wifi_router.setChecked(True)
        self.radio_wifi_router.toggled.connect(self._on_wifi_path)
        self.lbl_router_state = QLabel("", path)
        self.lbl_router_state.setObjectName("muted")
        self.lbl_router_state.setWordWrap(True)
        path_lay.addWidget(self.radio_wifi_router)
        path_lay.addWidget(self.radio_wifi_host)
        path_lay.addWidget(self.lbl_router_state)
        path_lay.addWidget(self._hint(
            "Router NOT AVAILABLE is a warning only.  MTK never falls back "
            "to the hotspot automatically.", 620))
        lay.addWidget(path)

        found = QGroupBox("Peripheral use", page)
        grid = QGridLayout(found)
        self._periph_grid = grid
        grid.setHorizontalSpacing(20)
        grid.setVerticalSpacing(6)
        self.periph_labels: dict[str, QLabel] = {}
        self.periph_states: dict[str, QLabel] = {}
        self.periph_use: dict[str, QCheckBox] = {}
        for index, (key, label) in enumerate(PERIPHERAL_LABELS):
            use = QCheckBox(f"Use {_PERIPHERAL_SHORT[key]}", found)
            use.toggled.connect(
                lambda checked, k=key: self._on_periph_use(k, checked))
            name = self._wrap_label(QLabel(label, found), 640)
            # Two text lines must stay readable; QSS font metrics vary
            # between platforms, so derive the floor instead of hard-coding 32.
            row_min = max(32, 2 * name.fontMetrics().lineSpacing() + 4)
            name.setMinimumHeight(row_min)
            state = QLabel("off", found)
            state.setObjectName("muted")
            state.setAlignment(Qt.AlignmentFlag.AlignRight
                               | Qt.AlignmentFlag.AlignVCenter)
            self.periph_use[key] = use
            self.periph_labels[key] = name
            self.periph_states[key] = state
            grid.addWidget(use, index, 0)
            grid.addWidget(name, index, 1)
            grid.addWidget(state, index, 2)
            grid.setRowMinimumHeight(index, row_min)
        grid.setColumnStretch(1, 1)
        lay.addWidget(found)

        note = QLabel(
            "Bluetooth and Console are fixed Host PC <-> DUT links; "
            "Console channels are configured on the Equipment page.",
            page)
        note.setObjectName("muted")
        note.setWordWrap(True)
        lay.addWidget(note)

        btn = QPushButton("Open Equipment page", page)
        btn.clicked.connect(lambda: self.equipment_page_requested.emit())
        lay.addWidget(btn, 0, Qt.AlignmentFlag.AlignLeft)
        scroll.setWidget(content)
        outer.addWidget(scroll)
        return page

    # ------------------------------------------------------ networking
    def _on_periph_use(self, key: str, checked: bool) -> None:
        setattr(self._config.peripherals, key, bool(checked))
        self._changed()

    def _on_wifi_path(self) -> None:
        path = (WIFI_PATH_ROUTER if self.radio_wifi_router.isChecked()
                else WIFI_PATH_HOST)
        if path not in WIFI_PATHS:
            path = WIFI_PATH_ROUTER
        self._config.peripherals.wifi_path = path
        self._refresh_mirrors()
        self._changed()

    def _on_dut_mac(self, text: str) -> None:
        self._config.peripherals.dut_mac = str(text or "").strip()
        self._dirty = True
        self.content_changed.emit()

    # ------------------------------------------------------------- load
    def set_power_nets(self, nets: list[dict]) -> None:
        """Populate the R-GND table from node 02's parsed power nets."""
        self._config.power_rows = []
        for i, net in enumerate(nets, start=1):
            from mtkgui.gui.yamlbuild.station_resource import PowerRow
            self._config.power_rows.append(PowerRow(
                net=net.get("name", ""), tp=net.get("test_point", ""),
                channel=power_point_channel(i)))
        self._refresh_rgnd_table()

    def set_clock_nets(self, nets: list[dict]) -> None:
        """Populate the Clock table from node 02's parsed clock nets."""
        from mtkgui.gui.yamlbuild.station_resource import ClockRow
        self._config.clock_rows = []
        for net in nets:
            self._config.clock_rows.append(ClockRow(
                net=net.get("name", ""), tp=net.get("test_point", ""),
                nominal_hz=net.get("nominal_hz", 0.0)))
        self._refresh_clock_table()

    # ------------------------------------------------- M164 net hand-off
    def apply_parsed_nets(self, parsed: dict | None) -> None:
        """Fill node 04 from node 02's parse (M164/M167/M173).

        Node 02 is the upstream source of net names, test points and
        nominal values.  On the first hand-off, surviving operator rows
        are kept and node 02 overwrites their nominal; when node 02's
        signature changes, every downstream row/allocation is discarded
        and rebuilt from the new parse.  M173: the lookup is ``power`` /
        ``clock`` (``{net, test_point, nominal}``); the older
        ``power_nets`` + ``net_details`` shape keeps working.  An
        empty parse dict (no net list at all) is a fresh project and
        leaves the tables alone; a parse that produced zero nets replaces
        them with zero rows (never stale).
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
        # M198: node 02 owns net name, test point and nominal only.
        # The impedance expectation is no longer parsed or handed off.
        for entries in (power_entries, clock_entries):
            for entry in entries or []:
                if not isinstance(entry, dict):
                    continue
                net = str(entry.get("net") or "").strip()
                if not net:
                    continue
                merged = dict(details.get(net) or {})
                for key in ("test_point", "nominal"):
                    value = entry.get(key)
                    if value not in (None, ""):
                        merged[key] = value
                details[net] = merged
        # The 02 signature covers only the fields 04 consumes.  On a
        # changed signature, 04 discards its rows and downstream
        # channel/rail allocation, then rebuilds from the new parse.
        signature = _upstream_signature(parsed.get("route"), power, clock,
                                        details)
        upstream_changed = bool(self._config.source_signature) and \
            self._config.source_signature != signature
        if upstream_changed:
            self._config.power_rows = []
            self._config.clock_rows = []
            self._config.rails.rows = []
        self._config.source_signature = signature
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
        self._refresh_rgnd_table()
        self._refresh_clock_table()
        self._refresh_rails_table()
        self.refresh_tiles()
        self._seed_footer(len(power), len(clock))

    def _seed_footer(self, power: int, clock: int) -> None:
        """Name where the seeded values came from and what is still TBD."""
        note = (f"Seeded {power} power nets from 02: test point and nominal; "
                "limits are owned by 05")
        tbd = sorted(self._tbd_power)
        if tbd:
            note += "; nominal (TBD): " + ", ".join(tbd)
        self._set_footer(self.lbl_rgnd_footer, note)
        note = (f"Seeded {clock} clock nets from 02 - nominal and resource "
                "are derived only when the net name carries a number + unit; "
                "limits are owned by 05")
        tbd = sorted(self._tbd_clock)
        if tbd:
            note += "; type a nominal for: " + ", ".join(tbd)
        self._set_footer(self.lbl_clock_footer, note)
        self._set_footer(
            self.lbl_rails_footer,
            "Seeded rails in up-sequence order: the row position is the "
            "sequence (▲▼ move a rail)")

    def _merge_power_nets(self, names: list[str], details: dict) -> None:
        from mtkgui.gui.yamlbuild.ict_sequence import expected_voltage

        previous = {r.net: r for r in self._config.power_rows}
        rows: list = []
        for name in names:
            info = details.get(name) or {}
            old = previous.get(name)
            if old is not None:
                # node 02 owns the nominal; operator edits survive only
                # while the upstream source is unchanged
                if not old.tp:
                    old.tp = str(info.get("test_point") or "")
                volts = _volts_from_nominal(info.get("nominal"))
                if volts is not None:
                    old.nominal_v = volts
                    self._tbd_power.discard(name)
                elif not old.nominal_v:
                    fallback = expected_voltage(name)
                    if fallback is not None:
                        old.nominal_v = fallback
                    else:
                        self._tbd_power.add(name)
                rows.append(old)
                continue
            row = PowerRow(net=name)
            row.tp = str(info.get("test_point") or "")
            volts = _volts_from_nominal(info.get("nominal"))
            if volts is None:
                volts = expected_voltage(name)
            if volts is not None:
                row.nominal_v = volts
            else:
                self._tbd_power.add(name)
            rows.append(row)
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

    def _merge_clock_nets(self, names: list[str], details: dict) -> None:
        from mtkgui.gui.yamlbuild.ict_sequence import expected_hz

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
                    name, info, previous, used))
                continue
            old = previous.get(name)
            if old is not None:
                if not old.tp:
                    old.tp = str(info.get("test_point") or "")
                hz = _hz_from_nominal(info.get("nominal"))
                if hz is not None:
                    if hz != old.nominal_hz:
                        old.resource = map_clock_resource(hz)
                    old.nominal_hz = hz
                    self._tbd_clock.discard(name)
                elif not old.nominal_hz:
                    fallback = expected_hz(name)
                    if fallback:
                        old.nominal_hz = fallback
                    else:
                        self._tbd_clock.add(name)
                if not old.resource and old.nominal_hz:
                    old.resource = map_clock_resource(old.nominal_hz)
                rows.append(old)
                continue
            row = ClockRow(net=name)
            row.tp = str(info.get("test_point") or "")
            hz = _hz_from_nominal(info.get("nominal"))
            if hz is None:
                hz = expected_hz(name)
            if hz:
                row.nominal_hz = hz
                row.resource = map_clock_resource(hz)
            else:
                self._tbd_clock.add(name)
            rows.append(row)
        self._config.clock_rows = rows

    def _merge_clock_description(self, text: str, info: dict,
                                 previous: dict, used: set):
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
            info = details.get(name) or {}
            old = previous.get(name)
            if old is not None:
                volts = _volts_from_nominal(info.get("nominal"))
                if volts is not None:
                    old.nominal_v = volts
                    self._tbd_rails.discard(name)
                elif not old.nominal_v:
                    fallback = expected_voltage(name)
                    if fallback is not None:
                        old.nominal_v = fallback
                    else:
                        self._tbd_rails.add(name)
                rows.append(old)
                continue
            row = RailRow(rail=name)
            volts = _volts_from_nominal(info.get("nominal"))
            if volts is None:
                volts = expected_voltage(name)
            if volts is not None:
                row.nominal_v = volts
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
                row.note = "no U2355A AI channel (12 AI limit)"
        for row in rows:
            if row.ai_channel:
                row.note = ""

    @staticmethod
    def _normalize_rail_orders(rows: list) -> None:
        """M180: ``order`` is the 1-based row position, always.

        The AI channel no longer dictates the sequence; moving a row is
        the only way to change it.  The loader calls this so an old YAML
        whose ``order`` disagrees with its row list is renumbered.
        """
        for position, row in enumerate(rows, start=1):
            row.order = position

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
        return issues

    def _clock_issues(self, row) -> list[str]:
        """The per-row clock rule: a chosen resource must cover the band.

        M213: "out of range" is a legal resource - a clock above every
        counter stays a Clock row, takes no channel and is never tested.
        """
        net = row.net
        channel = str(row.resource or "").strip()
        if channel in ("", "out of range") or not row.nominal_hz:
            return []
        limits = {"daqm907a:totalizer": (0.0, TOTALIZER_MAX_HZ),
                  "u2355a:counter": (0.1, COUNTER_MAX_HZ)}.get(channel)
        if limits is None:
            return [f"clock {net}: unknown resource {channel}"]
        low, high = limits
        if row.nominal_hz > high:
            return [f"clock {net}: {row.nominal_hz / 1000:g} kHz does not "
                    f"fit {channel} - use \"out of range\""]
        if row.nominal_hz < low:
            return [f"clock {net}: {row.nominal_hz / 1000:g} kHz does not "
                    f"fit {channel}"]
        return []

    def _rail_issues(self) -> list[str]:
        """Unique AI channels across the rails and the power table."""
        issues: list[str] = []
        channels: dict[str, str] = {}
        power_channels = {str(r.channel or "").strip()
                          for r in self._config.power_rows}
        for row in self._config.rails.rows:
            channel = str(row.ai_channel or "").strip()
            if not channel:
                continue
            if channel in channels or channel in power_channels:
                issues.append(f"rail {row.rail}: channel already in use")
            channels[channel] = row.rail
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
                # a missing test point reads "—" with the reason in the
                # tooltip instead of a silent blank cell
                tp_text = r.tp or "—"
                for col, text in ((1, tp_text),
                                  (2, self._fmt(r.nominal_v))):
                    item = QTableWidgetItem(text)
                    item.setFlags(item.flags() | Qt.ItemFlag.ItemIsEditable)
                    if col == 1 and not r.tp:
                        item.setToolTip(
                            "No test point in the parsed source - "
                            "double-click to type one")
                    if col == 2 and not r.nominal_v:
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
                table.setCellWidget(i, 3, combo)
        finally:
            table.blockSignals(False)
        self.refresh_tiles()

    def _on_rgnd_item_changed(self, item) -> None:
        col = item.column()
        index = item.row()
        rows = self._config.power_rows
        if col not in (1, 2) or not (0 <= index < len(rows)):
            return
        row = rows[index]
        text = item.text().strip()
        if col == 1:
            row.tp = text
            self._accept(item, self.lbl_rgnd_footer,
                         f"Saved {row.net} test point {text or '(none)'}")
            return
        value = self._parse_float(text)
        if value is None or value < 0:
            self._reject(item, self.lbl_rgnd_footer,
                         f"row {row.net}: nominal must be a number >= 0")
            return
        row.nominal_v = value
        if row.nominal_v > 0:
            self._tbd_power.discard(row.net)
        else:
            self._tbd_power.add(row.net)
        self._accept(item, self.lbl_rgnd_footer,
                     f"Saved {row.net} nominal {self._fmt(row.nominal_v)} V")

    def _on_power_channel(self, index: int) -> None:
        rows = self._config.power_rows
        combo = self.rgnd_table.cellWidget(index, 3)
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


    # ---- clock table
    def _refresh_clock_table(self) -> None:
        rows = self._config.clock_rows
        self.lbl_clock.setText(
            f"Source: {len(rows)} single-ended clock nets from 02")
        table = self.clock_table
        table.blockSignals(True)
        try:
            table.setRowCount(len(rows))
            for i, r in enumerate(rows):
                if not r.resource and r.nominal_hz:
                    r.resource = map_clock_resource(r.nominal_hz)
                # a resolved description keeps the marker so the operator
                # knows the source line was not a net name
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
                # a net whose name carries no number + unit cannot derive
                # a nominal - the whole row says so, not a tooltip
                warn = bool(not r.nominal_hz)
                for col, text in ((1, r.tp),
                                  (2, self._fmt(r.nominal_hz / 1000.0))):
                    item = QTableWidgetItem(text)
                    item.setFlags(item.flags() | Qt.ItemFlag.ItemIsEditable)
                    if col == 2 and not r.nominal_hz:
                        item.setToolTip(
                            "nominal not derivable from the net name - "
                            "type the value")
                    if warn:
                        item.setBackground(_WARN_BRUSH)
                    table.setItem(i, col, item)
                if warn:
                    net.setBackground(_WARN_BRUSH)
                combo = QComboBox(table)
                for choice in ("", RESOURCE_TOTALIZER, RESOURCE_COUNTER,
                               RESOURCE_OUT_OF_RANGE):
                    combo.addItem(choice)
                if r.resource and r.resource not in (
                        "", RESOURCE_TOTALIZER, RESOURCE_COUNTER,
                        RESOURCE_OUT_OF_RANGE):
                    combo.addItem(r.resource)
                combo.setCurrentText(r.resource or "")
                combo.activated.connect(
                    lambda _index, row=i: self._on_clock_resource(row))
                table.setCellWidget(i, 3, combo)
        finally:
            table.blockSignals(False)

    def _on_clock_item_changed(self, item) -> None:
        col = item.column()
        index = item.row()
        rows = self._config.clock_rows
        if col not in (1, 2) or not (0 <= index < len(rows)):
            return
        row = rows[index]
        text = item.text().strip()
        if col == 1:
            row.tp = text
            self._accept(item, self.lbl_clock_footer,
                         f"Saved {row.net} test point {text or '(none)'}")
            return
        value = self._parse_float(text)
        if value is None or value < 0:
            self._reject(item, self.lbl_clock_footer,
                         f"clock {row.net}: nominal must be a number >= 0")
            return
        old = (row.nominal_hz, row.resource)
        row.nominal_hz = value * 1000.0 if value > 0 else 0.0
        if row.nominal_hz:
            row.resource = map_clock_resource(row.nominal_hz)
            self._tbd_clock.discard(row.net)
        else:
            row.resource = ""
            self._tbd_clock.add(row.net)
        issues = self._clock_issues(row)
        if issues:
            (row.nominal_hz, row.resource) = old
            self._reject(item, self.lbl_clock_footer, issues[0])
            return
        self._accept(item, self.lbl_clock_footer,
                     f"Saved {row.net} nominal {text} kHz")
        # a row that just became valid loses the whole TBD warning paint
        for col in (0, 1, 2):
            cell = self.clock_table.item(index, col)
            if cell is not None:
                cell.setBackground(QBrush())
                if col == 2:
                    cell.setToolTip("")
        combo = self.clock_table.cellWidget(index, 3)
        if combo is not None:
            combo.setCurrentText(row.resource)

    def _on_clock_resource(self, index: int) -> None:
        rows = self._config.clock_rows
        combo = self.clock_table.cellWidget(index, 3)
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
        """Render the editable rail plan (nominal / window / AI / move)."""
        rows = self._config.rails.rows
        table = self.rails_table
        table.blockSignals(True)
        try:
            table.setRowCount(len(rows))
            for i, r in enumerate(rows):
                rail = QTableWidgetItem(r.rail)
                rail.setFlags(rail.flags() & ~Qt.ItemFlag.ItemIsEditable)
                table.setItem(i, 0, rail)
                item = QTableWidgetItem(self._fmt(r.nominal_v))
                item.setFlags(item.flags() | Qt.ItemFlag.ItemIsEditable)
                if r.note:
                    item.setToolTip(r.note)
                if not r.nominal_v:
                    item.setToolTip("nominal (TBD)")
                table.setItem(i, 1, item)
                combo = QComboBox(table)
                for choice in ("",) + AI_CHANNELS:
                    combo.addItem(choice)
                combo.setCurrentText(r.ai_channel or "")
                if not r.ai_channel and r.note:
                    combo.setToolTip(r.note)
                combo.activated.connect(
                    lambda _index, row=i: self._on_rail_channel(row))
                table.setCellWidget(i, 2, combo)
                table.setCellWidget(i, 3, self._rail_move_cell(i, len(rows)))
        finally:
            table.blockSignals(False)
        caption = getattr(self, "lbl_rails_caption", None)
        if caption is not None:
            caption.setText(self._rails_caption())

    def _rail_move_cell(self, index: int, count: int) -> QWidget:
        """M180: the ▲ / ▼ pair that owns the up-sequence (row position)."""
        cell = QWidget(self.rails_table)
        lay = QHBoxLayout(cell)
        lay.setContentsMargins(0, 0, 0, 0)
        lay.setSpacing(2)
        up = QToolButton(cell)
        up.setText("▲")
        up.setToolTip("Move up - earlier in the up-sequence")
        up.setMinimumSize(24, 24)
        up.setEnabled(index > 0)
        up.clicked.connect(
            lambda _checked=False, row=index: self._on_rail_move(row, -1))
        down = QToolButton(cell)
        down.setText("▼")
        down.setToolTip("Move down - later in the up-sequence")
        down.setMinimumSize(24, 24)
        down.setEnabled(index < count - 1)
        down.clicked.connect(
            lambda _checked=False, row=index: self._on_rail_move(row, 1))
        # the global sheet does not reach a cell widget (project layout rule)
        cell.setStyleSheet(
            "QToolButton { min-width: 24px; min-height: 24px; }")
        lay.addWidget(up)
        lay.addWidget(down)
        return cell

    def _on_rail_move(self, index: int, delta: int) -> None:
        """M180: move one rail up / down; the row position is the order."""
        rows = self._config.rails.rows
        target = index + delta
        if not (0 <= index < len(rows) and 0 <= target < len(rows)):
            return
        rows[index], rows[target] = rows[target], rows[index]
        self._normalize_rail_orders(rows)
        self._refresh_rails_table()
        row = rows[target]
        self._accept(
            None, self.lbl_rails_footer,
            f"Moved {row.rail} to position {row.order}")

    def _rail_snapshot(self) -> list[tuple]:
        return [(r.order, r.ai_channel, r.not_tested, r.note)
                for r in self._config.rails.rows]

    def _rail_restore(self, snapshot: list[tuple]) -> None:
        for row, (order, channel, not_tested, note) in zip(
                self._config.rails.rows, snapshot):
            row.order = order
            row.ai_channel = channel
            row.not_tested = not_tested
            # M208: the note is derived, never carried in the snapshot -
            # an unallocated rail always says why it has no channel
            row.note = note or ("" if channel
                                else "no U2355A AI channel (12 AI limit)")

    @staticmethod
    def _rail_set_channel(row, channel: str) -> None:
        row.ai_channel = channel
        row.not_tested = not channel
        row.note = "" if channel else "no U2355A AI channel (12 AI limit)"

    def _on_rail_channel(self, index: int) -> None:
        rows = self._config.rails.rows
        combo = self.rails_table.cellWidget(index, 2)
        if combo is None or not (0 <= index < len(rows)):
            return
        row = rows[index]
        chosen = combo.currentText().strip()
        if chosen == str(row.ai_channel or ""):
            return
        snapshot = self._rail_snapshot()
        target = _ai_number(chosen)
        old_channel = row.ai_channel
        self._rail_set_channel(row, chosen)
        if target is not None:
            other = next((r for r in rows
                          if r is not row
                          and _ai_number(r.ai_channel) == target), None)
            if other is not None:
                self._rail_set_channel(other, old_channel)
        issues = self._rail_issues()
        if issues:
            self._rail_restore(snapshot)
            self._refresh_rails_table()
            self._mark(self.rails_table.cellWidget(index, 2), True)
            self._set_footer(self.lbl_rails_footer, issues[0])
            return
        self._refresh_rails_table()
        self._accept(self.rails_table.cellWidget(index, 2),
                     self.lbl_rails_footer,
                     f"Saved {row.rail} AI channel {chosen or '(none)'}")

    def _on_rail_item_changed(self, item) -> None:
        col = item.column()
        index = item.row()
        rows = self._config.rails.rows
        if col != 1 or not (0 <= index < len(rows)):
            return
        row = rows[index]
        text = item.text().strip()
        value = self._parse_float(text)
        if value is None:
            self._reject(item, self.lbl_rails_footer,
                         f"rail {row.rail}: not a number")
            return
        row.nominal_v = value if value > 0 else 0.0
        if row.nominal_v:
            self._tbd_rails.discard(row.rail)
        else:
            self._tbd_rails.add(row.rail)
        self._accept(item, self.lbl_rails_footer,
                     f"Saved {row.rail} nominal "
                     f"{self._fmt(row.nominal_v)} V")


    # ------------------------------------------------------------- model io
    def set_values(self, config: StationResource) -> None:
        self._config = config
        self.src_psu.setChecked(config.source == SOURCE_PSU)
        self.src_adapter.setChecked(config.source == SOURCE_ADAPTER)
        self.src_note.setVisible(config.source == SOURCE_ADAPTER)
        self.psu_group.setEnabled(config.source == SOURCE_PSU)
        self._psu_restyle()
        self.relay_box.setChecked(config.fixture.signals["relay"].enabled)
        self.psu_voltage.setValue(config.psu_voltage)
        self.psu_current.setValue(config.psu_current_limit)
        # Load all three boxes with their signals muted.  Otherwise the
        # first setPlainText runs _on_prompt while the other two boxes are
        # still empty, and that writes the loaded prompt_fct_on back to "".
        for box, text in ((self.prompt_on, config.prompt_on),
                          (self.prompt_fct_on, config.prompt_fct_on),
                          (self.prompt_off, config.prompt_off)):
            blocker = QSignalBlocker(box)
            box.setPlainText(text)
            del blocker
        self.lbl_capacity.setText(capacity_line(config.instruments))
        for key, box in getattr(self, "periph_use", {}).items():
            blocker = QSignalBlocker(box)
            box.setChecked(bool(getattr(config.peripherals, key, False)))
            del blocker
        path = (config.peripherals.wifi_path
                if config.peripherals.wifi_path in WIFI_PATHS
                else WIFI_PATH_ROUTER)
        for radio, checked in (
                (self.radio_wifi_router, path == WIFI_PATH_ROUTER),
                (self.radio_wifi_host, path == WIFI_PATH_HOST)):
            blocker = QSignalBlocker(radio)
            radio.setChecked(checked)
            del blocker
        blocker = QSignalBlocker(self.edit_dut_mac)
        self.edit_dut_mac.setText(config.peripherals.dut_mac or "")
        del blocker
        self._dirty = False
        self._refresh_rgnd_table()
        self._refresh_clock_table()
        self._refresh_rails_table()
        self._sync_gating()
        self.refresh_tiles()

    def values(self) -> StationResource:
        return self._config

    def validate(self) -> tuple[bool, str]:
        ok, item = validate(self._config)
        if not ok:
            return False, f"Not complete: {item}"
        # M171 §3: a loaded way must exist in node 02's parse (M179: the
        # page no longer creates ways, old YAML may still carry them)
        parsed = {str(net) for net, info in self._power_testable.items()
                  if str((info or {}).get("category") or "") == "Power"}
        if parsed:
            for way in self._config.power_inputs:
                if way.confirmed and way.net and way.net not in parsed:
                    return False, (
                        f"Not complete: way {way.label}: {way.net} is not "
                        "in the parsed netlist")
        return True, ""
