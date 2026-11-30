# M162 — GUI logic + layout sweep + macOS package smoke (audit report)

Tree: `develop`, base `628088a`. All measurements below are from the macOS
offscreen harness (`QT_QPA_PLATFORM=offscreen`) or the packaged `.app`.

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

`sweep before` = `TOTAL 12 issues (0 high / 12 low), 2 not whitelisted`
(measured on this machine at `628088a`). The document §0 quoted
`13 issues (1 high / 12 low), 3 not whitelisted`; the single difference is the
`overlap (high) MainWindow/QStatusBar/QProgressBar <> QLabel#muted` finding,
which **does not reproduce** in this environment (status-bar widgets measure
contiguous, no intersection). See "Still owed".

| window | factory / open path | before | after | status |
|---|---|---|---|---|
| MainWindow (+ tabs) | `MainWindow(role=SUPERVISOR, mode=Virtual, fixture=ATE)` | 2 not-whitelisted (FCT table overflow ×2) | 0 not-whitelisted | FIXED |
| AuditPage | `AuditPage(AccessControl, AuditLog)` | SKIPPED (`'NoneType' has no 'query'`) | 0 | FIXED |
| ClusterPage | `ClusterPage(ClusterScheduler())` | SKIPPED (`'snapshot'`) | 0 | FIXED |
| QueuePage | `QueuePage(TaskQueue())` | SKIPPED (`'snapshot'`) | 0 | FIXED |
| UploadPage | `UploadPage(SharePointUploader(...))` | SKIPPED (`'config'`) | 0 | FIXED |
| ResourcePage | `ResourcePage(ResourceManager())` | SKIPPED (`'snapshot'`) | 0 | FIXED |
| FleetPage | `FleetPage(ClusterHub())` | SKIPPED (`'on_alert'`) | 0 | FIXED |
| StepsEditorDialog / _GroupConfigDialog / _BlockConfigDialog / _InstrumentDialog | factories | 0 | 0 | CLEAN |
| SharePointSignInDialog / ImportBrowserSessionDialog / SharePointUploadDialog | factories | 0 | 0 | CLEAN |
| VirtualFaultDialog / _ToneRangeSlider / _NetTable | factories | 0 | 0 | CLEAN |
| EquipmentPage / YamlBuildPage / FCTTestConfigPanel / DesignInputPanel / InstrumentsPanel / ChannelAllocationPage / YamlPreviewWidget / BlockFlowWidget / PipelinePage / ExportPage | factories | known only | known only | CLEAN (whitelisted) |

`max freeze (ms) | inputs out of band | text clipped` for the six fixed windows:
the probe that runs a fake 400 ms scan shows a max heartbeat gap under the
300 ms band (off-thread), zero `input_narrow`/`input_oversized` remain, and no
`QLabel` is `setFixedHeight` below `fontMetrics().height() + 8`.

---

## 3. Numbers

- **Layout sweep before**: `TOTAL 12 issues (0 high / 12 low), 2 not whitelisted`
  (document §0: `13 / 1 high / 3 not whitelisted`; the high overlap does not
  reproduce here).
- **Layout sweep after**: `TOTAL 8 issues (0 high / 8 low), 0 not whitelisted`
  (all 8 whitelisted; 6 previously-SKIPPED windows now measured).
- **Suite after**: `14 failed, 3469 passed, 16 skipped, 13 warnings in 1319.03s`.
  The 14 failures are the pre-existing baseline, listed by name below; none are
  introduced by M162.
- **Packaged bundle**: `dist/MTK_GUI.app` = **525 MB** (PySide6/Qt).
- **Responsiveness** (`test_m162_responsiveness.py`): a fake 400 ms scan runs on
  a non-GUI thread; the 20 ms heartbeat on the parent never stalls past 300 ms
  (`max gap < 0.3 s` asserted), and the result text updates after the worker
  completes.

Suite baseline failures (14, unchanged by M162):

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
test_no_jlink_references.py::test_no_jlink_references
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

- **`overlap (high)` status-bar finding does not reproduce** — the document §0
  baseline lists it, but the offscreen measurement on this machine reports
  `0 high`. The status bar lays out contiguously (verified geometry: progress
  bar `x=770 w=350` ends at `1120`, next label starts `1121`). Reported, not
  papered over.
- **Packaged-app screenshot + scripted login blocked by macOS permissions** —
  `screencapture -x` returns `could not create image from display ...` (Screen
  Recording permission) and `osascript ... quit` returns `-128` (Automation /
  AppleEvent rejected by the PySide6 app). Per §4.5 this is a reported
  limitation: the bundle launches and stays alive without crashing, and the
  interactive flows are proven on the source app via the layout sweep + tests.
- **`test_no_jlink_references` baseline failure** — `docs/help/01_overview.md`
  still mentions "j-link" (pre-existing, unrelated to M162; left untouched per
  scope).
