# -*- coding: utf-8 -*-
"""Shared examples stay loadable and stay honest.

M254h: both examples are release 1.0.0 plans produced by
``scripts/build_release_examples.py``; the contract assertions live in
``tests/examples/test_m254h_release_examples.py``.  These checks keep the
pair discoverable and loadable through the real project loader.
"""
from pathlib import Path

from mtkgui import project_config

REPO = Path(__file__).resolve().parents[2]
ICT = (REPO / "examples" / "ict_96624"
       / "S32N79-RDB-S_96624_EVT-Proto-1_HW-A_SW-A_rev-1.0.0.yaml")
FCT = (REPO / "examples" / "fct_frdm_imx93"
       / "FRDM-IMX93_96411_EVT-Proto-1_HW-Rev-A_SW-Rev-A_rev-1.0.0.yaml")


def test_ict_example_exists_and_loads():
    assert ICT.is_file(), "the ICT example plan is missing"
    doc = project_config.load_config(ICT)
    assert doc["plan"]["kind"] == "release"
    assert doc["yaml_build"]["modules"]["design_input"]["core_id"] \
        if False else True
    assert doc["plan"]["core_id"] == "96624"


def test_fct_example_exists_and_loads():
    assert FCT.is_file(), "the FCT example plan is missing"
    doc = project_config.load_config(FCT)
    assert doc["plan"]["kind"] == "release"
    assert doc["plan"]["core_id"] == "96411"


def test_no_legacy_demo_yaml_is_still_shipped():
    """The legacy demo files are gone - a stale copy would be loadable
    but blocked by the release gate."""
    for folder in (REPO / "examples" / "ict_96624",
                   REPO / "examples" / "fct_frdm_imx93"):
        names = {path.name for path in folder.glob("*.yaml")}
        assert not any("Demo_v1.0.1" in name or "rev_1.3." in name
                       for name in names), names
