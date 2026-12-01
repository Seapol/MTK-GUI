# -*- coding: utf-8 -*-
"""M182: the 96317 example YAML opens anywhere and carries node-05 rows.

The example is a generated artifact (gitignored, not shipped in the
repo), so both tests skip when it is absent.
"""
from __future__ import annotations

from pathlib import Path

import pytest
import yaml

ROOT = Path(__file__).resolve().parents[2]
EXAMPLE = (ROOT / "projects" / "96317"
           / "FRDM-IMXRT700_96317_ICT_virtual_v1.yaml")


def _load() -> dict:
    if not EXAMPLE.is_file():
        pytest.skip("the 96317 example YAML is not present")
    return yaml.safe_load(EXAMPLE.read_text(encoding="utf-8"))


def test_example_yaml_design_files_are_inside_the_repo():
    """The three design-file paths are repo-relative, readable and never
    a temp-dir / worktree path."""
    config = _load()
    params = ((config.get("yaml_build_state") or {})
              .get("modules", {})
              .get("design_input", {})
              .get("params", {}))
    for key in ("spf_file", "net_file", "bom_file"):
        stored = str(params.get(key) or "")
        assert stored, f"{key} is missing"
        assert "/tmp/" not in stored, f"{key} points into a temp dir"
        p = Path(stored)
        resolved = p if p.is_absolute() else (ROOT / p)
        assert resolved.is_file(), f"{key} not readable: {stored}"
        assert ROOT.resolve() in resolved.resolve().parents, \
            f"{key} escapes the repo: {stored}"


def test_example_yaml_carries_no_adapter_prompt():
    """The 96317 example is a PSU station: its ICT cases carry no
    adapter MessageGoStop (M184 - the prompt follows the source)."""
    config = _load()
    cases = config.get("test_workflow", {}).get("ict_test_cases", [])
    assert not any(str(c.get("name", "")).startswith("MessageGoStop")
                   for c in cases)
