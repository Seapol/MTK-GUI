# Getting Started

> **Where this chapter sits:** nothing in the GUI opens it directly; read it
> once on a fresh machine, then jump to the page chapter you need.
> **Read next:** [Test Work Flow](04_test_workflow.md) for the run page,
> [Yaml Build](09_yaml_build.md) for authoring a project.

This chapter takes one machine from "nothing installed" to "first verdict on
screen", then covers the two settings you will touch on day one (themes and
window size) and where the session log goes.

## 1. Install and launch

1. Python 3.12-3.14 (Windows deployment baseline; verified on 3.12-3.14),
   then from the repository root:

       pip install -r requirements.txt

   (`PySide6`, `pyserial`, `paramiko`, `PyYAML`, `openpyxl`, `PyInstaller`,
   `keyring`, `pyvisa`, `bleak` - the full list with version floors lives in
   `requirements.txt`.)

2. Launch with `python main.py`, or start the packaged executable
   `MTK_GUI.exe` (see [Windows Build, Deployment and Station
   Rollout](18_windows_deployment.md)).

3. The application applies the theme saved from the previous session (Light on
   a fresh install) and immediately shows the login dialog. The GUI cannot be
   used without picking an account.

## 2. Log in

The login dialog is titled `MTK GUI - Login`, shows the brand logo, the
greeting `Welcome to MTK All-in-One GUI` and the GUI version.

![Login dialog](images/01_login.png)

Fields, fixed order top to bottom:

| Field | Values | Notes |
|---|---|---|
| **Account** | `Supervisor` / `Operator` | Supervisor needs the password; Operator ignores the password field |
| **Password** | masked | validated for Supervisor only |
| **Mode** | `Real` (green) / `Virtual` (purple) | starts greyed on Real; unlocks for Supervisor only |

Fixture type is not a login field: it is station-owned. Set `Fixture type`
(`ATE` / `Manual`) on the `Equipment` tab; see [Equipment Page](05_equipment.md).

The hint under the form restates the rules:

    Operator: no password needed.
    Supervisor: enter the account password.
    Mode switch unlocks for supervisor only.

How the Mode switch unlocks: it flips from greyed to active only while the
Account dropdown reads **Supervisor** *and* the correct password is in the
field. Any other combination forces the switch back to `Real`. An operator
account is locked on Real mode even if a previous supervisor left the switch
on Virtual.

Buttons:

- **Login** - the accent button; validates the supervisor password when
  needed and opens the main window with the chosen role and mode (the
  station's fixture type stays as configured on the `Equipment` tab).
- **Cancel** - hidden at first start (an account must be chosen); it appears
  when the dialog is reopened through `File > Switch Account…`.

The footer of the dialog shows the **Station ID** (the computer host name) and
**User** (the OS login name), both system-derived and never editable, plus
`©2026 NXP. All Rights Reserved.`

Wrong supervisor password: a `Login Failed` box appears with `Wrong supervisor
password.`, the password field is reselected, the dialog stays open.

## 3. First run, step by step

This is the shortest path that produces a real verdict. Where a step has its
own chapter, the chapter is the authority - this list only keeps the order.

1. **Decide the mode.** Hardware present and wired -> log in as Supervisor on
   `Real`. No hardware -> Supervisor on `Virtual` (ICT measurements are then
   simulated, including fault injection). FCT always needs real hardware.
2. **Check the station.** `Equipment` tab: the `Instruments` group lists
   `DAQ973A Mainframe` (holding 2x DAQM908A + DAQM907A), `U2355A` (DAQ) and
   `N5747A` (PSU). `Refresh` queries the connection; `Self-Test All` turns
   their row LEDs green when passed. In Virtual mode the simulated
   instruments connect themselves shortly after startup. Details:
   [Equipment Page](05_equipment.md).
3. **Load the project.** `File > Load Yaml…` (Ctrl+O) and pick a project YAML,
   e.g. `examples/ict_96624/S32N79-RDB-S_96624_EVT-Proto-1_HW-A_SW-A_rev-1.0.0.yaml`
   (other examples live under `examples/`). Without a project YAML, or with a
   Draft plan that has not been released in `Yaml Build` node 07, the run is
   blocked on purpose - that is a guard, not a bug.
4. **Read the plan you just loaded.** `Test Work Flow` tab: the long
   light-blue vertical tabs are `ICT` and `FCT`, and the active stage tab
   shows a moving light band while its sequence runs. The three top workspace
   tabs (`Test Work Flow`, `Equipment`, `Yaml Build`) share that light-blue
   palette and a fixed 220 px width. `Open DAQ Power Rails`
   inside ICT opens the power-rail waveform and `Open Console` inside FCT
   opens the serial / SSH consoles. The ICT table lists the steps and their
   limits, the FCT table the message checks, and `Overall Flow` shows which
   stages are enabled (`EN`, read-only from the YAML).
5. **Enter the serial number** in Product Information. `Serial Number` is the
   only field you type per unit (uppercase letters, digits and `-`);
   `Product Part#`, `Core ID`, `Batch#` and `700 HW Rev` come from the YAML
   and are read-only.
6. **Run.** F5, or **Run** in Run Control. The status-bar progress bar goes
   live and the Event Log narrates each phase.
7. **Read the result.** Overall Result carries the accumulated verdict
   (`Virtual PASS` / `Virtual FAIL` if virtualised ICT contributed), PASS /
   FAIL / Error lines are coloured in the Event Log, and
   `Report > DUT Report` (Ctrl+Shift+D) opens the `runs` root under the
   project report folder, where each run's PDF and MES CSV are written.

Creating a project from nothing instead of loading one: `Yaml Build` tab, the
seven nodes 01..07 in order, each node's `?` button opens its own page in this
guide - start at [steps/01 Design Input](steps/01_design_input.md).

**Warning:** in Manual fixture mode every fixture movement and hardware
operation is manual. The GUI shows the Manual Fixture notice and disables IO
resource automation, so make sure the fixture is in a safe state before a run.

## 4. Event Log

The bottom pane is the central activity record:

- One `YYYY-MM-DD HH:MM:SS` stamp per line; PASS green, FAIL red, Error
  orange, bold (fixed highlight colours).
- Auto-scrolls as lines arrive; `Settings > Event Log` switches between
  `Simplified` and `Detailed`. A Supervisor's choice is saved to
  `settings.json` (default `Detailed`); Operator accounts are fixed to
  `Simplified` and those menu entries are disabled.
- Right-click: `Copy` (selection, or the whole log when nothing is selected),
  `Clear` (clears the pane only), `Save as…`.
- Independently of the pane, each session appends to
  `<station root>/logs/event/event_<PROJECT>_<yyyyMMddTHHmmss>.log`, opened at
  startup and flushed line by line, so even a crash leaves the record on disk.
  The folder is deliberately outside the work directory, so a package upgrade
  never touches it. `Report > Event Log Folder…` opens it.

## 5. Themes

`View > GUI Theme` offers five application-wide themes: **Light**, **Dark**,
**Ocean**, **Forest**, **High Contrast**. The choice is persisted and restored
on the next start; the login dialog follows it too.

`View > Console Background Color…` opens a colour picker that changes only the
serial / SSH console background, then re-derives the console's own palette from
the colour you pick. There is no separate "reset" entry - picking black gives
the default console background back.

Theme switches change fonts and metrics; the window re-checks its minimum
height afterwards so the Event Log and status bar are never clipped.

## 6. Window geometry

- A window geometry (position and size) you set by hand is remembered and
  restored on the next start instead of the automatic fit.
- A restored size is clamped to the current screen, so geometry saved on a
  larger display never overflows a smaller one; the window is re-centred.
- With no saved geometry the window auto-fits the current screen: optimal
  size, centred, never oversized.
- Dialogs open centred on the screen where they appear; the login dialog
  always opens centred on the primary screen.

## 7. Credentials

SSH and console credentials for FCT channels are resolved through the
credential layer, in this order:

1. The OS keyring (service `mtk-gui`, account = credential ref).
2. The environment variable `MTK_CRED_<REF>` where `<REF>` is uppercased and
   `-` becomes `_` (ref `dut_ssh` -> `MTK_CRED_DUT_SSH`). When this fallback
   is used, the warning is shown in the affected console channel (or appended
   to the FCT channel error).
3. Neither available -> `CredentialUnavailable`: a manual SSH console stops
   with an `SSH Credential` dialog pointing to `Equipment > Console
   Configuration` and the environment variable; an FCT SSH channel may still
   try local SSH agent/keys and fails with a clear `ChannelClosed` reason if
   that also fails. Nothing is guessed.

Credentials are never written to plaintext files by the application. If the
keyring is unavailable (headless machine, missing backend), set the
`MTK_CRED_<REF>` variables instead.

## Related chapters

- [Menus Reference](03_menus.md) - every menu item and shortcut.
- [Test Work Flow](04_test_workflow.md) - the run page.
- [Audit & Security](12_audit_security.md) - who may do what.
- [FAQ / Troubleshooting](14_faq.md) - when a step above does not work.
