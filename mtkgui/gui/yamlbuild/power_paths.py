# -*- coding: utf-8 -*-
"""M179: one prompt per flow; MTK drives the PSU only when it owns it.

No Qt import.  The prompt boxes on node 04 are the single source:

* :func:`prompt_lines` - one GoStop per non-blank line;
* :func:`ict_power` - the ICT power block (on / off lines + PSU flag);
* :func:`fct_head_steps` / :func:`fct_tail_steps` - the FCT power steps.

An external adaptor means MTK controls nothing: the flow stops at the
operator prompts.  With the N5747A source the engine powers the DUT on
and off and the prompts become plain GoStop lines.
"""
from __future__ import annotations

from mtkgui.gui.yamlbuild.station_resource import SOURCE_PSU

__all__ = ["prompt_lines", "ict_power", "fct_head_steps", "fct_tail_steps"]


def prompt_lines(text) -> list[str]:
    """Split a prompt box into its GoStop lines (blanks dropped)."""
    return [line.strip() for line in str(text or "").splitlines()
            if line.strip()]


def ict_power(config) -> dict:
    """The ICT power block: prompt lines + whether the PSU owns power."""
    return {
        "on": prompt_lines(getattr(config, "prompt_on", "")),
        "off": prompt_lines(getattr(config, "prompt_off", "")),
        "psu": str(getattr(config, "source", "") or "") == SOURCE_PSU,
    }


def fct_head_steps(config) -> list:
    """GoStop per FCT power-up line, then Power On DUT when the PSU owns it."""
    from mtkgui.gui.yamlbuild.fct_build import (
        CATEGORY_MESSAGE,
        CATEGORY_OPERATION,
        FctStep,
    )

    steps = [
        FctStep(name="MessageGoStop: " + line,
                category=CATEGORY_MESSAGE, type="gostop", timeout_s=0.0,
                params={"message": line, "power_source": "node04"})
        for line in prompt_lines(getattr(config, "prompt_fct_on", ""))
    ]
    if str(getattr(config, "source", "") or "") == SOURCE_PSU:
        steps.append(FctStep(
            name="Power On DUT", category=CATEGORY_OPERATION,
            type="power_on", timeout_s=0.0,
            params={"op": "Power On DUT", "power_source": "node04"}))
    return steps


def fct_tail_steps(config) -> list:
    """Power Off DUT when the PSU owns it, else the power-off prompts."""
    from mtkgui.gui.yamlbuild.fct_build import (
        CATEGORY_MESSAGE,
        CATEGORY_OPERATION,
        FctStep,
    )

    if str(getattr(config, "source", "") or "") == SOURCE_PSU:
        return [FctStep(
            name="Power Off DUT", category=CATEGORY_OPERATION,
            type="power_off", timeout_s=0.0,
            params={"op": "Power Off DUT", "power_source": "node04"})]
    return [
        FctStep(name="MessageGoStop: " + line,
                category=CATEGORY_MESSAGE, type="gostop", timeout_s=0.0,
                params={"message": line, "power_source": "node04"})
        for line in prompt_lines(getattr(config, "prompt_off", ""))
    ]
