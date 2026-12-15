# Reports & Logs

- **Event Log** (bottom panel): every step start / verdict / operator
  answer, each line stamped with Station ID + User; PASS/FAIL/Error
  colored.
- **Report > Generate Report...**: certificate-style DUT report
  (Style A: double-ring frame, big PASS / FAIL seal, "Authorized by
  MTK" sign-off row) + batch summary (counts, yield %, failed-item
  ranking); the full console transcript is attached as an appendix.
  CSV export (MES-importable) and the fixed-name PDF
  (`DUT_[PASS/FAIL]_[Serial#]_[Core ID]_[Project Part#]_[Batch#]_
  [Date]_[Time].pdf`) land under `reports/<PROJECT>/runs/<run-id>/`; Supervisor
  exports, Operator sees a read-only preview of the current session.
- Automatic trigger: every counted product appends to the session
  batch; `audit_log` / `archive` keep the publish history.

## ReportPage (route `reports`)

The **ReportPage** is a read-only dashboard: it recomputes every chart
from the metrics engine on demand and never mutates engine state.

![ReportPage with the charts fed by recorded steps](images/11_reports_page.png)

The `Help` button in the filter bar opens this chapter.

- Data source: the `MetricsEngine` record list — zero metric logic is
  duplicated in the page.
- Filter bar:
  - `批次:` — one batch or `全部` (rebuilt automatically from records).
  - `当班:` — `全部` / `day` / `night`.
- Action buttons: `刷新`, `重置`, `数据明细`, `自动刷新: 开/关`.
- Charts:
  - 良率趋势 — real product yield bucketed into 6 equal time slices
    (invalid records excluded from the real-yield line).
  - CpK 制程能力趋势 — per-batch CpK of one configurable parameter
    (empty until `cpk_case` + limits are set).
  - CycleTime 工时对比 — per-case mean, top 8, bottleneck highlighted.
  - 不良项 TOP — top defect ranking.
  - 失败分类占比 — real FAILs vs each invalid kind.
- 批次对比表 — one row per batch: 良率 / 平均工时s / 测试数.
- 数据明细 — first 200 in-scope records as text lines:
  `ts batch station name status measured=… dur=…s`; a modal dialog
  shows the same text when the page runs interactive.
- 自动刷新 — a 5 s timer re-runs `refresh()`; the toggle text switches
  between `自动刷新: 开` and `自动刷新: 关`.
- Signal `report_refreshed(count)` fires after every refresh — tests
  and status widgets may subscribe; the engine never polls this page.

**Note:** the batch combo keeps your current selection when new batches
appear; `重置` returns both filters to `全部`.

### Step-by-step: read the dashboard

1. Open the `reports` route.
2. Pick a batch (or keep `全部`) and a shift.
3. Press `刷新` — the detail line shows
   `refresh: N record(s) in scope`.
4. Press `数据明细` to inspect individual records.
5. Enable `自动刷新: 开` during a running session.

## Session batch & export (Supervisor)

- Every counted product appends to the **session batch**; the batch
  summary carries counts, yield % and the failed-item ranking.
- **Report > Generate Report...** produces:
  - the certificate-style DUT report (all judged items + the
    PASS / FAIL seal bound to the data by a sha256 trace hash),
  - the batch summary,
  - CSV export (MES-importable) + the fixed-name DUT PDF
    (`dut_pdf.py` renders the same markup to A4 via QPrinter).
- **Supervisor** exports; **Operator** gets a read-only preview of the
  current session only.
- The P2-9 exporter renders the commercial deliverable:
  - `build_html_report(...)` — header (part/batch/station/version/
    revision/timestamp/trace hash), KPI summary, anomaly statistics,
    trend thumbnails, batch comparison, full test detail, footer.
  - `export_pdf(html, path)` — the same HTML printed to A4 PDF.
  - `doc_hash(payload)` — SHA-256 provenance digest embedded in header
    and footer (stable for identical source data).
- `audit_log` / `archive` keep the publish history of every export.

**Warning:** the exporter is strictly read-only — it never mutates
engine state; do not try to "fix" data by editing exported CSVs.

### Step-by-step: export a batch report

1. Finish (or pause) the running session so counts are stable.
2. Open `Report > Generate Report...` (Supervisor login required).
3. Review the DUT detail + batch summary preview.
4. Export CSV — the file lands in the run's folder under `<PROJECT>/runs/`
   (below).
5. Optional: export PDF for archiving; verify the trace hash matches
   the one shown in the report header.

### certificate content: test time and verdict inks

- **TEST TIME** sits in `2 · Test Summary`, next to ITEMS / PASS / FAIL.
  It is the whole-unit cycle: from the operator pressing **Run** (barcode
  already scanned) to the Overall Result appearing - the moment the next
  DUT may be loaded. Under a minute it prints `42.3 s`, longer
  `4 m 12 s`, past an hour `1 h 04 m 09 s`. A run that never started
  prints `—`: the value is read from the engine's cycle timer and is
  never estimated from file timestamps.
- **Only `ERROR` and `FAIL` / `TIMEOUT` may be red.** `ERROR` is deep
  red, `FAIL` red, `PASS` green (these three are bold). `WARN` is amber,
  `INFO` uses the same console blue as the FAT transcript, `TBD` /
  `Pending` amber, `Done` dark grey, `Ignore` light grey - none of the
  five is bold, because none of them is a verdict.
- **Virtual mode has exactly three verdicts**: `Virtual PASS`,
  `Virtual FAIL`, `Ignore`. A virtual reading without limits is a PASS, a
  completed operation row (Init Instruments, Power On DUT, ...) is a PASS,
  and a rails capture - recorded but never judged - is `Ignore`. There is
  no `Virtual TBD` and no `Virtual Done`. Real mode keeps the richer
  `Done` / `Recorded` / `TBD` wording, because a real reading without
  limits must stay visibly unjudged.

### reports/ directory layout

Every project writes into its own tree under the reports root, and the
tree survives a package upgrade. With nothing saved the root is the
station's `projects/` workspace (`<exe>/../projects` in a package,
`<repo>/projects` from source); the dialog stores the choice in
`config/report_paths.json`, and `MTKGUI_REPORT_HOME` overrides both
while nothing is saved.

```text
<reports root>/
  <PROJECT>/
    runs/
      <run-id>/                        # serial_core_part_hw_batch_YYYYMMDD-HHMMSS
        dut.json                       # run identity + verdict (atomic)
        console.log                    # full run transcript (UTF-8)
        power_rails_<...>.csv          # DAQ capture, when enabled
        DUT_PASS_<...>.pdf             # certificate, auto after the run
        DUT_PASS_<...>_console_log.txt # PDF-side ASCII console dump
        DUT_detail_<...>.csv           # MES rows
```

- `<PROJECT>` is `MTKGUI_PROJECT` when the station launcher sets it,
  else the loaded project folder name, else `No_Project`.
- Each run owns exactly one `<run-id>` folder. Its name carries the
  serial, core ID, part number, HW revision, batch and start time
  (see `04_test_workflow.md`), so a second run of the same unit gets a
  `_01` / `_02` suffix instead of overwriting the first.
- `dut.json` records the run identity and the `PASS` / `FAIL` /
  `ERROR` verdict; `console.log` is the full UTF-8 transcript of the
  run.
- There is no `DUT Report` folder any more: every artefact of a run
  lands in its `runs/<run-id>` folder. A saved `DUT Report` setting is
  read as `runs`.
- The Event Log is not part of the report tree: it lives under
  `<station root>/logs/event/event_<PROJECT>_<ts>.log` so a package
  upgrade never touches it.
- The PDF appendix is compacted before it is paginated, with rules that
  only look at the transcript itself: ANSI colours and DEC line drawing
  are replayed the way a terminal would (`\r` rewrites the line, `\b`
  erases the previous character), trailing blanks are trimmed, a run of
  blank lines becomes one, a run of identical lines becomes one line
  plus `(xN)`, and a block that repeats an earlier block becomes one
  `[+N lines repeated: "..."]` marker. The ASCII dump is unaffected and
  keeps every line.
- A transcript that still exceeds the 10-page cap (1000 wrapped lines)
  is printed as a verdict-context excerpt - every `PASS` / `FAIL` /
  `ERROR` / `TIMEOUT` line with its surrounding lines, `PASS` in green
  and the rest in red - plus the pointer to the ASCII dump file
  (`<pdf name>_console_log.txt`), which always holds the full
  transcript.
- The appendix always starts on a fresh page and is laid out as one
  black table per page, so no table row straddles a page boundary.
- Older folders are never rewritten; re-running the same DUT appends a
  new timestamped run folder.

### statistics history

The run history is stored per project and per month under the station
work folder:

```text
work/statistics/<PROJECT>/
  YYYY-MM.jsonl        # one JSON object per finished unit, appended only
```

`Report > Statistics` reads every shard of the project in month order.
A failed write is a warning in the Event Log and never stops a run.

## SharePoint Upload (Report menu)

> **Supervisor only** (2026-11): the menu item is enabled for the
> Supervisor role and disabled for Operator.  A station is configured
> once by the supervisor; the operator's run flow is unchanged.

`Report > SharePoint Upload...` moves the local report folder to the
project SharePoint folder - either as a real-time mirror (new / changed
files only) or as a timestamped zip once per period (day / week /
bi-weekly / month / quarter / half-year / year).  Virtual mode uses the
built-in `FakeSharePoint` transport and never contacts the site.

### One-time setup per station

1. Log in as **Supervisor** and open `Report > SharePoint Upload...`.
2. Paste the folder share link into **Site link** (a link to a project
   sub-folder is accepted - it becomes the upload root).
3. Click **Connect & Sign in...** to open the embedded WebEngine
   sign-in window (screenshot in chapter 19).

4. Sign in with the station account (MFA included).  MTK GUI stores no
   password - only the resulting `FedAuth` / `rtFa` session cookies,
   under `sharepoint_state/webprofile` and `session.json`.

5. The dialog reports
   `Signed in as <name> - SharePoint test-data upload ready` after a
   successful **Test Connection**.

### Re-sign in when the session expires

The tenant / MCAS proxy expires the session after a while.  The upload
dialog reports this honestly: **401/403 means the session expired -
click Connect & Sign in... and sign in again.**  Until a valid session
is present the dialog shows `not signed in...` and never uploads with a
stale session.

### Upload and offline behaviour

- Pick the local folder and the mode, then press **Sync Now** /
  **Pack & Upload Now** (or let the 30 s driver work while the dialog is
  open).
- Good network → files upload one by one as each DUT report is written.
- Bad network or expired session → files stay in the local outbox and
  are retried on the next sweep; nothing is lost.  When the network or
  the session is restored, the pending files are uploaded in one batch.

### Known limitation: tenants behind an MCAS proxy

Some NXP tenants front the SharePoint REST API with an MCAS proxy.  The
proxy answers `contextinfo` with an HTML `Continue` page that requires a
browser JavaScript handshake, which the programmatic transport cannot
run - so real uploads can be blocked on those hosts even after a valid
sign-in.  This is a tenant-side restriction, not a session problem; the
sign-in and re-login steps above stay the same.

## Event Log (LogPanelWidget)

The bottom **log panel** is a pure sink — it emits nothing back to the
engine, so there is zero coupling with the core links.

- Line format (fixed):

```text
[HH:MM:SS.mmm] [LEVEL] message
```

- Timestamp resolution: milliseconds (`%H:%M:%S.%f` trimmed to ms).
- Levels: `DEBUG`, `INFO`, `WARN`, `ERROR` — unknown levels are
  recorded as `INFO`.
- Colors: DEBUG dim, INFO normal, WARN warning color, ERROR red —
  verdicts PASS/FAIL/Error are visually separated at a glance.
- Every step start / verdict / operator answer is appended live; each
  line carries the Station ID + User context from the session.
- In-memory buffer: up to 5000 entries; the view keeps scrolling and
  trims the oldest rendered lines.
- Filters:
  - level combo — `ALL` or one exact level;
  - keyword box — case-insensitive substring match on the message.
- `Clear` empties the view only; the entry buffer keeps collecting
  (change the filter and older lines reappear).

### Step-by-step: find a failure in the log

1. Set the level combo to `ERROR` (or `WARN` to catch flaky steps).
2. Type the case name or DUT id into the keyword box.
3. Read the matching lines; timestamps link the log line to the CSV
   row exported under `reports/<PROJECT>/runs/<run-id>/`.
4. Reset the keyword box to empty when done — the view re-renders the
   whole buffer under the current level filter.

### Symptom → Cause → Fix: log & report issues

- **Symptom:** the log shows nothing during a run.
  - **Cause:** level filter set to a level nobody logs (e.g. `ERROR`
    during an all-PASS run).
  - **Fix:** set the level combo back to `ALL`, clear the keyword box.
- **Symptom:** old log lines disappeared.
  - **Cause:** the 5000-entry view limit — the oldest lines were
    trimmed, or `Clear` was pressed (view only).
  - **Fix:** switch filters to re-render the buffer; export the batch
    CSV from `reports/<PROJECT>/runs/<run-id>/` for a durable copy.
- **Symptom:** report KPIs look wrong (yield too high).
  - **Cause:** invalid records are excluded from the *real* yield by
    design; check the 失败分类占比 pie for invalid kinds.
  - **Fix:** read the 异常统计 section of the HTML/PDF report; verify
    the invalid classification of the affected DUTs.
- **Symptom:** CSV missing in `reports/<PROJECT>/runs/<run-id>/`.
  - **Cause:** export requires Supervisor; Operator preview is
    read-only and writes nothing.
  - **Fix:** log in as Supervisor and repeat `Generate Report...`;
    the publish history appears in `audit_log`.
- **Symptom:** CpK chart is empty.
  - **Cause:** `cpk_case` unset or `cpk_usl` not greater than
    `cpk_lsl`.
  - **Fix:** configure the CpK parameter (case + LSL/USL) and press
    `刷新`.
- **Symptom:** auto-refresh does not stop.
  - **Cause:** the toggle stays checked; the 5 s timer keeps firing.
  - **Fix:** press `自动刷新: 开` once to switch it to `关`.

## Related pages

- `12_audit_security.md` — who may export, and where the audit trail
  of every export lives.
- `13_case_editor_config.md` — configuration parameters that feed the
  KPI computations (limits, shifts, station id).
- `14_faq.md` — quick fixes for CSV log and Run blocked problems.
