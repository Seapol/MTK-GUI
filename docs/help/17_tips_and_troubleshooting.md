# Tips & Troubleshooting

> **Where this chapter sits:** sixteen habits worth knowing before they cost a
> shift. Each tip is one paragraph plus the chapter that explains it in full.
> **Read next:** [FAQ](14_faq.md) when something is already broken.

## 1. Where your data lives

A station is one folder - `<station>\` with `app\`, `work\`, `projects\`,
`config\` and `logs\` inside it (`C:\MTK_Station\` in the shipped layout, the
repo root when you run from source). The split matters on upgrade:

- `app\` is replaced wholesale;
- `work\` survives - it holds `statistics\`, `sharepoint\` state, `state\`
  (Yaml Build resume / drafts) and the SPF index;
- `projects\` survives and is the default report root
  (`projects\<PROJECT>\runs\<run-id>\` unless `Settings > Report Folders…`
  points elsewhere);
- `logs\event\` survives, outside the work dir;
- `config\` is **replaced** by a package upgrade - `permissions.json`,
  `settings.json`, `report_paths.json` and the station file return to the
  factory defaults.

**More:** [Windows Deployment](18_windows_deployment.md).

## 2. One editor for YAML

Use the **Yaml Build** page. The MTK ICT Sheet export exists for reviewing a
plan offline and for editing preset values and limits; the YAML is the source of
truth. A plan is only really changed when the YAML says so.

**More:** [Yaml Build](09_yaml_build.md) and
[Case Editor & Configuration](13_case_editor_config.md).

## 3. Excel round-trip rules

A release-exported MTK ICT Sheet carries a structure fingerprint. Only preset
values and limits may change; adding, removing or reordering a sheet, header or
net is refused on import (`The sheet layout changed: expected ..., found ...`),
and an import always starts a **new build** from node 01 - it never edits the
open model. Re-export from node 07 instead of repairing the workbook by hand.

**More:** [Yaml Build](09_yaml_build.md) and [FAQ Q13](14_faq.md).

## 4. Console output keeps its colours - also on paper

The DUT console is rendered with its ANSI colours, and the PDF appendix is
compacted (`\r` / `\b` replay, blank and repeat folding) and capped at 10 pages
(900 wrapped lines). The full transcript is always written next to the PDF:
`console.log` (UTF-8) and `<pdf name>_console_log.txt` (ASCII dump).

**More:** [Console](10_console.md), section *Console Log Area*.

## 5. `fat.log` wins

When a run pulls `fat.log` from the DUT, the report appendix renders that file,
not the console capture. Without a pulled `fat.log` it renders the console
transcript. The run folder tells you which one was used - `fat.log` or
`console.log`.

**More:** [Example FCT](16_example_fct.md), section *The FAT block: one suite
run, then 25 read-out rows*.

## 6. The Shopfloor light

One lamp in the status bar reports the SharePoint session state. Grey = off or
the first Session Check has not run yet; green = the last check or manual
upload succeeded; amber/yellow = a check failed and a retry is scheduled, or an
upload is in progress; red = the failure threshold was reached and automatic
probing stopped. Hover it for the exact reason.

**More:** [FAQ Q15](14_faq.md) and
[SharePoint & Bitbucket](19_sharepoint_and_bitbucket.md).

## 7. Uploads retry by themselves

The run-end upload sends the completed DUT report files for the loaded project
to `<Remote folder name>/<Core ID>/`, and a startup pass retries anything the
previous session left pending. You can work the station upload manually without
running a unit: `Report > SharePoint Upload…` opens the dashboard; `Config` →
page 2 lists the local DUT report folders per Core ID, where `Sync Now` sends
new/changed files and `Pack & Upload Now` sends one Delta ZIP per enabled Core
ID using the saved push scheme.

**More:** [SharePoint & Bitbucket](19_sharepoint_and_bitbucket.md).

## 8. Exit waits for the upload

Leave the GUI with `File ▸ Exit`. A running upload worker is waited for up to
three seconds, then stopped so the window can close; killing the process instead
can cut the upload and leave a partial file on the share.

**More:** [Menus Reference](03_menus.md), section *File*.

## 9. Statistics are per project and per month

The history is one `work\statistics\<PROJECT>\<YYYY-MM>.jsonl` file per month.
A failed write is a `WARNING: statistics record not saved: ...` line in the
Event Log and never stops the run.

**More:** [Reports & Logs](11_reports_logs.md), section *Statistics*.

## 10. A run with no measurement is not counted

The run-end hook only records a unit when the page's `cycle_times` list is
non-empty, so browsing without a real run does not pollute the yield. Load a
plan, run it, and the unit is counted once.

**More:** [Test Work Flow](04_test_workflow.md), section *Run Control*.

## 11. Host Wi-Fi and Bluetooth tests are adapter-bound

They read through `netsh wlan` and the WinRT BLE scan (bleak): Airplane mode
yields zero results, a classic-only dongle cannot see BLE advertisements, and
`WLAN AutoConfig` must be running. Never run them on the NIC that carries
instrument traffic.

**More:** [Station Equipment](07_station_equipment.md) and
[22. FCT Step Types](ref/22_fct_step_types.md) (`Wifi` and `Bluetooth`).

## 12. Virtual mode is for training

`Virtual` simulates the ICT instrument measurements (and the serial DUT console);
FCT always runs against real hardware - the real DUT plus the Host PC Wi-Fi /
Bluetooth and the Wi-Fi router. The fault injector is a Supervisor tool inside
Virtual mode.

**More:** [Test Work Flow](04_test_workflow.md), section *Virtual mode*.

## 13. `FAIL` is the board, `Error` is your station

A row that never produced output - a console still busy with the previous
command, an instrument backend throwing, a budget elapsing with nothing captured
- is reported as `Error`, not `FAIL`. Admitting a board is honest only when the
DUT actually answered something wrong. Read the Event Log line next to the
verdict before you blame either side.

**More:** [Test Work Flow](04_test_workflow.md), section *Common errors and
recovery*.

## 14. A skipped row is a coverage decision, not a deletion

When the rack cannot perform a test (an AP that isolates clients, no paired
Bluetooth peer, no loopback jumper), tick `Not test` / `Not tested`, keep the
row, and write the reason in the row's comment (right-click the row,
`Edit comment...`). The run reports the row as `IGNORE` and the gap stays visible
in the table and the report. Coverage you cannot see is coverage you do not
have.

**More:** [Test Work Flow](04_test_workflow.md), section *FCT Test Cases*.

## 15. The row budget must outlast the work inside it

A 10 s BLE scan inside a 15 s row can only end in `budget exceeded ... (no
verdict)` -> `Error`. Size the budget at least a couple of seconds above the
sub-timeout it wraps, and watch the Event Log for the advisory
`WARNING budget ... <= declared sub-timeout ... - raise the row timeout`.

**More:** [Test Work Flow](04_test_workflow.md), section *Common errors and
recovery*.

## 16. Every powered row reading ~0 V means the supply, not the board

`Power On DUT` sets no voltage - it is a passive state row. The PSU output and
current limit live in **04 · Station Resources**. Left empty, the supply stays
off and the whole powered column fails together (`DCV = 0.001 V but PSU output
is OFF`), clocks included (`0 Hz (DUT unpowered)`). Fill the Station Resources
card before blaming the DUT.

**More:** [steps/04 Station Resources](steps/04_station_resource.md).
