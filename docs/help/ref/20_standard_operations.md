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

Role (`Supervisor` / `Operator`), mode (`Virtual` / `Real`), and the
ATE / Manual fixture switch on the login form.

**Pass / Fail / Error**

A successful sign-in opens the main window with the selected role and
mode. A rejected sign-in is a platform ERROR (wrong password or an
account problem) — the DUT is not involved.

**Failure you will actually see**

The login form stays open with the reason, or the main window opens with
the Equipment page read-only because the station file could not be
loaded.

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

`Check availability` (per-instrument `*IDN?` and connection state) and
`Acquire configuration from Station` in the node 04 header.

**Pass / Fail / Error**

A passing acquire shows the green match strip. An instrument that does
not answer is shown as offline (platform ERROR), never silently dropped.

**Failure you will actually see**

`no reply · last try <time>` on an instrument row, and a red strip under
the match strip listing the missing items.

**See also**

[9. Yaml Build Page](../09_yaml_build.md), [7. Station Equipment](../07_station_equipment.md).

### OP-05 — Build the ICT test sequence

**What it does**

Author the in-circuit test sequence — R-GND, voltage and clock rows with
their limits — from the resources assigned on node 04. Import the rows
once, then adjust limits, nominal, timeout, order and Not test as needed.

**Fields**

Node 05 rows: nominal, limits (min / max), timeout and `Not test` per
row. The test point and instrument channel are read-only from node 04.
Control rows may be deleted or moved between blocks; measurement rows stay
in `OHM`, `DCV` or `CLK`.

**Pass / Fail / Error**

A measured value inside its range is a PASS; outside is a FAIL (the
board under test is faulty). A missing instrument or channel is an
ERROR on the platform side. A skipped row is reported as SKIPPED.

**Failure you will actually see**

`Import Nets` is grey when the table is not empty or node 04 has no
power net. `Lock & Next` is blocked when every row is marked `Not test`
and no executable step remains. A missing measurement row requires
`Clear Sequence`, then `Import Nets`.

**See also**

[9. Yaml Build Page](../09_yaml_build.md), [21. ICT Step Types](21_ict_step_types.md).

### OP-06 — Build the FCT test sequence

**What it does**

Author the functional test order — console exchanges, message dialogs,
file transfers, flashing and RF checks — each row judged by the DUT's
own reply.

**Fields**

Node 06 rows: `Name`, `Type`, `Channel`, `Command`, `Expect pass`,
`Expect fail`, `On fail`, `Timeout`, `Retries`.

**Pass / Fail / Error**

A console row passes when the expected keyword arrives; a reply without
it is a FAIL, no reply at all is an ERROR. Message dialogs follow the
Go/Stop and Yes/No verdict rules.

**Failure you will actually see**

The node refuses to lock for a row without a judge, a duplicate name or
an unknown dependency.

**See also**

[9. Yaml Build Page](../09_yaml_build.md), [22. FCT Operation](22_fct_operation.md).

### OP-07 — Save the plan on node 07

**What it does**

Write the finished plan to the project YAML, and optionally export the
four-sheet MTK ICT workbook for review.

**Fields**

The `Release revision`, the `Target file:` path, and the `YAML → MTK Excel`
button. The footer button on this node reads `Release` (`Re-release` once a
release exists) - it is not one of the 01-06 lock buttons.

**Pass / Fail / Error**

The `Release` button validates, writes atomically and reloads on success. A failed
write keeps the node open with the reason (platform ERROR) — nothing is
half-written.

**Failure you will actually see**

`Validation: <n> error(s)` with the findings listed, or
`Apply failed: <reason>`.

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

The channel row `Port` / `Host`, `Baud` / `Port` / `User`, then `Open`.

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
`Copy` / `Clear` / `Save as` menu.

**Pass / Fail / Error**

A complete log records every save and verdict. A silent failure (for
example a draft write that reported nothing) is the defect the audit is
meant to catch.

**Failure you will actually see**

A step you expected (a save, a connect, a verdict) is absent from the
log, so the audit cannot reconstruct it.

**See also**

[11. Reports & Logs](../11_reports_logs.md), [12. Audit & Security](../12_audit_security.md).
