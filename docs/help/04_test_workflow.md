# Test Work Flow

> **Where this chapter sits:** the `Test Work Flow` tab, the first of the three
> workspace pages. Its page-header **Help** button opens this chapter.
> **Read next:** [Standard Operations](ref/20_standard_operations.md) and
> [ICT Step Types](ref/21_ict_step_types.md) for the step vocabulary,
> [FCT Operation](ref/22_fct_operation.md) for the FCT side,
> [Console](10_console.md) for the embedded console panel.

The Test Work Flow page is the operator's workspace: run control, the stage
overview, product identity, the ICT and FCT step tables, the power-rail capture
and the console. A run executes the enabled stages strictly in order - **ICT
first, then FCT** - and every cycle repeats the same deterministic path, which
is what makes results comparable across operators, boards and shifts.

![Test Work Flow page](images/02_test_workflow.png)

The shot is an ICT-only plan after a Virtual run, so the FCT table is still
empty: each section shows only the stages its plan declares.

## Page layout

- **Above the tabs** (shared with every page): Product Information, Run
  Control, Overall Flow, Overall Result.
- **Middle row**: `ICT Test Cases` on the left, `Power Rails Up Sequence` on
  the right (at most 50 % of the row width).
- **Bottom row**: `FCT Test Cases` on the left, the embedded `Console` on the
  right.
- Splitter handles resize every row; no pane collapses to zero.
- Page-wide messages go to the central Event Log at the bottom of the main
  window - this page has no log pane of its own.

## First run in six steps

1. **Load a plan** - `File > Load Yaml…` (Ctrl+O). The page starts empty by
   design; with no plan the run is blocked with `No Test Project ... File >
   Load Yaml`.
2. **Check which stages are enabled** - `EN` checkboxes in Overall Flow.
   A disabled stage is reported `Skip` when the run reaches it.
3. **Enter the serial number** - the only field you type per unit. An empty
   serial is refused (`Serial Number Required`).
4. **Press Run** - the green button in Run Control or F5.
5. **Watch the run** - the current row is highlighted and scrolled into view,
   `Measured` fills in as values arrive, the phase hint reads `Init...`,
   `Connecting console...` or `Processing...`, and the status-bar progress bar
   tracks `(current / total)`.
6. **Read the verdict** - Overall Result plus the coloured PASS / FAIL /
   Error lines in the Event Log; the PDF and MES CSV land in the DUT Report
   folder ([Reports & Logs](11_reports_logs.md)).

## Run Control

![Overall Flow, the project file and the stop policies](images/10_overall_flow.png)

- **Start / Continue Run** (F5) - starts a run, or continues from a paused
  breakpoint.
- **Stop Run** (Shift+F5) - interrupts the current run; teardown rows still
  execute.
- Availability mirrors the engine state: idle = Run enabled / Stop disabled,
  running = Run disabled / Stop enabled.
- `Long Run:` repeats the whole cycle 1-999 times and skips the product
  information input between cycles.
- `Interval (s)` sets the pause between cycles (0.5-99 s, 0.5 s step, default
  2.0) and is only editable while Long Run is greater than 1.

Single-step, breakpoints and the rest of the debug controls are the Run menu
entries listed in [Menus Reference](03_menus.md#run). Breakpointed rows show a
red `●` in the `#` column; a breakpoint pauses the run **after** the node
completes, at the next safe step boundary.

### Run gates

Before any test step, pressing Run checks:

1. A project YAML is loaded, otherwise `No Test Project ... File > Load Yaml`.
2. At least one Overall Flow stage is enabled, otherwise `No Available Tests`.
3. **Auto-SN** (if on): empty product fields get `VIRTUAL-PART`, `000000`,
   `freebatch` and the serial auto-increments from `VS0000000001`, +1 per run.
4. **Pre-test serial format check** (if configured): the serial must be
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
is appended, so an earlier run is never overwritten. A run refuses to start
when its folder cannot be created.

### Stopping a run

- **Stop** leaves the not-yet-executed items blank and the Overall Result
  becomes `IGNORE` - but only when no item failed; **FAIL wins over Stop**.
- An abort at any point still executes the flagged teardown rows
  (`Power Off DUT`, `Fixture Unlock`, `Fixture Release`, `Reset Instruments`),
  so the DUT and the station always end in a safe state.

### Overall Result

- Big verdict label: `—` (nothing judged), `RUNNING`, `PASS`, `FAIL`,
  `IGNORE`.
- Statistics line, counted **per product** (one complete cycle), not per item:

```text
Passed: 12 | Failed: 1
Yield: 92.3 % | Cycle Time (avg): 41.20 s
```

## Overall Flow

- `Project File:` the loaded YAML; the full path is the tooltip and the label
  is mouse-selectable. `(none)` when nothing is loaded.
- Stage table columns `#`, `Stage`, `EN`, `Status`, `Duration (s)`.
  - Row 1 - **ICT**: In-Circuit Test: R-GND shorts -> voltage -> clocks.
  - Row 2 - **FCT**: LED -> serial console (Linux) -> Wi-Fi -> Bluetooth,
    plus the optional FAT / OOBE flash when the board is not pre-flashed.
- `EN` enables / disables a stage; every toggle is logged
  (`Overall Flow ICT enabled` / `disabled`).
- `Status` runs `Pending` -> `Running` -> verdict.

### Stop policy

Two checkboxes decide when a failing run aborts early. Both ship **enabled**,
so every loaded plan - the bundled demo plans included - runs with both
protections until the operator unticks a box or the project YAML overrides it.

- `Stop if failure` - any FAIL aborts the run immediately.
- `Stop if any R-GND short` - applies to every R-GND Shorts test; a short
  under power can damage the board, so the run aborts right there, before
  `Power On DUT`.

R-GND shorts are intentionally sequenced before the DUT is powered. Keep
`Stop if any R-GND short` enabled unless you know the board is safe.

## Product Information

- `Product Part#`, `Core ID` (max 6 digits), `Batch#` and `700 HW Rev` are
  **YAML-driven and read-only for every role**, Supervisor included - the
  project YAML is the only editing entrance. They start empty and refresh on a
  YAML load or switch. `700 HW Rev` comes from node 01 Design Input and is
  shown here read-only; there is no second HW input on this page.
- An empty `Batch#` is reported and logged as `freebatch`.
- `Serial Number` is the single per-unit manual input: 2 letters + digits,
  e.g. `FS1234567890` (lowercase is forced to uppercase). It is mandatory:
  pressing Run with it empty is refused.
- `Settings > Auto-SN (virtual serial, +1 per run)` disables all four fields
  and fills them virtually on every Run.

## ICT Test Cases

Executes strictly top -> bottom. Columns:

| Column | Content |
|---|---|
| `#` | execution order, with the `●` breakpoint marker when set |
| `Test / Operation` | step name; standard operations are blue and bold, measurements plain |
| `EN` | single-click to enable / disable the step |
| `Unit` | `Ω`, `V`, `kHz`, `ch`; `—` for operations |
| `Measured` | value captured during the run |
| `Min` / `Max` | numeric limits; R-GND Shorts has only a Min threshold |
| `Result` | `PASS` / `FAIL` for measurements, `Done` / `Error` for operations |

The bundled demo plan (`examples/ict_96624/A-96624_ICT_Demo_v1.0.1.yaml`)
carries 34 rows in this order: `Init Instruments`, `Fixture Ready`,
11 x `R-GND - <net>`, `DAQ AI Start`, `Power On DUT`, `DAQ AI End`,
10 x `Power Voltage - <net>`, 3 x `Clock Hz - <net>`, `Power Off DUT`,
`Reset Instruments`.

Three points about that skeleton:

- The fixture is **one** verdict. `Fixture Ready` covers clamp down, stroke
  end and the E-Stop chain; the five per-signal fixture operations
  (`Fixture Clamp Down`, `Fixture Lock`, `Fixture E-Stop Healthy`,
  `Fixture Unlock`, `Fixture Release`) were retired and are reported as an
  ERROR if a legacy plan still carries one - there is no silent conversion.
- The rail capture is a **pair**: `DAQ AI Start` arms the U2355A and returns
  immediately, `Power On DUT` ramps, `DAQ AI End` closes the window and records
  the waveform. The old single `DAQ AI` row is gone.
- Row thresholds live in `threshold_min` / `threshold_max` and may both be
  `—`; with both empty the row passes as soon as a reading was taken.

### During the run

- The executing row is highlighted amber and scrolled into view; `Measured`
  updates as each value arrives.
- Judgement uses the row's `Min` / `Max` (`threshold_min` /
  `threshold_max`). Single-sided limits are supported: `Min` only compares the
  lower side, `Max` only the upper side, and with both empty the row passes as
  soon as a reading was taken.
- A row whose plan carries no nominal / limit is therefore a `PASS` once the
  measurement succeeded - never a `TBD`, and it does not block the run.

### Real mode and instrument availability

- ICT steps are never simulated in Real mode. Every instrument-touching step
  needs a connected rack session; the run opens it from the Equipment page
  configuration when you press Run ([Equipment Page](05_equipment.md)).
- Without a connection, `R-GND`, `Power Voltage`, `Clock Hz`, the `DAQ AI`
  capture and the instrument / fixture / power operations report `Error` -
  never a PASS. `Measured` stays empty and the Event Log carries the reason,
  e.g. `no instrument gateway connected (Real mode)`.
- A failing instrument call is also `Error`; the first instrument fault stops
  the run (equipment RESOURCE stop policy) and the flagged cleanup rows still
  execute.

### Row context menu

- `Breakpoint` - pause the run after this node completes.
- `Simulate FAIL on next run` - measurement rows only; forces a FAIL to
  exercise the stop policies.
- `Edit comment...` - free-text note per node, shown as the row tooltip and
  archived into the project YAML (needs the ICT edit permission).

## FCT Test Cases

Columns: `#`, `Test`, `EN`, `Duration (s)` (filled after execution),
`Result` (`PASS` / `FAIL` / `Error`).

The factory sequence: `Message.yesno: LED Test`,
`Console.serial: 'Linux version' (expected)`,
`Console.serial: 'Pass' or 'OK' (expected)`,
`Console.cli (host): "wifi_test --scan"`,
`Console.cli (host): "bt_test --scan"` and - only when the board is not
pre-flashed - `ExternalGui.flash: FAT firmware` /
`ExternalGui.flash: OOBE firmware`. The FRDM-IMX93 example ships pre-flashed,
so it has no flash rows.

### PASS, FAIL and Error - who owns the row

| Verdict | Owner | Means | Typical cause |
|---|---|---|---|
| `PASS` | - | the row met its criteria with real data | - |
| `FAIL` | the DUT | the DUT answered and the answer was wrong | a FAT case reporting `Overall result: FAIL`, RSSI below limit, throughput below minimum |
| `Error` | the station | the row could not be judged at all | console still busy, an instrument or backend exception, the row budget elapsed with no output |
| `Ignore` | the plan | the row is disabled (`EN` unticked) - no opinion, no coverage | see below |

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

1. Untick `EN` - the run logs `FCT <row name> -> Ignore (disabled)` and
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

The right half of the middle row draws the ramp-up capture: the critical rails
from the project YAML are recorded by the U2355A analog inputs between
`DAQ AI Start` and `DAQ AI End`, saved as a CSV log under `logs/`, and drawn
here as a waveform. The pane is **record-only** - the plan itself records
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
  50 %-300 %, or use `Zoom In` / `Zoom Out` / `Fit 100 %`; scrollbars pan. The
  dialog clones the capture at open time, so closing it never changes what the
  run recorded.
- **Measurement cursors** - a crosshair readout follows the pointer (`t` plus
  each rail's interpolated voltage). Click to pin cursor `A` (amber), click
  again to pin `B` (violet); the toolbar reports `dt` and each rail's `dV`
  between the pins. A third click clears both.
- **Properties** - `Capture Start` (-10 to 0 s), `Capture End` (0.1-30 s),
  computed `Duration`, `Sample Rate` (1-250000 Hz, the U2355A aggregate
  limit), `Record waveform data to DAQ csv file`, plus a read-only rail table
  (`Rail`, `Color`, `Nominal V`, `Ramp Offset (s)`).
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
  `FAIL`.
- The Overall verdict carries the Virtual prefix only when virtualised ICT
  results contributed - a pure-FCT run reports plain `PASS` / `FAIL`.
- `Settings > Virtual Fault Injection...` injects failures: `Virtual Test Fail
  Ratio` 0-100 % and `Virtual Equipment Error` 0-100 %.
- A notice pops up once per Virtual login.

## Editing steps

Double-click any cell of the ICT or FCT table to open the sequence editor. It
works on a **copy** of the step lists; only **Ok** writes the changes back and
refills the table. `Move Up` / `Move Down`, `Add` (dropdown of every supported
step type, inserted after the current row), `Remove` (disabled on the last
remaining step), `Edit`, `Duplicate`, and an enable checkbox on every row.

The field-level walkthroughs are the node help pages:
[steps/05 Build ICT Sequence](steps/05_build_ict_sequence.md) and
[steps/06 Build FCT Sequence](steps/06_build_fct_sequence.md). Steps edited
here live on the page; persist them into the project file with the save flow on
node 07 ([steps/07 Apply & Save](steps/07_apply_save.md)).

## Permissions on this page

Run / Stop and console Open / Close stay available for every role; everything
else follows the supervisor-granted keys (`edit_ict`, `edit_fct`,
`toggle_stages`, `run_policy_stop_failure`, `run_policy_stop_short`,
`run_policy_auto_sn`, `edit_run_control`) - see
[Audit & Security](12_audit_security.md#permission-keys).

## Common errors and recovery

| Symptom | Cause | Fix |
|---|---|---|
| `No Test Project ... File > Load Yaml` | nothing loaded | load a project; the page is empty by design until then |
| `Pre-test Failed` (serial) | serial does not match the rule | correct the serial, or relax the rule in Settings |
| ICT steps all `Error` in Real mode | no rack session, or a failing instrument call | fix the Equipment configuration and run again; the Event Log names each reason |
| `Console Connect Failed` popup | the pre-FCT auto-connect could not open every channel | check the console parameters ([Console](10_console.md)) and run again |
| A stage shows `Skip` | its `EN` box is unticked | re-enable with `toggle_stages` |
| Overall Result `IGNORE` after Stop | manual stop without failed items | expected; FAIL items still report FAIL |
| The run pauses unexpectedly | a `●` breakpoint sits in the `#` column | F5 to continue, `Ctrl+Shift+F9` to clear all |
