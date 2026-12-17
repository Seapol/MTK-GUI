# -*- coding: utf-8 -*-
"""P2-8 enterprise SharePoint upload closed loop (pure incremental).

Final mass-production link: test done -> metrics -> report -> archive
(P2-7) -> unattended upload to the project SharePoint directory.

Design:

  * UploadConfig     — read from the P2-2 visual config dict
                       (``sharepoint.*`` section, P1 pass-through keys
                       finally wired here); hot-re-appliable
  * Transport        — injectable transport seam: FakeSharePoint for
                       tests/demos, HttpSharePoint for real sites
  * precheck         — connectivity + permission + directory writable
                       probe BEFORE any payload moves
  * upload           — whitelist/blacklist filter, same-hash dedup,
                       retry with resume-on-disconnect, per-file result
                       carrying cloud URL + SHA-256 + timestamp
  * outbox fallback  — failed files stay in the local outbox (never
                       deleted), pending re-upload on the next run
  * ledger + audit   — every attempt logged ``[UPLOAD]`` and recorded
                       in the JSON ledger (traceable book-keeping)

  * session & re-login — Real mode reuses the operator's own
    SharePoint session (``FedAuth`` / ``rtFa`` cookies).  The station
    signs in ONCE through the embedded WebEngine window
    (``SharePointSignInDialog``); MTK GUI stores no password.  When the
    tenant / MCAS proxy expires the session, the next probe reports
    401/403 and the operator re-signs in the same window.  Pending
    files never leave the local outbox while the session is invalid, so
    a stale session cannot lose data.

Zero changes to the test flow, reports, metrics engine or archive.
"""
from __future__ import annotations

import fnmatch
import http.client
import http.cookiejar
import json
import re
import time
import urllib.error
import urllib.request
import zipfile
from dataclasses import dataclass, field
from datetime import datetime
from pathlib import Path
from urllib.parse import quote, unquote, urlsplit

from mtkgui.engine.archive import file_sha256  # reuse P2-7 hashing
from mtkgui.engine.sharepoint_site import join_folder  # M10 link roots

# executable / dangerous payloads never leave the station
BLACKLIST_SUFFIXES = {".exe", ".bat", ".cmd", ".sh", ".dll", ".msi"}

#: M254d: how much of a failed response body the precheck quotes
_BODY_SNIPPET_CHARS = 120


def _response_snippet(exc) -> str:
    """First ``_BODY_SNIPPET_CHARS`` of an HTTPError response, one line."""
    try:
        raw = exc.read() or b""
    except Exception:                     # noqa: BLE001 - diagnostic only
        return ""
    text = raw[:400].decode("utf-8", "replace")
    return " ".join(text.split())[:_BODY_SNIPPET_CHARS]

#: M86: the only files a run uploads (the certificate manifest)
MANIFEST_PATTERNS = ("DUT_*.pdf", "DUT_detail_*.csv", "power_rails_*.csv",
                     "*_console_log.txt")
#: names that are never uploaded, whatever the whitelist says
NAME_BLACKLIST = ("*_ai_review.txt",)

#: packaged-upload periods (user direction 2026-10-14): the local
#: folder is zipped with a timestamp and uploaded once per period
PERIODS: tuple[str, ...] = ("daily", "weekly", "biweekly", "monthly",
                            "quarterly", "semiannual", "yearly")
PERIOD_DAYS: dict[str, int] = {"daily": 1, "weekly": 7, "biweekly": 14,
                               "monthly": 30, "quarterly": 91,
                               "semiannual": 182, "yearly": 365}
#: upload modes (user direction 2026-10-14): real-time folder sync or
#: timestamped archives on a fixed period
MODE_SYNC = "sync"
MODE_PACKAGED = "packaged"


class TransportError(Exception):
    """Permission / server-side rejection (no retry)."""

    #: M254d: the (clipped) response body of the failed request, when the
    #: transport could read it - the precheck quotes it in its report.
    body: str = ""


@dataclass
class UploadConfig:
    """Mirror of the P2-2 ``sharepoint.*`` visual config section."""
    enabled: bool = False
    site_url: str = ""
    username: str = ""
    password: str = ""
    token: str = ""
    retry_count: int = 3
    resume_on_disconnect: bool = True
    overwrite_policy: str = "keep_both"   # overwrite | keep_both | skip
    project_dir: str = ""
    whitelist: list[str] = field(default_factory=list)
    # user direction 2026-10-14: upload mode + packaged period
    mode: str = MODE_SYNC                 # sync | packaged
    pack_period: str = "weekly"           # one of PERIODS
    last_pack_ts: float = 0.0             # epoch of the last pack
    #: M86: remote path segments after the upload root - the caller (GUI)
    #: passes ``[<PROJECT>, <identity folder>]``; the engine itself stays
    #: free of project knowledge
    dest_segments: list[str] = field(default_factory=list)

    @classmethod
    def from_config(cls, cfg: dict) -> "UploadConfig":
        sp = cfg.get("sharepoint") or {}
        return cls(
            enabled=bool(sp.get("enabled", False)),
            site_url=str(sp.get("site_url") or ""),
            username=str(sp.get("username") or ""),
            password=str(sp.get("password") or ""),
            token=str(sp.get("token") or ""),
            retry_count=int(sp.get("upload_retry_count") or 0),
            resume_on_disconnect=bool(
                sp.get("resume_on_disconnect", True)),
            overwrite_policy=str(sp.get("overwrite_policy")
                                 or "keep_both"),
            project_dir=str(sp.get("project_dir") or ""),
            whitelist=list(sp.get("archive_whitelist") or []),
            mode=str(sp.get("upload_mode") or MODE_SYNC),
            pack_period=str(sp.get("pack_period") or "weekly"),
            last_pack_ts=float(sp.get("last_pack_ts") or 0.0),
            dest_segments=[str(part) for part in
                           (sp.get("dest_segments") or []) if str(part)],
        )

    def to_config(self) -> dict:
        """The ``sharepoint.*`` section this config round-trips from."""
        return {
            "enabled": self.enabled,
            "site_url": self.site_url,
            "username": self.username,
            "password": self.password,
            "token": self.token,
            "upload_retry_count": self.retry_count,
            "resume_on_disconnect": self.resume_on_disconnect,
            "overwrite_policy": self.overwrite_policy,
            "project_dir": self.project_dir,
            "archive_whitelist": list(self.whitelist),
            "upload_mode": self.mode,
            "pack_period": self.pack_period,
            "last_pack_ts": self.last_pack_ts,
            "dest_segments": list(self.dest_segments),
        }


# ============================================================ transports
class FakeSharePoint:
    """In-memory SharePoint stand-in for tests, demos and dry runs.

    Inject faults per call site: ``fail_next_put`` / ``fail_probe`` /
    ``deny_write``.  ``uploaded`` maps remote path -> bytes.
    """

    def __init__(self, *, base="https://corp.sharepoint.com/ict"):
        self.base = base
        self.uploaded: dict[str, bytes] = {}
        self.dirs: set[str] = set()
        self.fail_next_put = 0
        self.fail_probe = False
        self.deny_write = False
        self.online = True

    # -- probe API -----------------------------------------------------
    def head(self, path: str) -> None:
        if not self.online or self.fail_probe:
            raise ConnectionError(f"site unreachable: {path}")

    def mkdirs(self, path: str) -> None:
        if self.deny_write:
            raise TransportError(f"access denied: {path}")
        self.dirs.add(path)

    def exists(self, path: str) -> bool:
        return path in self.uploaded

    def put(self, path: str, data: bytes) -> str:
        if not self.online:
            raise ConnectionError("network down")
        if self.fail_next_put > 0:
            self.fail_next_put -= 1
            raise ConnectionError(f"transfer dropped: {path}")
        if self.deny_write:
            raise TransportError(f"access denied: {path}")
        self.uploaded[path] = data
        return f"{self.base}/{path}"


class HttpSharePoint:
    """Real transport (urllib, token auth) — same seam as the fake.

    put() streams the payload with an Authorization bearer token;
    probes use HEAD requests.  ConnectionError triggers the retry /
    resume path, TransportError aborts without retry.
    """

    def __init__(self, site_url: str, token: str = "", username: str = "",
                 password: str = "", timeout: float = 30.0):
        self.site_url = site_url.rstrip("/")
        self.token = token
        self.basic = (f"Basic {username}:{password}"
                      if username or password else "")
        self.timeout = timeout

    def _request(self, method: str, url: str, data: bytes | None = None):
        req = urllib.request.Request(url, data=data, method=method)
        if self.token:
            req.add_header("Authorization", f"Bearer {self.token}")
        elif self.basic:
            req.add_header("Authorization", self.basic)
        try:
            with urllib.request.urlopen(req, timeout=self.timeout) as r:
                return r.status
        except urllib.error.HTTPError as exc:
            error = TransportError(f"http {exc.code}: {url}")
            error.body = _response_snippet(exc)
            raise error from exc
        except urllib.error.URLError as exc:
            raise ConnectionError(f"unreachable: {url} ({exc.reason})") \
                from exc

    def head(self, path: str) -> None:
        self._request("HEAD", f"{self.site_url}/{path}")

    def mkdirs(self, path: str) -> None:
        # folder creation is a server-side PUT to the folder URL
        self._request("PUT", f"{self.site_url}/{path}")

    def exists(self, path: str) -> bool:
        try:
            self._request("HEAD", f"{self.site_url}/{path}")
            return True
        except TransportError:
            return False

    def put(self, path: str, data: bytes) -> str:
        self._request("PUT", f"{self.site_url}/{path}", data)
        return f"{self.site_url}/{path}"


def _is_absolute(value) -> bool:
    return str(value or "").lower().startswith(("http://", "https://"))


class SharePointRestTransport:
    """Real transport (M10): SharePoint REST ``_api`` uploads signed
    with the operator's browser session cookies (FedAuth / rtFa).

    Same seam as :class:`FakeSharePoint` / :class:`HttpSharePoint`:
    ``head(path)``, ``put(path, data)``, ``mkdirs(path)`` plus
    ``exists(path)`` for the overwrite=skip policy.  ``TransportError``
    aborts without retry (401/403 not signed in, 404 bad link/path),
    ``ConnectionError`` is retryable (429/5xx, network down).
    Absolute probe paths (the engine precheck passes the configured
    site URL) are ignored: the transport always probes its own
    ``folder_path`` - the share link IS the upload root.
    """

    USER_AGENT = ("Mozilla/5.0 (Windows NT 10.0; Win64; x64) "
                  "AppleWebKit/537.36 (KHTML, like Gecko) "
                  "Chrome/124.0.0.0 Safari/537.36")

    def __init__(self, site_url: str, cookie_jar=None, *,
                 folder_path: str = "", timeout: float = 30.0,
                 opener=None):
        self.site_url = str(site_url or "").rstrip("/")
        self.folder_path = str(folder_path or "")
        self.timeout = float(timeout)
        self._digest = ""
        self._known_dirs: set[str] = set()
        self._web = ""            # owning web for ``_api`` (lazy probe)
        self.last_request: tuple[str, str] = ("", "")
        if opener is not None:
            self._opener = opener
        else:
            jar = (cookie_jar if cookie_jar is not None
                   else http.cookiejar.CookieJar())
            self._opener = urllib.request.build_opener(
                urllib.request.HTTPCookieProcessor(jar))

    # ------------------------------------------------------ plumbing
    def _candidate_webs(self) -> list[str]:
        """Candidate ``scheme://host/<web>`` bases of the folder, deepest
        first.  A folder share link carries only the server-relative
        folder path, so the site collection / sub-site that owns it has
        to be discovered by probing ``_api/web``."""
        parts = urlsplit(self.site_url)
        head = f"{parts.scheme}://{parts.netloc}"
        segs = [s for s in
                unquote(str(self.folder_path or "")).strip("/").split("/")
                if s]
        return [f"{head}/" + "/".join(quote(seg, safe="") for seg in
                                       segs[:i])
                for i in range(len(segs) - 1, 0, -1)]

    def _web_base(self) -> str:
        """``_api`` base: the web that owns ``folder_path``.

        Project libraries live in sub-sites (``/teams/ext158``,
        ``/teams/ext158/BTD``) while the link only names the tenant
        host.  Addressing REST from the tenant root makes
        ``GetFolderByServerRelativeUrl`` reach across site collections
        and SharePoint answers 403 "access denied" even for a properly
        signed-in user.  The owning web is probed once, then cached.
        """
        if self._web:
            return self._web
        parts = urlsplit(self.site_url)
        origin = f"{parts.scheme}://{parts.netloc}"
        folder = unquote(str(self.folder_path or "")).rstrip("/").lower()
        if not folder:
            self._web = self.site_url
            return self._web
        for candidate in self._candidate_webs():
            try:
                _, body = self._request(
                    "GET", f"{candidate}/_api/web"
                           "?$select=ServerRelativeUrl",
                    timeout=min(self.timeout, 5.0))
            except (TransportError, ConnectionError):
                continue
            web_raw = str((self._json(body).get("d") or {}).get(
                "ServerRelativeUrl") or "").rstrip("/")
            web = web_raw.lower()
            if web and folder.startswith(f"{web}/"):
                # M256: cache the web the server named, not the candidate
                # prefix that answered: a deeper path answers 200 with a
                # shorter ServerRelativeUrl, and _api addressed from that
                # deeper path is a 405.
                self._web = f"{origin}{quote(unquote(web_raw), safe='/')}"
                return self._web
        # no probe answered: keep the historical behaviour (tenant /
        # site root as given in the link) so the 403 names the real URL
        self._web = self.site_url
        return self._web

    def _api(self, tail: str) -> str:
        return f"{self._web_base()}/_api/{tail}"

    def _folder_url(self, relative: str = "") -> str:
        folder = join_folder(self.folder_path, relative)
        return self._api(
            "web/GetFolderByServerRelativeUrl("
            f"'{quote(folder, safe='/')}')")

    @staticmethod
    def _relative(path) -> str:
        """Relative path; absolute URLs (precheck probe) mean "the
        transport root"."""
        return "" if _is_absolute(path) else str(path or "")

    def _status_error(self, code: int, url: str) -> Exception:
        if code in (401, 403):
            base = f" [web {self._web}]" if self._web else ""
            return TransportError(
                f"not signed in / access denied (http {code}): {url}{base}")
        if code == 404:
            return TransportError(
                f"not found - check the site link / folder "
                f"(http 404): {url}")
        if code == 429 or 500 <= code <= 599:
            return ConnectionError(f"sharepoint busy (http {code}): {url}")
        return TransportError(f"http {code}: {url}")

    def _request(self, method: str, url: str, data: bytes | None = None,
                 headers: dict | None = None,
                 allow: tuple[int, ...] = (),
                 timeout: float | None = None) -> tuple[int, bytes]:
        self.last_request = (method, url)
        req = urllib.request.Request(url, data=data, method=method)
        req.add_header("Accept", "application/json;odata=verbose")
        req.add_header("User-Agent", self.USER_AGENT)
        for key, value in (headers or {}).items():
            req.add_header(key, value)
        try:
            with self._opener.open(req,
                                   timeout=timeout or self.timeout) as resp:
                status = int(getattr(resp, "status", 200) or 200)
                body = resp.read() or b""
        except urllib.error.HTTPError as exc:
            code = int(getattr(exc, "code", 0) or 0)
            if code in allow:
                return code, b""
            error = self._status_error(code, url)
            error.body = _response_snippet(exc)
            raise error from exc
        except urllib.error.URLError as exc:
            raise ConnectionError(
                f"sharepoint unreachable: {url} "
                f"({getattr(exc, 'reason', exc)})") from exc
        return status, body

    @staticmethod
    def _json(body: bytes) -> dict:
        try:
            data = json.loads(body.decode("utf-8", "replace") or "{}")
        except ValueError:
            return {}
        return data if isinstance(data, dict) else {}

    def _digest_value(self, refresh: bool = False) -> str:
        """Form digest from ``_api/contextinfo`` (``X-RequestDigest``).

        Known limitation (NXP + MCAS proxy): on tenants where SharePoint
        REST is fronted by an MCAS proxy, ``contextinfo`` answers with an
        HTML ``Continue`` interstitial (a browser JavaScript handshake)
        instead of JSON.  ``urllib`` cannot run that handshake, so
        ``FormDigestValue`` stays empty and the upload is blocked even
        though the session is still valid.  The ``session may have
        expired`` wording below is therefore misleading in that case -
        genuine expiry surfaces as HTTP 401/403 on the probe instead.
        """
        if self._digest and not refresh:
            return self._digest
        try:
            _, body = self._request("POST", self._api("contextinfo"), data=b"")
        except TransportError as exc:
            if "http 405" not in str(exc):
                raise
            # tenants that only accept the legacy GET verb on contextinfo
            _, body = self._request("GET", self._api("contextinfo"))
        info = (self._json(body).get("d") or {}).get(
            "GetContextWebInformation") or {}
        value = str(info.get("FormDigestValue") or "")
        if not value:
            raise TransportError(
                "sharepoint contextinfo returned no form digest - the "
                "session may have expired")
        self._digest = value
        return value

    # --------------------------------------------------------- seam
    def head(self, path="") -> None:
        """Reachability probe: the upload-root folder must be listed."""
        self._request("GET", self._folder_url(self._relative(path)))

    def mkdirs(self, path="") -> None:
        """Create every missing folder segment under the upload root
        (``Folders/add``); an already-existing folder (http 409) is
        fine.  An empty path only ensures the root is reachable."""
        relative = self._relative(path).strip("/")
        if not relative:
            self.head("")
            return
        parent = ""
        for part in [p for p in relative.split("/") if p]:
            parent = f"{parent}/{part}" if parent else part
            if parent in self._known_dirs:
                continue
            url = self._folder_url(parent.rsplit("/", 1)[0]
                                   if "/" in parent else "") \
                + f"/Folders/add('{quote(part)}')"
            try:
                self._request("POST", url, headers={
                    "X-RequestDigest": self._digest_value()}, allow=(409,))
            except TransportError as exc:
                text = str(exc)
                if "http 405" not in text or "Folders/add" not in text:
                    raise
                # M256: tenants that refuse the Folders/add method take the
                # documented SP.Folder payload on _api/web/folders instead.
                payload = json.dumps({
                    "__metadata": {"type": "SP.Folder"},
                    "ServerRelativeUrl": join_folder(self.folder_path, parent),
                }).encode("utf-8")
                self._request(
                    "POST", self._api("web/folders"), data=payload,
                    headers={
                        "Content-Type": "application/json; odata=verbose",
                        "X-RequestDigest": self._digest_value()},
                    allow=(409,))
            self._known_dirs.add(parent)

    def exists(self, path) -> bool:
        relative = self._relative(path)
        if not relative:
            return False
        url = self._api(
            "web/GetFileByServerRelativeUrl("
            f"'{quote(join_folder(self.folder_path, relative), safe='/')}')")
        try:
            self._request("GET", url)
            return True
        except TransportError:
            return False

    def put(self, path, data: bytes) -> str:
        relative = str(path or "").strip("/")
        parent, _, name = relative.rpartition("/")
        if parent:
            self.mkdirs(parent)
        url = (self._folder_url(parent)
               + f"/Files/add(url='{quote(name)}',overwrite=true)")
        self._request("POST", url, data=data, headers={
            "Content-Type": "application/octet-stream",
            "X-RequestDigest": self._digest_value()})
        return f"{self.site_url}{join_folder(self.folder_path, relative)}"

    def current_user(self) -> str:
        """Display name of the signed-in user (``Title`` -> ``LoginName``)."""
        _, body = self._request("GET", self._api("web/currentuser"))
        data = self._json(body).get("d") or {}
        return str(data.get("Title") or data.get("LoginName") or "")


# ============================================================== results
@dataclass
class UploadResult:
    name: str
    status: str                 # UPLOADED | DEDUPED | FAILED | BLOCKED
    attempts: int = 0
    sha256: str = ""
    url: str = ""
    ts: str = ""
    detail: str = ""

    def to_dict(self) -> dict:
        return {"name": self.name, "status": self.status,
                "attempts": self.attempts, "sha256": self.sha256,
                "url": self.url, "ts": self.ts, "detail": self.detail}


def filter_allowed(name: str, whitelist: list[str]) -> str | None:
    """Black/white-list gate: returns a reject reason or None."""
    if any(fnmatch.fnmatch(name, pat) for pat in NAME_BLACKLIST):
        return "never uploaded"
    if Path(name).suffix.lower() in BLACKLIST_SUFFIXES:
        return "blacklisted type"
    if whitelist and not any(fnmatch.fnmatch(name, pat)
                             for pat in whitelist):
        return "not in whitelist"
    return None


# ============================================================= uploader
class SharePointUploader:
    """Unattended uploader with precheck / retry / dedup / fallback."""

    LEDGER = "upload_ledger.json"

    def __init__(self, outbox, *, state_dir=None, transport=None,
                 now=None, sleep=time.sleep):
        self.outbox = Path(outbox)
        self.outbox.mkdir(parents=True, exist_ok=True)
        self.state_dir = Path(state_dir) if state_dir else self.outbox
        self.state_dir.mkdir(parents=True, exist_ok=True)
        self.transport = transport
        self.config = UploadConfig()
        self.now = now or datetime.now
        self._sleep = sleep
        self.audit: list[tuple[str, str, str]] = []
        self.ledger: list[dict] = []          # successful book-keeping
        self._load_ledger()

    # ------------------------------------------------------------ log
    def _log(self, action: str, detail: str) -> None:
        ts = self.now()
        self.audit.append((ts.isoformat(timespec="seconds"), action,
                           detail))
        print(f"[UPLOAD] {ts:%Y-%m-%d %H:%M:%S} {action}: {detail}")

    # --------------------------------------------------------- config
    def apply_config(self, cfg: dict | UploadConfig) -> None:
        """Hot update from a P2-2 config dict (or UploadConfig)."""
        if isinstance(cfg, UploadConfig):
            self.config = cfg
        else:
            self.config = UploadConfig.from_config(cfg)
        self._log("config", f"enabled={self.config.enabled} "
                            f"site={self.config.site_url or '-'} "
                            f"dir={self.config.project_dir or '-'} "
                            f"retry={self.config.retry_count}")

    # ---------------------------------------------------------- ledger
    def _load_ledger(self) -> None:
        path = self.state_dir / self.LEDGER
        if path.is_file():
            try:
                self.ledger = json.loads(
                    path.read_text(encoding="utf-8"))
            except (json.JSONDecodeError, OSError):
                self.ledger = []

    def _save_ledger(self) -> None:
        path = self.state_dir / self.LEDGER
        path.write_text(json.dumps(self.ledger, ensure_ascii=False,
                                   indent=2), encoding="utf-8")

    # -------------------------------------------------------- precheck
    def precheck(self) -> list[str]:
        """Connectivity + permission + directory-writable probes.

        M254d: a failure names the failing STAGE (read = reachability,
        write = folder creation), the HTTP method + URL, the status code
        and a short response-body snippet - "connectivity: site
        unreachable" could not tell a 401 read from a 403 write.
        M256: the method + URL are the transport's ``last_request`` (the
        request that actually failed), not a label.
        """
        problems: list[str] = []
        cfg = self.config
        if not cfg.enabled:
            problems.append("cloud archive disabled in config")
        if not cfg.site_url:
            problems.append("site_url missing")
        if self.transport is None:
            problems.append("no transport configured")
            self._log("precheck", "; ".join(problems) or "OK")
            return problems
        read_url = cfg.site_url or "/"
        try:
            self.transport.head(read_url)
        except (ConnectionError, TransportError) as exc:
            method, url = getattr(self.transport, "last_request", None) \
                or ("HEAD", read_url)
            problems.append(self._probe_problem("read", method, url, exc))
        dest = self._dest_dir()
        write_url = (f"{cfg.site_url.rstrip('/')}/{dest}"
                     if cfg.site_url and dest else dest)
        try:
            self.transport.mkdirs(dest)
        except (TransportError, ConnectionError) as exc:
            method, url = getattr(self.transport, "last_request", None) \
                or ("MKCOL", write_url)
            problems.append(self._probe_problem("write", method, url, exc))
        self._log("precheck", "; ".join(problems) or "OK")
        return problems

    @staticmethod
    def _probe_problem(stage: str, method: str, url: str,
                       exc: Exception) -> str:
        """One probe failure: stage + request + status + body snippet."""
        text = str(exc or "").strip()
        match = re.search(r"http\s*(\d{3})", text, re.IGNORECASE)
        line = f"{stage} failed: {method} {url}"
        if match:
            code = int(match.group(1))
            reason = http.client.responses.get(code, "")
            line += f" -> HTTP {code}" + (f" {reason}" if reason else "")
        else:
            line += f" -> {text or 'unknown error'}"
        body = " ".join(str(getattr(exc, "body", "") or "").split())
        if body:
            line += f': "{body[:_BODY_SNIPPET_CHARS]}"'
        return line

    def _dest_dir(self) -> str:
        """``<upload root>/<project_dir>/<dest_segments...>``."""
        parts = [str(self.config.project_dir or "").strip("/")]
        parts += [str(part).strip("/") for part in self.config.dest_segments]
        return "/".join(part for part in parts if part)

    # ---------------------------------------------------------- upload
    def upload_file(self, path) -> UploadResult:
        """One file through the full gate chain."""
        path = Path(path)
        cfg = self.config
        ts = self.now()
        reason = filter_allowed(path.name, cfg.whitelist)
        if reason is not None:
            self._log("blocked", f"{path.name}: {reason}")
            return UploadResult(path.name, "BLOCKED", detail=reason)
        if not cfg.enabled or self.transport is None or not cfg.site_url:
            self._log("skip", f"{path.name}: uploader not configured")
            return UploadResult(path.name, "FAILED",
                                detail="not configured")
        digest = file_sha256(path)
        dest_dir = self._dest_dir()
        remote = f"{dest_dir}/{path.name}" if dest_dir else path.name
        # dedup: identical content already on the cloud
        for row in self.ledger:
            if row["name"] == path.name and row["sha256"] == digest \
                    and row["status"] == "UPLOADED":
                self._log("dedup", f"{path.name}: identical copy "
                                   f"already uploaded")
                return UploadResult(path.name, "DEDUPED", sha256=digest,
                                    url=row["url"], ts=ts.isoformat(
                                        timespec="seconds"),
                                    detail="same hash already on cloud")
        # overwrite policy: skip never replaces remote content
        if cfg.overwrite_policy == "skip" and \
                self.transport.exists(remote):
            self._log("dedup", f"{path.name}: remote exists, "
                               f"policy=skip")
            return UploadResult(path.name, "DEDUPED", sha256=digest,
                                ts=ts.isoformat(timespec="seconds"),
                                detail="remote exists, policy=skip")
        data = path.read_bytes()
        attempts = 0
        last_err = ""
        while attempts <= cfg.retry_count:
            attempts += 1
            try:
                url = self.transport.put(remote, data)
            except ConnectionError as exc:
                last_err = str(exc)
                if not cfg.resume_on_disconnect:
                    break
                self._log("retry", f"{path.name}: attempt {attempts} "
                                   f"failed ({exc}), resume on")
                self._sleep(0)
                continue
            except TransportError as exc:
                last_err = str(exc)
                break
            result = UploadResult(path.name, "UPLOADED",
                                  attempts=attempts, sha256=digest,
                                  url=url,
                                  ts=ts.isoformat(timespec="seconds"))
            self.ledger.append(result.to_dict())
            self._save_ledger()
            self._log("uploaded", f"{path.name} -> {url} "
                                  f"sha256={digest[:12]} "
                                  f"attempts={attempts}")
            return result
        # fallback: the file stays in the local outbox, nothing lost
        self._log("failed", f"{path.name}: kept in outbox "
                            f"({last_err or 'exhausted retries'})")
        return UploadResult(path.name, "FAILED", attempts=attempts,
                            sha256=digest,
                            ts=ts.isoformat(timespec="seconds"),
                            detail=last_err)

    def upload_pending(self, source=None) -> list[UploadResult]:
        """Upload every allowed file in the outbox (or given list)."""
        files = ([Path(p) for p in source] if source is not None
                 else sorted(p for p in self.outbox.iterdir()
                             if p.is_file()))
        return [self.upload_file(p) for p in files]

    # ------------------------------------------- modes (user 2026-10-14)
    def sync_folder(self, source=None) -> list[UploadResult]:
        """Real-time sync: mirror the local folder INTO the SharePoint
        folder - every allowed file is uploaded once (the hash dedup
        skips copies already on the cloud), failures stay queued in the
        outbox for the next sweep."""
        src = Path(source) if source else self.outbox
        files = sorted(p for p in src.rglob("*") if p.is_file())
        return self.upload_pending(source=files)

    def pack_and_upload(self, source=None,
                        ) -> tuple[UploadResult | None, Path | None]:
        """Packaged upload: zip every file of the local folder into a
        timestamped archive (``<folder>_<YYYYMMDD_HHMMSS>.zip``) and
        upload it through the normal gate chain (dedup / retry /
        policy).  Marks the period as packed."""
        src = Path(source) if source else self.outbox
        files = sorted(p for p in src.rglob("*") if p.is_file())
        if not files:
            self._log("pack", f"{src}: nothing to pack")
            self.mark_packed()
            return None, None
        stamp = self.now().strftime("%Y%m%d_%H%M%S")
        zpath = self.state_dir / f"{src.name or 'upload'}_{stamp}.zip"
        with zipfile.ZipFile(zpath, "w", zipfile.ZIP_DEFLATED) as zf:
            for p in files:
                zf.write(p, arcname=str(p.relative_to(src)))
        self._log("pack", f"{len(files)} files -> {zpath.name}")
        result = self.upload_file(zpath)
        self.mark_packed()
        return result, zpath

    def pack_due(self, now: float | None = None) -> bool:
        """True when a new packaged upload is due (never packed yet, or
        the configured period elapsed since the last pack)."""
        if not self.config.last_pack_ts:
            return True
        period_s = PERIOD_DAYS.get(self.config.pack_period, 7) * 86400
        return (now if now is not None else time.time()) \
            - self.config.last_pack_ts >= period_s

    def mark_packed(self) -> None:
        """Record the pack moment for the period scheduler."""
        self.config.last_pack_ts = time.time()

    # ---------------------------------------------------------- query
    def records(self) -> list[dict]:
        """Ledger book-keeping for the GUI 台账 view."""
        return list(self.ledger)
