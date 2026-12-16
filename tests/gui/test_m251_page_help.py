# -*- coding: utf-8 -*-
"""M251: every module page carries one Help entry for its own chapter.

Before this, only the Equipment page, the Console panel and the node
windows had a Help control; Test Work Flow, Yaml Build, Reports, Audit,
Case Editor and Config were reachable from the Help menu only, so a user
standing on the page had no in-place route to the text that explains it.

The test drives the real button: the render is monkeypatched (no browser,
no temp HTML churn) and the assertion is on the topic key the click
actually asked for, so a copy-pasted wrong key fails here.
"""
from __future__ import annotations

import pathlib
import time

import pytest

from mtkgui.gui import help_content as hc
from mtkgui.gui.help_entry import HELP_BUTTON_NAME, chapter_title

HELP_ROOT = pathlib.Path(hc.__file__).resolve().parents[2] / "docs" / "help"
YAML_RICH = ("examples/fct_frdm_imx93/"
             "FRDM-IMX93_96411_EVT-Proto-1_HW-Rev-A_SW-Rev-A_rev-1.0.0.yaml")


# ------------------------------------------------------------ builders
def _from_main_window(which: str):
    from mtkgui.main_window import MainWindow
    window = MainWindow()
    if which == "workflow":
        page = window.workflow_page
    else:
        # M254g: the Yaml Build page builds lazily - ask for it first
        window.yaml_build_page
        page = window._yaml_wizard
    return window, page


def _report_page():
    from mtkgui.engine.metrics import MetricsEngine
    from mtkgui.gui.report_page import ReportPage
    return ReportPage(MetricsEngine())


def _audit_page():
    from mtkgui.gui.layout_audit import _factory_audit_page
    return _factory_audit_page()


def _case_page():
    from mtkgui.gui.case_editor import CaseEditorPage
    page = CaseEditorPage(YAML_RICH)
    page.interactive = False
    return page


def _config_page():
    from mtkgui.gui.config_page import ConfigPage
    page = ConfigPage(YAML_RICH)
    page.interactive = False
    return page


#: (surface label, topic key, builder) - one row per module that gained a
#: Help entry, the topic being the chapter the button must open
ENTRIES = [
    ("workflow", "test_workflow", lambda: _from_main_window("workflow")),
    ("yaml_build", "yaml_build", lambda: _from_main_window("yaml")),
    ("reports", "reports_logs", _report_page),
    ("audit", "audit_security", _audit_page),
    ("cases", "case_editor_config", _case_page),
    ("config", "case_editor_config", _config_page),
]


def _click_and_capture(qapp, monkeypatch, button):
    """Click a Help button and return (topics asked, files opened)."""
    asked: list[str] = []
    opened: list[str] = []

    def fake_render(topic):
        asked.append(topic)
        return __file__            # any existing path satisfies the launcher

    from PySide6.QtGui import QDesktopServices
    monkeypatch.setattr(hc, "render_topic", fake_render)
    monkeypatch.setattr(
        QDesktopServices, "openUrl",
        staticmethod(lambda url: opened.append(url.toLocalFile()) or True))

    button.click()
    # the render runs on a worker thread and comes back as a queued
    # signal, so spin until the browser call lands (or the budget ends)
    deadline = time.time() + 5.0
    while not opened and time.time() < deadline:
        qapp.processEvents()
        time.sleep(0.01)
    return asked, opened


# ------------------------------------------------------------- the test
@pytest.mark.parametrize("label,topic,build",
                         ENTRIES, ids=[e[0] for e in ENTRIES])
def test_each_module_page_opens_its_own_chapter(qapp, monkeypatch,
                                                label, topic, build):
    built = build()
    owner, page = built if isinstance(built, tuple) else (None, built)

    button = getattr(page, "btn_help", None)
    assert button is not None, f"{label}: no Help button on the page"
    assert button.objectName() == HELP_BUTTON_NAME
    assert chapter_title(topic) in button.toolTip()

    asked, opened = _click_and_capture(qapp, monkeypatch, button)
    assert asked == [topic], f"{label}: clicked into {asked}"
    assert opened, f"{label}: nothing was opened"

    (owner or page).deleteLater()


def test_help_targets_are_registered_chapters_on_disk():
    files = {key: name for key, _label, name in hc.CHAPTERS}
    for label, topic, _build in ENTRIES:
        assert topic in files, f"{label}: {topic} is not a chapter key"
        assert (HELP_ROOT / files[topic]).exists(), label


def test_one_help_button_per_page():
    """Two Help controls on one page would make the tooltip ambiguous."""
    from PySide6.QtWidgets import QWidget
    page = _audit_page()
    found = [w for w in page.findChildren(QWidget)
             if w.objectName() == HELP_BUTTON_NAME]
    assert len(found) == 1
    page.deleteLater()


def test_every_help_entry_call_site_uses_a_registered_topic():
    """M253: the button mapping is only as good as the topic strings at the
    call sites, so read them out of the source and check every one."""
    import re
    from pathlib import Path

    import mtkgui

    root = Path(mtkgui.__file__).parent
    pattern = re.compile(r'help_entry\(\s*self\s*,\s*"([^"]+)"')
    found: dict[str, list[str]] = {}
    for path in root.rglob("*.py"):
        for topic in pattern.findall(path.read_text(encoding="utf-8")):
            found.setdefault(topic, []).append(path.name)
    assert found, "no help_entry call site found - did the API change?"
    for topic, files in found.items():
        assert topic in hc.HELP_TOPICS, f"{topic} ({files}) is not a chapter key"
    # the six module pages this milestone added, plus the two extras
    assert {"test_workflow", "yaml_build", "reports_logs", "audit_security",
            "case_editor_config"} <= set(found)


def test_every_wizard_node_topic_exists():
    """Each node panel key must resolve to its own steps/ page."""
    for key, name in hc.STEP_TOPICS.items():
        assert (HELP_ROOT / name).exists(), key
    assert len(hc.STEP_TOPICS) == 7
