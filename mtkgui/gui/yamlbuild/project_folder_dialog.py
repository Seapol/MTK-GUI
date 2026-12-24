# -*- coding: utf-8 -*-
"""Node 01 - Generate Project Folder dialog (v3 concept).

The modal replaces the old one-click generator: it shows the
auto-generated project folder, lets the user choose the assets folder
(default ``<project>/assets``) and the DUT report folder (default
``<work>/DUT_Reports/<Core ID>/runs``), previews the resulting data
structure, and only then creates the folder.

The DUT report folder is stored in the project YAML; the run writes
create it on demand.  The project folder itself never holds DUT logs.
"""
from __future__ import annotations

from pathlib import Path

from PySide6.QtCore import Qt
from PySide6.QtGui import QFont, QFontDatabase, QFontMetrics
from PySide6.QtWidgets import (
    QCheckBox,
    QDialog,
    QFileDialog,
    QFrame,
    QGridLayout,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QMessageBox,
    QPushButton,
    QScrollArea,
    QSizePolicy,
    QVBoxLayout,
    QWidget,
)

from mtkgui import app_paths, report_paths
from mtkgui.gui.yamlbuild import project_folder as pf

_DIALOG_QSS = """
QDialog#pfDialog { background: #eaf1f7; }
QWidget#pfFooter { background: #eaf1f7; }
QScrollArea#pfScroll, QScrollArea#pfScroll > QWidget > QWidget {
    background: transparent; border: none;
}
QFrame#pfCard {
    background: #ffffff; border: 1px solid #c9d8e6; border-radius: 10px;
}
QLabel#pfTitle { font-size: 20px; font-weight: 700; color: #172b3f; }
QLabel#pfSubtitle { font-size: 11px; color: #556b80; }
QLabel#pfSectionTitle { font-size: 12px; font-weight: 700; color: #172b3f; }
QLabel#pfSectionHint { font-size: 10px; color: #62788d; }
QLabel#pfNote { font-size: 10px; color: #556b80; }
QLabel#pfPill {
    background: #edf5fc; color: #1f5f96; border: 1px solid #c4dcf0;
    border-radius: 9px; padding: 2px 8px; font-size: 9px; font-weight: 700;
}
QLabel#pfPillGreen {
    background: #e9f7ef; color: #1b7a43; border: 1px solid #b9e3cb;
    border-radius: 9px; padding: 2px 8px; font-size: 9px; font-weight: 700;
}
QLabel#pfPillAmber {
    background: #fff5df; color: #9a6300; border: 1px solid #f0d59a;
    border-radius: 9px; padding: 2px 8px; font-size: 9px; font-weight: 700;
}
QLineEdit#pfReadOnly {
    background: #f4f8fb; color: #40566b; border: 1px solid #c9d8e6;
    border-radius: 6px; padding: 6px 9px; font-family: "Consolas", "Menlo", monospace;
    font-size: 11px;
}
QLineEdit#pfEdit {
    background: #ffffff; color: #172b3f; border: 1px solid #b9cde0;
    border-radius: 6px; padding: 6px 9px; font-family: "Consolas", "Menlo", monospace;
    font-size: 11px;
}
QPushButton#pfGhost {
    background: #ffffff; color: #2c608f; border: 1px solid #b9cde0;
    border-radius: 6px; padding: 6px 14px; font-weight: 700; font-size: 10px;
}
QPushButton#pfGhost:hover { background: #eef6fd; }
QPushButton#pfPrimary {
    background: #1f5f96; color: white; border: 1px solid #1f5f96;
    border-radius: 6px; padding: 7px 20px; font-weight: 700; font-size: 11px;
}
QPushButton#pfPrimary:hover { background: #184d7b; }
QFrame#pfInfoBox {
    background: #eff7fd; border: 1px solid #c6deef; border-radius: 8px;
}
QLabel#pfInfoTitle { font-size: 11px; font-weight: 700; color: #172b3f; }
QLabel#pfInfoText { font-size: 10px; color: #40566b; }
QFrame#pfPreviewCol {
    background: #f8fbfd; border: 1px solid #d3e1ed; border-radius: 8px;
}
QLabel#pfPreviewTitle { font-size: 10px; font-weight: 700; color: #172b3f; }
QLabel#pfPreviewBody { font-size: 9px; color: #2f465a; }
QCheckBox#pfCheck { font-size: 10px; color: #172b3f; spacing: 6px; }
"""


def _elide_middle(text: str, limit: int = 44) -> str:
    if len(text) <= limit:
        return text
    keep = max(4, (limit - 3) // 2)
    return text[:keep] + "..." + text[-keep:]


class ProjectFolderDialog(QDialog):
    """Modal configuration preview before Node 01 creates the folder."""

    def __init__(self, parent=None, *, values: dict | None = None,
                 root=None, report_default=None) -> None:
        super().__init__(parent)
        self._values = dict(values or {})
        self._root = Path(root) if root is not None else app_paths.projects_dir()
        self._name = pf.project_folder_name(
            self._values.get("product_id"),
            self._values.get("part_number"),
            self._values.get("sw_version"))
        self._project_path = self._root / self._name
        self._default_assets = self._project_path / "assets"
        self._default_report = (
            Path(report_default) if report_default is not None
            else report_paths.default_dut_report_folder(
                self._values.get("product_id")))
        self.result_payload: dict = {}
        self._software = str(
            self._values.get("dut_board_software") or "linux").lower()
        self._existing = self._project_path.exists()

        existing: dict = {}
        meta = self._project_path / "project.json"
        if meta.is_file():
            try:
                import json
                loaded = json.loads(meta.read_text(encoding="utf-8"))
                if isinstance(loaded, dict):
                    existing = loaded
            except (OSError, ValueError):
                existing = {}

        saved_assets = (str(self._values.get("assets_folder") or "").strip()
                        or str(existing.get("assets_folder") or "").strip())
        saved_report = (str(self._values.get("dut_report_folder") or "").strip()
                        or str(existing.get("dut_report_folder") or "").strip())
        if "copy_builtin_assets" in self._values:
            copy_default = pf._as_bool(
                self._values.get("copy_builtin_assets"), self._software == "linux")
        elif "copy_builtin_assets" in existing:
            copy_default = pf._as_bool(
                existing.get("copy_builtin_assets"), self._software == "linux")
        else:
            copy_default = self._software == "linux"

        self.setObjectName("pfDialog")
        self.setWindowTitle("Generate Project Folder")
        self.setModal(True)
        self.setMinimumSize(980, 620)
        self.resize(1180, 900)
        self.setStyleSheet(_DIALOG_QSS)

        outer = QVBoxLayout(self)
        outer.setContentsMargins(0, 0, 0, 0)
        outer.setSpacing(0)

        scroll = QScrollArea()
        scroll.setObjectName("pfScroll")
        scroll.setWidgetResizable(True)
        scroll.setFrameShape(QFrame.Shape.NoFrame)
        scroll.setHorizontalScrollBarPolicy(
            Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        outer.addWidget(scroll, 1)

        content = QWidget()
        content.setObjectName("pfContent")
        layout = QVBoxLayout(content)
        layout.setContentsMargins(22, 18, 22, 14)
        layout.setSpacing(10)
        scroll.setWidget(content)

        layout.addLayout(self._build_header())
        layout.addWidget(self._build_info_strip())
        layout.addWidget(self._build_project_card())
        layout.addWidget(self._build_assets_card(saved_assets, copy_default))
        layout.addWidget(self._build_report_card(saved_report))
        layout.addWidget(self._build_preview_card())

        outer.addWidget(self._build_footer())
        self._refresh_preview()

    # ------------------------------------------------------------ header
    def _build_header(self) -> QHBoxLayout:
        row = QHBoxLayout()
        row.setSpacing(10)
        left = QVBoxLayout()
        left.setSpacing(1)
        title = QLabel("Generate Project Folder")
        title.setObjectName("pfTitle")
        subtitle = QLabel(
            "Configure project workspace, optional Linux DUT assets and "
            "DUT report location before creating the folder.")
        subtitle.setObjectName("pfSubtitle")
        left.addWidget(title)
        left.addWidget(subtitle)
        row.addLayout(left, 1)
        pill = QLabel("NODE 01 · DESIGN INPUT")
        pill.setObjectName("pfPill")
        pill.setAlignment(Qt.AlignmentFlag.AlignCenter)
        pill.setSizePolicy(QSizePolicy.Policy.Fixed, QSizePolicy.Policy.Fixed)
        row.addWidget(pill, 0, Qt.AlignmentFlag.AlignTop)
        return row

    def _build_info_strip(self) -> QFrame:
        frame = QFrame()
        frame.setObjectName("pfCard")
        frame.setFixedHeight(46)
        lay = QHBoxLayout(frame)
        lay.setContentsMargins(14, 6, 14, 6)
        lay.setSpacing(9)
        v = self._values
        fields = (
            ("Core ID", v.get("product_id")),
            ("Product Part #", v.get("part_number")),
            ("FSW Rev", v.get("sw_version")),
            ("HW Rev", v.get("hw_version")),
            ("Batch", v.get("batch")),
        )
        for index, (caption, value) in enumerate(fields):
            if index:
                sep = QLabel("·")
                sep.setStyleSheet("color:#9db2c6; font-size:12px;")
                lay.addWidget(sep)
            key = QLabel(caption)
            key.setStyleSheet("color:#62788d; font-size:10px;")
            val = QLabel(str(value or "—"))
            val.setStyleSheet("color:#172b3f; font-size:11px; font-weight:700;")
            lay.addWidget(key)
            lay.addWidget(val)
        lay.addStretch(1)
        sw = QLabel(
            f"DUT BOARD SOFTWARE: {self._software.replace('_', ' ').upper()}")
        sw.setObjectName("pfPillGreen" if self._software == "linux"
                         else "pfPillAmber")
        sw.setSizePolicy(QSizePolicy.Policy.Fixed, QSizePolicy.Policy.Fixed)
        lay.addWidget(sw)
        return frame

    # ------------------------------------------------------- cards helpers
    @staticmethod
    def _section_card(title: str, hint: str = "") -> tuple[QFrame, QVBoxLayout]:
        card = QFrame()
        card.setObjectName("pfCard")
        lay = QVBoxLayout(card)
        lay.setContentsMargins(14, 10, 14, 12)
        lay.setSpacing(6)
        head = QHBoxLayout()
        head.setSpacing(8)
        t = QLabel(title)
        t.setObjectName("pfSectionTitle")
        head.addWidget(t)
        head.addStretch(1)
        if hint:
            h = QLabel(hint)
            h.setObjectName("pfSectionHint")
            head.addWidget(h)
        lay.addLayout(head)
        return card, lay

    # ------------------------------------------------------- project card
    def _build_project_card(self) -> QFrame:
        card, lay = self._section_card(
            "Project folder", "auto-generated from the five identity fields")
        row = QHBoxLayout()
        row.setSpacing(8)
        self.project_edit = QLineEdit(str(self._project_path))
        self.project_edit.setObjectName("pfReadOnly")
        self.project_edit.setReadOnly(True)
        self.project_edit.setFocusPolicy(Qt.FocusPolicy.NoFocus)
        row.addWidget(self.project_edit, 1)
        ro = QLabel("READ-ONLY")
        ro.setObjectName("pfPill")
        ro.setSizePolicy(QSizePolicy.Policy.Fixed, QSizePolicy.Policy.Fixed)
        row.addWidget(ro)
        lay.addLayout(row)
        note = QLabel(
            "Name = Core ID + Product Part # + FSW Revision. Holds project "
            "files, YAML and assets only — no DUT logs.")
        note.setObjectName("pfNote")
        note.setWordWrap(True)
        lay.addWidget(note)
        return card

    # -------------------------------------------------------- assets card
    def _build_assets_card(self, saved_assets: str, copy_default: bool) -> QFrame:
        is_linux = self._software == "linux"
        hint = "optional · for Linux DUT FCT only" if is_linux else "optional · not required for this board"
        card, lay = self._section_card("Assets folder", hint)
        row = QHBoxLayout()
        row.setSpacing(8)
        self.assets_edit = QLineEdit(saved_assets or str(self._default_assets))
        self.assets_edit.setObjectName("pfEdit")
        self.assets_edit.setPlaceholderText(str(self._default_assets))
        self.assets_edit.textChanged.connect(self._refresh_preview)
        row.addWidget(self.assets_edit, 1)
        self.btn_assets_browse = QPushButton("Browse...")
        self.btn_assets_browse.setObjectName("pfGhost")
        self.btn_assets_browse.clicked.connect(self._browse_assets)
        row.addWidget(self.btn_assets_browse)
        lay.addLayout(row)

        self.chk_copy_assets = QCheckBox(
            "Copy built-in assets template into this folder on create")
        self.chk_copy_assets.setObjectName("pfCheck")
        self.chk_copy_assets.setChecked(bool(copy_default))
        self.chk_copy_assets.toggled.connect(self._refresh_preview)
        lay.addWidget(self.chk_copy_assets)

        box = QFrame()
        box.setObjectName("pfInfoBox")
        box_lay = QVBoxLayout(box)
        box_lay.setContentsMargins(10, 8, 10, 8)
        box_lay.setSpacing(3)
        top = QHBoxLayout()
        top.setSpacing(7)
        pill_text = "LINUX DUT ASSETS" if is_linux else "DUT ASSETS · OPTIONAL"
        pill = QLabel(pill_text)
        pill.setObjectName("pfPill")
        pill.setSizePolicy(QSizePolicy.Policy.Fixed, QSizePolicy.Policy.Fixed)
        top.addWidget(pill)
        info_title = QLabel(
            "Prepare these files before running FCT" if is_linux
            else "No DUT assets required for this board")
        info_title.setObjectName("pfInfoTitle")
        top.addWidget(info_title)
        top.addStretch(1)
        box_lay.addLayout(top)
        if is_linux:
            text = (
                "DUT Board Software = linux: place the project's Linux DUT "
                "files here (required tree and annotations are in Preview "
                "below); during FCT they are copied over serial into the "
                "Linux DUT /root/fct_assets. Default = keep assets\\ beside "
                "the project. If you do not Browse... elsewhere and leave "
                "Copy built-in assets template unchecked, an empty assets\\ "
                "folder is created — allowed. Bare_metal and ICT-only "
                "boards do not need DUT assets.")
        else:
            text = (
                "Bare_metal and ICT-only boards do not need Linux DUT "
                "assets. Leave the template copy unchecked to create an "
                "empty assets\\ folder, or browse to an existing folder.")
        info_text = QLabel(text)
        info_text.setObjectName("pfInfoText")
        info_text.setWordWrap(True)
        box_lay.addWidget(info_text)
        lay.addWidget(box)
        return card

    # -------------------------------------------------------- report card
    def _build_report_card(self, saved_report: str) -> QFrame:
        card, lay = self._section_card(
            "DUT report folder", "configurable · default under station work tree")
        row = QHBoxLayout()
        row.setSpacing(8)
        self.report_edit = QLineEdit(saved_report or str(self._default_report))
        self.report_edit.setObjectName("pfEdit")
        self.report_edit.setPlaceholderText(str(self._default_report))
        self.report_edit.textChanged.connect(self._refresh_preview)
        row.addWidget(self.report_edit, 1)
        self.btn_report_browse = QPushButton("Browse...")
        self.btn_report_browse.setObjectName("pfGhost")
        self.btn_report_browse.clicked.connect(self._browse_report)
        row.addWidget(self.btn_report_browse)
        self.btn_report_default = QPushButton("Default")
        self.btn_report_default.setObjectName("pfGhost")
        self.btn_report_default.clicked.connect(self._reset_report)
        row.addWidget(self.btn_report_default)
        lay.addLayout(row)
        note = QLabel(
            "Project key = Core ID. Stored in the project YAML. Auto-created "
            "on first run if missing; reused if it already exists on this "
            "station.")
        note.setObjectName("pfNote")
        note.setWordWrap(True)
        lay.addWidget(note)
        return card

    # ------------------------------------------------------- preview card
    def _build_preview_card(self) -> QFrame:
        card, lay = self._section_card(
            "Preview — data structure after Create Project Folder",
            "paths follow the fields above")
        head = lay.itemAt(0).layout()
        if head is not None:
            pill = QLabel("FROM SETTINGS ABOVE")
            pill.setObjectName("pfPillGreen")
            pill.setSizePolicy(QSizePolicy.Policy.Fixed, QSizePolicy.Policy.Fixed)
            # insert before the hint label
            head.insertWidget(max(0, head.count() - 2), pill)
            hint = head.itemAt(head.count() - 1)
            if hint and hint.widget():
                hint.widget().setText("paths follow the fields above")
        sub = QLabel("Annotations explain what each item is used for. "
                     "Preview updates immediately when the folder fields above change.")
        sub.setObjectName("pfNote")
        lay.addWidget(sub)

        cols = QHBoxLayout()
        cols.setSpacing(9)
        mono = QFontDatabase.systemFont(QFontDatabase.SystemFont.FixedFont)
        mono.setPointSize(8)

        self.preview_project_label = self._preview_column(
            cols, "PROJECT FILES ONLY", "projects\\", mono)
        self.preview_assets_label = self._preview_column(
            cols, "ASSETS — " + ("LINUX DUT" if self._software == "linux" else "DUT"),
            "optional", mono)
        self.preview_reports_label = self._preview_column(
            cols, "DUT REPORTS", "work\\", mono)
        lay.addLayout(cols)
        return card

    @staticmethod
    def _preview_column(parent_layout: QHBoxLayout, title: str,
                        pill_text: str, mono: QFont) -> QLabel:
        frame = QFrame()
        frame.setObjectName("pfPreviewCol")
        lay = QVBoxLayout(frame)
        lay.setContentsMargins(10, 8, 10, 9)
        lay.setSpacing(5)
        top = QHBoxLayout()
        top.setSpacing(6)
        title_lbl = QLabel(title)
        title_lbl.setObjectName("pfPreviewTitle")
        top.addWidget(title_lbl)
        top.addStretch(1)
        pill = QLabel(pill_text)
        pill.setObjectName("pfPill")
        pill.setSizePolicy(QSizePolicy.Policy.Fixed, QSizePolicy.Policy.Fixed)
        top.addWidget(pill)
        lay.addLayout(top)
        body = QLabel("")
        body.setObjectName("pfPreviewBody")
        body.setFont(mono)
        body.setWordWrap(True)
        body.setAlignment(Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignTop)
        body.setSizePolicy(QSizePolicy.Policy.Ignored, QSizePolicy.Policy.Preferred)
        body.setMinimumHeight(260)
        lay.addWidget(body, 1)
        parent_layout.addWidget(frame, 1)
        return body

    # ------------------------------------------------------------- footer
    def _build_footer(self) -> QWidget:
        wrap = QWidget()
        wrap.setObjectName("pfFooter")
        lay = QHBoxLayout(wrap)
        lay.setContentsMargins(22, 10, 22, 14)
        lay.setSpacing(10)
        note_text = (
            "Existing project folder → nothing is overwritten; existing "
            "paths are reused." if self._existing else
            "A new project folder will be created; assets and DUT report "
            "folders are recorded in the project YAML.")
        self.footer_note = QLabel(note_text)
        self.footer_note.setObjectName("pfNote")
        self.footer_note.setWordWrap(True)
        lay.addWidget(self.footer_note, 1)
        self.btn_cancel = QPushButton("Cancel")
        self.btn_cancel.setObjectName("pfGhost")
        self.btn_cancel.clicked.connect(self.reject)
        lay.addWidget(self.btn_cancel)
        self.btn_create = QPushButton("Create Project Folder")
        self.btn_create.setObjectName("pfPrimary")
        self.btn_create.setDefault(True)
        self.btn_create.clicked.connect(self._on_create)
        lay.addWidget(self.btn_create)
        return wrap

    # ------------------------------------------------------------- actions
    def _browse_assets(self) -> None:
        start = self.assets_edit.text().strip() or str(self._default_assets)
        chosen = QFileDialog.getExistingDirectory(
            self, "Choose Assets Folder", start)
        if chosen:
            self.assets_edit.setText(chosen)

    def _browse_report(self) -> None:
        start = self.report_edit.text().strip() or str(self._default_report)
        chosen = QFileDialog.getExistingDirectory(
            self, "Choose DUT Report Folder", start)
        if chosen:
            self.report_edit.setText(chosen)

    def _reset_report(self) -> None:
        self.report_edit.setText(str(self._default_report))

    def _preview_paths(self) -> tuple[str, str, str]:
        project = str(self._project_path)
        assets_text = self.assets_edit.text().strip() if hasattr(
            self, "assets_edit") else ""
        assets = assets_text or str(self._default_assets)
        report_text = self.report_edit.text().strip() if hasattr(
            self, "report_edit") else ""
        report = report_text or str(self._default_report)
        return project, assets, report

    def _refresh_preview(self, *_args) -> None:
        if not hasattr(self, "preview_project_label"):
            return
        project, assets, report = self._preview_paths()
        copy_on = self.chk_copy_assets.isChecked()
        sep = "\\" if ("\\" in project or ":" in project) else "/"

        project_lines = [
            _elide_middle(project) + sep,
            "├─ project.json  identity & metadata",
            "├─ exports" + sep + "  generated exports",
            "├─ plan.yaml  project YAML; DUT path",
            "└─ assets" + sep + "  Linux DUT assets (optional)",
            "",
            "• No runs" + sep + " or DUT logs here — reports",
            "  go to the work" + sep + " tree (right).",
            "• assets" + sep + " may stay empty when no DUT",
            "  assets are needed.",
        ]
        self.preview_project_label.setText("\n".join(project_lines))

        assets_lines = [
            _elide_middle(assets) + sep,
            "├─ drivers" + sep + "  loaded at FCT start",
            "│  └─ load_drivers.sh  Wi-Fi / BT driver init",
            "├─ precheck" + sep + "  pre-FCT checks",
            "│  └─ 01_system_check.sh  system sanity check",
            "├─ resources" + sep + "  configs & helper scripts",
            "│  ├─ config" + sep,
            "│  │  └─ wpa_supplicant.conf.template",
            "│  └─ scripts" + sep,
            "│     ├─ connect_wifi.sh  Wi-Fi connect",
            "│     └─ bt_conn.sh  Bluetooth check",
            "└─ templates" + sep,
            "   └─ fct_linux.yaml  Linux FCT template",
            "",
            ("• Built-in template copy: ON." if copy_on else
             "• Built-in template copy: OFF — empty" + sep + " folder."),
            "• Windows → serial copy → Linux DUT",
            "  /root/fct_assets during FCT.",
            "• Needed for Linux DUT FCT only;",
            "  bare_metal and ICT-only boards do not need it.",
        ]
        self.preview_assets_label.setText("\n".join(assets_lines))

        rp = Path(report)
        parent = str(rp.parent)
        leaf = rp.name or "runs"
        report_lines = [
            _elide_middle(parent) + sep,
            "└─ " + leaf + sep + "  one folder per run",
            "   ├─ DUT_PASS_*.pdf  PDF report",
            "   ├─ DUT_detail_*.csv  per-step CSV",
            "   └─ power_rails_*.csv  rail CSV log",
            "",
            "• Auto-created on first run; reused if it",
            "  already exists.",
            "• Each run gets its own run-id subfolder;",
            "  path is stored in plan.yaml.",
        ]
        self.preview_reports_label.setText("\n".join(report_lines))
        self.preview_project_label.setToolTip(project)
        self.preview_assets_label.setToolTip(assets)
        self.preview_reports_label.setToolTip(report)

    def _on_create(self) -> None:
        project, assets_text, report_text = self._preview_paths()
        raw_assets = self.assets_edit.text().strip()
        copy_on = self.chk_copy_assets.isChecked()
        if not raw_assets and copy_on:
            QMessageBox.warning(
                self, "Generate Project Folder",
                "Assets folder is empty.\nChoose a folder or uncheck "
                "\"Copy built-in assets template into this folder on create\".")
            return
        if not report_text:
            QMessageBox.warning(
                self, "Generate Project Folder",
                "DUT report folder cannot be empty.\nUse Default or Browse... "
                "to choose a folder.")
            return
        result = pf.ensure_project_folder(
            self._root, self._values,
            assets_folder=raw_assets or None,
            copy_builtin_assets=copy_on,
            dut_report_folder=report_text)
        status = result.get("status")
        if status not in (pf.STATUS_CREATED, pf.STATUS_EXISTS):
            QMessageBox.warning(
                self, "Generate Project Folder",
                "Project folder could not be created:\n"
                + str(result.get("message") or ""))
            return
        self.result_payload = {
            "status": status,
            "path": str(result.get("path") or project),
            "name": str(result.get("name") or self._name),
            "message": str(result.get("message") or ""),
            "assets_folder": str(result.get("assets_folder") or ""),
            "copy_builtin_assets": bool(result.get("copy_builtin_assets")),
            "dut_report_folder": str(result.get("dut_report_folder") or ""),
        }
        self.accept()
