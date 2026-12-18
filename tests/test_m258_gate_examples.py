# -*- coding: utf-8 -*-
"""M258: the iron-rules gate must not block the shipped examples tree.

``build_windows.ps1`` copies the repository's ``examples/`` folder into
``dist\\<bundle>\\examples`` - the demo assets beside the exe include
helper Python scripts (``scripts/bt_adv.py``).  The gate has to accept
those while still flagging any other ``.py`` leak in a deployment dir.
"""
from __future__ import annotations

import importlib.util
from pathlib import Path

REPO = Path(__file__).resolve().parents[1]


def _load_gate():
    spec = importlib.util.spec_from_file_location(
        "rules_gate", REPO / "tools" / "rules_gate.py")
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


def test_examples_tree_is_exempt(tmp_path):
    gate = _load_gate()
    demo = (tmp_path / "dist" / "MTK_GUI" / "examples" / "fct_frdm_imx93"
            / "assets" / "scripts")
    demo.mkdir(parents=True)
    (demo / "bt_adv.py").write_text("print('demo')\n", encoding="utf-8")
    assert gate.check(tmp_path) == []


def test_python_source_outside_examples_still_flagged(tmp_path):
    gate = _load_gate()
    leak = tmp_path / "dist" / "MTK_GUI" / "_internal" / "mtkgui"
    leak.mkdir(parents=True)
    (leak / "leak.py").write_text("x = 1\n", encoding="utf-8")
    errors = gate.check(tmp_path)
    assert len(errors) == 1
    assert "leak.py" in errors[0]


def test_file_named_examples_is_not_exempt(tmp_path):
    """Only the ``examples/`` FOLDER is exempt, not a file called *.py."""
    gate = _load_gate()
    pkg = tmp_path / "dist" / "MTK_GUI" / "_internal" / "examples.py"
    pkg.parent.mkdir(parents=True)
    pkg.write_text("x = 1\n", encoding="utf-8")
    errors = gate.check(tmp_path)
    assert len(errors) == 1
    assert "examples.py" in errors[0]