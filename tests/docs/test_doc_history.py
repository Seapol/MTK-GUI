# -*- coding: utf-8 -*-
"""M259 — guards for the User Guide code-baseline history ledger."""
from __future__ import annotations

import importlib.util
import subprocess
import sys
from pathlib import Path

import yaml

ROOT = Path(__file__).resolve().parents[2]
HELP_DIR = ROOT / "docs" / "help"
LEDGER = HELP_DIR / "doc_history.yaml"


def _load_ledger() -> dict:
    return yaml.safe_load(LEDGER.read_text(encoding="utf-8"))


def _help_markdown_files() -> set[str]:
    result: set[str] = set()
    for folder in (HELP_DIR, HELP_DIR / "steps", HELP_DIR / "ref"):
        for path in folder.glob("*.md"):
            if path.name in ("doc_history.md", "manifest.md"):
                continue
            result.add(path.relative_to(HELP_DIR).as_posix())
    return result


def _help_image_files() -> set[str]:
    return {
        p.name for p in (HELP_DIR / "images").iterdir()
        if p.is_file() and not p.name.startswith("manifest")
    }


def _load_freshness_module():
    path = ROOT / "tools" / "doc_freshness.py"
    spec = importlib.util.spec_from_file_location("doc_freshness", path)
    assert spec is not None and spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def test_doc_history_check_passes() -> None:
    proc = subprocess.run(
        [sys.executable, "tools/doc_freshness.py", "--check"],
        cwd=ROOT,
        capture_output=True,
        text=True,
    )
    assert proc.returncode == 0, proc.stdout + proc.stderr


def test_every_help_markdown_is_tracked() -> None:
    data = _load_ledger()
    assert set(data["chapters"].keys()) == _help_markdown_files()


def test_every_help_image_is_tracked() -> None:
    data = _load_ledger()
    assert set(data["images"].keys()) == _help_image_files()


def test_status_thresholds() -> None:
    module = _load_freshness_module()
    thresholds = _load_ledger()["thresholds"]
    assert module.classify_status(0, 0, thresholds) == "CURRENT"
    assert module.classify_status(5, 0, thresholds) == "WARN"
    assert module.classify_status(0, 7, thresholds) == "WARN"
    assert module.classify_status(9, 13, thresholds) == "WARN"
    assert module.classify_status(10, 0, thresholds) == "STALE"
    assert module.classify_status(0, 14, thresholds) == "STALE"