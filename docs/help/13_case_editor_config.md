# Case Editor & Configuration

> **Where this chapter sits:** a map, not a page - where test cases are edited and
> where each configuration value lives in the current GUI. The standalone
> `cases` / `case_io` / `config` editors are not part of the main window.
> **Read next:** [Yaml Build](09_yaml_build.md) for the guided path that writes
> the project YAML, [Audit & Security](12_audit_security.md) for who may edit.

## Where test cases are edited

| What you want to change | Where |
|---|---|
| ICT rows: add, delete, reorder, per-row `Timeout`, `Not tested`, limits | Yaml Build node 05 `Build ICT Test Sequence` → `Build ICT Test Work Flow Sequence` |
| FCT rows: add, delete, reorder, duplicate, flash rows | Yaml Build node 06 `Build FCT Test Sequence` |
| FCT rows from an observed console session | node 06 → `Import from Console capture` (batches created in the Console popup, FCT tab > Console) |
| One ICT / FCT step's parameters | open the sequence dialog, double-click the step (`Edit <step name>`) |
| Enable / disable a row | the `EN` checkbox in the Test Work Flow table (ICT / FCT) |
| Node comment, breakpoint, forced-FAIL bench check | right-click a row in the Test Work Flow table |

Details:

- The `Build ICT Test Work Flow Sequence` dialog offers `Add test`,
  `Delete step`, `Move Up`, `Move Down` and `Reset to generated order`; its
  table carries the per-row `Timeout` and `Not tested` flags. `Ok` writes the
  whole editor state (steps, enables, waits, timeouts) back to the page in one
  go.
- The `Build FCT Test Work Flow Sequence` dialog offers `Add Step`, `Delete`,
  `Duplicate`, `Move up`, `Move down`, `Import from Console capture` and
  `Import Flash`.
- On the Test Work Flow page the row context menu carries `Breakpoint`,
  `Simulate FAIL on next run` (measurement rows), `Edit comment...` and
  `Edit sequence...`; double-clicking a table **floats** it into its own
  window instead of editing.
- `Not test` is a plan flag (node 05) - the runtime `Not test` state on the Test
  Work Flow page is temporary and never written back to the YAML.
- The console capture flow (Annotate / Record, right-click `Mark`, `Generate`)
  is described in [Console](10_console.md#capture-fct-steps-from-the-console).

### Step by step: change one ICT limit

1. `Yaml Build` tab → node 05 `Build ICT Test Sequence` → open the sequence
   dialog (or right-click the row on Test Work Flow and `Edit sequence...`).
2. Double-click the step, edit `Min` / `Max` (or leave one side empty), confirm.
3. `Ok` in the sequence dialog; lock node 05 again.
4. Release from node 07 and load the released file - a run only uses a
   release ([Yaml Build](09_yaml_build.md)).

## Where configuration lives

| Setting | Where it is edited | Stored in |
|---|---|---|
| Instrument interface / address / parameters | Equipment page → `Instruments` → `Config` | `Station_Equipment_config.yaml` |
| Console framing + SSH DUT host / user | Equipment page → `Console Configuration` | `Station_Equipment_config.yaml` (password in the OS keyring) |
| Host PC network / Wi-Fi / Bluetooth, Router | Equipment page → `Peripherals` entries | `Station_Equipment_config.yaml` |
| Fixture type (`ATE` / `Manual`) | Equipment page → `Fixture type:` | `Station_Equipment_config.yaml` |
| Reports root and DUT folder name | `Settings > Report Folders…` | `config/report_paths.json` |
| Serial Number format rule | `Settings > Serial Number Format Check...` | session (re-entered after a restart) |
| Event Log display level | `Settings > Event Log` | saved per role, restored on the next login |
| Virtual fault injection | `Settings > Virtual Fault Injection...` (Supervisor + Virtual) | `config/virtual_fault.json` |
| Operator rights | `Settings > Operator Permissions…` | `config/permissions.json` |
| Product identity, batch, HW / SW version | Yaml Build node 01 `Design Input` | released project YAML |
| ICT / FCT rows, resource allocation | Yaml Build nodes 04-06 | released project YAML |

Rules that hold everywhere:

- **One writer per file.** The Equipment page's `Apply Save Station Config` is
  the only writer of the station file; node 07's `Release` is the only writer of
  a runnable project YAML.
- **Project identity is YAML-driven.** `Product Part#`, `Core ID`, `Batch#` and
  `700 HW Rev` are read-only on the Test Work Flow page for every role.
- **Credentials never enter a file.** Only a `credential_ref` is stored
  ([Audit & Security](12_audit_security.md#credentials-and-the-keyring)).
- **No second editor.** Hand-editing the released YAML is not supported: change
  the model in Yaml Build and release again.

### Step by step: change a station setting

1. `Equipment` tab → press `Config` on the entry (a diagram click opens
   read-only `Hardware Info`).
2. Edit the fields, apply the window (`OK`, or `Close` in an instrument window).
3. Press `Apply Save Station Config`; the Event Log reports the save.
4. Restart the GUI to confirm the restored value (the startup line names the
   station and instrument count).

## Related chapters

- [Yaml Build](09_yaml_build.md) - the guided path that writes the project
  YAML, and the release gate that decides when it may be run.
- [Equipment Page](05_equipment.md) - the editor for the station file.
- [Reports & Logs](11_reports_logs.md) - where the results of these cases end up.
- [Audit & Security](12_audit_security.md) - who may edit cases or configuration.
