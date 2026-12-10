# -*- coding: utf-8 -*-
"""Node 07 "Apply & Save": the Yaml Build release gate.

Node 07 is not a seventh lock.  It is the read-only confirmation desk
for nodes 01-06 plus the single release action:

* every node the plan scope requires (01/04 always, 02/05 for ICT,
  03/06 for FCT) must be locked - that lock means "this node already
  ran its own checks against the current data", so 07 never re-runs a
  panel validation;
* Node 07 itself has three states - ``EMPTY`` (nothing filled yet),
  ``UNRELEASED`` (content exists but the gates are not met) and
  ``RELEASED`` (all required nodes locked, the model validates and the
  release file was written / loaded);
* the release file is a formal artifact (``plan.kind: release``, no
  ``Draft`` anywhere), written through the wizard's release button.

The MTK ICT sheet export is a post-release action: only a released plan
may be exported, and its edits are limited to preset values and limits -
the structure and the net rows must match what the release wrote.
"""

from __future__ import annotations

from pathlib import Path

import yaml
from PySide6.QtCore import Qt, Signal
from PySide6.QtWidgets import (
    QFileDialog,
    QGridLayout,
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
    SCOPE_LABEL,
    archive_copy,
    build_plan_document,
    plan_filename,
    plan_scope,
    release_required_keys,
    write_plan_document,
)

#: shown instead of the file name while Design Input is incomplete
NO_TARGET = "…"

#: M170 §2: the Browse control geometry
BROWSE_SIZE = (110, 32)

#: the three release states (Node 07 has no lock of its own)
STATE_EMPTY = "empty"
STATE_UNRELEASED = "unreleased"
STATE_RELEASED = "released"

_STATE_TEXT = {
    STATE_EMPTY: "EMPTY",
    STATE_UNRELEASED: "UNRELEASED",
    STATE_RELEASED: "RELEASED",
}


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
    """Node 07: upstream confirmation, release preview and the release file."""

    #: emitted when the project content was written (previews refresh)
    content_changed = Signal()
    #: emitted by the post-release ``Go to Test Workflow`` button
    test_workflow_requested = Signal(str)

    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self._model = None
        self._target: Path | None = None
        self._sheet_path: Path | None = None
        self._row_status: dict[str, QLabel] = {}
        root = QVBoxLayout(self)
        root.setContentsMargins(0, 0, 0, 0)

        body = QHBoxLayout()
        body.setContentsMargins(0, 0, 0, 0)

        # ------------------------------------------------ left: upstream
        upstream = QWidget()
        upstream.setObjectName("node07Upstream")
        upstream.setMinimumWidth(320)
        upstream.setMaximumWidth(360)
        up = QVBoxLayout(upstream)
        up.setContentsMargins(0, 0, 12, 0)
        head = QLabel("UPSTREAM VALIDATION")
        head.setObjectName("muted")
        up.addWidget(head)
        self.lbl_scope = QLabel("Plan scope: …")
        self.lbl_scope.setObjectName("node07Scope")
        up.addWidget(self.lbl_scope)
        grid = QGridLayout()
        grid.setContentsMargins(0, 4, 0, 4)
        grid.setHorizontalSpacing(8)
        grid.setVerticalSpacing(4)
        for row, key in enumerate(steps_v2.STEP_KEYS[:-1]):
            name = QLabel(f"{steps_v2.step_number(key):02d} · "
                          f"{steps_v2.STEP_BY_KEY[key].title}")
            name.setObjectName("node07NodeName")
            status = QLabel("…")
            status.setObjectName(f"node07State_{key}")
            status.setAlignment(Qt.AlignRight | Qt.AlignVCenter)
            status.setMinimumWidth(118)
            grid.addWidget(name, row, 0)
            grid.addWidget(status, row, 1)
            self._row_status[key] = status
        grid.setColumnStretch(0, 1)
        up.addLayout(grid)
        self.lbl_summary = QLabel("")
        self.lbl_summary.setObjectName("node07Summary")
        self.lbl_summary.setWordWrap(True)
        up.addWidget(self.lbl_summary)
        up.addStretch(1)
        body.addWidget(upstream)

        # ------------------------------------------------ right: release
        right = QVBoxLayout()
        right.setContentsMargins(0, 0, 0, 0)
        right.addWidget(QLabel("Release YAML preview (read-only):"))
        self.preview = QPlainTextEdit()
        self.preview.setReadOnly(True)
        self.preview.setObjectName("apply_save_preview")
        self.preview.setPlainText(
            yaml.safe_dump({}, sort_keys=False, allow_unicode=True))
        right.addWidget(self.preview, 1)

        rev_row = QHBoxLayout()
        rev_row.addWidget(QLabel("Release revision:"))
        self.edit_revision = QLineEdit()
        self.edit_revision.setObjectName("node07Revision")
        self.edit_revision.setMaximumWidth(120)
        self.edit_revision.setPlaceholderText("1.0.0")
        self.edit_revision.editingFinished.connect(self._apply_revision)
        rev_row.addWidget(self.edit_revision)
        rev_row.addStretch(1)
        right.addLayout(rev_row)

        target_row = QHBoxLayout()
        target_row.addWidget(QLabel("Release file:"))
        self.edit_target = QLineEdit()
        self.edit_target.setReadOnly(True)
        self.edit_target.setPlaceholderText(NO_TARGET)
        target_row.addWidget(self.edit_target, 1)
        self.btn_browse = QPushButton("Browse…")
        self.btn_browse.setMinimumSize(*BROWSE_SIZE)
        self.btn_browse.setToolTip(
            "Choose where the release YAML is written (directory + name)")
        self.btn_browse.clicked.connect(self.browse_target)
        target_row.addWidget(self.btn_browse)
        right.addLayout(target_row)

        sheet_box = QVBoxLayout()
        sheet_box.addWidget(QLabel("MTK ICT sheet (after release only)"))
        sheet_row = QHBoxLayout()
        self.edit_sheet = QLineEdit()
        self.edit_sheet.setReadOnly(True)
        self.edit_sheet.setObjectName("node07SheetPath")
        self.edit_sheet.setPlaceholderText("MTK_ICT_<Core>_<Part>_<hw>_rev.xlsx")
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
        right.addLayout(sheet_box)

        self.lbl_saved = QLabel("")
        self.lbl_saved.setWordWrap(True)
        self.lbl_saved.setProperty("tone", "muted")
        right.addWidget(self.lbl_saved)
        body.addLayout(right, 1)
        root.addLayout(body, 1)

        state_row = QHBoxLayout()
        self.lbl_state = QLabel(_STATE_TEXT[STATE_EMPTY])
        self.lbl_state.setObjectName("node07ReleaseState")
        state_row.addWidget(self.lbl_state)
        self.lbl_status = QLabel("Validation: …")
        self.lbl_status.setObjectName("apply_save_status")
        state_row.addWidget(self.lbl_status, 1)
        self.btn_go_test = QPushButton("Go to Test Workflow  →")
        self.btn_go_test.setObjectName("node07GoTestWorkflow")
        self.btn_go_test.setToolTip(
            "Load the just-released YAML into Test Workflow and switch "
            "to that page")
        self.btn_go_test.clicked.connect(self._emit_test_workflow)
        state_row.addWidget(self.btn_go_test)
        root.addLayout(state_row)

        self.lbl_errors = QLabel("")
        self.lbl_errors.setWordWrap(True)
        self.lbl_errors.setProperty("tone", "warn")
        root.addWidget(self.lbl_errors)

        #: M172: the SPF / BOM reconciliation counts (advisory only -
        #: they never block the release)
        self.lbl_spf_report = QLabel("")
        self.lbl_spf_report.setObjectName("muted")
        self.lbl_spf_report.setWordWrap(True)
        root.addWidget(self.lbl_spf_report)

    # ------------------------------------------------------------ binding
    def set_values(self, model) -> None:
        """Bind the model and paint the current release view."""
        self._model = model
        self.refresh()

    def values(self) -> dict:
        """No editable module parameters - 07 only confirms and releases."""
        return {}

    # ------------------------------------------------------ upstream gate
    def required_keys(self) -> tuple[str, ...]:
        """The upstream node keys this plan must have locked."""
        if self._model is None:
            return ()
        return release_required_keys(self._model)

    def scope(self) -> str:
        """``full`` / ``ict`` / ``fct`` derived from Design Input."""
        if self._model is None:
            return "none"
        return plan_scope(self._model)

    def skipped_keys(self) -> tuple[str, ...]:
        """The nodes this plan scope does not use."""
        required = set(self.required_keys())
        return tuple(k for k in steps_v2.STEP_KEYS[:-1]
                     if k not in required)

    def upstream_errors(self) -> list[str]:
        """One error per required node that is not locked."""
        errors: list[str] = []
        for key in self.required_keys():
            if not self._model.is_locked(key):
                errors.append(
                    f"{steps_v2.step_label(key)} is not locked - "
                    "open it, check it and lock it there")
        return errors

    def validation_errors(self) -> list[str]:
        """The blocking release findings (empty = the release may run)."""
        if self._model is None:
            return ["no model bound"]
        errors = list(self.upstream_errors())
        errors.extend(self._model.validate_all())
        errors.extend(f"required module disabled: {title}"
                      for title in self._model.missing_required_modules())
        try:
            plan_filename(self._model, "release")
        except ValueError as exc:
            errors.append(str(exc))
        return list(dict.fromkeys(errors))

    def validate(self) -> tuple[bool, str]:
        """The release stage 1: the same rules the release button uses."""
        errors = self.validation_errors()
        if errors:
            return False, "\n".join(errors)
        return True, ""

    # ------------------------------------------------------- release state
    def release_state(self) -> str:
        """``empty`` / ``unreleased`` / ``released`` (Node 07's tri-state)."""
        if self._model is None:
            return STATE_EMPTY
        required = self.required_keys()
        if not required:
            return STATE_UNRELEASED
        if not any(self._model.module_has_content(key) for key in required):
            return STATE_EMPTY
        if not all(self._model.is_locked(key) for key in required):
            return STATE_UNRELEASED
        if self.validation_errors():
            return STATE_UNRELEASED
        if not self._model.is_released():
            return STATE_UNRELEASED
        return STATE_RELEASED

    def _state_text(self) -> str:
        state = self.release_state()
        text = _STATE_TEXT[state]
        if state == STATE_RELEASED:
            text = f"RELEASED · rev-{self._model.plan_version}"
        return text

    def state_text(self) -> str:
        """The release state as the operator sees it (``RELEASED · rev-x``)."""
        return self._state_text()

    # ------------------------------------------------------------- paint
    def refresh(self) -> None:
        """Repaint the upstream list, preview and release controls."""
        if self._model is None:
            return
        self._paint_upstream()
        try:
            text = yaml.safe_dump(
                build_plan_document(self._model, "release"),
                sort_keys=False, allow_unicode=True)
        except Exception as exc:      # noqa: BLE001 - never abort the page
            text = f"# preview unavailable: {exc}"
        self.preview.setPlainText(text)
        if not self.edit_revision.hasFocus():
            self.edit_revision.setText(self._model.plan_version)
        errors = self.validation_errors()
        if errors:
            self.lbl_status.setText(f"Validation: {len(errors)} error(s)")
            self.lbl_status.setStyleSheet(f"color: {gui_theme_color('bad')};")
            self.lbl_errors.setText("\n".join(errors))
        else:
            self.lbl_status.setText("Validation: OK")
            self.lbl_status.setStyleSheet(f"color: {gui_theme_color('ok')};")
            self.lbl_errors.setText("")
        self._paint_state()
        self._refresh_spf_report()
        self._refresh_sheet_export()
        if self._target is not None:
            self.edit_target.setText(str(self._target))
            return
        suggestion = self.suggested_target()
        if suggestion is not None:
            self.edit_target.setText(str(suggestion))
        else:
            self.edit_target.setText(NO_TARGET)

    def _paint_upstream(self) -> None:
        required = set(self.required_keys())
        for key, label in self._row_status.items():
            if key not in required:
                label.setText("SKIPPED")
                label.setProperty("tone", "muted")
            elif self._model.is_locked(key):
                label.setText("VALID · LOCKED")
                label.setProperty("tone", "ok")
            else:
                label.setText("NOT LOCKED")
                label.setProperty("tone", "warn")
            label.style().unpolish(label)
            label.style().polish(label)
        scope = self.scope()
        self.lbl_scope.setText(
            f"Plan scope: {SCOPE_LABEL.get(scope, scope)}  (from 01)")
        locked = sum(1 for k in required if self._model.is_locked(k))
        if required:
            self.lbl_summary.setText(
                f"{locked} / {len(required)} required nodes valid + locked")
        else:
            self.lbl_summary.setText("No plan scope - enable ICT or FCT in 01")

    def _paint_state(self) -> None:
        state = self.release_state()
        self.lbl_state.setText(self._state_text())
        tone = {STATE_EMPTY: "muted", STATE_UNRELEASED: "warn",
                STATE_RELEASED: "ok"}[state]
        self.lbl_state.setProperty("tone", tone)
        self.lbl_state.style().unpolish(self.lbl_state)
        self.lbl_state.style().polish(self.lbl_state)
        self.btn_go_test.setVisible(state == STATE_RELEASED)
        self.btn_go_test.setEnabled(state == STATE_RELEASED)

    def _refresh_spf_report(self) -> None:
        """M172 §2.4: the SPF / BOM counts on the node-07 report.

        Advisory evidence only - these lines never block the release.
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
        # M174: the drawing-evidence warnings the wizard recorded
        for line in imported.get("spf_audit") or []:
            text = str(line or "").strip()
            if text and text not in lines:
                lines.append(text)
        self.lbl_spf_report.setText("\n".join(lines))

    def yaml_text(self) -> str:
        """The preview text (tests / diagnostics)."""
        return self.preview.toPlainText()

    # ----------------------------------------------------------- revision
    def _apply_revision(self) -> None:
        """Commit the operator's release revision into the model."""
        if self._model is None:
            return
        value = self.edit_revision.text().strip()
        if value == self._model.plan_version:
            return
        before = self._model.plan_version
        self._model.set_plan_version(value)
        if self._model.plan_version == value:
            self.refresh()
        else:
            self.edit_revision.setText(before)

    # ------------------------------------------------------------- target
    def target_path(self) -> Path | None:
        """The browsed deliverable path (None until Browse confirms)."""
        return self._target

    def suggested_target(self) -> Path | None:
        """The project folder's canonical release path (None if unknown)."""
        if self._model is None:
            return None
        try:
            return (default_out_dir(self._model)
                    / plan_filename(self._model, "release"))
        except (ValueError, OSError):
            return None

    def set_target(self, path: str | Path) -> Path:
        """Record the chosen target and show its absolute path (M170)."""
        target = target_for(path).expanduser().absolute()
        self._target = target
        self.edit_target.setText(str(target))
        self.lbl_saved.setStyleSheet("")
        self.lbl_saved.setText(f"Releases to {target}")
        # A newly chosen target changes the default sheet folder.  A
        # sheet path the operator chose explicitly stays untouched.
        self._refresh_sheet_export()
        return target

    def browse_target(self) -> bool:
        """``Browse…``: pick directory + file name; True when set."""
        if self._model is None:
            return False
        try:
            default_name = plan_filename(self._model, "release")
        except ValueError:
            default_name = "release.yaml"
        try:
            start = default_out_dir(self._model) / default_name
        except ValueError:
            start = _work_dir() / default_name
        picked, _selected = QFileDialog.getSaveFileName(
            self, "Release file", str(start), "YAML (*.yaml *.yml)")
        if not picked:
            return False
        self.set_target(target_for(picked))
        return True

    def write_target(self) -> tuple[bool, str]:
        """Release stage 2: validate, write the file atomically, archive.

        Returns ``(ok, written-path-as-text)``; the wizard reloads that
        path with :func:`mtkgui.gui.yamlbuild.publish.verify_plan_roundtrip`
        before it shows the release as complete.
        """
        if self._model is None:
            return False, "no model bound"
        errors = self.validation_errors()
        if errors:
            return False, "\n".join(errors)
        target = self._target
        if target is None:
            try:
                target = (default_out_dir(self._model)
                          / plan_filename(self._model, "release"))
            except (ValueError, OSError):
                target = _work_dir() / "release.yaml"
        target = target_for(target)
        if target.exists():
            answer = QMessageBox.question(
                self, "Release file exists",
                f"{target.name} already exists.\n\n"
                "Overwrite the same revision? Choose No to go back and "
                "raise the release revision instead.")
            if answer != QMessageBox.StandardButton.Yes:
                return False, (f"{target.name} already exists - "
                               "raise the release revision first")
        document = build_plan_document(self._model, "release")
        # Node 07 has no lock: a release records the upstream locks only
        locks = dict((document.get("yaml_build") or {}).get("locks") or {})
        locks.pop("apply_save", None)
        if locks:
            document["yaml_build"]["locks"] = locks
        else:
            (document.get("yaml_build") or {}).pop("locks", None)
        try:
            written = write_plan_document(document, target)
        except OSError as exc:
            self.lbl_saved.setStyleSheet(f"color: {gui_theme_color('bad')};")
            self.lbl_saved.setText(f"Write failed: {exc}")
            return False, str(exc)
        self._target = written
        self.edit_target.setText(str(written))
        # The archive is audit evidence, not the deliverable.  A failed
        # archive copy must not turn a successful release into a failure.
        archive_error = ""
        try:
            archive_copy(
                written,
                steps_v2.ensure_project_tree(self._model) / "exports", "")
        except OSError as exc:
            archive_error = str(exc)
        self._model.mark_released()
        self.lbl_saved.setStyleSheet(
            f"color: {gui_theme_color('warn')};" if archive_error else "")
        self.lbl_saved.setText(
            f"Released: {written}" if not archive_error else
            f"Released: {written}\nArchive copy failed: {archive_error}")
        self.refresh()
        self.content_changed.emit()
        return True, str(written)

    def _emit_test_workflow(self) -> None:
        """``Go to Test Workflow``: hand the release path to the shell."""
        if self._model is None or self.release_state() != STATE_RELEASED:
            return
        self.test_workflow_requested.emit(str(self._target or ""))

    # ------------------------------------------------------------- export
    def _default_sheet_path(self) -> Path:
        """The default MTK ICT sheet path next to the release file."""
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
        """``(enabled, tooltip)`` for the MTK ICT sheet export.

        Only a released plan may be exported: the sheet must describe a
        validated, locked plan, otherwise the exported limits would be
        as unfinished as the YAML behind them.
        """
        if self._model is None:
            return False, ""
        if self.release_state() != STATE_RELEASED:
            return False, "Release the plan in 07 before exporting the sheet"
        errors = list(self._model.validate_all())
        if errors:
            return False, "Fix the validation findings before exporting"
        design = self._model.get_params("design_input") or {}
        ict_block = str(design.get("ict_block_enabled", "true")).lower() \
            not in ("false", "0", "no")
        if not ict_block:
            return False, "no ICT block in this plan"
        return True, ""

    def _refresh_sheet_export(self) -> None:
        """Repaint the sheet path and gate the export button."""
        try:
            path = self._sheet_path or self._default_sheet_path()
            self.edit_sheet.setText(str(path))
        except Exception:            # noqa: BLE001 - never block the page
            self.edit_sheet.setText("")
        enabled, reason = self._sheet_export_gate()
        self.btn_sheet_export.setEnabled(enabled)
        self.btn_sheet_browse.setEnabled(enabled)
        self.btn_sheet_export.setToolTip(reason if not enabled else "")

    def export_sheet_to(self, path) -> int:
        """Write the four-sheet workbook, report it and round-trip it.

        Returns the data-row count, or ``0`` on failure.
        """
        if self._model is None or path is None:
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
        """The node 07 export entry from ``File ▸ Excel`` (rule R14a)."""
        if self._model is None:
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
