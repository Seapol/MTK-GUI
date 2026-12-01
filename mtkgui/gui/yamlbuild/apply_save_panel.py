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
    """The project folder a Draft is written into (Core ID tree)."""
    design = model.get_params("design_input") or {}
    core = str(design.get("product_id") or "").strip()
    if not core:
        raise ValueError(
            "Design Input must provide the Core ID before saving")
    return steps_v2.ensure_project_tree(core)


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
            archive_copy(written, _work_dir(), self._model.project_key())
        except OSError as exc:
            self.lbl_saved.setStyleSheet(
                f"color: {gui_theme_color('bad')};")
            self.lbl_saved.setText(f"Write failed: {exc}")
            return False, str(exc)
        self.lbl_saved.setStyleSheet("")
        self.lbl_saved.setText(f"Saves to {written}")
        self.content_changed.emit()
        return True, str(written)

    # ------------------------------------------------------------- export
    def export_sheet_dialog(self) -> None:
        """The node 07 export entry (only reachable from ``File ▸ Excel``).

        One implementation for the menu action (rule R14a): validate,
        pick the R16 default filename, write the fresh four-sheet
        workbook.
        """
        if self._model is None:
            return
        errors = list(self._model.validate_all())
        if errors:
            QMessageBox.warning(self, "Cannot export", "\n".join(errors))
            return
        try:
            default_name = default_mtk_sheet_name(self._model)
        except Exception:          # noqa: BLE001 - never abort the dialog
            default_name = "MTK_ICT_sheet.xlsx"
        picked, _filter = QFileDialog.getSaveFileName(
            self, "Export MTK ICT Excel Sheet",
            str(_work_dir() / default_name), "Excel (*.xlsx)")
        if not picked:
            return
        path = Path(picked)
        if path.suffix.lower() != ".xlsx":
            path = path.with_suffix(".xlsx")
        try:
            rows = export_mtk_sheet(self._model, str(path))
        except (ValueError, OSError) as exc:
            QMessageBox.critical(self, "Export Failed", str(exc))
            return
        self.lbl_saved.setStyleSheet("")
        self.lbl_saved.setText(f"Exported: {path} ({rows} data rows)")
