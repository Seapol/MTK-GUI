# FAQ / Troubleshooting

> **Where this chapter sits:** the symptom-first index. It answers one problem
> per entry and links out to the chapter that owns the subject.
> **Read next:** [Tips & Troubleshooting](17_tips_and_troubleshooting.md) for
> habits that prevent these symptoms.

Every entry follows the same structure: **Symptom** → possible **Cause** →
**Fix** (step by step). The quoted texts are the strings the current build
shows in dialogs, the Event Log or a page status line.

## What is in here

| Question | Subject |
|---|---|
| Q1-Q3 | netlist parsing, instrument address, power-rail CSV |
| Q4-Q6 | console connections, keyring, the Run gates |
| Q7-Q10 | overall verdict, login and roles, permissions, station file |
| Q11-Q13 | Yaml Build locks, Release refusal, MTK ICT Sheet import |
| Q14-Q16 | run artefacts, Shopfloor light, slow Exit |
| Q17-Q19 | Event Log display level, stored credentials, firewall rules |

## Q1: node 02 reports "no nets found"

- **Symptom:** node 02 shows `Parse failed: ...` and the message
  `no nets found - the file has no recognizable netlist content (wrong file or
  unsupported format)`, or the longer variant that names the detected format
  and the first line.
- **Cause:** the file picked in node 01 is not a netlist this build can read -
  most often the SPF/PDF instead of the NET file, or an empty/truncated export.
- **Fix:**
  1. Re-open node 01 `Design Input` and browse to the **NET** file.
  2. Lock node 01 again, then re-parse on node 02.
  3. A file that is still rejected is not a supported NET/SPF section layout;
     re-export it from the schematic tool.

## Q2: an instrument has no Address in the project YAML

- **Symptom:** the run refuses to open the rack with
  `equipment.<key>: no 'Address' field in the project YAML`.
- **Cause:** the loaded project YAML carries that instrument's entry without an
  `Address` field (an old file, or the entry was never configured).
- **Fix:**
  1. Open the [Equipment](05_equipment.md) tab and press the instrument's
     `Config` button in the left `Hardware Configuration` list.
  2. Fill the `Address` field of the connection panel and apply the window.
  3. Press `Apply Save Station Config` on the action bar.
  4. Save the project again (`File > Save Yaml (current file)`, Supervisor) so
     the project's equipment snapshot carries the Address, then Run.
- **Note:** Virtual mode never opens a real rack, so a missing Address does not
  block a Virtual ICT run.

## Q3: no power-rails CSV log in the run folder

- **Symptom:** a finished run has the PDF and the MES CSV but no
  power-rails CSV log (`power_rails_*.csv`).
- **Cause:** there was nothing to capture - `power_rails_up_sequence` is empty
  (no rails allocated on node 04 / the DAQ popup lists no rails), or the run
  stopped before `DAQ AI End` closed the capture window.
- **Fix:**
  1. Open node 04 `Station Resources` and assign the rails to U2355A AI
     channels; the rail set feeds the DAQ popup (`ICT` tab > `DAQ`).
  2. Check that the ICT sequence still contains the `DAQ AI Start` /
     `DAQ AI End` pair around `Power On DUT`.
  3. Run again and look in the run's own evidence folder
     `projects\<PROJECT>\runs\<run-id>\` (the default reports root).
- **Note:** a Virtual capture is written with `_virtual` in the file name and is
  marked `VIRTUAL DATA (simulated)` in the report.

## Q4: a console tab will not connect

- **Symptom:** `Open` fails, or the Run is blocked with a console message.
- **Cause and fix:**
  1. **No port selected** - `Console Port Not Selected`: `Select a COM port for
     this SER tab first.` Pick the port in the tab's port list; the list is
     enumerated live and never stored in the station or project YAML.
  2. **Port busy** - `Serial Port Error`: `Could not open <port>. ... Another
     application may already own this port.` Close the other terminal and open
     the tab again.
  3. **SSH without a credential** - `SSH Credential`: `No SSH credential for
     <ref>.` Set the password in `Equipment > Console Configuration` (stored in
     the OS keyring) or export `MTK_CRED_...`.
  4. **Run gate** - `Console Not Connected`: the plan needs a serial or SSH
     channel and none is connected; connect one tab and press Run again.
- **Note:** Virtual mode simulates the serial connection; no hardware is
  required. See [Console](10_console.md) for the tab layout.

## Q5: "keyring unavailable"

- **Symptom:** a channel opens, but the console or Event Log shows
  `keyring unavailable - using environment fallback for <ref>`, or the open
  fails with `no credential for '<ref>' (keyring unavailable and MTK_CRED_<REF>
  not set)`.
- **Cause:** the OS keyring backend is unavailable (headless session, missing
  service) and no environment fallback is set.
- **Fix:**
  1. Export `MTK_CRED_<REF>` (uppercase, `-` becomes `_`) for each credential
     reference and restart the app.
  2. Or repair the OS keyring (Windows Credential Manager / macOS Keychain) and
     re-enter the password in the configuration dialog.
- **Warning:** there is no plaintext password file - the environment variable is
  the only fallback.

## Q6: the Run button refuses to start

- **Symptom:** a warning dialog appears instead of a run; the Event Log records
  `Run blocked: ...`.
- **Cause and fix by dialog title:**
  1. `No Test Project` - no YAML is loaded; use `File > Load Yaml`.
  2. `Plan Not Released` - the file is a Draft or a damaged release; release it
     on node 07 (see Q12).
  3. `No Available Tests` - ICT and FCT are both disabled in Overall Flow;
     enable at least one stage in the project YAML.
  4. `No Test Items` - both case tables are empty; add at least one test case.
  5. `Console Port Not Selected` / `Console Not Connected` - see Q4.
  6. `Instrument Rack` - `Cannot open the instrument rack: ... Check the
     Equipment page (port / address / power).`
  7. `Station Requirements` - the project and the station file disagree; the
     dialog lists every blocking `code: message` line.
  8. `Run Folder` - the evidence folder could not be created; check the reports
     root in `Settings > Report Folders…` and free space.
  9. `DUT Report Still Rendering` - the previous run's report is still being
     generated; wait and press Run again.
- **Note:** the full gate order is in
  [Test Work Flow](04_test_workflow.md).

## Q7: Overall shows IGNORE

- **Symptom:** the big verdict is `IGNORE` although rows ran.
- **Cause / meaning:** this is the designed verdict when a run is stopped and no
  item failed, or when the run only completed operations / `Not test` rows and
  judged no product test. A single `FAIL` always wins over Stop.
- **Fix:** no action needed. If you expected `PASS`, inspect the item list for
  the failing row; a run with no judgement is never promoted to `PASS`.

## Q8: Login fails, or the role must change

- **Symptom:** `Login Failed` with `Wrong supervisor password.`, or you need a
  different account without restarting.
- **Cause:** only the `Supervisor` account uses a password; `Operator` needs
  none. The password is source-owned and never shown in the UI.
- **Fix:**
  1. Re-enter the Supervisor password (case-sensitive).
  2. To change account, use `File > Switch Account…`; a running test blocks the
     switch with `Run Active`.
  3. A Supervisor → Operator switch closes the current project and logs
     `Account switched to Operator - current project closed`.
- **Note:** Virtual mode is reserved for the Supervisor; an Operator login is
  always `Real`.

## Q9: an Operator cannot change something

- **Symptom:** a `Permission` dialog says `Operator account cannot ...`, or a
  control is greyed out.
- **Cause:** operator rights are per key and default to off.
- **Fix:**
  1. The Supervisor opens `Settings > Operator Permissions…` and ticks the right
     (for example `Edit ICT test cases`, `Edit Yaml Build page`, `Save YAML`).
  2. The Operator logs in again (or the Supervisor re-applies the matrix).
  3. Retry the action.
- **Note:** connecting / disconnecting instruments is always allowed; there is
  no report-export permission - both roles can open the report folders. The key
  list is in [Audit & Security](12_audit_security.md).

## Q10: the station is read-only

- **Symptom:** the Event Log shows `Station config invalid: <reason>; Equipment
  is read-only and Run is disabled`; every `Config` button, `Auto Detect Host`
  and `Apply Save Station Config` is disabled and Run does nothing.
- **Cause:** `Station_Equipment_config.yaml` failed validation at startup
  (`schema_version`, `station.id`, `station.host`, `equipment` or duplicate
  console channel names).
- **Fix:**
  1. Open the station file named in the log and fix the reported field.
  2. Or delete the file - the next launch recreates the template
     (`Station config not found - created at <path>`).
  3. Restart the GUI. See [Station Equipment](07_station_equipment.md) for the
     file layout.

## Q11: a Yaml Build node cannot be edited

- **Symptom:** node 02-07 is read-only and shows
  `Lock <prerequisite> first to edit this step.`
- **Cause:** the wizard is a chain - a node opens for editing only after its
  prerequisite is locked.
- **Fix:**
  1. Lock the prerequisite named in the banner (padlock, or `Lock & Next`).
  2. If the padlock refuses, a `Module check` dialog lists the findings; fix
     them and lock again.
  3. Unlocking a node unlocks every later node with it.
- **Note:** node 07 has no padlock - its button is `Release`.

## Q12: Release is refused on node 07

- **Symptom:** the state line says `Not released - fix the findings`; a
  `Release check` dialog lists errors.
- **Cause:** not every required node is `VALID · LOCKED`, the plan version or
  file name is invalid, or an upstream node changed after it was locked.
- **Fix:**
  1. Fix the findings named in the dialog, then lock the node again.
  2. Set the release fields and press `Release`; the state line changes to
     `RELEASED · <file name>`.
  3. Test Work Flow still refuses a hand-renamed Draft - release it again.

## Q13: importing an MTK ICT Sheet is blocked

- **Symptom:** the Route C import (`File > Excel > Import MTK ICT Sheet
  (Route C)…`) refuses the workbook or the import stops before node 01.
- **Cause:** the workbook does not belong to this build's structure. Typical
  messages: `Sheet not found: <sheet>`, `MTK ICT sheet structure fingerprint is
  corrupt - re-export it from Node 07`, or `The sheet layout changed: expected
  ..., found .... A release sheet may only be edited in preset values and
  limits - re-export it from Node 07`.
- **Fix:**
  1. Re-export the sheet from node 07 of the project it belongs to.
  2. Edit only preset values and limits in the four sheets (`Info`, `R-GND`,
     `Voltage`, `Clock`); add or remove power nets in Yaml Build, never in the
     sheet.
  3. Import again and confirm the `Import ICT Workbook` warning: the import
     closes the current YAML and starts a new build from node 01.
- **Note:** importing never applies a workbook to the open model.

## Q14: no PDF or MES CSV after a run

- **Symptom:** a run finishes (or is stopped) and no new artifacts appear.
- **Cause:** the automatic report is written at the end of a run, for both
  roles; a stopped or crashed run can leave the folder without the PDF/CSV.
- **Fix:**
  1. Check the Event Log for the report line of that run.
  2. Open `Report > DUT Report` (`Ctrl+Shift+D`) and look in
     `projects\<PROJECT>\runs\<run-id>\` for `DUT_<verdict>_<...>.pdf` and
     `DUT_detail_<...>.csv`.
  3. If the folder is missing, check the reports root with
     `Settings > Report Folders…` and disk space, then run again.
- **Note:** the Event Log is not part of the report tree; see
  [Reports & Logs](11_reports_logs.md).

## Q15: What does the Shopfloor light mean?

- **Symptom:** the small lamp next to `Shopfloor:` changes colour.
- **Cause / meaning:** it mirrors the persisted SharePoint state. Grey = off or
  the first Session Check has not run yet; green = the last Session Check (or
  manual Test Connection / upload) succeeded; amber/yellow = a check failed and
  a randomized retry is scheduled, or an upload is in progress; red = the
  consecutive-failure threshold (`Red after`, default 3) was reached and
  automatic probing stopped. Hover the lamp for the exact reason.
- **Fix:** a manual `Test Connection`, `Sync Now` or `Pack & Upload Now` counts
  as a check - success turns the lamp green, resets the failure counter and
  resumes the background schedule. Otherwise re-sign in on page 1. Session
  Check thresholds live on page 2 (saved in the station config). Virtual mode
  uses the fake transport and never contacts the real site.

## Q16: File > Exit takes a few seconds

- **Symptom:** the window does not close immediately.
- **Cause:** an upload worker is still running. Exit waits up to three seconds
  for it, then stops it so the process can close.
- **Fix:** none needed - let it finish. Killing the process instead can leave a
  partial file on the share.

## Q17: the Event Log seems to miss lines

- **Symptom:** the log pane does not show every event, or the level entries are
  greyed out.
- **Cause:** `Settings > Event Log` has two display levels. `Simplified` hides
  routine detail; `Detailed` shows every entry. `Operator` accounts are always
  forced to `Simplified` (tooltip: `Operator accounts use the simplified event
  log`), and only a Supervisor can switch the level.
- **Fix:**
  1. As Supervisor, select `Settings > Event Log > Detailed`.
  2. Re-check the pane; the choice is persisted for the next login.
  3. For a past session, open `Report > Event Log Folder…` and read the session
     log file.

## Q18: a stored credential is asked for again

- **Symptom:** a console or equipment dialog asks for a password that was
  entered before.
- **Cause:** the OS keyring entry is gone or unreadable (another Windows user,
  a reset keyring, a rebuilt station), and no `MTK_CRED_*` fallback exists.
  Credentials are never written to the YAML - only the `credential_ref` is.
- **Fix:**
  1. Re-enter the password in the dialog (`Equipment > Console Configuration`
     for SSH channels); it is stored in the OS keyring.
  2. Or export `MTK_CRED_<REF>` for the reference before starting the app.
  3. Check the Event Log for the `keyring unavailable` warning and the reference
     name it names.

## Q19: Which Windows firewall rules does the FCT bench need?

The iperf3 throughput test needs the host-side server reachable from the DUT,
and some benches also ping the host. Add the rules once during bench setup.

**Method A - netsh (administrator PowerShell):**

```
netsh advfirewall firewall add rule name="MTK-FCT iperf3 5201 In" dir=in action=allow protocol=TCP localport=5201 profile=any
netsh advfirewall firewall add rule name="MTK-FCT ICMPv4 In" dir=in action=allow protocol=icmpv4:8,any profile=any
```

Both return `Ok` on success. The iperf3 server listens on TCP **5201**
(`mtkgui/engine/iperf_server.py`, `PORT = 5201`); the ICMP rule is only needed
when the DUT or AP must ping the host.

**Method B - Windows Defender Firewall GUI:**

Inbound rule -> Custom -> All programs -> Protocol TCP, local port 5201 for the
first rule; Protocol ICMPv4 / ICMP type 8 (echo request) for the second;
Profile = All.

**Verification (administrator PowerShell):**

```
netsh advfirewall firewall show rule name="MTK-FCT iperf3 5201 In"
netsh advfirewall firewall show rule name="MTK-FCT ICMPv4 In"
```

Expect `Enabled: Yes` and the protocol/port fields to match.

**Note:** an **unelevated** shell cannot add these rules - run an administrator
shell once during bench setup.

## Still stuck?

- Check [Test Work Flow](04_test_workflow.md) for the Run gates and
  [Reports & Logs](11_reports_logs.md) for the exact log/CSV locations.
- Check [Audit & Security](12_audit_security.md) for roles and credentials.
- Collect the Event Log lines around the failure and the files in the run folder
  `<reports root>\<PROJECT>\runs\<run-id>\` (default
  `projects\<PROJECT>\runs\<run-id>\`) and attach them to your support request.
