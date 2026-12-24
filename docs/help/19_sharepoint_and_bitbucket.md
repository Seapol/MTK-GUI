# Publishing Results: SharePoint Upload and the Bitbucket Mirror

> **Where this chapter sits:** the only two outward channels of a station. Read
> it once during setup and then only when a sign-in or a mirror job fails.
> **Read next:** [Reports & Logs](11_reports_logs.md) for what the upload
> carries, [Windows Deployment](18_windows_deployment.md) for the package it
> ships with.

Two outward channels, two different jobs:

| Channel | Direction | Carries |
|---|---|---|
| SharePoint upload | GUI → site folder | per-Core-ID Delta ZIPs of DUT reports under `<Remote folder name>/<Core ID>/` |
| Bitbucket mirror | GitHub → Bitbucket | `develop` and release tags, read-only for readers |

Neither channel is a development tool. Results go up, code goes out, and
nothing is edited on the far side.

## Part 1 - SharePoint upload

### What moves

`Report → SharePoint Upload…` opens the **SharePoint Center** window. It
uploads the local DUT report folders registered on page 2, per Core ID, as
incremental Delta ZIPs:

- the default report folder is `<work>\DUT_Reports\<Core ID>` (the project YAML
  stores the same path as `dut_report_folder`);
- every enabled project card gets its own archive, its own remote directory
  and its own delta ledger - **different Core IDs are never mixed in one ZIP**;
- the remote side is `<Remote folder name>/<Core ID>/`, so the same Core ID
  tested on two different stations is kept in two different station folders
  and can always be traced back to the station that uploaded it;
- a Delta ZIP carries only files that are new or changed since that Core ID's
  last successful push. A run with nothing new uploads no ZIP and reports the
  project as up to date.

**Station scope is the rule.** All SharePoint settings live in the station
file `Station_Equipment_config.yaml` under `sharepoint:` - the site link,
saved `FedAuth` / `rtFa` pairs, `remote_folder_name`, project cards, push
scheme and Session Check. Move that one file to another station and that
station loads the same SharePoint setup immediately. Per-project details stay
in the project YAML; there are no project-specific SharePoint paths or
schedules. The whole design keeps untracked, per-machine parameters to a
minimum: **project YAML = product/project parameters, station config =
machine parameters**.

Virtual mode never contacts the site: it uses the built-in `FakeSharePoint`
transport, so a Virtual run cannot prove the real SharePoint chain. Use a real
run, or at least one real report folder, when you validate a station.

### The three pages

The window has a header, a page stack and one consistent footer:

| Page | Title | Footer buttons |
|---|---|---|
| Dashboard | `SharePoint Upload` | `Config`, `Exit` |
| Page 1 of 2 | `SharePoint Configuration` - `1 SharePoint` | `Next`, `Close` |
| Page 2 of 2 | `SharePoint Configuration` - `2 Local Folder & Push` | `Back`, `Save to station config`, `Close` |

The header pill on the dashboard shows the Session Check state and last check
time (`● SESSION GREEN · LAST CHECK 14:05:11`); on the two configuration pages
it reads `PAGE 1 OF 2 · STATION CONFIG` / `PAGE 2 OF 2 · STATION CONFIG`.
`Report → SharePoint Upload…` is Supervisor only; an Operator sees it
disabled.

### Dashboard - what was uploaded, and when

The dashboard opens first. `Config` enters the two configuration pages;
`Exit` closes the window.

![SharePoint Upload dashboard](images/20_sharepoint_dashboard.png)

- **Report period** at the top controls **every figure and table on the page**:
  `Last 24 hours`, `Last 7 days` (default), `Last 15 days`, `Last 30 days`,
  `Last 3 months`, `Last 6 months`, `Last 1 year`. The exact date range is
  printed beside the dropdown. Selecting `Last 7 days` shows only records from
  the last seven days - KPIs, charts, project rows and incident rows alike.
  The page auto-refreshes every 30 s; all times are local.
- **KPI cards**: `Reports uploaded` (attempted / failed below), `Projects
  uploaded` (Core IDs with at least one upload), `Data uploaded` (files and
  average per report), `Upload success rate`, `Avg upload speed`, and
  `Network incidents` (session drops / network failures).
- **Upload volume & speed** - daily bars of uploaded reports and failed
  reports with the average speed line (MB/s) on the right axis.
- **Speed distribution** - share of uploaded files in five speed buckets.
- **Pack & upload efficiency** - average per completed run: pack time, upload
  time, upload speed, percentage saved by the Delta ZIP, plus the latest
  `Sync Now` summary.
- **Top projects by uploaded reports** - one row per Core ID with reports,
  data, success rate and average speed. The table has its own vertical scroll
  bar when more projects exist than fit.
- **Recent incidents & failures** - date, time, Core ID, event, duration and
  outcome. The date column is the calendar day (`Dec 24`) and the time column
  is the clock time (`20:17`), so every incident is traceable to the exact day
  and minute it happened. This table also scrolls vertically on its own when
  the list grows. Its header counts events, upload failures, network failures
  and session drops in the selected period.

The footer states the data source: `Local statistics only · work\upload_stats\history.jsonl · no report contents or credentials stored`.

### One-time setup per station - Page 1: Connection

1. Log in as **Supervisor**, open `Report → SharePoint Upload…`, then press
   `Config` on the dashboard. Page 1 opens on the `1 SharePoint` tab.
2. **Address** - paste the SharePoint folder link into the editable dropdown
   (or pick a saved link). Right-click a saved link → `Remove…` deletes that
   saved profile. `Open in System Browser…` launches the link in your default
   browser for copying cookies. The link only names the folder; the GUI finds
   the web that owns it on its own and addresses REST calls to that web
   (`/teams/<site>` or a sub-site), never to the tenant root.

   **Remote folder name** sits directly under the address, is about one input
   box wide, and defaults to the **computer name**. It is the station's
   isolation folder on SharePoint: the line below the field previews
   `Each report goes to <station>/<Core ID>/`. Edit it when you want a
   friendlier station label; it is stored as `sharepoint.remote_folder_name`.
   Invalid folder names (empty, `.`, `..`, or containing `<>:"/\|?*`) are
   flagged immediately and cannot be saved.

3. **Hash Import** - the two SharePoint session cookies are too long for one
   line, so each single-line box is only a compact preview:
   - `FedAuth` (LONG VALUE) expects **1,603 characters**;
   - `rtFa` (SHORT VALUE) expects **632 characters**.

   Type or paste directly, or press `Edit…` on the right of a row to open the
   full-value editor. The editor accepts a complete cookie value, ignores line
   breaks and spaces, accepts a full `FedAuth=…;` line, shows the running
   character count against the expected length, and enables `Apply` only when
   the value passes the format and length check. `Clear` empties the editor,
   `Cancel` discards, `Apply` puts the value back into the row.

   ![Full-value hash editor](images/20_sharepoint_hash_editor.png)

   Validation is live: each row shows a green check with `Format OK · Length
   matched`, or a warning with the exact problem, a count and the expected
   length. `Import` is enabled only when the address is valid and both hashes
   pass. `Save to station config` writes the whole `sharepoint:` section. If a
   saved pair already exists for the same address and the hashes differ, a
   confirmation asks before replacing it.

4. **Login / Test** - `Connect & Sign in…` opens the embedded sign-in window;
   complete MFA there. If the tenant rejects the embedded login, use `Open in
   System Browser…` plus the cookie import above. The session card shows the
   signed-in account, or `Not signed in`. `Test Connection` probes
   reachability and write permission and reports the result below the row.
   Press `Next` to continue to page 2, or `Close`.

   No password is stored. Saved address + hash pairs and the remote folder are
   kept in the station config; the active session cookies live under
   `work\sharepoint_state\` (`webprofile\` and `session.json`), outside
   `_internal\`, so a package upgrade keeps the session.

![SharePoint Configuration - page 1 Connection](images/20_sharepoint_connection.png)

### One-time setup per station - Page 2: Local Folder & Push

1. **Local DUT Report Folders** - the cards show the enabled report folders,
   one card per Core ID (checkbox, Core ID, project name, local path,
   `Config…`). Tick a card to upload it; an unchecked card stays configured
   but is skipped. Toolbar: `Select all`, `Clear`, `Add…`, `Remove`.
   - `Add…` opens `Add DUT report folders`, a multi-select browser rooted at
     `work\DUT_Reports`. The leading digits of a folder name become the Core
     ID; the rest becomes the project name (`96624_FRDM-IMX93` → Core ID
     `96624`, project `FRDM-IMX93`). Nothing is created or copied. `Change
     root…` picks another root if needed.
   - `Config…` opens `Project card configuration`: the local DUT report folder
     (with `Browse…`) and `Enabled for Sync Now / Pack & Upload Now`;
     `Save card` confirms.
   - `Remove` lists the checked cards and deletes them from the station
     config after confirmation; files on disk are untouched.
   - The grid shows six cards per row and scrolls inside its own frame when
     there are more projects; adding projects never stretches the window.
2. **Push Scheme** - choose one of three incremental schemes:
   - `Real-time sync` - upload new / changed files per enabled folder as runs
     finish (each folder separately);
   - `Daily push` - one Delta ZIP per Core ID per day at the selected time
     (default `17:00`);
   - `Weekly push` - one Delta ZIP per Core ID per week on the selected day
     and time (default `Friday 17:00`).

   The time control lists 48 half-hour presets (`00:00` … `23:30`) and also
   accepts a typed `HH:MM` such as `17:25`. The line under `Push Scheme`
   summarizes the active choice and enabled projects.

   `Sync Now` uploads new / changed files per enabled folder immediately.
   `Pack & Upload Now` builds one Delta ZIP per enabled Core ID, uploads each
   to `<Remote folder name>/<Core ID>/`, and updates that Core ID's ledger
   only after the upload succeeds. While an action runs, the affected ZIP
   cards appear in the `DELTA ZIP PACKAGES` strip with live progress; when
   nothing is running and there is no result, that strip is hidden so the
   page stays compact. The `LAST SYNC NOW` and `LAST PACK & UPLOAD` rows record
   the latest run (time, action, ZIPs, reports, pack/upload time, speed,
   retries) with a `SUCCESS` / `FAILED` pill.

   Delta ZIP names follow `Delta_<YYYYMMDD_HHMM>_<Core ID>_<N>rpt.zip`; every
   file inside is rooted at `<Core ID>/`, and `manifest.txt` records Core ID,
   project, ZIP name, report count, file count and generation time. Packed
   archives and per-Core ledgers live under
   `work\sharepoint_state\packs\<Core ID>\` and
   `work\sharepoint_state\projects\<Core ID>\delta_ledger.json`.

3. **Session Check** - drives the `Shopfloor:` lamp in the main window status
   bar and is saved in the station config; changes apply immediately.
   - `Enable background session check` turns the background probe on/off.
   - `First check` (default `15 min`) is the delay after launch.
   - `Random retry` (default `10 min` – `15 min`) is the randomized wait
     between probes after a failed check.
   - `Red after` (default `3 failures`) is the consecutive-failure count that
     turns the lamp red and stops automatic probing.

   State changes: grey = launch / no check yet; yellow = check failed and a
   random retry is scheduled; green = check succeeded; red = reached the
   failure threshold. A manual `Sync Now`, `Pack & Upload Now` or `Test
   Connection` counts as a check: success turns the lamp green, resets the
   failure counter and resumes the normal schedule; a manual success from red
   also resumes background probing. The probe runs on a dedicated background
   thread with a short timeout; overlapping probes are skipped.

4. Press `Save to station config` to write the project cards, push scheme and
   Session Check settings. `Back` returns to page 1, `Close` closes the
   window. Page 2 never edits the remote folder name - if it is invalid, the
   dialog asks you to fix it on page 1 first.

![SharePoint Configuration - page 2 Local Folder & Push](images/20_sharepoint_local_folder_push.png)

### Where each setting lives

| Setting | Stored in | Scope |
|---|---|---|
| Site link, saved FedAuth/rtFa pairs | `Station_Equipment_config.yaml` → `sharepoint.profiles` | station |
| Remote folder name | `Station_Equipment_config.yaml` → `sharepoint.remote_folder_name` (default = computer name) | station |
| Project cards (path, enabled, remote folder) | `Station_Equipment_config.yaml` → `sharepoint.projects` | station |
| Push scheme and times | `Station_Equipment_config.yaml` → `sharepoint.push_scheme` | station |
| Session Check policy | `Station_Equipment_config.yaml` → `sharepoint.session_check` | station |
| DUT report folder | project YAML → `dut_report_folder` | project |
| Active session cookies | `work\sharepoint_state\session.json` + `webprofile\` | station work folder |
| Upload statistics / incidents | `work\upload_stats\history.jsonl` | station work folder |
| Session Check live state | `work\sharepoint_state\session_check.json` | station work folder |
| Delta ledgers / packed ZIPs | `work\sharepoint_state\projects\` / `packs\` | station work folder |

Moving `Station_Equipment_config.yaml` to another machine carries every
station-scoped SharePoint setting with it; the dashboard history and session
cookies stay local to the original machine on purpose.

### Daily flow

1. Run the unit; the report lands in the registered local DUT report folder
   (default `work\DUT_Reports\<Core ID>`).
2. The enabled cards are picked up by the push scheme, or press `Sync Now` /
   `Pack & Upload Now` on page 2 when you want it immediately. `Pack & Upload
   Now` sends one Delta ZIP per Core ID to `<Remote folder name>/<Core ID>/`.
3. On a bad network or an expired session, failures and retries are recorded
   in the history and shown in the dashboard's `Recent incidents & failures`
   table; retries use the same short-timeout transport. Tune the Session
   Check policy on page 2 if you want the lamp to react earlier or later.

### Session expiry, honestly reported

The tenant or its MCAS proxy ends the session after a while. The probe answers
`not signed in / access denied (http 401)` (or `(http 403)`) and refuses to
upload with a stale cookie. Click `Connect & Sign in…` (or import a fresh
`FedAuth` / `rtFa` pair on page 1) and sign in again; there is no silent
retry-with-old-cookie path. A session drop also appears as an incident row on
the dashboard so you can correlate it with the upload attempt.

### Acceptance - all five must hold

| # | Check | Expected |
|---|---|---|
| 1 | `Report → SharePoint Upload…` opens the dashboard | header + `Config` / `Exit`; `Config` opens page 1 with all three modules visible |
| 2 | Sign-in completes | the Login / Test card names the account; `Test Connection` reports ready |
| 3 | A report lands under the station folder | file exists on the site under `<Remote folder name>/<Core ID>/`, matching the local report |
| 4 | A second pack is idempotent | `Pack & Upload Now` sends no new ZIP for that Core ID when nothing changed |
| 5 | Dashboard reflects the period | KPI, project table and incident rows (with date and time) stay inside the selected report period |

### A 403 that is not a session problem

`Test Connection` may answer `not signed in / access denied (http 403)` while
the sign-in line already names the account. Read the URL in the message: if
`_api` sits on `https://<tenant>/` while the folder is under
`/teams/<site>/...`, REST is being served by the tenant root for a folder in
another site collection, and SharePoint refuses it. The transport resolves the
owning web before the first call, so this is fixed on the current build; if you
still see it, the probe found no web and the message carries the base it used
(`[web ...]`). Report that line, the link and the account.

### A 405 on the write probe

`write failed: POST <url> -> HTTP 405 ...` names the request that SharePoint
refused, not the share link. The transport fetches the form digest with
`POST _api/contextinfo`, creates folders with
`POST .../Folders/add('<name>')` and falls back to `POST _api/web/folders` when
that verb is not allowed. If 405 still appears, copy the whole line - it carries
the exact URL to compare with the tenant.

### Known tenant limitation

Some tenants front the SharePoint REST API with an MCAS proxy that answers
`contextinfo` with an HTML `Continue` page requiring a browser JavaScript
handshake. The programmatic transport cannot run it, so uploads can stay blocked
even after a valid sign-in. This is a tenant restriction, not a session bug:
sign in, record the response, and escalate with the tenant owner.

## Part 2 - The Bitbucket mirror

### Why it exists, and what it is not

GitHub is the only development source. Bitbucket is a **read-only share** for
people who read code but do not work in it: factory and supplier engineers
receive packaged software, and anyone who needs to develop clones from GitHub.
Nobody pushes into the mirror; a mirror that accepts pushes is a second source
of truth and the two drift within a week.

### What travels

- the `develop` branch;
- annotated release tags (`v1.0.x.x`).

Nothing else. No feature branches, no history rewrite, no `--mirror`. A
history-carrying mirror publishes every file that was ever committed, including
material that was removed on purpose, and history cannot be unpublished.

### Commands

```bash
# one-time: add the read-only share as a second remote
git remote add bitbucket https://bitbucket.org/<workspace>/<repo>.git
git ls-remote bitbucket        # 403 here means credentials, not code

# publish the branch and the tags - never --mirror, never --all
git push bitbucket develop
git push bitbucket --tags
```

Set the Bitbucket repository's default branch to **develop**. Left on the
retired `main`, readers land on a tree that is months old.

### Verification

```bash
git rev-parse develop                     # local truth
git ls-remote bitbucket refs/heads/develop  # must be the same id
git clone https://bitbucket.org/<workspace>/<repo>.git /tmp/mirror-check
cd /tmp/mirror-check && git log --oneline -3 && git tag | tail -3
```

Three outcomes to record: same commit id, the release tags present, and a fresh
clone that opens and builds without a GitHub credential.

### Rules

- `git push --mirror` is never used on either side.
- Only `develop` plus release tags cross. Feature branches stay on GitHub.
- The mirror is read-only for its readers: no pushes, no pull requests that
  bypass GitHub.
- The owner's release runbook - mirror credentials and permission model - is
  deliberately **outside** this repository: a file here becomes every reader's
  file the moment the mirror exists. This chapter describes the contract, not
  the credentials.

## Part 3 - End-of-day record

Write three lines into the station log and stop:

```text
build: <version> OK | ICT example Virtual PASS (34 rows, 31 enabled) | FCT example 43 rows loaded
sharepoint: <n> Delta ZIPs uploaded, session <valid | re-signed>, failures <n>
mirror: develop=<sha> tags=<n> clone=<ok|fail>
```

A red line goes to the tool owner with the exact error text, not a summary.