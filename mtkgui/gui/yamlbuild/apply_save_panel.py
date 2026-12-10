# -*- coding: utf-8 -*-
"""v2-17 -> M170: node 07 "Apply & Save Yaml" panel.

A read-only preview of the exact Draft document plus a CHOSEN target
file.  M170 removed the three duplicate save buttons (``Apply_Save
Yaml`` / ``Save as new yaml`` / ``Export MTK ICT Excel Sheet…``): the
node window's padlock is the single commit control (validate -> atomic
write to the browsed target -> reload check -> lock).  The export stays
reachable through the main-window ``File ▸ Excel`` menu, which calls
:meth:`ApplySavePanel.export_sheet_dialog`.

All file naming / serialization / archiving is reused from
:mod:`mtkgui.gui.yamlbuild.publish` - this module never re-implements it.
"""

from __future__ import annotations

from pathlib import Path

import yaml
from PySide6.QtCore import Signal
from PySide6.QtWidgets import (
    QFileDialog,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QMessageBox,
    QPlainTextEdit,
    QPushButton,
    QVBoxLayout,
    QWidget,
)

from mtkgui.gui.yamlbuild import steps_v2
from mtkgui.style import gui_theme_color
from mtkgui.gui.yamlbuild.mtk_sheet_writer import (
    default_mtk_sheet_name,
    export_mtk_sheet,
)
from mtkgui.gui.yamlbuild.publish import (
    archive_copy,
    build_plan_document,
    plan_filename,
    write_plan_document,
)

#: shown instead of the file name while Design Input is incomplete
NO_TARGET = "…"

#: M170 §2: the Browse control geometry
BROWSE_SIZE = (110, 32)


def _work_dir() -> Path:
    """The project work directory (indirected for tests)."""
    from mtkgui.app_paths import work_dir
    return work_dir()


def default_out_dir(model) -> Path:
    """The project workspace folder a Draft is written into (M191)."""
    return steps_v2.ensure_project_tree(model)


def target_for(path: str | Path) -> Path:
    """A chosen deliverable path with the ``.yaml`` suffix (M170)."""
    target = Path(path)
    if target.suffix.lower() not in (".yaml", ".yml"):
        target = target.with_suffix(".yaml")
    return target


class ApplySavePanel(QWidget):
    """Node 07: read-only Draft preview + the chosen target file."""

    #: emitted when the project content was written (previews refresh)
    content_changed = Signal()

    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self._model = None
        self._target: Path | None = None
        self._sheet_path: Path | None = None
        template = yaml.safe_dump({}, sort_keys=False, allow_unicode=True)
        root = QVBoxLayout(self)
        root.setContentsMargins(0, 0, 0, 0)

        preview_box = QVBoxLayout()
        preview_box.addWidget(QLabel("Draft YAML preview (read-only):"))
        self.preview = QPlainTextEdit()
        self.preview.setReadOnly(True)
        self.preview.setObjectName("apply_save_preview")
        self.preview.setPlainText(template)
        preview_box.addWidget(self.preview, 1)
        root.addLayout(preview_box, 1)

        self.lbl_status = QLabel("Validation: …")
        self.lbl_status.setObjectName("apply_save_status")
        root.addWidget(self.lbl_status)
        self.lbl_errors = QLabel("")
        self.lbl_errors.setWordWrap(True)
        self.lbl_errors.setProperty("tone", "warn")
        root.addWidget(self.lbl_errors)

        #: M172: the SPF / BOM reconciliation counts (advisory only -
        #: they never block the save)
        self.lbl_spf_report = QLabel("")
        self.lbl_spf_report.setObjectName("muted")
        self.lbl_spf_report.setWordWrap(True)
        root.addWidget(self.lbl_spf_report)

        # M170 §2: the target is CHOSEN, never typed - a read-only field
        # shows the absolute path, Browse picks directory + file name
        target_row = QHBoxLayout()
        target_row.addWidget(QLabel("Target file:"))
        self.edit_target = QLineEdit()
        self.edit_target.setReadOnly(True)
        self.edit_target.setPlaceholderText(NO_TARGET)
        target_row.addWidget(self.edit_target, 1)
        self.btn_browse = QPushButton("Browse…")
        self.btn_browse.setMinimumSize(*BROWSE_SIZE)
        self.btn_browse.setToolTip(
            "Choose where the Draft is written (directory + file name)")
        self.btn_browse.clicked.connect(self.browse_target)
        target_row.addWidget(self.btn_browse)
        root.addLayout(target_row)

        # M185 C: the node-07 MTK ICT sheet export - a chosen read-only
        # path plus one explicit "YAML → MTK Excel" button.  The YAML is
        # still written by the padlock only; this button writes xlsx only.
        sheet_box = QVBoxLayout()
        sheet_box.addWidget(QLabel("MTK ICT sheet"))
        sheet_row = QHBoxLayout()
        self.edit_sheet = QLineEdit()
        self.edit_sheet.setReadOnly(True)
        self.edit_sheet.setObjectName("node07SheetPath")
        self.edit_sheet.setPlaceholderText("MTK_ICT_<Core>_<Part>_<rev>.xlsx")
        sheet_row.addWidget(self.edit_sheet, 1)
        self.btn_sheet_browse = QPushButton("Browse…")
        self.btn_sheet_browse.setObjectName("node07SheetBrowse")
        self.btn_sheet_browse.setMinimumSize(*BROWSE_SIZE)
        self.btn_sheet_browse.setToolTip(
            "Choose where the MTK ICT Excel Sheet is written")
        self.btn_sheet_browse.clicked.connect(self.browse_sheet)
        sheet_row.addWidget(self.btn_sheet_browse)
        self.btn_sheet_export = QPushButton("YAML → MTK Excel")
        self.btn_sheet_export.setObjectName("node07SheetExport")
        self.btn_sheet_export.clicked.connect(
            lambda: self.export_sheet_to(self.sheet_path()))
        sheet_box.addLayout(sheet_row)
        sheet_box.addWidget(self.btn_sheet_export)
        root.addLayout(sheet_box)

        self.lbl_saved = QLabel("")
        self.lbl_saved.setWordWrap(True)
        self.lbl_saved.setProperty("tone", "muted")
        root.addWidget(self.lbl_saved)

    # ------------------------------------------------------------ binding
    def set_values(self, model) -> None:
        """Bind the model and paint the current Draft."""
        self._model = model
        self.refresh()

    def values(self) -> dict:
        """No editable parameters - the panel only previews / chooses."""
        return {}

    def validation_errors(self) -> list[str]:
        """The current blocking errors (empty = the commit may run)."""
        if self._model is None:
            return ["no model bound"]
        errors = list(self._model.validate_all())
        errors.extend(f"required module disabled: {title}"
                      for title in self._model.missing_required_modules())
        try:
            plan_filename(self._model, "draft")
        except ValueError as exc:
            errors.append(str(exc))
        return list(dict.fromkeys(errors))

    def validate(self) -> tuple[bool, str]:
        """The padlock stage 1: the same rules the export gate enforces."""
        errors = self.validation_errors()
        if errors:
            return False, "\n".join(errors)
        return True, ""

    def refresh(self) -> None:
        """Repaint the preview, validation line and target file name."""
        if self._model is None:
            return
        try:
            text = yaml.safe_dump(
                build_plan_document(self._model, "draft"),
                sort_keys=False, allow_unicode=True)
        except Exception as exc:      # noqa: BLE001 - never abort the page
            text = f"# preview unavailable: {exc}"
        self.preview.setPlainText(text)
        errors = self.validation_errors()
        if errors:
            self.lbl_status.setText(f"Validation: {len(errors)} error(s)")
            self.lbl_status.setStyleSheet(
                f"color: {gui_theme_color('bad')};")
            self.lbl_errors.setText("\n".join(errors))
        else:
            self.lbl_status.setText("Validation: OK")
            self.lbl_status.setStyleSheet(
                f"color: {gui_theme_color('ok')};")
            self.lbl_errors.setText("")
        self._refresh_spf_report()
        self._refresh_sheet_export()
        if self._target is not None:
            self.edit_target.setText(str(self._target))
            return
        try:
            self.edit_target.setText(plan_filename(self._model, "draft"))
        except ValueError:
            self.edit_target.setText(NO_TARGET)

    def _refresh_spf_report(self) -> None:
        """M172 §2.4: the SPF / BOM counts on the node-07 report.

        Advisory evidence only - these lines never block the save.
        """
        imported = (self._model.imported if self._model is not None
                    else {}) or {}
        diff = imported.get("spf_bom_diff") or {}
        lines: list[str] = []
        if diff:
            lines.append(
                "SPF/BOM: "
                f"{len(diff.get('missing_in_bom') or [])} on the "
                "schematic, missing from the BOM · "
                f"{len(diff.get('not_on_schematic') or [])} in the BOM, "
                "not on the schematic · "
                f"{len(diff.get('part_mismatch') or [])} part number "
                "mismatch")
        net_only = imported.get("spf_net_only") or []
        if net_only:
            lines.append(
                f"SPF/netlist: {len(net_only)} nets on the schematic are "
                "absent from the netlist - the NET export may be stale")
        # M174: the drawing-evidence warnings the wizard recorded (e.g.
        # "SPF evidence not loaded - import the drawing again...")
        for line in imported.get("spf_audit") or []:
            text = str(line or "").strip()
            if text and text not in lines:
                lines.append(text)
        self.lbl_spf_report.setText("\n".join(lines))

    def yaml_text(self) -> str:
        """The preview text (tests / diagnostics)."""
        return self.preview.toPlainText()

    # ------------------------------------------------------------- target
    def target_path(self) -> Path | None:
        """The browsed deliverable path (None until Browse confirms)."""
        return self._target

    def set_target(self, path: str | Path) -> Path:
        """Record the chosen target and show its absolute path (M170)."""
        target = target_for(path).expanduser().absolute()
        self._target = target
        self.edit_target.setText(str(target))
        self.lbl_saved.setStyleSheet("")
        self.lbl_saved.setText(f"Saves to {target}")
        # A newly chosen target changes the default sheet folder.  A
        # sheet path the operator chose explicitly stays untouched.
        self._refresh_sheet_export()
        return target

    def browse_target(self) -> bool:
        """``Browse…``: pick directory + file name; True when set."""
        if self._model is None:
            return False
        try:
            default_name = plan_filename(self._model, "draft")
        except ValueError:
            default_name = "draft.yaml"
        try:
            start = default_out_dir(self._model) / default_name
        except ValueError:
            start = _work_dir() / default_name
        picked, _selected = QFileDialog.getSaveFileName(
            self, "Target file", str(start), "YAML (*.yaml *.yml)")
        if not picked:
            return False
        target = target_for(picked)
        if target.exists():
            answer = QMessageBox.question(
                self, "Target file", f"Overwrite {target.name}?")
            if answer != QMessageBox.StandardButton.Yes:
                return False
        self.set_target(target)
        return True

    def write_target(self) -> tuple[bool, str]:
        """Padlock stage 2: validate, write the target atomically, archive.

        Returns ``(ok, written-path-as-text)``; the wizard reloads that
        path with :func:`mtkgui.gui.yamlbuild.publish.verify_plan_roundtrip`
        before it locks the module.
        """
        if self._model is None:
            return False, "no model bound"
        if self._target is None:
            return False, "no target file chosen"
        errors = self.validation_errors()
        if errors:
            return False, "\n".join(errors)
        try:
            written = write_plan_document(
                build_plan_document(self._model, "draft"), self._target)
        except OSError as exc:
            self.lbl_saved.setStyleSheet(
                f"color: {gui_theme_color('bad')};")
            self.lbl_saved.setText(f"Write failed: {exc}")
            return False, str(exc)
        # The archive is audit evidence, not the deliverable.  A failed
        # archive copy must not turn a successful target write into a
        # lock failure (the deliverable is already readable on disk).
        archive_error = ""
        try:
            archive_copy(
                written,
                steps_v2.ensure_project_tree(self._model) / "exports", "")
        except OSError as exc:
            archive_error = str(exc)
        self.lbl_saved.setStyleSheet(
            f"color: {gui_theme_color('warn')};" if archive_error else "")
        self.lbl_saved.setText(
            f"Saves to {written}" if not archive_error else
            f"Saves to {written}\nArchive copy failed: {archive_error}")
        self.content_changed.emit()
        return True, str(written)

    # ------------------------------------------------------------- export
    def _default_sheet_path(self) -> Path:
        """The default MTK ICT sheet path: the chosen YAML target's folder
        joined with ``default_mtk_sheet_name``; the work folder when no
        target is chosen (M185 C)."""
        name = default_mtk_sheet_name(self._model)
        if self._target is not None:
            return self._target.parent / name
        return _work_dir() / name

    def sheet_path(self) -> Path | None:
        """The path the export button writes (chosen, or the default)."""
        if self._model is None:
            return None
        return self._sheet_path or self._default_sheet_path()

    def set_sheet_path(self, path: str | Path | None) -> Path | None:
        """Record an explicit MTK ICT sheet path (tests / callers)."""
        if path is None:
            self._sheet_path = None
            self._refresh_sheet_export()
            return None
        chosen = Path(path).expanduser().absolute()
        if chosen.suffix.lower() != ".xlsx":
            chosen = chosen.with_suffix(".xlsx")
        self._sheet_path = chosen
        self.edit_sheet.setText(str(chosen))
        return chosen

    def browse_sheet(self) -> bool:
        """``Browse…`` for the MTK ICT sheet: pick an ``.xlsx`` path."""
        if self._model is None:
            return False
        try:
            start = self._default_sheet_path()
        except Exception:          # noqa: BLE001 - never abort Browse
            start = _work_dir() / "MTK_ICT_sheet.xlsx"
        picked, _filter = QFileDialog.getSaveFileName(
            self, "Export MTK ICT Excel Sheet",
            str(start), "Excel (*.xlsx)")
        if not picked:
            return False
        return self.set_sheet_path(picked) is not None

    def _sheet_export_gate(self) -> tuple[bool, str]:
        """``(enabled, tooltip)`` for the MTK ICT sheet export (M185 C).

        Enabled only when the model validates AND the plan carries an ICT
        block.  The disabled tooltips are the exact operator strings.
        """
        if self._model is None:
            return False, ""
        errors = self.validation_errors()
        if errors:
            return False, "Fix the validation findings before exporting"
        design = self._model.get_params("design_input") or {}
        ict_block = str(design.get("ict_block_enabled", "true")).lower() \
            not in ("false", "0", "no")
        if not ict_block:
            return False, "no ICT block in this plan"
        return True, ""

    def _refresh_sheet_export(self) -> None:
        """M185 C: repaint the sheet path and gate the export button."""
        try:
            path = self._sheet_path or self._default_sheet_path()
            self.edit_sheet.setText(str(path))
        except Exception:            # noqa: BLE001 - never block the page
            self.edit_sheet.setText("")
        enabled, reason = self._sheet_export_gate()
        self.btn_sheet_export.setEnabled(enabled)
        if not enabled:
            self.btn_sheet_export.setToolTip(reason)
        else:
            self.btn_sheet_export.setToolTip("")

    def export_sheet_to(self, path) -> int:
        """Write the four-sheet workbook, report it and round-trip it
        (M185 C).  Returns the data-row count, or ``0`` on failure."""
        if self._model is None or path is None:
            return 0
        errors = self.validation_errors()
        if errors:
            QMessageBox.warning(self, "Cannot export", "\n".join(errors))
            return 0
        enabled, reason = self._sheet_export_gate()
        if not enabled:
            QMessageBox.warning(self, "Cannot export", reason)
            return 0
        try:
            rows = export_mtk_sheet(self._model, str(path))
        except (ValueError, OSError) as exc:
            QMessageBox.critical(self, "Export Failed", str(exc))
            return 0
        self.lbl_saved.setStyleSheet("")
        self.lbl_saved.setText(f"Exported: {path} ({rows} data rows)")
        self._append_round_trip(path)
        return rows

    def _append_round_trip(self, path) -> None:
        """Re-import the exported sheet and report the Route C round trip."""
        from mtkgui.ict.netparse.route_c import parse_mtk_sheet
        try:
            result = parse_mtk_sheet(str(path))
        except ValueError as exc:
            self.lbl_saved.setStyleSheet(
                f"color: {gui_theme_color('warn')};")
            self.lbl_saved.setText(
                self.lbl_saved.text() + f"\nRoute C round-trip: {exc}")
            return
        nets = len(result.power) + len(result.clock) + len(result.gnd)
        if result.gate_ok:
            self.lbl_saved.setStyleSheet("")
            self.lbl_saved.setText(
                self.lbl_saved.text()
                + f"\nRoute C round-trip: re-imported OK · {nets} nets")
        else:
            self.lbl_saved.setStyleSheet(
                f"color: {gui_theme_color('warn')};")
            self.lbl_saved.setText(
                self.lbl_saved.text()
                + f"\nRoute C round-trip: {result.gate_error}")

    def export_sheet_dialog(self) -> None:
        """The node 07 export entry from ``File ▸ Excel`` (rule R14a).

        Keeps its file picker for the main-window menu, then delegates to
        :meth:`export_sheet_to`.
        """
        if self._model is None:
            return
        errors = self.validation_errors()
        if errors:
            QMessageBox.warning(self, "Cannot export", "\n".join(errors))
            return
        enabled, reason = self._sheet_export_gate()
        if not enabled:
            QMessageBox.warning(self, "Cannot export", reason)
            return
        try:
            default_name = default_mtk_sheet_name(self._model)
        except Exception:          # noqa: BLE001 - never abort the dialog
            default_name = "MTK_ICT_sheet.xlsx"
        start = self._sheet_path
        if start is None:
            start = _work_dir() / default_name
        picked, _filter = QFileDialog.getSaveFileName(
            self, "Export MTK ICT Excel Sheet",
            str(start), "Excel (*.xlsx)")
        if not picked:
            return
        self.set_sheet_path(picked)
        self.export_sheet_to(self.sheet_path())
