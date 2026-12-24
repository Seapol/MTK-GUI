# -*- coding: utf-8 -*-
"""SharePoint Center dialog: dashboard + connection + local folder & push.

Replaces the legacy ``SharePointUploadDialog`` as the Report menu entry.
Every SharePoint setting is stored in the station config's
``sharepoint:`` section so it can be moved to another station file:

* Page 1 (Connection): address, editable remote station folder
  (default = computer name), FedAuth / rtFa hash pairs, remote folder,
  login/test.
* Page 2 (Local Folder & Push): multi-select project cards, 3-column
  push scheme, per-Core-ID Delta ZIP cards, action metrics, Session
  Check settings.
* Page 1 of the menu (Dashboard): KPIs and history from
  ``work/upload_stats/history.jsonl`` filtered by Report period.
"""
from __future__ import annotations

import re
import time
from datetime import datetime
from pathlib import Path

from PySide6.QtCore import QPoint, Qt, QThread, QTimer, QUrl, Signal
from PySide6.QtGui import QAction, QDesktopServices, QFontMetrics
from PySide6.QtWidgets import (
    QApplication,
    QCheckBox,
    QComboBox,
    QDialog,
    QFileDialog,
    QFrame,
    QGridLayout,
    QHBoxLayout,
    QLabel,
    QLayout,
    QLineEdit,
    QMenu,
    QMessageBox,
    QProgressBar,
    QPushButton,
    QScrollArea,
    QSizePolicy,
    QSpinBox,
    QStackedWidget,
    QVBoxLayout,
    QWidget,
)

from mtkgui import app_paths, sharepoint_store
from mtkgui.engine import session_check, upload_history
from mtkgui.engine.sharepoint_site import (
    SharePointSession,
    parse_sharepoint_link,
)
from mtkgui.engine.station_upload import (
    DEFAULT_PUSH,
    DEFAULT_SESSION_CHECK,
    WEEKDAYS,
    StationUploadManager,
    default_station_folder,
    enabled_projects,
    normalize_projects,
    push_due,
    push_scheme,
    session_check_config,
    station_folder_name,
    time_presets,
)
from mtkgui.engine.uploader import (
    FakeSharePoint,
    HttpSharePoint,
    SharePointRestTransport,
    SharePointUploader,
    UploadConfig,
)
from mtkgui.gui.dialog_sizing import fit_dialog
from mtkgui.gui.sharepoint_upload_dialog import (
    COOKIE_VALUE_RE,
    SESSION_NAME,
    VIRTUAL_SITE,
    SharePointSignInDialog,
    clean_cookie_value,
)
from mtkgui.gui.sharepoint_widgets import (
    SP_CENTER_QSS,
    AddProjectsDialog,
    DeltaZipCard,
    ElidedLabel,
    HashEditDialog,
    ProjectCard,
    ProjectConfigDialog,
    RemoveProjectsDialog,
    SpeedHistogram,
    TimeDropdown,
    VolumeSpeedChart,
    card_frame,
    danger_btn,
    ghost_btn,
    hline,
    label,
    pill,
    primary_btn,
    section_header,
)
from mtkgui.style import build_qss

FEDAUTH_LENGTH = 1603
RTFA_LENGTH = 632
_INVALID_FOLDER_RE = re.compile(r'[<>:"/\\|?*\x00-\x1f]')


class AddressCombo(QComboBox):
    """Editable address dropdown with right-click remove on saved links."""

    removeRequested = Signal(str)

    def __init__(self, parent=None):
        super().__init__(parent)
        self.setEditable(True)
        self.setInsertPolicy(QComboBox.InsertPolicy.NoInsert)
        self.setMaxVisibleItems(8)
        self.setSizeAdjustPolicy(
            QComboBox.SizeAdjustPolicy.AdjustToMinimumContentsLengthWithIcon)
        self.setMinimumContentsLength(28)
        self.setMinimumWidth(420)
        view = self.view()
        if view is not None:
            view.setContextMenuPolicy(Qt.ContextMenuPolicy.CustomContextMenu)
            view.customContextMenuRequested.connect(self._show_menu)

    def _show_menu(self, pos: QPoint) -> None:
        view = self.view()
        index = view.indexAt(pos)
        if not index.isValid():
            return
        text = str(index.data() or "")
        if not text:
            return
        menu = QMenu(self)
        action = QAction("Remove saved link…", menu)
        action.triggered.connect(
            lambda checked=False, value=text: self.removeRequested.emit(value))
        menu.addAction(action)
        menu.exec(view.viewport().mapToGlobal(pos))


class _TaskThread(QThread):
    """Run one callable off the GUI thread and emit its result once."""

    done = Signal(object)

    def __init__(self, fn, parent=None):
        super().__init__(parent)
        self._fn = fn

    def run(self) -> None:  # noqa: D401 - QThread override
        try:
            result = self._fn()
        except Exception as exc:      # noqa: BLE001 - deliver error to GUI
            result = {"__error__": str(exc) or exc.__class__.__name__}
        self.done.emit(result)


class SharePointCenterDialog(QDialog):
    """New SharePoint dashboard / configuration centric window."""

    action_logged = Signal(str)
    config_saved = Signal(dict)

    REFRESH_MS = 30_000

    def __init__(self, parent=None, *, virtual: bool = False,
                 config_path=None, uploader=None, state_dir=None,
                 session: SharePointSession | None = None,
                 project_yaml_path=None, transport_factory=None,
                 history_file=None, deferred_upload=None):
        super().__init__(parent)
        self.setWindowTitle("SharePoint Upload")
        self.setObjectName("spCenter")
        self.setModal(True)
        self.virtual = bool(virtual)
        self._config_path = (Path(config_path) if config_path else None)
        self._state_root = (Path(state_dir) if state_dir
                            else app_paths.work_dir() / "sharepoint_state")
        self._state_root.mkdir(parents=True, exist_ok=True)
        self._history_file = (Path(history_file) if history_file
                              else app_paths.work_dir()
                              / upload_history.HISTORY_REL)
        self._transport_factory = transport_factory
        self._virtual_transport = FakeSharePoint()
        self._deferred_upload = list(deferred_upload or [])
        self._section = dict(sharepoint_store.load_config(self._config_path)
                             or {})
        self._profiles = self._load_profiles(self._section)
        self._remote_folder_name = station_folder_name(self._section)
        self._session = session if session is not None else (
            SharePointSession.load(self._state_root / SESSION_NAME)
            if not self.virtual else None)
        self._last_pack_result: dict | None = None
        self._last_result: dict | None = None
        self._action_running = False
        self._probe_thread: _TaskThread | None = None
        self._action_thread: _TaskThread | None = None
        self._threads: set[QThread] = set()
        self._last_test_ok: bool | None = None
        self._projects: list[dict] = normalize_projects(self._section)
        self._push = push_scheme(self._section)
        self._session_cfg = session_check_config(self._section)
        self._header_mode = "dashboard"
        # Background auto push / session check only runs while this dialog
        # is visible and at least one saved project exists (so adding new
        # unsaved cards can never upload by surprise).
        self._auto_push_ready = bool(normalize_projects(self._section))
        self._auto_retry_at = 0.0
        self._last_auto_sync = 0.0

        self.setStyleSheet(build_qss("Ocean") + SP_CENTER_QSS)
        self._build_shell()
        self._build_dashboard_page()
        self._build_connection_page()
        self._build_folder_push_page()
        self._load_state_into_controls()
        self._refresh_header()
        self._refresh_dashboard()
        self._refresh_folder_push()
        self._apply_initial_deferred_upload()
        self._timer = QTimer(self)
        self._timer.timeout.connect(self._auto_refresh)
        self._timer.start(self.REFRESH_MS)
        fit_dialog(self, 1360, 900)

    # ------------------------------------------------------------ setup
    @staticmethod
    def _load_profiles(section: dict) -> list[dict]:
        rows: list[dict] = []
        seen: set[str] = set()
        raw_profiles = section.get("profiles")
        if isinstance(raw_profiles, list):
            for raw in raw_profiles:
                if not isinstance(raw, dict):
                    continue
                address = str(raw.get("site_url")
                              or raw.get("address") or "").strip()
                if not address:
                    continue
                key = address.rstrip("/").lower()
                if key in seen:
                    continue
                seen.add(key)
                rows.append({
                    "site_url": address,
                    "address": address,
                    "fedauth": str(raw.get("fedauth") or "").strip(),
                    "rtfa": str(raw.get("rtfa") or "").strip(),
                    "user": str(raw.get("user") or "").strip(),
                    "link": str(raw.get("link") or address).strip(),
                })
        if not rows and str(section.get("site_url") or "").strip():
            address = str(section.get("site_url") or "").strip()
            rows.append({
                "site_url": address, "address": address,
                "fedauth": clean_cookie_value(section.get("fedauth") or ""),
                "rtfa": clean_cookie_value(section.get("rtfa") or ""),
                "user": str(section.get("user") or "").strip(),
                "link": address,
            })
        return rows

    def _build_shell(self) -> None:
        root = QVBoxLayout(self)
        root.setContentsMargins(22, 16, 22, 14)
        root.setSpacing(8)
        header = QHBoxLayout()
        header.setSpacing(12)
        title_col = QVBoxLayout()
        title_col.setSpacing(1)
        self.title_label = label("SharePoint Upload", size=21, bold=True)
        self.subtitle_label = label(
            "Upload health, throughput and history across all enabled "
            "Core ID projects", object_name="hintText")
        title_col.addWidget(self.title_label)
        title_col.addWidget(self.subtitle_label)
        header.addLayout(title_col, 1)
        self.header_pill = QLabel("")
        self.header_pill.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.header_pill.setSizePolicy(QSizePolicy.Policy.Fixed,
                                       QSizePolicy.Policy.Fixed)
        header.addWidget(self.header_pill, 0, Qt.AlignmentFlag.AlignTop)
        root.addLayout(header)
        self.stack = QStackedWidget()
        root.addWidget(self.stack, 1)

    def _set_header(self, *, mode: str, title: str, subtitle: str,
                    pill_text: str, bg: str = "#e3f3e8",
                    fg: str = "#1e7a46") -> None:
        self._header_mode = mode
        self.title_label.setText(title)
        self.subtitle_label.setText(subtitle)
        self.header_pill.setText(pill_text)
        self.header_pill.setStyleSheet(
            "QLabel { background-color: " + bg + "; color: " + fg + "; "
            "border: 1px solid " + bg + "; border-radius: 10px; "
            "padding: 3px 10px; font-size: 10px; font-weight: 700; }")

    def _refresh_header(self) -> None:
        if self._header_mode == "dashboard":
            state = session_check.load_state(self._state_root)
            status = str(state.get("state") or session_check.STATE_GREY)
            last_ts = float(state.get("last_check_ts") or 0.0)
            if last_ts > 0:
                stamp = datetime.fromtimestamp(last_ts).strftime("%H:%M:%S")
                last = f"LAST CHECK {stamp}"
            else:
                last = "NO CHECK YET"
            mapping = {
                session_check.STATE_GREEN: ("#e3f3e8", "#1e7a46", "●"),
                session_check.STATE_YELLOW: ("#fdf3dc", "#8a5a12", "●"),
                session_check.STATE_RED: ("#fbe6e4", "#b54a44", "●"),
                session_check.STATE_GREY: ("#edf2f6", "#5f7388", "●"),
            }
            bg, fg, dot = mapping.get(status, mapping[session_check.STATE_GREY])
            if self.virtual and status == session_check.STATE_GREY:
                bg, fg, dot = "#e8f1fa", "#1a5d8f", "●"
                last = "VIRTUAL MODE"
            self._set_header(
                mode="dashboard", title="SharePoint Upload",
                subtitle="Upload health, throughput and history across "
                         "all enabled Core ID projects",
                pill_text=f"{dot} SESSION {status.upper()} · {last}",
                bg=bg, fg=fg)
            return
        if self._header_mode == "connection":
            self._set_header(
                mode="connection", title="SharePoint Configuration",
                subtitle="Connection, remote folder name, session import "
                         "and connection test are on page 1; local folder "
                         "and push scheme are on page 2.",
                pill_text="PAGE 1 OF 2 · STATION CONFIG",
                bg="#e2ecf4", fg="#1a5d8f")
            return
        self._set_header(
            mode="folder_push", title="SharePoint Configuration",
            subtitle="Page 2 of 2 — compact project grid, 3-column push "
                     "scheme, and background session check.",
            pill_text="PAGE 2 OF 2 · STATION CONFIG",
            bg="#e2ecf4", fg="#1a5d8f")

    # ====================================================== DASHBOARD
    def _build_dashboard_page(self) -> None:
        page = QWidget()
        page.setObjectName("spPage")
        layout = QVBoxLayout(page)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(9)

        top = QHBoxLayout()
        top.setSpacing(8)
        top.addWidget(label("Report period", size=11, bold=True))
        self.period_combo = QComboBox()
        self.period_combo.setMinimumWidth(150)
        for key, text in upload_history.period_choices():
            self.period_combo.addItem(text, key)
        default_index = self.period_combo.findData(upload_history.DEFAULT_PERIOD)
        self.period_combo.setCurrentIndex(max(0, default_index))
        self.period_combo.currentIndexChanged.connect(self._on_period_changed)
        top.addWidget(self.period_combo)
        self.range_label = label("", size=12, bold=True)
        top.addWidget(self.range_label)
        top.addStretch(1)
        top.addWidget(label("Auto-refresh every 30 s · all times local",
                            object_name="muted"))
        layout.addLayout(top)

        # KPI cards
        kpi_row = QHBoxLayout()
        kpi_row.setSpacing(7)
        self.kpi_labels: dict[str, tuple[QLabel, QLabel]] = {}
        for key, title in (
                ("reports", "REPORTS UPLOADED"),
                ("projects", "PROJECTS UPLOADED"),
                ("data", "DATA UPLOADED"),
                ("rate", "UPLOAD SUCCESS RATE"),
                ("speed", "AVG UPLOAD SPEED"),
                ("incidents", "NETWORK INCIDENTS")):
            frame = QFrame()
            frame.setObjectName("spCard")
            frame.setMinimumHeight(76)
            box = QVBoxLayout(frame)
            box.setContentsMargins(10, 7, 10, 7)
            box.setSpacing(1)
            box.addWidget(label(title, size=9, bold=True,
                                color="#4f6a83"))
            value = label("—", size=19, bold=True)
            sub = label("", size=9, color="#6b7e91")
            box.addWidget(value)
            box.addWidget(sub)
            self.kpi_labels[key] = (value, sub)
            kpi_row.addWidget(frame, 1)
        layout.addLayout(kpi_row)

        # Charts row
        charts_row = QHBoxLayout()
        charts_row.setSpacing(8)
        volume_card, volume_lay = card_frame()
        volume_card.setMinimumHeight(244)
        volume_head = QHBoxLayout()
        volume_head.addWidget(label("Upload volume & speed", size=13,
                                    bold=True))
        self.vol_period_label = label("", size=10, color="#6b7e91")
        volume_head.addWidget(self.vol_period_label)
        volume_head.addStretch(1)
        for text, color in (("■ Reports", "#1f6fa8"),
                            ("■ Failed", "#b54a44"),
                            ("— Avg speed", "#0f8b8d")):
            volume_head.addWidget(label(text, size=9, bold=True,
                                        color=color))
        volume_lay.addLayout(volume_head)
        self.volume_chart = VolumeSpeedChart()
        volume_lay.addWidget(self.volume_chart, 1)
        charts_row.addWidget(volume_card, 4)

        speed_card, speed_lay = card_frame()
        speed_card.setMinimumHeight(244)
        speed_head = QHBoxLayout()
        speed_head.addWidget(label("Speed distribution", size=13,
                                   bold=True))
        speed_head.addStretch(1)
        self.speed_summary_label = label("", size=9, color="#6b7e91")
        speed_head.addWidget(self.speed_summary_label)
        speed_lay.addLayout(speed_head)
        self.speed_hist = SpeedHistogram()
        speed_lay.addWidget(self.speed_hist, 1)
        charts_row.addWidget(speed_card, 3)

        eff_card, eff_lay = card_frame()
        eff_card.setMinimumHeight(244)
        eff_head = QHBoxLayout()
        eff_head.addWidget(label("Pack & upload efficiency", size=13,
                                 bold=True))
        eff_head.addStretch(1)
        eff_head.addWidget(label("average per completed run",
                                 size=9, color="#6b7e91"))
        eff_lay.addLayout(eff_head)

        pack_sub = QFrame()
        pack_sub.setObjectName("spSubCard")
        pack_box = QVBoxLayout(pack_sub)
        pack_box.setContentsMargins(9, 6, 9, 6)
        pack_box.setSpacing(3)
        pack_top = QHBoxLayout()
        pack_top.addWidget(pill("PACK & UPLOAD NOW", "#e2ecf4",
                                "#1a5d8f", "#c3d4e2", 8))
        self.eff_pack_counts = label("", size=9, color="#5f7388")
        pack_top.addWidget(self.eff_pack_counts)
        pack_top.addStretch(1)
        pack_box.addLayout(pack_top)
        cols = QHBoxLayout()
        left_col = QVBoxLayout()
        left_col.setSpacing(1)
        left_col.addWidget(label("PACK TIME", size=8, bold=True,
                                 color="#4f6a83"))
        self.eff_pack_time = label("—", size=15, bold=True)
        self.eff_pack_sub = label("", size=9, color="#6b7e91")
        left_col.addWidget(self.eff_pack_time)
        left_col.addWidget(self.eff_pack_sub)
        cols.addLayout(left_col, 1)
        right_col = QVBoxLayout()
        right_col.setSpacing(1)
        right_col.addWidget(label("UPLOAD TIME", size=8, bold=True,
                                  color="#4f6a83"))
        self.eff_upload_time = label("—", size=15, bold=True)
        self.eff_upload_sub = label("", size=9, color="#6b7e91")
        right_col.addWidget(self.eff_upload_time)
        right_col.addWidget(self.eff_upload_sub)
        cols.addLayout(right_col, 1)
        pack_box.addLayout(cols)
        bottom_row = QHBoxLayout()
        bottom_row.addWidget(label("UPLOAD SPEED", size=8, bold=True,
                                   color="#4f6a83"))
        self.eff_speed_value = label("—", size=11, bold=True)
        bottom_row.addWidget(self.eff_speed_value)
        bottom_row.addStretch(1)
        bottom_row.addWidget(label("ZIP SIZE SAVED", size=8, bold=True,
                                   color="#4f6a83"))
        self.eff_zip_saved = label("—", size=11, bold=True)
        bottom_row.addWidget(self.eff_zip_saved)
        pack_box.addLayout(bottom_row)
        eff_lay.addWidget(pack_sub)

        sync_sub = QFrame()
        sync_sub.setObjectName("spSubCard")
        sync_box = QVBoxLayout(sync_sub)
        sync_box.setContentsMargins(9, 6, 9, 6)
        sync_box.setSpacing(3)
        sync_top = QHBoxLayout()
        sync_top.addWidget(pill("SYNC NOW", "#e2ecf4", "#1a5d8f",
                                "#c3d4e2", 8))
        self.eff_sync_counts = label("", size=9, color="#5f7388")
        sync_top.addWidget(self.eff_sync_counts)
        sync_top.addStretch(1)
        sync_box.addLayout(sync_top)
        self.eff_sync_line = label("", size=10, bold=True)
        self.eff_sync_line.setWordWrap(True)
        sync_box.addWidget(self.eff_sync_line)
        eff_lay.addWidget(sync_sub)
        eff_lay.addStretch(1)
        charts_row.addWidget(eff_card, 4)
        layout.addLayout(charts_row)

        # Bottom tables row
        tables_row = QHBoxLayout()
        tables_row.setSpacing(8)
        projects_card, projects_lay = card_frame()
        projects_lay.setContentsMargins(12, 10, 12, 9)
        projects_head = QHBoxLayout()
        projects_head.addWidget(label("Top projects by uploaded reports",
                                      size=13, bold=True))
        self.projects_hint = label("", size=9, color="#6b7e91")
        projects_head.addWidget(self.projects_hint)
        projects_head.addStretch(1)
        projects_lay.addLayout(projects_head)
        project_header = QHBoxLayout()
        project_header.setSpacing(4)
        self._add_project_columns(project_header, header=True)
        projects_lay.addLayout(project_header)
        self.projects_scroll = QScrollArea()
        self.projects_scroll.setWidgetResizable(True)
        self.projects_scroll.setFrameShape(QFrame.Shape.NoFrame)
        self.projects_scroll.setHorizontalScrollBarPolicy(
            Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        self.projects_scroll.setVerticalScrollBarPolicy(
            Qt.ScrollBarPolicy.ScrollBarAsNeeded)
        self.projects_scroll.setMinimumHeight(128)
        self.projects_host = QWidget()
        self.projects_host.setStyleSheet("background: transparent;")
        self.projects_rows = QVBoxLayout(self.projects_host)
        self.projects_rows.setContentsMargins(0, 0, 3, 0)
        self.projects_rows.setSpacing(2)
        self.projects_scroll.setWidget(self.projects_host)
        projects_lay.addWidget(self.projects_scroll, 1)
        self.projects_foot = label("", size=9, color="#6b7e91")
        projects_lay.addWidget(self.projects_foot)
        tables_row.addWidget(projects_card, 1)

        incidents_card, incidents_lay = card_frame()
        incidents_lay.setContentsMargins(12, 10, 12, 9)
        incidents_head = QHBoxLayout()
        incidents_head.addWidget(label("Recent incidents & failures",
                                       size=13, bold=True))
        self.incidents_hint = label("", size=9, color="#6b7e91")
        incidents_head.addWidget(self.incidents_hint)
        incidents_head.addStretch(1)
        incidents_lay.addLayout(incidents_head)
        incident_header = QHBoxLayout()
        incident_header.setSpacing(4)
        self._add_incident_columns(incident_header, header=True)
        incidents_lay.addLayout(incident_header)
        self.incidents_scroll = QScrollArea()
        self.incidents_scroll.setWidgetResizable(True)
        self.incidents_scroll.setFrameShape(QFrame.Shape.NoFrame)
        self.incidents_scroll.setHorizontalScrollBarPolicy(
            Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        self.incidents_scroll.setVerticalScrollBarPolicy(
            Qt.ScrollBarPolicy.ScrollBarAsNeeded)
        self.incidents_scroll.setMinimumHeight(128)
        self.incidents_host = QWidget()
        self.incidents_host.setStyleSheet("background: transparent;")
        self.incidents_rows = QVBoxLayout(self.incidents_host)
        self.incidents_rows.setContentsMargins(0, 0, 3, 0)
        self.incidents_rows.setSpacing(2)
        self.incidents_scroll.setWidget(self.incidents_host)
        incidents_lay.addWidget(self.incidents_scroll, 1)
        self.incidents_foot = label("", size=9, color="#6b7e91")
        incidents_lay.addWidget(self.incidents_foot)
        tables_row.addWidget(incidents_card, 1)
        layout.addLayout(tables_row, 1)

        footer = QHBoxLayout()
        footer.setSpacing(8)
        footer.addWidget(label(
            "Local statistics only · work/upload_stats/history.jsonl · "
            "no report contents or credentials stored",
            size=10, color="#6b7e91"))
        footer.addStretch(1)
        self.btn_config = primary_btn("Config", 150)
        self.btn_config.setToolTip(
            "Open the two SharePoint configuration pages "
            "(connection, local folders & push).")
        self.btn_config.clicked.connect(self.show_connection_page)
        self.btn_exit = ghost_btn("Exit", 96)
        self.btn_exit.clicked.connect(self.accept)
        footer.addWidget(self.btn_config)
        footer.addWidget(self.btn_exit)
        layout.addLayout(footer)
        self.stack.addWidget(page)

    # dashboard table columns
    PROJECT_COLS = (
        ("CORE ID", 54, 0), ("PROJECT", 0, 1), ("REPORTS", 48, 0),
        ("DATA", 58, 0), ("SUCCESS", 52, 0), ("AVG SPEED", 68, 0),
    )
    INCIDENT_COLS = (
        ("DATE", 48, 0), ("TIME", 34, 0), ("CORE ID", 44, 0),
        ("EVENT", 0, 1), ("DURATION", 54, 0), ("OUTCOME", 132, 0),
    )

    @staticmethod
    def _table_cell(text: str, width: int, *, bold: bool = False,
                    color: str = "#173049", size: int = 10,
                    align=None) -> QLabel:
        widget = ElidedLabel(str(text))
        widget.setStyleSheet(
            f"QLabel {{ color: {color}; font-size: {size}px; "
            f"font-weight: {'700' if bold else '400'}; "
            "background: transparent; }")
        widget.setMinimumWidth(0)
        if width:
            widget.setFixedWidth(width)
        if align is not None:
            widget.setAlignment(align)
        widget.setToolTip(str(text))
        return widget

    def _add_project_columns(self, layout: QHBoxLayout, *,
                             header: bool = False) -> None:
        for text, width, stretch in self.PROJECT_COLS:
            cell = self._table_cell(
                text, width, bold=header,
                color="#4f6a83" if header else "#173049",
                size=9 if header else 10)
            if stretch:
                cell.setSizePolicy(QSizePolicy.Policy.Ignored,
                                   QSizePolicy.Policy.Preferred)
                layout.addWidget(cell, stretch)
            else:
                layout.addWidget(cell)

    def _add_incident_columns(self, layout: QHBoxLayout, *,
                              header: bool = False) -> None:
        for text, width, stretch in self.INCIDENT_COLS:
            cell = self._table_cell(
                text, width, bold=header,
                color="#4f6a83" if header else "#173049",
                size=9 if header else 10)
            if stretch:
                cell.setSizePolicy(QSizePolicy.Policy.Ignored,
                                   QSizePolicy.Policy.Preferred)
                layout.addWidget(cell, stretch)
            else:
                layout.addWidget(cell)

    @staticmethod
    def _clear_layout(layout) -> None:
        while layout.count():
            item = layout.takeAt(0)
            widget = item.widget()
            if widget is not None:
                widget.hide()
                widget.setParent(None)
                widget.deleteLater()
            child = item.layout()
            if child is not None:
                SharePointCenterDialog._clear_layout(child)

    def _on_period_changed(self, _index: int) -> None:
        self._refresh_dashboard()

    def _refresh_dashboard(self) -> None:
        period = str(self.period_combo.currentData()
                     or upload_history.DEFAULT_PERIOD)
        records = upload_history.load_records(self._history_file)
        agg = upload_history.aggregate(records, period)
        self.range_label.setText(agg["range_text"])
        self.vol_period_label.setText(agg["period_label"].lower())

        reports_value, reports_sub = self.kpi_labels["reports"]
        reports_value.setText(f"{int(agg['reports']):,}")
        reports_sub.setText(
            f"{int(agg['attempted_reports']):,} attempted · "
            f"{int(agg['failed_reports']):,} failed")

        projects_value, projects_sub = self.kpi_labels["projects"]
        projects_value.setText(str(int(agg["projects"])))
        projects_sub.setText("Core IDs with ≥ 1 upload")

        data_value, data_sub = self.kpi_labels["data"]
        data_value.setText(upload_history.format_bytes(agg["bytes"]))
        per_report = (agg["bytes"] / agg["reports"]
                      if agg["reports"] else 0)
        data_sub.setText(
            f"{int(agg['files']):,} files · "
            f"{upload_history.format_bytes(per_report)} / report")

        rate_value, rate_sub = self.kpi_labels["rate"]
        if agg["success_rate"] is None:
            rate_value.setText("—")
            rate_sub.setText("no upload attempts in period")
        else:
            rate_value.setText(f"{agg['success_rate'] * 100:.1f}%")
            rate_sub.setText("successful reports / attempted reports")

        speed_value, speed_sub = self.kpi_labels["speed"]
        speed = agg["avg_speed_mbps"]
        speed_value.setText(upload_history.format_speed(speed))
        if speed is None:
            speed_sub.setText("no completed uploads yet")
        else:
            speed_sub.setText(
                f"{speed * 8:.1f} Mbit/s · median "
                f"{upload_history.format_speed(agg['median_speed_mbps'])}")

        inc_value, inc_sub = self.kpi_labels["incidents"]
        inc_value.setText(str(int(agg["network_incidents"])))
        inc_sub.setText(
            f"{int(agg['session_drops'])} session drops · "
            f"{int(agg['network_failures'])} network failures")

        self.volume_chart.set_rows(agg["daily"])
        self.speed_hist.set_buckets(agg["speed_histogram"])
        median = agg["median_speed_mbps"]
        p95 = agg["p95_speed_mbps"]
        self.speed_summary_label.setText(
            "median — · P95 —" if median is None else
            f"median {median:.2f} · P95 "
            f"{p95:.2f} MB/s" if p95 is not None else
            f"median {median:.2f} MB/s")
        self._refresh_efficiency(agg)
        self._refresh_projects_table(agg)
        self._refresh_incidents_table(agg)
        if self._header_mode == "dashboard":
            self._refresh_header()

    def _refresh_efficiency(self, agg: dict) -> None:
        pack = agg["pack"]
        if pack.get("present"):
            self.eff_pack_counts.setText(
                f"{pack['zips']} ZIPs · {pack['reports']} reports · "
                f"{upload_history.format_bytes(pack['pack_sent'])} sent")
            self.eff_pack_time.setText(f"{pack['pack_seconds']:.1f} s")
            self.eff_pack_sub.setText(
                f"{pack['pack_seconds'] / max(1, pack['reports']):.2f} s / "
                f"ZIP · {upload_history.format_bytes(pack['packed_bytes'])} "
                "local")
            self.eff_upload_time.setText(
                f"{pack['upload_seconds']:.1f} s")
            speed = pack.get("speed_mbps")
            per_report = pack.get("s_per_report")
            self.eff_upload_sub.setText(
                (f"{speed:.2f} MB/s · {per_report:.1f} s / report"
                 if speed is not None and per_report is not None else "—"))
            self.eff_speed_value.setText(
                (f"{speed:.2f} MB/s ({speed * 8:.1f} Mbit/s)"
                 if speed is not None else "—"))
            saved = pack.get("saving_pct")
            self.eff_zip_saved.setText(
                f"{saved:.1f}%" if saved is not None else "—")
        else:
            self.eff_pack_counts.setText("no completed pack run yet")
            self.eff_pack_time.setText("—")
            self.eff_pack_sub.setText("—")
            self.eff_upload_time.setText("—")
            self.eff_upload_sub.setText("—")
            self.eff_speed_value.setText("—")
            self.eff_zip_saved.setText("—")
        sync = agg["sync"]
        if sync.get("present"):
            self.eff_sync_counts.setText(
                f"per run: {sync['files']:.0f} files · "
                f"{upload_history.format_bytes(sync['bytes'])}")
            speed = sync.get("speed_mbps")
            per_file = sync.get("s_per_file")
            parts = [f"{sync['seconds']:.1f} s"]
            if speed is not None:
                parts.append(f"{speed:.2f} MB/s ({speed * 8:.1f} Mbit/s)")
            if per_file is not None:
                parts.append(f"{per_file:.2f} s / file")
            self.eff_sync_line.setText(" · ".join(parts))
        else:
            self.eff_sync_counts.setText("no completed sync run yet")
            self.eff_sync_line.setText("—")

    def _refresh_projects_table(self, agg: dict) -> None:
        self._clear_layout(self.projects_rows)
        rows = agg["top_projects"]
        if not rows:
            self.projects_rows.addWidget(label(
                "No uploaded reports in this period.", size=10,
                color="#6b7e91"))
        for row in rows:
            line = QHBoxLayout()
            line.setSpacing(4)
            success = row.get("success_rate")
            success_text = (f"{success * 100:.1f}%"
                            if success is not None else "—")
            success_color = ("#b54a44" if success is not None
                             and success < 0.98 else "#173049")
            speed = row.get("avg_speed_mbps")
            cells = [
                (str(row["core_id"]), 54, True, "#1a5d8f", None),
                (str(row.get("project_name") or "—"), 0, False,
                 "#173049", 1),
                (f"{int(row.get('reports') or 0):,}", 48, False,
                 "#173049", None),
                (upload_history.format_bytes(row.get("bytes")), 58,
                 False, "#173049", None),
                (success_text, 52, False, success_color, None),
                (f"{speed:.2f} MB/s" if speed is not None else "—", 68,
                 False, "#173049", None),
            ]
            for text, width, bold, color, stretch in cells:
                cell = self._table_cell(text, width, bold=bold, color=color)
                if stretch:
                    cell.setSizePolicy(QSizePolicy.Policy.Ignored,
                                       QSizePolicy.Policy.Preferred)
                    line.addWidget(cell, stretch)
                else:
                    line.addWidget(cell)
            wrapper = QWidget()
            wrapper.setLayout(line)
            self.projects_rows.addWidget(wrapper)
        self.projects_rows.addStretch(1)
        total = len(rows)
        self.projects_hint.setText(
            f"{agg['period_label'].lower()} · showing {total} of "
            f"{total} projects")
        self.projects_foot.setText(
            f"Showing all {total} projects" if total else
            "No project activity in this report period")

    def _refresh_incidents_table(self, agg: dict) -> None:
        self._clear_layout(self.incidents_rows)
        rows = agg["incidents"]
        if not rows:
            self.incidents_rows.addWidget(label(
                f"No incidents or failures in {agg['period_label'].lower()}.",
                size=10, color="#6b7e91"))
        for row in rows:
            line = QHBoxLayout()
            line.setSpacing(4)
            colors = {"ok": "#1e7a46", "fail": "#b54a44",
                      "warn": "#8a5a12"}
            outcome_color = colors.get(str(row.get("outcome_kind")),
                                       "#173049")
            core = str(row.get("core_id") or "")
            cells = [
                (str(row.get("date") or ""), 48, False, "#173049", None),
                (str(row.get("time") or ""), 34, False, "#173049", None),
                (core or "—", 44, True, "#1a5d8f", None),
                (str(row.get("event") or ""), 0, False, "#173049", 1),
                (str(row.get("duration") or "—"), 54, False,
                 "#5f7388", None),
                (str(row.get("outcome") or ""), 132, True, outcome_color,
                 None),
            ]
            for text, width, bold, color, stretch in cells:
                cell = self._table_cell(text, width, bold=bold, color=color)
                if stretch:
                    cell.setSizePolicy(QSizePolicy.Policy.Ignored,
                                       QSizePolicy.Policy.Preferred)
                    line.addWidget(cell, stretch)
                else:
                    line.addWidget(cell)
            wrapper = QWidget()
            wrapper.setLayout(line)
            self.incidents_rows.addWidget(wrapper)
        self.incidents_rows.addStretch(1)
        total = len(rows)
        self.incidents_hint.setText(
            f"{total} event{'s' if total != 1 else ''} · "
            f"{int(agg['upload_failures'])} upload failures · "
            f"{int(agg['network_failures'])} network failures · "
            f"{int(agg['session_drops'])} session drops")
        self.incidents_foot.setText(
            f"Showing {total} of {total} events from "
            f"{agg['period_label'].lower()}" if total else
            "No events in the selected period")

    def _auto_refresh(self) -> None:
        if self._header_mode == "dashboard":
            self._refresh_dashboard()
        else:
            self._refresh_header()
        self._refresh_last_runs()
        if self.isVisible():
            self._auto_tick()

    def _can_auto_upload(self) -> bool:
        if self.virtual:
            return True
        if self._session is not None and self._session.cookies:
            return True
        return bool(self._section.get("token"))

    def _session_auto_tick(self) -> bool:
        """Arm / run one background Session Check probe when due."""
        cfg = session_check_config(self._collect_section())
        if not cfg.get("enabled"):
            return False
        now = time.time()
        state = session_check.load_state(self._state_root)
        machine = session_check.SessionCheckMachine(cfg, state, now=now)
        if (str(state.get("state") or session_check.STATE_GREY)
                == session_check.STATE_GREY
                and float(state.get("next_probe_ts") or 0.0) <= 0.0):
            machine.arm()
            session_check.save_state(machine.snapshot(), self._state_root)
            self._refresh_header()
            return False
        if not machine.due():
            return False
        if not self._can_auto_upload():
            return False
        self._start_test_connection(auto=True)
        return True

    def _auto_tick(self) -> None:
        if not self.isVisible() or self._action_running:
            return
        if self._probe_thread is not None:
            return
        if self._session_auto_tick():
            return
        if not getattr(self, "_auto_push_ready", False):
            return
        if time.time() < self._auto_retry_at:
            return
        if not self._can_auto_upload():
            return
        section = self._collect_section()
        projects = enabled_projects(section.get("projects") or [])
        if not projects:
            return
        scheme = str((section.get("push_scheme") or {}).get("scheme")
                     or "daily")
        if scheme == "sync":
            if time.time() - self._last_auto_sync < 30.0:
                return
            if self._start_action("sync", auto=True):
                self._last_auto_sync = time.time()
            return
        if not push_due(section, datetime.now()):
            return
        if not self._start_action("pack", auto=True):
            self._auto_retry_at = time.time() + 60.0

    # =================================================== CONNECTION PAGE
    def _build_connection_page(self) -> None:
        scroll = QScrollArea()
        scroll.setWidgetResizable(True)
        scroll.setFrameShape(QFrame.Shape.NoFrame)
        scroll.setHorizontalScrollBarPolicy(
            Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        content = QWidget()
        content.setObjectName("spPage")
        layout = QVBoxLayout(content)
        layout.setContentsMargins(0, 0, 2, 0)
        layout.setSpacing(7)
        scroll.setWidget(content)

        tabs = self._build_tabs(active=1)
        layout.addLayout(tabs)
        address_card = self._build_address_card()
        hash_card = self._build_hash_card()
        login_card = self._build_login_card()
        # Page 1 is deliberately compact so all three modules (Address,
        # Hash Import, Login / Test) fit without a vertical scrollbar on
        # 1132x720 and 1360x900 windows.
        for card in (address_card, hash_card, login_card):
            card.layout().setContentsMargins(18, 10, 18, 10)
            card.layout().setSpacing(6)
        layout.addWidget(address_card)
        layout.addWidget(hash_card)
        layout.addWidget(login_card)
        footer = QHBoxLayout()
        footer.addWidget(label(
            "No password is stored; saved address + hash pairs and the "
            "remote folder are kept in the station config.",
            size=10, color="#6b7e91"))
        footer.addStretch(1)
        self.connection_saved_label = label("", object_name="okText")
        footer.addWidget(self.connection_saved_label)
        self.btn_next = primary_btn("Next", 92)
        self.btn_next.clicked.connect(self.show_folder_push_page)
        self.btn_close_connection = ghost_btn("Close", 88)
        self.btn_close_connection.clicked.connect(self.accept)
        footer.addWidget(self.btn_next)
        footer.addWidget(self.btn_close_connection)
        layout.addStretch(1)
        layout.addLayout(footer)
        layout.setSizeConstraint(QLayout.SizeConstraint.SetMinAndMaxSize)
        self.stack.addWidget(scroll)
        self.page_connection = scroll

    def _build_tabs(self, active: int) -> QHBoxLayout:
        row = QHBoxLayout()
        row.setSpacing(8)
        tab_connection = QPushButton(
            ("✓  " if active < 2 else "") + "1   SharePoint")
        tab_folder = QPushButton("2   Local Folder && Push")
        for button in (tab_connection, tab_folder):
            button.setSizePolicy(QSizePolicy.Policy.Expanding,
                                 QSizePolicy.Policy.Fixed)
        tab_connection.clicked.connect(self.show_connection_page)
        tab_folder.clicked.connect(self.show_folder_push_page)
        row.addWidget(tab_connection, 1)
        row.addWidget(tab_folder, 1)
        if not hasattr(self, "_tab_sets"):
            self._tab_sets = []
        self._tab_sets.append((tab_connection, tab_folder))
        self._style_tabs(active)
        return row

    def _style_tabs(self, active: int) -> None:
        for tab_connection, tab_folder in getattr(self, "_tab_sets", []):
            tab_connection.setObjectName(
                "stepActive" if active == 1 else "stepDone")
            tab_connection.setText(
                ("✓  " if active > 1 else "") + "1   SharePoint")
            tab_folder.setObjectName(
                "stepActive" if active == 2 else
                "stepDone" if active > 2 else "stepIdle")
            tab_folder.setText("2   Local Folder && Push")
            for button in (tab_connection, tab_folder):
                button.style().unpolish(button)
                button.style().polish(button)

    def _build_address_card(self) -> QFrame:
        frame, layout = card_frame()
        section_header(
            layout, "1", "Address",
            "Saved links appear in the dropdown · right-click a saved "
            "link → Remove…")
        row = QHBoxLayout()
        row.setSpacing(8)
        self.address_combo = AddressCombo()
        self.address_combo.lineEdit().setPlaceholderText(
            "https://corp.sharepoint.com/sites/ict-reports/Shared Documents")
        self.address_combo.currentTextChanged.connect(self._on_address_changed)
        self.address_combo.removeRequested.connect(self._remove_profile)
        row.addWidget(self.address_combo, 1)
        self.btn_open_browser = ghost_btn("Open in System Browser…")
        self.btn_open_browser.clicked.connect(self._open_in_system_browser)
        row.addWidget(self.btn_open_browser)
        layout.addLayout(row)

        remote_row = QHBoxLayout()
        remote_row.setSpacing(10)
        remote_row.addWidget(label("Remote folder name", size=12, bold=True))
        self.remote_folder_edit = QLineEdit()
        self.remote_folder_edit.setPlaceholderText(default_station_folder())
        self.remote_folder_edit.setFixedWidth(290)
        self.remote_folder_edit.setToolTip(
            "Folder name on SharePoint that isolates this station's "
            "uploads. Default = computer name; edit to customize.")
        self.remote_folder_edit.textChanged.connect(self._validate_remote_folder)
        remote_row.addWidget(self.remote_folder_edit)
        remote_row.addWidget(label(
            "Default = computer name · edit to customize",
            size=10, color="#6b7e91"))
        remote_row.addStretch(1)
        layout.addLayout(remote_row)

        status_row = QHBoxLayout()
        status_row.setSpacing(12)
        self.address_status = label("", size=11, color="#6b7e91")
        status_row.addWidget(self.address_status)
        self.remote_preview = label("", size=10, color="#6b7e91")
        self.remote_preview.setSizePolicy(
            QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Preferred)
        status_row.addWidget(self.remote_preview, 1)
        status_row.addWidget(label(
            "Station_Equipment_config.yaml → sharepoint.remote_folder_name",
            size=10, color="#6b7e91"))
        layout.addLayout(status_row)
        return frame

    def _build_hash_card(self) -> QFrame:
        frame, layout = card_frame()
        section_header(
            layout, "2", "Hash Import",
            "FedAuth = LONG value (1,603 chars) · rtFa = SHORT value (632 chars)")
        layout.addWidget(label(
            "Paste cookie values or click Edit… for the full editor. "
            "Validation is live; Import and Save unlock when the address "
            "and both hashes are valid.",
            size=11, color="#4f6a83", wrap=True))
        self.fed_edit = QLineEdit()
        self.rtfa_edit = QLineEdit()
        self.fed_edit.setPlaceholderText(
            "Paste here or click Edit… for the full FedAuth value")
        self.rtfa_edit.setPlaceholderText(
            "Paste here or click Edit… for the full rtFa value")
        for edit in (self.fed_edit, self.rtfa_edit):
            edit.setMinimumHeight(28)
            edit.setToolTip(
                "Paste the cookie value directly, or click Edit… to open "
                "the full multi-line hash editor.")
            edit.textChanged.connect(self._validate_hashes)
        self.btn_edit_fed = ghost_btn("Edit…", 82)
        self.btn_edit_fed.clicked.connect(
            lambda: self._edit_hash("FedAuth", "LONG VALUE",
                                    FEDAUTH_LENGTH, self.fed_edit))
        self.btn_edit_rtfa = ghost_btn("Edit…", 82)
        self.btn_edit_rtfa.clicked.connect(
            lambda: self._edit_hash("rtFa", "SHORT VALUE",
                                    RTFA_LENGTH, self.rtfa_edit))
        self.fed_icon = QLabel("")
        self.rtfa_icon = QLabel("")
        self.fed_status = label("", size=10)
        self.rtfa_status = label("", size=10)
        self.fed_count = label("", size=10, color="#6b7e91")
        self.rtfa_count = label("", size=10, color="#6b7e91")
        self._hash_row(layout, "FedAuth", "LONG VALUE",
                       FEDAUTH_LENGTH, self.fed_edit, self.fed_icon,
                       self.fed_status, self.fed_count, self.btn_edit_fed)
        self._hash_row(layout, "rtFa", "SHORT VALUE",
                       RTFA_LENGTH, self.rtfa_edit, self.rtfa_icon,
                       self.rtfa_status, self.rtfa_count, self.btn_edit_rtfa)
        buttons = QHBoxLayout()
        self.hash_ready_label = label("", size=11, color="#6b7e91",
                                      wrap=True)
        buttons.addWidget(self.hash_ready_label, 1)
        self.btn_import = ghost_btn("Import", 104)
        self.btn_import.clicked.connect(self.import_hash_session)
        self.btn_save_connection = primary_btn("Save to station config", 210)
        self.btn_save_connection.clicked.connect(
            lambda: self.save_to_station_config(from_connection=True))
        buttons.addWidget(self.btn_import)
        buttons.addWidget(self.btn_save_connection)
        layout.addLayout(buttons)
        return frame

    def _hash_row(self, layout, title: str, tag_text: str, expected: int,
                  edit: QLineEdit, icon: QLabel, status: QLabel,
                  count: QLabel, edit_btn: QPushButton | None = None) -> None:
        row = QHBoxLayout()
        row.setSpacing(6)
        row.addWidget(label(f"{title}=", size=12, bold=True))
        row.addWidget(pill(tag_text, "#e8f1fa", "#1a5d8f",
                            "#c3d4e2", 8))
        row.addWidget(edit, 1)
        icon.setFixedSize(22, 22)
        icon.setAlignment(Qt.AlignmentFlag.AlignCenter)
        row.addWidget(icon)
        if edit_btn is not None:
            row.addWidget(edit_btn)
        layout.addLayout(row)
        foot = QHBoxLayout()
        foot.setSpacing(8)
        foot.addWidget(status)
        foot.addStretch(1)
        foot.addWidget(label(f"Expected: {expected:,} chars",
                             size=10, color="#6b7e91"))
        foot.addWidget(count)
        layout.addLayout(foot)

    def _build_login_card(self) -> QFrame:
        frame, layout = card_frame()
        section_header(layout, "3", "Login / Test",
                       "Uses the imported session · no password stored")
        session_card = QFrame()
        session_card.setObjectName("spSubCard")
        card_box = QHBoxLayout(session_card)
        card_box.setContentsMargins(10, 5, 10, 5)
        card_box.setSpacing(8)
        self.avatar_label = QLabel("—")
        self.avatar_label.setFixedSize(30, 30)
        self.avatar_label.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.avatar_label.setStyleSheet(
            "QLabel { background-color: #1f6fa8; color: #ffffff; "
            "border-radius: 15px; font-size: 11px; font-weight: 700; }")
        card_box.addWidget(self.avatar_label)
        text_col = QVBoxLayout()
        text_col.setSpacing(0)
        name_row = QHBoxLayout()
        self.login_name_label = label("Not signed in", size=12, bold=True)
        name_row.addWidget(self.login_name_label)
        self.login_pill = pill("NOT SIGNED IN", "#edf2f6", "#5f7388",
                               "#d3e4f2", 8)
        name_row.addWidget(self.login_pill)
        name_row.addStretch(1)
        text_col.addLayout(name_row)
        self.login_detail_label = label("", size=10, color="#6b7e91")
        text_col.addWidget(self.login_detail_label)
        card_box.addLayout(text_col, 1)

        # Session summary and both actions share one row so Login / Test
        # stays fully visible without adding another vertical block.
        actions = QHBoxLayout()
        actions.setSpacing(8)
        actions.addWidget(session_card, 1)
        self.btn_signin = ghost_btn("Connect && Sign in…", 180)
        self.btn_signin.setEnabled(not self.virtual)
        self.btn_signin.clicked.connect(self.connect_and_sign_in)
        actions.addWidget(self.btn_signin)
        self.test_progress = QProgressBar()
        self.test_progress.setRange(0, 0)
        self.test_progress.setFixedWidth(110)
        self.test_progress.setTextVisible(False)
        self.test_progress.hide()
        actions.addWidget(self.test_progress)
        self.btn_test = primary_btn("Test Connection", 170)
        self.btn_test.clicked.connect(self._start_test_connection)
        actions.addWidget(self.btn_test)
        layout.addLayout(actions)
        self.test_status = label("", size=10, color="#6b7e91", wrap=True)
        layout.addWidget(self.test_status)
        return frame

    # ============================================== LOCAL FOLDER & PUSH
    def _build_folder_push_page(self) -> None:
        scroll = QScrollArea()
        scroll.setWidgetResizable(True)
        scroll.setFrameShape(QFrame.Shape.NoFrame)
        scroll.setHorizontalScrollBarPolicy(
            Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        content = QWidget()
        content.setObjectName("spPage")
        layout = QVBoxLayout(content)
        layout.setContentsMargins(0, 0, 2, 0)
        layout.setSpacing(9)
        scroll.setWidget(content)
        layout.addLayout(self._build_tabs(active=2))
        layout.addWidget(self._build_projects_card())
        layout.addWidget(self._build_push_card())
        layout.addWidget(self._build_session_check_card())

        footer = QHBoxLayout()
        footer.addWidget(label(
            "DUT reports: work\\DUT_Reports. Enabled folders, push scheme "
            "and Session Check: station config.", size=10,
            color="#6b7e91"))
        footer.addStretch(1)
        self.folder_saved_label = label("", object_name="okText")
        footer.addWidget(self.folder_saved_label)
        self.btn_back = ghost_btn("Back", 88)
        self.btn_back.clicked.connect(self.show_connection_page)
        self.btn_save_folder = primary_btn("Save to station config", 210)
        self.btn_save_folder.clicked.connect(
            lambda: self.save_to_station_config(from_connection=False))
        self.btn_close_folder = ghost_btn("Close", 88)
        self.btn_close_folder.clicked.connect(self.accept)
        footer.addWidget(self.btn_back)
        footer.addWidget(self.btn_save_folder)
        footer.addWidget(self.btn_close_folder)
        layout.addLayout(footer)
        layout.addStretch(1)
        layout.setSizeConstraint(QLayout.SizeConstraint.SetMinAndMaxSize)
        self.stack.addWidget(scroll)
        self.page_folder_push = scroll

    def _build_projects_card(self) -> QFrame:
        frame, layout = card_frame()
        section_header(
            layout, "4", "Local DUT Report Folders",
            "Enable checkbox · Config… per project · only enabled folders upload")
        controls = QHBoxLayout()
        controls.setSpacing(7)
        controls.addWidget(label("Projects", size=12, bold=True))
        self.btn_select_all = ghost_btn("Select all")
        self.btn_select_all.clicked.connect(lambda: self._select_all(True))
        self.btn_clear = ghost_btn("Clear")
        self.btn_clear.clicked.connect(lambda: self._select_all(False))
        self.btn_add_projects = primary_btn("Add…", 88)
        self.btn_add_projects.clicked.connect(self._open_add_projects)
        self.btn_remove_projects = danger_btn("Remove", 100)
        self.btn_remove_projects.clicked.connect(self._remove_checked_projects)
        for button in (self.btn_select_all, self.btn_clear,
                       self.btn_add_projects, self.btn_remove_projects):
            controls.addWidget(button)
        controls.addStretch(1)
        self.enabled_pill = pill("0 OF 0 ENABLED", "#e2ecf4", "#1a5d8f",
                                 "#c3d4e2", 9)
        controls.addWidget(self.enabled_pill)
        controls.addWidget(label(
            "Checked = upload · unchecked = configured but skipped",
            size=10, color="#6b7e91"))
        layout.addLayout(controls)
        self.project_scroll = QScrollArea()
        self.project_scroll.setWidgetResizable(True)
        self.project_scroll.setFrameShape(QFrame.Shape.StyledPanel)
        self.project_scroll.setHorizontalScrollBarPolicy(
            Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        self.project_scroll.setVerticalScrollBarPolicy(
            Qt.ScrollBarPolicy.ScrollBarAsNeeded)
        self.project_scroll.setFixedHeight(112)
        self.project_grid_host = QWidget()
        self.project_grid_host.setStyleSheet("background: transparent;")
        self.project_grid = QGridLayout(self.project_grid_host)
        self.project_grid.setContentsMargins(6, 6, 6, 6)
        self.project_grid.setHorizontalSpacing(7)
        self.project_grid.setVerticalSpacing(7)
        self.project_grid_host.setSizePolicy(
            QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Minimum)
        self.project_scroll.setWidget(self.project_grid_host)
        layout.addWidget(self.project_scroll)
        layout.addWidget(label(
            "6 per row · scroll for more · Add… opens work\\DUT_Reports "
            "(multi-select folders) · Remove deletes checked projects after "
            "confirmation · checked = upload, unchecked = configured but "
            "skipped.", size=10, color="#6b7e91"))
        self.project_cards: list[ProjectCard] = []
        return frame

    def _build_push_card(self) -> QFrame:
        frame, layout = card_frame()
        section_header(
            layout, "5", "Push Scheme",
            "Incremental · one Delta ZIP per Core ID · enabled folders only")
        scheme_row = QHBoxLayout()
        scheme_row.setSpacing(8)
        self.scheme_buttons: dict[str, QPushButton] = {}
        self.scheme_panels: dict[str, QFrame] = {}
        # Real-time
        rt_panel = QFrame()
        rt_panel.setObjectName("spSubCard")
        rt_panel.setMinimumWidth(0)
        rt_panel.setMinimumHeight(86)
        rt_lay = QVBoxLayout(rt_panel)
        rt_lay.setContentsMargins(10, 8, 10, 8)
        rt_lay.setSpacing(3)
        rt_top = QHBoxLayout()
        self.rb_sync = QPushButton("Real-time sync")
        self.rb_sync.setCheckable(True)
        self.rb_sync.setObjectName("schemeRadio")
        rt_top.addWidget(self.rb_sync)
        rt_top.addStretch(1)
        rt_top.addWidget(pill("PER FOLDER", "#e2ecf4", "#1a5d8f",
                              "#c3d4e2", 8))
        rt_lay.addLayout(rt_top)
        rt_desc = label(
            "Upload new / changed files per enabled folder",
            size=9, color="#4f6a83")
        rt_desc.setToolTip(
            "Real-time sync uploads new or changed files per enabled "
            "folder as test runs finish.")
        rt_lay.addWidget(rt_desc)
        rt_desc2 = label("as runs finish.", size=9, color="#4f6a83")
        rt_lay.addWidget(rt_desc2)
        rt_lay.addStretch(1)
        scheme_row.addWidget(rt_panel, 1)
        self.scheme_panels["sync"] = rt_panel
        self.scheme_buttons["sync"] = self.rb_sync
        # Daily
        daily_panel = QFrame()
        daily_panel.setObjectName("spSubCard")
        daily_panel.setMinimumWidth(0)
        daily_panel.setMinimumHeight(86)
        daily_lay = QVBoxLayout(daily_panel)
        daily_lay.setContentsMargins(10, 8, 10, 8)
        daily_lay.setSpacing(3)
        daily_top = QHBoxLayout()
        self.rb_daily = QPushButton("Daily push")
        self.rb_daily.setCheckable(True)
        self.rb_daily.setObjectName("schemeRadio")
        daily_top.addWidget(self.rb_daily)
        daily_top.addStretch(1)
        daily_top.addWidget(label("at", size=10, color="#4f6a83"))
        self.daily_time = TimeDropdown(self._push.get("daily_time", "17:00"))
        daily_top.addWidget(self.daily_time)
        daily_lay.addLayout(daily_top)
        daily_desc = label(
            "One Delta ZIP per Core ID per day — new / changed files only",
            size=9, color="#4f6a83")
        daily_desc.setToolTip(
            "One labelled Delta ZIP per Core ID per day (new / changed "
            "files only). Time dropdown has 48 half-hour presets and also "
            "accepts a typed time such as 17:25.")
        daily_lay.addWidget(daily_desc)
        daily_desc2 = label(
            "48 half-hour presets · editable, e.g. 17:25",
            size=9, color="#4f6a83")
        daily_lay.addWidget(daily_desc2)
        daily_lay.addStretch(1)
        scheme_row.addWidget(daily_panel, 1)
        self.scheme_panels["daily"] = daily_panel
        self.scheme_buttons["daily"] = self.rb_daily
        # Weekly
        weekly_panel = QFrame()
        weekly_panel.setObjectName("spSubCard")
        weekly_panel.setMinimumWidth(0)
        weekly_panel.setMinimumHeight(86)
        weekly_lay = QVBoxLayout(weekly_panel)
        weekly_lay.setContentsMargins(10, 8, 10, 8)
        weekly_lay.setSpacing(3)
        weekly_top = QHBoxLayout()
        self.rb_weekly = QPushButton("Weekly push")
        self.rb_weekly.setCheckable(True)
        self.rb_weekly.setObjectName("schemeRadio")
        weekly_top.addWidget(self.rb_weekly)
        weekly_top.addStretch(1)
        self.weekly_day = QComboBox()
        self.weekly_day.addItems(list(WEEKDAYS))
        self.weekly_day.setFixedWidth(92)
        weekly_top.addWidget(self.weekly_day)
        self.weekly_time = TimeDropdown(
            self._push.get("weekly_time", "17:00"))
        weekly_top.addWidget(self.weekly_time)
        weekly_lay.addLayout(weekly_top)
        weekly_desc = label(
            "One Delta ZIP per Core ID per week — new / changed files only",
            size=9, color="#4f6a83")
        weekly_desc.setToolTip(
            "One labelled Delta ZIP per Core ID per week (new / changed "
            "files only). Same 48 half-hour presets; typed times such as "
            "Friday 17:25 are accepted.")
        weekly_lay.addWidget(weekly_desc)
        weekly_desc2 = label(
            "Same 48 presets · editable, e.g. Friday 17:25",
            size=9, color="#4f6a83")
        weekly_lay.addWidget(weekly_desc2)
        weekly_lay.addStretch(1)
        scheme_row.addWidget(weekly_panel, 1)
        self.scheme_panels["weekly"] = weekly_panel
        self.scheme_buttons["weekly"] = self.rb_weekly
        layout.addLayout(scheme_row)
        # style scheme radios as cards/radio marks
        for key, button in self.scheme_buttons.items():
            button.setSizePolicy(QSizePolicy.Policy.Fixed,
                                 QSizePolicy.Policy.Fixed)
            button.setStyleSheet("""
                QPushButton { text-align: left; border: none;
                    background: transparent; color: #173049;
                    font-size: 12px; font-weight: 700; padding: 2px 5px; }
                QPushButton:checked { color: #1a5d8f; }
            """)
            button.clicked.connect(
                lambda checked=False, kind=key: self._set_push_scheme(kind))

        self.zip_head_host = QWidget()
        zip_head = QHBoxLayout(self.zip_head_host)
        zip_head.setContentsMargins(0, 0, 0, 0)
        zip_head.setSpacing(8)
        zip_head.addWidget(pill("DELTA ZIP PACKAGES", "#e3f3e8",
                                "#1e7a46", "#c4e2cf", 8))
        zip_head.addWidget(label(
            "One ZIP per Core ID — projects are never mixed in the same archive",
            size=12, bold=True))
        zip_head.addStretch(1)
        zip_head.addWidget(label(
            "only new / changed files since last successful push",
            size=9, color="#6b7e91"))
        layout.addWidget(self.zip_head_host)
        self.zip_cards_host = QWidget()
        self.zip_cards_host.setSizePolicy(
            QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Minimum)
        self.zip_cards_grid = QGridLayout(self.zip_cards_host)
        self.zip_cards_grid.setContentsMargins(0, 0, 0, 0)
        self.zip_cards_grid.setHorizontalSpacing(7)
        self.zip_cards_grid.setVerticalSpacing(6)
        layout.addWidget(self.zip_cards_host)

        action_row = QHBoxLayout()
        action_row.setSpacing(10)
        action_left = QVBoxLayout()
        action_left.setSpacing(2)
        self.action_headline = label(
            "Pack & Upload Now — ready", size=13, bold=True)
        action_left.addWidget(self.action_headline)
        self.action_detail = label("Pack: — · Upload: —", size=10,
                                   color="#3f5d78", wrap=True)
        action_left.addWidget(self.action_detail)
        self.action_progress = label("", size=10, color="#6b7e91",
                                     wrap=True)
        action_left.addWidget(self.action_progress)
        action_row.addLayout(action_left, 1)
        self.btn_sync_now = ghost_btn("Sync Now", 148)
        self.btn_sync_now.clicked.connect(
            lambda: self._start_action("sync"))
        self.btn_pack_now = primary_btn("Pack && Upload Now", 196)
        self.btn_pack_now.clicked.connect(
            lambda: self._start_action("pack"))
        action_row.addWidget(self.btn_sync_now)
        action_row.addWidget(self.btn_pack_now)
        layout.addLayout(action_row)

        last_box = QFrame()
        last_box.setObjectName("spSubCard")
        last_layout = QVBoxLayout(last_box)
        last_layout.setContentsMargins(9, 5, 9, 5)
        last_layout.setSpacing(2)
        for kind, prefix in (("sync", "LAST SYNC NOW"),
                             ("pack", "LAST PACK & UPLOAD")):
            line = QHBoxLayout()
            line.setSpacing(6)
            line.addWidget(pill(prefix, "#e2ecf4", "#1a5d8f",
                                "#c3d4e2", 8))
            text_label = label("No run recorded yet", size=10,
                               color="#173049")
            text_label.setTextInteractionFlags(
                Qt.TextInteractionFlag.TextSelectableByMouse)
            line.addWidget(text_label, 1)
            outcome = pill("—", "#edf2f6", "#5f7388", "#d3e4f2", 8)
            line.addWidget(outcome)
            last_layout.addLayout(line)
            if kind == "sync":
                self.last_sync_label = text_label
                self.last_sync_pill = outcome
            else:
                self.last_pack_label = text_label
                self.last_pack_pill = outcome
        layout.addWidget(last_box)
        return frame

    def _build_session_check_card(self) -> QFrame:
        frame, layout = card_frame()
        section_header(
            layout, "6", "Session Check",
            "Drives the Shopfloor lamp · saved in station config · "
            "applies immediately")
        controls = QHBoxLayout()
        controls.setSpacing(8)
        self.chk_session_enabled = QCheckBox(
            "Enable background session check")
        self.chk_session_enabled.toggled.connect(self._update_session_widgets)
        controls.addWidget(self.chk_session_enabled)
        controls.addWidget(label("First check", size=10, bold=True))
        self.spin_first_check = QSpinBox()
        self.spin_first_check.setRange(1, 1440)
        self.spin_first_check.setSuffix(" min")
        self.spin_first_check.setFixedWidth(78)
        self.spin_first_check.setValue(15)
        controls.addWidget(self.spin_first_check)
        controls.addWidget(label("Random retry", size=10, bold=True))
        self.spin_random_min = QSpinBox()
        self.spin_random_min.setRange(1, 1440)
        self.spin_random_min.setSuffix(" min")
        self.spin_random_min.setFixedWidth(78)
        self.spin_random_min.setValue(10)
        controls.addWidget(self.spin_random_min)
        controls.addWidget(label("—", size=10))
        self.spin_random_max = QSpinBox()
        self.spin_random_max.setRange(1, 1440)
        self.spin_random_max.setSuffix(" min")
        self.spin_random_max.setFixedWidth(78)
        self.spin_random_max.setValue(15)
        controls.addWidget(self.spin_random_max)
        controls.addWidget(label("Red after", size=10, bold=True))
        self.spin_red_after = QSpinBox()
        self.spin_red_after.setRange(1, 10)
        self.spin_red_after.setSuffix(" failures")
        self.spin_red_after.setFixedWidth(112)
        self.spin_red_after.setValue(3)
        self.spin_red_after.setToolTip(
            "Consecutive failed checks before the lamp turns red (1–10).")
        controls.addWidget(self.spin_red_after)
        controls.addStretch(1)
        layout.addLayout(controls)

        cards_row = QHBoxLayout()
        cards_row.setSpacing(8)
        worker_card = QFrame()
        worker_card.setObjectName("spSubCard")
        wl = QVBoxLayout(worker_card)
        wl.setContentsMargins(9, 6, 9, 6)
        wl.setSpacing(2)
        wh = QHBoxLayout()
        wh.addWidget(pill("WORKER THREAD", "#e2ecf4", "#1a5d8f",
                          "#c3d4e2", 8))
        wh.addWidget(label("Non-blocking background worker", size=11,
                           bold=True))
        wh.addStretch(1)
        wl.addLayout(wh)
        wl.addWidget(label(
            "Dedicated daemon thread — probes and upload network I/O never "
            "run on the GUI/test thread. Single in-flight request, short "
            "timeout, overlapping probe skipped, queued Qt signal only "
            "on state change.", size=9, color="#4f6a83", wrap=True))
        cards_row.addWidget(worker_card, 1)
        manual_card = QFrame()
        manual_card.setObjectName("spSubCard")
        ml = QVBoxLayout(manual_card)
        ml.setContentsMargins(9, 6, 9, 6)
        ml.setSpacing(2)
        mh = QHBoxLayout()
        mh.addWidget(pill("MANUAL = CHECK", "#e3f3e8", "#1e7a46",
                          "#c4e2cf", 8))
        mh.addWidget(label("Upload / Test Connection is equivalent to a "
                           "check", size=11, bold=True))
        mh.addStretch(1)
        ml.addLayout(mh)
        ml.addWidget(label(
            "Sync Now, Pack & Upload Now or Page 1 Test Connection feeds "
            "the same counter: success → Green, failures = 0, Last check = "
            "now, pending retry cancelled, next probe re-randomized. From "
            "Red: manual success → Green and automatic probes resume; fails "
            "again → Yellow → Red again.", size=9, color="#4f6a83",
            wrap=True))
        cards_row.addWidget(manual_card, 1)
        layout.addLayout(cards_row)
        layout.addWidget(label(
            "Gray at launch → First check timer → failure: Yellow + random "
            "retry (min–max minutes) → success or manual OK: Green (last "
            "check saved) → N consecutive failures: Red (update FedAuth / "
            "rtFa; automatic probes STOP). Red + manual success → Green "
            "and background schedule resumes. Disabled: no automatic "
            "probes; manual uploads / Test Connection still update state.",
            size=9, color="#6b7e91", wrap=True))
        return frame

    # ================================================== LOAD / SAVE STATE
    def _load_state_into_controls(self) -> None:
        section = self._section
        self.address_combo.blockSignals(True)
        self.address_combo.clear()
        for profile in self._profiles:
            self.address_combo.addItem(profile["site_url"])
        current_address = str(section.get("site_url") or "").strip()
        if not current_address and self._profiles:
            current_address = self._profiles[0]["site_url"]
        if current_address:
            if self.address_combo.findText(current_address) < 0:
                self.address_combo.addItem(current_address)
            self.address_combo.setCurrentText(current_address)
        elif self.virtual:
            self.address_combo.setEditText(VIRTUAL_SITE)
        else:
            self.address_combo.setEditText("")
        self.address_combo.blockSignals(False)

        self.remote_folder_edit.blockSignals(True)
        self.remote_folder_edit.setText(self._remote_folder_name)
        self.remote_folder_edit.blockSignals(False)
        self._validate_remote_folder(self.remote_folder_edit.text())

        profile = self._profile_for(self.address_combo.currentText())
        if profile:
            self._set_hash_fields(profile.get("fedauth") or "",
                                  profile.get("rtfa") or "")
        self._on_address_changed(self.address_combo.currentText())
        self._validate_hashes()
        self._update_login_card()
        self._update_address_destination()

        # Push scheme widgets
        scheme = self._push["scheme"]
        self._set_push_scheme(scheme, trigger=False)
        self.daily_time.set_time(self._push.get("daily_time", "17:00"))
        self.weekly_day.setCurrentText(self._push.get("weekly_day", "Friday"))
        self.weekly_time.set_time(self._push.get("weekly_time", "17:00"))

        # Session check widgets
        cfg = self._session_cfg
        self.chk_session_enabled.blockSignals(True)
        self.chk_session_enabled.setChecked(bool(cfg["enabled"]))
        self.chk_session_enabled.blockSignals(False)
        self.spin_random_min.setMaximum(1440)
        self.spin_random_max.setMinimum(1)
        self.spin_first_check.setValue(int(cfg["first_check_min"]))
        self.spin_random_min.setValue(int(cfg["random_min_min"]))
        self.spin_random_max.setValue(int(cfg["random_max_min"]))
        self.spin_red_after.setValue(int(cfg["red_after"]))
        self._update_session_widgets()

        self._update_enabled_pill()

    def _set_hash_fields(self, fedauth: str, rtfa: str) -> None:
        for edit, value in ((self.fed_edit, fedauth), (self.rtfa_edit, rtfa)):
            edit.blockSignals(True)
            edit.setText(str(value or ""))
            edit.blockSignals(False)

    def _profile_for(self, address: str) -> dict | None:
        key = str(address or "").strip().rstrip("/").lower()
        if not key:
            return None
        for profile in self._profiles:
            if str(profile.get("site_url") or "").strip().rstrip("/").lower() == key:
                return profile
        return None

    def _on_address_changed(self, text: str) -> None:
        address = str(text or "").strip()
        problem = ""
        if not address:
            problem = "Enter a SharePoint site link."
            self.address_status.setText(problem)
            self.address_status.setStyleSheet(
                "QLabel { color: #6b7e91; font-size: 11px; }")
        else:
            try:
                parse_sharepoint_link(address)
            except ValueError:
                problem = ("Link format incomplete — use an http(s) link "
                           "such as https://corp.sharepoint.com/sites/…")
                self.address_status.setText("⚠ " + problem)
                self.address_status.setStyleSheet(
                    "QLabel { color: #b54a44; font-size: 11px; "
                    "font-weight: 600; }")
            else:
                self.address_status.setText("✓ Link format OK")
                self.address_status.setStyleSheet(
                    "QLabel { color: #1e7a46; font-size: 11px; "
                    "font-weight: 600; }")
        self._address_valid = not problem
        self.address_combo.setProperty("invalid", bool(problem and address))
        self.address_combo.style().unpolish(self.address_combo)
        self.address_combo.style().polish(self.address_combo)
        profile = self._profile_for(address)
        if profile:
            # Selecting a saved address loads its paired hash values.
            fed = profile.get("fedauth") or ""
            rtfa = profile.get("rtfa") or ""
            if (clean_cookie_value(self.fed_edit.text()) != fed
                    or clean_cookie_value(self.rtfa_edit.text()) != rtfa):
                self._set_hash_fields(fed, rtfa)
        self._update_login_card()
        self._update_address_destination()
        self._validate_hashes()

    def _validate_remote_folder(self, text: str) -> None:
        value = str(text or "").strip()
        if not hasattr(self, "remote_folder_edit"):
            return
        if not value:
            problem = "Remote folder name is required (default = computer name)."
            valid = False
        elif _INVALID_FOLDER_RE.search(value) or value in (".", ".."):
            problem = "Use a single folder name (no / \\ : * ? \" < > |)."
            valid = False
        elif value.startswith(".") or value.endswith("."):
            problem = "Folder name cannot start or end with a dot."
            valid = False
        else:
            problem = ""
            valid = True
        self._remote_folder_valid = valid
        self.remote_folder_edit.setProperty("invalid", not valid)
        self.remote_folder_edit.style().unpolish(self.remote_folder_edit)
        self.remote_folder_edit.style().polish(self.remote_folder_edit)
        if hasattr(self, "remote_preview"):
            if valid:
                self.remote_preview.setText(
                    "Each report goes to " + value + "/<Core ID>/")
            else:
                self.remote_preview.setText("⚠ " + problem)
                self.remote_preview.setStyleSheet(
                    "QLabel { color: #b54a44; font-size: 10px; }")
                return
            self.remote_preview.setStyleSheet(
                "QLabel { color: #6b7e91; font-size: 10px; }")
        self._validate_hashes()
        self._update_address_destination()

    def _update_address_destination(self) -> None:
        if not hasattr(self, "remote_preview"):
            return
        address = str(self.address_combo.currentText() or "").strip()
        folder = str(self.remote_folder_edit.text() or "").strip()
        if not self._remote_folder_valid:
            return
        site_text = address.rstrip("/") or "<SharePoint site>"
        self.remote_preview.setText(
            "Each report goes to " + folder + "/<Core ID>/")
        self.remote_preview.setToolTip(
            "Uploads go to: " + site_text + "/" + folder + "/<Core ID>/")

    def _edit_hash(self, name: str, tag_text: str, expected: int,
                   edit: QLineEdit) -> None:
        dlg = HashEditDialog(
            self, name=name, tag_text=tag_text, expected=expected,
            value=edit.text(),
            validator=lambda raw: self._hash_problem(raw, expected, name),
            clean_fn=clean_cookie_value)
        if dlg.exec() == QDialog.DialogCode.Accepted:
            edit.setText(dlg.value())

    def _hash_problem(self, text: str, expected: int, name: str) -> str:
        raw = str(text or "").strip()
        if not raw:
            return f"Paste the {name} cookie value."
        value = clean_cookie_value(raw)
        if not value or not COOKIE_VALUE_RE.match(value):
            return (f"{name}: invalid characters — paste only the cookie "
                    "value (letters, digits, + / = _ - ~ . %).")
        if len(value) != expected:
            return (f"{name}: length {len(value):,} / {expected:,} — "
                    f"expected {expected:,} characters.")
        return ""

    def _apply_hash_row_style(self, edit: QLineEdit, icon: QLabel,
                              status: QLabel, count: QLabel,
                              raw: str, expected: int, name: str,
                              problem: str) -> None:
        value = clean_cookie_value(raw) if raw else ""
        count.setText(f"Length {len(value):,} / {expected:,}")
        edit.setProperty("invalid", bool(raw and problem))
        edit.setProperty("valid", bool(raw and not problem))
        edit.style().unpolish(edit)
        edit.style().polish(edit)
        if not raw:
            icon.setText("")
            icon.setStyleSheet("background: transparent;")
            status.setText("Not entered yet")
            status.setStyleSheet(
                "QLabel { color: #6b7e91; font-size: 10px; }")
        elif problem:
            icon.setText("!")
            icon.setStyleSheet(
                "QLabel { background-color: #b54a44; color: #ffffff; "
                "border-radius: 11px; font-size: 12px; font-weight: 700; }")
            status.setText("⚠ " + problem)
            status.setStyleSheet(
                "QLabel { color: #b54a44; font-size: 10px; "
                "font-weight: 600; }")
        else:
            icon.setText("✓")
            icon.setStyleSheet(
                "QLabel { background-color: #1e7a46; color: #ffffff; "
                "border-radius: 11px; font-size: 12px; font-weight: 700; }")
            status.setText("✓ Format OK · Length matched")
            status.setStyleSheet(
                "QLabel { color: #1e7a46; font-size: 10px; "
                "font-weight: 600; }")

    def _validate_hashes(self) -> None:
        if not hasattr(self, "fed_edit"):
            return
        fed_raw = self.fed_edit.text()
        rtfa_raw = self.rtfa_edit.text()
        fed_problem = self._hash_problem(fed_raw, FEDAUTH_LENGTH, "FedAuth")
        rtfa_problem = self._hash_problem(rtfa_raw, RTFA_LENGTH, "rtFa")
        self._apply_hash_row_style(
            self.fed_edit, self.fed_icon, self.fed_status, self.fed_count,
            fed_raw, FEDAUTH_LENGTH, "FedAuth", fed_problem)
        self._apply_hash_row_style(
            self.rtfa_edit, self.rtfa_icon, self.rtfa_status,
            self.rtfa_count, rtfa_raw, RTFA_LENGTH, "rtFa", rtfa_problem)
        address_ok = bool(getattr(self, "_address_valid", False))
        hashes_ok = bool(fed_raw.strip() and rtfa_raw.strip()
                         and not fed_problem and not rtfa_problem)
        self._hashes_valid = hashes_ok
        can_use = address_ok and hashes_ok
        self.btn_import.setEnabled(can_use)
        self.btn_save_connection.setEnabled(can_use)
        if can_use:
            self.hash_ready_label.setText(
                "✓ Address and both values validated — ready to import or save.")
            self.hash_ready_label.setStyleSheet(
                "QLabel { color: #1e7a46; font-size: 11px; font-weight: 600; }")
        else:
            problems = []
            if not address_ok:
                problems.append("address")
            if fed_problem:
                problems.append("FedAuth")
            if rtfa_problem:
                problems.append("rtFa")
            self.hash_ready_label.setText(
                "Needs: " + ", ".join(problems) if problems else
                "Address and both values validated — ready to import or save.")
            self.hash_ready_label.setStyleSheet(
                "QLabel { color: #8a5a12; font-size: 11px; }")

    def _update_login_card(self) -> None:
        if not hasattr(self, "login_name_label"):
            return
        session = self._session
        if self.virtual and (session is None or not session.cookies):
            self.avatar_label.setText("VR")
            self.login_name_label.setText("Virtual mode")
            self.login_pill.setText("VIRTUAL MODE")
            self.login_pill.setStyleSheet(
                "QLabel { background-color: #e8f1fa; color: #1a5d8f; "
                "border: 1px solid #c3d4e2; border-radius: 9px; "
                "padding: 2px 8px; font-size: 8px; font-weight: 700; }")
            self.login_detail_label.setText(
                "No sign-in needed — virtual transport (FakeSharePoint).")
            return
        if session is not None and session.cookies:
            name = str(session.user or "Signed-in session")
            initials = "".join(part[0] for part in name.split()[:2]).upper()
            self.avatar_label.setText(initials[:2] or "SS")
            self.login_name_label.setText(name)
            self.login_pill.setText("SESSION READY")
            self.login_pill.setStyleSheet(
                "QLabel { background-color: #e3f3e8; color: #1e7a46; "
                "border: 1px solid #c4e2cf; border-radius: 9px; "
                "padding: 2px 8px; font-size: 8px; font-weight: 700; }")
            self.login_detail_label.setText(
                "FedAuth + rtFa imported · stored locally · no password stored")
            return
        self.avatar_label.setText("—")
        self.login_name_label.setText("Not signed in")
        self.login_pill.setText("NOT SIGNED IN")
        self.login_pill.setStyleSheet(
            "QLabel { background-color: #edf2f6; color: #5f7388; "
            "border: 1px solid #d3e4f2; border-radius: 9px; "
            "padding: 2px 8px; font-size: 8px; font-weight: 700; }")
        self.login_detail_label.setText(
            "Import FedAuth + rtFa (or Connect & Sign in) to create a session.")

    # ======================================================== ADDRESS UI
    def _open_in_system_browser(self) -> None:
        link = str(self.address_combo.currentText() or "").strip()
        try:
            parse_sharepoint_link(link)
        except ValueError:
            QMessageBox.warning(
                self, "Open in System Browser",
                "Enter a valid SharePoint site link first.")
            return
        if not QDesktopServices.openUrl(QUrl(link)):
            QMessageBox.warning(
                self, "Open in System Browser",
                f"Could not open the system browser.\n\nOpen manually:\n{link}")
            return
        self.hash_ready_label.setText(
            "Browser opened — sign in there, copy FedAuth and rtFa from "
            "F12 → Application → Cookies, paste them below.")
        self.hash_ready_label.setStyleSheet(
            "QLabel { color: #1a5d8f; font-size: 11px; }")

    def _remove_profile(self, address: str) -> None:
        profile = self._profile_for(address)
        if profile is None:
            return
        answer = QMessageBox.question(
            self, "Remove saved link",
            "Remove this saved SharePoint link and its paired FedAuth / "
            f"rtFa hashes?\n\n{profile['site_url']}",
            QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No,
            QMessageBox.StandardButton.No)
        if answer != QMessageBox.StandardButton.Yes:
            return
        self._profiles = [p for p in self._profiles
                          if p is not profile]
        current = str(self.address_combo.currentText() or "").strip()
        self.address_combo.blockSignals(True)
        index = self.address_combo.findText(profile["site_url"])
        if index >= 0:
            self.address_combo.removeItem(index)
        if current.rstrip("/").lower() == profile["site_url"].rstrip("/").lower():
            self.address_combo.setEditText("")
            self._set_hash_fields("", "")
        self.address_combo.blockSignals(False)
        saved = self.save_to_station_config(from_connection=False,
                                            silent=True)
        self._on_address_changed(self.address_combo.currentText())
        if saved is not None:
            self.hash_ready_label.setText(
                "Saved link removed from station config.")
            self.hash_ready_label.setStyleSheet(
                "QLabel { color: #8a5a12; font-size: 11px; }")

    def connect_and_sign_in(self) -> None:
        if self.virtual:
            return
        link = str(self.address_combo.currentText() or "").strip()
        try:
            parsed = parse_sharepoint_link(link)
        except ValueError:
            QMessageBox.warning(
                self, "Connect & Sign in",
                "Enter a valid SharePoint site link first.")
            return
        dlg = SharePointSignInDialog(
            self, site_url=link,
            profile_dir=self._state_root / "webprofile")
        if dlg.exec() != QDialog.DialogCode.Accepted or not dlg.signed_in:
            return
        values = {"FedAuth": "", "rtFa": ""}
        for cookie in dlg.session_cookies:
            name = str(cookie.get("name") or "")
            if name in values:
                values[name] = str(cookie.get("value") or "")
        if not values["FedAuth"] or not values["rtFa"]:
            QMessageBox.warning(
                self, "Connect & Sign in",
                "Sign-in completed but FedAuth / rtFa were not captured. "
                "Use Hash Import below instead.")
            return
        self._set_hash_fields(values["FedAuth"], values["rtFa"])
        self._validate_hashes()
        if getattr(self, "_hashes_valid", False):
            self.import_hash_session()
        else:
            self.hash_ready_label.setText(
                "Captured cookie lengths do not match the expected 1,603 / "
                "632 characters — verify the values in Hash Import.")
            self.hash_ready_label.setStyleSheet(
                "QLabel { color: #8a5a12; font-size: 11px; }")

    def import_hash_session(self) -> bool:
        address = str(self.address_combo.currentText() or "").strip()
        fed_raw = self.fed_edit.text()
        rtfa_raw = self.rtfa_edit.text()
        fed_problem = self._hash_problem(fed_raw, FEDAUTH_LENGTH, "FedAuth")
        rtfa_problem = self._hash_problem(rtfa_raw, RTFA_LENGTH, "rtFa")
        address_problem = ""
        try:
            parsed = parse_sharepoint_link(address)
        except ValueError:
            parsed = None
            address_problem = ("SharePoint address is empty or not a valid "
                               "http(s) link.")
        problems = [p for p in (address_problem, fed_problem, rtfa_problem)
                    if p]
        if problems:
            QMessageBox.warning(
                self, "Import Hash Values",
                "Cannot import yet:\n\n" + "\n".join(f"• {item}" for item in problems))
            return False
        fed = clean_cookie_value(fed_raw)
        rtfa = clean_cookie_value(rtfa_raw)
        from mtkgui.engine.sharepoint_site import host_of
        host = host_of(parsed.site)
        cookies = [
            {"name": "FedAuth", "value": fed, "domain": host,
             "path": "/", "secure": True},
            {"name": "rtFa", "value": rtfa, "domain": host,
             "path": "/", "secure": True},
        ]
        profile = self._profile_for(address) or {}
        user = str(profile.get("user") or "").strip() or "Seapol Shen"
        session = SharePointSession(
            site=parsed.site, folder_path=parsed.folder_path,
            user=user, link=address,
            signed_in_at=datetime.now().isoformat(timespec="seconds"),
            cookies=cookies)
        session.save(self._state_root / SESSION_NAME)
        self._session = session
        self._update_login_card()
        self.hash_ready_label.setText(
            "✓ Imported — session stored locally. Save to station config "
            "to keep the address + hash pair for another machine.")
        self.hash_ready_label.setStyleSheet(
            "QLabel { color: #1e7a46; font-size: 11px; font-weight: 600; }")
        self.action_logged.emit(
            "SharePoint: imported FedAuth / rtFa session")
        return True

    # ====================================================== TEST CONNECTION
    def _probe_snapshot(self) -> dict:
        return {
            "address": str(self.address_combo.currentText() or "").strip(),
            "remote_folder": str(self.remote_folder_edit.text() or "").strip(),
            "fedauth": clean_cookie_value(self.fed_edit.text()),
            "rtfa": clean_cookie_value(self.rtfa_edit.text()),
            "token": str(self._section.get("token") or ""),
            "virtual": self.virtual,
        }

    def _probe(self, snapshot: dict) -> tuple[bool, str]:
        address = snapshot.get("address") or ""
        try:
            parsed = parse_sharepoint_link(address)
        except ValueError:
            return False, "Enter a valid SharePoint site link first."
        if snapshot.get("virtual"):
            return True, ("Virtual SharePoint reachable · destination "
                          "folder writable")
        remote_folder = str(snapshot.get("remote_folder") or "").strip()
        if not remote_folder or _INVALID_FOLDER_RE.search(remote_folder):
            return False, "Remote folder name is invalid."
        session = self._session
        fed = snapshot.get("fedauth") or ""
        rtfa = snapshot.get("rtfa") or ""
        from mtkgui.engine.sharepoint_site import host_of
        if fed and rtfa:
            host = host_of(parsed.site)
            session = SharePointSession(
                site=parsed.site, folder_path=parsed.folder_path,
                user="session", link=address,
                signed_in_at=datetime.now().isoformat(timespec="seconds"),
                cookies=[
                    {"name": "FedAuth", "value": fed, "domain": host,
                     "path": "/", "secure": True},
                    {"name": "rtFa", "value": rtfa, "domain": host,
                     "path": "/", "secure": True},
                ])
        if session is not None and session.cookies:
            transport = SharePointRestTransport(
                session.site or parsed.site, session.jar(),
                folder_path=parsed.folder_path, timeout=8.0)
        elif snapshot.get("token"):
            transport = HttpSharePoint(
                parsed.site, token=snapshot["token"], timeout=8.0)
        else:
            return False, ("Not signed in — import FedAuth / rtFa or "
                           "connect first.")
        probe_dir = self._state_root / "probe_outbox"
        probe_dir.mkdir(parents=True, exist_ok=True)
        uploader = SharePointUploader(
            probe_dir, state_dir=probe_dir, transport=transport)
        cfg = UploadConfig(
            enabled=True, site_url=parsed.site, token="",
            retry_count=0, whitelist=[], dest_segments=[remote_folder])
        uploader.apply_config(cfg)
        problems = uploader.precheck()
        if problems:
            return False, problems[0]
        return True, ("Test Connection passed · Site reachable · destination "
                      f"folder writable ({remote_folder})")

    def test_connection(self) -> tuple[bool, str]:
        """Synchronous probe (tests/embedders); the button uses a thread."""
        result = self._probe(self._probe_snapshot())
        self._apply_probe_result(result)
        return result

    def _start_test_connection(self, auto: bool = False) -> None:
        if self._probe_thread is not None:
            return
        snapshot = self._probe_snapshot()
        if not auto:
            self.btn_test.setEnabled(False)
            self.btn_test.setText("Test Connection")
            self.test_progress.show()
            self.test_status.setText("Testing connection…")
            self.test_status.setStyleSheet(
                "QLabel { color: #1a5d8f; font-size: 11px; }")
        worker = _TaskThread(lambda: self._probe(snapshot))
        worker.done.connect(lambda result, a=auto: self._on_probe_done(result, a))
        worker.finished.connect(lambda w=worker: self._threads.discard(w))
        self._threads.add(worker)
        self._probe_thread = worker
        worker.start()

    def _on_probe_done(self, result, auto: bool = False) -> None:
        self._probe_thread = None
        if isinstance(result, dict) and "__error__" in result:
            result = (False, str(result["__error__"]))
        self._apply_probe_result(result, auto=auto)

    def _apply_probe_result(self, result, auto: bool = False) -> None:
        ok, message = result if isinstance(result, tuple) else (False, str(result))
        self.test_progress.hide()
        self.btn_test.setEnabled(True)
        self._last_test_ok = bool(ok)
        if ok:
            self.test_status.setText("✓ " + message)
            self.test_status.setStyleSheet(
                "QLabel { color: #1e7a46; font-size: 11px; "
                "font-weight: 600; }")
        else:
            self.test_status.setText("⚠ " + message)
            self.test_status.setStyleSheet(
                "QLabel { color: #b54a44; font-size: 11px; "
                "font-weight: 600; }")
        self._record_manual_session(
            bool(ok), "" if ok else message, manual=not auto,
            source=("Session check" if auto else "Test Connection"))
        self._refresh_header()

    def _record_manual_session(self, ok: bool, error: str = "", *,
                               manual: bool = True,
                               source: str = "Test Connection") -> None:
        """Upload / Test Connection result updates the session state file."""
        cfg = session_check_config(self._collect_section())
        state = session_check.load_state(self._state_root)
        prev_state = str(state.get("state") or session_check.STATE_GREY)
        machine = session_check.SessionCheckMachine(
            cfg, state, now=time.time)
        if prev_state == session_check.STATE_GREY:
            machine.arm()
        snap = (machine.record_success(manual=manual) if ok
                else machine.record_failure(error=error))
        session_check.save_state(snap, self._state_root)
        if not ok:
            new_state = str(snap.get("state") or session_check.STATE_YELLOW)
            drop = (new_state == session_check.STATE_RED
                    and prev_state != session_check.STATE_RED)
            upload_history.record_incident(
                incident_type=("session_drop" if drop
                               else "network_failure"),
                event=(f"{source}: session lost after "
                       f"{int(snap.get('failures') or 0)} failures"
                       if drop else
                       f"{source}: {error or 'connection failed'}"),
                outcome=("Red — manual check required" if drop else
                         "Yellow — retry scheduled"),
                outcome_kind="fail" if drop else "warn",
                path=self._history_file)
        default_state_root = (app_paths.work_dir()
                              / "sharepoint_state").resolve()
        if self._state_root.resolve() == default_state_root:
            sharepoint_store.save_state(light="ok" if ok else "fail",
                                        last_result="OK" if ok else "FAILED")

    # ===================================================== PROJECT CARDS
    def _refresh_folder_push(self) -> None:
        self._refresh_project_grid()
        self._update_enabled_pill()
        self._render_zip_cards()
        self._refresh_last_runs()
        self._update_action_labels_from_last()
        self._update_session_widgets()

    def _refresh_project_grid(self) -> None:
        if not hasattr(self, "project_grid"):
            return
        self._clear_layout(self.project_grid)
        self.project_cards = []
        if not self._projects:
            empty = label(
                "No projects yet — click Add… to select one or more DUT "
                "report folders under work\\DUT_Reports.",
                object_name="hintText", wrap=True)
            self.project_grid.addWidget(empty, 0, 0, 1, 6)
        for index, project in enumerate(self._projects):
            card = ProjectCard(project)
            card.changed.connect(self._update_enabled_pill)
            card.configure.connect(self._configure_project)
            self.project_cards.append(card)
            self.project_grid.addWidget(card, index // 6, index % 6)
        for column in range(6):
            self.project_grid.setColumnStretch(column, 1)
        rows = max(1, (len(self._projects) + 5) // 6)
        # Explicit content minimum height so QScrollArea scrolls instead of
        # compressing/overlapping rows once more than three rows are present.
        self.project_grid_host.setMinimumHeight(
            12 + rows * 94 + max(0, rows - 1) * 7)
        self.project_scroll.setFixedHeight(min(312, 12 + rows * 101))

    def _update_enabled_pill(self) -> None:
        if not hasattr(self, "enabled_pill"):
            return
        cards = getattr(self, "project_cards", [])
        enabled = len([card for card in cards if card.is_checked()])
        total = len(cards)
        self.enabled_pill.setText(f"{enabled} OF {total} ENABLED")
        self.enabled_pill.setStyleSheet(
            "QLabel { background-color: #e2ecf4; color: #1a5d8f; "
            "border: 1px solid #c3d4e2; border-radius: 9px; "
            "padding: 2px 8px; font-size: 9px; font-weight: 700; }")
        self._render_zip_cards()

    def _select_all(self, checked: bool) -> None:
        for card in getattr(self, "project_cards", []):
            card.set_checked(checked)
        self._update_enabled_pill()

    def _default_dut_reports_root(self) -> Path:
        return app_paths.work_dir() / "DUT_Reports"

    def _open_add_projects(self) -> None:
        self.add_projects_dialog()

    def add_projects_dialog(self, root=None) -> int:
        """Open the multi-select folder dialog; returns accepted count."""
        existing = {str(card.project.get("core_id") or "")
                    for card in getattr(self, "project_cards", [])}
        root_path = (Path(root) if root is not None
                     else self._default_dut_reports_root())
        dlg = AddProjectsDialog(root_path, existing, parent=self)
        if dlg.exec() != QDialog.DialogCode.Accepted:
            return 0
        chosen = dlg.selected_projects()
        if not chosen:
            return 0
        self._projects.extend(chosen)
        self._refresh_project_grid()
        self._update_enabled_pill()
        self.project_saved_note = (
            f"Added {len(chosen)} project card"
            f"{'s' if len(chosen) != 1 else ''} — Save to station config "
            "to keep them.")
        return len(chosen)

    def _remove_checked_projects(self) -> None:
        checked = [card.current() for card in self.project_cards
                   if card.is_checked()]
        if not checked:
            QMessageBox.information(
                self, "Remove project cards",
                "Check one or more project cards (the checkbox at the top "
                "left of each card) first.")
            return
        dlg = RemoveProjectsDialog(checked, parent=self)
        if dlg.exec() != QDialog.DialogCode.Accepted:
            return
        remove_cores = {str(p.get("core_id") or "")
                        for p in dlg.projects()}
        self._projects = [p for p in self._projects
                          if str(p.get("core_id") or "") not in remove_cores]
        self._refresh_project_grid()
        self._update_enabled_pill()
        self.folder_saved_label.setText(
            f"Removed {len(remove_cores)} card(s) — Save to station config "
            "to persist.")

    def _configure_project(self, card: ProjectCard) -> None:
        core = str(card.project.get("core_id") or "")
        dlg = ProjectConfigDialog(card.current(), parent=self)
        if dlg.exec() != QDialog.DialogCode.Accepted:
            return
        updated = dlg.result_project()
        for index, project in enumerate(self._projects):
            if str(project.get("core_id") or "") == core:
                self._projects[index] = updated
                break
        self._refresh_project_grid()
        self._update_enabled_pill()

    def _current_projects(self) -> list[dict]:
        if not hasattr(self, "project_cards"):
            return list(self._projects)
        return [card.current() for card in self.project_cards]

    # ===================================================== PUSH SCHEME UI
    def _set_push_scheme(self, scheme: str, trigger: bool = True) -> None:
        if scheme not in self.scheme_buttons:
            scheme = "daily"
        for key, button in self.scheme_buttons.items():
            button.blockSignals(True)
            button.setChecked(key == scheme)
            button.setText(("● " if key == scheme else "○ ")
                           + {"sync": "Real-time sync",
                              "daily": "Daily push",
                              "weekly": "Weekly push"}[key])
            button.blockSignals(False)
        for key, panel in self.scheme_panels.items():
            if key == scheme:
                panel.setStyleSheet(
                    "QFrame#spSubCard { background-color: #f4f8fc; "
                    "border: 1px solid #8bb8da; border-radius: 6px; }")
            else:
                panel.setStyleSheet(
                    "QFrame#spSubCard { background-color: #ffffff; "
                    "border: 1px solid #d3e4f2; border-radius: 6px; }")
        self._selected_scheme = scheme
        if trigger:
            self._update_action_labels_from_last()

    def _scheme_values(self) -> dict:
        scheme = getattr(self, "_selected_scheme", "daily")
        push = dict(self._push)
        push["scheme"] = scheme
        push["daily_time"] = self.daily_time.time_value() or "17:00"
        push["weekly_day"] = self.weekly_day.currentText() or "Friday"
        push["weekly_time"] = self.weekly_time.time_value() or "17:00"
        push["last_pack_ts"] = float(push.get("last_pack_ts") or 0.0)
        return push

    def _render_zip_cards(self, projects: list[dict] | None = None,
                          result: dict | None = None,
                          running: bool = False) -> None:
        if not hasattr(self, "zip_cards_grid"):
            return
        if self._action_running and projects is None and result is None:
            return
        self._clear_layout(self.zip_cards_grid)
        source = projects if projects is not None else self._current_projects()
        enabled = [p for p in source if p.get("enabled")]
        if result is not None:
            rows = list(result.get("projects") or [])
        elif running:
            rows = enabled
        else:
            rows = []
        show_cards = bool(rows)
        if hasattr(self, "zip_head_host"):
            self.zip_head_host.setVisible(show_cards)
        self.zip_cards_host.setVisible(show_cards)
        if not show_cards:
            self.zip_cards_host.updateGeometry()
            return
        for index, project in enumerate(rows):
            item = result if result is not None else None
            per_result = project if result is not None else None
            if per_result is not None:
                project_for_card = per_result
            else:
                project_for_card = project
            card = DeltaZipCard(
                index + 1, len(rows), project_for_card,
                result=per_result, running=running)
            self.zip_cards_grid.addWidget(card, index // 3, index % 3)
        for column in range(3):
            self.zip_cards_grid.setColumnStretch(column, 1)
        self.zip_cards_host.updateGeometry()

    def _update_action_labels_from_last(self) -> None:
        if not hasattr(self, "action_headline"):
            return
        if self._action_running:
            return
        result = self._last_result
        if result:
            self._apply_action_result_text(result)
            return
        enabled = len([p for p in self._current_projects()
                       if p.get("enabled")])
        scheme = getattr(self, "_selected_scheme", "daily")
        label_text = {"sync": "Real-time sync", "daily": "Daily push",
                      "weekly": "Weekly push"}.get(scheme, "Daily push")
        self.action_headline.setText(
            f"Pack & Upload Now — ready · {enabled} enabled project"
            f"{'s' if enabled != 1 else ''} · scheme: {label_text}")
        self.action_detail.setText(
            "Pack: — · Upload: — · 0 retries — one Delta ZIP per Core ID, "
            "never mixed between projects.")
        self.action_progress.setText(
            "Packed: 0 / 0 · Uploaded: 0 / 0 · Uploading: — · Queued: —")

    def _apply_action_result_text(self, result: dict) -> None:
        action = result.get("action")
        ok = bool(result.get("ok"))
        projects = list(result.get("projects") or [])
        if action == "pack":
            zips = int(result.get("zip_count") or 0)
            uploaded = len([p for p in projects
                            if str(p.get("status")) == "UPLOADED"])
            failed = len([p for p in projects
                          if str(p.get("status")) == "FAILED"])
            up_to_date = len([p for p in projects
                              if str(p.get("status")) == "UP_TO_DATE"])
            headline = (
                f"Pack & Upload Now — {zips} delta ZIP"
                f"{'s' if zips != 1 else ''} packed, {uploaded} uploaded"
                if ok else
                f"Pack & Upload Now — {uploaded} uploaded, {failed} failed")
            self.action_headline.setText(headline)
            pack_s = float(result.get("pack_seconds") or 0.0)
            upload_s = float(result.get("upload_seconds") or 0.0)
            byte_count = int(result.get("bytes") or 0)
            source_bytes = int(result.get("source_bytes") or 0)
            saving = ((source_bytes - byte_count) / source_bytes * 100.0
                      if source_bytes else 0.0)
            speed = (byte_count / upload_s / (1024 * 1024)
                     if upload_s > 0 else 0.0)
            reports = int(result.get("reports") or 0)
            parts = [
                f"Pack: {zips} ZIP{'s' if zips != 1 else ''} in {pack_s:.1f} s",
                f"{upload_history.format_bytes(source_bytes)} → "
                f"{upload_history.format_bytes(byte_count)} "
                f"({saving:.1f}%)",
                f"Upload: {upload_history.format_bytes(byte_count)} in "
                f"{upload_s:.1f} s",
                f"{speed:.2f} MB/s ({speed * 8:.1f} Mbit/s)",
            ]
            if reports:
                parts.append(f"{upload_s / reports:.1f} s / report")
            parts.append(f"{int(result.get('retries') or 0)} retr"
                         f"{'y' if int(result.get('retries') or 0) == 1 else 'ies'}")
            self.action_detail.setText(" · ".join(parts))
            details = [f"Packed: {zips} / {zips}",
                       f"Uploaded: {uploaded} / {zips}",
                       f"Up to date: {up_to_date}"]
            if failed:
                details.append(f"Failed: {failed}")
            if result.get("errors"):
                details.append("Error: " + str(result["errors"][0]))
            self.action_progress.setText(" · ".join(details))
        else:
            uploaded = int(result.get("files") or 0)
            speed = (int(result.get("bytes") or 0)
                     / max(1e-6, float(result.get("upload_seconds") or 0))
                     / (1024 * 1024)) if result.get("upload_seconds") else 0.0
            self.action_headline.setText(
                f"Sync Now — {uploaded} file{'s' if uploaded != 1 else ''} "
                "uploaded" if ok else "Sync Now — finished with errors")
            self.action_detail.setText(
                f"{upload_history.format_bytes(result.get('bytes'))} · "
                f"{float(result.get('upload_seconds') or 0):.1f} s · "
                f"{speed:.2f} MB/s ({speed * 8:.1f} Mbit/s) · "
                f"{int(result.get('reports') or 0)} reports")
            self.action_progress.setText(
                f"Projects: {len(projects)} · "
                f"{int(result.get('retries') or 0)} retries · "
                + ("Error: " + str(result["errors"][0])
                   if result.get("errors") else "All enabled folders done"))
        if self._header_mode == "folder_push":
            self._refresh_header()

    def _refresh_last_runs(self) -> None:
        if not hasattr(self, "last_sync_label"):
            return
        records = upload_history.load_records(self._history_file)
        for kind, text_label, pill_label in (
                ("sync", self.last_sync_label, self.last_sync_pill),
                ("pack", self.last_pack_label, self.last_pack_pill)):
            summary = upload_history.latest_run_summary(records, kind)
            if summary.get("present"):
                text_label.setText(summary.get("text") or "")
                ok = bool(summary.get("ok"))
                pill_label.setText("SUCCESS" if ok else "FAILED")
                pill_label.setStyleSheet(
                    "QLabel { background-color: "
                    + ("#e3f3e8" if ok else "#fbe6e4") + "; color: "
                    + ("#1e7a46" if ok else "#b54a44") + "; border: 1px "
                    "solid " + ("#c4e2cf" if ok else "#e7c0bc") + "; "
                    "border-radius: 9px; padding: 2px 8px; font-size: 8px; "
                    "font-weight: 700; }")
            else:
                text_label.setText(summary.get("text")
                                   or "No run recorded yet")
                pill_label.setText("—")
                pill_label.setStyleSheet(
                    "QLabel { background-color: #edf2f6; color: #5f7388; "
                    "border: 1px solid #d3e4f2; border-radius: 9px; "
                    "padding: 2px 8px; font-size: 8px; font-weight: 700; }")

    def _update_session_widgets(self) -> None:
        if not hasattr(self, "spin_first_check"):
            return
        enabled = self.chk_session_enabled.isChecked()
        for spin in (self.spin_first_check, self.spin_random_min,
                     self.spin_random_max, self.spin_red_after):
            spin.setEnabled(enabled)
        low = int(self.spin_random_min.value())
        high = int(self.spin_random_max.value())
        self.spin_random_min.setMaximum(max(1, high))
        self.spin_random_max.setMinimum(max(1, low))

    # ======================================================== ACTIONS
    def _transport_for(self, core_id: str):
        if self._transport_factory is not None:
            return self._transport_factory(core_id)
        if self.virtual:
            return self._virtual_transport
        return None  # manager builds its own HTTP/REST transport

    def _manager(self, section: dict) -> StationUploadManager:
        return StationUploadManager(
            section, state_dir=self._state_root,
            transport_factory=self._transport_for,
            history_file=self._history_file)

    def _start_action(self, action: str, auto: bool = False) -> bool:
        if self._action_running:
            return False
        section = self._collect_section()
        projects = [p for p in self._current_projects() if p.get("enabled")]
        if not projects:
            if not auto:
                QMessageBox.information(
                    self, "No enabled projects",
                    "Add project folders and tick at least one project card "
                    "before uploading.")
            return False
        if not str(section.get("site_url") or "").strip():
            if not auto:
                QMessageBox.warning(
                    self, "SharePoint address missing",
                    "Configure the SharePoint address on Page 1 first.")
            return False
        if action == "pack":
            if not self.daily_time.is_valid() or not self.weekly_time.is_valid():
                if not auto:
                    QMessageBox.warning(
                        self, "Invalid push time",
                        "Use HH:MM (00:00–23:59) for the Daily / Weekly push time.")
                return False
        self._action_running = True
        self.btn_sync_now.setEnabled(False)
        self.btn_pack_now.setEnabled(False)
        # button keeps its name; only disabled while running
        self.btn_pack_now.setText("Pack && Upload Now")
        self.btn_sync_now.setText("Sync Now")
        if action == "pack":
            self.action_headline.setText(
                f"Pack & Upload Now — packing {len(projects)} delta ZIP"
                f"{'s' if len(projects) != 1 else ''}…")
            self.action_detail.setText(
                "Packing one Delta ZIP per Core ID, then uploading each to "
                "its own project folder.")
            self.action_progress.setText(
                f"Packed: 0 / {len(projects)} · Uploaded: 0 / "
                f"{len(projects)} · Uploading: — · Queued: "
                + ", ".join(str(p.get("core_id") or "") for p in projects))
            self._render_zip_cards(projects=projects, running=True)
        else:
            self.action_headline.setText(
                f"Sync Now — uploading {len(projects)} enabled project"
                f"{'s' if len(projects) != 1 else ''}…")
            self.action_detail.setText(
                "Uploading new / changed files per enabled folder.")
            self.action_progress.setText(
                "Queued: " + ", ".join(str(p.get("core_id") or "")
                                      for p in projects))
        manager = self._manager(section)

        def job():
            if action == "pack":
                return manager.pack_and_upload_now(projects)
            return manager.sync_now(projects)

        worker = _TaskThread(job)
        worker.done.connect(self._on_action_done)
        worker.finished.connect(lambda w=worker: self._threads.discard(w))
        self._threads.add(worker)
        self._action_thread = worker
        worker.start()
        return True

    def _on_action_done(self, result) -> None:
        self._action_running = False
        self._action_thread = None
        self.btn_sync_now.setEnabled(True)
        self.btn_pack_now.setEnabled(True)
        self.btn_sync_now.setText("Sync Now")
        self.btn_pack_now.setText("Pack && Upload Now")
        if isinstance(result, dict) and "__error__" in result:
            result = {"action": "sync", "ok": False, "projects": [],
                      "files": 0, "bytes": 0, "reports": 0,
                      "attempted_reports": 0, "upload_seconds": 0.0,
                      "retries": 0, "errors": [str(result["__error__"])],
                      "zip_count": 0, "pack_seconds": 0.0,
                      "source_bytes": 0}
        self._last_result = result
        if result.get("action") == "pack":
            self._last_pack_result = result
            self._render_zip_cards(result=result)
        self._apply_action_result_text(result)
        action_label = ("Pack & Upload Now"
                        if result.get("action") == "pack" else "Sync Now")
        self._record_manual_session(
            bool(result.get("ok")),
            str((result.get("errors") or [""])[0])
            if not result.get("ok") else "",
            source=action_label)
        if result.get("action") == "pack" and result.get("ok"):
            self._push["last_pack_ts"] = time.time()
            self._persist_runtime_config()
        elif not result.get("ok"):
            self._auto_retry_at = time.time() + 300.0
        self._refresh_dashboard()
        self._refresh_last_runs()
        self._refresh_header()
        self.action_logged.emit(
            f"SharePoint: {result.get('action')} "
            + ("ok" if result.get("ok") else "failed"))

    # ================================================ COLLECT / SAVE
    def _collect_section(self) -> dict:
        section = dict(self._section)
        address = str(self.address_combo.currentText() or "").strip()
        if address:
            try:
                parse_sharepoint_link(address)
            except ValueError:
                pass
            else:
                section["site_url"] = address
        folder_name = str(self.remote_folder_edit.text() or "").strip()
        if folder_name:
            section["remote_folder_name"] = folder_name
        else:
            section["remote_folder_name"] = default_station_folder()
        # profiles: preserve saved pairs; add/update the current valid pair
        profiles = [dict(item) for item in self._profiles]
        fed = clean_cookie_value(self.fed_edit.text())
        rtfa = clean_cookie_value(self.rtfa_edit.text())
        if (address and getattr(self, "_address_valid", False)
                and getattr(self, "_hashes_valid", False)):
            key = address.rstrip("/").lower()
            existing = next(
                (p for p in profiles
                 if str(p.get("site_url") or "").rstrip("/").lower() == key),
                None)
            if existing is None:
                profiles.append({
                    "site_url": address, "address": address,
                    "fedauth": fed, "rtfa": rtfa,
                    "user": str((self._session.user if self._session else "")
                                or "Seapol Shen"),
                    "link": address,
                })
            else:
                existing["fedauth"] = fed
                existing["rtfa"] = rtfa
                existing["address"] = address
                existing["link"] = existing.get("link") or address
        section["profiles"] = profiles
        if profiles:
            first = profiles[0]
            section["fedauth"] = first.get("fedauth") or ""
            section["rtfa"] = first.get("rtfa") or ""
        else:
            section.pop("fedauth", None)
            section.pop("rtfa", None)
        if address:
            section["site_url"] = address
        section["projects"] = self._current_projects()
        push = self._scheme_values()
        section["push_scheme"] = push
        section["last_pack_ts"] = float(push.get("last_pack_ts") or 0.0)
        # legacy mirrors keep old helpers/scheduler uploader readable
        section["upload_mode"] = ("sync" if push["scheme"] == "sync"
                                  else "packaged")
        section["pack_period"] = ("weekly" if push["scheme"] == "weekly"
                                   else "daily")
        section["session_check"] = {
            "enabled": bool(self.chk_session_enabled.isChecked()),
            "first_check_min": int(self.spin_first_check.value()),
            "random_min_min": int(self.spin_random_min.value()),
            "random_max_min": int(self.spin_random_max.value()),
            "red_after": int(self.spin_red_after.value()),
        }
        section["enabled"] = True
        return section

    def save_to_station_config(self, *, from_connection: bool = False,
                               silent: bool = False):
        """Write the whole sharepoint section into the station config."""
        if from_connection:
            problems = []
            if not getattr(self, "_address_valid", False):
                problems.append("SharePoint address is invalid.")
            if not getattr(self, "_hashes_valid", False):
                problems.append("FedAuth and rtFa must both be valid.")
            if not getattr(self, "_remote_folder_valid", True):
                problems.append("Remote folder name is invalid.")
            if problems:
                if not silent:
                    QMessageBox.warning(
                        self, "Save to station config",
                        "Cannot save yet:\n\n"
                        + "\n".join(f"• {p}" for p in problems))
                return None
        else:
            if not getattr(self, "_remote_folder_valid", True):
                if not silent:
                    QMessageBox.warning(
                        self, "Save to station config",
                        "Remote folder name is invalid — fix it on Page 1.")
                return None
        # confirm overwriting an existing pair with different hashes
        section = self._collect_section()
        address = str(self.address_combo.currentText() or "").strip()
        if (address and getattr(self, "_address_valid", False)
                and getattr(self, "_hashes_valid", False)):
            old = self._profile_for(address)
            fed = clean_cookie_value(self.fed_edit.text())
            rtfa = clean_cookie_value(self.rtfa_edit.text())
            # A row synthesized from site_url alone has no stored pair yet;
            # only ask before replacing a real saved FedAuth / rtFa pair.
            has_saved_pair = bool(
                old and (old.get("fedauth") or old.get("rtfa")))
            if has_saved_pair and (old.get("fedauth") != fed
                                   or old.get("rtfa") != rtfa):
                answer = QMessageBox.question(
                    self, "Replace saved hash pair?",
                    "A saved hash pair already exists for this address:\n\n"
                    f"{address}\n\nReplace it with the new FedAuth / rtFa "
                    "values in the station config?",
                    QMessageBox.StandardButton.Yes
                    | QMessageBox.StandardButton.No,
                    QMessageBox.StandardButton.No)
                if answer != QMessageBox.StandardButton.Yes:
                    if not silent:
                        self.connection_saved_label.setText(
                            "Save cancelled — existing hash pair kept.")
                    return None
        try:
            path = sharepoint_store.save_config(
                section, path=self._config_path)
        except Exception as exc:      # noqa: BLE001 - keep GUI responsive
            if not silent:
                QMessageBox.warning(
                    self, "Save to station config",
                    f"Could not write the station config:\n{exc}")
            return None
        self._section = dict(section)
        self._auto_push_ready = bool(section.get("projects"))
        self._profiles = self._load_profiles(section)
        self._remote_folder_name = station_folder_name(section)
        self._push = push_scheme(section)
        self._session_cfg = session_check_config(section)
        # sync the in-window session copy with the saved profile
        saved_profile = self._profile_for(address)
        if saved_profile and self._session is not None:
            try:
                self._session.site = parse_sharepoint_link(
                    saved_profile["site_url"]).site
            except ValueError:
                pass
        stamp = datetime.now().strftime("%H:%M:%S")
        message = f"✓ Saved to station config at {stamp}"
        if hasattr(self, "connection_saved_label"):
            self.connection_saved_label.setText(message)
        if hasattr(self, "folder_saved_label"):
            self.folder_saved_label.setText(message)
        if self._header_mode == "folder_push":
            self._refresh_header()
        self.config_saved.emit(dict(section))
        self.action_logged.emit(
            f"SharePoint: saved configuration to {path.name}")
        return path

    def _persist_runtime_config(self) -> None:
        """Quietly persist runtime fields (e.g. last_pack_ts)."""
        try:
            sharepoint_store.save_config(
                self._collect_section(), path=self._config_path)
        except Exception:         # noqa: BLE001 - background bookkeeping
            pass

    # ======================================================= NAVIGATION
    def show_dashboard(self) -> None:
        self.stack.setCurrentIndex(0)
        self._header_mode = "dashboard"
        self._refresh_header()
        self._refresh_dashboard()

    def show_connection_page(self) -> None:
        self.stack.setCurrentIndex(1)
        self._header_mode = "connection"
        self._style_tabs(1)
        self._refresh_header()
        self._validate_hashes()

    def show_folder_push_page(self) -> None:
        self.stack.setCurrentIndex(2)
        self._header_mode = "folder_push"
        self._style_tabs(2)
        self._refresh_header()
        self._refresh_folder_push()

    def _apply_initial_deferred_upload(self) -> None:
        if self._deferred_upload:
            QTimer.singleShot(
                0, self, lambda: self._start_action("sync"))

    def showEvent(self, event):  # noqa: N802 - Qt override
        super().showEvent(event)
        QTimer.singleShot(0, self, self._auto_tick)

    def closeEvent(self, event):  # noqa: N802 - Qt override
        if hasattr(self, "_timer"):
            self._timer.stop()
        for thread in list(self._threads):
            try:
                thread.wait(200)
            except Exception:         # noqa: BLE001
                pass
        super().closeEvent(event)


__all__ = ["AddressCombo", "SharePointCenterDialog"]