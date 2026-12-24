# Reports & Logs

> **Where this chapter sits:** results after the run - the `Report` menu, the
> files a run leaves behind, the Statistics dashboard and the Event Log that
> recorded it.
> **Read next:** [Audit & Security](12_audit_security.md) for who may export,
> [SharePoint & Bitbucket](19_sharepoint_and_bitbucket.md) for publishing.

## The Report menu: what each item produces

| Menu item | Shortcut | Produces |
|---|---|---|
| `DUT Report` | `Ctrl+Shift+D` | opens `<reports root>/<PROJECT>/runs` - the folder the automatic PDF + MES CSV of every run land in |
| `Event Log Folder…` | `Ctrl+Shift+E` | opens `<station root>/logs/event/` in the file manager |
| `Statistics` | `Ctrl+Shift+T` | the quality dashboard over the session or the run history (below) |
| `SharePoint Upload…` | - | Supervisor only; see [19](19_sharepoint_and_bitbucket.md) |

The reports themselves are written automatically after every counted run - the
menu opens the output folders, it does not export on demand. Who may change the
folders is covered in [Audit & Security](12_audit_security.md).

## Where the files go

Every project writes into its own tree under the reports root, and the tree
survives a package upgrade. With nothing saved the root is the station's
`projects/` workspace (`<exe>/../projects` in a package, `<repo>/projects` from
source); `Settings > Report Folders…` stores the choice in
`config/report_paths.json`, and `MTKGUI_REPORT_HOME` supplies the root only
while nothing is saved.

```text
<reports root>/
  <PROJECT>/
    runs/
      <run-id>/                        # serial_core_part_hw_batch_YYYYMMDD-HHMMSS
        dut.json                       # run identity + verdict (atomic)
        console.log                    # full run transcript (UTF-8)
        power_rails_<...>.csv          # DAQ capture, when enabled
        DUT_<verdict>_<...>.pdf        # certificate, auto after the run
        DUT_<verdict>_<...>_console_log.txt  # PDF-side ASCII console dump
        DUT_detail_<...>.csv           # MES rows
```

- `<PROJECT>` is `MTKGUI_PROJECT` when the station launcher sets it, else the
  loaded project folder name, else `No_Project`.
- Each run owns exactly one `<run-id>` folder. Its name carries the serial,
  core ID, part number, HW revision, batch and start time (see
  [Test Work Flow](04_test_workflow.md)), so a second run of the same unit gets
  a `_01` / `_02` suffix instead of overwriting the first.
- `dut.json` records the run identity and verdict; `console.log` is the full
  UTF-8 transcript of the run.
- `Report > DUT Report` opens the `runs` root; a saved setting that still says
  `DUT Report` is read as `runs` (`report_paths.py`).
- The Event Log is not part of the report tree: it lives under
  `<station root>/logs/event/event_<PROJECT>_<ts>.log` so a package upgrade
  never touches it.
- The PDF appendix is compacted before it is paginated, with rules that only
  look at the transcript itself: ANSI colours and DEC line drawing are replayed
  the way a terminal would (`\r` rewrites the line, `\b` erases the previous
  character), trailing blanks are trimmed, a run of blank lines becomes one, a
  run of identical lines becomes one line plus `(xN)`, and a block that repeats
  an earlier block becomes one `[+N lines repeated: "..."]` marker. The ASCII
  dump is unaffected and keeps every line.
- A transcript that still exceeds the 10-page cap (900 wrapped lines) is
  printed as a verdict-context excerpt - every `PASS` / `FAIL` / `ERROR` /
  `TIMEOUT` line with its surrounding lines, `PASS` in green and the rest in
  red - plus the pointer to the ASCII dump file
  (`<pdf name>_console_log.txt`), which always holds the full transcript.
- The appendix always starts on a fresh page and is laid out as one black table
  per page, so no table row straddles a page boundary.
- Older folders are never rewritten; re-running the same DUT appends a new
  timestamped run folder.

### Certificate content: test time and verdict inks

- **TEST TIME** sits in `2 · Test Summary`, next to ITEMS / PASS / FAIL. It is
  the whole-unit cycle: from the operator pressing **Run** (barcode already
  scanned) to the Overall Result appearing - the moment the next DUT may be
  loaded. Under a minute it prints `42.3 s`, longer `4 m 12 s`, past an hour
  `1 h 04 m 09 s`. A run that never started prints `—`: the value is read from
  the engine's cycle timer and is never estimated from file timestamps.
- **Only `ERROR` and `FAIL` / `TIMEOUT` may be red.** `ERROR` is deep red,
  `FAIL` red, `PASS` green (these three are bold). `INFO` uses the same
  console blue as the FAT transcript, `TBD` / `Pending` amber, `Done` dark
  grey, `IGNORE` light grey - none of the five is bold, because none of them
  is a verdict. The Result column never shows `WARN`: advisory FAT `WARN` rows
  are reported as `IGNORE`.
- **Virtual mode uses three verdicts** for judged rows: `Virtual PASS`,
  `Virtual FAIL`, `IGNORE` (upper-case; `Virtual IGNORE` when the virtualised
  ICT cell is neutral). A virtual reading without limits is a PASS and a
  completed operation row (Init Instruments, Power On DUT, ...) is a PASS.
  The unjudged `DAQ AI Start` / `DAQ AI End` operation rows are the exception:
  they read plain `Done` / `Error` in both modes, never a Virtual PASS or
  IGNORE. There is no `Virtual TBD` and no `Virtual Done`. Real mode keeps the
  richer `Done` / `TBD` wording, because a real reading without limits must
  stay visibly unjudged.

## Statistics

`Report > Statistics` (`Ctrl+Shift+T`) opens one read-only dashboard dialog:

- `Data source:` switches between `Session (current run state)` and
  `History (saved runs)`.
- Overview cards: Total Units, Passed, Failed, Yield %, Avg Cycle Time, UPH.
- Three charts: yield % and average cycle per run (line), cycle time per unit
  with the slowest highlighted (bar), failure classification share (pie).
- `Process capability (Cp / CpK)` table and the `Run history` table.
- `Refresh` reloads the active source; a corrupt history line is reported in
  the warning label instead of hiding the rest.

The history is stored per project and per month under the station work folder:

```text
work/statistics/<PROJECT>/
  YYYY-MM.jsonl        # one JSON object per finished unit, appended only
```

`History` reads every shard of the project in month order. A failed write is a
warning in the Event Log and never stops a run.

## Publishing the reports

`Report > SharePoint Upload…` opens the SharePoint Center dashboard
(Supervisor only). Page 2 registers the local DUT report folders per Core ID
and uploads them as incremental Delta ZIPs under
`<Remote folder name>/<Core ID>/` on the SharePoint site, either by the
real-time / daily / weekly push scheme or with `Sync Now` / `Pack & Upload
Now`; the dashboard shows the selected period's volume, speed, efficiency,
top projects and dated incidents. Setup, sign-in, page details, Session Check,
the MCAS-tenant limitation and troubleshooting are covered once, in
[SharePoint & Bitbucket](19_sharepoint_and_bitbucket.md) - this chapter does
not repeat them.

## Event Log

The Event Log pane at the bottom of the main window is a pure sink - it emits
nothing back to the engine.

- Line format (fixed): `YYYY-MM-DD HH:MM:SS message` - exactly one stamp per
  line.
- Verdict lines are highlighted in their own colours: `PASS` green, `FAIL` /
  `Error` red.
- Display level: `Settings > Event Log > Simplified` hides the chatty DEBUG
  lines, `Detailed` shows every event. The choice is remembered per role; an
  Operator always runs `Simplified`.
- Every step start / verdict / operator answer is appended live.
- Right-click offers `Copy`, `Clear` (view only - the session file keeps every
  line) and `Save as…`.
- The pane title bar collapses the log to its header without closing the
  session file.
- The session auto-save file `event_<PROJECT>_<ts>.log` under
  `<station root>/logs/event` always records every line, whatever the display
  level.

### Step-by-step: find a failure in the log

1. Switch `Settings > Event Log` to `Detailed` if you need the DEBUG lines.
2. Read the PASS / FAIL / Error lines highlighted in colour around the run
   time.
3. Use `Report > Event Log Folder…` to open the session file for a durable
   copy (every line, independent of the display level).
4. Right-click the pane and `Save as…` when only the visible view is needed.

### Symptom → Cause → Fix

- **Symptom:** the log shows nothing during a run.
  - **Cause:** an Operator account with `Simplified` hides DEBUG lines, or the
    pane is collapsed.
  - **Fix:** expand the pane title bar; switch to `Detailed` as Supervisor.
- **Symptom:** old log lines disappeared.
  - **Cause:** `Clear` was pressed (view only).
  - **Fix:** the session file under `<station root>/logs/event` still holds
    them.
- **Symptom:** CSV missing in `<reports root>/<PROJECT>/runs/<run-id>/`.
  - **Cause:** the run was never counted (stopped before a verdict) or the DAQ
    CSV export is off.
  - **Fix:** check `Export DAQ CSV:` in the rails Properties dialog and run
    again; every counted run writes its own folder.
- **Symptom:** CpK table is empty in Statistics.
  - **Cause:** no measured values with both limits in the in-scope records.
  - **Fix:** check the row limits in the plan, then `Refresh`.
- **Symptom:** statistics cards read `—`.
  - **Cause:** the selected source has no records.
  - **Fix:** switch `Data source:` or run a unit first.

## Related chapters

- [Audit & Security](12_audit_security.md) - who may export, and where the
  audit trail of every export lives.
- [Case Editor & Config](13_case_editor_config.md) - the parameters that feed
  the KPI computations (limits, station id).
- [FAQ](14_faq.md) - quick fixes for CSV log and Run-blocked problems.
