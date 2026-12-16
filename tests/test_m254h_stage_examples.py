# -*- coding: utf-8 -*-
"""M254h: stage the shipped examples beside the executable.

``scripts/stage_examples.py`` copies ``examples/`` into
``<dist>/MTK_GUI/examples`` for the Windows build, skips runtime junk and
fails loudly when a required entry is missing.
"""
from __future__ import annotations

import shutil
from pathlib import Path

import pytest

REPO = Path(__file__).resolve().parents[1]
ICT_RELEASE = "S32N79-RDB-S_96624_EVT-Proto-1_HW-A_SW-A_rev-1.0.0.yaml"
FCT_RELEASE = "FRDM-IMX93_96411_EVT-Proto-1_HW-Rev-A_SW-Rev-A_rev-1.0.0.yaml"


def _stage_module():
    import importlib.util

    path = REPO / "scripts" / "stage_examples.py"
    spec = importlib.util.spec_from_file_location("stage_examples", path)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def _copy_examples(tmp_path) -> Path:
    src = tmp_path / "examples"
    shutil.copytree(REPO / "examples", src)
    return src


def test_stage_copies_and_skips_runtime_junk(tmp_path):
    module = _stage_module()
    src = _copy_examples(tmp_path)
    # plant the runtime junk the build must never ship
    (src / "ict_96624" / "__pycache__").mkdir()
    (src / "ict_96624" / "__pycache__" / "x.pyc").write_bytes(b"junk")
    (src / "ict_96624" / "fat_result.json").write_text("{}")
    dst = tmp_path / "dist" / "MTK_GUI" / "examples"
    count = module.stage_examples(src, dst)
    assert count > 0
    assert (dst / "ict_96624" / ICT_RELEASE).is_file()
    assert (dst / "fct_frdm_imx93" / FCT_RELEASE).is_file()
    assert (dst / "fct_frdm_imx93" / "assets").is_dir()
    assert not (dst / "ict_96624" / "__pycache__").exists()
    assert not (dst / "ict_96624" / "fat_result.json").exists()


def test_stage_reports_every_missing_required_entry(tmp_path):
    module = _stage_module()
    src = _copy_examples(tmp_path)
    (src / "ict_96624" / ICT_RELEASE).unlink()
    dst = tmp_path / "dst"
    with pytest.raises(FileNotFoundError) as excinfo:
        module.stage_examples(src, dst)
    assert ICT_RELEASE in str(excinfo.value)


def test_stage_reports_a_missing_ict_design_file(tmp_path):
    """The five design files beside the ICT release are required."""
    module = _stage_module()
    src = _copy_examples(tmp_path)
    (src / "ict_96624" / "SPF-96624_A.pdf").unlink()
    with pytest.raises(FileNotFoundError) as excinfo:
        module.stage_examples(src, tmp_path / "dst")
    assert "ict_96624/SPF-96624_A.pdf" in str(excinfo.value)


def test_design_files_validation_is_unconditional(tmp_path):
    """A missing examples/design_files/ fails the build - it is not
    checked only when the folder happens to exist."""
    module = _stage_module()
    src = _copy_examples(tmp_path)
    shutil.rmtree(src / "design_files")
    with pytest.raises(FileNotFoundError) as excinfo:
        module.stage_examples(src, tmp_path / "dst")
    message = str(excinfo.value)
    assert "design_files/README.md" in message
    assert "design_files/29420/BOM-750-29420.xlsx" in message
    assert "design_files/97122/spf-97122_A.pdf" in message


def test_spec_stages_examples_beside_the_exe():
    """The PyInstaller spec itself must stage examples/ (DISTPATH)."""
    spec = (REPO / "MTK_GUI_windows.spec").read_text(encoding="utf-8")
    assert "stage_examples(" in spec
    assert "DISTPATH" in spec
    assert "stage_examples" in spec.split("DISTPATH")[0] or \
        "stage_examples" in spec
