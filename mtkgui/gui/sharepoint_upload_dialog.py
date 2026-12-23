# -*- coding: utf-8 -*-
"""Report > SharePoint Upload dialog (user direction 2026-10-14).

Pure-incremental GUI on top of the P2-8 :class:`SharePointUploader`
engine (precheck / retry / dedup / outbox / ledger stay in the engine):

  * SharePoint site link + TEST CONNECTION probe (connectivity +
    permission + directory writable, honest result either way)
  * local folder picker used as the upload source
  * upload mode:  1. Real-time sync  - mirror the local folder into
    the SharePoint folder (hash dedup, failures stay queued)
                   2. Packaged upload - zip the folder with a timestamp
    and upload once per period (day / week / bi-weekly / month /
    quarter / half-year / year)
  * config persisted to the STATION config (``sharepoint:`` section of
    ``Station_Equipment_config.yaml`` - one site / sign-in per station,
    M254c); the upload FOLDER belongs to the project and lives in the
    project YAML as the root key ``local_folder:``.  A 30 s timer drives
    the selected mode while the dialog is open

Virtual mode uses the FakeSharePoint transport (demo), Real mode talks
HTTP to the configured site - mirroring the station-wide virtual/
real split.

Sign-in model (factory facing): the station signs in ONCE through the
embedded WebEngine window (``Connect & Sign in…``); the resulting
``FedAuth`` / ``rtFa`` cookies persist under
``sharepoint_state/webprofile`` and ``session.json`` - the password
never reaches MTK GUI.  When the tenant / MCAS proxy expires the
session, the probe reports 401/403: sign in again in the same window.
The local outbox keeps every pending file until the session is valid
again, so a stale session cannot lose data.
"""
from __future__ import annotations

import re
import time
from datetime import datetime
from pathlib import Path

from PySide6.QtCore import Qt, Signal
from PySide6.QtWidgets import (
    QComboBox,
    QDialog,
    QDialogButtonBox,
    QFileDialog,
    QFormLayout,
    QGroupBox,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QMessageBox,
    QPlainTextEdit,
    QPushButton,
    QRadioButton,
    QStackedWidget,
    QVBoxLayout,
    QWidget,
)

from mtkgui import app_paths
from mtkgui.engine.browser_session import read_session_cookies
from mtkgui.engine.sharepoint_site import (
    SharePointSession,
    SharePointSite,
    host_of,
    parse_browser_cookies,
    parse_sharepoint_link,
    session_cookies,
)
from mtkgui import project_sharepoint, report_paths, sharepoint_store, \
    station_config
from mtkgui.gui.dialog_sizing import apply_scroll_to_dialog, fit_dialog
from mtkgui.engine.uploader import (
    MANIFEST_PATTERNS,
    MODE_PACKAGED,
    MODE_SYNC,
    PERIODS,
    FakeSharePoint,
    HttpSharePoint,
    SharePointRestTransport,
    SharePointUploader,
    TransportError,
)

#: signed-in session file inside the SharePoint state dir
SESSION_NAME = "session.json"

#: Chrome user agent - some tenants reject the stock Qt WebEngine UA
CHROME_UA = ("Mozilla/5.0 (Windows NT 10.0; Win64; x64) "
             "AppleWebKit/537.36 (KHTML, like Gecko) "
             "Chrome/124.0.0.0 Safari/537.36")

#: M10-FIX4 F2: effective site for the virtual (FakeSharePoint)
#: transport when the operator left the Site link empty - the field
#: only DISPLAYS a placeholder, so the uploader must not treat the
#: empty text as "not configured" in virtual mode.
VIRTUAL_SITE = "https://virtual.sharepoint.local/ict-reports"


def candidate_config_paths():
    """M86: the LEGACY per-project config location (read-only)."""
    yield sharepoint_store.config_path()


def load_upload_config() -> dict:
    """The station's ``sharepoint`` section (M254c)."""
    return sharepoint_store.load_config()


def save_upload_config(section: dict, path=None) -> Path:
    """Persist the ``sharepoint`` section into the station config."""
    return sharepoint_store.save_config(section, path=path)


#: period key -> the label shown in the combo (order follows PERIODS)
PERIOD_LABELS = {
    "daily": "Daily",
    "weekly": "Weekly",
    "biweekly": "Bi-weekly",
    "monthly": "Monthly",
    "quarterly": "Quarterly",
    "semiannual": "Semi-annual (half year)",
    "yearly": "Yearly",
}


class SharePointSignInDialog(QDialog):
    """Embedded login window (QtWebEngine) for the real NXP site.

    The operator signs in with their own corporate account (MFA
    included) in a normal browser window; MTK GUI only captures the
    resulting FedAuth / rtFa session cookies - the password never
    reaches the application.  The web profile (cookie store) persists
    under ``sharepoint_state/webprofile`` so the tenant session
    survives a dialog close.

    ``view_factory`` lets tests inject a stub view (no QtWebEngine
    process needed); :meth:`add_cookie` is the single success-detection
    entry point for both the live cookie store and the tests.
    """

    def __init__(self, parent=None, *, site_url: str = "", profile_dir=None,
                 view_factory=None):
        super().__init__(parent)
        self.setWindowTitle("SharePoint Sign-in")
        self.setModal(True)
        fit_dialog(self, 900, 680)
        self.site_url = str(site_url or "")
        self.profile_dir = Path(profile_dir) if profile_dir else None
        self.host = host_of(self.site_url)
        self.signed_in = False
        self.session_cookies: list[dict] = []

        root = QVBoxLayout(self)
        body = QWidget()
        body_lay = QVBoxLayout(body)
        body_lay.setContentsMargins(0, 0, 0, 0)
        self.url_label = QLineEdit()
        self.url_label.setReadOnly(True)
        self.url_label.setPlaceholderText("sign-in page…")
        body_lay.addWidget(self.url_label)
        self.view = (view_factory() if view_factory is not None
                     else self._make_view())
        body_lay.addWidget(self.view, 1)
        self.status = QLabel("Sign in with your NXP account (MFA included)."
                             " MTK GUI stores no password.")
        self.status.setWordWrap(True)
        body_lay.addWidget(self.status)
        # M34: body scrolls, Close stays outside (always visible)
        apply_scroll_to_dialog(self, body)
        buttons = QDialogButtonBox(QDialogButtonBox.StandardButton.Close)
        buttons.rejected.connect(self.reject)
        root.addWidget(buttons)

    # ------------------------------------------------------- web view
    def _make_view(self):
        from PySide6.QtCore import QUrl
        from PySide6.QtWebEngineCore import QWebEnginePage, QWebEngineProfile
        from PySide6.QtWebEngineWidgets import QWebEngineView
        profile = QWebEngineProfile("mtkgui-sharepoint", self)
        if self.profile_dir is not None:
            self.profile_dir.mkdir(parents=True, exist_ok=True)
            profile.setPersistentStoragePath(str(self.profile_dir))
            profile.setPersistentCookiesPolicy(
                QWebEngineProfile.PersistentCookiesPolicy
                .ForcePersistentCookies)
        profile.setHttpUserAgent(CHROME_UA)
        page = QWebEnginePage(profile, self)
        view = QWebEngineView(self)
        view.setPage(page)
        # M13: the profile must outlive the page.  Created as a child of
        # this dialog the profile was destroyed BEFORE the page/view ->
        # "Release of profile requested but WebEnginePage still not
        # deleted" followed by a SIGSEGV when the dialog closed.  Parent
        # it to the view so it is released last (page -> view ->
        # profile).
        profile.setParent(view)
        store = profile.cookieStore()
        store.cookieAdded.connect(self._on_qt_cookie)
        store.loadAllCookies()
        view.urlChanged.connect(
            lambda url: self.url_label.setText(url.toString()))
        view.load(QUrl(self.site_url))
        return view

    def _on_qt_cookie(self, cookie):
        """Qt cookie store -> the plain dict :meth:`add_cookie` wants."""
        def text(data) -> str:
            return bytes(data).decode("utf-8", "ignore")

        self.add_cookie({"name": text(cookie.name().data()),
                         "value": text(cookie.value().data()),
                         "domain": cookie.domain(),
                         "path": cookie.path() or "/",
                         "secure": cookie.isSecure()})

    # ------------------------------------------------- signed-in state
    def add_cookie(self, cookie: dict) -> bool:
        """Keep a session cookie for the site host; the first FedAuth /
        rtFa cookie marks the sign-in as complete."""
        kept = session_cookies([cookie], self.host)
        if not kept:
            return False
        current = kept[0]
        self.session_cookies = [
            c for c in self.session_cookies
            if (c.get("name"), c.get("path")) !=
            (current.get("name"), current.get("path"))]
        self.session_cookies.append(current)
        if not self.signed_in:
            self.signed_in = True
            self.status.setProperty("tone", "ok")
            self.status.setText("Signed in — close this window")
        return True


#: M254d: characters a pasted session-cookie VALUE may contain
COOKIE_VALUE_RE = re.compile(r"^[A-Za-z0-9+/=_\-~.%]+$")
#: the two session cookies, in the order the dialog shows them
COOKIE_NAMES = ("FedAuth", "rtFa")


def _strip_wrapping(text: str) -> str:
    """Drop surrounding whitespace and one layer of quotes."""
    return str(text or "").strip().strip('"').strip("'").strip()


def clean_cookie_value(text: str) -> str:
    """The bare cookie value of one pasted line.

    Tolerates a full ``FedAuth=…`` / ``rtFa=…`` line, surrounding quotes,
    stray whitespace and the trailing ``;`` browsers copy with the value:
    the operator pastes what F12 shows, the dialog strips the packaging.
    """
    value = _strip_wrapping(" ".join(str(text or "").split()))
    lowered = value.lower()
    for name in COOKIE_NAMES:
        if lowered.startswith(f"{name.lower()}="):
            value = value[len(name) + 1:]
            break
    return _strip_wrapping(value.rstrip(";"))


class ImportBrowserSessionDialog(QDialog):
    """Paste a browser-exported session (FedAuth / rtFa) to SKIP the
    embedded login window (2026-10-26 user direction: the embedded
    sign-in fails with MSIS3173 at the AD FS level, so the operator
    signs in in their OWN browser first and imports the session here).

    M254d (ISSUE-10): one labelled row per cookie - a fixed ``FedAuth=``
    prefix, a value field and the row's own **Import** button.  The old
    single free-text box made the operator paste both cookies into one
    paragraph and produced "no usable session" for a missing ``=``.
    Only the two session cookies are accepted - no password, no token,
    no web engine involved.
    """

    def __init__(self, parent=None, *, site_url: str = "") -> None:
        super().__init__(parent)
        self.setWindowTitle("Import Browser Session")
        self.setModal(True)
        fit_dialog(self, 660, 340)
        self.site_url = str(site_url or "")
        root = QVBoxLayout(self)
        body = QWidget()
        body_lay = QVBoxLayout(body)
        body_lay.setContentsMargins(0, 0, 0, 0)
        body_lay.setSpacing(4)
        hint = QLabel(
            "Sign in with your NXP account in your OWN browser first "
            "(Edge / Chrome, MFA included).  F12 → Application → Cookies → "
            "the site domain, then paste ONLY the value of each cookie - a "
            "full \"FedAuth=…\" line, quotes and a trailing \";\" are "
            "accepted.  Both are required and no password is stored.")
        hint.setWordWrap(True)
        hint.setObjectName("muted")
        body_lay.addWidget(hint)
        self.fed_edit = QLineEdit()
        self.rtfa_edit = QLineEdit()
        self.fed_edit.setPlaceholderText("paste the FedAuth value here")
        self.rtfa_edit.setPlaceholderText("paste the rtFa value here")
        self.fed_error = QLabel("")
        self.rtfa_error = QLabel("")
        for prefix, edit, error, attr in (
                ("FedAuth=", self.fed_edit, self.fed_error, "fed"),
                ("rtFa=", self.rtfa_edit, self.rtfa_error, "rtfa")):
            row = QHBoxLayout()
            tag = QLabel(prefix)
            tag.setObjectName("strong")
            row.addWidget(tag)
            row.addWidget(edit, 1)
            button = QPushButton("Import")
            button.setObjectName(f"btn_import_{attr}")
            button.clicked.connect(self._try_import)
            row.addWidget(button)
            body_lay.addLayout(row)
            error.setProperty("tone", "error")
            error.setWordWrap(True)
            error.hide()
            body_lay.addWidget(error)
        body_lay.addStretch(1)
        # M34: the body becomes one scroll area (inserted at the same
        # layout index) - never added again as a sibling
        apply_scroll_to_dialog(self, body)

    # --------------------------------------------------------- validation
    def _set_invalid(self, edit: QLineEdit, error: QLabel,
                     problem: str) -> None:
        """Mark one value field red and explain what is missing."""
        edit.setProperty("invalid", bool(problem))
        edit.style().unpolish(edit)
        edit.style().polish(edit)
        error.setText(problem)
        error.setVisible(bool(problem))

    def _try_import(self) -> None:
        """Both values must be complete before the dialog accepts."""
        ok = True
        for name, edit, error in (
                ("FedAuth", self.fed_edit, self.fed_error),
                ("rtFa", self.rtfa_edit, self.rtfa_error)):
            value = clean_cookie_value(edit.text())
            problem = ""
            if not value:
                problem = f"Missing {name}"
            elif not COOKIE_VALUE_RE.match(value):
                problem = f"Invalid characters in {name}"
            self._set_invalid(edit, error, problem)
            ok = ok and not problem
        if not ok:
            return
        self.accept()

    def pasted_text(self) -> str:
        """The session text ``parse_browser_cookies`` accepts."""
        return (f"FedAuth={clean_cookie_value(self.fed_edit.text())}\n"
                f"rtFa={clean_cookie_value(self.rtfa_edit.text())}")


class SharePointUploadDialog(QDialog):
    """Configure / test / drive the SharePoint upload (Report menu)."""

    #: (message) one line for the main-window Event Log
    action_logged = Signal(str)
    #: the sharepoint config section was saved
    config_saved = Signal(dict)

    #: auto-drive interval while the dialog is open
    TICK_MS = 30_000

    #: M13-FIX F3: after a failed automatic pack never auto-retry for at
    #: least this long (seconds) - a 30 s retry storm is not acceptable
    AUTO_PACK_BACKOFF_S = 300.0

    def __init__(self, parent=None, *, virtual: bool = False,
                 config_path=None, uploader: SharePointUploader | None = None,
                 state_dir=None, session: SharePointSession | None = None,
                 project_yaml_path=None):
        super().__init__(parent)
        self.setWindowTitle("SharePoint Upload")
        self.setModal(True)
        self.virtual = bool(virtual)
        self._config_path = (Path(config_path) if config_path else None)
        #: M254c: the loaded project YAML owns the local folder; None =
        #: no project open (the folder row is then read-only + hinted)
        self._project_yaml_path = (Path(project_yaml_path)
                                   if project_yaml_path else None)
        self._state_dir = (Path(state_dir) if state_dir else None)
        self._state_root = (self._state_dir or
                            app_paths.work_dir() / "sharepoint_state")
        # M13-FIX F2: one uploader per dialog session (injected instances
        # are never replaced); rebuilt only when the effective section
        # changes, so a successful pack suppresses the 30 s tick.
        self._uploader = uploader
        self._uploader_injected = uploader is not None
        self._uploader_sig = None
        # last successful pack (epoch), restored from the config file
        self._last_pack_ts = 0.0
        #: M254d: FedAuth / rtFa of the last successful browser-session
        #: import, persisted with the section so a station keeps working
        #: after a restart (ISSUE-10)
        self._section_cookies: dict[str, str] = {"fedauth": "", "rtfa": ""}
        # F3: until this epoch an auto pack is suppressed after a failure
        self._auto_pack_backoff_until = 0.0
        # M123: one synchronous probe at a time (no queued button clicks)
        self._probe_busy = False
        # signed-in session: injected (tests / embedders) or restored
        # from the persisted session.json; virtual mode never signs in
        self._session = session if session is not None else (
            None if self.virtual else
            SharePointSession.load(self._state_root / SESSION_NAME))
        # M10-FIX2 F4: the audit view (and the DialogCenterer's 1.5x
        # first-show enlargement) used to inflate the dialog past
        # 900x1000 and detach Close from the content.  fit_dialog now
        # clamps the height to the screen and lets the user maximize
        # (2026-10-26) - the hard maximum size is gone, the bottom
        # button row stays reachable in every state.
        fit_dialog(self, 960, 620)

        root = QVBoxLayout(self)
        self._stack = QStackedWidget()
        root.addWidget(self._stack, 1)

        # ------------------------------------------------ level A (status)
        page_a = QWidget()
        a_lay = QVBoxLayout(page_a)
        self.status_label = QLabel("")
        self.status_label.setWordWrap(True)
        a_lay.addWidget(self.status_label)
        # M254d (ISSUE-12): four bare buttons in one row were a row of
        # guesses - each action is now a guide row: the button on the
        # left, a muted one-line explanation beside it.
        guide = QGroupBox()
        guide.setObjectName("spGuide")
        guide_lay = QVBoxLayout(guide)
        guide_lay.setSpacing(8)
        self.btn_a_test = QPushButton("Test connection")
        self.btn_a_test.clicked.connect(self.test_connection)
        self.btn_a_upload = QPushButton("Upload pending now")
        self.btn_a_upload.clicked.connect(self.upload_pending_now)
        self.btn_a_advanced = QPushButton("Advanced…")
        self.btn_a_advanced.clicked.connect(self._show_advanced)
        self.btn_a_close = QPushButton("Close")
        self.btn_a_close.clicked.connect(self.reject)
        self.guide_labels: list[QLabel] = []
        for button, explanation in (
                (self.btn_a_test,
                 "Checks the site is reachable and your sign-in can write "
                 "to the folder."),
                (self.btn_a_upload,
                 "Uploads every queued report immediately instead of "
                 "waiting for the schedule."),
                (self.btn_a_advanced,
                 "Connection, local folder and upload mode settings."),
                (self.btn_a_close,
                 "Hides this window; the upload service keeps running.")):
            row = QHBoxLayout()
            button.setFixedWidth(200)
            row.addWidget(button)
            label = QLabel(explanation)
            label.setObjectName("muted")
            label.setWordWrap(False)
            row.addWidget(label, 1)
            guide_lay.addLayout(row)
            self.guide_labels.append(label)
        a_lay.addWidget(guide)
        a_lay.addStretch(1)
        self._stack.addWidget(page_a)

        # ------------------------------------------------ level B (form)
        page_b = QWidget()
        b_lay = QVBoxLayout(page_b)
        body = QWidget()
        body_lay = QVBoxLayout(body)
        body_lay.setContentsMargins(0, 0, 0, 0)

        # ---------------------------------------------- connection box
        conn = QGroupBox("SharePoint Connection")
        form = QFormLayout(conn)
        # Editable URL combo: type/paste a new link or pick a saved site.
        # ``site_edit`` stays the inner QLineEdit for existing callers.
        self.site_combo = QComboBox()
        self.site_combo.setEditable(True)
        self.site_combo.setInsertPolicy(QComboBox.InsertPolicy.NoInsert)
        self.site_combo.setMaxVisibleItems(8)
        self.site_combo.setSizeAdjustPolicy(
            QComboBox.SizeAdjustPolicy.AdjustToMinimumContentsLengthWithIcon)
        self.site_combo.setMinimumContentsLength(24)
        self.site_combo.setToolTip(
            "SharePoint site link. Pick a previously saved URL from the "
            "list or type/paste a new one, then Save to station config.")
        self.site_edit = self.site_combo.lineEdit()
        self.site_edit.setPlaceholderText(
            "https://corp.sharepoint.com/sites/ict-reports")
        # M254d (ISSUE-10): one click saves the whole section (site,
        # token, mode, period, saved session) into the station config
        site_row = QHBoxLayout()
        site_row.addWidget(self.site_combo, 1)
        self.btn_save_station = QPushButton("Save to station config")
        self.btn_save_station.setObjectName("btn_save_station")
        self.btn_save_station.setToolTip(
            "Validate the site link, then write the whole sharepoint "
            "section into the station config file.")
        self.btn_save_station.clicked.connect(self._save_to_station_config)
        site_row.addWidget(self.btn_save_station)
        form.addRow("Site link:", site_row)
        self.token_edit = QLineEdit()
        self.token_edit.setEchoMode(QLineEdit.EchoMode.Password)
        self.token_edit.setPlaceholderText("bearer token (optional, legacy)")
        form.addRow("Token:", self.token_edit)
        sign_row = QHBoxLayout()
        self.btn_signin = QPushButton("Connect & Sign in…")
        self.btn_signin.clicked.connect(self.connect_and_sign_in)
        self.btn_signin.setEnabled(not self.virtual)
        sign_row.addWidget(self.btn_signin)
        self.signin_status = QLabel(
            "virtual mode: no sign-in needed" if self.virtual
            else "not signed in — sign in in your own browser, then "
                 "Import Browser Session (no password, no embedded "
                 "login)")
        self.signin_status.setWordWrap(True)
        sign_row.addWidget(self.signin_status, 1)
        form.addRow(sign_row)
        # 2026-10-26: the embedded login can be rejected by the tenant
        # (e.g. AD FS MSIS3173).  The browser-session path reuses the
        # operator's OWN browser login: Open in System Browser +
        # Import Browser Session (F12 copy / paste of FedAuth + rtFa).
        # NOTE: an automatic Edge debug-port handover was researched
        # and is BLOCKED on managed Edge 156 hosts (remote-debugging
        # port ignored on the real profile, App-Bound cookie
        # encryption, policies locked) - paste import is the working
        # path.
        browser_row = QHBoxLayout()
        self.btn_open_browser = QPushButton("Open in System Browser…")
        self.btn_open_browser.setToolTip(
            "Open the SharePoint site link in your own browser and "
            "start the session import in one step - sign in there, "
            "then paste the FedAuth / rtFa cookies in the import "
            "dialog.")
        self.btn_open_browser.setEnabled(not self.virtual)
        self.btn_open_browser.clicked.connect(self._open_in_system_browser)
        browser_row.addWidget(self.btn_open_browser)
        self.btn_import_session = QPushButton("Import Browser Session…")
        self.btn_import_session.setToolTip(
            "Skip the embedded login: sign in in your own browser, "
            "then paste the FedAuth / rtFa session cookies here.")
        self.btn_import_session.setEnabled(not self.virtual)
        self.btn_import_session.clicked.connect(self._import_browser_session)
        browser_row.addWidget(self.btn_import_session)
        browser_row.addStretch(1)
        form.addRow(browser_row)
        self.signin_hint = QLabel(
            "Tip: sign in in your own browser (Edge/Chrome) - the GUI "
            "only needs the FedAuth / rtFa session cookies, no "
            "password. Press F12 > Application > Cookies in the "
            "browser, copy both cookie lines for the site and paste "
            "them here.")
        self.signin_hint.setObjectName("muted")
        self.signin_hint.setWordWrap(True)
        form.addRow(self.signin_hint)
        test_row = QHBoxLayout()
        self.btn_test = QPushButton("Test Connection")
        self.btn_test.clicked.connect(self.test_connection)
        test_row.addWidget(self.btn_test)
        self.conn_status = QLabel("")
        self.conn_status.setWordWrap(True)
        test_row.addWidget(self.conn_status, 1)
        form.addRow(test_row)
        body_lay.addWidget(conn)

        # ------------------------------------------------- source folder
        src = QGroupBox("Local Folder")
        sform = QFormLayout(src)
        folder_row = QHBoxLayout()
        self.folder_edit = QLineEdit()
        self.folder_edit.setPlaceholderText(
            "folder to sync / pack (e.g. the report output folder)")
        folder_row.addWidget(self.folder_edit, 1)
        self.btn_browse = QPushButton("Browse…")
        self.btn_browse.clicked.connect(self._browse)
        folder_row.addWidget(self.btn_browse)
        sform.addRow(folder_row)
        # M254c: the folder is a PROJECT setting (root key ``local_folder``
        # of the loaded YAML), so it is only editable with a project open
        self.folder_hint = QLabel("")
        self.folder_hint.setObjectName("muted")
        self.folder_hint.setWordWrap(True)
        sform.addRow(self.folder_hint)
        if self._project_yaml_path is None:
            self.folder_edit.setEnabled(False)
            self.btn_browse.setEnabled(False)
            self.folder_hint.setText(
                "Open a project YAML to set its local folder.")
        else:
            self.folder_hint.hide()

        # ------------------------------------------------------- mode box
        mode = QGroupBox("Upload Mode")
        mform = QFormLayout(mode)
        self.rb_sync = QRadioButton(
            "Real-time sync - mirror the local folder into SharePoint "
            "(new / changed files only)")
        self.rb_packaged = QRadioButton(
            "Packaged upload - zip the folder with a timestamp and "
            "upload once per period")
        mform.addRow(self.rb_sync)
        mform.addRow(self.rb_packaged)
        self.period_combo = QComboBox()
        for key in PERIODS:
            self.period_combo.addItem(PERIOD_LABELS.get(key, key), key)
        mform.addRow("Period:", self.period_combo)
        self.rb_sync.toggled.connect(self._sync_mode_widgets)
        self.rb_packaged.toggled.connect(self._sync_mode_widgets)
        # Two-column compact layout: Local Folder | Upload Mode
        self.upload_row = QHBoxLayout()
        self.upload_row.setSpacing(10)
        self.upload_row.addWidget(src, 1)
        self.upload_row.addWidget(mode, 1)
        body_lay.addLayout(self.upload_row)

        # ------------------------------------------------- where things live
        info = QFormLayout()
        self.config_label = QLabel(f"Config: {self._config_target()}")
        self.config_label.setObjectName("muted")
        self.config_label.setWordWrap(True)
        self.config_label.setTextInteractionFlags(
            Qt.TextInteractionFlag.TextSelectableByMouse)
        info.addRow(self.config_label)
        self.dest_label = QLabel(f"Uploads to: {self._destination_text()}")
        self.dest_label.setObjectName("muted")
        self.dest_label.setWordWrap(True)
        self.dest_label.setTextInteractionFlags(
            Qt.TextInteractionFlag.TextSelectableByMouse)
        info.addRow(self.dest_label)
        body_lay.addLayout(info)

        # ------------------------------------------------------ actions
        actions = QHBoxLayout()
        self.btn_sync = QPushButton("Sync Now")
        self.btn_sync.clicked.connect(self.sync_now)
        actions.addWidget(self.btn_sync)
        self.btn_pack = QPushButton("Pack & Upload Now")
        self.btn_pack.clicked.connect(self.pack_now)
        actions.addWidget(self.btn_pack)
        actions.addStretch(1)
        body_lay.addLayout(actions)

        # ------------------------------------------------- status / audit
        if self.virtual:
            body_lay.addWidget(QLabel(
                "Virtual mode: the FakeSharePoint transport simulates "
                "the cloud (results marked virtual)."))
        self.audit_view = QPlainTextEdit()
        self.audit_view.setReadOnly(True)
        self.audit_view.setPlaceholderText("upload audit trail…")
        body_lay.addWidget(self.audit_view, 1)
        # M34/M86: the form scrolls, level B's button row stays outside
        apply_scroll_to_dialog(page_b, body)
        b_row = QHBoxLayout()
        self.btn_back = QPushButton("Back")
        self.btn_back.clicked.connect(self._show_status)
        b_row.addWidget(self.btn_back)
        b_row.addStretch(1)
        self.btn_save = QPushButton("Save")
        self.btn_save.clicked.connect(self.save_config)
        b_row.addWidget(self.btn_save)
        self.btn_close_b = QPushButton("Close")
        self.btn_close_b.clicked.connect(self.reject)
        b_row.addWidget(self.btn_close_b)
        b_lay.addLayout(b_row)
        self._stack.addWidget(page_b)

        # ----------------------------------------------------- timer
        self._timer = self._make_timer()

        # saved config -> fields (defaults: sync mode).  M254c: the
        # connection section is STATION scoped - an injected config_path
        # (tests / embedders) reads that plain YAML file instead, so a
        # local station file can never leak into an isolated dialog.
        if self._config_path is not None:
            saved = sharepoint_store.load_config(self._config_path)
        else:
            # one-time move of the legacy per-project JSON into the
            # station file, then read the station's own section
            sharepoint_store.migrate_legacy_config()
            saved = load_upload_config()
        self._apply_section(saved)
        self._apply_session()
        self._refresh_status()

    # ---------------------------------------------------------- plumbing
    def _config_target(self) -> Path:
        """Where the ``sharepoint`` section lives (station config)."""
        return self._config_path or station_config.station_path()

    def _make_timer(self):
        from PySide6.QtCore import QTimer
        timer = QTimer(self)
        timer.setInterval(self.TICK_MS)
        timer.timeout.connect(self._auto_tick)
        timer.start()
        return timer

    def _sync_mode_widgets(self):
        packaged = self.rb_packaged.isChecked()
        self.period_combo.setEnabled(packaged)
        self.btn_sync.setEnabled(not packaged)
        self.btn_pack.setEnabled(packaged)

    def _remember_site_url(self, link: str) -> None:
        """Put the saved URL first in the editable Site link dropdown."""
        history = []
        for url in self._site_url_history(link):
            if url not in history:
                history.append(url)
        self.site_combo.blockSignals(True)
        self.site_combo.clear()
        self.site_combo.addItems(history)
        self.site_combo.setEditText(link)
        self.site_combo.blockSignals(False)

    def _site_url_history(self, current: str = "") -> list:
        """Deduplicated saved site URLs, current first."""
        urls = []
        for raw in [current] + [
                self.site_combo.itemText(i)
                for i in range(self.site_combo.count())]:
            url = str(raw or "").strip()
            if url and url not in urls:
                urls.append(url)
        return urls

    def _apply_section(self, section: dict) -> None:
        saved_urls = section.get("site_urls") or []
        if not isinstance(saved_urls, (list, tuple)):
            saved_urls = []
        current_url = str(section.get("site_url") or "").strip()
        history = []
        for raw in [current_url] + list(saved_urls):
            url = str(raw or "").strip()
            if url and url not in history:
                history.append(url)
        self.site_combo.blockSignals(True)
        self.site_combo.clear()
        self.site_combo.addItems(history)
        self.site_combo.blockSignals(False)
        self.site_edit.setText(current_url)
        self.token_edit.setText(str(section.get("token") or ""))
        # M254c: the folder comes from the project YAML when one is open
        if self._project_yaml_path is not None:
            self.folder_edit.setText(
                project_sharepoint.read_local_folder(self._project_yaml_path))
        else:
            self.folder_edit.setText(str(section.get("local_folder") or ""))
        self._last_pack_ts = float(section.get("last_pack_ts") or 0.0)
        mode = str(section.get("upload_mode") or MODE_SYNC)
        idx = self.period_combo.findData(
            str(section.get("pack_period") or "weekly"))
        self.period_combo.setCurrentIndex(max(0, idx))
        if mode == MODE_PACKAGED:
            self.rb_packaged.setChecked(True)
        else:
            self.rb_sync.setChecked(True)
        self._sync_mode_widgets()
        # M254d: the saved browser session comes back with the section
        self._section_cookies = {
            "fedauth": str(section.get("fedauth") or "").strip(),
            "rtfa": str(section.get("rtfa") or "").strip(),
        }
        self._seed_session_from_section(section)

    def _seed_session_from_section(self, section: dict) -> None:
        """Rebuild the signed-in session from the station section.

        M254d: a station that saved its FedAuth / rtFa keeps working after
        a restart even when ``session.json`` is gone.  Nothing is written
        here - ``adopt_sign_in`` stays the only persistence path.
        """
        if self.virtual or (self._session and self._session.cookies):
            return
        fed = self._section_cookies.get("fedauth", "")
        rtfa = self._section_cookies.get("rtfa", "")
        link = str(section.get("site_url") or "").strip()
        if not (fed and rtfa and link):
            return
        try:
            parsed = parse_sharepoint_link(link)
        except ValueError:
            return
        self._session = SharePointSession(
            site=parsed.site, folder_path=parsed.folder_path,
            user="saved session", link=link,
            cookies=[{"name": "FedAuth", "value": fed},
                     {"name": "rtFa", "value": rtfa}])

    def _apply_session(self) -> None:
        """Show the persisted session (if any) as the sign-in status."""
        if self.virtual or not (self._session and self._session.cookies):
            return
        self.signin_status.setProperty("tone", "ok")
        self.signin_status.setText(
            f"Signed in as {self._session.user or 'signed-in user'} — "
            "SharePoint test-data upload ready")

    def current_section(self) -> dict:
        """The ``sharepoint`` section built from the current fields."""
        link = self.site_edit.text().strip()
        return {
            "enabled": True,
            "site_url": link,
            "site_urls": self._site_url_history(link),
            "token": self.token_edit.text().strip(),
            "local_folder": self.folder_edit.text().strip(),
            "upload_mode": (MODE_PACKAGED if self.rb_packaged.isChecked()
                            else MODE_SYNC),
            "pack_period": self.period_combo.currentData() or "weekly",
            # M13-FIX F1: part of the ``sharepoint.*`` section so it
            # round-trips through UploadConfig.to_config()
            "last_pack_ts": float(self._last_pack_ts),
            # M254d: the imported browser session travels with the
            # section (station scoped); the folder above does not
            "fedauth": self._section_cookies.get("fedauth", ""),
            "rtfa": self._section_cookies.get("rtfa", ""),
        }

    def _browse(self):
        start = self.folder_edit.text().strip() or str(Path.cwd())
        chosen = QFileDialog.getExistingDirectory(
            self, "Select the local upload folder", start)
        if chosen:
            self.folder_edit.setText(chosen)
            self._persist_local_folder()

    def _persist_local_folder(self) -> None:
        """Write the folder into the project YAML (root ``local_folder``).

        M254c: the folder is a project setting, so it is written next to
        ``plan:`` / ``yaml_build:`` - never into the station file.
        """
        if self._project_yaml_path is None:
            return
        try:
            project_sharepoint.write_local_folder(
                self._project_yaml_path, self.folder_edit.text().strip())
        except (OSError, ValueError) as exc:
            self._warn(f"Local folder not saved to the project YAML: {exc}")

    def _build_uploader(self) -> SharePointUploader:
        """The dialog's ONE uploader, wired to the CURRENT fields (the
        engine keeps ledger / dedup state per dialog session).  Ledger +
        archive zips live in a DEDICATED state dir - never inside the
        user's source folder (they would be re-synced / re-packed).

        M13-FIX F2: the instance is cached and reused by every 30 s tick;
        a new one is built only when the effective section (site /
        token / folder / mode / period / sign-in state) changes."""
        from mtkgui.engine.uploader import UploadConfig
        section = self.current_section()
        # M10-FIX4 F2: virtual mode accepts the displayed placeholder as
        # the effective site, so an empty field still packs / uploads
        # through FakeSharePoint (saved config keeps the empty text).
        if self.virtual and not section["site_url"]:
            section["site_url"] = VIRTUAL_SITE
        folder = section["local_folder"]
        state = self._state_root
        outbox = Path(folder) if folder else state / "sharepoint_outbox"
        sig = self._signature(section)
        if self._uploader is not None and (
                self._uploader_injected or sig == self._uploader_sig):
            uploader = self._uploader
        else:
            uploader = SharePointUploader(
                outbox, state_dir=state, transport=self._transport())
            self._uploader = uploader
            self._uploader_sig = sig
            # a deliberate field change (or sign-in) grants one fresh
            # auto attempt instead of inheriting the failure backoff
            self._auto_pack_backoff_until = 0.0
        cfg = UploadConfig.from_config({"sharepoint": section})
        # the in-session pack moment wins over the (possibly stale)
        # on-disk value - otherwise apply_config would reset it to 0
        cfg.last_pack_ts = max(cfg.last_pack_ts, self._last_pack_ts)
        # M86: remote destination is <root>/<PROJECT>/<identity> and only
        # the certificate manifest may travel (a saved explicit whitelist
        # still wins)
        cfg.dest_segments = [report_paths.project_key(),
                             sharepoint_store.identity_folder()]
        if not cfg.whitelist:
            cfg.whitelist = list(MANIFEST_PATTERNS)
            if cfg.mode == MODE_PACKAGED:
                # packaged mode's payload IS the timestamped archive
                cfg.whitelist.append("*.zip")
        uploader.apply_config(cfg)
        return uploader

    def _signature(self, section: dict) -> tuple:
        """The effective section that decides whether to rebuild."""
        return (section.get("site_url"), section.get("token"),
                section.get("local_folder"), section.get("upload_mode"),
                section.get("pack_period"),
                bool(self._session and self._session.cookies))

    def _transport(self):
        """Fake (virtual) / signed-in REST (real) / legacy token."""
        if self.virtual:
            return FakeSharePoint()
        rest = self._rest_transport()
        if rest is not None:
            return rest
        section = self.current_section()
        return HttpSharePoint(section["site_url"], token=section["token"],
                              timeout=8.0)

    def _rest_transport(self) -> SharePointRestTransport | None:
        """The REST transport for the signed-in session (None when the
        operator has not signed in - legacy token mode stays)."""
        if self.virtual or not (self._session and self._session.cookies):
            return None
        link = self.site_edit.text().strip() or self._session.link
        site, folder = self._session.site, self._session.folder_path
        if link:
            try:
                parsed = parse_sharepoint_link(link)
                site = site or parsed.site
                folder = parsed.folder_path or folder
            except ValueError:
                pass
        if not site:
            return None
        return SharePointRestTransport(site, self._session.jar(),
                                       folder_path=folder, timeout=8.0)

    # ------------------------------------------- browser-session path
    def _open_in_system_browser(self):
        """Open the configured site link in the system default browser
        and immediately open the session-import dialog: sign in in the
        browser, then paste the FedAuth / rtFa cookies.  This is the
        working browser-session path on managed Edge hosts (an
        automatic CDP handover is blocked by Edge 156 protections)."""
        from PySide6.QtCore import QUrl
        from PySide6.QtGui import QDesktopServices
        link = self.site_edit.text().strip() or (
            self._session.link if self._session else "")
        site = ""
        if link:
            try:
                site = parse_sharepoint_link(link).site
            except ValueError:
                site = ""
        if not link:
            self._warn("Enter the SharePoint site link first - the "
                       "browser needs an address to open.")
            return
        if not QDesktopServices.openUrl(QUrl(link)):
            self._warn("Could not open the system browser - open this "
                       f"link manually:\n\n{link}")
        else:
            self._log(f"sharepoint: opened site link in system browser: "
                      f"{link}")
        if site:
            self._import_browser_session()

    def _import_browser_session(self):
        """Skip the embedded login: import the operator's OWN-browser
        session (FedAuth / rtFa cookies), persist it, then run Test
        Connection once (adopt_sign_in does the resolution + save)."""
        if self.virtual:
            return
        link = self.site_edit.text().strip()
        site, folder = "", ""
        if link:
            try:
                parsed = parse_sharepoint_link(link)
                site, folder = parsed.site, parsed.folder_path
            except ValueError:
                site = ""
        if not site and self._session and self._session.site:
            site = self._session.site
            folder = self._session.folder_path or folder
            link = link or self._session.link
        if not site:
            self._warn("Enter the SharePoint site link first - the "
                       "import needs the site domain to match the "
                       "browser cookies.")
            return
        dlg = ImportBrowserSessionDialog(self, site_url=site)
        if dlg.exec() != QDialog.DialogCode.Accepted:
            self._log("sharepoint: browser-session import cancelled")
            return
        cookies, errors = parse_browser_cookies(dlg.pasted_text(), site)
        if not cookies:
            QMessageBox.warning(
                self, "Import Browser Session",
                "No usable SharePoint session was imported.\n\n"
                + "\n".join(errors)
                + "\n\nTip: sign in in your own browser first. If the "
                  "browser ITSELF reports 'An error occurred' "
                  "(MSIS3173 / AD account validation failed), the "
                  "account, password or company policy needs IT "
                  "support - no GUI import can help.")
            return
        if errors:
            QMessageBox.warning(
                self, "Import Browser Session",
                "Session imported, but check:\n\n" + "\n".join(errors))
        # M254d: keep the two values for the station section (ISSUE-10)
        for name in COOKIE_NAMES:
            value = next((str(cookie.get("value") or "")
                          for cookie in cookies
                          if str(cookie.get("name") or "").lower()
                          == name.lower()), "")
            self._section_cookies[name.lower()] = value
        session = self.adopt_sign_in(
            SharePointSite(site=site, folder_path=folder, raw=link),
            cookies)
        if session is not None:
            self._log(f"sharepoint: imported browser session for "
                      f"{site} ({session.user or 'signed-in user'})")
            self._log("sharepoint session import: OK "
                      "(FedAuth + rtFa saved)")
        return session

    # --------------------------------------------------------- sign-in
    def connect_and_sign_in(self):
        """Open the embedded login window and capture the tenant
        session (FedAuth / rtFa cookies).  No password is stored."""
        if self.virtual:
            return None
        link = self.site_edit.text().strip()
        if not link:
            self._warn("Enter the SharePoint site link first.")
            return None
        try:
            parsed = parse_sharepoint_link(link)
        except ValueError as exc:
            self._warn(f"Invalid SharePoint link: {exc}")
            return None
        dlg = SharePointSignInDialog(
            self, site_url=parsed.site,
            profile_dir=self._state_root / "webprofile")
        dlg.exec()
        if not (dlg.signed_in and dlg.session_cookies):
            self._log("sharepoint sign-in: cancelled / not completed")
            return None
        return self.adopt_sign_in(parsed, dlg.session_cookies)

    def adopt_sign_in(self, parsed, cookies: list[dict]):
        """Persist the captured session, resolve the user name over REST
        and run Test Connection once."""
        site = parsed.site
        user = ""
        try:
            user = SharePointRestTransport(
                site, SharePointSession(site=site,
                                        cookies=list(cookies)).jar(),
                folder_path=parsed.folder_path,
                timeout=8.0).current_user().strip()
        except (TransportError, ConnectionError):
            user = ""
        session = SharePointSession(
            site=site, folder_path=parsed.folder_path,
            user=user or "signed-in user",
            link=self.site_edit.text().strip(),
            signed_in_at=datetime.now().isoformat(timespec="seconds"),
            cookies=list(cookies))
        session.save(self._state_root / SESSION_NAME)
        self._session = session
        self.signin_status.setProperty("tone", "ok")
        self.signin_status.setText(
            f"Signed in as {session.user} — SharePoint test-data upload "
            "ready")
        self._log(f"sharepoint sign-in: {session.user} ({site})")
        self.test_connection()
        return session

    def _log(self, message: str) -> None:
        stamp = self._uploader.now() if self._uploader else None
        line = (f"[{stamp:%Y-%m-%d %H:%M:%S}] {message}" if stamp
                else message)
        self.audit_view.appendPlainText(line)
        self.action_logged.emit(message)

    # --------------------------------------------------------- actions
    def test_connection(self) -> list[str]:
        """Connectivity + permission + writable probe (honest result).

        One probe at a time: the web call is synchronous on the UI
        thread, so queued button clicks would only pile up HTTP calls
        and freeze the window.  A second press while a probe runs is
        ignored.
        """
        if self._probe_busy:
            return []
        self._probe_busy = True
        self.btn_test.setEnabled(False)
        try:
            return self._test_connection()
        finally:
            self._probe_busy = False
            self.btn_test.setEnabled(True)

    def _test_connection(self) -> list[str]:
        """Connectivity + permission + writable probe (honest result).

        Real mode needs a signed-in session: without one the honest
        answer is "not signed in", never a silent legacy fallback."""
        self.conn_status.setText("testing…")
        if not self.virtual and not (self._session and self._session.cookies):
            # M86 plan A first: reuse the station browser's session, and
            # only fall back to the interactive sign-in (plan B) when that
            # produced nothing.
            self._apply_browser_session()
        if not self.virtual and not (self._session and self._session.cookies):
            problems = ["not signed in — click Connect & Sign in… first"]
        else:
            try:
                problems = self._build_uploader().precheck()
            except TransportError as exc:
                problems = [str(exc)]
        if problems:
            self.conn_status.setProperty("tone", "warn")
            self.conn_status.setText("FAIL: " + "; ".join(problems))
            self._log(f"sharepoint test connection: FAIL "
                      f"({'; '.join(problems)})")
        else:
            tag = " (virtual)" if self.virtual else ""
            self.conn_status.setProperty("tone", "ok")
            self.conn_status.setText(
                f"OK{tag}: reachable, folder writable")
            self._log(f"sharepoint test connection: OK{tag}")
        self._refresh_status()
        return problems

    def sync_now(self) -> list:
        folder = self.folder_edit.text().strip()
        if not folder:
            self._warn("Select a local folder first.")
            return []
        results = self._build_uploader().sync_folder(folder)
        up = sum(1 for r in results if r.status == "UPLOADED")
        bad = [r for r in results if r.status in ("FAILED",)]
        line = (f"sharepoint sync: {len(results)} files, "
                f"{up} uploaded, {len(bad)} failed (kept in outbox)")
        if bad:
            # M10-FIX4 F2: never a bare counter - name the real reason
            line += (f" - upload failed: "
                     f"{bad[0].detail or 'unknown reason'}")
        self._log(line)
        return results

    def pack_now(self) -> tuple:
        """Pack + upload immediately (manual button, or a due auto tick).

        M13-FIX F1: the pack moment is persisted only on SUCCESS so the
        period survives a GUI restart; a failed pack keeps the previous
        marker (the engine's unconditional mark_packed is undone here)
        and arms the F3 backoff."""
        folder = self.folder_edit.text().strip()
        if not folder:
            self._warn("Select a local folder first.")
            return None, None
        uploader = self._build_uploader()
        previous_ts = float(uploader.config.last_pack_ts or 0.0)
        result, zpath = uploader.pack_and_upload(folder)
        if result is None:
            self._log(f"sharepoint pack: {folder} is empty - "
                      "nothing to upload")
        else:
            line = (f"sharepoint pack: {zpath.name} -> "
                    f"{result.status}")
            if result.status == "FAILED":
                # M10-FIX4 F2: surface WHY it failed (missing site
                # link / not configured / transport error), never a
                # bare "-> FAILED"
                line += (f" - upload failed: "
                         f"{result.detail or 'unknown reason'}")
            self._log(line)
        if result is None or result.status in ("UPLOADED", "DEDUPED"):
            # an empty folder has nothing to upload - still advance the
            # period so the tick does not re-pack it every 30 s
            self._persist_pack_state(
                float(uploader.config.last_pack_ts or 0.0))
        else:
            uploader.config.last_pack_ts = previous_ts
            self._auto_pack_backoff_until = (time.time()
                                             + self.AUTO_PACK_BACKOFF_S)
        return result, zpath

    def _persist_pack_state(self, ts: float) -> None:
        """Write ``sharepoint.last_pack_ts`` to the station config
        (round-trips through UploadConfig.from_config / to_config)."""
        self._last_pack_ts = float(ts or 0.0)
        if not self._last_pack_ts:
            return
        section = self.current_section()
        save_upload_config(section, path=self._config_path)

    def _save_to_station_config(self) -> None:
        """ISSUE-10: one click writes the whole section to the station file.

        The site link is validated first (an invalid link is never
        written); the saved browser session travels with the section, so
        the next open on this station starts signed in.
        """
        link = self.site_edit.text().strip()
        if not link:
            self._warn("Enter the SharePoint site link first.")
            return
        try:
            parse_sharepoint_link(link)
        except ValueError as exc:
            self._warn(f"Invalid SharePoint link: {exc}")
            return
        section = self.current_section()
        try:
            path = save_upload_config(section, path=self._config_path)
        except (OSError, ValueError) as exc:
            self._warn(f"SharePoint config NOT saved: {exc}")
            return
        self._remember_site_url(link)
        self._persist_local_folder()
        self._log("sharepoint config saved to station config")
        if str(path) not in self.config_label.text():
            self.config_label.setText(f"Config: {path}")
        self.config_saved.emit(section)

    def save_config(self) -> Path:
        """Save the connection to the station config + the folder to the
        project YAML (M254c)."""
        section = self.current_section()
        try:
            path = save_upload_config(section, path=self._config_path)
        except (OSError, ValueError) as exc:
            self._warn(f"SharePoint config NOT saved: {exc}")
            return self._config_target()
        self._remember_site_url(
            str(section.get("site_url") or "").strip())
        self._persist_local_folder()
        self._log(f"sharepoint config saved: {path}")
        self.config_saved.emit(section)
        self._refresh_status()
        return path

    # ------------------------------------------------------ M86 two levels
    def _show_status(self):
        """Back to level A (status + one action)."""
        self._refresh_status()
        self._stack.setCurrentIndex(0)

    def _show_advanced(self):
        """Advanced… opens the settings form (level B)."""
        self._refresh_status()
        self._stack.setCurrentIndex(1)

    def _refresh_status(self):
        self.status_label.setText(self._status_text())
        if hasattr(self, "dest_label"):
            self.dest_label.setText(
                f"Uploads to: {self._destination_text()}")

    def _status_text(self) -> str:
        """The one status line of level A (from state.json + the config)."""
        state = sharepoint_store.load_state()
        pending = [name for name in (state.get("pending") or []) if name]
        if pending:
            return f"Pending: {len(pending)} file(s)"
        if state.get("last_result"):
            stamp = state.get("last_attempt_ts") or ""
            return f"Last upload: {state['last_result']} {stamp}".strip()
        configured = bool(
            (self.current_section().get("site_url") or "").strip()
            or self.virtual or (self._session and self._session.cookies))
        return "Ready - no upload yet" if configured else "Not configured"

    def _destination_text(self) -> str:
        """``<link>/<PROJECT>/<identity>`` shown read-only on level B."""
        link = self.site_edit.text().strip() or VIRTUAL_SITE
        return (f"{link.rstrip('/')}/{report_paths.project_key()}/"
                f"{sharepoint_store.identity_folder()}")

    def upload_pending_now(self) -> list:
        """Upload the files ``state.json`` still lists as pending."""
        pending = [Path(name) for name in
                   (sharepoint_store.load_state().get("pending") or [])]
        files = [path for path in pending if path.is_file()]
        if not files:
            self._log("sharepoint: nothing pending")
            self._refresh_status()
            return []
        results = self._build_uploader().upload_pending(source=files)
        bad = [result for result in results
               if result.status in ("FAILED", "BLOCKED")]
        self._log(f"sharepoint pending upload: {len(results)} file(s), "
                  f"{len(bad)} failed")
        self._refresh_status()
        return results

    def _apply_browser_session(self) -> bool:
        """Plan A: reuse the station browser's own FedAuth / rtFa session."""
        if self.virtual:
            return False
        link = self.site_edit.text().strip() or (
            self._session.link if self._session else "")
        site, folder = "", ""
        if link:
            try:
                parsed = parse_sharepoint_link(link)
                site, folder = parsed.site, parsed.folder_path
            except ValueError:
                site = ""
        if not site:
            return False
        try:
            cookies = read_session_cookies(host_of(site))
        except Exception:                # noqa: BLE001 - plan A is best effort
            cookies = None
        if not cookies:
            return False
        return self.adopt_sign_in(
            SharePointSite(site=site, folder_path=folder, raw=link),
            cookies) is not None

    # ------------------------------------------------------ auto drive
    def _auto_tick(self):
        """The 30 s driver: sync sweep or due-pack while open."""
        if not self.folder_edit.text().strip():
            return
        if self.rb_sync.isChecked():
            self.sync_now()
            return
        if not self._auto_pack_allowed():
            return
        if not self._build_uploader().pack_due():
            return
        self.pack_now()

    def _auto_pack_allowed(self) -> bool:
        """M13-FIX F3: never auto-pack without a real sign-in, and never
        auto-retry sooner than the failure backoff allows (D2 storm)."""
        if not self.virtual and not (self._session and self._session.cookies):
            return False
        return time.time() >= self._auto_pack_backoff_until

    def _warn(self, message: str):
        from PySide6.QtWidgets import QMessageBox
        QMessageBox.information(self, "SharePoint Upload", message)
        self._log(f"sharepoint upload: {message.lower()}")

    # ------------------------------------------------------ test hooks
    def showEvent(self, event):
        super().showEvent(event)
        if not self.audit_view.toPlainText():
            self.audit_view.setPlainText(
                f"uploader ready (mode="
                f"{'packaged' if self.rb_packaged.isChecked() else 'sync'}"
                f", virtual={self.virtual})")


def _save_to(section: dict, path: Path) -> Path:
    """Write the ``sharepoint`` section to a plain station-shaped YAML.

    Kept for embedders / tests that inject ``config_path=``; production
    goes through :func:`sharepoint_store.save_config` (station file,
    other sections preserved).
    """
    return sharepoint_store.save_config(section, path=path)
