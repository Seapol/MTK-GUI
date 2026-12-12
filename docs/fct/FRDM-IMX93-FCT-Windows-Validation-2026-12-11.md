# FRDM-IMX93 FCT-only — Windows Real-Machine Validation

Date: 2026-12-11 (Asia/Shanghai)
Host: `DLRM9K3` (Windows 11, source tree `C:\Github Repos\MTK-GUI`, `pythonw.exe` from `.venv`)
DUT: FRDM-IMX93, `FRDM-IMX93-1104`, console `COM4` (CH342 channel A, 115200 8N1)
YAML under test: `C:\Users\Admin\mtk-m138\examples\fct_frdm_imx93\FRDM-IMX93_96411_EVT-(Proto-1)_rev_1.4.0.yaml` (legacy Draft, no `plan` header)
Driver used for GUI automation: `C:\Users\Admin\AppData\Local\Temp\mtk_fct_drive.py`

## 1. Result in one line

The Windows host, Station config, COM4 console, root shell, kernel check, RF-driver load, Wi-Fi connect/RSSI, and the DUT-side Bluetooth radio are all usable. A **core FCT smoke sequence passed end to end** (Power On → Boot wait → root → kernel → RF drivers → Power Off, overall PASS). The **full FCT-only YAML does not yet pass** because of one missing deployed asset, one Windows-localized ping parser bug, one destructive host Wi-Fi profile operation, a stale host IP, and several timeout/report boundary defects.

> **Update (same day, later shift):** the defects below were fixed on the Mac side (M218–M232) and the 41-row v1.3.2 plan was run to the last row on this machine. 33 PASS, 2 FAIL, both FAILs are station-fixture conditions (no SD card; no `eth0 ↔ eth1` loopback cable). See §7 for the closure table and the two artifacts that changed.

## 2. What was verified

### 2.1 Station / Equipment configuration after switching PCs

- `config\Station_Equipment_config.yaml` was regenerated for this machine and then corrected:
  - `console.ser1.port: COM4`
  - `baudrate: 115200`, 8N1, flow control off
  - `equipment.host_pc.serial.ser1.port: COM4`
- GUI Event Log on startup:

```
Station config loaded: STN-DLRM9K3 @ DLRM9K3, 3 instruments
```

- COM4 opened successfully; DUT login prompt `imx93frdm login:` and root shell `root@imx93frdm:~#` were both observed.
- This confirms the new PC is bound to the correct station identity and serial port. The earlier empty Equipment block diagram was not re-tested in this run; only the station/serial binding is claimed here.

### 2.2 Core FCT smoke run — PASS

Run `20261211-172241`, overall `PASS` at 17:23:58. The run deliberately disabled FAT, Wi-Fi, and Bluetooth rows and reused the already-deployed assets.

| Step | Result | Duration |
|---|---|---|
| Power On DUT | Done | 0.18 s |
| Boot wait for prompt | Done | 27.50 s |
| Acquire root shell | PASS | 3.91 s |
| Kernel check | PASS | 0.54 s |
| Load RF drivers | PASS | 40.71 s |
| Power Off DUT | Done | 0.43 s |

Evidence:

- `docs/fct/evidence/2026-12-11-windows/DUT_PASS_FRDM-IMX93-1104_172358.csv`
- `docs/fct/evidence/2026-12-11-windows/DUT_PASS_FRDM-IMX93-1104_172358_console_log.txt`
- `docs/fct/evidence/2026-12-11-windows/mtk_fct_drive_core_pass.log`

### 2.3 Wi-Fi path — link is good, judge is wrong

Run `20261211-171602`:

- `Wi-Fi connect` PASS (`WIFI_CONNECTED_OK`).
- `Wi-Fi Scan / RSSI` PASS at about `-47 dBm` (limit `-70`).
- `Wi-Fi Ping` FAIL with `loss_pct = 100.0`.

Independent verification after the run:

```
DUT mlan0: 192.168.71.12/24
DUT route: default via 192.168.71.1 dev mlan0
DUT -> 192.168.71.1: 4/4 received, 0% loss
DUT -> host 192.168.71.13: 4/4 received, 0% loss
Host: connected to ChinaNet-4zEc-5G, 192.168.71.13/24
```

The host-side `ping -n 20 192.168.71.1` also exited 0 (19.31 s). The FCT still reported 100% loss because the host ping parser expects the English `% packet loss` text; on this Chinese Windows the output uses `丢失`. The adapter falls back to `100.0` when the regex does not match. This is a false FAIL, not a network failure.

### 2.4 Bluetooth — radio is good, deployed asset is missing

Run `20261211-170828`, BT-only:

- `BT discoverable` FAIL after 8 s (`TIMEOUT waiting for BT_DISCOVERABLE_OK`).
- Board log:

```
python3: can't open file '/root/fct_assets/scripts/bt_adv.py':
[Errno 2] No such file or directory
```

- Manual board check: `hciconfig hci0` is `UP RUNNING PSCAN ISCAN`; `btmgmt --index 0 info` shows the NXP controller and `FRDM-IMX93-DUT`.
- Manual L2CAP check from DUT to the Windows Bluetooth adapter `2C:6D:C1:AB:93:60`:

```
5 sent, 5 received, 0% loss
```

Conclusion: the Bluetooth hardware and `l2ping` path work. The YAML step fails because `bt_adv.py` is referenced but is not in the asset bundle or the `serial_deploy_files` list.

## 3. Defects found (not fixed on Windows)

The Mac side owns code and asset changes. These are recorded here for a single review/approval pass; no source change was made on the Windows machine.

### P1 — `bt_adv.py` is missing from the FCT asset bundle

- YAML references `/root/fct_assets/scripts/bt_adv.py`.
- `serial_deploy_files` only deploys:
  - `assets_FRDM-IMX93/drivers/load_rf_drivers.sh`
  - `assets_FRDM-IMX93/scripts/connect_wifi.sh`
  - `assets_FRDM-IMX93/frdm_imx93_board_test.zip`
- `bt_adv.py` does not exist in the repo’s `assets_FRDM-IMX93/scripts/` either.
- Effect: `BT discoverable` can never pass on a clean deploy.
- The row budget is also too small: `timeout_ms: 5000` while the command itself sleeps `2+2+2+1+5 = 12 s` before it can print `BT_DISCOVERABLE_OK`. Even with `bt_adv.py` present, a 5 s budget cuts it off first.
- Fix: add `bt_adv.py` to the asset tree and to both deploy lists (the YAML has a duplicated `fct_test_config_yaml` copy as well), raise the row budget to at least 20 s, then rebuild the YAML/release.

### P1 — Chinese Windows ping output is parsed as 100% loss

- `mtkgui/engine/rf_adapters.py` `_ping_gateway()` uses the default `(\d+(?:\.\d+)?)% packet loss`.
- Chinese Windows prints `丢失 = 0 (0% 丢失)`; no match → `loss_pct` defaults to `100.0`.
- Effect: a healthy Wi-Fi path is judged FAIL; this also blocks iPerf because iPerf has a ping gate.
- Fix: use `ping -n` with a locale-independent parser (parse `Lost = N (N% loss)` and `丢失 = N (N% 丢失)`), or judge from exit code plus received count. Add a regression test with a Chinese Windows ping transcript.

### P1 — FCT deletes saved profiles for every visible competing SSID

- The full-stack adapter records visible “competing” SSIDs and calls `netsh wlan delete profile` for each one before connecting to the target AP (up to 20, target excluded).
- Observed deletions included `ChinaNet-AFmW`, `ChinaNet-HXUa`, `Ruijie-2F7C`, `CU_bTyy_5G`, `HUAWEI-1503`, `qiaoqiao`, `CU_t7jk`, `ChinaNet-4zEc`, `TP-LINK_2G4_F68E`, and others.
- Restore on Windows fails because `netsh wlan add profile` needs an exported XML; the log says `could not re-add ... (needs its password)`.
- Effect: a test run mutates the operator’s host PC and cannot restore it. This is unacceptable for a production station.
- Fix: export each profile XML before deletion and re-add it in `finally`, or stop deleting profiles entirely and use a dedicated test SSID/profile.

### P1 — Host IP in the YAML is stale after the PC change

- YAML Wi-Fi config: `host_ip: 192.168.71.8`, `iperf_server_ip: 192.168.71.8`.
- Actual host WLAN address in this run: `192.168.71.13`.
- Effect: the iPerf ping gate would target the wrong host; enabling iPerf would fail even with a healthy link.
- `Wi-Fi iPerf Throughput (iperf3)` is set to `enable: false` in this YAML, so iPerf was not exercised in this validation.
- Fix: derive the host IP at runtime (`host_lan_ip()` already exists) or update the Station Resource value and reserve the address in DHCP. Do not hard-code `.8` in the YAML.

### P1 — `timeout_ms` is silently clamped to 99,999 ms

- `mtkgui/project_config.py` (lines ~475 and ~527):

```python
max(1000, min(99999, int(c.get("timeout_ms", 5000))))
```

- Effect: `Deploy test assets to DUT` requested 300,000 ms but received 99,999 ms; the real transfer took ~111.7 s, so the step failed with `budget exceeded 111.7s > 99.999s` even though all three files matched MD5 and unzipped. `FAT: Summary verdict` requested 1,800,000 ms and would also be clamped.
- Fix: remove the 99,999 cap or raise it to a documented maximum; keep the unit in milliseconds and validate at load time.

### P1 — `Load RF drivers` budget ends after the PASS marker

- Original row budget: 40 s. In the passing smoke run the step took 40.71 s; in the earlier run the marker `RF drivers loaded OK` appeared at 16:58:46 but the engine ended at 16:59:11 with `budget exceeded 40.7s > 40s -> ERROR`.
- Effect: a successful driver load can be reported as a timeout purely because the capture window keeps running after the pass marker.
- Fix: stop the capture/hold window as soon as the pass marker is observed (or make the marker terminal for this step), and set the YAML budget above the observed 41 s.

### P2 — FAT HDMI row waits for a prompt that `fat.py` never prints

- `fct_assets/frdm_imx93_board_test/fat.py` runs with user confirmation disabled; it logs HDMI results to `/root/fat.log` but does not print `Is HDMI output visible on the monitor`.
- YAML `FAT: HDMI visible?` waits for that interaction and therefore times out after 120 s.
- Fix: either enable the interactive prompt for this build, or delete the row and derive HDMI PASS/FAIL from `/root/fat_result.json` / `/root/fat.log`.

### P2 — FAT hardware failure needs board triage

- The FAT run reported 23 PASS / 1 FAIL / 1 WARN. The FAIL is `MMC/eMMC/SD presence`; dmesg also has a WARN.
- This is not necessarily an MTK bug; it may be the board’s SD slot or the inserted card. It needs a separate board-level check before the FAT row can be expected to pass.

### P2 — `timeout_ms` and `timeout_s` disagree

- Example: YAML row `timeout_ms: 120000` while the op has `timeout_s: 15.0`; the engine logs `conflicting timeout fields - timeout_s=15s/30s wins over timeout_ms=120s`.
- Effect: the displayed budget and the actual budget differ; operators cannot reason about the timeout.
- Fix: validate at load time and reject or normalize conflicting fields; keep one source of truth.

### P2 — PASS runs do not produce a PDF report

- The PASS run produced `DUT_PASS_..._console_log.txt` and a CSV, but no PDF. The FAIL run produced a PDF.
- If PDF is required for both outcomes, this is a report-generation gap. If PDF is intentionally fail-only, document it and expose an explicit “Generate report” action for PASS.

### P2 — `BT L2CAP ping` uses an unresolved placeholder

- YAML sends `l2ping -c 10 {{host_bt_addr}}`.
- If the station value is empty, the step prints `BT_L2CAP_UNCONFIGURED` instead of a pass marker, so it cannot pass.
- Manual `l2ping` to `2C:6D:C1:AB:93:60` is 5/5, so the capability is present. Fix the station binding and validate that the placeholder is resolved before the run.
- `Bluetooth RSSI` is also set to `enable: false` in this YAML; only `BT discoverable` and `BT L2CAP ping` are active. Enable and bind the host radio if RSSI is part of the released sequence.

### P2 — Legacy Draft is rejected by M203 (expected, but blocks production)

- The file has no `plan` header and is a Draft. `M203` correctly refuses to run it; the validation driver bypassed the gate in memory only.
- This is the desired strict behavior. The action is to rebuild/release the FCT-only YAML through Node 07, not to relax the gate.

## 4. Artifact and documentation drift

The existing walkthrough `docs/walkthrough/FCT-only-FRDM-IMX93.md` describes a **41-step** FCT-only release; the file actually exercised here is a **24-row legacy Draft** with many rows disabled. They are not the same artifact. Reconcile the source of truth before calling the FCT-only YAML complete.

## 5. Recommended order of fixes

1. Add `bt_adv.py` to the asset tree and deploy list; rebuild the FCT-only YAML.
2. Fix the Chinese-Windows ping parser and add a regression test.
3. Stop deleting host Wi-Fi profiles, or export/restore them on Windows.
4. Replace hard-coded `192.168.71.8` with the runtime host IP / Station Resource value.
5. Remove the 99,999 ms clamp and fix the `Load RF drivers` capture boundary.
6. Decide the FAT HDMI interaction (enable prompt or parse the FAT JSON), then re-run FAT.
7. Re-run the full FCT-only sequence on `DLRM9K3` and attach the PASS PDF.

## 6. Evidence index

- `docs/fct/evidence/2026-12-11-windows/DUT_PASS_FRDM-IMX93-1104_172358.csv`
- `docs/fct/evidence/2026-12-11-windows/DUT_PASS_FRDM-IMX93-1104_172358_console_log.txt`
- `docs/fct/evidence/2026-12-11-windows/mtk_fct_drive_core_pass.log`
- `docs/fct/evidence/2026-12-11-windows/DUT_detail_FRDM-IMX93-1104_165000.csv` (early Boot-wait failure, kept for comparison)
- `docs/fct/evidence/2026-12-11-windows/DUT_FAIL_FRDM-IMX93-1104_2026-12-11_16-50-00.pdf` (early failure report)
- `docs/fct/evidence/2026-12-11-windows/mtk_fct_drive.log` (BT-only run)

## 7. Closure on the same day — full 41-row run

Host and DUT unchanged. The plan under test is the rebuilt 41-row FCT-only Release (`projects/FRDM-IMX93/release/..._rev-1.3.2_project.yaml`, `plan_scope: fct`, `nodes_locked: 4`), not the 24-row legacy Draft mentioned in §4. The GUI's global **Stop if failure** was unchecked in the driver so that per-row `on_fail: continue` could take effect and the run could reach the last row; the log prints `on_fail=continue overridden` when the checkbox is on.

Run: `projects/fct_frdm_imx93/runs/FRDM-IMX93-1104_i.MX93_FRDM-IMX93_RevA_EVT(Proto-1)_20261211-222844/`

| Result | Rows |
|---|---|
| PASS (32 in this run, 33 after the Pull re-run) | Load RF drivers; Wi-Fi connect; Wi-Fi Scan / RSSI (−42.0 dBm); Wi-Fi Ping; Wi-Fi iPerf (246.9 Mbps); BT discoverable; Bluetooth RSSI (−40 dBm); BT L2CAP ping; FAT Root privilege / Board-SoC detection / Memory / memtester DDR / Network interfaces / Ethernet throughput / USB sysfs / USB U-disk presence / U-disk speed / ALSA devices / MQS playback / PDM capture / HDMI connector / HDMI visual / Wi-Fi / Bluetooth / I2C bus / GPIO chips / CAN / UART / Thermal / LEDs; Cleanup assets; Power Off DUT |
| FAIL — fixed, re-verified | Pull FAT log: directory target and console-buffer loss; fixed by M231 + M232, single-row re-run PASS with 216,018 bytes written to `..._20261211-224806/fat.log` |
| FAIL — fixture | FAT: Storage (MMC/SD): FAT report `has_sd: false`; the same section reports eMMC `W=21.09MB/s R=28.34MB/s VERIFY=OK` PASS. Insert an SD card to exercise the SD branch, or decide that this product does not require SD presence |
| FAIL — fixture | FAT: Ethernet ports: the FAT checklist requires `eth0 ↔ eth1` direct cable or factory loopback fixture; `eth0` had no link and `eth1` was busy. Connect the loopback and re-run |

### 7.1 Defect closure

| # | Defect | Fix |
|---|---|---|
| 1 | `bt_adv.py` missing from the asset bundle | asset tree + deploy list (M218) |
| 2 | Chinese-Windows ping loss token (`丢失`) | M221 platform loss token; M225 decode UTF-8 then OEM code page |
| 3 | Wi-Fi stage judged before association | M222 require association; M223 wait on current association; M224 wait for gateway data path + Windows RSSI fallback |
| 4 | Hard-coded host IP `.8` | station-resolved host IP used in the successful run; not separately regression-tested |
| 5 | 99,999 ms clamp and capture boundary | M220 keeps a judged PASS when the capture window ends past budget; the clamp itself was not re-checked |
| 6 | Load RF drivers budget | 40 → 90 s (validated on this machine) |
| 7 | FAT HDMI interaction | `HDMI connector` and `HDMI visual` both PASS in the full run |
| 8 | FAT MMC/eMMC/SD presence | fixture (no SD card), not a code defect |
| 9 | PASS run without PDF | not verified in this shift |
| 10 | Old Draft rejected by M203 | expected: YAML only accepts the current schema; rebuild required |
| 11 | `timeout_ms` vs `timeout_s` conflict | not observed in the 41-row run |
| 12 | RF config gaps | Wi-Fi and BT rows PASS with the current station profile |
| 13 | 41-step doc vs 24-row run drift | resolved: the run above is the 41-row Release |
| 14 | Serial deploy of 1.2 MB assets restream/timeout | M234: DUT receiver runs `stty -echo`, blocks are seq-idempotent and the host retries a lost ACK up to 3 times; re-run on the station still pending |
| 15 | iPerf3 JSON never parsed (`sum_received` key wait) | M226 wait for the root brace |
| 16 | Control bytes inside JSON strings | M227 strip C0 bytes |
| 17 | Replayed partial lines at the 4 KB read boundary | M228/M229 `_repair_console_json` |
| 18 | Empty BT host address → false L2CAP FAIL | M230 adapter lookup with token fallback |
| 19 | Pull target was a directory | M231 `{{dut_report}}/fat.log` |
| 20 | Pull lost bytes while streaming the console | M232 host-paced chunk ACKs; root cause not proven — `multi_console.on_data` holds an unbounded buffer, no fixed 8 KB ring exists in the source |

Commits: `M218` `70283c5`, `M219` `7baf5d9`, `M220` `948efaa`, `M221` `2615472`, `M222` `560668d`, `M223` `4e35b56`, `M224` `e89262f`, `M225` `344aff6`, `M226` `2b76b44`, `M227` `fa15a94`, `M228` `a406dab`, `M229` `2839457`, `M230` `aba0000`, `M231` `ab3cdaf`, `M232` `12e3cd8`.

### 7.2 YAML and baseline changes made for this run

- `Pull FAT log.local`: `{{dut_report}}` → `{{dut_report}}/fat.log` (M231).
- `BT L2CAP ping.capture_timeout`: 30 → 20 s.
- Excel baseline timeouts aligned with the validated YAML: `Load RF drivers` 90 s, `Wi-Fi Ping` 60 s, `BT discoverable` 30 s; the rebuild script is back to 0 mismatches.
- Release rebuilt: `excel_rows=41`, `yaml_cases=41`, `reloaded_cases=41`, `validation_issues=[]`.

### 7.3 Still open

- Serial deploy of the 1.2 MB board-test zip: M234 (echo off + seq-idempotent receiver + 3-attempt chunk retry) is committed and unit-tested on the Mac side, but has not been replayed on the Windows station.
- Console RX loss: `multi_console.on_data` uses an unbounded `bytearray`; the fixed 8 KB ring named earlier does not exist in the source, so the true loss point (OS/driver buffer vs. GUI repaint stall) is still unidentified. M232's ACK pacing only bypasses it.
- `BT L2CAP ping` on the Mac source is 20 s now; keep the Windows test copy in sync if it is regenerated.

## 8. 2026-12-12 re-run with the SD card inserted

Same station and DUT, second shift. The board was already booted at `root@imx93frdm`, the SD card was inserted (`mmcblk1`, 28.9 GB, mounted at `/run/media/mmcblk1p1`), and `eth0` / `eth1` both reported `UP LOWER_UP` in `ip link` but had no cable between them. The driver enabled every row except the four already-satisfied preconditions (`Power On DUT`, `Boot wait for prompt`, `Acquire root shell`, `Kernel check`), so 37 of 43 run steps executed.

Run: `projects/fct_frdm_imx93/runs/FRDM-IMX93-1104_i.MX93_FRDM-IMX93_RevA_EVT(Proto-1)_20261212-192741/`

| Result | Count | Rows |
|---|---|---|
| PASS | 34 | Deploy test assets; Load RF drivers; Wi-Fi connect / RSSI / Ping / iPerf (278.8 Mbps); BT discoverable / RSSI (−36 dBm) / L2CAP; FAT Root privilege / Board-SoC / Memory / memtester DDR / **Storage (MMC/SD)** / Network interfaces / Ethernet throughput / USB sysfs / U-disk presence / U-disk speed / ALSA / MQS / PDM / HDMI connector / HDMI visual / Wi-Fi / Bluetooth / I2C / GPIO / CAN / UART / Thermal / LEDs; Pull FAT log; Power Off DUT |
| FAIL | 1 | FAT: Ethernet ports |
| DONE (command rows) | 2 | Prepare asset dir; Cleanup assets |
| Skipped preconditions | 6 | Power On DUT; Boot wait for prompt; Acquire root shell; Kernel check; plus the two ICT-only steps |

Overall result: **FAIL**, caused only by `FAT: Ethernet ports`.

### 8.1 What this closes

- **SD card branch**: `FAT: Storage (MMC/SD)` is now **PASS**. The previous `has_sd: false` FAIL was the missing card, not a code defect.
- **1.2 MB serial deploy**: **PASS** in 113 s (`19:27:44 → 19:29:37`) at 921600 baud with `CHUNK_B64 = 4000`. All four files matched their MD5 on the DUT and the zip unzipped to `/root/fct_assets`.
- **Pull FAT log**: **PASS**, 214,189 bytes written to the run directory in 125 s (`19:39:22 → 19:41:27`). The console-buffer loss seen in the first shift did not recur with the M232 pacing.
- **M236** replaces the 512-char chunk with a 4000-char chunk. The whole `PUT_CHUNK` line stays below the DUT's 4096-byte canonical line limit; at 512 chars the per-line shell overhead alone exceeded the 300 s deploy budget. The full push was measured at 232 s at 115200 and 113 s at 921600.

### 8.2 Still failing — fixture, not code

`FAT: Ethernet ports` fails because `eth0` reports `link=no` and `eth1` returns `netlink error: Device or resource busy`:

```
[LINK ] eth0: N/A, duplex=None, link=no
[ERR  ] ethtool eth1, rc=75
[FAIL ] Ethernet ports: One or more Ethernet ports failed validation
```

The FAT checklist for this row requires `eth0 ↔ eth1` to be joined by a known-good cable or the factory loopback fixture. `FAT: Ethernet throughput` passes (15.64 s) because it configures the pair in network namespaces, which does not create a physical link. Connect the loopback and re-run this single row; no code change is planned for this result.

### 8.3 Test-debt status after this run

| Item | Status |
|---|---|
| M234 lost-ACK retry | Committed on Mac (`3b33882`), replayed on the station through the successful deploy and pull |
| M236 chunk size | Committed on Mac (`6641fa1`), validated by the 113 s deploy |
| Console RX loss root cause | Still open: `multi_console.on_data` has an unbounded `bytearray`; M232's ACK pacing bypasses the symptom |
| `BT L2CAP ping` 20 s on the Windows copy | Present in this run and PASS |
| Ethernet ports | Open until the `eth0 ↔ eth1` loopback is fitted |
