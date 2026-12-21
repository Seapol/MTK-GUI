# Test Work Flow

> **Where this chapter sits:** the `Test Work Flow` tab, the first of the three
> workspace pages. Its page-header **Help** button opens this chapter.
> **Read next:** [Standard Operations](ref/20_standard_operations.md) and
> [ICT Step Types](ref/21_ict_step_types.md) for the step vocabulary,
> [FCT Operation](ref/22_fct_operation.md) for the FCT side,
> [Console](10_console.md) for the console popup.

The Test Work Flow page is the operator's workspace: run control, the stage
overview, product identity, the ICT and FCT step tables, the power-rail capture
and the console. A run executes the enabled stages strictly in order - **ICT
first, then FCT** - and every cycle repeats the same deterministic path, which
is what makes results comparable across operators, boards and shifts.

![Test Work Flow page](images/02_test_workflow.png)

The shot shows an ICT-only plan after a Virtual run: the current two-tab
layout (`ICT` | `FCT`) with long fixed light-blue stage tabs, rows in `ICT`
and the `Open DAQ Power Rails` button at the top left of the table. The
`FCT` tab is empty for this plan; its supporting popups (`Open DAQ Power
Rails` from ICT, `Open Console` from FCT) open on demand.

## Page layout

- **Workspace tabs**: `Test Work Flow` | `Equipment` | `Yaml Build` are three
  fixed 220 x 40 px buttons filled with the same light-blue palette as the
  `ICT` / `FCT` stage tabs; the selected page keeps the accent top border and
  blue label.
- **Above the tabs** (shared with every page): Product Information, Run
  Control, Overall Flow, Overall Result.
- **Page header**: the `Test Work Flow` title, the `Test Case Viewer` checkbox
  (default on: each Run auto-opens the read-only viewer and closes it when the
  Run finishes) and the page `Help` button.
- **The workspace is one vertical two-tab strip** on the left edge:
  `ICT | FCT`. Each stage tab has a fixed long shape (54 x 220 px) with a
  light-blue fill so both stages stand out on the left; while a stage is
  executing, a moving light band sweeps down its tab to show which sequence
  is running. Each stage gets the full remaining page height and scrolls
  inside itself; the page itself never scrolls.
- **Supporting panes open from buttons** at the top left of their stage:
  `Open DAQ Power Rails` (inside ICT) opens the power-rail waveform in a
  non-modal popup; `Open Console` (inside FCT) opens the serial / SSH
  consoles in a non-modal popup. Each button has a fixed width so it stays
  easy to hit, and each popup reuses the same live pane on every click,
  stays open while the run continues in the main window, and never opens
  automatically.
- `Test Case Viewer` opens a detachable, non-modal read-only copy of all four
  panels (`ICT`, `DAQ`, `FCT`, `Console`), refreshed live.
- Double-clicking anywhere in the ICT or FCT table **floats that table** into
  its own window (the vacated pane shows a placeholder, `Dock back` returns
  it). Double-clicking does not edit anything - sequence editing lives in the
  right-click menu (see the two table sections below).
- Page-wide messages go to the central Event Log at the bottom of the main
  window - this page has no log pane of its own.

## First run in six steps

1. **Load a plan** - `File > Load Yaml…` (Ctrl+O). The page starts empty by
   design; with no plan the run is blocked with `No Test Project ... File >
   Load Yaml`.
2. **Read which stages the plan enables** - the `EN` cells of Overall Flow
   show the plan's own choice (read-only, `✓` when on). A disabled stage is
   reported `Skip` when the run reaches it.
3. **Make sure a DUT serial is present** - `Serial Number` is the only field
   you type per unit.
4. **Press Run** - the green button in Run Control or F5.
5. **Watch the run** - the current row is highlighted and scrolled into view,
   `Measured` fills in as values arrive, the phase hint reads `Init...`,
   `Connecting console...`, `Processing...` or `Waiting N s ...`, and the
   status-bar progress bar tracks `current/total (%) · elapsed`.
6. **Read the verdict** - Overall Result plus the coloured PASS / FAIL /
   Error lines in the Event Log; the PDF and MES CSV land in the DUT Report
   folder ([Reports & Logs](11_reports_logs.md)).

## Run Control

![Overall Flow, the project file and the stop policies](images/10_overall_flow.png)

- **Run** (green, F5 = `Start / Continue Run`) starts a run, or continues from
  a paused breakpoint; **Stop** (red, Shift+F5 = `Stop Run`) interrupts it and
  the teardown rows still execute.
- Availability mirrors the engine state: idle = Run enabled / Stop disabled,
  running = Run disabled / Stop enabled. The Run menu shares the same actions.
- `Long Run:` repeats the whole cycle 1-999 times and skips the product
  information input between cycles.
- `Interval (s)` sets the pause between cycles (0.5-99 s, 0.5 s step, default
  2.0) and is only editable while Long Run is greater than 1.

Single-step, breakpoints and the rest of the debug controls are the Run menu
entries listed in [Menus Reference](03_menus.md#run). Breakpointed rows show a
red `●` in the `#` column; a breakpoint pauses the run **after** the node
completes, at the next safe step boundary.

### Run gates

Pressing Run checks the following in order and stops at the first refusal:

1. **Station requirements** - error-severity lines of the station check block
   the run (`Station Requirements`); warnings never do.
2. **Report render** - while the previous DUT report is still rendering the
   run waits (`DUT Report Still Rendering`).
3. **A project YAML is loaded**, otherwise `No Test Project ... File > Load
   Yaml`.
4. **The plan is a release** - `plan.kind` must be `release` and `locked: true`
   in the file; a Draft (or a release marked unlocked = damaged) is refused
   with `Plan Not Released` and the pointer to Yaml Build 07.
5. **At least one Overall Flow stage is enabled**, otherwise `No Available
   Tests`.
6. **At least one usable test item** exists across ICT and FCT, otherwise
   `No Test Items`. Either stage may legally run empty; both empty may not.
7. **A COM port for every used serial console tab** - a tab the plan drives
   without a runtime port raises `Console Port Not Selected`.
8. **The required console transport is connected** (serial and/or SSH), else
   `Console Not Connected`.
9. **The instrument rack opens** (Real mode only). A failing open refuses the
   whole run with `Instrument Rack`; a run never starts into per-row faults.
10. **Auto-SN** (if on): empty product fields get `VIRTUAL-PART`, `000000`,
    `freebatch` and the serial auto-increments from `VS0000000001`, +1 per run.
11. **A DUT serial is present**: a Supervisor run with an empty field gets a
    `DUMMY-<YYYYMMDD-HHMMSS>` serial (logged); an Operator gets the modal
    `Serial Number Required` scan prompt (Enter accepts a valid serial, Esc /
    close blocks the run).
12. **The run folder is created**; a failure raises `Run Folder` and the run
    does not start.
13. **Pre-test serial format check** (if configured): the serial must be
    `<prefix>` + `<SN length>` digits. On failure a critical dialog appears,
    every test item stays blank and the Overall Result becomes `IGNORE`.

The Product Information group is disabled while a run is active.

### Run folder

Every run owns an evidence folder under the project's `runs/` root, named

```text
<serial>_<core_id>_<part#>_<hw_version>_<batch>_<YYYYMMDD-HHMMSS>
```

Each component goes through the same sanitiser as the project folder
(whitespace removed, forbidden characters become `-`, empty value becomes
`NA`); the timestamp is local time. If the id already exists, `_01`, `_02`, …
is appended, so an earlier run is never overwritten. The folder holds the
captured `power_rails_*.csv` and the DUT report files of that unit.

### Stopping a run

- **Stop** leaves the not-yet-executed items blank and the Overall Result
  becomes `IGNORE` - but only when no item failed; **FAIL wins over Stop**.
- An abort at any point still executes the flagged teardown rows
  (`Power Off DUT`, `Reset Instruments`), so the DUT and the station always end
  in a safe state.

### Overall Result

- Big verdict label: `—` (nothing judged), `RUNNING`, `PASS`, `FAIL`,
  `IGNORE` (and `Virtual PASS` / `Virtual FAIL` in Virtual mode).
- Statistics line, counted **per product** (one complete cycle), not per item:

```text
Passed: 12 | Failed: 1
Yield: 92.3 % | Cycle Time (avg): 41.20 s
```

## Overall Flow

- `Project File:` the loaded YAML; the full path is the tooltip and the label
  is mouse-selectable. `(none)` when nothing is loaded.
- Stage table columns `#`, `Stage`, `EN`, `Status`, `Duration (s)` - one
  compact, read-only table; the stage detail (e.g. `In-Circuit Test: 80 power
  nets R-GND -> voltage -> RTC/CLKOUT1/CLKOUT2 clocks`) is the row tooltip.
  - Row 1 - **ICT**: In-Circuit Test: R-GND shorts -> voltage -> clocks.
  - Row 2 - **FCT**: LED -> serial console (Linux) -> Wi-Fi -> Bluetooth,
    plus the optional FAT / OOBE flash when the board is not pre-flashed.
- `EN` is an **indicator, not a switch**: it carries the plan's own value
  (`✓` + bold when on) and is read-only for every role. Change the stages in
  the project YAML / Yaml Build, never on this page. A refresh never writes an
  Event Log line.
- `Status` runs `Pending` -> `Running` -> verdict, or `Skip` for a disabled
  stage; `Duration (s)` fills when the stage ends.

### Stop policy

Two checkboxes decide when a failing run aborts early. Both ship **enabled**,
so every loaded plan - the bundled demo plans included - runs with both
protections until the operator unticks a box or the project YAML overrides it.

- `Stop if failure` - any FAIL or Error aborts the run immediately.
- `Stop if any R-GND short` - applies to every R-GND Shorts test; a short
  under power can damage the board, so the run aborts right there, before
  `Power On DUT`.

R-GND shorts are intentionally sequenced before the DUT is powered. Keep
`Stop if any R-GND short` enabled unless you know the board is safe.

## Product Information

- One compact three-row grid: `Product Part#` | `Core ID`, `Batch#` |
  `700 HW Rev`, then `Serial Number` across the full width.
- `Product Part#`, `Core ID` (up to 10 digits), `Batch#` and `700 HW Rev` are
  **YAML-driven and read-only for every role**, Supervisor included - the
  project YAML is the only editing entrance. They start empty and refresh on a
  YAML load or switch. `700 HW Rev` comes from node 01 Design Input; there is
  no second HW input on this page.
- An empty `Batch#` is reported and logged as `freebatch`.
- `Serial Number` is the single per-unit manual input (accent border so the
  scan target is obvious). Allowed alphabet: `A-Z`, `0-9` and `-`, lowercase is
  forced to uppercase; placeholder `e.g. FS1234567890 or FRDM-IMX93-1104`.
  It is mandatory - see the serial gate above for the Supervisor / Operator
  behaviour.
- `Settings > Auto-SN (virtual serial, +1 per run)` disables all four fields
  and fills them virtually on every Run.

## ICT Test Cases

Executes strictly top -> bottom. Columns:

| Column | Content |
|---|---|
| `#` | execution order, with the `●` breakpoint marker when set |
| `Test / Operation` | step name; standard operations are blue and bold, measurements plain |
| `EN` | single-click to enable / disable the step |
| `Unit` | `Ω`, `V`, `kHz`, `ch`; `—` for operations; clock values are kHz |
| `Measured` | value captured during the run |
| `Min` / `Max` | numeric limits; either side may stay `—` |
| `Result` | `PASS` / `FAIL` / `TBD` for measurements, `Done` / `Error` for operations, `IGNORE` for a disabled row |

The bundled demo plan
(`examples/ict_96624/S32N79-RDB-S_96624_EVT-Proto-1_HW-A_SW-A_rev-1.0.0.yaml`)
carries 34 rows in this order: `Init Instruments`, `Fixture Ready`,
12 x `R-GND - <net>`, `DAQ AI Start`, `Power On DUT`, `DAQ AI End`,
12 x `Power Voltage - <net>`, 3 x `Clock Hz - <net>`, `Power Off DUT`,
`Reset Instruments`. Three of the twelve `Power Voltage` rows ship disabled
(no limit in the source spreadsheet), so they report `IGNORE`.

That bundled plan predates the kHz switch: its three `Clock Hz` rows still
carry `unit: Hz` with their limits in Hz (`32766.4` - `32769.6`), which is why
the `Unit` column shows `Hz` while the old file is loaded. The current builder
writes `unit: kHz` for `Clock Hz` rows, so a plan rebuilt in Yaml Build shows
`kHz` end to end.

Three points about that skeleton:

- The fixture is **one** verdict. `Fixture Ready` covers clamp down, stroke
  end and the E-Stop chain; the five per-signal fixture operations
  (`Fixture Clamp Down`, `Fixture Lock`, `Fixture E-Stop Healthy`,
  `Fixture Unlock`, `Fixture Release`) were retired and are reported as a
  blocking error if a legacy plan still carries one - there is no silent
  conversion. The same applies to the retired network operations
  (`Wi-Fi: Connect DUT to AP`, `LAN: Setup DUT Ethernet`).
- The rail capture is a **pair**: `DAQ AI Start` arms the U2355A and returns
  immediately, `Power On DUT` ramps, `DAQ AI End` closes the window and records
  the waveform. Both rows are unjudged operations: `Result` reads `Done` when
  the operation completes and `Error` when it cannot run (for example a capture
  that was never armed or an acquisition failure), in both Real and Virtual
  mode; they never report `PASS` / `FAIL`. The old single `DAQ AI` row is gone.
- Row thresholds live in `threshold_min` / `threshold_max` and may both be
  `—`.

### During the run

- The executing row is highlighted amber and scrolled into view; `Measured`
  updates as each value arrives.
- Judgement uses the row's `Min` / `Max` (`threshold_min` /
  `threshold_max`). Single-sided limits are supported: `Min` only compares the
  lower side, `Max` only the upper side.
- With **both limits empty** the row is measured but has nothing to compare
  against: it reports `TBD` (amber, not bold) and the board rollup stays
  `Pending` - a reading without limits is never promoted to `PASS`. Virtual
  mode folds `TBD` into `Virtual PASS` (the virtual vocabulary knows only
  PASS / FAIL / IGNORE).

### Real mode and instrument availability

- ICT steps are never simulated in Real mode. When you press Run the page
  opens the rack from the Equipment configuration; an instrument that cannot
  be opened refuses the run with the `Instrument Rack` dialog
  ([Equipment Page](05_equipment.md)).
- Without a gateway for a measurement, the row reports `Error` - never a PASS.
  `Measured` stays empty and the Event Log carries the reason, e.g.
  `no instrument gateway connected (Real mode)`.
- An `Error` counts as judged-bad: with `Stop if failure` (default on) the run
  aborts at that row and the flagged cleanup rows still execute.

### Row context menu

- `Breakpoint` - pause the run after this node completes.
- `Simulate FAIL on next run` - measurement rows only; forces a FAIL to
  exercise the stop policies.
- `Edit comment...` - free-text note per node, shown as the row tooltip and
  archived into the project YAML (needs the ICT edit permission).
- `Edit sequence...` - opens the Build ICT Test Work Flow Sequence dialog
  (needs the ICT edit permission).

## FCT Test Cases

Columns: `#`, the expand triangle, `Test`, `What it tests`, `EN`,
`Duration (s)` (filled after execution), `Result` (`PASS` / `FAIL` / `Error` /
`IGNORE`). The Result column never shows `WARN`: a `fat.py` advisory `WARN`,
and its `SKIP` / `INFO` rows, map to `IGNORE`; expanded FAT sub-items keep
`INFO` as information and fold `WARN` / `SKIP` to `IGNORE`.

The triangle opens a read-only detail block under the case with `kind`,
`wait_ms`, `timeout_ms`, `enable` and the full `op_params` JSON; every run
start collapses all blocks again. The right-click menu offers `Breakpoint`,
`Simulate FAIL on next run`, `Edit comment...` and `Edit sequence...`.

The default page skeleton is `MessageYesNo: LED Test (Power / Reset)`,
`CapturefromConsole: COM1, 'Linux version' (expected)`,
`WaitforConsole: COM1, 'Pass' or 'OK' (expected)`,
`SendtoCLI: "wifi_test --scan", 'Pass'/'Success' (expected)`,
`SendtoCLI: "bt_test --scan", 'Pass'/'Success' (expected)`,
`MessageGoStop: Flash FAT Firmware` and `MessageGoStop: Flash OOBE Firmware`;
a loaded plan replaces it with its own sequence. The FRDM-IMX93 example ships
pre-flashed, so it carries no flash rows.

### PASS, FAIL and Error - who owns the row

| Verdict | Owner | Means | Typical cause |
|---|---|---|---|
| `PASS` | - | the row met its criteria with real data | - |
| `FAIL` | the DUT | the DUT answered and the answer was wrong | a FAT case reporting `Overall result: FAIL`, RSSI below limit, throughput below minimum |
| `Error` | the station | the row could not be judged at all | console still busy, an instrument or backend exception, the row budget elapsed with no output |
| `IGNORE` | the plan | the row is disabled (`EN` unticked) or an advisory FAT item (`WARN` / `SKIP` / `INFO`) - no opinion, no coverage | see below |

- A row that produced **no output at all** before its budget ran out is an
  `Error`, never a `FAIL`: a silent console is a bench problem. If the DUT
  printed something and it was wrong, that stays a `FAIL`.
- The row budget (`timeout_s` in `params.args`, shown in the Event Log as
  `budget 35s (source timeout_s)`) is a wall - a row that overruns it can
  never pass. Keep the budget above the work it wraps.
- An overrun is logged as `budget exceeded 46.6s > 45s (no verdict) -> ERROR`
  with the reason, so the Event Log alone tells you which side to look at.

### A row the bench cannot support

Do not delete the row and never fake a verdict:

1. Untick `EN` - the run logs `FCT <row name> -> IGNORE (disabled)` and
   continues.
2. Write the reason next to the row in the YAML as a comment: what blocks it,
   what was measured instead, what would allow re-enabling it.
3. Keep the disabled row in the plan, so the coverage gap stays visible in the
   table and in the report.

Method-by-method detail for all twelve FCT methods lives in
[FCT Operation](ref/22_fct_operation.md) and the per-family pages
`ref/23`-`ref/28`.

## Power Rails Up Sequence

![Power rails waveform](images/11_power_rails.png)

The `Open DAQ Power Rails` popup (opened from the `ICT` tab) draws the
ramp-up capture: the critical rails from the project
YAML are recorded by the U2355A analog inputs between `DAQ AI Start` and
`DAQ AI End`, written as `power_rails_<part>_<core>_<batch>_<serial>.csv`
inside that run's evidence folder, and drawn here as a waveform. The pane is
**record-only** - the plan itself records
`judgment: record only - no pass/fail`.

- Legend: one coloured entry per rail with its nominal voltage, e.g.
  `VDD_3V3 (3.30 V)`.
- Y axis voltage, top of scale = 110 % of the highest nominal rail; X axis time
  in seconds, and the capture may start **before** power-on (negative start,
  default -0.5 s) so the t=0 ramp is visible.
- Defaults in the demo plan: `duration_s` 6.5 (pre-trigger -0.5 s, post 6.0 s)
  at 200 Hz - every value is configurable per project.
- In Virtual mode a `VIRTUAL DATA (simulated)` badge marks the capture as
  simulated.
- Before any capture the plot reads `No capture yet - run the demo to record
  rails`. The curve is cleared at the start of every new run and when a project
  with a different rail set is loaded.
- One checkbox per rail under the plot shows / hides that curve without
  re-running.

Double-click the waveform to open `Power Rails — Properties`, three pages:

- **Waveform** - the capture enlarged (1300 x 650 base); mouse wheel zooms
  50 %-300 %, or use `Zoom In (+)` / `Zoom Out (-)` / `Fit 100 %`; scrollbars
  pan. Hovering shows the crosshair readout line (`cursor t = … s`); the first
  click pins cursor `A` (amber), the second `B` (violet) and the readout line
  turns into `dt` plus each rail's `dV`; a third click clears both and starts a
  new `A`. The dialog clones the capture at open time, so closing it never
  changes what the run recorded.
- **Properties** - `Capture Start:` (-10 to 0 s), `Capture End:` (0.1-30 s),
  computed `Duration:`, `Sample Rate:` (1-250000 Hz, the U2355A aggregate
  limit), `Export DAQ CSV:` (`Record waveform data to DAQ csv file`), plus a
  read-only rail table (`Rail`, `Color`, `Nominal V`, `Ramp Offset (s)`).
- **AI Review** - rule-based review of the sampled waveform with a
  `Re-analyze` button.

`Ok` applies the new capture settings, regenerates the waveform and syncs the
rail configuration into the Yaml Build model, so it lands in the project YAML
preview.

## Virtual mode

Virtual mode is a Supervisor login option that virtualises the **ICT
instrument measurements** only:

- ICT results read `Virtual PASS` (yellow-green) / `Virtual FAIL`
  (orange-red); FCT always runs on real hardware and keeps plain `PASS` /
  `FAIL`. The `DAQ AI Start` / `DAQ AI End` operation rows are unjudged and
  read plain `Done` / `Error` in both modes.
- The Overall verdict carries the Virtual prefix only when virtualised ICT
  results contributed - a pure-FCT run reports plain `PASS` / `FAIL`.
- `Settings > Virtual Fault Injection...` injects failures: `Virtual Test Fail
  Ratio:` 0-100 % and `Virtual Equipment Error:` 0-100 %.
- A notice pops up once per Virtual login.

## Editing steps

The tables are the **result view**; the sequence itself is edited in the Build
ICT / Build FCT Test Work Flow Sequence dialog, opened from the row context
menu (`Edit sequence...`) or from Yaml Build.

- **Build ICT Test Work Flow Sequence**: `Add test`, `Delete step`,
  `Move Up`, `Move Down`, `Reset to generated order`; double-clicking a step
  opens its `Edit <step name>` window for the parameters.
- **Build FCT Test Work Flow Sequence**: `Add Step`, `Delete`, `Duplicate`,
  `Move up`, `Move down`, `Import from Console capture` and `Import Flash`.

The ICT dialog seeds itself from the live table, and `Ok` writes the whole
editor state (steps, enables, waits, timeouts) back to the page in one go.

The field-level walkthroughs are the node help pages:
[steps/05 Build ICT Sequence](steps/05_build_ict_sequence.md) and
[steps/06 Build FCT Sequence](steps/06_build_fct_sequence.md). Steps edited
here live on the page; persist them into the project file with the save flow on
node 07 ([steps/07 Apply & Save](steps/07_apply_save.md)).

## Permissions on this page

Run / Stop and console Open / Close stay available for every role; everything
else follows the supervisor-granted keys (`edit_ict`, `edit_fct`,
`run_policy_stop_failure`, `run_policy_stop_short`, `run_policy_auto_sn`,
`edit_run_control`) - see
[Audit & Security](12_audit_security.md#permission-keys). The `EN` state of
Overall Flow is not permission-controlled: it is read-only from the YAML for
every role.

## Common errors and recovery

| Symptom | Cause | Fix |
|---|---|---|
| `No Test Project ... File > Load Yaml` | nothing loaded | load a project; the page is empty by design until then |
| `Plan Not Released` | the file is a Draft, or `release` without `locked: true` | release it in Yaml Build 07 and load the released file |
| `Pre-test Failed` (serial) | serial does not match the rule | correct the serial, or relax the rule in Settings |
| `Instrument Rack` | an instrument of the configured rack did not open | fix port / address / power on the Equipment page and run again |
| ICT steps all `Error` in Real mode | no gateway for the measurement | fix the Equipment configuration and run again; the Event Log names each reason |
| `Console Port Not Selected` | a used SER tab has no runtime COM port | click `Go to Console` to open the FCT `Console` popup on that SER tab, pick the port and run again |
| `Console Connect Failed` popup | the pre-FCT auto-connect could not open every channel | check the console parameters ([Console](10_console.md)) and run again |
| A stage shows `Skip` | the plan disabled that stage (`EN` off in the YAML) | enable it in the project YAML / Yaml Build |
| Overall Result `IGNORE` after Stop | manual stop without failed items | expected; FAIL items still report FAIL |
| The run pauses unexpectedly | a `●` breakpoint sits in the `#` column | F5 to continue, `Ctrl+Shift+F9` to clear all |
