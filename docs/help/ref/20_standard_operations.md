# Standard Operations

The twelve procedures below are the operating steps every bench run
touches, in the order you normally meet them. Each is a short imperative
procedure; the labels name what you need, what success looks like and
where the full chapter lives. Every named control is the one the GUI
actually draws — there is no step here that invents a button.

### OP-01 — Log in to the station

**What it does**

Sign in with a role and a mode. The role decides which pages and edits
you may touch; the mode decides whether the run drives simulated or real
hardware.

**Fields**

Account (`Supervisor` / `Operator`), Password, and Mode
(`Real` / `Virtual`). The fixture type (`ATE` / `Manual`) is **not** a
login field: it is station-owned and set on the Equipment tab.

**Pass / Fail / Error**

A successful sign-in opens the main window with the selected account and
mode. A rejected sign-in is a platform ERROR (wrong password or an
account problem) — the DUT is not involved.

**Failure you will actually see**

A `Login Failed` box with `Wrong supervisor password.`; the password
field is reselected and the dialog stays open.

**See also**

[2. Getting Started](../02_getting_started.md), [12. Audit & Security](../12_audit_security.md).

### OP-02 — Load a project YAML

**What it does**

Open a saved plan so its product identity, equipment snapshot, channel
names, sequences and locks all come back from one file.

**Fields**

The YAML path chosen in `File → Load Yaml…`.

**Pass / Fail / Error**

A load that parses and validates fills every node and the Overall Flow
band. A file that fails to parse is a platform ERROR (bad file), and a
plan whose resources the station cannot provide shows the requirements
mismatch in node 04.

**Failure you will actually see**

The loader reports the parse error, or node 04 keeps its red strip
listing every missing resource and Test Work Flow refuses to Run.

**See also**

[15. Example Build of ICT Test Case](../15_example_ict.md), [16. Example Build of FCT Test Case](../16_example_fct.md).

### OP-03 — Configure the station equipment

**What it does**

Describe the rack once, in the station file, so instruments, console
channels and networking are configured in one place and survive a
package upgrade.

**Fields**

The Equipment page modules — instruments, fixture, console channels and
networking — plus the station identity.

**Pass / Fail / Error**

`Apply Save Station Config` writes `Station_Equipment_config.yaml`
atomically and the Event Log records the path. A failed write is a
platform ERROR and the page keeps its dirty state.

**Failure you will actually see**

The save button returns an error message; the station file is left
unchanged.

**See also**

[5. Equipment Page](../05_equipment.md), [7. Station Equipment](../07_station_equipment.md).

### OP-04 — Acquire the station capability

**What it does**

Pull the station's instrument identity, resource sizes, fixture type and
channels into node 04 so the plan can be diffed against what the rack
really provides.

**Fields**

`Check availability` in the node 04 `INSTRUMENTS` block (one read-only
status line for the enabled instruments) and `Refresh from Station` in
the node 04 header.

**Pass / Fail / Error**

`Refresh from Station` re-reads the station file and repaints the match
strip (fixture type, rail / clock counts, instrument capacity) plus the
red requirements strip when the rack cannot meet the plan. A passing
`Check availability` lists every enabled instrument as available; in
Virtual mode every instrument answers available. The check is advisory:
it does not enter `validate()` and does not block `Lock & Next`.

**Failure you will actually see**

An instrument that does not answer is listed as offline in the
`Check availability` line, and the red strip names every requirement
the rack cannot meet.

**See also**

[9. Yaml Build Page](../09_yaml_build.md), [7. Station Equipment](../07_station_equipment.md).

### OP-05 — Build the ICT test sequence

**What it does**

Author the in-circuit test sequence — R-GND, voltage and clock rows with
their limits — from the resources assigned on node 04. Import the rows
once, then adjust limits, nominal, timeout, order and Not test as needed.

**Fields**

Node 05 rows: `Timeout` and `Not tested` are edited inline; per-type
limits are edited in the row editor (`Min / Max (ohm)`, `Expected / Min /
Max (V)`, `Expected (kHz) / ppm / Min / Max (kHz)`; a legacy clock row that
stores `unit: Hz` shows `(Hz)` instead). The test point and
instrument channel are read-only from node 04. Frame rows (`Init
Instruments`, the power-on / power-off, `Reset Instruments`) cannot be
deleted, and moves are block-local.

**Pass / Fail / Error**

A measured value inside its range is a PASS; outside is a FAIL (the
board under test is faulty). A missing instrument or channel is an
ERROR on the platform side. A `Not tested` row is published disabled
and reports IGNORE - it never claims a PASS.

**Failure you will actually see**

`Delete step` refuses a frame row. `Lock & Next` is blocked when every
row is `Not tested`, a `R-GND` row sits after the power-on, a
`Power Voltage` / `Clock Hz` row sits before it, or a required block
has no row. `Reset to generated order` brings the node-04 rows back
and discards limits, timeouts, skips and order.

**See also**

[9. Yaml Build Page](../09_yaml_build.md), [21. ICT Step Types](21_ict_step_types.md).

### OP-06 — Build the FCT test sequence

**What it does**

Author the functional test order — console exchanges, message dialogs,
file transfers, flashing and RF checks — each row judged by the DUT's
own reply.

**Fields**

Node 06 table: `#`, `Step`, `Type`, `Channel`, `Stop on fail`, `Not
test`. Everything else lives in the selected-step editor: command /
pattern, per-stage timeouts, RF JSON, transfer paths, operator prompt,
and the read-only `Run variables` table.

**Pass / Fail / Error**

A console row passes when the expected keyword arrives inside its
capture timeout; unwanted evidence (`Expect fail`) is a FAIL, and a
Wait / Send / Capture timeout is a FAIL. Message dialogs follow the
Go / Stop and Yes / No verdict rules. A `Not test` row is published
disabled and reports IGNORE.

**Failure you will actually see**

The node refuses to lock for a Capture row without a judge, a duplicate
non-firmware name, a missing console channel, or a `{{name}}` token that
is not in `Run variables`.

**See also**

[9. Yaml Build Page](../09_yaml_build.md), [22. FCT Step Types](22_fct_step_types.md).

### OP-07 — Save the plan on node 07

**What it does**

Write the finished plan to the project YAML, and optionally export the
four-sheet MTK ICT workbook for review.

**Fields**

The `Release revision`, the `Release file:` path, and the
`YAML → MTK Excel` button. The footer button on this node reads
`Release` (`Re-release` once a release exists) - it is not one of the
01-06 lock buttons.

**Pass / Fail / Error**

The `Release` button validates, writes atomically, archives and reloads
on success. A failed write keeps the node open with the reason (platform
ERROR) — nothing is half-written.

**Failure you will actually see**

`Validation: <n> error(s)` with the findings listed, or
`Writing <name>: <reason>` / `Loading <name> back: <reason>`.

**See also**

[9. Yaml Build Page](../09_yaml_build.md), [15. Example Build of ICT Test Case](../15_example_ict.md).

### OP-08 — Run the test plan

**What it does**

Start the ICT / FCT run from Test Work Flow and watch each row move from
Pending to its verdict.

**Fields**

`Run` on the Test Work Flow page; the DUT power and any Go/Stop prompt
the run asks for.

**Pass / Fail / Error**

A row that meets its judge is a PASS; a DUT that fails its measurement
or reply is a FAIL. A channel or instrument that cannot be driven is an
ERROR.

**Failure you will actually see**

The Overall Result flips to FAIL or ERROR and the Event Log names the
first offending row.

**See also**

[4. Test Work Flow Page](../04_test_workflow.md), [10. Console](../10_console.md).

### OP-09 — Open a console channel

**What it does**

Connect a serial or SSH channel so you can watch the DUT and drive it by
hand before or during a run.

**Fields**

The channel row `Port` / `Host`, the serial / SSH parameters configured
under Equipment > Host PC (`Baud`, `DUT Host`, `Port`, `Username`), then
`Open`.

**Pass / Fail / Error**

A successful open logs `Connected <endpoint>`. An endpoint that cannot
be opened is an ERROR — the channel stays closed and the parameters
remain.

**Failure you will actually see**

The parameters dialog re-opens with no valid endpoint, or the log shows
`Channel not connected; data not sent.` when you try to send.

**See also**

[10. Console](../10_console.md), [7. Station Equipment](../07_station_equipment.md).

### OP-10 — Export the config workbook

**What it does**

Write the plan out of the tool for review, either the MTK ICT sheet or
the config workbook.

**Fields**

`YAML → MTK Excel` on node 07, or `File → Export Config Workbook…`.

**Pass / Fail / Error**

A successful export prints its own status line (`Exported: <path>
(N data rows)`). A plan with no ICT block disables the MTK export with
the reason shown.

**Failure you will actually see**

`no ICT block in this plan` on node 07, or the export button stays
disabled while validation reports findings.

**See also**

[9. Yaml Build Page](../09_yaml_build.md), [11. Reports & Logs](../11_reports_logs.md).

### OP-11 — Read the run report

**What it does**

Open the generated report and confirm every row's verdict, limits and
duration for the batch.

**Fields**

The report menu entries and the report folder chosen in the settings.

**Pass / Fail / Error**

A report that renders every row is a PASS of the documentation step; a
missing or unreadable report is a platform ERROR (nothing was written).

**Failure you will actually see**

The report is empty or a row is missing its verdict, pointing back to a
run that never finished.

**See also**

[11. Reports & Logs](../11_reports_logs.md), [4. Test Work Flow Page](../04_test_workflow.md).

### OP-12 — Audit the event log

**What it does**

Trace what the GUI did — saves, connects, verdicts and warnings — in one
timestamped stream.

**Fields**

The Event Log panel at the bottom of the main window and its right-click
`Copy` / `Clear` / `Save as…` menu.

**Pass / Fail / Error**

A complete log records every save and verdict. A silent failure (for
example a draft write that reported nothing) is the defect the audit is
meant to catch.

**Failure you will actually see**

A step you expected (a save, a connect, a verdict) is absent from the
log, so the audit cannot reconstruct it.

**See also**

[11. Reports & Logs](../11_reports_logs.md), [12. Audit & Security](../12_audit_security.md).
