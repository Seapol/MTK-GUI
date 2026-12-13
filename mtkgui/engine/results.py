# -*- coding: utf-8 -*-
"""Step result model for the test flow engine.

Defines the cross-module result contract from docs/interface_spec.md §3:
`StepStatus` (rendered verdicts) and `StepResult` (one executed step).
The engine is the only producer of StepResult objects; the UI layer only
reads them (via TestRunner signals or the page's RunnerEnv bridge).
"""
from __future__ import annotations

from dataclasses import dataclass
from enum import Enum


class StepStatus(str, Enum):
    """Verdict of one executed test step.

    RUNNING: step is in progress (console wait / dialog open).
    PASS:    step judged good (a product test passed).
    DONE:    the step completed correctly but did not judge the DUT
             (standard operation / wait-only / send-only row).  It
             never contributes PASS to the overall result.
    FAIL:    step judged out of limit / unexpected reply.
    ERROR:   instrument or equipment fault (not a DUT verdict).
    IGNORED: rendered as "Ignore" (gray) in the UI; excluded from the
             overall result rollup.
    TBD:     measured, but no limit to compare against - yellow, never
             a verdict.
    WARN:    the source report flagged something worth a look (fat.py
             WARN: a boot-log probe failure) - amber, never a verdict,
             never blocks the run (M238).
    """

    RUNNING = "RUNNING"
    PASS = "PASS"
    DONE = "DONE"
    FAIL = "FAIL"
    ERROR = "ERROR"
    IGNORED = "IGNORED"
    TBD = "TBD"
    WARN = "WARN"


@dataclass
class StepResult:
    """Outcome of a single executed test step.

    status:     final verdict of the step.
    measured:   measured value / matched text as shown in the Measured
                column (None for op steps and rail captures).
    duration_s: wall time of the step execution in seconds.
    message:    sub-action log line, e.g. "Fixture Ready: Done".
    """

    status: StepStatus
    measured: float | str | None = None
    duration_s: float = 0.0
    message: str = ""
