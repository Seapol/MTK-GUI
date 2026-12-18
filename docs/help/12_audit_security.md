# Audit & Security

> **Where this chapter sits:** the role model behind every guarded control in
> the GUI - who may do what, where the record of a session lands, and how
> credentials are kept out of the YAML.
> **Read next:** [Reports & Logs](11_reports_logs.md) for the reports the
> session record covers, [Case Editor & Config](13_case_editor_config.md) for
> the settings the permissions guard.

Two roles, enforced by the GUI-layer permission gate:

- **Supervisor**: full access; may switch to Virtual; grants Operator
  permissions (`Settings > Operator Permissions…`).
- **Operator**: no password; permissions default-deny; Product Information
  read-only; Real mode only.

## Signing in and switching accounts

The login dialog is `Account` → `Password` → `Mode` → `Login`:

- `Supervisor` needs the Supervisor password; `Operator` needs none.
- `Mode` is a Real / Virtual switch, and **Virtual is Supervisor-only** - an
  Operator account always logs in to Real mode.
- The station fixture type (`ATE` / `Manual`) is **not** part of the login: it
  is a station setting on the Equipment page
  ([Equipment Page](05_equipment.md)).
- `File > Switch Account…` reopens the dialog without restarting the GUI. A
  Supervisor password is re-checked; a Supervisor → Operator switch closes the
  current project so an unpublished draft never stays reachable under an
  Operator account. The switch is refused while a run is active.

## Permission keys

`Settings > Operator Permissions…` (Supervisor only) is the matrix; it is saved
to `config/permissions.json` and re-read on the next login.

| Key | Grants |
|---|---|
| `save_yaml` | Save Yaml / Save Yaml As… |
| `edit_yaml_build` | edit the Yaml Build page, Close Yaml and the Excel imports |
| `edit_ict` | edit ICT test cases, node comments and the sequence |
| `edit_fct` | edit FCT test cases, node comments and the sequence |
| `edit_run_control` | edit Long Run / Interval |
| `edit_serial_params` | open the Console Configuration dialog |
| `manage_channels` | add / remove console channels |
| `equipment_config` | open the Equipment page configuration windows |
| `sn_format_check` | edit the Serial Number Format Check rule |
| `run_policy_stop_failure` | toggle `Stop if failure` |
| `run_policy_stop_short` | toggle `Stop if any R-GND short` |
| `run_policy_auto_sn` | toggle Auto-SN |

Two rules keep the model predictable:

- **Default-deny**: every key starts `false`; only what the Supervisor ticks is
  granted, and an Operator with no grants can still run, watch the console and
  read the results.
- **Loaded at login**: a running Operator session keeps its matrix until the
  next login, so a downgrade never changes a run in flight.

`toggle_stages` still appears in the matrix as a legacy label, but **nothing
consumes it any more**: the Overall Flow `EN` state is read-only from the
project YAML for every role, so the switch cannot change a stage.

The permission gate is enforced at the entry points - greyed `Config` buttons,
the `Permission` dialog on `File > Close Yaml`, read-only product fields,
hidden Yaml Build tab - not in the engine.

## Where the record lives

The main window keeps no separate audit database; the evidence of a session is
spread over three reachable places:

| Record | Location | Content |
|---|---|---|
| Session Event Log | `<station root>/logs/event/event_<PROJECT>_<ts>.log` | every Event Log line of the session (start, logins, run steps, verdicts, errors), independent of the display level |
| Released plan | the release YAML from node 07 | `plan.kind: release`, `locked`, `core_id`, `part_number`, `built_with`, `released_at`, `nodes_locked` - the traceable record of what was approved to run |
| Permission matrix | `config/permissions.json` | which rights an Operator account holds |

The Event Log pane shows `Simplified` (the default for Operators) or
`Detailed`; the file always receives every line.

## Credentials and the keyring

- SSH / DUT passwords are stored in the **OS keyring** (macOS Keychain /
  Windows Credential Manager) under service `mtk-gui`; the YAML and the station
  file keep only a `credential_ref`, never the secret.
- Lookup order for one reference:
  1. OS keyring;
  2. environment variable `MTK_CRED_<REF>` (upper-cased, `-` becomes `_`) -
     a fallback only, returned **with a warning** that the caller must surface
     (Event Log line and the channel dialog);
  3. neither → `CredentialUnavailable` and the channel open fails with the
     reason; nothing is guessed.
- Plaintext storage is never used. If the keyring backend is unavailable the
  GUI says so instead of silently degrading.
- `set_credential` writes through the keyring; when the keyring refuses, the
  message tells you to set the environment variable instead.

### Step-by-step: store a DUT login credential

1. Open `Equipment > Host PC > Console Configuration` and fill the `SSH1`
   `DUT Host` / `Username`; leave the password field for step 2.
2. Type the password once and press `OK` - it goes into the OS keyring, the
   entry keeps only its `credential_ref` (`station_ssh_ssh1`).
3. Connect from the `SSH1` console tab; if a warning mentions the environment
   fallback, fix the keyring or set `MTK_CRED_<REF>` before the next start.
4. Rotate by re-entering the secret (the keyring value is overwritten; the
   reference stays the same).

## Virtual mode and the session notices

- Virtual mode is Supervisor-only and only virtualises the ICT instrument
  measurements; FCT always runs against real hardware. One notice per Virtual
  login records this in the Event Log.
- `Settings > Virtual Fault Injection…` is reachable only as Supervisor in
  Virtual mode; the ratios are stored in `config/virtual_fault.json`.

## Symptom → Cause → Fix

- **Symptom:** an Operator cannot open a configuration window.
  - **Cause:** `equipment_config` is not granted (default-deny).
  - **Fix:** Supervisor grants it in `Settings > Operator Permissions…`; the
    Operator logs in again.
- **Symptom:** `File > Close Yaml` answers with a `Permission` dialog.
  - **Cause:** the account lacks `edit_yaml_build`; the entry stays enabled on
    purpose and refuses on click.
  - **Fix:** grant `edit_yaml_build`, or close the project as Supervisor.
- **Symptom:** a granted permission does not take effect.
  - **Cause:** permissions load at login.
  - **Fix:** log the Operator account in again.
- **Symptom:** `keyring unavailable` warning while connecting SSH.
  - **Cause:** no usable OS keyring backend (headless box, missing service).
  - **Fix:** set `MTK_CRED_<REF>` for every referenced credential, or restore
    the keyring service.
- **Symptom:** `CredentialUnavailable` for a DUT login.
  - **Cause:** no keyring entry and no environment variable for that ref.
  - **Fix:** re-enter the password in `Console Configuration`, or export the
    variable before starting the GUI.
- **Symptom:** the Operator cannot switch to Virtual mode.
  - **Cause:** Virtual is Supervisor-only by design.
  - **Fix:** log in as Supervisor for demo / virtual runs.

## Related chapters

- [Reports & Logs](11_reports_logs.md) - the run folders and the Event Log the
  session record follows.
- [Case Editor & Config](13_case_editor_config.md) - where the guarded settings
  live.
- [FAQ](14_faq.md) - the keyring and Run-blocked quick fixes.
