# FCT example — FRDM-IMX93, i.MX93 EVT (Proto-1), release 1.0.0

The FCT plan for the FRDM-IMX93 board in the M160 step-type taxonomy
(`category` + `type`, 8 categories). ICT is disabled and the DUT ships with
FAT firmware already flashed, so this plan carries **no firmware-flash
stage**: every FCT row is a serial / transfer / RF exchange whose verdict
comes from the DUT's own reply.

This release carries the same 43-row sequence, rebuilt and locked through
the Yaml Build pipeline.

## What is in the file

| Item | Value |
|---|---|
| FCT rows | 43 (all enabled) |
| Step taxonomy | M160 `category` + `type` |
| Firmware flash rows | 0 (board ships pre-flashed) |
| ICT stage | disabled |
| FCT stage | enabled |
| Yaml Build locks | 01 / 03 / 04 / 06 / 07 completed, 02 / 05 unused |

FCT row breakdown:

| Category | Count |
|---|---|
| Console.serial | 35 |
| Operation (power on / off) | 2 |
| Transfer (serial put / pull) | 2 |
| Wifi (scan / ping / iperf) | 3 |
| Bluetooth.rssi | 1 |

Power is **the DUT's own adapter**, not a PSU: `setup.power_mode = none`, so
the power rows are GO prompts for the operator, and no N5747A setpoint is
driven. Wiring the board to a bench supply is a different plan, not this one.

## How to load it

1. Log in as **Supervisor** on the real bench.
2. `File → Load Project` and pick
   `FRDM-IMX93_96411_EVT-Proto-1_HW-Rev-A_SW-Rev-A_rev-1.0.0.yaml`.
3. Open **Yaml Build** and check the 7 nodes: 02 Parse nets and 05 Build ICT
   are `Unused` (ICT disabled), the rest are `Completed`.
4. **Equipment → Host PC → Serial**: set `ser1` to the DUT's UART. The file
   carries `COM4` from the authoring bench; on another machine that port is
   usually absent and row 1 fails immediately.
5. **Equipment → Peripherals → Wi-Fi**: enter your own AP name and password.
   The shipped plan carries the placeholders `YOUR_AP_SSID` /
   `YOUR_AP_PASSWORD`, and the deploy script asset leaves the `AP_PROFILE_*`
   values empty; replace them with your site's values before a real Wi-Fi run.
6. Open **Test Work Flow**, confirm ICT is disabled and FCT is enabled, then
   press **Run**.

Slot numbers, IP addresses and serial ports in this file are the ones of the
bench it was authored on; change them on the **Equipment** page for your own
station before running.

## Without a board

There is no virtual DUT for FCT: the plan talks to a real Linux prompt, so a
run with nothing connected stops at `Boot wait for prompt` and fails on the
timeout. To read what a real run produces instead, open `sample_output/` — it
holds a certificate, the MES CSV and the console transcript of the
2026-12-11 Windows bench run of this exact plan.

## assets/

`assets/` is the reference asset set the plan's rows point at: the driver
bring-up script, the pre-flight check, the Wi-Fi join helper, the BlueZ pairing
helper, the `wpa_supplicant` template, the audio used by tone rows, and the
sequence templates. Read `assets/README.md` before copying anything out of it —
the `AP_PROFILE_*` values are blank on purpose and the marker conventions
(`STEPNAME_OK` / `STEPNAME_FAIL`) are what the GUI greps for.

`assets_FRDM-IMX93/` is the deploy payload carried beside this YAML: the
`Deploy test assets to DUT` row resolves its four local paths relative to the
plan folder, so the example is self-contained without a `projects/` tree.