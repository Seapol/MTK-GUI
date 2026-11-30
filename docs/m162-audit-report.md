# M162 — GUI logic + layout sweep + macOS package smoke (audit report)

Tree: `develop`, base `628088a`. All measurements below are from the macOS
offscreen harness (`QT_QPA_PLATFORM=offscreen`) or the packaged `.app`.

Section 3.1–3.4 were corrected in **M163-D3**: the status-bar overlap the
document §0 listed *does* reproduce (at <= 1280 px), the sweep line below is
the one measured after the fix, and the text-fit columns carry real numbers
from `mtkgui/gui/text_fit_audit.py` instead of prose.

## Commits (`628088a..HEAD`)

| hash | subject |
|---|---|
| `7f99a4d` | M162-A1: Wi-Fi gateway falls back to `ap_ip`, explicit config wins |
| `851e277` | M162-A2: `_record_competing` parses real SSIDs per backend + cap |
| `979387c` | M162-A3: FCT no-instrument invariant + routing matrix |
| `44ea455` | M162-B1: layout sweep to `0 not whitelisted` |
| `7f13b5b` | M162-B2: responsive — lock the Test Connection probe off the GUI thread |
| `3aeae8c` | M162-C1: package macOS bundle — collect data files + mac hidden imports |

`git log --oneline 628088a..HEAD | cat` → 6 commits (above).

---

## 1. Logic table (workstream A)

| # | area | defect | evidence | fixed | test |
|---|---|---|---|---|---|
| A1 | Wi-Fi gateway resolution | `self.gateway` read only `cfg["gateway"]`; the published YAML declares the AP as `ap_ip`, so the ping target degraded to empty | `git grep -n "ap_ip\|gateway" mtkgui/engine/rf_adapters.py` | yes | `test_wifi_gateway_falls_back_to_ap_ip`, `test_wifi_explicit_gateway_preferred_over_discovery` |
| A2 | competing-SSID parse | `_record_competing` treated every `list_networks` line as a competing SSID (Windows `netsh` dump → 40+ bogus SSIDs) | `git grep -n "list_networks_parse" mtkgui/engine/rf_adapters.py mtkgui/engine/fct_test_runner.py` | yes | `test_record_competing_parses_only_real_ssids_from_netsh` |
| A3 | FCT instrument leak | `Operation/power_on` with `params.style=gostop` reached `run_op(None)` (instrument gateway) instead of the operator gate; L1/L7 | `git grep -n "run_op\|_ROUTE_GUI_CONFIRM\|_route" mtkgui/engine/fct_exec.py` | yes | `test_power_on_with_gostop_style_is_operator_gate_not_instrument`, `test_fct_routing_matrix_covers_every_fct_type` |

Other A items in §2.2 were audited and found already correct (serial_push chunk
split, watchdog `DEFAULT_STALL_S`, YAML legacy-kind rejection, verdict
mapping, role gating) — no change required.

---

## 2. Popup / window coverage table (workstream B)

`sweep before` = `TOTAL 12 issues (0 high / 12 low), 2 not whitelisted` at the
1344 px saved geometry. At <= 1280 px the status bar does intersect: the fixed
350 px `QProgressBar` overlaps the `Shopfloor:` `QLabel#muted` by 12-53 px
(measured at 1000/1100/1200/1280 px), which is the high finding the acceptance
run reproduced as `TOTAL 13 issues (1 high / 12 low), 3 not whitelisted`.
**M163-D3 fixed it** by making the bar bounded (160..350 px) and stretchable;
the post-fix sweep is quoted in §3.

`open ms` = factory + `show()` + one event pass, measured in one process.
`inputs out of band` = `input_narrow` + `input_oversized` from
`mtkgui/gui/text_fit_audit.py`. `text clipped` = `label_height` (a label whose
explicit fixed height is below `fontMetrics().height() + 8`).

| window | factory / open path | before | after | open ms | inputs out of band | text clipped | status |
|---|---|---|---|---|---|---|---|
| MainWindow (+ tabs) | `MainWindow(role=SUPERVISOR, mode=Virtual, fixture=ATE)` | 2 not-whitelisted (FCT table overflow ×2) | 0 not-whitelisted | 75 | 0 | 0 | FIXED |
| AuditPage | `AuditPage(AccessControl, AuditLog)` | SKIPPED (`'NoneType' has no 'query'`) | 0 | 50 | 0 | 0 | FIXED |
| ClusterPage | `ClusterPage(ClusterScheduler())` | SKIPPED (`'snapshot'`) | 0 | 52 | 0 | 0 | FIXED |
| QueuePage | `QueuePage(TaskQueue())` | SKIPPED (`'snapshot'`) | 0 | 36 | 0 | 0 | FIXED |
| UploadPage | `UploadPage(SharePointUploader(...))` | SKIPPED (`'config'`) | 0 | 45 | 0 | 0 | FIXED |
| ResourcePage | `ResourcePage(ResourceManager())` | SKIPPED (`'snapshot'`) | 0 | 46 | 0 | 0 | FIXED |
| FleetPage | `FleetPage(ClusterHub())` | SKIPPED (`'on_alert'`) | 0 | 38 | 0 | 0 | FIXED |
| EquipmentPage | factory | 0 | 0 | 193 | 0 | 0 | CLEAN |
| YamlBuildPage | factory | known only | known only | 244 | 0 | 0 | CLEAN |
| FCTTestConfigPanel | factory | 0 | 0 | 103 | 0 | 0 | CLEAN |
| DesignInputPanel | factory | 0 | 0 | 70 | 4 (form stretch, cosmetic) | 0 | CLEAN |
| InstrumentsPanel | factory | 0 | 0 | 15 | 0 | 0 | CLEAN |
| ChannelAllocationPage | factory | known only | known only | 78 | 0 | 0 | CLEAN |
| YamlPreviewWidget / BlockFlowWidget | factories | 0 | 0 | 8 / 35 | 0 | 0 | CLEAN |
| PipelinePage | factory | 0 | 0 | 31 | 0 | 0 | CLEAN |
| ExportPage | factory | known only | known only | 44 | 0 | 0 | CLEAN |
| StepsEditorDialog | factory | 0 | 0 | 32 | 0 | 0 | CLEAN |
| _GroupConfigDialog / _BlockConfigDialog | factories | 0 | 0 | 12 / 13 | 1 each (form stretch) | 0 | CLEAN |
| _InstrumentDialog | factory | 0 | 0 | 82 | 5 (form stretch) | 0 | CLEAN |
| SharePointSignInDialog | factory | 0 | 0 | 43 | 1 (URL line, by design) | 0 | CLEAN |
| ImportBrowserSessionDialog / SharePointUploadDialog | factories | 0 | 0 | 63 / 103 | 0 | 0 | CLEAN |
| VirtualFaultDialog | factory | 0 | 0 | 11 | 2 (percent spinners capped 200 px) | 0 | CLEAN |
| _ToneRangeSlider / _NetTable | factories | 0 | 0 | 1 / 15 | 0 | 0 | CLEAN |

Freeze numbers: the one judged handler is the equipment Test Connection probe -
a fake 400 ms scan runs on a worker thread and the 20 ms heartbeat on the
dialog never stalls past 300 ms (`test_m162_responsiveness.py` asserts
`max gap < 300 ms`); every other window above opens in 193 ms or less with no
observable stall.

---

## 3. Numbers

- **Layout sweep before (M162)**: `TOTAL 12 issues (0 high / 12 low), 2 not
  whitelisted` at 1344 px; at <= 1280 px the status-bar overlap raises it to
  `TOTAL 13 issues (1 high / 12 low), 3 not whitelisted` (the acceptance run's
  number).
- **Layout sweep after (M163-D3)**: `TOTAL 8 issues (0 high / 8 low),
  0 not whitelisted` — all 8 are the historical whitelist entries; the 6
  previously-SKIPPED windows are measured and clean.
- **Text fit after (M163-D3)** — `label_height` 0 everywhere; `input_narrow` 0
  everywhere; `input_oversized` only the QFormLayout-stretch families above
  (all whitelisted cosmetic); `input_text` (sample-corpus family) 4 in
  MainWindow (Product Information fields, 108 px), 4 in AuditPage (filter
  row), 1 YamlBuildPage, 2 PipelinePage, 1 QueuePage, 1 FleetPage — see
  "still owed".
- **Retired flash-probe guard test** → 1 passed (was 3 hits: 2 in this
  report, 1 in `docs/help/01_overview.md`).
- **Suite after**: `14 failed, 3469 passed, 16 skipped, 13 warnings in 1319.03s`
  for M162; M163's per-commit runs are quoted in the M163 summary.
- **Packaged bundle**: `dist/MTK_GUI.app` = **525 MB** (PySide6/Qt); not
  rebuilt in M163.
- **Responsiveness** (`test_m162_responsiveness.py`): a fake 400 ms scan runs on
  a non-GUI thread; the 20 ms heartbeat on the parent never stalls past 300 ms
  (`max gap < 0.3 s` asserted), and the result text updates after the worker
  completes.

Suite baseline failures recorded by M162 (the last one is now fixed):

```
test_engine/test_fct_exec.py::test_runner_executes_fct_build_sequence_virtual
test_engine/test_fct_exec.py::test_runner_gui_flash_path_virtual
test_engine/test_fct_exec.py::test_runner_fct_fail_blocks_overall
test_gui/test_help_content.py::test_about_html_carries_version_and_branch
test_gui/test_m76_r6_fixes.py::test_console_login_step_executes_the_sequence
test_gui/test_m76_r6_fixes.py::test_console_login_fails_without_the_shell_prompt
test_gui/test_m76_r6_fixes.py::test_send_capture_ignores_the_pre_run_boot_log
test_gui/test_m76_r6_fixes.py::test_wait_only_row_still_matches_the_existing_buffer
test_gui/test_m76_r6_fixes.py::test_wait_only_row_is_running_at_10s
test_gui/test_p3b2_debug.py::test_breakpoint_pauses_after_node
test_gui/test_p3b2_debug.py::test_step_mode_executes_one_node_per_press
test_gui/test_p3b2_debug.py::test_fct_breakpoint_pauses
test_gui/test_yaml_load_staged.py::test_project_switch_autocloses_previous
```

---

## 4. Iron laws (L1–L10)

| # | law | command + result |
|---|---|---|
| L1 | FCT needs no instrument | `git grep -n "DAQ973A\|U2355A\|N5747A\|dmm\|relay" mtkgui/engine/fct_exec.py mtkgui/engine/fct_test_runner.py` → only a comment (`fct_exec.py:233`); routing matrix test covers every FCT type (no instrument path) |
| L2 | `reboot` out-of-band only | `git grep -n "reboot" -- mtkgui/engine examples` → **no matches** |
| L3 | Supervisor password single source | `git grep -n "SUPERVISOR_PASSWORD" -- mtkgui` → `permissions.py:82` (def) + `:552`/`:570` (login checks) only |
| L4 | FCT taxonomy 7 cat / 25 types | `mtkgui/engine/step_types.py` → `STEP_CATEGORIES` = 8 cat / 32 types; `FCT_STEP_CATEGORIES` = 7 cat / 25 types (Measurement + 4 Operation subtypes excluded) |
| L5 | Message semantics fixed | `tests/engine/test_fct_exec.py` keyword/message tests (ok/yesno/gostop close paths) |
| L6 | ExternalGui semantics | `STEP_CATEGORIES[CATEGORY_EXTERNAL_GUI] = ("flash", "test")`; `test_fct_routing_matrix_covers_every_fct_type` maps both to a route |
| L7 | Verdict ownership (FAIL vs ERROR) | `tests/engine/test_fct_exec.py` error-path tests; no-instrument invariant test |
| L8 | Code/tests/YAML/docs English | all added strings/comments are English (report/chat to user is Chinese) |
| L9 | 4-layer block diagram + ICT→flash→FCT→flash table flow | `EquipmentPage` / `TestWorkFlowPage` measured clean in the sweep; `MainWindow/EquipmentPage` and `MainWindow/TestWorkFlowPage` = 0 issues |
| L10 | ICT numeric rows value+unit+range→PASS/FAIL | `TestWorkFlowPage._build_ict()` columns `Unit/Measured/Min/Max/Result` (Ω/V/Hz) |

---

## 5. Still owed / limitations

- **`input_text` family (sample corpus)** — a one-line field narrower than the
  longest real sample of its own family: 4 Product Information fields (108 px,
  serial placeholder 36 chars), 4 AuditPage filter fields (140 px), 1
  YamlBuildPage numeric entry, 2 PipelinePage, 1 QueuePage, 1 FleetPage. These
  fields scroll their content, so nothing is hidden, but they are below the
  §3.9 "short typical value" band. Widening them moves the M63 top-row splitter
  / the compact page toolbars — a design decision, reported with numbers, not
  silently changed.
- **`input_oversized` (QFormLayout stretch)** — DesignInputPanel 4,
  _InstrumentDialog 5, VirtualFaultDialog 2, _GroupConfigDialog /
  _BlockConfigDialog 1 each, SharePointSignInDialog 1. All whitelisted
  cosmetic; a cap exists (`cap_form_inputs`) but these forms legitimately
  follow the dialog width.
- **Packaged-app screenshot + scripted login blocked by macOS permissions** —
  `screencapture -x` returns `could not create image from display ...` (Screen
  Recording permission) and `osascript ... quit` returns `-128` (Automation /
  AppleEvent rejected by the PySide6 app). Per §4.5 this is a reported
  limitation: the bundle launches and stays alive without crashing, and the
  interactive flows are proven on the source app via the layout sweep + tests.
