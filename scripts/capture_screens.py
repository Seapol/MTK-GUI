#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""Capture GUI screenshots for the User Guide (docs/help/images/).

Run offscreen so it works on CI and without disturbing a desktop:

    QT_QPA_PLATFORM=offscreen python scripts/capture_screens.py

GUI 改版后重跑本脚本即可一键刷新全部截图。新增页面时在
SCREENS 里加一行 (文件名, 取图函数) 即可。
"""
from __future__ import annotations

import os
import sys
from pathlib import Path

# offscreen before QApplication is created (CI-safe, no window flash)
os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

OUT = ROOT / "docs" / "help" / "images"

def _activate(app, window, widget):
    """Make the tab containing *widget* current so its layout gets real
    sizes (offscreen widgets never shown keep a 640x480 default)."""
    tabs = window.tabs
    node = widget
    while node is not None:
        for i in range(tabs.count()):
            if tabs.widget(i) is node:
                tabs.setCurrentIndex(i)
                break
        else:
            node = node.parentWidget()
            continue
        break
    for _ in range(5):
        app.processEvents()


def _grab(app, window, widget, before_grab=None):
    """Grab *widget* at a size where nothing is clipped.

    Offscreen pages that were never current keep their 640x480 default,
    so the page is resized explicitly; if the layout still constrains it
    (nested pages), the whole window is grabbed and cropped to the
    widget, which is the size the user actually sees."""
    _activate(app, window, widget)
    widget.resize(2400, 950)
    for _ in range(3):
        app.processEvents()
    if before_grab is not None:
        before_grab()
        for _ in range(3):
            app.processEvents()
    pix = widget.grab()
    if pix.width() < 1100:                     # layout refused the resize
        window.resize(2640, 1800)
        for _ in range(5):
            app.processEvents()
        top_left = widget.mapTo(window, widget.rect().topLeft())
        pix = window.grab().copy(top_left.x(), top_left.y(),
                                 widget.width(), widget.height())
    return pix


def _before_workflow_shot(app, window):
    """Populate the Test Work Flow screenshot with a Virtual demo run."""
    page = window.workflow_page
    page.workflow_tabs.setCurrentIndex(0)       # ICT pane
    page.run_demo()
    for _ in range(10):
        app.processEvents()
    page.ict.scrollToTop()
    page.ict.horizontalScrollBar().setValue(0)
    for _ in range(3):
        app.processEvents()


def _grab_popup(app, window, which: str):
    """Open one supporting workflow pane in its popup and grab the dialog.

    M267 moved DAQ into an ICT-tab popup and Console into an FCT-tab
    popup; the guide shows the popup window itself, not a tab page.
    """
    page = window.workflow_page
    if which == "daq":
        page.workflow_tabs.setCurrentIndex(0)
        if not getattr(page, "_demo_shot_ready", False):
            page.run_demo()
            page._demo_shot_ready = True
            for _ in range(10):
                app.processEvents()
        dlg = page.open_daq_popup()
        dlg.resize(2400, 950)
    else:
        page.workflow_tabs.setCurrentIndex(1)
        dlg = page.open_console_popup()
        dlg.resize(1423, 678)
    for _ in range(15):
        app.processEvents()
    if which == "daq":
        from PySide6.QtCore import QCoreApplication, QEvent
        QCoreApplication.sendPostedEvents(None, QEvent.Type.DeferredDelete)
        for _ in range(3):
            app.processEvents()
    return dlg.grab()


def _before_yaml_build_shot(app, window):
    """The visible Yaml Build page is the wizard, not the hidden v1 page."""
    wizard = window._yaml_wizard
    wizard.refresh_from_model()
    for _ in range(3):
        app.processEvents()


SCREENS = {
    # main tabs -------------------------------------------------------
    "01_login": lambda app, w: _login(app),
    "02_test_workflow": lambda app, w: _grab(
        app, w, w.workflow_page,
        before_grab=lambda: _before_workflow_shot(app, w)),
    "03_equipment": lambda app, w: _grab(app, w, w.equipment_page),
    "04_yaml_build": lambda app, w: _grab(
        app, w, w._yaml_wizard,
        before_grab=lambda: _before_yaml_build_shot(app, w)),
    # test workflow details -------------------------------------------
    # 10 = the Overall Flow group: project file + the stop-policy
    # checkboxes (the Run Control group itself carries only Run / Stop
    # / Long Run and is visible in 02_test_workflow.png)
    "10_overall_flow":
        lambda app, w: _grab_natural(app, w, w.workflow_page.overall_group),
    "11_power_rails": lambda app, w: _grab_popup(app, w, "daq"),
    "12_console": lambda app, w: _grab_popup(app, w, "console"),
    # instrument configuration windows (real dialogs, equipment ch.) --
    "13_inst_daq973a": lambda app, w: _instrument(app, w, "daq973a"),
    "14_inst_daqm908a": lambda app, w: _instrument(app, w, "m908a_1"),
    "15_inst_daqm907a": lambda app, w: _instrument(app, w, "m907a"),
    "16_inst_u2355a": lambda app, w: _instrument(app, w, "u2355a"),
    "17_inst_n5747a": lambda app, w: _instrument(app, w, "psu"),
    # yaml build: embedded channel allocation tables + block dialogs
    # (the 12-stage sub-stage close-ups are retired with the old flow;
    # 08/09 were unreferenced and deleted)
    "05_channel_allocation":
        lambda app, w: _grab(app, w, w.yaml_build_page.channel_alloc),
    "06_yaml_design_input":
        lambda app, w: _block_dialog(app, w, "design_input"),
    "07_yaml_parse_nets":
        lambda app, w: _block_dialog(app, w, "parse_ict"),
}

_DIALOGS = []


def _instrument(app, window, key: str):
    """Open the real instrument configuration dialog of the Equipment
    page (non-modal, offscreen) so it can be grabbed."""
    from mtkgui.equipment_page import _InstrumentDialog
    while _DIALOGS:                          # close the previous one
        _DIALOGS.pop().close()
    page = window.equipment_page
    cfg = page.configs[key]
    dlg = _InstrumentDialog(window, cfg["title"], cfg["fields"], key,
                            page.virtual_mode, manual=False, config=cfg)
    dlg.set_connected(page._instrument_connections.get(key, False))
    dlg.resize(dlg.sizeHint().expandedTo(dlg.size()))
    dlg.show()
    for _ in range(5):
        app.processEvents()
    _DIALOGS.append(dlg)
    return dlg


def _block_dialog(app, window, key: str):
    """Open one Yaml Build block config dialog (non-modal, offscreen)
    so it can be grabbed.  NOTE: BlockFlowWidget.open_dialog() runs a
    modal exec() - construct the BlockConfigDialog directly instead."""
    from mtkgui.gui.yamlbuild.blocks import BlockConfigDialog
    while _DIALOGS:                          # close the previous one
        _DIALOGS.pop().close()
    page = window.yaml_build_page
    net = page.model.imported.get("net") or {}
    dlg = BlockConfigDialog(
        key, page.model.get_params(key) or {}, page,
        net_source=(net.get("raw", ""), Path(net.get("file", "")).name)
        if key == "parse_ict" else None,
        panel_state=None)
    dlg.resize(dlg.sizeHint().expandedTo(dlg.size()))
    dlg.show()
    for _ in range(5):
        app.processEvents()
    _DIALOGS.append(dlg)
    return dlg


def _login(app):
    from mtkgui import permissions
    from mtkgui.gui import identity
    # The guide shows the first-start dialog: no Cancel button, sanitized
    # identity, and the Ocean theme used by every other guide screenshot.
    orig_station = identity.get_station_id
    orig_user = identity.get_user
    orig_theme = permissions.saved_theme
    identity.get_station_id = lambda: "STN-DEMO-01"
    identity.get_user = lambda: "Admin"
    permissions.saved_theme = lambda: "Ocean"
    try:
        dlg = permissions.LoginDialog(allow_cancel=False)
        dlg.resize(dlg.sizeHint().expandedTo(dlg.size()))
        return dlg
    finally:
        identity.get_station_id = orig_station
        identity.get_user = orig_user
        permissions.saved_theme = orig_theme


def _find(page, keyword: str):
    """First child widget whose objectName / windowTitle / QGroupBox
    title contains the keyword (case-insensitive); falls back to the
    page itself."""
    kw = keyword.lower()
    from PySide6.QtWidgets import QWidget, QGroupBox
    for child in page.findChildren(QWidget):
        titles = [child.objectName(), child.windowTitle()]
        if isinstance(child, QGroupBox):
            titles.append(child.title())
        for attr in titles:
            if attr and kw in attr.lower():
                return child
    return page


EXAMPLE_ICT = (ROOT / "examples" / "ict_96624"
               / "S32N79-RDB-S_96624_EVT-Proto-1_HW-A_SW-A_rev-1.0.0.yaml")
#: the FCT sample carries both an ICT test-case table and an FCT sequence
EXAMPLE_RICH = (ROOT / "examples" / "fct_frdm_imx93"
                / "FRDM-IMX93_96411_EVT-Proto-1_HW-Rev-A_SW-Rev-A_rev-1.0.0.yaml")
EXAMPLE_FCT = (ROOT / "examples" / "fct_frdm_imx93"
               / "FRDM-IMX93_96411_EVT-Proto-1_HW-Rev-A_SW-Rev-A_rev-1.0.0.yaml")


def _load_plan(app, window, path: Path):
    """Load one example plan through the SAME loader the GUI uses, then
    run it in Virtual mode so the shots show a filled plan instead of an
    empty page."""
    from mtkgui import project_config

    cfg = project_config.load_config(path)
    if isinstance(cfg, dict) and ("yaml_build" in cfg or "plan" in cfg):
        # published plan YAML (plan + yaml_build): the same model apply
        # and projection the GUI's File > Load Yaml performs (M254h).
        model = window.yaml_build_page.model
        errors = model.apply_yaml_dict(cfg, validate_no_ui=False)
        if errors:
            raise RuntimeError("; ".join(str(e) for e in errors))
        window._yaml_config = cfg
        window._yaml_plan_errors = []
        window._project_path = str(path)
        project_config.sync_product_identity(
            cfg, window.workflow_page, model)
        window._project_plan_to_workflow()
        window._sync_rails_to_workflow()
        window.yaml_build_page.refresh_all()
        wizard = getattr(window, "_yaml_wizard", None)
        if wizard is not None:
            wizard.refresh_from_model()
        window.yaml_build_page.apply_load_gating()
        window.yaml_build_page.model.changed = False
        try:
            from mtkgui import report_paths
            report_paths.set_current_project(
                report_paths.project_label_for(str(path)))
        except Exception:                    # noqa: BLE001 - cosmetic
            pass
        try:
            window.capture_buffer.bind_project(str(path))
        except Exception:                    # noqa: BLE001 - cosmetic
            pass
        window.workflow_page.set_project_file(str(path))
    else:
        project_config.apply_config(cfg, window.workflow_page,
                                    window.equipment_page,
                                    window.yaml_build_page.model)
    window.workflow_page.set_mode("Virtual")
    # the tables read the model, and the model only repaints after an
    # explicit refresh (same call the GUI makes on 'Load current yaml')
    window.yaml_build_page.refresh_all()
    wizard = getattr(window, "_yaml_wizard", None)
    if wizard is not None:
        wizard.refresh_from_model()
    for _ in range(5):
        app.processEvents()
    return cfg


def _grab_natural(app, window, widget):
    """Grab a widget at its laid-out size (for the compact Overall Flow
    group; resizing it to a full page leaves a tall empty box)."""
    for _ in range(5):
        app.processEvents()
    return widget.grab()


def _capture_examples(app, window) -> list[tuple[str, str]]:
    """Reference-plan screenshots: a loaded ICT plan, its rails waveform
    after a Virtual run, the Parse Nets block, and the FCT plan."""
    failures: list[tuple[str, str]] = []
    save = __import__("PySide6.QtGui", fromlist=["QImage"])

    def shot(name, widget, full_page=False):
        try:
            if full_page:
                _activate(app, window, widget)
                widget.resize(2400, 950)
                for _ in range(3):
                    app.processEvents()
                pix = widget.grab()
            else:
                pix = widget.grab()
            path = OUT / f"{name}.png"
            if not pix.save(str(path), "PNG"):
                failures.append((name, "save failed"))
            else:
                print(f"captured {path.name} "
                      f"({pix.width()}x{pix.height()})")
        except Exception as exc:                 # noqa: BLE001
            failures.append((name, repr(exc)))
        return save

    # pass 1 - FCT FRDM-IMX93 (first, so the shot shows Pending rows and
    # no measurements inherited from the other plan)
    _load_plan(app, window, EXAMPLE_FCT)
    shot("32_example_fct_plan", window.workflow_page)

    # pass 2 - ICT 96624, run so the rails chart has a waveform
    _load_plan(app, window, EXAMPLE_ICT)
    window.workflow_page.run_demo()
    for _ in range(10):
        app.processEvents()
    # the run leaves the ICT table scrolled to the last row; the guide
    # shows the first rows (impedance -> power), so scroll back to top
    try:
        window.workflow_page.ict.scrollToTop()
        app.processEvents()
    except Exception:                        # noqa: BLE001 - cosmetic
        pass
    shot("02_test_workflow", window.workflow_page)
    shot("11_power_rails", window.workflow_page.open_daq_popup())
    shot("04_yaml_build", window._yaml_wizard, full_page=True)
    shot("05_channel_allocation", window.yaml_build_page.channel_alloc)
    return failures


# ------------------------------------------------------------------ panels
#: Pages and dialogs that no chapter used to illustrate.  Every builder
#: reuses the layout-audit factories or the demo builders, so a shot needs
#: no hand-clicking and no hardware.  A builder that raises is reported
#: and skipped - it never aborts the run.
def _shot_panel(app, name: str, widget, pad: int = 0) -> str:
    widget.resize(widget.sizeHint().expandedTo(widget.minimumSizeHint()))
    if widget.width() < 1100:
        widget.resize(1200, max(widget.height(), 1000))
    for _ in range(5):
        app.processEvents()
    pix = widget.grab()
    if pix.isNull():
        raise RuntimeError("empty grab")
    path = OUT / f"{name}.png"
    if not pix.save(str(path), "PNG"):
        raise RuntimeError("save failed")
    return f"captured {path.name} ({pix.width()}x{pix.height()})"


def _station_bar(app, window):
    """Equipment page: the station save / identify / help action bar."""
    page = window.equipment_page
    return page.btn_apply_save.parentWidget()


def _audit_page(app, window):
    from mtkgui.gui.layout_audit import _factory_audit_page
    return _factory_audit_page()


def _case_page(app, window):
    from mtkgui.gui.case_editor import CaseEditorPage
    page = CaseEditorPage(str(EXAMPLE_ICT))
    page.interactive = False
    return page


def _config_page(app, window):
    from mtkgui.gui.config_page import ConfigPage
    page = ConfigPage(str(EXAMPLE_ICT))
    page.interactive = False
    return page


def _report_page(app, window):
    from datetime import datetime, timedelta
    from mtkgui.engine.metrics import MetricsEngine, TestRecord
    from mtkgui.engine.results import StepStatus
    from mtkgui.gui.report_page import ReportPage
    t0 = datetime(2026, 12, 1, 9, 0, 0)
    eng = MetricsEngine()
    rows = [("PWR 1V8 Voltage", StepStatus.PASS, 1.80, 0.9),
            ("PWR 3V3 Voltage", StepStatus.PASS, 3.30, 1.0),
            ("PWR 1V8 Voltage", StepStatus.PASS, 1.81, 0.9),
            ("PWR 3V3 Voltage", StepStatus.FAIL, None, 4.0),
            ("CLK1 32.768kHz", StepStatus.PASS, 32.768, 0.6),
            ("PWR 1V8 Voltage", StepStatus.PASS, 1.79, 0.8)]
    for i, (name, status, measured, dur) in enumerate(rows):
        eng.add(TestRecord(name=name, status=status, duration_s=dur,
                           measured=measured, ts=t0 + timedelta(minutes=12 * i),
                           batch="B001", station="STN"))
    page = ReportPage(eng)
    page.interactive = False
    page.refresh()
    return page


def _node_dialog(app, window, key: str):
    """The real node-0x panel of the Yaml Build wizard.

    ``_open_step_dialog()`` builds a modal frame and ends in ``exec()``;
    the panel inside it is the production widget and is what the guide
    needs to show, so the harness asks the wizard for the panel itself.
    """
    wiz = window._yaml_wizard
    panel = (wiz._panels or {}).get(key)
    if panel is None:
        panel = wiz._make_panel(key)
        wiz._panels = getattr(wiz, "_panels", {}) or {}
        wiz._panels[key] = panel
    try:                       # the wizard's own seeding, same as a click
        if key == "build_ict":
            cases = _rich_yaml_state().get("ict_test_cases") or []
            if cases:
                wiz.model.set_ict_test_cases(cases)
            wiz._seed_build_ict(panel)
        elif key == "build_fct":
            wiz._seed_build_fct(panel)
        elif key == "equipment":
            wiz._refresh_equipment_nets()
        elif key == "firmware":
            _seed_firmware(panel)
        elif key == "apply_save":
            panel.refresh()
    except Exception as exc:                    # noqa: BLE001
        print(f"  seed {key} skipped: {exc!r}")
    # a child of the (hidden) wizard cannot be grabbed - promote it
    panel.setParent(None)
    return panel


def _rich_yaml_state() -> dict:
    """yaml_build_state of the sample that carries real test cases."""
    import yaml
    with open(EXAMPLE_RICH, encoding="utf-8") as fh:
        return (yaml.safe_load(fh) or {}).get("yaml_build_state") or {}


def _seed_firmware(panel) -> None:
    """One representative flash item so the shot is not an empty list."""
    from mtkgui.gui.yamlbuild.firmware_config import default_item
    item = default_item()
    item.update({"id": "fw-1", "name": "FAT-OOBE", "method": "cli"})
    item["cli"].update({
        "working_dir": "firmware\\imx93",
        "command": "uuu -b emmc_all flash.bin",
        "pass_keywords": ["SUCCESSFUL"],
        "fail_keywords": ["ERROR"],
    })
    panel.set_values({"items": [item]})


PANEL_SCREENS = {
    "07_station_equipment": _station_bar,
    "11_reports_page": _report_page,
    "12_audit_page": _audit_page,
    "13_case_editor": _case_page,
    "13_config_page": _config_page,
    "steps_03_firmware": lambda app, w: _node_dialog(app, w, "firmware"),
    "steps_04_station_resource":
        lambda app, w: _node_dialog(app, w, "equipment"),
    "steps_05_build_ict": lambda app, w: _node_dialog(app, w, "build_ict"),
    "steps_06_build_fct": lambda app, w: _node_dialog(app, w, "build_fct"),
    "steps_07_apply_save": lambda app, w: _node_dialog(app, w, "apply_save"),
}


#: which example plan a panel shot needs in order to show real rows
PLAN_FOR = {
    "steps_05_build_ict": "RICH",
    "steps_06_build_fct": "RICH",
}


def _capture_panels(app, window) -> list[tuple[str, str]]:
    failures: list[tuple[str, str]] = []
    current_plan = None
    for name, build in PANEL_SCREENS.items():
        try:
            want = PLAN_FOR.get(name)
            if want and want != current_plan:
                _load_plan(app, window, {"ICT": EXAMPLE_ICT,
                                         "FCT": EXAMPLE_FCT,
                                         "RICH": EXAMPLE_RICH}[want])
                current_plan = want
                while _DIALOGS:
                    _DIALOGS.pop().close()
            while _DIALOGS:
                _DIALOGS.pop().close()
            widget = build(app, window)
            if hasattr(widget, "show"):
                widget.show()
            print(_shot_panel(app, name, widget))
        except Exception as exc:                    # noqa: BLE001
            failures.append((name, repr(exc)))
    while _DIALOGS:
        _DIALOGS.pop().close()
    return failures


def _parse_only(argv: list[str]) -> list[str] | None:
    """Parse ``--only a,b`` / ``--only=a,b``; None when not requested."""
    for index, arg in enumerate(argv):
        if arg == "--only":
            if index + 1 >= len(argv):
                return []
            return [item.strip() for item in argv[index + 1].split(",") if item.strip()]
        if arg.startswith("--only="):
            return [item.strip() for item in arg.split("=", 1)[1].split(",") if item.strip()]
    return None


def main() -> int:
    from PySide6.QtWidgets import QApplication
    from mtkgui.main_window import MainWindow

    only = _parse_only(sys.argv[1:])
    if only is not None:
        if not only:
            print("--only requires at least one screen name", file=sys.stderr)
            return 2
        unknown = [name for name in only if name not in SCREENS]
        if unknown:
            print("FAILED unknown --only screen(s): " + ", ".join(unknown),
                  file=sys.stderr)
            return 2

    app = QApplication.instance() or QApplication(sys.argv)
    window = MainWindow(role="Supervisor", mode="Virtual")
    # Do not launch the first-open host auto-detect probe: a screenshot
    # run must not mutate the station config or leave a QThread running.
    try:
        window.equipment_page._host_detect_once = True
    except Exception:                        # noqa: BLE001 - cosmetic
        pass
    # 2240px wide: the five workflow cards get ~430 px each so every
    # card title fits ONE line (the card height is locked at 46 px -
    # wrapped titles would clip, user directive 2026-10-14)
    window.resize(2640, 1800)
    window.show()
    # user directive 2026-10-14: ALL guide screenshots use the Ocean
    # theme.  Apply the stylesheet DIRECTLY - apply_gui_theme() would
    # persist the choice into the user's QSettings.
    from mtkgui.style import build_qss
    app.setStyleSheet(build_qss("Ocean"))
    MainWindow._applied_theme = "Ocean"
    # give the tab area the bulk of the vertical space (screenshots
    # should show the pages, not a squeezed strip); run twice so the
    # post-paint minimum-height locks are already in place
    for _ in range(2):
        try:
            window.splitter.setSizes([60, 100000, 140])
        except Exception:                        # noqa: BLE001 - cosmetic
            pass
        for _ in range(5):
            app.processEvents()

    OUT.mkdir(parents=True, exist_ok=True)
    tabs = window.tabs
    saved = tabs.currentIndex()

    # load the ICT reference plan FIRST: an empty model would produce
    # screenshots of blank tables (user direction 2026-11-25 - every
    # guide shot must show real content)
    try:
        _load_plan(app, window, EXAMPLE_ICT)
    except Exception as exc:                   # noqa: BLE001
        print(f"example plan not loaded: {exc}", file=sys.stderr)

    failures = []
    selected = ([(name, SCREENS[name]) for name in only]
                if only is not None else list(SCREENS.items()))
    for name, getter in selected:
        try:
            widget = getter(app, window)
            app.processEvents()
            if widget is None:
                failures.append((name, "widget not found"))
                continue
            pix = widget if hasattr(widget, "save") \
                else widget.grab()
            path = OUT / f"{name}.png"
            if not pix.save(str(path), "PNG"):
                failures.append((name, "save failed"))
            else:
                print(f"captured {path.name} ({pix.width()}x{pix.height()})")
        except Exception as exc:                 # noqa: BLE001
            failures.append((name, repr(exc)))

    for attr in ("_daq_dialog", "_console_dialog"):
        dlg = getattr(window.workflow_page, attr, None)
        if dlg is not None:
            dlg.close()
    while _DIALOGS:                          # close the last grabbed dialog
        _DIALOGS.pop().close()
    tabs.setCurrentIndex(saved)
    app.processEvents()

    if only is None:
        if "--examples" in sys.argv:
            failures += _capture_examples(app, window)
        if "--panels" in sys.argv:
            failures += _capture_panels(app, window)

    # Close the window through its normal cleanup path so no worker
    # QThread is still running when the interpreter tears Qt down.
    try:
        window.yaml_build_page.model.changed = False
    except Exception:                        # noqa: BLE001 - best effort
        pass
    window.close()
    for _ in range(5):
        app.processEvents()
    # Wait for any screenshot-triggered probe worker to wind down before
    # Python tears the Qt objects down (avoids "QThread destroyed while
    # running" aborts on exit).
    try:
        from PySide6.QtCore import QThread
        for thread in window.findChildren(QThread):
            if thread.isRunning():
                if not thread.wait(15000):
                    thread.terminate()
                    thread.wait(1000)
    except Exception:                        # noqa: BLE001 - best effort
        pass
    app.quit()

    for name, why in failures:
        print(f"FAILED {name}: {why}", file=sys.stderr)
    return 1 if failures else 0


if __name__ == "__main__":
    raise SystemExit(main())
