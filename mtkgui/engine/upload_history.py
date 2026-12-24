# -*- coding: utf-8 -*-
"""Local SharePoint upload statistics and dashboard aggregation.

Only *metrics* live here: no report contents, no cookies and no
credentials.  Every upload run appends one JSON line to
``<work>/upload_stats/history.jsonl``; incidents (session drops,
network retries, failed uploads) are appended as their own lines.

The module is Qt-free so the upload worker and unit tests can use it
without a GUI.
"""
from __future__ import annotations

import json
import math
import threading
import time
from datetime import datetime, timedelta
from pathlib import Path

from mtkgui import app_paths

HISTORY_REL = Path("upload_stats") / "history.jsonl"
PERIOD_ROWS: tuple[tuple[str, str, int], ...] = (
    ("24h", "Last 24 hours", 1),
    ("7d", "Last 7 days", 7),
    ("15d", "Last 15 days", 15),
    ("30d", "Last 30 days", 30),
    ("3m", "Last 3 months", 90),
    ("6m", "Last 6 months", 180),
    ("1y", "Last 1 year", 365),
)
DEFAULT_PERIOD = "7d"

_WRITE_LOCK = threading.Lock()


def history_path() -> Path:
    """``<work>/upload_stats/history.jsonl`` (survives upgrades)."""
    return app_paths.work_dir() / HISTORY_REL


def period_choices() -> list[tuple[str, str]]:
    """``[(key, label), ...]`` for the dashboard period combo."""
    return [(key, label) for key, label, _days in PERIOD_ROWS]


def period_days(key: str) -> int:
    for row_key, _label, days in PERIOD_ROWS:
        if row_key == key:
            return days
    return 7


def period_label(key: str) -> str:
    for row_key, label, _days in PERIOD_ROWS:
        if row_key == key:
            return label
    return "Last 7 days"


def append_record(record: dict, path: str | Path | None = None) -> Path:
    """Append one JSON line atomically enough for a single station."""
    target = Path(path) if path is not None else history_path()
    target.parent.mkdir(parents=True, exist_ok=True)
    payload = dict(record or {})
    payload.setdefault("ts", time.time())
    payload.setdefault(
        "time",
        datetime.fromtimestamp(float(payload["ts"])).isoformat(
            timespec="seconds"))
    line = json.dumps(payload, ensure_ascii=False) + "\n"
    with _WRITE_LOCK:
        with target.open("a", encoding="utf-8") as handle:
            handle.write(line)
    return target


def load_records(path: str | Path | None = None) -> list[dict]:
    """Read history oldest-first; malformed lines are ignored."""
    target = Path(path) if path is not None else history_path()
    try:
        lines = target.read_text(encoding="utf-8").splitlines()
    except OSError:
        return []
    records: list[dict] = []
    for line in lines:
        line = line.strip()
        if not line:
            continue
        try:
            item = json.loads(line)
        except ValueError:
            continue
        if isinstance(item, dict):
            records.append(item)
    records.sort(key=lambda row: float(row.get("ts") or 0.0))
    return records


def format_bytes(value) -> str:
    """Human byte size using IEC-ish labels (MB = 1,048,576)."""
    amount = float(value or 0)
    sign = "-" if amount < 0 else ""
    amount = abs(amount)
    for unit in ("B", "KB", "MB", "GB", "TB"):
        if amount < 1024.0 or unit == "TB":
            if unit == "B":
                return f"{sign}{int(amount)} B"
            return f"{sign}{amount:.2f} {unit}"
        amount /= 1024.0
    return f"{sign}{amount:.2f} TB"


def format_speed(mbps) -> str:
    if mbps is None:
        return "—"
    return f"{float(mbps):.2f} MB/s"


def format_duration(seconds) -> str:
    if seconds is None:
        return "—"
    value = float(max(0.0, seconds))
    if value < 60:
        return f"{value:.1f} s"
    if value < 3600:
        return f"{value / 60.0:.1f} min"
    hours, rem = divmod(int(value), 3600)
    minutes = rem // 60
    return f"{hours} h {minutes:02d} m"


def _safe_float(value, default=0.0) -> float:
    try:
        return float(value)
    except (TypeError, ValueError):
        return default


def _speed_mbps(byte_count, seconds) -> float | None:
    secs = _safe_float(seconds)
    size = _safe_float(byte_count)
    if secs <= 0 or size <= 0:
        return None
    return size / secs / (1024.0 * 1024.0)


def _percentile(values: list[float], ratio: float) -> float | None:
    if not values:
        return None
    ordered = sorted(values)
    if len(ordered) == 1:
        return ordered[0]
    index = max(0, min(len(ordered) - 1,
                       int(math.ceil(ratio * len(ordered))) - 1))
    return ordered[index]


def _run_speed_samples(runs: list[dict]) -> list[tuple[float, int]]:
    """``(speed_mbps, weight_files)`` per project (falls back to run)."""
    samples: list[tuple[float, int]] = []
    for run in runs:
        for proj in run.get("projects") or []:
            if not isinstance(proj, dict):
                continue
            files = int(proj.get("files") or 0)
            speed = _speed_mbps(proj.get("bytes"), proj.get("upload_seconds"))
            if speed is None:
                speed = _speed_mbps(run.get("bytes"), run.get("upload_seconds"))
            if speed is not None:
                samples.append((speed, max(1, files)))
        if not run.get("projects"):
            speed = _speed_mbps(run.get("bytes"), run.get("upload_seconds"))
            if speed is not None:
                samples.append((speed, max(1, int(run.get("files") or 1))))
    return samples


def _bucket_label(moment: datetime, days: int) -> tuple[str, str]:
    if days <= 30:
        return moment.strftime("%Y-%m-%d"), moment.strftime("%b %d")
    if days <= 180:
        return moment.strftime("%Y-W%W"), moment.strftime("%b %d")
    return moment.strftime("%Y-%m"), moment.strftime("%b %Y")


def _chart_buckets(start: float, now: float, days: int, runs: list[dict]):
    """Dense time buckets for the volume/speed chart (oldest first)."""
    start_dt = datetime.fromtimestamp(start)
    end_dt = datetime.fromtimestamp(now)
    bucket_keys: list[tuple[str, str]] = []
    cursor = start_dt.replace(hour=0, minute=0, second=0, microsecond=0)
    if days <= 30:
        step = timedelta(days=1)
    elif days <= 180:
        # Monday-aligned weekly buckets
        cursor -= timedelta(days=cursor.weekday())
        step = timedelta(days=7)
    else:
        cursor = cursor.replace(day=1)
        step = None
    for _ in range(400):
        key, label = _bucket_label(cursor, days)
        if key not in [existing for existing, _ in bucket_keys]:
            bucket_keys.append((key, label))
        if step is None:
            year = cursor.year + (1 if cursor.month == 12 else 0)
            month = 1 if cursor.month == 12 else cursor.month + 1
            cursor = cursor.replace(year=year, month=month, day=1)
        else:
            cursor += step
        if cursor > end_dt:
            break
    buckets = {key: {"key": key, "label": label, "reports": 0,
                     "failed": 0, "speed_sum": 0.0, "speed_n": 0}
               for key, label in bucket_keys}
    for run in runs:
        moment = datetime.fromtimestamp(float(run.get("ts") or 0.0))
        key, label = _bucket_label(moment, days)
        if key not in buckets:
            buckets[key] = {"key": key, "label": label, "reports": 0,
                            "failed": 0, "speed_sum": 0.0, "speed_n": 0}
        bucket = buckets[key]
        bucket["reports"] += int(run.get("reports") or 0)
        bucket["failed"] += max(
            0, int(run.get("attempted_reports") or 0)
            - int(run.get("reports") or 0))
        speed = _speed_mbps(run.get("bytes"), run.get("upload_seconds"))
        if speed is not None:
            bucket["speed_sum"] += speed
            bucket["speed_n"] += 1
    rows = []
    for key in sorted(buckets):
        bucket = buckets[key]
        rows.append({
            "key": bucket["key"], "label": bucket["label"],
            "reports": bucket["reports"], "failed": bucket["failed"],
            "avg_speed_mbps": (bucket["speed_sum"] / bucket["speed_n"]
                               if bucket["speed_n"] else None),
        })
    return rows[-24:]


def _summarize_run_line(run: dict | None, *, kind: str) -> dict:
    if not run:
        return {"present": False, "text": "No run recorded yet",
                "ok": False}
    ts = float(run.get("ts") or 0.0)
    stamp = datetime.fromtimestamp(ts).strftime("%H:%M:%S")
    action = str(run.get("action_label")
                 or ("Pack & Upload Now" if kind == "pack" else "Sync Now"))
    outcome_ok = bool(run.get("success", False))
    files = int(run.get("files") or 0)
    reports = int(run.get("reports") or 0)
    byte_count = int(run.get("bytes") or 0)
    upload_s = _safe_float(run.get("upload_seconds"))
    speed = _speed_mbps(byte_count, upload_s)
    retries = int(run.get("retries") or 0)
    if kind == "pack":
        parts = [stamp, action,
                 f"{int(run.get('zip_count') or 0)} ZIPs",
                 f"{reports} report{'s' if reports != 1 else ''}"]
        if run.get("pack_seconds") is not None:
            parts.append(f"pack {_safe_float(run.get('pack_seconds')):.1f} s")
        if byte_count:
            parts.append(f"upload {upload_s:.1f} s")
        if speed is not None:
            parts.append(f"{speed:.2f} MB/s ({speed * 8:.1f} Mbit/s)")
        if reports and upload_s:
            parts.append(f"{upload_s / reports:.1f} s/report")
        parts.append(f"{retries} retr{'y' if retries == 1 else 'ies'}")
    else:
        parts = [stamp, action, f"{files} files",
                 format_bytes(byte_count), f"{upload_s:.1f} s"]
        if speed is not None:
            parts.append(f"{speed:.2f} MB/s ({speed * 8:.1f} Mbit/s)")
        if files and upload_s:
            parts.append(f"{upload_s / files:.2f} s/file")
        parts.append(f"{retries} retries")
    return {"present": True, "ok": outcome_ok, "ts": ts,
            "action": action, "text": " · ".join(parts),
            "outcome": "SUCCESS" if outcome_ok else "FAILED"}


def latest_run_summary(records: list[dict], action: str) -> dict:
    """The newest successful (or failed) run line for one action."""
    runs = [row for row in (records or [])
            if row.get("kind", "upload_run") == "upload_run"
            and row.get("action") == action]
    if not runs:
        return _summarize_run_line(None, kind=action)
    latest = max(runs, key=lambda item: _safe_float(item.get("ts")))
    return _summarize_run_line(latest, kind=action)


def aggregate(records: list[dict], period: str = DEFAULT_PERIOD,
              now: float | None = None) -> dict:
    """Build every dashboard figure for one selected time range."""
    now_ts = float(now if now is not None else time.time())
    days = period_days(period)
    start_ts = now_ts - days * 86400.0
    in_window = [row for row in (records or [])
                 if start_ts <= _safe_float(row.get("ts")) <= now_ts]
    runs = [row for row in in_window
            if row.get("kind", "upload_run") == "upload_run"]
    incidents_all = [row for row in in_window
                     if row.get("kind") == "incident"]
    ok_runs = [row for row in runs if row.get("success")]
    attempted_reports = sum(int(row.get("attempted_reports") or 0)
                            for row in runs)
    reports = sum(int(row.get("reports") or 0) for row in runs)
    files = sum(int(row.get("files") or 0) for row in ok_runs)
    byte_count = sum(int(row.get("bytes") or 0) for row in ok_runs)
    upload_seconds = sum(_safe_float(row.get("upload_seconds"))
                         for row in ok_runs)
    avg_speed = _speed_mbps(byte_count, upload_seconds)

    project_totals: dict[str, dict] = {}
    for run in runs:
        for proj in run.get("projects") or []:
            if not isinstance(proj, dict):
                continue
            core = str(proj.get("core_id") or "").strip()
            if not core:
                continue
            entry = project_totals.setdefault(core, {
                "core_id": core, "project_name": "",
                "reports": 0, "attempted_reports": 0, "bytes": 0,
                "upload_seconds": 0.0, "files": 0,
            })
            entry["project_name"] = str(
                proj.get("project_name") or entry["project_name"] or "")
            entry["reports"] += int(proj.get("reports") or 0)
            entry["attempted_reports"] += int(
                proj.get("attempted_reports") or 0)
            entry["bytes"] += int(proj.get("bytes") or 0)
            entry["upload_seconds"] += _safe_float(
                proj.get("upload_seconds"))
            entry["files"] += int(proj.get("files") or 0)
    projects_uploaded = len([row for row in project_totals.values()
                             if row["reports"] > 0])
    top_projects = []
    for row in project_totals.values():
        attempted = row["attempted_reports"] or row["reports"]
        top_projects.append({
            "core_id": row["core_id"],
            "project_name": row["project_name"],
            "reports": row["reports"],
            "bytes": row["bytes"],
            "success_rate": (row["reports"] / attempted
                             if attempted else None),
            "avg_speed_mbps": _speed_mbps(row["bytes"],
                                          row["upload_seconds"]),
        })
    top_projects.sort(key=lambda item: (-item["reports"],
                                        item["core_id"]))

    samples = _run_speed_samples(runs)
    speeds = [speed for speed, _weight in samples]
    weight_total = sum(weight for _speed, weight in samples)
    buckets_spec = (
        ("0–0.5", 0.0, 0.5),
        ("0.5–1", 0.5, 1.0),
        ("1–2", 1.0, 2.0),
        ("2–4", 2.0, 4.0),
        ("4+", 4.0, None),
    )
    histogram = []
    for label, low, high in buckets_spec:
        weight = sum(files_n for speed, files_n in samples
                     if speed >= low and (high is None or speed < high))
        share = (weight / weight_total * 100.0) if weight_total else 0.0
        histogram.append({"label": label, "share": share})

    session_drops = len([row for row in incidents_all
                         if row.get("incident_type") == "session_drop"])
    network_failures = len([row for row in incidents_all
                            if row.get("incident_type") == "network_failure"])
    upload_failures = len([row for row in incidents_all
                           if row.get("incident_type") == "upload_failure"])

    pack_runs = [row for row in runs if row.get("action") == "pack"]
    sync_runs = [row for row in runs if row.get("action") == "sync"]
    pack_runs_ok = [row for row in pack_runs
                    if row.get("success") and _safe_float(
                        row.get("upload_seconds")) > 0]
    if pack_runs_ok:
        pack_bytes_before = sum(int(row.get("pack_bytes_before") or 0)
                                for row in pack_runs_ok)
        pack_bytes_after = sum(int(row.get("pack_bytes_after") or 0)
                               for row in pack_runs_ok)
        pack_reports = sum(int(row.get("reports") or 0)
                           for row in pack_runs_ok)
        pack_s = sum(_safe_float(row.get("pack_seconds"))
                     for row in pack_runs_ok)
        up_s = sum(_safe_float(row.get("upload_seconds"))
                   for row in pack_runs_ok)
        pack_bytes = sum(int(row.get("bytes") or 0) for row in pack_runs_ok)
        pack_summary = {
            "present": True,
            "zips": int(round(sum(int(row.get("zip_count") or 0)
                                   for row in pack_runs_ok)
                               / max(1, len(pack_runs_ok)))),
            "reports": int(round(pack_reports / len(pack_runs_ok))),
            "pack_seconds": pack_s / len(pack_runs_ok),
            "upload_seconds": up_s / len(pack_runs_ok),
            "speed_mbps": _speed_mbps(pack_bytes, up_s),
            "s_per_report": (up_s / pack_reports) if pack_reports else None,
            "saving_pct": ((pack_bytes_before - pack_bytes_after)
                           / pack_bytes_before * 100.0
                           if pack_bytes_before else None),
            "pack_sent": pack_bytes_after / len(pack_runs_ok),
            "packed_bytes": pack_bytes_before / len(pack_runs_ok),
        }
    else:
        pack_summary = {"present": False,
                        "pack_seconds": None, "upload_seconds": None,
                        "speed_mbps": None, "s_per_report": None,
                        "saving_pct": None}
    sync_runs_ok = [row for row in sync_runs
                    if row.get("success") and _safe_float(
                        row.get("upload_seconds")) > 0]
    if sync_runs_ok:
        sync_files = sum(int(row.get("files") or 0)
                         for row in sync_runs_ok)
        sync_bytes = sum(int(row.get("bytes") or 0)
                         for row in sync_runs_ok)
        sync_s = sum(_safe_float(row.get("upload_seconds"))
                     for row in sync_runs_ok)
        sync_summary = {
            "present": True,
            "files": sync_files / len(sync_runs_ok),
            "bytes": sync_bytes / len(sync_runs_ok),
            "seconds": sync_s / len(sync_runs_ok),
            "speed_mbps": _speed_mbps(sync_bytes, sync_s),
            "s_per_file": (sync_s / sync_files) if sync_files else None,
        }
    else:
        sync_summary = {"present": False, "files": 0, "bytes": 0,
                        "seconds": None, "speed_mbps": None,
                        "s_per_file": None}

    incident_rows = []
    for row in sorted(incidents_all,
                      key=lambda item: _safe_float(item.get("ts")),
                      reverse=True):
        moment = datetime.fromtimestamp(_safe_float(row.get("ts")))
        incident_rows.append({
            "ts": moment,
            "date_time": moment.strftime("%b %d %H:%M"),
            "date": moment.strftime("%b %d"),
            "time": moment.strftime("%H:%M"),
            "core_id": str(row.get("core_id") or ""),
            "project_name": str(row.get("project_name") or ""),
            "event": str(row.get("event") or ""),
            "event_type": str(row.get("incident_type") or ""),
            "duration": str(row.get("duration") or "—"),
            "outcome": str(row.get("outcome") or ""),
            "outcome_kind": str(row.get("outcome_kind") or "warn"),
        })
    last_sync_run = max((row for row in sync_runs
                         if row.get("success")),
                        key=lambda item: _safe_float(item.get("ts")),
                        default=None)
    last_pack_run = max((row for row in pack_runs
                         if row.get("success")),
                        key=lambda item: _safe_float(item.get("ts")),
                        default=None)

    return {
        "period": period, "period_label": period_label(period),
        "days": days, "start_ts": start_ts, "end_ts": now_ts,
        "range_text": (f"{datetime.fromtimestamp(start_ts).strftime('%b %d')}"
                       f" – {datetime.fromtimestamp(now_ts).strftime('%b %d, %Y')}"),
        "reports": reports, "attempted_reports": attempted_reports,
        "failed_reports": max(0, attempted_reports - reports),
        "projects": projects_uploaded, "files": files, "bytes": byte_count,
        "success_rate": (reports / attempted_reports
                         if attempted_reports else None),
        "avg_speed_mbps": avg_speed,
        "median_speed_mbps": _percentile(speeds, 0.50),
        "p95_speed_mbps": _percentile(speeds, 0.95),
        "network_incidents": session_drops + network_failures,
        "session_drops": session_drops,
        "network_failures": network_failures,
        "upload_failures": upload_failures,
        "daily": _chart_buckets(start_ts, now_ts, days, runs),
        "speed_histogram": histogram,
        "pack": pack_summary, "sync": sync_summary,
        "top_projects": top_projects,
        "incidents": incident_rows,
        "last_sync": _summarize_run_line(last_sync_run, kind="sync"),
        "last_pack": _summarize_run_line(last_pack_run, kind="pack"),
    }


def record_upload_run(*, action: str, action_label: str,
                      started_ts: float, success: bool, projects: list[dict],
                      files: int, bytes_: int, attempted_reports: int,
                      reports: int, upload_seconds: float,
                      pack_seconds: float | None = None,
                      pack_bytes_before: int = 0,
                      pack_bytes_after: int = 0,
                      zip_count: int = 0, retries: int = 0,
                      errors: list[str] | None = None,
                      path: str | Path | None = None) -> dict:
    """Append one completed upload run + its failure/retry incidents."""
    record = {
        "kind": "upload_run", "ts": float(started_ts),
        "action": action, "action_label": action_label,
        "success": bool(success), "projects": list(projects or []),
        "files": int(files or 0), "bytes": int(bytes_ or 0),
        "attempted_reports": int(attempted_reports or 0),
        "reports": int(reports or 0),
        "upload_seconds": float(upload_seconds or 0.0),
        "retries": int(retries or 0),
        "zip_count": int(zip_count or 0),
        "errors": list(errors or []),
    }
    if pack_seconds is not None:
        record["pack_seconds"] = float(pack_seconds)
    if pack_bytes_before:
        record["pack_bytes_before"] = int(pack_bytes_before)
    if pack_bytes_after:
        record["pack_bytes_after"] = int(pack_bytes_after)
    append_record(record, path=path)
    return record


def record_incident(*, core_id: str = "", project_name: str = "",
                    incident_type: str = "upload_failure",
                    event: str = "", duration: str = "—",
                    outcome: str = "Failed", outcome_kind: str = "fail",
                    ts: float | None = None,
                    path: str | Path | None = None) -> dict:
    """Append one recent-incident row (no report content)."""
    record = {
        "kind": "incident",
        "ts": float(ts if ts is not None else time.time()),
        "core_id": str(core_id or ""),
        "project_name": str(project_name or ""),
        "incident_type": str(incident_type or "upload_failure"),
        "event": str(event or ""), "duration": str(duration or "—"),
        "outcome": str(outcome or ""), "outcome_kind": str(outcome_kind or "warn"),
    }
    append_record(record, path=path)
    return record


__all__ = [
    "DEFAULT_PERIOD", "HISTORY_REL", "PERIOD_ROWS", "aggregate",
    "append_record", "format_bytes", "format_duration", "format_speed",
    "history_path", "latest_run_summary", "load_records", "period_choices", "period_days",
    "period_label", "record_incident", "record_upload_run",
]