# -*- coding: utf-8 -*-
"""v2-18: the seven-step Yaml Build wizard — flowchart + per-node dialogs.

The page hosts the seven steps of ``mtkgui/gui/yamlbuild/steps_v2.py``:
a horizontal flowchart (node 01 on the left, node 07 on the right) and
nothing else.  Clicking a node opens a modal dialog that hosts that node's
panel together with the node's own actions - ``Save Draft`` and, for every
node but the last, the route-neutral ``Lock & Next  ->``.  (M127: the page-level
``[Cancel] [Save Draft] [Next]`` footer and the in-page
``Export to Excel`` strip were removed; the workbook export lives in
``File > Export Config Workbook...``.)

Routing, greying and the project tree / draft hook come from
``steps_v2`` (Qt-free, tested separately).  This widget is the thin Qt
skin over that state — it hosts the finished panels unchanged (re-parented
into a hidden host so ``findChildren`` and ``self._panels`` keep working).
"""

from __future__ import annotations

import copy
from pathlib import Path

from PySide6.QtCore import QPointF, QRectF, QSize, Qt, QTimer, Signal
from PySide6.QtGui import QColor, QFontMetrics, QIcon, QPainter, QPen, QPixmap
from PySide6.QtWidgets import (
    QApplication,
    QDialog,
    QDialogButtonBox,
    QFrame,
    QHBoxLayout,
    QLabel,
    QMessageBox,
    QPushButton,
    QScrollArea,
    QSizePolicy,
    QVBoxLayout,
    QWidget,
)

from mtkgui.gui.yamlbuild import model as model_module
from mtkgui.gui.yamlbuild.model import YamlBuildModel
from mtkgui.gui.yamlbuild import steps_v2 as sv
from mtkgui.gui.yamlbuild import flow_view
from mtkgui.gui.dialog_sizing import enable_dialog_controls

#: object name of the footer padlock (M154) - the button carries no text any
#: more, so tests and QSS address it by name.
LOCK_BUTTON_NAME = "nodeLockButton"

#: M156: footer helpers - one node backwards, and this node's own step page.
BACK_BUTTON_NAME = "nodeBackButton"
HELP_BUTTON_NAME = "nodeHelpButton"


class LockHintLabel(QLabel):
    """M254a: the one-line "lock the prerequisite first" banner.

    It replaces the long paragraph that used to push the node panel below
    the fold: a single bold line, elided instead of wrapped, tinted by the
    ``tone="warning"`` + ``role="lockHint"`` QSS rules.
    """

    def __init__(self, text: str, parent=None):
        super().__init__(parent)
        self._full_text = text
        self.setWordWrap(False)
        self.setToolTip(text)
        self.setSizePolicy(QSizePolicy.Policy.Ignored,
                           QSizePolicy.Policy.Fixed)
        self.setProperty("tone", "warning")
        self.setProperty("role", "lockHint")
        self.setText(text)

    def full_text(self) -> str:
        return self._full_text

    def resizeEvent(self, event):  # noqa: N802 - Qt naming
        super().resizeEvent(event)
        width = max(0, self.contentsRect().width())
        elided = QFontMetrics(self.font()).elidedText(
            self._full_text, Qt.TextElideMode.ElideRight, width)
        if elided != self.text():
            self.setText(elided)


def lock_icon(locked: bool, color: str = "#ffffff", size: int = 20) -> QIcon:
    """A padlock drawn from vectors: closed when locked, shackle tilted open
    when not.  Drawn rather than typed - an emoji renders differently on
    every platform (or not at all on an offscreen bench) and cannot show
    which of the two states the node is in."""
    icon = QIcon()
    for scale in (1, 2):
        pixels = QPixmap(size * scale, size * scale)
        pixels.fill(Qt.GlobalColor.transparent)
        pixels.setDevicePixelRatio(scale)
        painter = QPainter(pixels)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        s = size * scale
        pen = QPen(QColor(color))
        pen.setWidthF(max(1.0, s / 9.0))
        pen.setCapStyle(Qt.PenCapStyle.RoundCap)
        pen.setJoinStyle(Qt.PenJoinStyle.RoundJoin)
        painter.setPen(pen)
        painter.setBrush(Qt.BrushStyle.NoBrush)

        # a solid body reads at 20 px where a hollow one turns into mush
        body_w, body_h = s * 0.54, s * 0.36
        body_x, body_y = (s - body_w) / 2, s * 0.52
        shackle_w = s * 0.38
        shackle_x = (s - shackle_w) / 2
        shackle_top = s * 0.10

        if not locked:
            # an open padlock is the same shackle swung up around its left
            # foot, so one set of coordinates serves both states; the lift
            # keeps the swung leg off the body outline
            painter.save()
            painter.translate(0, -s * 0.04)
            painter.translate(shackle_x, body_y)
            painter.rotate(-30.0)
            painter.translate(-shackle_x, -body_y)
        painter.drawArc(QRectF(shackle_x, shackle_top, shackle_w, shackle_w),
                        0, 180 * 16)
        painter.drawLine(QPointF(shackle_x, shackle_top + shackle_w / 2),
                         QPointF(shackle_x, body_y + s * 0.06))
        right_leg_end = body_y - s * 0.02 if not locked else body_y + s * 0.06
        painter.drawLine(QPointF(shackle_x + shackle_w,
                                 shackle_top + shackle_w / 2),
                         QPointF(shackle_x + shackle_w, right_leg_end))
        if not locked:
            painter.restore()

        painter.setBrush(QColor(color))
        painter.drawRoundedRect(QRectF(body_x, body_y, body_w, body_h),
                                s * 0.09, s * 0.09)
        painter.end()
        icon.addPixmap(pixels)
    return icon


def help_icon(color: str = "#ffffff", size: int = 20) -> QIcon:
    """A question mark drawn with the widget font, 1x and 2x.

    Drawn for the same reason as the padlock: the footer buttons are icon
    only, and a typed glyph would have to be an emoji to look right on
    every platform.  '?' is plain Latin, so the font paints it everywhere.
    """
    icon = QIcon()
    for scale in (1, 2):
        pixels = QPixmap(size * scale, size * scale)
        pixels.fill(Qt.GlobalColor.transparent)
        pixels.setDevicePixelRatio(scale)
        painter = QPainter(pixels)
        painter.setRenderHint(QPainter.RenderHint.TextAntialiasing)
        font = QApplication.font()
        font.setPixelSize(max(8, int(size * scale * 0.86)))
        font.setBold(True)
        painter.setFont(font)
        painter.setPen(QColor(color))
        painter.drawText(pixels.rect(), Qt.AlignmentFlag.AlignCenter, "?")
        painter.end()
        icon.addPixmap(pixels)
    return icon


def _parsed_nets_dict(state) -> dict:
    """The model's ``parsed_nets`` shape, derived from a ``V2ParseState``.

    Net names are emitted in table order (the ``rows`` order) and are not
    sorted or de-duplicated.  M167: ``net_details`` carries the per-net
    test point / nominal / limit text the node-04 tables seed from (the
    flat category lists stay the schema's single source of net names).
    M173: ``power`` / ``clock`` are the lookup node 04 consumes (test
    point + the workbook's impedance expectation) - ``net_details``
    stays for the older consumers.
    """
    from mtkgui.ict.netparse.model import (CATEGORY_GND, CATEGORY_OTHER,
                                           CATEGORY_POWER,
                                           CATEGORY_SE_CLOCK)

    def _clean(value) -> str:
        text = str(value or "").strip()
        return "" if text in ("", "—", "NA") else text

    power_rows = [r for r in state.rows if r.category == CATEGORY_POWER]
    clock_rows = [r for r in state.rows
                  if r.category == CATEGORY_SE_CLOCK]
    return {
        "route": state.route,
        "gate_ok": state.gate_ok,
        "gate_error": state.gate_error,
        "power_nets": [r.name for r in power_rows],
        "clock_nets": [r.name for r in clock_rows],
        "gnd_nets": [r.name for r in state.rows
                     if r.category == CATEGORY_GND],
        "other_nets": [r.name for r in state.rows
                       if r.category == CATEGORY_OTHER],
        # M198: the hand-off carries net name, test point and nominal
        # only; limits and impedance stay in node 05.
        "power": [{"net": r.name,
                   "test_point": _clean(r.test_point),
                   "power_in": _clean(getattr(r, "power_in", "")),
                   "nominal": _clean(r.nominal)}
                  for r in power_rows],
        "clock": [{"net": r.name, "test_point": _clean(r.test_point),
                   "nominal": _clean(r.nominal)}
                  for r in clock_rows],
        # M175 legacy slots stay readable; 02 writes POWER IN instead
        "primary_inputs": {
            str(int(r.primary_input)): r.name
            for r in state.rows
            if int(getattr(r, "primary_input", 0) or 0) in (1, 2, 3)},
        "net_details": {
            r.name: {"test_point": _clean(r.test_point),
                     "nominal": _clean(r.nominal),
                     "power_in": _clean(getattr(r, "power_in", "")),
                     "evidence": _clean(getattr(r, "evidence", "")),
                     "status": _clean(getattr(r, "status", "")),
                     "warnings": list(getattr(r, "warnings", []) or []),
                     "primary_input": int(
                         getattr(r, "primary_input", 0) or 0)}
            for r in state.rows},
    }


class _TestableNetRecord:
    """Adapter: one V2 net row in the record shape
    :func:`mtkgui.yaml_build_page.testable_net_entry` reads (M165).

    The v2 parse keeps flat rows (name / category / test point), the
    allocation schema expects a record with members / confidence /
    nominal - this carries one across without a second schema.
    """

    __slots__ = ("name", "members", "isolated", "confidence",
                 "active_drivers", "nominal")

    def __init__(self, row) -> None:
        self.name = row.name
        point = str(getattr(row, "test_point", "") or "")
        # M174: the NET member tokens win over the test-point fallback
        self.members = list(getattr(row, "members", None) or []) or (
            [] if point in ("", "NA", "—") else [point])
        self.isolated = None
        confidence = str(getattr(row, "confidence", "") or "")
        self.confidence = "" if confidence == "NA" else confidence
        self.active_drivers: list[str] = []
        nominal = str(getattr(row, "nominal", "") or "")
        self.nominal = "" if nominal == "NA" else nominal


class YamlBuildWizard(QWidget):
    """Seven-step shell: flowchart + per-node dialog + footer."""

    #: the operator pressed [Cancel] (the wizard stops; no file is deleted)
    cancelled = Signal()
    #: the FCT launcher step asked to open its external builder
    build_fct_requested = Signal()
    #: M158b: node 04's fixture / peripheral mirrors ask for the
    #: Equipment tab (re-emitted from the equipment panel)
    equipment_page_requested = Signal()
    #: M172: (level, message) Event-Log mirror for the node panels
    task_log = Signal(str, str)
    #: M272: the operator confirmed Discard Draft for the loaded draft
    #: (carries the draft file path; MainWindow deletes it and resets)
    discard_draft_requested = Signal(str)
    #: Node 07: the operator released and asked to run it (carries the
    #: release file path)
    test_workflow_requested = Signal(str)

    @property
    def equipment_provider(self):
        """Callable returning the current project Equipment node."""
        return self._equipment_provider

    @equipment_provider.setter
    def equipment_provider(self, provider) -> None:
        """Late-bind the provider into the already-built node 04 panel."""
        self._equipment_provider = provider
        panel = getattr(self, "_panels", {}).get("equipment")
        if panel is not None:
            panel.equipment_provider = provider

    @property
    def virtual_mode(self) -> bool:
        """M197: Virtual login makes node 04 answer all instruments available."""
        return bool(getattr(self, "_virtual_mode", False))

    @virtual_mode.setter
    def virtual_mode(self, virtual: bool) -> None:
        self._virtual_mode = bool(virtual)
        panel = getattr(self, "_panels", {}).get("equipment")
        if panel is not None:
            panel.set_virtual_mode(self._virtual_mode)

    def set_virtual_mode(self, virtual: bool) -> None:
        """Explicit setter used by the main window after login."""
        self.virtual_mode = bool(virtual)

    @property
    def station_provider(self):
        """M188 C: callable returning the full station dict, or None."""
        return self._station_provider

    @station_provider.setter
    def station_provider(self, provider) -> None:
        """Late-bind the station source into the node 04 panel (no second
        station file path)."""
        self._station_provider = provider
        panel = getattr(self, "_panels", {}).get("equipment")
        if panel is not None:
            panel.station_provider = provider

    @property
    def capture_buffer(self):
        """M159: the application CaptureBuffer wired by the main window."""
        return getattr(self, "_capture_buffer", None)

    @capture_buffer.setter
    def capture_buffer(self, buffer) -> None:
        """Late-bind the buffer into the already-built node 06 panel."""
        self._capture_buffer = buffer
        panel = getattr(self, "_panels", {}).get("build_fct")
        if panel is not None:
            panel.set_capture_buffer(buffer)

    def set_console_channels_provider(self, provider) -> None:
        """Late-bind the Console channel provider into the node 06 panel."""
        self.console_channels_provider = provider
        panel = getattr(self, "_panels", {}).get("build_fct")
        if panel is not None:
            panel.set_console_channels(self._console_channels())

    def _console_channels(self) -> list:
        """The configured channel payload, or [] when no provider is wired."""
        provider = self.console_channels_provider
        if not callable(provider):
            return []
        try:
            return list(provider() or [])
        except Exception:                     # noqa: BLE001 - never crash
            return []

    def __init__(self, model: YamlBuildModel | None = None,
                 parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.model = model or YamlBuildModel()
        # v2-16 B: the Custom snippet page writes through to the
        # project YAML (yaml_build.command_snippets) via this binding.
        from mtkgui.gui.yamlbuild.command_snippet_helper import bind_model
        bind_model(self.model)
        self.current: str = "design_input"
        # M187: the wizard's visited set is a mirror of the model's, so a
        # resumed draft restores which nodes were already visited.
        self.visited: set[str] = set(self.model.visited) or {"design_input"}
        self.tree_created: bool = False
        # M103: a live test run makes every node read-only (set by the
        # MainWindow's single _apply_yaml_guards()).
        self._run_active: bool = False
        # M156: the dialog that was closed by ``_back_node`` - its tail
        # must skip the model write.  Keyed by the dialog so a node
        # opened from Back still saves its own close normally.
        self._back_dialog: QDialog | None = None
        # M196: the node dialog currently in exec(), and the special
        # "open Equipment page" close path that must preserve memory.
        self._active_dialog: QDialog | None = None
        self._active_dialog_key = ""
        self._jump_to_equipment = False
        #: M158a: callable returning the current project Equipment node
        #: (``equipment:`` dict); wired by the main window.  None = the
        #: node-04 panel runs standalone (tests / layout audit).
        self.equipment_provider = None
        #: M187: zero-argument callable returning the station dict, or None
        self.station_provider = None
        #: M83: the Console panel's channel list for node 06's Channel
        #: combo (``None`` = standalone / tests: free-text channel).
        self.console_channels_provider = None
        #: M272: path of the YAML currently loaded (None/"" = no YAML).
        #: MainWindow calls ``set_project_path`` on load / close / save.
        self._loaded_project_path: str = ""
        self._draft_path_seen: str = ""
        self._draft_dismissed: bool = False
        #: M159: console capture buffer (None until the main window wires it)
        self._capture_buffer = None
        #: M175: the node-01 BOM library cache for the slot suggestions
        self._primary_bom_cache = None

        root = QVBoxLayout(self)
        root.setContentsMargins(0, 0, 0, 0)
        root.setSpacing(8)

        # hidden host that owns the seven panels (keeps ``self._panels``
        # and ``findChildren`` contracts working while the dialog re-parents)
        self._panel_host = QWidget(self)
        self._panel_host.setVisible(False)
        self._panel_host_lay = QVBoxLayout(self._panel_host)
        self._panel_host_lay.setContentsMargins(0, 0, 0, 0)

        # M251: page-level Help for the whole Yaml Build chapter; each node
        # window keeps its own ``?`` for the step page.
        # M272: the Handle Draft drop-down sits immediately right of Help.
        from mtkgui.gui.help_entry import help_entry
        from mtkgui.gui.yamlbuild.draft_actions import DraftActionsButton
        page_head = QHBoxLayout()
        page_head.setContentsMargins(0, 0, 0, 0)
        page_head.setSpacing(8)
        page_head.addStretch(1)
        (self.btn_help, self.help_progress,
         self._help_launcher) = help_entry(self, "yaml_build")
        page_head.addWidget(self.btn_help)
        self.draft_actions = DraftActionsButton(self)
        self.draft_actions.continue_requested.connect(self._continue_draft)
        self.draft_actions.discard_requested.connect(self._discard_draft)
        self.draft_actions.dismiss_requested.connect(self._dismiss_draft)
        page_head.addWidget(self.draft_actions)
        page_head.addWidget(self.help_progress)
        root.addLayout(page_head)

        # ------------------------------------------------ body: flowchart
        self.flow = flow_view.YamlBuildFlowView()
        self.flow.step_clicked.connect(self._open_step_dialog)
        root.addWidget(self.flow, 1)

        # build all seven panels (unchanged internals), parked in the host
        self._panels: dict[str, QWidget] = {}
        for step in sv.YAML_STEPS:
            panel = self._make_panel(step.key)
            self._panels[step.key] = panel
            self._panel_host_lay.addWidget(panel)

        # M127: the page carries the flowchart only - Cancel / Save Draft /
        # Next are node-window actions now (see _open_step_dialog).

        self._refresh()

    def _make_panel(self, key: str) -> QWidget:
        """Instantiate the real panel for a ``panel`` step."""
        if key == "design_input":
            from mtkgui.gui.yamlbuild.design_input_panel import \
                DesignInputPanel
            panel = DesignInputPanel()
            # v2-3e: node 01 reaches the model - load the persisted
            # design_input params, then write back on every change.
            panel.set_values(self.model.get_params("design_input") or {})
            panel.content_changed.connect(
                lambda: self.model.set_params("design_input",
                                              panel.values()))
            # M102: Route C parses on import here; the result is applied
            # to the model (nets + limits) immediately.
            panel.mtk_sheet_imported.connect(self._apply_route_c)
            # M172: the drawing ingest reaches the model (spf / spf_nets
            # / BOM diff / schematic-only nets) and the Event Log
            panel.spf_parsed.connect(self._apply_spf_import)
            panel.task_log.connect(self.task_log.emit)
            # keep the live panel for the route read of node 02
            self._design_panel = panel
            return panel
        if key == "parse_ict":
            from mtkgui.gui.yamlbuild.parse_nets_v2_panel import \
                ParseNetsV2Panel
            panel = ParseNetsV2Panel()
            # v2-4: Route B re-imports the ICT Excel recorded on node 01
            # (LOAD ONLY there); Route A is driven by an explicit parse.
            # M102: Route C reads the route from the LIVE node 01 values -
            # the model only sees node 01 after its first content change.
            design = self._design_values()
            route = str(design.get("ict_route") or "")
            panel.set_route_label(self._route_display(route))
            loaded = True
            if route == "excel":
                excel = str(design.get("ict_excel_file") or "").strip()
                if excel:
                    panel.load_route_b(excel)
            elif route == "mtk_sheet":
                mtk = str(design.get("ict_mtk_sheet_file") or "").strip()
                if mtk:
                    loaded, error = panel.load_route_c(mtk)
                    if not loaded:
                        panel.lbl_summary.setText(f"Parse failed: {error}")
            else:
                # M254b: Route A has no file to re-import - its netlist is
                # the one node 01 parsed and the model already holds.  The
                # panel is rebuilt empty on every open, so without this
                # restore the three tables came up empty AND the write-back
                # below then wiped the loaded ``parsed_nets``.  Restore
                # happens before ``content_changed`` is connected: a
                # restore is display-only and must not re-dirty the model.
                parsed = self.model.get_parsed_nets() or {}
                if any(parsed.get(field) for field in
                       ("power_nets", "clock_nets", "gnd_nets",
                        "other_nets")):
                    from mtkgui.gui.yamlbuild.parse_nets_v2 import \
                        parse_state_from_parsed_nets
                    panel.set_state(parse_state_from_parsed_nets(parsed))
            # M163-D1: the Parse button follows the route node 01 records
            # (files / excel / mtk_sheet) instead of always running Route A
            panel.parse_requested.connect(
                lambda: self._dispatch_parse(panel))
            # v2-12a B: node 02 writes the parsed nets back to the model,
            # and seeds it once so a Route B import is persisted immediately
            # (not only on the next category edit).
            panel.content_changed.connect(
                lambda: self.model.set_parsed_nets(
                    _parsed_nets_dict(panel.state())))
            # M172: the SPF check reports to the Event Log, and its
            # override re-runs the check + the allocation tags
            panel.task_log.connect(self.task_log.emit)
            panel.set_spf_override(
                bool(self.model.imported.get("spf_check_override")))
            panel.spf_override_changed.connect(
                lambda checked, p=panel: self._on_spf_override(p, checked))
            if loaded:
                # an unreadable file must never wipe the applied nets
                # M175: a loaded project re-applies its declarations
                self._keep_primary_inputs(panel)
                self.model.set_parsed_nets(
                    _parsed_nets_dict(panel.state()))
            return panel
        if key == "firmware":
            from mtkgui.gui.yamlbuild.firmware_panel import \
                FirmwareConfigPanel
            panel = FirmwareConfigPanel()
            # v2-5: node 03 reaches the model - load the persisted
            # firmware config, then write back on every change.
            panel.set_values(self.model.get_firmware_config())
            panel.content_changed.connect(
                lambda: self.model.set_firmware_config(panel.values()))
            return panel
        if key == "equipment":
            from mtkgui.gui.yamlbuild.station_panel import \
                StationResourcePanel
            panel = StationResourcePanel(
                equipment_provider=self.equipment_provider)
            panel.equipment_page_requested.connect(
                self._on_equipment_page_request)
            # v2-10: node 04 reaches the model - load the persisted
            # equipment config, then write back on every change.
            panel.set_values(self.model.get_station_resource())
            panel.set_virtual_mode(self.virtual_mode)
            # M164: node 04 consumes node 02's parsed nets (power / clock /
            # rails + deterministic channel allocation) on open
            # M171: node 02's nets + the BOM library reach node 04 -
            # hand both over before the rows seed
            # M172: the text-SPF member list + pin types strengthen the
            # input-rail evidence
            panel.set_power_input_context(
                self.model.imported.get("testable_nets") or {},
                str(self._design_values().get("bom_file") or ""),
                self.model.imported.get("spf") or {},
                self.model.imported.get("net_members") or {})
            # M179: grey the prompt whose block node 01 disabled
            panel.set_flow_flags(self.ict_on(), self.fct_on())
            panel.apply_parsed_nets(self.model.get_parsed_nets())
            self.model.set_station_resource(panel.values())
            panel.content_changed.connect(
                lambda: self.model.set_station_resource(panel.values()))
            return panel
        if key == "build_ict":
            from mtkgui.gui.yamlbuild.ict_sequence_v2_panel import \
                BuildIctSequencePanel
            panel = BuildIctSequencePanel()
            saved = self.model.get_ict_test_cases()
            # M262: a loaded release carries its authored sequence -
            # show those exact rows (no regenerate, no content_changed)
            # instead of re-deriving them from station resources.  Only
            # a fresh wizard seeds from node 04.
            if saved:
                from mtkgui.gui.yamlbuild.ict_sequence_v2 import \
                    parse_sequence
                panel.set_sequence(parse_sequence(saved))
                self._seed_build_ict(panel, generate=False)
            else:
                self._seed_build_ict(panel)
            # v2-11b B: node 05 writes the engine-shape sequence back to
            # the model, and seeds it once so a save before any edit
            # already carries the generated sequence.
            panel.content_changed.connect(
                lambda: self.model.set_ict_test_cases(
                    panel.engine_cases(self.model.get_station_resource())))
            if not saved:
                self.model.set_ict_test_cases(
                    panel.engine_cases(self.model.get_station_resource()))
            return panel
        if key == "build_fct":
            from mtkgui.gui.yamlbuild.fct_build import (
                from_project_fct_cases,
                to_project_fct_cases,
            )
            from mtkgui.gui.yamlbuild.fct_sequence_v2_panel import (
                BuildFctSequencePanel)
            panel = BuildFctSequencePanel()
            # M159: Import from Console capture + the dut_type hint
            panel.set_capture_buffer(self.capture_buffer)
            panel.set_dut_type(self._fct_dut_type())
            # M83: the console channel keys become a pick list; a
            # standalone panel keeps the free-text editable combo.
            panel.set_console_channels(self._console_channels())
            # M200: static run variables come from the current
            # Equipment node; the panel shows them read-only.
            equipment = {}
            provider = getattr(self, "equipment_provider", None)
            if callable(provider):
                try:
                    equipment = dict(provider() or {})
                except Exception:             # noqa: BLE001 - standalone
                    equipment = {}
            panel.set_station_equipment(equipment)
            # v2-13 D: node 06 seeds from the model's FCT cases and writes
            # back on every change.
            cases = self.model.get_fct_test_cases()
            panel.set_sequence(from_project_fct_cases(cases))
            # M198: after the stored cases load, node 03's items seed a
            # fresh sequence in list order (03 is the source of truth).
            panel.set_firmware_items(
                (self.model.get_firmware_config() or {}).get("items") or [])
            # M179: node 06 recomputes its power steps on every entry -
            # GoStop per FCT prompt line at the head, PSU On / Off (or
            # the power-off prompts) around the spine
            self._seed_build_fct(panel)
            panel.content_changed.connect(
                lambda: self.model.set_fct_sequence_cases(
                    to_project_fct_cases(panel.sequence())))
            # M176: the generated power steps stay in the panel until the
            # project actually carries a node-06 sequence - seeding an
            # empty / legacy-yaml-only project would make the stored list
            # win over fct_test_config_yaml at save time (M160 rule) and
            # silently drop its rows.
            if cases:
                self.model.set_fct_sequence_cases(
                    to_project_fct_cases(panel.sequence()))
            # The v1 sequence editor is gone from Node 06: the table on
            # the left is the single source of truth and edits are
            # written back through content_changed above.
            return panel
        if key == "apply_save":
            from mtkgui.gui.yamlbuild.apply_save_panel import ApplySavePanel
            panel = ApplySavePanel()
            # v2-17: node 07 previews the release from the same model and
            # writes it through the shared publish helpers.
            panel.set_values(self.model)
            panel.content_changed.connect(panel.refresh)
            panel.test_workflow_requested.connect(
                self.test_workflow_requested.emit)
            return panel
        label = QLabel(sv.PLACEHOLDER_TEXT)
        return label

    def _fct_dut_type(self) -> str:
        """The project's FCT DUT kind (node 06 recommendation source).

        Read from the model's ``fct_build`` parameters (the v1
        ``fct_steps_yaml`` document carried through the shared model);
        a missing / malformed document means the ``linux`` default.
        """
        params = self.model.get_params("fct_build") or {}
        text = str(params.get("fct_steps_yaml") or "")
        if not text.strip():
            return "linux"
        try:
            import yaml
            node = yaml.safe_load(text) or {}
            fct = (node.get("fct") or {}) if isinstance(node, dict) else {}
            return str(fct.get("dut_type") or "linux")
        except Exception:                     # noqa: BLE001 - legacy YAML
            return "linux"

    def _product_line(self) -> str:
        """One line naming the project a node window edits (M140)."""
        if not self.model.is_locked("design_input"):
            return ""
        design = self._design_values()
        parts = [
            f"Project {str(design.get('part_number') or '-')}",
            f"Core {str(design.get('product_id') or '-')}",
            f"SW {str(design.get('sw_version') or '-')}",
            f"HW {str(design.get('hw_version') or '-')}",
            f"Batch {str(design.get('batch') or '-')}",
        ]
        return " · ".join(parts)

    def _refresh_equipment_nets(self) -> None:
        """Push a fresh node-02 parse into an already built node 04 (M164).

        Re-parsing must replace the rows, not append.  When node 02's
        signature is unchanged, operator channels for surviving nets are
        kept; a changed signature discards the downstream rows and
        re-runs the channel/rail allocation.  A not-yet-built panel picks
        the parse up when it is opened.
        """
        panel = self._panels.get("equipment")
        apply_nets = getattr(panel, "apply_parsed_nets", None)
        if not callable(apply_nets):
            return
        # persisted operator choices first (channel / limits / check run),
        # then the parsed nets fill the rows and their defaults
        panel.set_values(self.model.get_station_resource())
        # M171: refresh node 04's net / BOM sources
        context = getattr(panel, "set_power_input_context", None)
        if callable(context):
            context(self.model.imported.get("testable_nets") or {},
                    str(self._design_values().get("bom_file") or ""),
                    self.model.imported.get("spf") or {},
                    self.model.imported.get("net_members") or {})
        flags = getattr(panel, "set_flow_flags", None)
        if callable(flags):
            flags(self.ict_on(), self.fct_on())
        apply_nets(self.model.get_parsed_nets())
        self.model.set_station_resource(panel.values())

    #: V2 net category -> the Channel Allocation ``testable_nets``
    #: category (GND has no ICT channel row and is skipped)
    _ALLOCATION_CATEGORY = {"Power": "Power", "SE Clock": "Clock",
                            "Other": "GPIO"}

    def _sync_allocation_nets(self, state, auto_generated=None) -> None:
        """Feed the Channel Allocation tables from the node-02 parse (M165).

        Written through the SAME ``imported["testable_nets"]`` schema the
        v1 parse page produces (one entry per net, built by
        :func:`mtkgui.yaml_build_page.testable_net_entry`), so
        ``refresh_from_model`` / ``auto_allocate`` fill the three pools.
        Only successful parses call this - a failed one never wipes the
        previous nets (M102 rule).

        M172: a net the SPF drawing does not carry is tagged
        ``auto_generated`` (Do Not Test) unless the operator overrode it.
        M174: the NET member tokens fill what the row does not carry, so
        node 04's input-rail ranking sees the inlet pins, not the test
        point alone.
        """
        from mtkgui.yaml_build_page import testable_net_entry

        auto = {str(name) for name in (auto_generated or ())}
        net_members = self._net_member_map()
        testable: dict = {}
        for row in getattr(state, "rows", None) or []:
            category = self._ALLOCATION_CATEGORY.get(
                str(getattr(row, "category", "")))
            if category is None:
                continue
            record = _TestableNetRecord(row)
            # row members > NET tokens > the test-point fallback
            record.members = (list(getattr(row, "members", None) or [])
                              or list(net_members.get(row.name) or [])
                              or record.members)
            testable[row.name] = testable_net_entry(
                record, category, auto_generated=row.name in auto)
        self.model.imported["testable_nets"] = testable

    # ------------------------------------------------------ M172 SPF flow
    def _apply_spf_import(self, payload) -> None:
        """Copy node 01's drawing ingest into the model (M172).

        The payload is the single ingest result: the parsed drawing (or
        the PDF name index), the NET names it knows, the BOM
        reconciliation and the schematic-only nets.  A route switch
        clears them again.
        """
        payload = payload or {}
        keys = ("spf", "spf_nets", "spf_bom_diff", "spf_net_only")
        if payload.get("cleared") or not payload.get("spf"):
            for key in keys:
                self.model.imported.pop(key, None)
            return
        self.model.imported["spf"] = dict(payload.get("spf") or {})
        self.model.imported["spf_nets"] = set(
            payload.get("spf_nets") or [])
        self.model.imported["spf_bom_diff"] = dict(
            payload.get("spf_bom_diff") or {})
        self.model.imported["spf_net_only"] = list(
            payload.get("spf_net_only") or [])
        # a real payload proves the drawing is loaded - drop the stale
        # "cache missing" line the reload path may have recorded (M174)
        audit = [line for line in self.model.imported.get("spf_audit") or []
                 if "SPF evidence not loaded" not in str(line)]
        if audit:
            self.model.imported["spf_audit"] = audit
        else:
            self.model.imported.pop("spf_audit", None)
        for entry in payload.get("audit") or []:
            self.task_log.emit(str(entry.get("level") or "INFO"),
                               str(entry.get("message") or ""))

    def _ensure_text_spf_model(self) -> None:
        """M172/M174: re-read a TEXT SPF recorded by a loaded project.

        Node 01 ingests the drawing on import; a project that only
        restored the recorded path has no in-memory payload.  The text
        format is cheap to re-parse; the payload goes through the same
        ``_apply_spf_import`` path as a manual ingest (M174: live
        evidence, not just the two model keys).
        """
        if self.model.imported.get("spf"):
            return
        path = self._design_file("spf_file")
        if not path:
            return
        from pathlib import Path
        if Path(path).suffix.lower() == ".pdf":
            return
        from mtkgui.gui.yamlbuild.spf_flow import build_spf_model
        from mtkgui.ict.netparse import read_text_any_encoding
        from mtkgui.ict.netparse.spf import SpfParseError
        try:
            text = read_text_any_encoding(str(self._resolved(path)))
            spf = build_spf_model(text, "text")
        except (OSError, ValueError, SpfParseError) as exc:
            self.task_log.emit("WARNING", f"SPF reload failed: {exc}")
            return
        self._apply_spf_import({
            "spf": spf,
            "spf_nets": sorted(spf.get("nets") or {}),
            "spf_net_only": [],
            "spf_bom_diff": {},
            "audit": [],
        })
        self.task_log.emit(
            "INFO",
            f"SPF drawing reloaded: {len(spf.get('nets') or {})} nets · "
            f"{len(spf.get('components') or [])} components (text)")

    def refresh_spf_payload(self) -> None:
        """M174 B: publish the drawing evidence on every parse.

        Node 01 ingests the drawing once (manual import); a reloaded
        project or a restored route must not lose that evidence, so this
        re-reads the recorded text SPF (through the node-01 ingest path,
        so the BOM reconciliation / audit block run again) or rebuilds
        the PDF payload from the cached name index.  No drawing recorded
        clears the four model keys; a missing PDF cache is a warning,
        never fabricated structure.
        """
        from pathlib import Path

        path = self._design_file("spf_file")
        if not path:
            self._apply_spf_import({"cleared": True})
            return
        resolved = self._resolved(path)
        if Path(path).suffix.lower() != ".pdf":
            panel = self._panels.get("design_input")
            ingest = getattr(panel, "_ingest_spf", None)
            try:
                from mtkgui.ict.netparse import read_text_any_encoding
                text = read_text_any_encoding(str(resolved))
            except (OSError, ValueError) as exc:
                self.task_log.emit("WARNING", f"SPF reload failed: {exc}")
                return
            if callable(ingest):
                ingest(text, str(resolved))
                return
            self._ensure_text_spf_model()
            return
        core = str(self._design_values().get("product_id") or "").strip()
        if not core:
            from mtkgui.gui.yamlbuild.parser import core_id_from_filename
            core = core_id_from_filename(resolved.name)
        from mtkgui.gui.yamlbuild.spf_flow import (
            project_assets_dir, read_spf_index)
        assets = project_assets_dir(self._design_values())
        cached = read_spf_index(core, project_dir=assets) if core else None
        if cached is None and assets is not None and core:
            # a workspace created after the cache was written still finds
            # the legacy <work>/<core id>/ index
            cached = read_spf_index(core)
        if cached is None:
            line = ("SPF evidence not loaded - import the drawing again "
                    "on 01 Design Input")
            self.task_log.emit("WARNING", line)
            audit = list(self.model.imported.get("spf_audit") or [])
            if line not in audit:
                audit.append(line)
            self.model.imported["spf_audit"] = audit
            return
        page_count, names = cached
        net_names = list(self._net_member_map().keys())
        self._apply_spf_import({
            "spf": {"source": "pdf", "drawing_title": "", "nets": {},
                    "components": [], "pin_types": {},
                    "text_index": set(names),
                    "page_count": int(page_count)},
            "spf_nets": sorted(name for name in net_names
                               if name in names),
            "spf_net_only": [],
            "spf_bom_diff": {},
            "audit": [],
        })

    def _apply_spf_check(self, panel) -> set[str]:
        """M172 §2.2: lock the NET nets the drawing does not carry.

        Returns the auto-generated net names (empty when the operator
        overrode the check or no SPF was imported).
        """
        from mtkgui.gui.yamlbuild.spf_flow import (auto_generated_nets,
                                                   spf_net_names)
        state = panel.state()
        names = [row.name for row in (getattr(state, "rows", None) or [])]
        spf = self.model.imported.get("spf") or {}
        if not spf:
            self.task_log.emit(
                "INFO",
                "SPF not imported - auto-generated net check skipped")
            return set()
        spf_nets = spf_net_names(spf, names)
        auto = set(auto_generated_nets(names, spf_nets))
        if panel.spf_override():
            self.model.imported["spf_check_override"] = True
            panel.note_spf_check(len(auto), kept=True)
            return set()
        self.model.imported["spf_check_override"] = False
        for name in sorted(auto):
            self.task_log.emit(
                "WARNING",
                f"net {name}: not found in SPF - Allegro auto-generated "
                "net, locked Do Not Test")
        panel.note_spf_check(len(auto))
        return auto

    def _on_spf_override(self, panel, checked: bool) -> None:
        """M172: the override re-runs the check and the YAML tag."""
        self.model.imported["spf_check_override"] = bool(checked)
        if not getattr(panel.state(), "rows", None):
            return
        auto = self._apply_spf_check(panel)
        self._sync_allocation_nets(panel.state(), auto_generated=auto)
        self._refresh_equipment_nets()

    def _log_spf_pin_conflicts(self, names) -> None:
        """M172 §2.3: name every net the pin attribute reclassified."""
        from mtkgui.gui.yamlbuild.spf_flow import (classification_conflicts,
                                                   pin_type_by_net)
        spf = self.model.imported.get("spf") or {}
        for line in classification_conflicts(names, pin_type_by_net(spf)):
            self.task_log.emit("INFO", line)

    def _seed_build_fct(self, panel) -> None:
        """M179: node 06 re-derives its node-04 power rows on every entry.

        Only the ``power_source == "node04"`` rows are replaced, so the
        operator's FCT spine survives.
        """
        from mtkgui.gui.yamlbuild import power_paths
        from mtkgui.gui.yamlbuild.fct_build import deploy_config_state

        eq = self.model.get_station_resource()
        panel.insert_power_steps(power_paths.fct_head_steps(eq),
                                 power_paths.fct_tail_steps(eq))
        # M215: a broken serial deploy (switch on, no files) is a yellow
        # banner in node 06 instead of a silently missing Deploy row.
        enabled, files = deploy_config_state(
            self.model.get_params("fct_build") or {})
        panel.set_deploy_config(enabled, files)

    def _seed_build_ict(self, panel, generate: bool = True) -> None:
        """Seed node 05 from the latest node 04 equipment facts.

        ``generate=False`` stores the seed only (no regeneration, no
        ``content_changed``) so a restored release sequence stays intact
        while Reset to generated order still knows the node 04 inputs.
        """
        from mtkgui.gui.yamlbuild import power_paths

        eq = self.model.get_station_resource()
        power = power_paths.ict_power(eq)
        # M197: node 04 supplies nominal facts and PSU settings; node 05
        # computes and owns the actual limits.
        power["nominals"] = {r.net: r.nominal_v for r in eq.power_rows
                             if r.nominal_v}
        power["psu_voltage"] = eq.psu_voltage
        power["psu_current_limit"] = eq.psu_current_limit
        from mtkgui.gui.yamlbuild.station_resource import (
            RESOURCE_OUT_OF_RANGE,
        )
        args = (
            [r.net for r in eq.power_rows],
            # M213: a clock the rack cannot reach keeps its Clock row in
            # 04 but never enters the ICT sequence
            [r.net for r in eq.clock_rows
             if str(r.resource or "").strip() not in
             ("", RESOURCE_OUT_OF_RANGE)],
        )
        kwargs = dict(
            rails_enabled=bool(eq.rails.rows),
            fixture_type=eq.fixture.type,
            instruments=[k for k, on in eq.instruments.items() if on],
            # M179: the prompt lines + whether the PSU owns the DUT supply
            power=power)
        if generate:
            panel.refresh(*args, **kwargs)
        else:
            panel.set_seed(*args, **kwargs)

    def _design_values(self) -> dict:
        """The LIVE node 01 values (fallback: the persisted params).

        The model only receives node 01 after its first
        ``content_changed``; the route read must not depend on that.
        """
        panel = getattr(self, "_design_panel", None)
        if panel is not None:
            try:
                return dict(panel.values())
            except Exception:                    # noqa: BLE001 - defensive
                pass
        return self.model.get_params("design_input") or {}

    def _design_route(self) -> str:
        """The selected ICT input route (``files`` / ``excel`` /
        ``mtk_sheet``)."""
        return str(self._design_values().get("ict_route") or "files")

    @staticmethod
    def _route_display(route: str) -> str:
        mapping = {
            "files": "ICT source: Route A · SPF + NET + BoM",
            "excel": "ICT source: Route B · traditional ICT Excel (read-only)",
            "mtk_sheet": "ICT source: Route C · MTK ICT sheet (read-only)",
        }
        return mapping.get(str(route or "files"), mapping["files"])

    # ------------------------------------------------------------ parse
    def _apply_route_c(self, result) -> None:
        """M102: apply an imported MTK sheet (nets + allocation limits).

        Fresh limits / test points come from the sheet; the operator's
        resource cells (instrument, channel, ...) are carried over for
        the same net so a corrected re-import keeps the channel picks.
        """
        from mtkgui.gui.yamlbuild.channel_allocation import (
            UNSET, AllocatedRow)

        # M175: the sheet import rebuilds the parse result - the
        # operator's declarations travel with it
        previous_primary = (self.model.get_parsed_nets() or {}).get(
            "primary_inputs") or {}
        parsed = result.to_parsed_nets()
        if previous_primary:
            parsed["primary_inputs"] = dict(previous_primary)
        self.model.set_parsed_nets(parsed)
        self._refresh_equipment_nets()
        fresh = result.to_allocation_rows()
        existing = self.model.get_channel_allocation() or {}
        carry = ("instrument", "channel", "impedance", "power_rails",
                 "voltage", "se_clock_hz", "band")
        merged: dict = {}
        for kind in ("power", "clock"):
            previous = {
                str(row.get("net") or ""): row
                for row in (existing.get(kind) or [])
                if isinstance(row, dict)}
            rows = []
            for data in fresh.get(kind) or []:
                row = AllocatedRow.from_dict(data)
                old = previous.get(row.net) or {}
                for key in carry:
                    value = old.get(key)
                    if value not in (None, "", UNSET):
                        setattr(row, key, str(value))
                rows.append(row)
            merged[kind] = [row.to_dict() for row in rows]
        # Route C never seeds GPIO rows and never touches power_rails
        merged["gpio"] = list(existing.get("gpio") or [])
        self.model.set_channel_allocation(merged)
        # node 02 is the read-only audit view of the same sheet
        panel = self._panels.get("parse_ict")
        path = str(self._design_values().get("ict_mtk_sheet_file") or "")
        loaded = False
        if panel is not None and path and hasattr(panel, "load_route_c"):
            loaded, _error = panel.load_route_c(path)
        if loaded:
            # M175: keep the operator's declarations on the rebuilt rows
            self._keep_primary_inputs(panel)
            # M165: the same successful parse also feeds the allocation
            # tables; a failed load leaves them untouched (M102 rule)
            self._sync_allocation_nets(panel.state())
        self._refresh()

    # ------------------------------------------------------------ parse
    def _dispatch_parse(self, panel, notify: bool = True) -> None:
        """Route-aware Parse nets entry (M163-D1).

        Node 02's button used to run Route A whatever node 01 recorded,
        so a Route B workbook (an ICT Excel spreadsheet) produced
        "No NET file is recorded..." and two empty tables.  Both doors -
        the button and the node-01 lock auto-parse - come through here.
        """
        route = str(self._design_values().get("ict_route") or "files")
        if hasattr(panel, "set_route_label"):
            panel.set_route_label(self._route_display(route))
        if route == "excel":
            self._parse_route_b(panel, notify=notify)
        elif route == "mtk_sheet":
            self._parse_route_c(panel, notify=notify)
        else:
            self._parse_route_a(panel, notify=notify)

    def _design_file(self, key: str) -> str:
        """A node 01 design file path as recorded right now (live wins)."""
        return str(self._design_values().get(key) or "").strip()

    def _resolved(self, value: str):
        """Resolve a recorded design-file path against the working dir."""
        from pathlib import Path
        path = Path(value)
        if not path.is_absolute():
            path = Path.cwd() / path
        return path

    def _report_parse_failure(self, panel, message: str,
                              notify: bool) -> None:
        """Write the reason to the panel summary and (optionally) warn."""
        panel.lbl_summary.setText(f"Parse failed: {message}")
        self.task_log.emit("ERROR", f"Parse nets: {message}")
        if notify:
            QMessageBox.warning(panel.window(), "Parse nets", message)

    def _log_route_b_checks(self, result) -> None:
        """Mirror every Route B structural check to the Event Log."""
        for check in result.checks:
            level = "INFO" if check.ok else "ERROR"
            detail = f" ({check.detail})" if check.detail else ""
            self.task_log.emit(
                level, f"Route B validation: {check.name}{detail}")

    def _parse_route_b(self, panel, notify: bool = True) -> None:
        """Route B: parse the ICT Excel workbook's RESULTS sheet.

        A failed load never empties the tables (M102 rule) - the reason
        goes to the summary and the previously applied nets stay.
        """
        from mtkgui.gui.progress_dialog import busy_progress
        from mtkgui.gui.yamlbuild.parse_nets_v2 import collapse_route_b
        from mtkgui.ict.netparse.route_b import (RESULTS_SHEET,
                                                parse_results_sheet)

        excel = self._design_file("ict_excel_file")
        if not excel:
            self._report_parse_failure(
                panel,
                "No ICT Excel workbook is recorded in 01 Design Input - "
                "import the spreadsheet on 01 first.", notify)
            return
        path = self._resolved(excel)
        if not path.is_file():
            self._report_parse_failure(
                panel,
                f"The ICT Excel workbook recorded in 01 Design Input does "
                f"not exist:\n{path}", notify)
            return
        try:
            with busy_progress(panel.window(), "Parse nets",
                               maximum=100) as stage:
                stage(20, f"Reading {path.name}…")
                result = parse_results_sheet(str(path))
                if not result.validation_ok:
                    self._log_route_b_checks(result)
                    stage(100, "Validation failed")
                    self._report_parse_failure(
                        panel, result.validation_error, notify)
                    return
                if not result.nets:
                    # defensive: a valid layout with no net rows is not
                    # a finished parse - keep the previously applied nets
                    stage(100, "No nets found")
                    self._report_parse_failure(
                        panel,
                        f"{RESULTS_SHEET} parsed 0 nets - no block heading "
                        "above the rows (expected IMPEDANCE / VOLTAGE / "
                        "FREQUENC*).", notify)
                    return
                self._log_route_b_checks(result)
                stage(80, "Filling the two tables…")
                panel.set_state(collapse_route_b(result))
                stage(100, "Done")
        except (ValueError, OSError) as exc:
            self._report_parse_failure(panel, str(exc), notify)
            return
        panel.lbl_summary.setText(
            f"Parsed {len(result.nets)} nets from {RESULTS_SHEET} "
            f"({result.summary()})")
        # M175: a re-parse rebuilds the rows - keep the declaration
        self._keep_primary_inputs(panel)
        self.model.set_parsed_nets(_parsed_nets_dict(panel.state()))
        # M174: the Excel route's own parse publishes the drawing evidence
        # (and fills the NET member cache) before node 04 refreshes
        self.refresh_spf_payload()
        # M165: the same successful parse also feeds the allocation tables
        # (M174: before node 04 refreshes - its power-input context reads
        # the testable_nets + net_members this call writes)
        self._sync_allocation_nets(panel.state())
        # M175: the inlet hints (a suggestion, never a pre-selected slot)
        self._refresh_primary_suggestions(panel)
        self._refresh_equipment_nets()

    def _parse_route_c(self, panel, notify: bool = True) -> None:
        """Route C: read the MTK ICT Excel Sheet (parse happened on 01).

        The gate error is surfaced unchanged; a rejected sheet keeps the
        applied nets (M102).
        """
        from mtkgui.gui.progress_dialog import busy_progress

        sheet = self._design_file("ict_mtk_sheet_file")
        if not sheet:
            self._report_parse_failure(
                panel,
                "No MTK ICT Excel Sheet is imported in 01 Design Input - "
                "import the sheet on 01 first.", notify)
            return
        path = self._resolved(sheet)
        if not path.is_file():
            self._report_parse_failure(
                panel,
                f"The MTK ICT Excel Sheet recorded in 01 Design Input does "
                f"not exist:\n{path}", notify)
            return
        try:
            with busy_progress(panel.window(), "Parse nets",
                               maximum=100) as stage:
                stage(20, f"Reading {path.name}…")
                ok, error = panel.load_route_c(str(path))
                stage(100, "Done")
        except (ValueError, OSError) as exc:
            self._report_parse_failure(panel, str(exc), notify)
            return
        if not ok:
            # the rejection must keep the previously applied nets
            self._report_parse_failure(panel, error, notify)
            return
        self._keep_primary_inputs(panel)
        self.model.set_parsed_nets(_parsed_nets_dict(panel.state()))
        self._refresh_equipment_nets()
        # M165: the same successful parse also feeds the allocation tables
        self._sync_allocation_nets(panel.state())
        # M175: the inlet hints (a suggestion, never a pre-selected slot)
        self._refresh_primary_suggestions(panel)

    def _route_a_net_file(self) -> str:
        """The NET path node 01 shows right now.

        The live panel wins over the model: an operator who typed a path
        on 01 and has not saved it yet still expects Parse nets to read
        THAT file.  The model is only the fallback (M155 - the old lookup
        read the model alone, so a freshly typed path parsed nothing and
        the button looked dead).
        """
        live = self._design_values()
        net = self._usable_net_path(live.get("net_file"))
        if net:
            return net
        saved = self.model.get_params("design_input") or {}
        return self._usable_net_path(saved.get("net_file"))

    @staticmethod
    def _usable_net_path(value) -> str:
        """A stored ``net_file`` as a path (heals the old caption form).

        Projects saved before M162 carry the node 01 display caption
        ("<relpath> (<file name>)") instead of the path; without this a
        reloaded project parses nothing even though the file is intact.
        """
        from mtkgui.gui.yamlbuild.design_input_panel import stored_file_path
        return stored_file_path(value).strip()

    def _net_member_map(self) -> dict:
        """M174: ``net -> NET member tokens`` from the recorded NET file.

        A workbook parse (Route B / C) carries no member tokens, so node
        04's input-rail ranking reads them from the netlist here.  The
        result is cached on the model; a missing / unreadable NET stays
        silent (a Route B parse must never fail because of it).
        """
        path = self._route_a_net_file()
        if not path:
            return {}
        cached = self.model.imported.get("net_members")
        if (isinstance(cached, dict) and cached
                and self.model.imported.get("net_members_file") == path):
            return cached
        from mtkgui.ict.netparse import read_text_any_encoding
        from mtkgui.ict.netparse.parser import parse_testable_nets

        try:
            text = read_text_any_encoding(str(self._resolved(path)))
            result = parse_testable_nets(text)
        except (OSError, ValueError):
            return {}
        mapping: dict[str, list[str]] = {}
        for rec in (*result.power, *result.clock, *result.gnd,
                    *result.control_io, *result.others,
                    *result.filtered_records):
            if rec.name in mapping:
                continue
            members = [str(token) for token in rec.members or []]
            if members:
                mapping[rec.name] = members
        self.model.imported["net_members"] = mapping
        self.model.imported["net_members_file"] = path
        return mapping

    # ------------------------------------------------- M175 primary inputs
    def _keep_primary_inputs(self, panel) -> None:
        """Re-apply the operator's declaration after a table rebuild.

        The parse collapse starts every row at ``n/a``; the declaration
        lives on ``parsed_nets["primary_inputs"]`` and must survive the
        same way the M167 test points do.
        """
        previous = (self.model.get_parsed_nets() or {}).get(
            "primary_inputs") or {}
        if previous:
            panel.apply_primary_inputs(previous)
        # M198: POWER IN is this node's declaration now.  Keep it across
        # a Route C reload / table rebuild.
        details = (self.model.get_parsed_nets() or {}).get(
            "net_details") or {}
        for row in panel.state().rows:
            saved = details.get(row.name) or {}
            value = str(saved.get("power_in") or "").strip()
            if value and value != "NA":
                row.power_in = value
        if hasattr(panel, "refresh"):
            panel.refresh()

    def _primary_bom_library(self):
        """The node-01 BOM as a library for the suggestion ranking."""
        path = str(self._design_values().get("bom_file") or "").strip()
        if not path:
            return None
        resolved = str(self._resolved(path))
        cache = getattr(self, "_primary_bom_cache", None)
        if cache is not None and cache[0] == resolved:
            return cache[1]
        try:
            from mtkgui.ict.netparse.bom import load_bom_library
            library, _report, _bom = load_bom_library(resolved)
        except (OSError, ValueError):
            return None
        self._primary_bom_cache = (resolved, library)
        return library

    def _refresh_primary_suggestions(self, panel) -> None:
        """Show the algorithm's hints on node 02 (never assigns a slot)."""
        from mtkgui.gui.yamlbuild.primary_inputs import (
            suggest_primary_inputs)

        setter = getattr(panel, "set_primary_suggestions", None)
        if not callable(setter):
            return
        state = panel.state() if callable(getattr(panel, "state", None)) \
            else None
        setter(suggest_primary_inputs(
            getattr(state, "rows", None) or [],
            self._primary_bom_library(),
            self.model.imported.get("net_members") or {}))

    def _parse_route_a(self, panel, notify: bool = True) -> None:
        """Run a Route A parse from the raw NET text recorded on node 01.

        ``net_file`` is a project-relative path (the same convention as
        ``spf_file`` / ``bom_file``); resolve it against the working
        directory, read the text, and hand the collapse to the panel.  The
        run is synchronous, so it drives a foreground percentage bar with
        the stages the parser reports (M155: a parse takes long enough to
        need one, and a silent failure read as a dead button).  ``notify``
        adds the modal warning for the operator-driven click; the auto
        parse after locking 01 passes ``False`` so a lock never pops a
        window.
        """
        from pathlib import Path

        from mtkgui.gui.progress_dialog import busy_progress
        from mtkgui.gui.yamlbuild.spf_flow import pin_type_by_net
        from mtkgui.ict.netparse import read_text_any_encoding
        from mtkgui.ict.netparse.parser import parse_testable_nets

        net_file = self._route_a_net_file()
        if not net_file:
            self._report_parse_failure(
                panel,
                "No NET file is recorded in 01 Design Input, so "
                "there is nothing to parse.", notify)
            return
        path = Path(net_file)
        if not path.is_absolute():
            path = Path.cwd() / path
        if not path.is_file():
            # a missing file used to read as empty text and surface as
            # "no nets found", which hid the real cause (wrong path /
            # file moved) - say what is actually wrong
            self._report_parse_failure(
                panel,
                f"The NET file recorded in 01 Design Input does not "
                f"exist:\n{path}\n\nImport the NET file again on "
                "01 Design Input.", notify)
            return
        # M172: a loaded project carries the SPF path only - a text SPF
        # is re-read here so the check / pin types work after reload
        # M174: every parse re-publishes the drawing evidence (text
        # re-ingest or the cached PDF name index)
        self.refresh_spf_payload()
        pin_types = pin_type_by_net(self.model.imported.get("spf"))
        try:
            with busy_progress(panel.window(), "Parse nets",
                               maximum=100) as stage:
                stage(2, f"Reading {path.name}…")
                net_text = read_text_any_encoding(str(path))
                # the parser owns 12 % and up, so the file read owns 2-8
                result = parse_testable_nets(
                    net_text, progress=stage,
                    spf_pin_types=pin_types or None)
                stage(98, "Filling the two tables…")
                panel.load_route_a(result)
                stage(100, "Done")
        except (ValueError, OSError) as exc:
            self._report_parse_failure(panel, f"{exc}\n\nFile: {path}",
                                       notify)
            return
        # M172 §2.3: audit every net the SPF pin attribute reclassified
        self._log_spf_pin_conflicts([row.name for row in panel.state().rows])
        # M172 §2.2: Task 6 - the nets the drawing does not carry
        auto = self._apply_spf_check(panel)
        # M175: the declaration lives on the previous parse result - a
        # re-parse rebuilds the rows, so re-apply it before persisting
        self._keep_primary_inputs(panel)
        # a Route A parse is not a signal-emitter (like a Route B load):
        # persist it immediately rather than waiting for a category edit
        self.model.set_parsed_nets(_parsed_nets_dict(panel.state()))
        # M165: the same successful parse also feeds the allocation tables
        # (M172: before node 04 refreshes - its power-input evidence reads
        # the testable_nets entries this call writes)
        self._sync_allocation_nets(panel.state(), auto_generated=auto)
        # M175: the inlet hints (a suggestion, never a pre-selected slot)
        self._refresh_primary_suggestions(panel)
        self._refresh_equipment_nets()

    # ------------------------------------------------------------- state
    def _design_values(self) -> dict:
        """Live node 01 values, falling back to the saved model."""
        panel = self._panels.get("design_input")
        getter = getattr(panel, "values", None)
        payload = getter() if callable(getter) else None
        if isinstance(payload, dict) and payload:
            return payload
        return self.model.get_params("design_input") or {}

    def ict_on(self) -> bool:
        design = self._design_values()
        return str(design.get("ict_block_enabled", "true")).lower() \
            not in ("false", "0", "no")

    def fct_on(self) -> bool:
        design = self._design_values()
        return str(design.get("fct_block_enabled", "true")).lower() \
            not in ("false", "0", "no")

    def _is_skipped(self, key: str) -> bool:
        """M102: node 02 is skipped on Route C (nets parsed on import).

        A failed gate is never skipped (nothing was applied).
        """
        if key != "parse_ict":
            return False
        if self._design_route() != "mtk_sheet":
            return False
        nets = self.model.get_parsed_nets() or {}
        return nets.get("gate_ok") is not False

    def _is_complete(self, key: str) -> bool:
        """A node is complete when it is unused (disabled / route-skipped)
        or when the operator locked it (M128: the padlock is the
        completion contract - it validates before it locks)."""
        if not sv.is_step_enabled(key, self.ict_on(), self.fct_on()):
            return True
        if self._is_skipped(key):
            return True
        return self.model.is_locked(key)

    def set_run_active(self, active: bool) -> None:
        """M103: lock / unlock every node for the active-run window."""
        self._run_active = bool(active)
        self.refresh_draft_actions()

    def _is_editable(self, key: str) -> bool:
        """Editable when enabled, not skipped, not running and every
        prerequisite is complete."""
        if not sv.is_step_enabled(key, self.ict_on(), self.fct_on()):
            return False
        if self._is_skipped(key):
            return False
        if self._run_active:
            return False
        return all(self._is_complete(p) for p in flow_view.PREREQS[key])

    # --------------------------------------------------------- dialogs
    def _open_step_dialog(self, key: str) -> None:
        """Open one node's panel in a modal dialog (read-only if locked)."""
        if not sv.is_step_enabled(key, self.ict_on(), self.fct_on()):
            return
        panel = self._panels.get(key)
        if panel is None:
            return
        # M139: an Unlock that changes nothing must not cost the
        # downstream locks - snapshot both the params and the lock set.
        before_locks = tuple(self.model.locked_keys())
        before_nets = repr(self.model.get_parsed_nets())
        # M185 B: one mutable snapshot - Save Draft refreshes it so Exit
        # discards edits since the LAST SAVE, not since the window opened.
        snap = {
            "values": self._panel_values(key),
            "equipment": copy.deepcopy(self.model.get_station_resource()),
        }
        # clicking a node selects it (the flow view + goto rely on current)
        self.current = key
        self._mark_visited(key)
        # refresh the panels whose content is derived from earlier nodes
        if key == "equipment":
            # M164: opening node 04 re-applies the latest node-02 parse
            self._refresh_equipment_nets()
        elif key == "build_ict":
            # M262: only seed when the model has no saved sequence; a
            # loaded release keeps its authored rows on every visit.
            if not self.model.get_ict_test_cases():
                self._seed_build_ict(panel)
        elif key == "build_fct":
            self._seed_build_fct(panel)
            panel.set_firmware_items(
                (self.model.get_firmware_config() or {}).get("items") or [])
        elif key == "apply_save":
            panel.refresh()
        skipped = self._is_skipped(key)
        editable = self._is_editable(key) and not skipped
        dlg = QDialog(self)
        dlg.setWindowTitle(sv.step_label(key))
        # M196: native macOS / Windows title-bar minimize + maximize;
        # the custom in-window Maximize button is gone.
        enable_dialog_controls(dlg)
        lay = QVBoxLayout(dlg)
        if editable:
            product = self._product_line()
            if product and key != "design_input":
                # M140: every later node names the project it edits, so a
                # dialog can never be mistaken for the previous project.
                info = QLabel(product)
                info.setObjectName("muted")
                info.setWordWrap(True)
                lay.addWidget(info)
            guide = QLabel(f"What this step does\n{flow_view.STEP_GUIDE[key]}")
            guide.setWordWrap(True)
            lay.addWidget(guide)
            if key == "design_input":
                unlock_note = QLabel(
                    "Unlocking node 01 keeps the SAME project file: edit "
                    "the definition, re-lock it, adjust limits / test "
                    "items in 02-06, then node 07 decides whether to "
                    "overwrite the YAML or save as a new file.")
                unlock_note.setWordWrap(True)
                unlock_note.setProperty("tone", "info")
                lay.addWidget(unlock_note)
            if flow_view.STEP_NEXT.get(key):
                nxt = QLabel(flow_view.STEP_NEXT[key])
                nxt.setProperty("tone", "info")
                lay.addWidget(nxt)
        elif skipped:
            # M102: enterable + read-only, so the import can be audited
            note = QLabel(flow_view.skip_message(key))
            note.setWordWrap(True)
            note.setProperty("tone", "info")
            lay.addWidget(note)
        elif self._run_active:
            # M103: the run owns the configuration - view only
            note = QLabel(
                "A test run is active - stop it before editing the Yaml "
                "configuration.")
            note.setWordWrap(True)
            note.setProperty("tone", "warning")
            lay.addWidget(note)
        else:
            lock = LockHintLabel(flow_view.lock_message(key))
            lay.addWidget(lock)
        # m106b: the panel is tall on small screens - keep it scrollable so the
        # OK / Cancel row always stays reachable.
        scroll = QScrollArea()
        scroll.setWidgetResizable(True)
        scroll.setFrameShape(QFrame.NoFrame)
        scroll.setHorizontalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
        scroll.setWidget(panel)
        lay.addWidget(scroll, 1)          # re-parent into the dialog
        # M128: the node window owns a padlock.  Default = Unlock (open);
        # clicking it validates the module behind a foreground progress
        # bar and locks it (read-only, *Completed*), which is what opens
        # ``Next``.
        actions = QHBoxLayout()
        actions.setContentsMargins(0, 0, 0, 0)
        btn_lock = QPushButton()
        btn_lock.setObjectName(LOCK_BUTTON_NAME)
        btn_lock.setAccessibleName("Lock this module")
        btn_lock.setIconSize(QSize(20, 20))
        btn_lock.setMinimumWidth(56)
        btn_lock.setMaximumWidth(56)
        release_mode = key == "apply_save"
        if release_mode:
            # Node 07 is not a lock: its button writes the release.
            btn_lock.setText("Release")
            btn_lock.setToolTip(
                "Check every required upstream lock, then write the "
                "release YAML (no Draft marker)")
            btn_lock.setMinimumWidth(104)
            btn_lock.setMaximumWidth(150)
        status = QLabel("")
        status.setProperty("tone", "info")
        btn_draft = QPushButton("Save Draft")
        btn_draft.setToolTip(
            "Write this node into the project draft YAML. Edits made after "
            "this save are what Exit would discard.")
        btn_draft.clicked.connect(
            lambda: self._save_node_draft(key, status, snap))
        next_step = self._next_node_key(key)
        # M156: one page backwards, leftmost - only when there IS one
        prev_step = self._prev_node_key(key)
        btn_back = None
        if prev_step is not None:
            btn_back = QPushButton("← Back")
            btn_back.setObjectName(BACK_BUTTON_NAME)
            btn_back.setToolTip(
                "Go back to the previous node - nothing is written, "
                "your values stay in this configuration.")
            btn_back.clicked.connect(
                lambda: self._back_node(key, prev_step, dlg))
        # M156: this node's own step-by-step page, right of the padlock
        btn_help = QPushButton()
        btn_help.setObjectName(HELP_BUTTON_NAME)
        btn_help.setAccessibleName(
            f"Open the step-by-step guide for {sv.step_label(key)}")
        btn_help.setToolTip(
            f"Open the step-by-step guide for {sv.step_label(key)} "
            "(opens in your browser)")
        btn_help.setIconSize(QSize(20, 20))
        btn_help.setMinimumWidth(56)
        btn_help.setMaximumWidth(56)
        btn_help.setIcon(help_icon())
        btn_help.clicked.connect(lambda: self._open_node_help(key))
        btn_next = None
        if next_step:
            btn_next = QPushButton("Lock & Next  →")
            btn_next.setToolTip(
                "Check this module, lock it, then open the next step")
            btn_next.clicked.connect(
                lambda: self._advance_node(key, next_step, dlg, panel,
                                           sync_actions, status, snap))
        if btn_back is not None:
            actions.addWidget(btn_back)
        actions.addWidget(btn_lock)
        actions.addWidget(btn_help)
        if release_mode:
            # 07 writes a release, never a draft
            btn_draft.setVisible(False)
        actions.addWidget(btn_draft)
        actions.addWidget(status, 1)
        if btn_next is not None:
            actions.addWidget(btn_next)
        lay.addLayout(actions)

        def sync_actions() -> None:
            """Paint the window from the CURRENT lock / editability state."""
            if release_mode:
                if self._run_active:
                    # the run owns the configuration: 07 is view only too
                    btn_lock.setEnabled(False)
                    panel.setEnabled(False)
                    status.setText("A test run is active - stop it first")
                    return
                state = panel.release_state()
                released = state == "released"
                btn_lock.setProperty("locked", released)
                btn_lock.setText("Re-release" if released else "Release")
                btn_lock.setToolTip(
                    "Releasing again overwrites the same revision after "
                    "confirmation - raise the revision for a new version"
                    if released else
                    "Check every required upstream lock, then write the "
                    "release YAML")
                btn_lock.setEnabled(state != "empty")
                # 07 is read-only for 01-06 data; only its own revision
                # field and the two output paths stay interactive.
                panel.setEnabled(True)
                btn_draft.setEnabled(False)
                status.setText(panel.state_text())
                return
            locked_now = self.model.is_locked(key)
            # M154: the padlock IS the button - a closed padlock locks, an
            # open one unlocks, and the property carries the same state for
            # tests and QSS.
            btn_lock.setProperty("locked", bool(locked_now))
            # the glyph shows the state, not the next click: a closed padlock
            # means the module is locked, an open one that it is not
            btn_lock.setIcon(lock_icon(locked_now))
            if locked_now:
                btn_lock.setAccessibleName("Module locked - click to unlock")
                btn_lock.setToolTip(
                    "This module is locked (complete + validated). Click "
                    "to unlock it - every later module unlocks with it.")
            else:
                btn_lock.setAccessibleName("Module unlocked - click to lock")
                btn_lock.setToolTip(
                    "Click to check this module (validation, foreground "
                    "progress) and lock it as completed.")
            btn_lock.setEnabled(editable)
            can_edit = editable and not locked_now
            panel.setEnabled(can_edit)
            btn_draft.setEnabled(can_edit)
            if btn_next is not None:
                btn_next.setEnabled(editable)
                # M196: the caption is route-neutral and constant on
                # nodes 01-06; the real successor stays in ``next_step``.
                btn_next.setText("Lock & Next  →")
                btn_next.setToolTip(
                    "Open the next step for this plan" if locked_now
                    else "Check this module, lock it, then open the next step")

        btn_lock.clicked.connect(
            lambda: self._toggle_lock(key, panel, sync_actions, status))
        sync_actions()
        # M158e: every node closes with ``Exit`` only.  Node 07's single
        # apply action is the panel's own ``Apply & Save Yaml`` button;
        # the old footer copy is gone.
        btns = QDialogButtonBox(QDialogButtonBox.Cancel)
        cancel = btns.button(QDialogButtonBox.Cancel)
        cancel.setText("Exit")
        cancel.setToolTip(
            "Close this node and discard edits made since the last Save Draft")

        def on_exit() -> None:
            """M158g/M185 B: Exit discards edits since the last Save Draft."""
            if self._node_changed(key, snap) and not self._confirm_discard(dlg):
                return                # Cancel keeps the dialog open
            dlg.reject()

        btns.rejected.connect(on_exit)
        lay.addWidget(btns)
        # keep the whole dialog inside the screen - the action row and the
        # button box must remain visible even when the panel's sizeHint is
        # taller than the monitor.  M127: the panel's own minimum width
        # (QSS padding included) drives the dialog width, otherwise the
        # two-column node-01 layout is clipped on the right.
        # M128: measure AFTER activating the layout.  On Windows the
        # panel reported a 705 px / 562 px hint before layout ran, which
        # clipped node 01's right column; the content floor keeps the
        # two-column blocks readable on every platform.
        panel.ensurePolished()
        dlg.layout().activate()
        panel.adjustSize()
        dlg.adjustSize()
        avail = self.screen().availableGeometry()
        content_w = max(panel.minimumSizeHint().width(),
                        panel.minimumSize().width(), panel.sizeHint().width())
        content_h = max(panel.minimumSizeHint().height(),
                        panel.minimumSize().height(),
                        panel.sizeHint().height())
        hint = dlg.sizeHint()
        width = max(hint.width(), content_w + 48, 760)
        # M131: the header block + action rows + button box occupy ~120 px
        # (the old 96 px allowance left node 04's last card row clipped)
        # M137: the chrome around the content (title row, guide block,
        # padlock/Save/Next row, button box) measures ~140 px; +120 left the
        # scroll area 19 px short on the 1366-wide test screen, which put a
        # vertical scrollbar on a dialog that should not need one.
        # M137: the chrome around the content (title row, guide block, hint
        # line, padlock/Save/Next row, button box) measures 190-198 px once
        # the labels have wrapped for this width - the old +120 allowance left
        # the scroll area short and the dialog answered with a vertical
        # scrollbar.  200 px keeps every node scroll-free down to the point
        # where its own panel really is taller than the screen.
        height = max(hint.height() + 44, content_h + 200, 560)
        # M169: a panel may declare the window its plan needs (node 02's
        # two-table splitter asks for 1500x900 with a 1380x780 floor); the
        # screen clamp wins over both.
        preferred = getattr(panel, "PREFERRED_DIALOG_SIZE", None)
        if preferred:
            width = max(width, int(preferred[0]))
            height = max(height, int(preferred[1]))
        width = min(width, int(avail.width() * 0.9))
        height = min(height, int(avail.height() * 0.9))
        minimum = getattr(panel, "MINIMUM_DIALOG_SIZE", None)
        if minimum:
            dlg.setMinimumSize(min(int(minimum[0]), width),
                               min(int(minimum[1]), height))
        dlg.resize(width, height)
        self._active_dialog = dlg
        self._active_dialog_key = key
        self._jump_to_equipment = False
        try:
            accepted = bool(dlg.exec())    # 1 = Apply_Save yaml, 0 = Exit
        finally:
            self._active_dialog = None
            self._active_dialog_key = ""
        # M196: Open Equipment page closes through the special path; it
        # keeps the panel values in the model but writes no draft / YAML.
        jumped_to_equipment = self._jump_to_equipment
        self._jump_to_equipment = False
        # M156: Back closes the window to open the previous node - it
        # writes NOTHING (no panel collect, no lock restore).
        went_back = self._back_dialog is dlg
        if went_back:
            self._back_dialog = None
        if not went_back:
            if jumped_to_equipment:
                # The jump is an accepted close: keep the current node
                # values in memory, but never restore / save them.
                self._collect_panel_values(key)
            elif accepted:
                # ``Lock & Next`` / the padlock close with accept: the live
                # panel values reach the model on that close.
                self._collect_panel_values(key)
            else:
                # M158g/M185 B: Exit = discard - restore the last-saved
                # snapshot instead of collecting the edits.
                self._restore_node(key, panel, snap)
            nets_unchanged = repr(self.model.get_parsed_nets()) == before_nets
            if (key in before_locks and not self.model.is_locked(key)
                    and self._panel_values(key) == snap["values"]
                    and nets_unchanged):
                # read-only inspection: restore every lock the Unlock released
                for target in before_locks:
                    self.model.set_locked(target, True)
        scroll.takeWidget()
        self._panel_host_lay.addWidget(panel)   # re-parent back after close
        self._refresh()
        if jumped_to_equipment:
            QTimer.singleShot(
                0, self.equipment_page_requested.emit)

    # --------------------------------------------------------- navigation
    def _on_next(self) -> None:
        """Jump to the first validation-failed node and open its dialog.

        The project tree / draft side-effects are kept: node 01 creates
        the project tree, any other current node saves a draft.
        """
        if self.current == "design_input":
            try:
                sv.ensure_project_tree(self.model)
            except ValueError:
                pass                  # incomplete fields never block Next
            else:
                self.tree_created = True
        else:
            sv.save_draft(self.model)
        for key in sv.enabled_step_keys(self.ict_on(), self.fct_on()):
            panel = self._panels.get(key)
            validator = getattr(panel, "validate", None)
            if callable(validator):
                ok, _msg = validator()
                if not ok:
                    self._open_step_dialog(key)
                    return

    def _on_save_draft(self) -> None:
        try:
            sv.save_draft(self.model)
        except Exception:       # noqa: BLE001 - the node dialog owns the message
            return
        self._persist_state()

    def _on_cancel(self) -> None:
        """Stop the wizard.  Nothing on disk is deleted — whatever an
        earlier [Save Draft] / [Next] already created stays."""
        self.current = "design_input"
        self.visited = {"design_input"}
        self.model.visited = {"design_input"}
        self.tree_created = False
        self._persist_state()
        self.cancelled.emit()
        self._refresh()

    # ----------------------------------------------------- node actions
    def _next_node_key(self, key: str) -> str | None:
        """The successor node to offer on *key*'s window (M127).

        Auto-skipped steps (Route C node 02) are stepped over so ``Next``
        never lands on a node that is entered read-only.
        """
        ict_on, fct_on = self.ict_on(), self.fct_on()
        nxt = sv.next_key(key, ict_on, fct_on)
        while nxt and self._is_skipped(nxt):
            nxt = sv.next_key(nxt, ict_on, fct_on)
        return nxt

    def _prev_node_key(self, key: str) -> str | None:
        """The predecessor node to offer on *key*'s window (M156).

        The backward twin of :meth:`_next_node_key`: the auto-skipped
        Route C node 02 is stepped over so ``Back`` never lands on a node
        that is entered read-only.
        """
        ict_on, fct_on = self.ict_on(), self.fct_on()
        prv = sv.prev_key(key, ict_on, fct_on)
        while prv and self._is_skipped(prv):
            prv = sv.prev_key(prv, ict_on, fct_on)
        return prv

    def _back_node(self, key: str, prev_key: str, dlg: QDialog) -> None:
        """Close *dlg* and open the previous node - nothing is written.

        No draft, no validation, no panel collect: going back must never
        be blocked by a half-built node, and the panel keeps its values
        while the wizard lives.
        """
        self._back_dialog = dlg
        dlg.accept()
        QTimer.singleShot(
            0, lambda target=prev_key: self._open_step_dialog(target))

    def _on_equipment_page_request(self) -> None:
        """Close the active node-04 window, then emit the page request.

        The Equipment page must be operable immediately; a modal node
        dialog left open would block it.  Values already flowed through
        ``content_changed`` and are collected on close, so reopening 04
        resumes from the model (no draft / YAML write).
        """
        dlg = self._active_dialog
        if dlg is not None and self._active_dialog_key == "equipment":
            self._jump_to_equipment = True
            dlg.accept()
            return
        self.equipment_page_requested.emit()

    def _open_node_help(self, key: str) -> None:
        """Open the step-by-step page of THIS node (M156)."""
        from mtkgui.gui.help_content import open_step_help
        open_step_help(key)

    def _panel_values(self, key: str) -> dict:
        """Snapshot of what the node panel currently shows (M139)."""
        panel = self._panels.get(key)
        getter = getattr(panel, "values", None)
        payload = getter() if callable(getter) else None
        return dict(payload) if isinstance(payload, dict) else {}

    def _collect_panel_values(self, key: str) -> None:
        """Push the node panel's live values into the model (M127).

        The panel stays the single source of truth while the window is
        open; without this its edits would only reach the model on
        ``Apply_Save yaml`` and a draft would store stale values.
        """
        panel = self._panels.get(key)
        values = getattr(panel, "values", None)
        if not callable(values):
            return
        try:
            payload = values()
        except Exception:   # pragma: no cover - a panel must not kill the dialog
            return
        # only plain parameter dicts are pushed here; panels returning
        # their own config object (equipment) write through by themselves
        if isinstance(payload, dict):
            self.model.set_params(key, payload)

    # ---------------------------------------------------- M158g discard
    def _node_changed(self, key: str, snap: dict) -> bool:
        """True when the dialog changed anything since the last save."""
        if key == "equipment":
            return self.model.get_station_resource() != snap["equipment"]
        return self._panel_values(key) != snap["values"]

    def _confirm_discard(self, dlg: QDialog) -> bool:
        """Ask once before Exit throws away edits since the last Save Draft."""
        box = QMessageBox(dlg)
        box.setIcon(QMessageBox.Icon.Question)
        box.setWindowTitle("Discard changes to this node?")
        box.setText("Unsaved changes since the last Save Draft will be lost.")
        discard = box.addButton("Discard",
                                QMessageBox.ButtonRole.DestructiveRole)
        box.addButton("Cancel", QMessageBox.ButtonRole.RejectRole)
        box.exec()
        return box.clickedButton() is discard

    def _restore_node(self, key: str, panel: QWidget, snap: dict) -> None:
        """M158g/M185 B: put the last-saved snapshot back (Exit = discard)."""
        if key == "equipment":
            self.model.set_station_resource(snap["equipment"])
            setter = getattr(panel, "set_values", None)
            if callable(setter):
                setter(self.model.get_station_resource())
            return
        if not snap["values"]:
            return
        self.model.set_params(key, copy.deepcopy(snap["values"]))
        setter = getattr(panel, "set_values", None)
        if callable(setter):
            setter(copy.deepcopy(snap["values"]))

    def _save_node_draft(self, key: str, status: QLabel | None = None,
                         snap: dict | None = None):
        """``Save Draft`` inside a node window (M127 / M185 B).

        Writes the current (possibly incomplete) configuration to the
        project draft YAML - drafts bypass validation on purpose - and
        reports the destination inside the window.  Returns the written
        path, or ``None`` on failure; on success the discard snapshot is
        refreshed so Exit compares against the last save.
        """
        self._collect_panel_values(key)
        if key == "design_input":
            try:
                sv.ensure_project_tree(self.model)
            except ValueError:
                pass                  # incomplete fields never block saving
            else:
                self.tree_created = True
        try:
            path = sv.save_draft(self.model)
        except Exception as exc:   # pragma: no cover - disk failure
            if status is not None:
                status.setText(f"Draft NOT saved: {exc}")
            return None
        if snap is not None:
            snap["values"] = self._panel_values(key)
            snap["equipment"] = copy.deepcopy(
                self.model.get_station_resource())
        if status is not None:
            status.setText(f"Draft saved: {path}")
        self._persist_state()
        return path

    def _advance_node(self, key: str, next_key: str, dlg: QDialog, panel,
                      sync, status: QLabel, snap: dict | None = None) -> None:
        """``Lock & Next``: check + lock this node, then open the next.

        M139: the padlock and Next used to be two different clicks for
        one intent ("this node is done, move on").  Next now performs the
        check itself when the node is still unlocked.  M185 B: a failed
        draft write keeps the window open and undoes the lock this call
        just set.
        """
        locked_here = False
        if not self.model.is_locked(key):
            ok, message = self._check_and_lock(key, panel)
            if not ok:
                status.setText("Not locked - fix the findings first")
                QMessageBox.warning(dlg, "Module check", message)
                sync()
                return
            status.setText(f"{sv.step_label(key)} locked - Completed")
            locked_here = True
            sync()
        path = self._save_node_draft(key, status, snap)
        if path is None:
            if locked_here:
                self.model.set_locked(key, False)
            sync()
            return
        dlg.accept()
        QTimer.singleShot(0, lambda target=next_key:
                          self._open_step_dialog(target))

    # ---------------------------------------------------------- locks
    def _toggle_lock(self, key: str, panel: QWidget, sync, status: QLabel) -> None:
        """Padlock click: lock (validate first) or unlock (cascade).

        Node 07 has no lock: its button releases the plan.
        """
        if key == "apply_save":
            self._release_plan(panel, sync, status)
            return
        if self.model.is_locked(key):
            self._unlock_from(key)
            status.setText(
                f"Unlocked {sv.step_label(key)} - every later module "
                "unlocked with it")
            sync()
            return
        ok, message = self._check_and_lock(key, panel)
        if ok:
            if key == "apply_save":
                target = getattr(panel, "target_path", None)
                path = target() if callable(target) else None
                name = Path(path).name if path is not None else "release"
                status.setText(f"RELEASED · {name}")
            else:
                status.setText(f"{sv.step_label(key)} locked - Completed")
        else:
            status.setText("Not released - fix the findings"
                           if key == "apply_save"
                           else "Not locked - fix the findings first")
            QMessageBox.warning(self, "Module check", message)
        sync()

    def _release_plan(self, panel: QWidget, sync, status: QLabel) -> None:
        """Node 07's only action: release the plan (no lock involved)."""
        ok, message = self._check_and_lock("apply_save", panel)
        if ok:
            target = getattr(panel, "target_path", None)
            path = target() if callable(target) else None
            name = Path(path).name if path is not None else "release"
            status.setText(f"RELEASED · {name}")
        else:
            status.setText("Not released - fix the findings")
            QMessageBox.warning(self, "Release check", message)
        sync()

    def _check_and_lock(self, key: str, panel: QWidget) -> tuple[bool, str]:
        """Validate a module behind a foreground progress bar, then lock.

        M170: "locked" now means "the file on disk reads back" - every
        module writes its plan (atomically) and reloads it with the normal
        loader before the lock is set.  Node 07 commits to the target the
        operator picked with ``Browse…``; the other modules use the draft
        path.

        The check runs synchronously but the modal progress dialog pumps
        the event loop between stages, so the window never freezes
        (M128 user direction: "耗时操作用前置进度条，不要卡死界面").
        """
        from mtkgui.gui.progress_dialog import busy_progress
        from mtkgui.gui.yamlbuild import publish

        ok = False
        message = ""
        try:
            with busy_progress(self, f"Checking {sv.step_label(key)}…") as stage:
                stage(5, "Collecting the module inputs…")
                self._collect_panel_values(key)
                stage(20, "Validating the module…")
                validator = getattr(panel, "validate", None)
                if callable(validator):
                    ok, message = validator()
                else:
                    ok, message = True, ""
                if ok and key == "apply_save":
                    ok, message = self._commit_apply_save(panel, stage)
                elif ok and key == "design_input":
                    # M191: node 01 owns the project workspace folder.  A
                    # failure is a warning only - it never blocks the lock.
                    try:
                        panel.generate_project_folder(notify=False)
                    except Exception as exc:   # noqa: BLE001 - never block
                        self.task_log.emit(
                            "WARNING",
                            f"Project folder not generated: {exc}")
                    stage(45, "Publishing the drawing evidence…")
                    # M174: locking node 01 publishes the SPF payload the
                    # downstream algorithms read (a reloaded project has
                    # the recorded path only)
                    self.refresh_spf_payload()
                    stage(50, "Parsing the netlist…")
                    self._auto_parse_after_lock()
                if ok and key != "apply_save":
                    stage(70, "Writing the draft…")
                    try:
                        path = sv.save_draft(self.model)
                    except Exception as exc:    # noqa: BLE001 - named stage
                        ok, message = False, f"Writing the draft: {exc}"
                    else:
                        stage(85, f"Loading {Path(path).name} back…")
                        reloaded, reason = publish.verify_plan_roundtrip(path)
                        if not reloaded:
                            ok = False
                            message = (f"Loading {Path(path).name} back: "
                                       f"{reason}")
                if ok and key != "apply_save":
                    stage(95, "Locking the module…")
                    self.model.set_locked(key, True)
                elif ok:
                    # Node 07 has no lock of its own: the release state
                    # comes from the written file + the upstream locks.
                    stage(95, "Marking the release…")
                    self.model.mark_released()
                stage(100, "Done" if ok else "Failed")
        except Exception as exc:            # noqa: BLE001 - a check must not crash
            return False, str(exc) or exc.__class__.__name__
        if ok:
            self._sync_visuals()
            self._persist_state()
        return ok, message

    def _commit_apply_save(self, panel, stage) -> tuple[bool, str]:
        """Node 07's action: write the release and read it back.

        No target yet -> the project folder's canonical release name is
        used (the operator can still Browse elsewhere first). A same-name
        file is never overwritten silently: the panel asks.
        """
        from mtkgui.gui.yamlbuild import publish

        target = panel.target_path() if callable(
            getattr(panel, "target_path", None)) else None
        if target is None:
            suggest = getattr(panel, "suggested_target", None)
            target = suggest() if callable(suggest) else None
            if target is None:
                return False, "Not released - no target file available"
            panel.set_target(target)
        name = Path(target).name
        stage(45, f"Writing {name}…")
        written, detail = panel.write_target()
        if not written:
            return False, f"Writing {name}: {detail}"
        stage(70, f"Loading {name} back…")
        reloaded, reason = publish.verify_plan_roundtrip(detail)
        if not reloaded:
            return False, f"Loading {name} back: {reason}"
        return True, ""

    def _auto_parse_after_lock(self) -> None:
        """M139: node 01 owns the import, so it also owns the parse.

        Route A used to parse only when node 02 was opened and Parse was
        clicked, while Route C parsed on import - one action, two places.
        Locking 01 now runs the parse for whichever route node 01 records
        (M163-D1); node 02 is pure review and keeps ``Parse nets`` for a
        netlist edited outside the tool.
        """
        parse = self._panels.get("parse_ict")
        if parse is None or self.model.is_locked("parse_ict"):
            return
        try:
            self._dispatch_parse(parse, notify=False)
        except Exception:      # noqa: BLE001 - a parse must never block a lock
            pass
        # M175: the hints follow the auto-parse (route C included)
        self._refresh_primary_suggestions(parse)
        panel_state = getattr(parse, "state", None)
        state = panel_state() if callable(panel_state) else None
        rows = getattr(state, "rows", None) or []
        if rows:
            parse.note_parsed_on_lock()

    def _unlock_from(self, key: str) -> None:
        """Unlock *key* AND every module after it (M128 rule 4)."""
        keys = sv.enabled_step_keys(self.ict_on(), self.fct_on())
        targets = (keys[keys.index(key):]
                   if key in keys else (key,))
        for target in targets:
            self.model.set_locked(target, False)
        self._persist_state()
        self._sync_visuals()

    # -------------------------------------------------------- visuals
    def _panel_has_content(self, key: str) -> bool:
        """True when the live panel holds more than its schema defaults.

        Badges must react to what the engineer has typed, not only to
        what has already been written back to the model, so this mirrors
        ``YamlBuildModel.module_has_content`` on the panel side.
        """
        panel = self._panels.get(key)
        getter = getattr(panel, "values", None)
        payload = getter() if callable(getter) else None
        if isinstance(payload, dict) and payload:
            defaults = {f.name: f.default for f in
                        model_module.MODULE_FIELDS.get(key, ())}
            for name, default in defaults.items():
                value = payload.get(name, default)
                if str(value if value is not None else "").strip() != \
                        str(default if default is not None else "").strip():
                    return True
        if key == "parse_ict":
            state = panel.state() if hasattr(panel, "state") else None
            if state is not None and (getattr(state, "rows", None)
                                      or getattr(state, "skipped", None)):
                return True
        return False

    def _sync_visuals(self) -> None:
        """Repaint every card without touching the panels (M128)."""
        ict_on, fct_on = self.ict_on(), self.fct_on()
        released = self._apply_save_released()
        for key in sv.STEP_KEYS:
            self.flow.set_step_visual(
                key,
                unused=(not sv.is_step_enabled(key, ict_on, fct_on))
                or self._is_skipped(key),
                locked=(self.model.is_locked(key)
                        or (key == "apply_save" and released)),
                edited=(self.model.module_has_content(key)
                        or self._panel_has_content(key)),
                missing=self._equipment_missing_count() if key == "equipment"
                else 0)
        # M272: a node-07 release flips the loaded plan out of Draft state
        # immediately; keep the Handle Draft button in sync.
        self.refresh_draft_actions()

    def _apply_save_released(self) -> bool:
        """True when node 07 currently shows the RELEASED state."""
        panel = self._panels.get("apply_save")
        state = getattr(panel, "release_state", None)
        return bool(callable(state) and state() == "released")

    def _equipment_missing_count(self) -> int:
        """M188 C: the number of plan-vs-station errors (0 = no badge)."""
        station = self.station_provider() \
            if callable(self.station_provider) else None
        if not isinstance(station, dict):
            return 0
        from mtkgui import station_config
        issues = station_config.check_plan(
            self.model.get_station_resource(), [], station)
        return sum(1 for i in issues if i.severity == "error")

    def rebuild_panels(self) -> None:
        """Throw away every live panel and build fresh ones (M140).

        The widget cache outlived the model reset: after Close Yaml (or a
        project switch) nodes 02/05/06 still showed the previous
        project's nets and sequences because only their ``values`` were
        reloaded.  Rebuilding from the (already reset) model is the
        only reliable way to prove no data leaks across projects.
        """
        for panel in list(self._panels.values()):
            self._panel_host_lay.removeWidget(panel)
            panel.blockSignals(True)
            panel.setParent(None)
            panel.deleteLater()
        self._panels.clear()
        self._design_panel = None
        for step in sv.YAML_STEPS:
            panel = self._make_panel(step.key)
            self._panels[step.key] = panel
            self._panel_host_lay.addWidget(panel)

    def refresh_from_model(self) -> None:
        """Reload every node from the model (Close Yaml / Load Yaml).

        Close Yaml unlocks and empties all modules; loading another
        project clears the previous values, fills the nodes from the
        file and restores the file's lock state.
        """
        self.rebuild_panels()
        design = self.model.get_params("design_input") or {}
        design_panel = self._panels.get("design_input")
        setter = getattr(design_panel, "set_values", None)
        if callable(setter):
            setter(design)
        firmware = self._panels.get("firmware")
        setter = getattr(firmware, "set_values", None)
        if callable(setter):
            setter(self.model.get_params("firmware") or {})
        equipment = self._panels.get("equipment")
        setter = getattr(equipment, "set_values", None)
        if callable(setter):
            setter(self.model.get_station_resource())
        parse = self._panels.get("parse_ict")
        if parse is not None:
            from mtkgui.gui.yamlbuild.parse_nets_v2 import V2ParseState
            state = parse.state()
            if not (state.rows if state is not None else []):
                parse.set_state(V2ParseState())
        self.current = "design_input"
        self.visited = set(self.model.visited) or {"design_input"}
        self.model.visited = set(self.visited)
        self.tree_created = False
        self._refresh()
        self._sync_visuals()
        self.refresh_draft_actions()

    def _refresh(self) -> None:
        """Paint the flowchart state."""
        ict_on, fct_on = self.ict_on(), self.fct_on()
        for step in sv.YAML_STEPS:
            key = step.key
            if not sv.is_step_enabled(key, ict_on, fct_on):
                state = "disabled"
            elif self._is_skipped(key):
                # M102: checked before "editable" - Route C node 02
                state = "skipped"
            elif not self._is_editable(key):
                state = "locked"
            else:
                panel = self._panels.get(key)
                validator = getattr(panel, "validate", None)
                if not callable(validator):
                    state = "editable"
                else:
                    ok, _msg = validator()
                    state = "valid" if ok else "invalid"
            self.flow.set_step_state(key, state)
        self._sync_visuals()
        # v2-11b C: revisiting node 05 re-seeds from the latest 02/04
        # facts only while no saved sequence exists (M262: never
        # overwrite a restored release sequence).
        if self.current == "build_ict":
            panel = self._panels.get("build_ict")
            if panel is not None and not self.model.get_ict_test_cases():
                self._seed_build_ict(panel)
        # M179: revisiting node 06 re-derives its node-04 power rows
        if self.current == "build_fct":
            panel = self._panels.get("build_fct")
            if panel is not None:
                self._seed_build_fct(panel)
                panel.set_firmware_items(
                    (self.model.get_firmware_config() or {}).get("items")
                    or [])
        # v2-17: node 07 always previews the latest model state
        if self.current == "apply_save":
            panel = self._panels.get("apply_save")
            if panel is not None:
                panel.refresh()
        # M272: the Handle Draft button follows the loaded project state.
        self.refresh_draft_actions()

    # --------------------------------------------------------- test hook
    def _mark_visited(self, key: str) -> None:
        """Mirror a node visit into the wizard AND the model (M187)."""
        if key in sv.STEP_KEYS:
            self.visited.add(key)
            self.model.visited.add(key)
            self._persist_state()

    def _persist_state(self) -> None:
        """Write the model state after a wizard-owned change (M187).

        The v1 page owns its own ``_persist`` calls, but the mounted
        wizard is the visible editor now: node visits, draft saves and
        lock changes must reach the same work/state store, otherwise a
        relaunch cannot restore visited / marks / locks.
        """
        try:
            from mtkgui.gui.yamlbuild import store
            store.save_project_state(
                self.model.project_key(), self.model.to_dict())
        except Exception:       # noqa: BLE001 - persistence never breaks GUI
            pass

    def goto(self, key: str) -> None:
        """Programmatic navigation (tests): visit *key* directly."""
        self.current = key
        self._mark_visited(key)
        if key == "equipment":
            # M164: navigation is the same door as opening the dialog
            self._refresh_equipment_nets()
        self._refresh()

    # -------------------------------------------------- M272 Handle Draft
    def set_project_path(self, path: str | Path | None) -> None:
        """Record the YAML currently loaded (None = no YAML loaded)."""
        text = str(path or "").strip()
        if text != self._loaded_project_path:
            self._loaded_project_path = text
            self._draft_path_seen = ""
            self._draft_dismissed = False
        self.refresh_draft_actions()

    def loaded_project_path(self) -> str:
        return self._loaded_project_path

    def draft_state(self) -> str:
        """``none`` / ``release`` / ``draft`` for the loaded YAML."""
        from mtkgui.gui.yamlbuild.draft_actions import draft_state_for
        return draft_state_for(self.model, self._loaded_project_path)

    def refresh_draft_actions(self) -> None:
        """Repaint the Handle Draft button from the loaded project state."""
        path = self._loaded_project_path
        state = self.draft_state()
        if state != "draft":
            self._draft_path_seen = ""
            self._draft_dismissed = False
        elif path and path != self._draft_path_seen:
            self._draft_path_seen = path
            self._draft_dismissed = False
        self.draft_actions.set_state(
            state, path, dismissed=self._draft_dismissed,
            locked=self._run_active)

    def _continue_draft(self) -> None:
        """Continue Draft: dismiss the alert and land on the first
        unfinished node of the loaded draft."""
        if self.draft_state() != "draft" or self._run_active:
            return
        self._draft_dismissed = True
        self.refresh_draft_actions()
        name = Path(self._loaded_project_path).name
        self.task_log.emit("INFO", f"Continue draft: {name}")
        self.goto_next_unlocked()

    def _dismiss_draft(self) -> None:
        """Dismiss: hide the highlight only; the draft stays loaded."""
        if self.draft_state() != "draft" or self._run_active:
            return
        self._draft_dismissed = True
        self.refresh_draft_actions()

    def _discard_draft(self) -> None:
        """Discard Draft: confirm, then ask the owner to delete the draft
        file and reset the GUI to Node 01."""
        if self.draft_state() != "draft" or self._run_active:
            return
        path = self._loaded_project_path
        if not path:
            return
        answer = QMessageBox.question(
            self, "Discard Draft",
            "Discard the loaded draft and restart from Node 01?\n\n"
            f"Draft: {Path(path).name}\n\n"
            "This deletes the draft file and its saved build state. "
            "It cannot be undone.",
            QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No,
            QMessageBox.StandardButton.No)
        if answer != QMessageBox.StandardButton.Yes:
            return
        self.discard_draft_requested.emit(path)

    def goto_next_unlocked(self):
        """Select the first enabled-but-unlocked node (no modal)."""
        for key in sv.enabled_step_keys(self.ict_on(), self.fct_on()):
            if not self.model.is_locked(key):
                self.goto(key)
                return key
        return None

    # ------------------------------------------------- public entry points
    def open_step(self, key: str) -> None:
        """Open one node's dialog (read-only when the node is locked).

        The ``File ▸ Excel`` imports use this to land the operator on
        node 01 after the factory reset.
        """
        self._open_step_dialog(key)

    def select_route(self, route: str) -> None:
        """Check a Design Input route radio: ``files`` / ``excel`` /
        ``mtk_sheet``.

        Only the radio state changes here; the route is persisted by
        node 01's own ``content_changed`` when the operator edits it
        (an import through the panel does so immediately).
        """
        if route not in ("files", "excel", "mtk_sheet"):
            return
        panel = getattr(self, "_design_panel", None)
        if panel is None:
            return
        button = {"files": panel.radio_files, "excel": panel.radio_excel,
                  "mtk_sheet": panel.radio_mtk}[route]
        button.setChecked(True)
        panel._on_route_changed(None)
