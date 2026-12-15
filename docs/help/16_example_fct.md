# Example Build of an FCT Test Case — FRDM-IMX93 (rev 1.3.2)

> **Where this chapter sits:** a worked FCT-only example on the shipped
> FRDM-IMX93 plan. Read [Yaml Build](09_yaml_build.md) and
> [steps/06](steps/06_build_fct_sequence.md) first; every number below is counted
> from the shipped YAML.
> **Read next:** [FCT Console](ref/23_fct_console.md) for the console step family
> used by 35 of the rows.

This chapter walks you end-to-end through the shipped **FCT** example
product: **FRDM-IMX93** (NXP i.MX93 evaluation board). FCT is a *message
test* — the GUI drives the DUT through its serial console, Wi-Fi /
Bluetooth interfaces and operator dialogs, and every step passes when the
expected message appears (for example `RF drivers loaded OK`,
`WIFI_CONNECTED_OK`, `Overall result: PASS`) or fails when an error
message shows up.

This project is **FCT-only**: the ICT stage is disabled and the board
ships with the FAT firmware already flashed, so the plan carries **no
firmware-flash rows**. Every FCT row is a serial / transfer / RF exchange
whose verdict comes from the DUT's own reply.

**Goal of this tutorial**

- Load the shipped FRDM-IMX93 FCT plan (rev 1.3.2).
- Walk through the 7 nodes of the **Yaml Build** wizard.
- Understand the 41-row FCT sequence and the DUT-side scripts it calls.
- Run it on the bench and export the plan / report for review.

## Prerequisites

- The FRDM-IMX93 board is powered on and connected:
  - USB serial (CDC) to the host PC — the console appears as a COM port
    on Windows (for example `COM4`) or `/dev/cu.usbmodem...` on macOS.
  - Optional: Ethernet / Wi-Fi link between the DUT and the host for the
    file copy and the throughput tests.
- Supervisor login (the Operator role cannot edit the Yaml Build wizard).
- A station whose instruments and peripherals are configured on the
  **Equipment** page before the first run.

## Step 1 — Load the project YAML

Open **File → Load Yaml…** and pick the shipped reference plan:

```text
examples\fct_frdm_imx93\FRDM-IMX93_i.MX93_EVT-(Proto-1)_rev_1.3.2.yaml
```

The loader fills the model, the product metadata and the Overall Flow band
in one pass. Forty-three rows appear in **Test Work Flow**; the ICT stage
stays empty because this plan is FCT-only, and every row sits at
**Pending** until you run.

| Fact | Value |
|---|---|
| FCT rows | 43 (all enabled) |
| Step taxonomy | M160 `category` + `type` |
| Firmware flash rows | 0 (board ships pre-flashed) |
| ICT stage | disabled |
| FCT stage | enabled |

## Step 2 — Open the 7-node Yaml Build wizard

Go to **Yaml Build**. The flow shows seven nodes; for this plan five are
**Completed** and two are **Unused**:

| Node | State | Why |
|---|---|---|
| 01 Design Input | Completed | product info + FCT test types |
| 02 Parse nets for ICT | Unused | ICT is disabled |
| 03 Firmware Config | Completed | FAT / OOBE both disabled (no flash) |
| 04 Station Resources | Completed | instruments + peripherals |
| 05 Build ICT Test Sequence | Unused | ICT is disabled |
| 06 Build FCT Test Sequence | Completed | the 41-row sequence |
| 07 Apply & Save | Completed | validation OK, draft/final files |

Clicking an **Unused** node does not open a dialog — the step is out of
scope for an FCT-only plan, and that is the expected behaviour.

## Step 3 — Review the FCT sequence (node 06)

![Node 06 with the shipped FCT sequence](images/16_01_fct_sequence.png)

Open **06 Build FCT Test Sequence**. The left table shows the 43 rows as
`# / Name / Type / Channel / Timeout / Retries`; the right editor edits the
selected row. The `Type` column uses the M160 two-level vocabulary
(`category.type`), so a serial exchange is `Console.serial`, a file copy is
`Transfer.serial_put`, and a radio check is `Wifi.scan`.

The 43 rows in order:

| # | category.type | Name |
|---|---|---|
| 1 | Operation.power_on | Power On DUT |
| 2 | Console.serial | Boot wait for prompt |
| 3 | Console.serial | Acquire root shell |
| 4 | Console.serial | Kernel check |
| 5 | Console.serial | Prepare asset dir |
| 6 | Transfer.serial_put | Deploy test assets to DUT |
| 7 | Console.serial | Load RF drivers |
| 8 | Console.serial | Wi-Fi connect |
| 9 | Wifi.scan | Wi-Fi Scan / RSSI (DUT console) |
| 10 | Wifi.ping | Wi-Fi Ping (Host->AP / DUT->AP / DUT->Host) |
| 11 | Wifi.iperf | Wi-Fi iPerf Throughput (iperf3) |
| 12 | Console.serial | BT discoverable |
| 13 | Bluetooth.rssi | BT host RSSI |
| 14 | Console.serial | BT L2CAP ping |
| 15–40 | Console.serial | FAT functional block (26 rows, one `[PASS]` / `[FAIL]` per row) |
| 41 | Transfer.serial_pull | Pull FAT log |
| 42 | Console.serial | Cleanup assets |
| 43 | Operation.power_off | Power Off DUT |

Counted from the shipped file: 35 × `Console.serial`, 1 × `Transfer.serial_put`,
1 × `Transfer.serial_pull`, 1 each of `Wifi.scan` / `Wifi.ping` / `Wifi.iperf` /
`Bluetooth.rssi`, and `Operation.power_on` / `Operation.power_off`.

The **Add Step** menu lists the seven FCT categories — Operation, Console,
Message, Transfer, ExternalGui, Wifi, Bluetooth — each with its FCT
sub-types. Measurement (R-GND / voltage / clock) and the ICT-only
operations are not offered here because they belong to the ICT builder.

## Step 4 — The DUT-side assets

The FCT chain calls a small set of files that must exist on the DUT
rootfs. They are **project assets**: they live in the project's
`assets_FRDM-IMX93/` folder and the `Transfer.serial_put` row (row 6)
copies them onto the DUT before the row that runs them. Nothing is
pre-installed on a production DUT.

The shipped deploy list:

| Host asset | DUT path |
|---|---|
| `assets_FRDM-IMX93/drivers/load_rf_drivers.sh` | `/root/fct_assets/drivers/load_rf_drivers.sh` |
| `assets_FRDM-IMX93/frdm_imx93_board_test.zip` | unzipped into `/root/fct_assets` |

`connect_wifi.sh` is **not** in the deploy list: the Wi-Fi row calls
`/root/connect_wifi.sh`, so that script must already ship on the DUT image. Add
it to `serial_deploy_files` if your image does not carry it.

Success markers the rows look for:

| Script / command | Pass marker |
|---|---|
| `load_rf_drivers.sh` | `RF drivers loaded OK` (with `BT_AUDIO_READY`) |
| `connect_wifi.sh router` | `WIFI_CONNECTED_OK` / `WIFI_CONNECT_FAIL` |
| FAT block (`fat.py`) | `Overall result: PASS` / `Overall result: FAIL` |

The `send` strings above come from the project YAML — keep each script's
final marker in sync with that row's capture pattern. Every script prints
exactly one OK line on success and one FAIL line on failure, so the capture
pattern is unambiguous.

### One `--only-tests` run per FAT row

Every FAT row (15–40) is its own `Console.serial` step in the shipped plan:

```text
cd /root/fct_assets/frdm_imx93_board_test &&
python3 -u fat.py --only-tests <item> --no-progress 2>&1 | tee -a /root/fat.log
```

so `Root privilege` runs `--only-tests root`, `Board/SoC detection` runs
`--only-tests basic_system`, and so on through `dmesg warning scan`. Each row
captures `[PASS]` as its pass keyword and `[FAIL]` as its fail keyword, and each
appends to `/root/fat.log` - which is exactly what row 41
(`Transfer.serial_pull`) pulls into the run folder afterwards.

Two consequences worth knowing before you edit this block:

- One row = one interpreter start. Editing 26 rows into a single run would mean
  re-authoring the row set, and the per-item `[PASS]` line would no longer be
  attributable to one row in the report.
- Because `tee -a` appends, `/root/fat.log` accumulates the whole session; the
  `Cleanup assets` / `Prepare asset dir` rows delete it at the start of the next
  unit (`rm -f /root/fat.log`).

The rows call the interpreter explicitly (`sh …` / `bash …`), which only
needs **read** permission on the file: no execute bit is required, so a
serial push never has to preserve file modes. Do **not** add `chmod +x`
rows — they cost a serial round-trip and hide the real question (whether
the file arrived intact).

## Step 5 — Release and export for review

1. **File ▸ Save Yaml As… (current file)** (`Ctrl+Shift+S`) - save your working
   copy; this writes a draft, not a release.
2. **Yaml Build node 07** - check `5 / 5 required nodes valid + locked` and press
   `Release`. Only the release file may be run; Test Work Flow refuses a draft
   with `This YAML is a Draft`.
3. For review, export the sequence from **File ▸ Excel ▸ Export Config
   Workbook…** and hand it to the design engineer together with the DUT script
   list.
4. Iterate on capture patterns until the plan is approved, then raise the
   `Release revision` on node 07 and release again - there is no separate
   `Final` publish step.

## Windows real-hardware runbook

### 1. DUT power-cycle timing (row 1)

Row 1 is `Operation.power_on` with a Go/Stop gate. Press **Run**; the
GO / STOP dialog appears, then:

1. **Power the DUT on.**
2. **Wait for the `login:` prompt (~25 s on the FRDM-IMX93 BSP).**
3. **Press GO.**

Pressing GO before the prompt is up leaves the carriage return in the
U-Boot window and can abort autoboot. Row 2 (`Boot wait for prompt`)
guards the exact moment the console is ready.

### 2. Host iperf3 server (row 11)

The throughput test needs an iperf3 server on the Host PC. The plan uses
the host address from the station configuration (`192.168.71.8` in the
shipped file); start the server before the run:

```text
iperf3.exe -s -D
```

- The server port (5201) must be allowed inbound by Windows Defender
  Firewall (see `14_faq.md`, Q17).
- The host runner kills the process after its timeout, so a long-running
  server must be detached (`-D`) — never foreground.

### 3. Serial pull of the FAT log (row 41)

`Transfer.serial_pull` pulls `/root/fat.log` into the DUT report over the
serial channel, then deletes the remote copy. Without the DUT serial
console bound, the row is an ERROR — it never falls back to Wi-Fi.

## Summary — the FCT build loop

- Load the YAML → review the 7 wizard nodes → check the 43-row FCT
  sequence → let row 6 deploy the DUT assets → run → export the report.
- FCT passes on **message evidence**: every row needs its capture pattern
  (`RF drivers loaded OK`, `WIFI_CONNECTED_OK`, `[PASS]`).
  Keep the DUT scripts and their output markers in sync with the YAML
  captures.
- This FRDM-IMX93 plan has **no firmware-flash stage** — the board ships
  pre-flashed, so node 03 keeps FAT / OOBE disabled and the sequence has
  no ExternalGui.flash row.

## The plan that runs on the bench

```text
examples\fct_frdm_imx93\FRDM-IMX93_i.MX93_EVT-(Proto-1)_rev_1.3.2.yaml
```

![The same plan loaded in Test Work Flow](images/32_example_fct_plan.png)

Forty-three rows, all enabled. Bench results are recorded after the three-run
verification pass and appended here with the date, the PASS / FAIL / ERROR split
and the per-unit cycle time.
