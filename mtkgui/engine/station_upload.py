# -*- coding: utf-8 -*-
"""Station-scoped SharePoint project cards, push scheme and uploader.

All of this configuration lives in the station config's ``sharepoint:``
section so moving the station file to another host carries every
SharePoint setting with it:

* ``profiles``            saved ``{site_url, address, fedauth, rtfa}`` pairs
* ``remote_folder_name``  station folder on SharePoint (default = computer
                           name; all DUT reports upload under it)
* ``projects``            enabled DUT report folders (one card per Core ID)
* ``push_scheme``   real-time / daily / weekly (+ editable HH:MM)
* ``session_check`` background session probe policy

Delta ZIPs are strictly per Core ID: one archive per enabled project,
its own ``manifest.txt``, its own remote directory and its own delta
ledger.  Projects are never mixed into one archive.
"""
from __future__ import annotations

import fnmatch
import json
import platform
import re
import socket
import time
import zipfile
from datetime import datetime, timedelta
from pathlib import Path

from mtkgui import app_paths, sharepoint_store
from mtkgui.engine.archive import file_sha256
from mtkgui.engine.uploader import (
    MANIFEST_PATTERNS,
    UploadConfig,
    SharePointUploader,
    HttpSharePoint,
    SharePointRestTransport,
    filter_allowed,
)
from mtkgui.engine.sharepoint_site import SharePointSession

def default_station_folder() -> str:
    """Default remote isolation folder: the computer / station name."""
    try:
        host = socket.gethostname()
    except OSError:
        host = ""
    name = str(host or platform.node() or "station").strip()
    name = re.sub(r"[^A-Za-z0-9._-]+", "-", name).strip("-.")
    return name or "station"


def station_folder_name(section: dict) -> str:
    """Remote folder that isolates this station's uploads.

    Editable on Page 1; defaults to the computer name when unset.
    """
    raw = str((section or {}).get("remote_folder_name")
              or (section or {}).get("remote_folder") or "").strip()
    if not raw:
        return default_station_folder()
    return raw.strip("/\\") or default_station_folder()


DEFAULT_PUSH = {
    "scheme": "daily",
    "daily_time": "17:00",
    "weekly_day": "Friday",
    "weekly_time": "17:00",
    "last_pack_ts": 0.0,
}
DEFAULT_SESSION_CHECK = {
    "enabled": True,
    "first_check_min": 15,
    "random_min_min": 10,
    "random_max_min": 15,
    "red_after": 3,
}
WEEKDAYS = ("Monday", "Tuesday", "Wednesday", "Thursday", "Friday",
            "Saturday", "Sunday")
_HHMM_RE = re.compile(r"^(\d{1,2}):(\d{1,2})$")
_FOLDER_RE = re.compile(r"^\s*(\d+)(?:[\s_-]+(.*))?$")
HISTORY_PREFIX = "upload_stats"


# --------------------------------------------------------------- helpers
def time_presets() -> list[str]:
    """Every 30-minute wall-clock preset: ``00:00`` .. ``23:30`` (48)."""
    return [f"{hour:02d}:{minute:02d}"
            for hour in range(24) for minute in (0, 30)]


def normalize_hhmm(text: str, fallback: str = "17:00") -> str:
    """Validate an editable ``HH:MM`` value and return zero-padded form."""
    match = _HHMM_RE.match(str(text or "").strip())
    if not match:
        return fallback
    hour, minute = int(match.group(1)), int(match.group(2))
    if not (0 <= hour <= 23 and 0 <= minute <= 59):
        return fallback
    return f"{hour:02d}:{minute:02d}"


def hhmm_valid(text: str) -> bool:
    match = _HHMM_RE.match(str(text or "").strip())
    if not match:
        return False
    hour, minute = int(match.group(1)), int(match.group(2))
    return 0 <= hour <= 23 and 0 <= minute <= 59


_FORBIDDEN_FOLDER_RE = re.compile(r'[<>:"/\\|?*\x00-\x1f]+')


def default_remote_folder() -> str:
    """Backward-compatible alias for :func:`default_station_folder`."""
    return default_station_folder()


def remote_folder_name(section: dict) -> str:
    """Backward-compatible alias for :func:`station_folder_name`."""
    return station_folder_name(section)


def remote_folder_valid(text: str) -> bool:
    value = str(text or "").strip()
    if not value or value in (".", ".."):
        return False
    if _FORBIDDEN_FOLDER_RE.search(value):
        return False
    if value.startswith(".") and not value.strip("."):
        return False
    return not value.endswith(".")


def parse_project_folder_name(folder: str) -> tuple[str, str]:
    """``96624_FRDM-IMX93`` -> ``("96624", "FRDM-IMX93")``.

    Leading digits are the Core ID; the remainder (underscores turned
    into spaces) is the display project name.  A name without leading
    digits returns an empty Core ID (the Add dialog rejects it).
    """
    name = Path(str(folder or "").rstrip("/\\")).name
    match = _FOLDER_RE.match(name)
    if not match:
        return "", ""
    core_id = match.group(1)
    rest = (match.group(2) or "").strip()
    project_name = rest.replace("_", " ").strip()
    return core_id, project_name


def normalize_projects(section: dict | list) -> list[dict]:
    """Project cards from a station section (deduped by Core ID)."""
    out: list[dict] = []
    seen: set[str] = set()
    raw_rows = (section if isinstance(section, list)
                else (section or {}).get("projects") or [])
    for raw in raw_rows:
        if not isinstance(raw, dict):
            continue
        core = str(raw.get("core_id") or "").strip()
        if not core or core in seen:
            continue
        seen.add(core)
        out.append({
            "core_id": core,
            "project_name": str(raw.get("project_name") or "").strip(),
            "path": str(raw.get("path") or "").strip(),
            "enabled": bool(raw.get("enabled", True)),
            "remote_folder": str(raw.get("remote_folder") or core).strip()
            or core,
        })
    return out


def enabled_projects(section: dict | list) -> list[dict]:
    return [row for row in normalize_projects(section) if row["enabled"]]


def push_scheme(section: dict) -> dict:
    """Normalized push scheme (accepts the legacy upload_mode keys)."""
    raw = (section or {}).get("push_scheme")
    data = dict(DEFAULT_PUSH)
    if isinstance(raw, dict):
        data.update({key: raw[key] for key in data if key in raw})
    else:
        legacy_mode = str((section or {}).get("upload_mode") or "")
        legacy_period = str((section or {}).get("pack_period") or "")
        if legacy_mode == "sync":
            data["scheme"] = "sync"
        elif legacy_mode == "packaged":
            data["scheme"] = "weekly" if legacy_period == "weekly" else "daily"
    if data["scheme"] not in ("sync", "daily", "weekly"):
        data["scheme"] = "daily"
    data["daily_time"] = normalize_hhmm(data.get("daily_time"), "17:00")
    data["weekly_time"] = normalize_hhmm(data.get("weekly_time"), "17:00")
    if data.get("weekly_day") not in WEEKDAYS:
        data["weekly_day"] = "Friday"
    data["last_pack_ts"] = float(data.get("last_pack_ts")
                                or (section or {}).get("last_pack_ts") or 0.0)
    return data


def session_check_config(section: dict) -> dict:
    raw = (section or {}).get("session_check")
    data = dict(DEFAULT_SESSION_CHECK)
    if isinstance(raw, dict):
        data.update({key: raw[key] for key in data if key in raw})
    data["enabled"] = bool(data.get("enabled", True))
    for key, default in (("first_check_min", 15),
                         ("random_min_min", 10),
                         ("random_max_min", 15),
                         ("red_after", 3)):
        try:
            data[key] = int(data.get(key, default))
        except (TypeError, ValueError):
            data[key] = default
    data["first_check_min"] = max(1, min(1440, data["first_check_min"]))
    data["random_min_min"] = max(1, min(1440, data["random_min_min"]))
    data["random_max_min"] = max(data["random_min_min"],
                                 min(1440, data["random_max_min"]))
    data["red_after"] = max(1, min(10, data["red_after"]))
    return data


def probe_connection(section: dict, state_dir=None, *,
                     virtual: bool = False) -> tuple[bool, str]:
    """Connection check used by the background Session Check daemon.

    Never touches the GUI thread.  Reads the address / hash pair / remote
    folder from the station section and verifies the destination folder is
    writable without uploading any report.
    """
    from mtkgui.engine.sharepoint_site import (
        SharePointSession, host_of, parse_sharepoint_link,
    )
    from mtkgui.engine.uploader import SharePointRestTransport

    data = dict(section or {})
    address = str(data.get("site_url") or "").strip()
    fed = str(data.get("fedauth") or "").strip()
    rtfa = str(data.get("rtfa") or "").strip()
    for profile in data.get("profiles") or []:
        if not isinstance(profile, dict):
            continue
        profile_address = str(profile.get("address")
                              or profile.get("site_url") or "").strip()
        if not address:
            address = profile_address
        if profile_address.rstrip("/").lower() == address.rstrip("/").lower():
            fed = str(profile.get("fedauth") or fed).strip()
            rtfa = str(profile.get("rtfa") or rtfa).strip()
            break
    try:
        parsed = parse_sharepoint_link(address)
    except ValueError:
        return False, "SharePoint address is missing or invalid."
    if virtual:
        return True, "Virtual SharePoint reachable · destination folder writable"
    remote = station_folder_name(data)
    if not remote or _FORBIDDEN_FOLDER_RE.search(remote):
        return False, "Remote folder name is invalid."
    state_root = (Path(state_dir) if state_dir
                  else app_paths.work_dir() / "sharepoint_state")
    session = None
    if fed and rtfa:
        host = host_of(parsed.site)
        session = SharePointSession(
            site=parsed.site, folder_path=parsed.folder_path,
            user="session", link=address,
            signed_in_at=datetime.now().isoformat(timespec="seconds"),
            cookies=[
                {"name": "FedAuth", "value": fed, "domain": host,
                 "path": "/", "secure": True},
                {"name": "rtFa", "value": rtfa, "domain": host,
                 "path": "/", "secure": True},
            ])
    if session is None:
        session = SharePointSession.load(state_root / "session.json")
    if session is not None and session.cookies:
        transport = SharePointRestTransport(
            session.site or parsed.site, session.jar(),
            folder_path=parsed.folder_path, timeout=8.0)
    elif data.get("token"):
        transport = HttpSharePoint(
            parsed.site, token=str(data["token"]), timeout=8.0)
    else:
        return False, "Not signed in — import FedAuth / rtFa or connect first."
    probe_dir = state_root / "probe_outbox"
    probe_dir.mkdir(parents=True, exist_ok=True)
    uploader = SharePointUploader(
        probe_dir, state_dir=probe_dir, transport=transport)
    cfg = UploadConfig(
        enabled=True, site_url=parsed.site, token="",
        retry_count=0, whitelist=[], dest_segments=[remote])
    uploader.apply_config(cfg)
    problems = uploader.precheck()
    if problems:
        return False, problems[0]
    return True, ("Test Connection passed · Site reachable · destination "
                  f"folder writable ({remote})")


def push_due(section: dict, now: datetime | None = None) -> bool:
    """Whether a scheduled Daily/Weekly Pack & Upload is due right now."""
    scheme = push_scheme(section)
    kind = scheme["scheme"]
    if kind not in ("daily", "weekly"):
        return False
    moment = now if now is not None else datetime.now()
    target = scheme["daily_time"] if kind == "daily" else scheme["weekly_time"]
    hour, minute = (int(part) for part in target.split(":"))
    if (moment.hour, moment.minute) < (hour, minute):
        return False
    last_ts = float(scheme.get("last_pack_ts") or 0.0)
    if last_ts <= 0:
        return True
    last = datetime.fromtimestamp(last_ts)
    if kind == "daily":
        return last.date() < moment.date()
    weekday = WEEKDAYS.index(scheme["weekly_day"])
    if moment.weekday() != weekday:
        return False
    return (moment.date() - last.date()).days >= 1 and last.date() < moment.date()


def _is_report(name: str) -> bool:
    return fnmatch.fnmatch(str(name), "DUT_*.pdf")


def _allowed(name: str) -> bool:
    return filter_allowed(name, list(MANIFEST_PATTERNS)) is None


# ------------------------------------------------------ delta ledger
class _DeltaLedger:
    def __init__(self, path: Path):
        self.path = Path(path)
        self.rows: dict[str, str] = {}
        try:
            data = json.loads(self.path.read_text(encoding="utf-8"))
            if isinstance(data, dict):
                self.rows = {str(k): str(v) for k, v in data.items()}
        except (OSError, ValueError):
            self.rows = {}

    def delta(self, files: list[tuple[str, Path]]) -> list[tuple[str, Path]]:
        result = []
        for rel, path in files:
            try:
                digest = file_sha256(path)
            except OSError:
                continue
            if self.rows.get(rel) != digest:
                result.append((rel, path))
        return result

    def mark(self, entries: list[tuple[str, Path]]) -> None:
        for rel, path in entries:
            try:
                self.rows[rel] = file_sha256(path)
            except OSError:
                continue
        self.path.parent.mkdir(parents=True, exist_ok=True)
        tmp = self.path.with_suffix(".tmp")
        tmp.write_text(json.dumps(self.rows, indent=2, sort_keys=True),
                       encoding="utf-8")
        tmp.replace(self.path)


def _project_files(root: Path) -> list[tuple[str, Path]]:
    if not root.is_dir():
        return []
    rows: list[tuple[str, Path]] = []
    for path in sorted(root.rglob("*")):
        if not path.is_file():
            continue
        if not _allowed(path.name):
            continue
        rows.append((path.relative_to(root).as_posix(), path))
    return rows


def _unique_zip_path(folder: Path, base: str) -> Path:
    folder.mkdir(parents=True, exist_ok=True)
    candidate = folder / f"{base}.zip"
    index = 2
    while candidate.exists():
        candidate = folder / f"{base}_{index}.zip"
        index += 1
    return candidate


def _mpa(byte_count: int, seconds: float) -> float:
    if seconds <= 0 or byte_count <= 0:
        return 0.0
    return byte_count / seconds / (1024.0 * 1024.0)


# ------------------------------------------------------------- manager
class StationUploadManager:
    """Per-Core-ID Sync Now / Pack & Upload Now with history recording."""

    def __init__(self, section: dict, *, state_dir=None,
                 transport_factory=None, history_file=None,
                 now=None, sleep=time.sleep):
        self.section = dict(section or {})
        self.state_dir = (Path(state_dir).expanduser() if state_dir
                          else app_paths.work_dir() / "sharepoint_state")
        self.state_dir.mkdir(parents=True, exist_ok=True)
        self.transport_factory = transport_factory
        self.history_file = (Path(history_file) if history_file
                             else app_paths.work_dir() / HISTORY_PREFIX
                             / "history.jsonl")
        self.now = now
        self.sleep = sleep
        self._transports: dict[str, object] = {}

    @property
    def site_url(self) -> str:
        return str(self.section.get("site_url") or "").strip()

    def _epoch(self) -> float:
        if callable(self.now):
            value = self.now()
            if isinstance(value, datetime):
                return value.timestamp()
            return float(value)
        return time.time()

    def _transport(self, core_id: str):
        if self.transport_factory is not None:
            if core_id not in self._transports:
                self._transports[core_id] = self.transport_factory(core_id)
            return self._transports[core_id]
        site = self.site_url
        session = SharePointSession.load(self.state_dir / "session.json")
        if session is not None and session.cookies:
            return SharePointRestTransport(session.site or site, session.jar(),
                                           timeout=8.0)
        return HttpSharePoint(site, token=str(self.section.get("token") or ""),
                              timeout=8.0)

    def _uploader(self, project: dict, *, whitelist=None) -> SharePointUploader:
        core_id = project["core_id"]
        project_state = self.state_dir / "projects" / core_id
        uploader = SharePointUploader(
            project_state, state_dir=project_state,
            transport=self._transport(core_id), sleep=self.sleep)
        raw = dict(self.section)
        raw.setdefault("upload_retry_count", 3)
        cfg = UploadConfig.from_config({"sharepoint": raw})
        cfg.enabled = True
        cfg.site_url = self.site_url or "https://sharepoint.local/reports"
        cfg.mode = "sync"
        cfg.whitelist = list(whitelist if whitelist is not None
                             else MANIFEST_PATTERNS)
        station_folder = station_folder_name(self.section)
        core_folder = str(project.get("remote_folder") or core_id).strip("/\\")
        cfg.dest_segments = [station_folder, core_folder]
        uploader.apply_config(cfg)
        return uploader

    def _project_path(self, project: dict) -> Path | None:
        raw = str(project.get("path") or "").strip()
        if not raw:
            return None
        path = Path(raw).expanduser()
        return path if path.is_dir() else None

    # ------------------------------------------------------ sync now
    def sync_now(self, projects: list[dict] | None = None) -> dict:
        targets = list(projects if projects is not None
                       else enabled_projects(self.section))
        started_ts = self._epoch()
        total_start = time.perf_counter()
        project_rows: list[dict] = []
        errors: list[str] = []
        total_files = total_bytes = total_reports = 0
        total_attempted = total_retries = 0
        for project in targets:
            core = str(project.get("core_id") or "")
            name = str(project.get("project_name") or "")
            path = self._project_path(project)
            if path is None:
                message = f"{core}: report folder not found"
                errors.append(message)
                project_rows.append({
                    "core_id": core, "project_name": name,
                    "success": False, "reports": 0,
                    "attempted_reports": 0, "files": 0, "bytes": 0,
                    "upload_seconds": 0.0, "retries": 0,
                    "error": message,
                })
                self._incident(core, name, "upload_failure",
                               "Local report folder missing",
                               outcome="Failed", outcome_kind="fail",
                               ts=started_ts)
                continue
            uploader = self._uploader(project)
            by_name = {item.name: item for item in path.rglob("*")
                       if item.is_file()}
            started = time.perf_counter()
            crashed = False
            try:
                results = uploader.sync_folder(path)
            except Exception as exc:      # noqa: BLE001 - record & go on
                results = []
                crashed = True
                errors.append(f"{core}: {exc}")
            elapsed = time.perf_counter() - started
            uploaded = [r for r in results if r.status == "UPLOADED"]
            failed = [r for r in results if r.status == "FAILED"]
            reports = sum(1 for r in uploaded if _is_report(r.name))
            failed_reports = sum(1 for r in failed if _is_report(r.name))
            attempts_reports = reports + failed_reports
            byte_count = sum(
                (by_name[r.name].stat().st_size
                 if r.name in by_name else 0) for r in uploaded)
            retries = sum(max(0, int(r.attempts or 0) - 1) for r in results)
            for result in failed:
                message = result.detail or "upload failed"
                errors.append(f"{core}: {result.name}: {message}")
                self._incident(core, name, "upload_failure",
                               f"Upload failed — {result.name}",
                               outcome="Queued", outcome_kind="fail",
                               ts=started_ts)
            for result in results:
                if int(result.attempts or 0) > 1:
                    self._incident(
                        core, name, "network_failure",
                        f"Network retry — {result.name} "
                        f"({int(result.attempts) - 1} retr"
                        f"{'y' if int(result.attempts) - 2 == 0 else 'ies'})",
                        outcome=("Recovered" if result.status != "FAILED"
                                 else "Failed"),
                        outcome_kind=("ok" if result.status != "FAILED"
                                      else "fail"),
                        ts=started_ts)
            row = {
                "core_id": core, "project_name": name,
                "success": not failed and not crashed,
                "reports": reports, "attempted_reports": attempts_reports,
                "files": len(uploaded), "bytes": byte_count,
                "upload_seconds": elapsed, "retries": retries,
                "error": (failed[0].detail if failed else ""),
            }
            project_rows.append(row)
            total_files += row["files"]
            total_bytes += byte_count
            total_reports += reports
            total_attempted += attempts_reports
            total_retries += retries
        upload_seconds = time.perf_counter() - total_start
        ok = all(row["success"] for row in project_rows) if project_rows \
            else not errors
        from mtkgui.engine.upload_history import record_upload_run
        record_upload_run(
            action="sync", action_label="Sync Now",
            started_ts=started_ts, success=ok, projects=project_rows,
            files=total_files, bytes_=total_bytes,
            attempted_reports=total_attempted, reports=total_reports,
            upload_seconds=upload_seconds, retries=total_retries,
            errors=errors, path=self.history_file)
        return {
            "action": "sync", "ok": ok, "projects": project_rows,
            "files": total_files, "bytes": total_bytes,
            "attempted_reports": total_attempted, "reports": total_reports,
            "upload_seconds": upload_seconds, "retries": total_retries,
            "errors": errors,
        }

    # ---------------------------------------------- pack & upload now
    def pack_and_upload_now(self, projects: list[dict] | None = None,
                            action_label: str = "Pack & Upload Now",
                            ) -> dict:
        targets = list(projects if projects is not None
                       else enabled_projects(self.section))
        started_ts = self._epoch()
        stamp = datetime.fromtimestamp(started_ts).strftime("%Y%m%d_%H%M")
        project_rows: list[dict] = []
        errors: list[str] = []
        total_files = total_bytes = total_reports = 0
        total_attempted = total_retries = total_zips = 0
        total_pack = total_upload = 0.0
        total_before = total_after = 0
        now_dt = datetime.fromtimestamp(started_ts)
        for project in targets:
            core = str(project.get("core_id") or "")
            name = str(project.get("project_name") or "")
            path = self._project_path(project)
            if path is None:
                message = f"{core}: report folder not found"
                errors.append(message)
                project_rows.append(self._pack_row(core, name, error=message))
                self._incident(core, name, "upload_failure",
                               "Local report folder missing",
                               outcome="Failed", outcome_kind="fail",
                               ts=started_ts)
                continue
            ledger = _DeltaLedger(
                self.state_dir / "projects" / core / "delta_ledger.json")
            delta = ledger.delta(_project_files(path))
            if not delta:
                project_rows.append(self._pack_row(
                    core, name, status="UP_TO_DATE",
                    project_name=name))
                continue
            rpt_count = sum(1 for rel, _path in delta
                            if _is_report(Path(rel).name))
            before_bytes = sum(p.stat().st_size for _rel, p in delta)
            folder = self.state_dir / "packs" / core
            base = f"Delta_{stamp}_{core}_{rpt_count}rpt"
            zpath = _unique_zip_path(folder, base)
            pack_started = time.perf_counter()
            try:
                with zipfile.ZipFile(zpath, "w", zipfile.ZIP_DEFLATED) as zf:
                    for rel, source in delta:
                        zf.write(source, arcname=f"{core}/{rel}")
                    manifest = self._manifest(core, name, zpath.name,
                                              rpt_count, len(delta), now_dt)
                    zf.writestr("manifest.txt", manifest)
                pack_seconds = time.perf_counter() - pack_started
            except OSError as exc:
                message = f"{core}: pack failed: {exc}"
                errors.append(message)
                project_rows.append(self._pack_row(
                    core, name, error=message, zip_name=zpath.name))
                self._incident(core, name, "upload_failure",
                               f"Pack failed — {exc}",
                               outcome="Failed", outcome_kind="fail",
                               ts=started_ts)
                continue
            after_bytes = zpath.stat().st_size
            uploader = self._uploader(project, whitelist=["*.zip"])
            upload_started = time.perf_counter()
            try:
                result = uploader.upload_file(zpath)
            except Exception as exc:      # noqa: BLE001 - record & go on
                errors.append(f"{core}: {exc}")
                result = None
            upload_seconds = time.perf_counter() - upload_started
            total_pack += pack_seconds
            total_upload += upload_seconds
            total_before += before_bytes
            total_after += after_bytes
            total_zips += 1
            attempts = int(result.attempts or 0) if result is not None else 0
            retries = max(0, attempts - 1)
            total_retries += retries
            uploaded = bool(result is not None
                            and result.status in ("UPLOADED", "DEDUPED"))
            if uploaded:
                ledger.mark(delta)
                total_files += 1
                total_bytes += after_bytes
                total_reports += rpt_count
                total_attempted += rpt_count
                status = "UPLOADED"
            else:
                detail = (result.detail if result is not None
                          else "upload exception") or "upload failed"
                errors.append(f"{core}: {detail}")
                total_attempted += rpt_count
                status = "FAILED"
                self._incident(core, name, "upload_failure",
                               f"Upload failed — {zpath.name}",
                               outcome="Queued", outcome_kind="fail",
                               ts=started_ts)
            if retries:
                self._incident(
                    core, name, "network_failure",
                    f"Network retry — {zpath.name} ({retries} retr"
                    f"{'y' if retries == 1 else 'ies'})",
                    outcome="Recovered" if uploaded else "Failed",
                    outcome_kind="ok" if uploaded else "fail",
                    ts=started_ts)
            project_rows.append({
                "core_id": core, "project_name": name,
                "success": uploaded, "status": status,
                "zip_name": zpath.name, "zip_path": str(zpath),
                "reports": rpt_count if uploaded else 0,
                "attempted_reports": rpt_count,
                "files": 1 if uploaded else 0, "bytes": after_bytes,
                "source_bytes": before_bytes,
                "pack_seconds": pack_seconds,
                "upload_seconds": upload_seconds,
                "retries": retries, "error": "" if uploaded else detail,
            })
        ok = all(row.get("success") or row.get("status") == "UP_TO_DATE"
                 for row in project_rows) if project_rows else not errors
        from mtkgui.engine.upload_history import record_upload_run
        record_upload_run(
            action="pack", action_label=action_label,
            started_ts=started_ts, success=ok, projects=project_rows,
            files=total_files, bytes_=total_bytes,
            attempted_reports=total_attempted, reports=total_reports,
            upload_seconds=total_upload, pack_seconds=total_pack,
            pack_bytes_before=total_before, pack_bytes_after=total_after,
            zip_count=total_zips, retries=total_retries,
            errors=errors, path=self.history_file)
        return {
            "action": "pack", "ok": ok, "projects": project_rows,
            "zip_count": total_zips, "files": total_files,
            "bytes": total_bytes, "source_bytes": total_before,
            "packed_bytes": total_after,
            "attempted_reports": total_attempted,
            "reports": total_reports, "pack_seconds": total_pack,
            "upload_seconds": total_upload, "retries": total_retries,
            "errors": errors, "finished_ts": self._epoch(),
        }

    # ------------------------------------------------------ helpers
    @staticmethod
    def _pack_row(core: str, name: str, *, status: str = "SKIPPED",
                  project_name: str = "", zip_name: str = "",
                  error: str = "") -> dict:
        return {
            "core_id": core, "project_name": project_name or name,
            "success": False, "status": status, "zip_name": zip_name,
            "zip_path": "", "reports": 0, "attempted_reports": 0,
            "files": 0, "bytes": 0, "source_bytes": 0,
            "pack_seconds": 0.0, "upload_seconds": 0.0, "retries": 0,
            "error": error,
        }

    @staticmethod
    def _manifest(core: str, name: str, zip_name: str, reports: int,
                  files: int, moment: datetime) -> str:
        return (
            f"Core ID: {core}\n"
            f"Project: {name}\n"
            f"ZIP: {zip_name}\n"
            f"Only folder: {core}/\n"
            f"Reports: {reports}\n"
            f"Files: {files}\n"
            f"Generated: {moment.strftime('%Y-%m-%d %H:%M:%S')}\n"
        )

    def _incident(self, core: str, name: str, incident_type: str,
                  event: str, *, outcome: str, outcome_kind: str,
                  ts: float) -> None:
        from mtkgui.engine.upload_history import record_incident
        record_incident(core_id=core, project_name=name,
                        incident_type=incident_type, event=event,
                        outcome=outcome, outcome_kind=outcome_kind,
                        ts=ts, path=self.history_file)

    def _log_incident(self, *args, **kwargs):  # pragma: no cover - alias
        self._incident(*args, **kwargs)


__all__ = [
    "DEFAULT_PUSH", "DEFAULT_SESSION_CHECK", "HISTORY_PREFIX",
    "default_station_folder", "station_folder_name",
    "StationUploadManager", "WEEKDAYS", "default_remote_folder",
    "enabled_projects", "hhmm_valid", "normalize_hhmm", "normalize_projects",
    "parse_project_folder_name", "push_due", "push_scheme",
    "remote_folder_name", "remote_folder_valid", "session_check_config",
    "time_presets",
]