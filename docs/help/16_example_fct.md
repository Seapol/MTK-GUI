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
- Understand the 43-row FCT sequence and the DUT-side scripts it calls.
- Run it on the bench and read the result the way the bench reports it.

## Prerequisites

- The FRDM-IMX93 board is powered on and connected:
  - USB serial (CDC) to the host PC — the console appears as a COM port
    on Windows (for example `COM4`) or `/dev/cu.usbmodem...` on macOS.
  - Optional: Ethernet / Wi-Fi link between the DUT and the host for the
    throughput tests.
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
| Stop policy as shipped | *Stop if failure* **on**, *Stop if any R-GND short* **on** |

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
| 06 Build FCT Test Sequence | Completed | the 43-row sequence |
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
| 13 | Bluetooth.rssi | Bluetooth RSSI |
| 14 | Console.serial | BT L2CAP ping |
| 15 | Console.serial | FAT: Root privilege — **runs the whole suite** |
| 16–40 | Console.serial | FAT: … 25 read-out rows (no console traffic) |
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
rootfs. They are **project assets**: they live in the project folder's
`assets_FRDM-IMX93/`, and row 6 copies them onto the DUT before the rows
that run them. Local paths in the YAML are resolved **relative to the
folder holding the plan**, so keep the assets folder next to the `.yaml`.

The shipped deploy list has four entries:

| Host asset | DUT path |
|---|---|
| `assets_FRDM-IMX93/drivers/load_rf_drivers.sh` | `/root/fct_assets/drivers/load_rf_drivers.sh` |
| `assets_FRDM-IMX93/scripts/connect_wifi.sh` | `/root/fct_assets/scripts/connect_wifi.sh` |
| `assets_FRDM-IMX93/scripts/bt_adv.py` | `/root/fct_assets/scripts/bt_adv.py` |
| `assets_FRDM-IMX93/frdm_imx93_board_test.zip` | `/root/fct_assets/…zip`, unzipped into `/root/fct_assets` |

Row 5 (`Prepare asset dir`) wipes the target first
(`rm -rf /root/fct_assets && mkdir -p …`), so a re-run always starts from
the files the plan deploys — never from whatever the last session left on
the board. Every pushed file is MD5-verified on the DUT; the row logs
`staging size mismatch … restream slower` when the link drops bytes and
re-sends at a lower rate instead of failing.

Success markers the rows look for:

| Script / command | Pass marker |
|---|---|
| `load_rf_drivers.sh` | `RF drivers loaded OK` (with `BT_AUDIO_READY`) |
| `connect_wifi.sh router` | `WIFI_CONNECTED_OK` / `WIFI_CONNECT_FAIL` |
| FAT suite (`fat.py`) | `Overall result: PASS` / `Overall result: FAIL` |

The `send` strings above come from the project YAML — keep each script's
final marker in sync with that row's capture pattern.

### The FAT block: one suite run, then 25 read-out rows

Rows 15–40 look like 26 test rows, but only **row 15 talks to the DUT**:

```text
cd /root/fct_assets/frdm_imx93_board_test &&
python3 -u fat.py --mqs-no-user-confirm --no-progress 2>&1 | tee -a /root/fat.log
```

Its `parse_summary` flag makes the executor parse the `Summary:` table the
suite prints at the end and cache it on the run context. Rows 16–40 have
**no wait / send / capture stage at all**: each carries a `fat_item`
name (for example `Board / SoC detection`, `memtester`,
`MMC/eMMC/SD presence`) and picks its own verdict out of that cached
table.

Consequences worth knowing before you edit this block:

- A read-out row's `Result` is the status the suite printed for that item
  (`PASS` / `FAIL` / `WARN` / `INFO` / `SKIP`), and its cell shows the
  item's own duration — not the time the row took.
- Names are compared **whitespace- and case-insensitively**
  (`Board/SoC detection` matches `Board / SoC detection`), and a row may
  carry several comma-separated names when one row covers several items
  (`MMC/eMMC/SD presence,MMC/eMMC/SD read/write speed`).
- If none of a row's names is in the parsed table, the row reports
  `ERROR — fat.py Summary has none of: <name>`. That is the symptom to
  look at first when the DUT's own log clearly shows the item: the row's
  `fat_item` spelling and the suite's Summary label have drifted apart,
  which happens as soon as someone edits one side and not the other.
- The suite writes `/root/fat.log` with `tee -a`, and row 41
  (`Transfer.serial_pull`) pulls that file into the run folder before
  row 42 deletes the deployment.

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

These five points are the ones that actually stop a first run on a Windows
bench. They come from a full 43-row run on a real FRDM-IMX93 rack
(2026-12-15, Windows 11 host, `COM4` @ 115200).

### 1. Pick the COM port in the SER tab — the YAML does not carry it

The console port is **runtime-only**. `console[].params.port` in the YAML
and `console:` in the station file are informational; `open_channel()`
reads the port from the SER tab's live port list. Leave the tab unset and
**Open** refuses with *Console Port Not Selected*; with a port set, the
tab shows `COM4 @ 115200`.

1. In **Test Work Flow ▸ Console**, select the SER tab of the plan
   (`ser1` for this plan).
2. Pick the DUT's COM port from the list (enumerated live — hot-plug and
   press **Refresh** if the board was connected after the GUI started).
3. Press **Open**. The tab shows the port and the traffic counters move.

### 2. The Boot-wait row needs a real boot, not a live login prompt

Row 2 (`Boot wait for prompt`) **waits first and sends afterwards**. Its
`send: "\r"` (the deliberate bare carriage return that makes `login:`
re-print itself) only runs once the wait has already matched — so on an
already-booted DUT the row waits out its 60 s budget and fails.

Do what the operator does on the bench:

1. Log in as `root` on the SER tab (this board accepts a passwordless
   root login).
2. Type `reboot` and let the board go down.
3. Press **Run** while the board is still booting. Row 1's GO gate asks
   for a confirmation; answer **GO**. Row 2 then sees the real
   `imx93frdm login:` line at the end of the boot log and passes.

### 3. Host iperf3 server (row 11)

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

### 4. Serial pull of the FAT log (row 41)

`Transfer.serial_pull` pulls `/root/fat.log` into the DUT report over the
serial channel, then deletes the remote copy. Without the DUT serial
console bound, the row is an ERROR — it never falls back to Wi-Fi.

### 5. The gates in front of Run (and Continue Run)

`Run` is a gated button, and every gate has its own dialog. They fire in
this order, so the first one you see is the one that is actually blocking:

| Order | What you see | What it means | What to do |
|---|---|---|---|
| 1 | *Station Requirements* | a plan row needs a station resource (channel, port, instrument) that the station does not declare | fix the station file or the row's channel in the step editor |
| 2 | *DUT Report Still Rendering* | the previous run's PDF/log render is still writing | wait for it to finish, then press Run |
| 3 | *No Test Project* — "No YAML file is loaded" | the workflow page holds no plan (`project_path` empty) | **File ▸ Load Yaml…** the same plan |
| 4 | *Plan Not Released* | the YAML is a Draft (`plan.kind` is not `release`), or it says `release` with `locked: false` | **Yaml Build · 07** → required nodes VALID · LOCKED → **Release** |
| 5 | *No Available Tests* | both stages are disabled in *Overall Flow* | enable the stage you want to run |

Gate 3 is the one people hit after an interruption, and only four actions
empty `project_path` — an aborted run, *Stop* and the report render never
do:

- **File ▸ Close Yaml** (the confirm dialog);
- loading another plan, which auto-closes the previous one first;
- switching the account from Supervisor to Operator, which closes the
  project and logs *"Account switched to Operator — current project
  closed"*;
- **Import ICT Workbook**, which also resets to the factory state.

If none of those happened and you still get gate 3, the plan file failed
to load — check the *Event Log* for the load error before re-loading.

## Bench evidence — the shipped plan on a real rack (2026-12-15)

The plan was run on a Windows 11 bench: FRDM-IMX93 on `COM4` @ 115200,
iperf3 server on the host, no extra Wi-Fi/BT dongles (the RF rows drive
the DUT's own interfaces through the console). The figures below come from
the same `MainWindow` and `TestRunner` the operator uses, captured by a
bench harness that loads the plan through the config API — which is why
*Project File* reads `(none)` while 43 rows ran. Run through **File ▸ Load
Yaml…** and the field shows the file name; the plan also has to be a
release before gate 4 lets the button through.

| What the run reported | Value |
|---|---|
| Rows executed | 43 of 43 (ICT stage `EN` off, so it shows `Skip`) |
| Verdicts | 35 `PASS` · 3 `Done` · 2 `FAIL` · 2 `Ignore` · 1 `WARN` |
| FCT stage duration | 415.7 s (`Cycle Time 415.9 s`) |
| Failing rows | `FAT: Ethernet ports` (0.03 s), `FAT: Bluetooth` (1.20 s) |

Row times move a few percent between runs (a second run of the same plan
finished in 407.6 s): the boot log, the Wi-Fi association and the iperf3
sample all vary. Read them as typical values, not as a contract.

Both failures are missing bench equipment, and the pulled `fat.log` says
exactly why:

| Row | What the suite found |
|---|---|
| `FAT: Ethernet ports` | `eth0` present but `[LINK] eth0: N/A, duplex=None, link=no` — nothing cabled to it; `ethtool eth1` exits 75, so `eth1` is not there at all |
| `FAT: Bluetooth` | `hci0` is up (`UP RUNNING PSCAN ISCAN`, name `FRDM-IMX93-DUT`) but the scan step cannot start discovery (`btmgmt find` → `Unable to start discovery. status 0x0d`) and counts 0 devices — no BT peer in range |

Everything that touches the same silicon without a second device passes
(`FAT: Ethernet throughput` 15.7 s, `FAT: Wi-Fi` 7.0 s), because those
items only need the interface the run itself already brought up. With
*Stop if failure* unticked the two failures report and the remaining FAT
items still run — that is why the run ends with a full 43-row table
instead of stopping at row 22.

![The window right after the run finished — Overall Result, the stage table and the event log](images/16_02_fct_run_finished.png)

![The same run, case list scrolled back to the top — rows 4–15 with their verdicts](images/16_03_fct_case_list_top.png)

What the numbers say:

- Rows 1–7 are the bring-up chain and they cost most of the wall clock:
  `Power On DUT` 1.9 s, `Boot wait for prompt` 23.1 s (a real reboot),
  `Acquire root shell` 4.0 s, `Deploy test assets to DUT` **113.0 s** for
  four files including the 1.2 MB test zip, then `Load RF drivers`
  60.7 s (the row holds the capture window open to catch a late error).
- The RF rows read real measurements, not echoes: Wi-Fi RSSI
  **−34.0 dBm** against a −70 dBm limit, ping loss **0.0 %**, iperf3
  **225.3 Mbps** against a 100 Mbps limit, Bluetooth RSSI **−52 dBm** on
  `FRDM-IMX93-DUT`.
- `FAT: Root privilege` spent **36.5 s** running the whole `fat.py` suite
  once; the 25 read-out rows under it then resolved in hundredths of a
  second each (`FAT: I2C bus` 0.00 s, `FAT: CAN` 0.00 s) — that is the
  *one suite run, then read-out* design from Step 4, and it only works
  because the Summary is cached for the whole run.
- `FAT: diagnostics` shows `Ignore` with eleven `INFO` sub-items — a
  read-out row whose summary is informational, not a pass/fail test.
  `FAT: PDM capture` is `Ignore` too (no PDM microphone on this SKU), and
  `FAT: dmesg warning scan` is `WARN` on 9 suspicious dmesg lines — a
  WARN never fails the run.
- `Pull FAT log` moved **86 341 B** of `/root/fat.log` over the console in
  **17 s** (~5 KB/s — the console link, not the network, is the
  bottleneck) and `Cleanup assets` 0.6 s; `Power Off DUT` is the operator
  gate, so it waits for you rather than for the board.

## Summary — the FCT build loop

- Load the YAML → review the 7 wizard nodes → check the 43-row FCT
  sequence → let row 6 deploy the DUT assets → rebuild the DUT state
  (reboot) → run → read the Summary verdicts.
- FCT passes on **message evidence**: every row needs its capture pattern
  (`RF drivers loaded OK`, `WIFI_CONNECTED_OK`, `Overall result: PASS`).
  Keep the DUT scripts and their output markers in sync with the YAML
  captures.
- This FRDM-IMX93 plan has **no firmware-flash stage** — the board ships
  pre-flashed, so node 03 keeps FAT / OOBE disabled and the sequence has
  no ExternalGui.flash row.
