# -*- coding: utf-8 -*-
"""M191: per-run ``dut.json`` metadata (Qt-free).

Each run folder carries one ``dut.json`` describing the unit that was
tested and the run verdict.  The file is written atomically so a crash
never leaves a half-written document behind.
"""
from __future__ import annotations

import json
import os
from pathlib import Path

#: the only verdicts a run may report
_ALLOWED_VERDICTS = ("PASS", "FAIL", "ERROR")


def write_dut_json(run_dir, *, run_id, date, time, serial, core_id,
                   part_number, hw_version, batch, verdict,
                   duration_s) -> Path:
    """Write ``dut.json`` into *run_dir* atomically (UTF-8).

    ``verdict`` is restricted to ``PASS`` / ``FAIL`` / ``ERROR``; any
    other value becomes ``ERROR``.  ``duration_s`` is rounded to one
    decimal.  Returns the written path.
    """
    verdict = str(verdict or "ERROR")
    if verdict not in _ALLOWED_VERDICTS:
        verdict = "ERROR"
    payload = {
        "schema_version": 1,
        "run_id": str(run_id or ""),
        "date": str(date or ""),
        "time": str(time or ""),
        "serial": str(serial or ""),
        "core_id": str(core_id or ""),
        "part_number": str(part_number or ""),
        "hw_version": str(hw_version or ""),
        "batch": str(batch or ""),
        "verdict": verdict,
        "duration_s": round(float(duration_s or 0), 1),
    }
    run_dir = Path(run_dir)
    run_dir.mkdir(parents=True, exist_ok=True)
    target = run_dir / "dut.json"
    tmp = run_dir / "dut.json.tmp"
    tmp.write_text(json.dumps(payload, indent=2) + "\n", encoding="utf-8")
    os.replace(tmp, target)
    return target
