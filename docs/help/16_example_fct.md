# Example Build of an FCT Test Case — FRDM-IMX93

> **Where this chapter sits:** a worked FCT-only example on the shipped
> FRDM-IMX93 plan. Read [Yaml Build](09_yaml_build.md) and
> [steps/06](steps/06_build_fct_sequence.md) first; every number below is counted
> from the shipped YAML.
> **Read next:** [22. FCT Step Types](ref/22_fct_step_types.md) for the
> console, transfer and RF step families used in the sequence.

This chapter is the step-by-step tutorial for the shipped **FCT** example:
**FRDM-IMX93** (NXP i.MX93 evaluation board, Core ID `96411`). FCT is a
*message test* — the GUI drives the DUT through its serial console, Wi-Fi /
Bluetooth interfaces and operator dialogs, and every step passes when the
expected message appears (for example `RF drivers loaded OK`,
`WIFI_CONNECTED_OK`, `Overall result: PASS`) or fails when an error message shows
up.

This project is **FCT-only**: the ICT stage is disabled and the board ships with
the FAT firmware already flashed, so the plan carries **no firmware-flash rows**
(`firmware.items` is empty and node 03 locks with no items). Every FCT row is a
serial / transfer / RF exchange whose verdict comes from the DUT's own reply.

**What you will do**

1. Load the shipped FRDM-IMX93 FCT plan (release 1.0.0).
2. Review the project scope on node 01 and the station resources on node 04.
3. Inspect the 43-row FCT sequence on node 06 and the DUT-side assets it calls.
4. Check node 07 and release the plan for a run.
5. Prepare the Console port, run on the bench, and read the result.

## Prerequisites

- The FRDM-IMX93 board is powered on and connected:
  - USB serial (CDC) to the host PC — the console appears as a COM port on
    Windows (for example `COM4`) or `/dev/cu.usbmodem...` on macOS.
  - Optional: Ethernet / Wi-Fi link between the DUT and the host for the
    throughput tests.
- Supervisor login (the Operator role cannot edit the Yaml Build wizard).
- A station whose instruments and peripherals are configured on the
  **Equipment** page before the first run.

## Step 1 — Load the project YAML

Open **File → Load Yaml…** and pick the shipped reference plan:

```text
examples\fct_frdm_imx93\FRDM-IMX93_96411_EVT-Proto-1_HW-Rev-A_SW-Rev-A_rev-1.0.0.yaml
```

The loader fills the model, the product metadata and the Overall Flow band in
one pass. Forty-three rows appear in **Test Work Flow**; the ICT stage stays
empty because this plan is FCT-only, and every row sits at **Pending** until you
run.

| Fact | Value |
|---|---|
| FCT rows | 43 (all enabled) |
| Step taxonomy | `category` + `type` on each row |
| Firmware flash rows | 0 (board ships pre-flashed) |
| ICT stage | disabled |
| FCT stage | enabled |
| Stop policy as shipped | *Stop if failure* **on**, *Stop if any R-GND short* **on** (the plan carries no override) |
| Release state | `kind: release`, `locked: true`, four nodes locked |

## Step 2 — Review the project scope (node 01)

Go to **Yaml Build** and open **01 - Design Input**. For this plan the product
identity is already filled for FRDM-IMX93 / Core ID `96411`, **Design Files for
ICT** is off and **Pre-Configure for FCT** is enabled with Linux board software
and the `/root/fct_assets` DUT asset root.

![Node 01 of the FCT-only example: identity filled, ICT disabled, FCT enabled](images/16_04_fct_design_input.png)

Confirm the identity and the FCT-only scope, then close the node dialog with
`Lock & Next →` if you changed nothing.

The seven-node flow has four required nodes and two skipped nodes for this
project:

| Node | State | Why |
|---|---|---|
| 01 Design Input | VALID · LOCKED | product info; ICT off, FCT on |
| 02 Parse nets for ICT | SKIPPED | ICT is disabled |
| 03 Firmware Config | VALID · LOCKED | no flash items, but the node is part of the FCT chain |
| 04 Station Resources | VALID · LOCKED | instruments, peripherals, channels |
| 05 Build ICT Test Sequence | SKIPPED | ICT is disabled |
| 06 Build FCT Test Sequence | VALID · LOCKED | the 43-row sequence |
| 07 Apply & Save | Release | four required nodes; `RELEASED · rev-1.0.0` |

Clicking a **SKIPPED** node opens it read-only (the import can still be
audited); it is out of scope for an FCT-only plan.

## Step 3 — Check the station resources (node 04)

Open **04 - Station Resources**. The left column groups the station into
`COMMON`, `ICT` and `FCT`; for this FCT-only plan the FCT group is the one the
sequence needs (`Console` and `networking`). Use **Check availability** to
confirm the host PC serial port and the RF peripherals are present, and use
**Open Equipment page** if you need to edit the station configuration.

Node 04 only assigns test resources. Per-row `Not tested` flags and the final
sequence order belong to node 06.

## Step 4 — Review the FCT sequence (node 06)

![Node 06 with the shipped 43-row FCT sequence](images/16_01_fct_sequence.png)

Open **06 Build FCT Test Sequence**. The left table shows the 43 rows as
`# / Step / Type / Channel / Stop on fail / Not test`; the right editor edits the
selected row. The table's `Type` column uses the friendly label (`Console
Serial`, `Serial Push`, `Wi-Fi Scan`, …), while the editor keeps the two-level
`Category` and `Type` fields (`Console` + `serial`, `Transfer` + `serial_put`,
`Wifi` + `scan`, …).

The 43 rows in order: the board boots, the RF drivers load, the full 26-row
FAT suite runs, and only then do the Wi-Fi and Bluetooth connection checks
follow:

| # | Category.type | Name | Channel |
|---|---|---|---|
| 1 | Operation.power_on | Power On DUT | — |
| 2 | Console.serial | Boot wait for prompt | ser1 |
| 3 | Console.serial | Acquire root shell | ser1 |
| 4 | Console.serial | Kernel check | ser1 |
| 5 | Console.serial | Prepare asset dir | ser1 |
| 6 | Transfer.serial_put | Deploy test assets to DUT | ser1 |
| 7 | Console.serial | Load RF drivers | ser1 |
| 8 | Console.serial | FAT: Root privilege | ser1 |
| 9 | Console.serial | FAT: Board/SoC detection | ser1 |
| 10 | Console.serial | FAT: Memory | ser1 |
| 11 | Console.serial | FAT: memtester DDR | ser1 |
| 12 | Console.serial | FAT: Storage (MMC/SD) | ser1 |
| 13 | Console.serial | FAT: Network interfaces | ser1 |
| 14 | Console.serial | FAT: Ethernet ports | ser1 |
| 15 | Console.serial | FAT: Ethernet throughput | ser1 |
| 16 | Console.serial | FAT: USB sysfs | ser1 |
| 17 | Console.serial | FAT: USB U-disk presence | ser1 |
| 18 | Console.serial | FAT: USB U-disk speed | ser1 |
| 19 | Console.serial | FAT: ALSA devices | ser1 |
| 20 | Console.serial | FAT: MQS playback | ser1 |
| 21 | Console.serial | FAT: PDM capture | ser1 |
| 22 | Console.serial | FAT: HDMI connector | ser1 |
| 23 | Console.serial | FAT: HDMI visual | ser1 |
| 24 | Console.serial | FAT: Wi-Fi | ser1 |
| 25 | Console.serial | FAT: Bluetooth | ser1 |
| 26 | Console.serial | FAT: I2C bus | ser1 |
| 27 | Console.serial | FAT: GPIO chips | ser1 |
| 28 | Console.serial | FAT: CAN | ser1 |
| 29 | Console.serial | FAT: UART | ser1 |
| 30 | Console.serial | FAT: Thermal | ser1 |
| 31 | Console.serial | FAT: LEDs | ser1 |
| 32 | Console.serial | FAT: diagnostics | ser1 |
| 33 | Console.serial | FAT: dmesg warning scan | ser1 |
| 34 | Console.serial | Wi-Fi connect | ser1 |
| 35 | Wifi.scan | Wi-Fi Scan / RSSI (DUT console) | ser1 |
| 36 | Wifi.ping | Wi-Fi Ping (Host->AP / DUT->AP / DUT->Host) | — |
| 37 | Wifi.iperf | Wi-Fi iPerf Throughput (iperf3) | ser1 |
| 38 | Console.serial | BT discoverable | ser1 |
| 39 | Bluetooth.rssi | Bluetooth RSSI | — |
| 40 | Console.serial | BT L2CAP ping | ser1 |
| 41 | Transfer.serial_pull | Pull FAT log | ser1 |
| 42 | Console.serial | Cleanup assets | ser1 |
| 43 | Operation.power_off | Power Off DUT | — |

Counted from the shipped file: 35 × `Console.serial`, 1 × `Transfer.serial_put`,
1 × `Transfer.serial_pull`, 1 each of `Wifi.scan` / `Wifi.ping` / `Wifi.iperf` /
`Bluetooth.rssi`, and `Operation.power_on` / `Operation.power_off`. 39 rows run
on `ser1`; the four without a channel are the power operations and the two RF
rows that use the host-side radio (Wi-Fi ping, Bluetooth RSSI).

The header actions are `Add Step`, `Import from Console capture`, `Delete`,
`Duplicate`, `Move up`, `Move down`, `Import Flash` and `Advanced…`. The step
editor on the right carries `Step name`, `Category`, `Type`, an optional
`Resource`, `Stop run on FAIL / ERROR`, `Skip this step (Not test)`, extra args
(JSON) and `Timeout`.

## Step 5 — The DUT-side assets

The FCT chain calls a small set of files that must exist on the DUT rootfs. They
are **project assets**: they live in the project folder's
`assets_FRDM-IMX93/`, and row 6 copies them onto the DUT before the rows that
run them. Local paths in the YAML are resolved **relative to the folder holding
the plan**, so keep the assets folder next to the `.yaml`.

The shipped serial deploy list has four entries:

| Host asset | DUT path |
|---|---|
| `assets_FRDM-IMX93/drivers/load_rf_drivers.sh` | `/root/fct_assets/drivers/load_rf_drivers.sh` |
| `assets_FRDM-IMX93/scripts/connect_wifi.sh` | `/root/fct_assets/scripts/connect_wifi.sh` |
| `assets_FRDM-IMX93/scripts/bt_adv.py` | `/root/fct_assets/scripts/bt_adv.py` |
| `assets_FRDM-IMX93/frdm_imx93_board_test.zip` | `/root/fct_assets/frdm_imx93_board_test.zip`, unzipped into `/root/fct_assets` |

Row 6 (`Deploy test assets to DUT`) pushes the same four files (including
`connect_wifi.sh`), so row 34's
`sh /root/fct_assets/scripts/connect_wifi.sh router` finds it on the DUT
without a manual copy. The shipped plan and script carry the placeholders
`YOUR_AP_SSID` / `YOUR_AP_PASSWORD` (and empty `AP_PROFILE_*` values in the
script asset); enter your own AP credentials on the Equipment page and in the
script asset before a real Wi-Fi run.

Row 5 (`Prepare asset dir`) wipes the target first
(`rm -rf /root/fct_assets && mkdir -p …`), so a re-run always starts from the
files the plan deploys — never from whatever the last session left on the
board. Every pushed file is size-verified; a short transfer logs
`staging size mismatch … restream slower` and re-sends at a lower rate instead
of failing.

Success markers the rows look for:

| Script / command | Pass marker |
|---|---|
| `load_rf_drivers.sh` | `RF drivers loaded OK` |
| `connect_wifi.sh router` | `WIFI_CONNECTED_OK` / `WIFI_CONNECT_FAIL` |
| FAT suite (`fat.py`) | `Overall result:` with the `Summary:` table parsed; fail marker `Overall result: FAIL` |

The `send` strings above come from the project YAML — keep each script's final
marker in sync with that row's capture pattern.

### The FAT block: one suite run, then 25 read-out rows

Rows 8–33 look like 26 test rows, but only **row 8 talks to the DUT**:

```text
cd /root/fct_assets/frdm_imx93_board_test &&
python3 -u fat.py --mqs-no-user-confirm --no-progress 2>&1 | tee -a /root/fat.log
```

Its `parse_summary` flag makes the executor parse the `Summary:` table the suite
prints at the end and cache it on the run context. Rows 9–33 have **no wait /
send / capture stage at all**: each carries a `fat_item` name (for example
`Board / SoC detection`, `memtester`, `MMC/eMMC/SD presence`) and picks its own
verdict out of that cached table.

Consequences worth knowing before you edit this block:

- A read-out row's `Result` uses the MTK vocabulary: `PASS`, `FAIL` or
  `IGNORE` (advisory `WARN`, `SKIP` and `INFO` items map to `IGNORE`; the
  Result column never shows `WARN`), and its cell shows the item's own duration
  — not the time the row took. Expanded FAT sub-items keep `INFO` as an
  informational row and fold `WARN` / `SKIP` to `IGNORE`.
- Names are compared **whitespace- and case-insensitively**
  (`Board/SoC detection` matches `Board / SoC detection`), and a row may carry
  several comma-separated names when one row covers several items
  (`MMC/eMMC/SD presence,MMC/eMMC/SD read/write speed`).
- If none of a row's names is in the parsed table, the row reports
  `fat.py Summary has none of: <name>`. That is the symptom to look at first
  when the DUT's own log clearly shows the item: the row's `fat_item` spelling
  and the suite's Summary label have drifted apart, which happens as soon as
  someone edits one side and not the other.
- The suite writes `/root/fat.log` with `tee -a`, and row 41
  (`Transfer.serial_pull`) pulls that file into the run folder before row 42
  deletes the deployment.

The rows call the interpreter explicitly (`sh …` / `bash …`), which only needs
**read** permission on the file: no execute bit is required, so a serial push
never has to preserve file modes. Do **not** add `chmod +x` rows — they cost a
serial round-trip and hide the real question (whether the file arrived intact).

## Step 6 — Release and export for review

1. **File → Save Yaml As… (current file)** — save your working copy; this
   writes a draft, not a release.
2. **Yaml Build node 07** — check `4 / 4 required nodes valid + locked` and press
   `Release`. Only the release file may be run; Test Work Flow refuses a draft
   with `This YAML is a Draft, not a release.`
3. For review, export the configuration from **File → Excel → Export Config
   Workbook…** and hand it to the design engineer together with the DUT script
   list.
4. Iterate on capture patterns until the plan is approved, then raise the
   `Release revision` on node 07 and release again - there is no separate
   `Final` publish step.

## Step 7 — Prepare the serial Console port and bench

The console port is **runtime-only**. `console[].params.port` in the YAML and
`console:` in the station file are informational; `open_channel()` reads the port
from the SER tab's live port list. Leave the tab unset and **Open** refuses with
*Console Port Not Selected*; with a port set, the tab shows `COM4 @ 115200`.

1. In **Test Work Flow ▸ Console**, select the **SER1** tab (the plan uses
   `ser1` for every serial row).
2. Pick the DUT's COM port from the `Port:` dropdown (enumerated live —
   hot-plug and press **Refresh** if the board was connected after the GUI
   started).
3. Press **Open**. The tab shows the port and the traffic counters move.
4. For repeated board swaps, tick **Auto open/close Selected port** in the
   Console header. The selected COM port is remembered across restarts; each
   **Run** opens it automatically and each finished run closes it so the board
   can be swapped. If the COM number changed, MTK stops the run with
   **Selected COM Port Not Available** and asks you to pick the port again.

![Console pane with SER1 selected and the Auto open/close Selected port checkbox](images/12_console.png)

### Host iperf3 server (row 37)

The throughput test needs an iperf3 server on the Host PC. The plan leaves the
server address empty, so the host IP comes from the station; start the server
before the run:

```text
iperf3.exe -s -D
```

- The server port (5201) must be allowed inbound by Windows Defender Firewall
  (see [FAQ](14_faq.md), Q19).
- The host runner kills the process after its timeout, so a long-running server
  must be detached (`-D`) — never foreground.

### Boot-wait needs a real boot, not a live login prompt

Row 2 (`Boot wait for prompt`) waits up to 60 s for `imx93frdm login:` and sends
nothing. On an already-booted DUT it waits out its budget and fails.

Do what the operator does on the bench:

1. Log in as `root` on the SER1 tab (this board accepts a passwordless root
   login).
2. Type `reboot` and let the board go down.
3. Press **Run** while the board is still booting. Row 1's GO gate asks for a
   confirmation; answer **GO**. Row 2 then sees the real `imx93frdm login:` line
   at the end of the boot log and passes.

### Serial pull of the FAT log (row 41)

`Transfer.serial_pull` pulls `/root/fat.log` into the run folder over the serial
channel, then deletes the remote copy. Without the DUT serial console bound, the
row is an ERROR — it never falls back to Wi-Fi.

## Step 8 — Run and read the result

1. Open **Test Work Flow** and confirm the FCT tab is enabled and the plan is
   loaded (43 rows, `Pending`).
2. Press **Run**. Confirm any operator dialog (for example row 1's power-on GO
   prompt) and watch the Console tab — every message row logs its wait / send /
   capture exchange.
3. When the run ends, read the **Result** column for each row and the Summary
   strip at the bottom. A row reports `PASS` when its capture pattern matched,
   `FAIL` when the wait timed out or a fail keyword fired, and `IGNORE` for a
   read-out row whose FAT item is advisory.
4. Open the DUT report from the Report menu or `Report` button; the PDF keeps
   the full log excerpt with PASS / FAIL highlights when the log is too long.

The two screenshots below are from a real Windows bench run of the shipped
reordered plan on the earlier four-tab UI (2026-12-19, before the current
two-tab layout). They are kept as historical bench evidence and show what a
finished run looks like: the FAT rows, the Wi-Fi / Bluetooth rows and the final
**Overall Result PASS**.

![Historical Windows bench capture: completed run overall PASS and the FAT / RF tail rows](images/16_02_fct_run_finished.png)

![Historical Windows bench capture: same run scrolled to rows 1-20 showing boot, preparation, FAT and RF rows](images/16_03_fct_case_list_top.png)

## Step 9 — The gates in front of Run (and Continue Run)

`Run` is a gated button, and every gate has its own dialog. They fire in this
order, so the first one you see is the one that is actually blocking:

| Order | What you see | What it means | What to do |
|---|---|---|---|
| 1 | *Station Requirements* | a plan row needs a station resource (channel, port, instrument) that the station does not declare | fix the station file or the row's channel |
| 2 | *DUT Report Still Rendering* | the previous run's report is still writing | wait for it to finish |
| 3 | *No Test Project* — "No YAML file is loaded" | the workflow page holds no plan | **File ▸ Load Yaml…** the same plan |
| 4 | *Plan Not Released* | the YAML is a Draft or an unlocked release | **Yaml Build · 07** → lock the required nodes → **Release** |
| 5 | *No Available Tests* | both stages are disabled in Overall Flow | enable the stage you want to run |
| 6 | *No Test Items* | both case tables are empty | load a plan with rows |
| 7 | *Console Port Not Selected* | a used SER tab has no runtime port | pick the port (Step 7) |
| 8 | *Console Not Connected* | the plan needs a serial / SSH channel and none is connected | connect the tab |
| 9 | *Instrument Rack* | the real rack cannot open an instrument | check the Equipment page (port / address / power) |
| 10 | serial scan prompt (Operator) or a DUMMY serial (Supervisor) | the Serial Number field is empty | scan or type the DUT serial; a Supervisor run continues with a dummy serial |
| 11 | *Run Folder* | the evidence folder cannot be created | check `Settings > Report Folders…` and disk space |

Gate 3 is the one people hit after an interruption, and only four actions empty
`project_path` — an aborted run, *Stop* and the report render never do:

- **File ▸ Close Yaml** (the confirm dialog);
- loading another plan, which auto-closes the previous one first;
- switching the account from Supervisor to Operator, which closes the project
  and logs `Account switched to Operator - current project closed`;
- **Import ICT Workbook**, which also resets to the factory state.

If none of those happened and you still get gate 3, the plan file failed to
load — check the *Event Log* for the load error before re-loading.

## Summary — the FCT build loop

- Load the YAML → review node 01 scope and node 04 resources → check the
  43-row FCT sequence (prepare → FAT suite → Wi-Fi / Bluetooth → pull log and
  clean up) → let row 6 deploy the DUT assets → rebuild the DUT state (reboot)
  → run → read the Summary verdicts.
- FCT passes on **message evidence**: every row needs its capture pattern
  (`RF drivers loaded OK`, `WIFI_CONNECTED_OK`, `Overall result: PASS`). Keep the
  DUT scripts and their output markers in sync with the YAML captures.
- This FRDM-IMX93 plan has **no firmware-flash stage** — the board ships
  pre-flashed, so node 03 locks with an empty item list and the sequence has no
  flash row.
