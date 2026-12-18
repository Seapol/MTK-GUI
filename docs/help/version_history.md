# Version History

Release log of the MTK GUI. The GUI version starts at
**v1.0.0.0**; at any time the application carries exactly ONE
version - the current release version.

**Versioning rule** (user directive 2026-10-14):

- `develop` commits are NOT recorded in this log and do NOT bump
  the version - between releases the GUI keeps showing the current
  release version.
- A **Release** bumps the four-segment version number, gets its own
  git commit (Release commit), and records its changes as one entry
  in this file. The release entry is reviewed by the owner BEFORE
  the release is committed and published.

Entry format:

```text
## v<MAJOR>.<MINOR>.<PATCH>.<BUILD> - <YYYY-MM-DD>
- <change>
```

## v1.0.0.0 - 2026-10-14

- Initial release baseline of the MTK GUI versioning scheme.
- Feature set at baseline: ICT / FCT test execution engine with
  stop policies, breakpoints and Long Run; Yaml Build plan
  authoring (five-card block flow with embedded channel
  allocation, Excel import / export, Draft / Final publishing with
  archive); Equipment rack block diagram with
  DAQ973A / DAQM908A / DAQM907A / U2355A / N5747A; multi-channel
  serial / SSH console; Real-mode honesty (no simulation without a
  connected rack); DUT report / Event Log / Statistics; role and
  permission management; five GUI themes; Windows packaging via
  PyInstaller + GitHub Actions.

## Latest activity (2026-12)

GUI head: **`c62f25b` (M260) - 2026-12-18** on the local `develop`
branch (not pushed yet). A bundle built from the code head runs the
same test logic. This log itself rides docs-only commits after that
head (a commit hash cannot name its own commit).

- `M261` - User Guide refreshed end to end against `c62f25b`: chapters
  03-19, the seven node pages (`steps/01-07`) and the nine reference
  pages (`ref/20-28`) were audited against the current code, the
  `doc_history.yaml` ledger and image manifest were kept in step, and
  the stale screenshots were retaken headlessly on the Ocean theme
  (`06_yaml_design_input`, `07_yaml_parse_nets`, `07_station_equipment`,
  `11_power_rails`, `steps_04_station_resource`, `steps_06_build_fct`,
  `15_01-15_06`, `16_01`, `20_sharepoint_upload_dialog`). Wave 3
  acceptance fixes: the FAQ menu / run-folder paths and the 900-line
  appendix cap.
- `M260` - chapter 2 Getting Started rewritten against the real login
  dialog and run pages, with a fresh login screenshot.
- `M259` - chapter 1 Overview rewritten and its four screenshots
  retaken; the User Guide gained the `doc_history.yaml` code-baseline
  ledger and the `tools/doc_freshness.py` checker.
- `M258` - the iron-rules gate skips the shipped examples folder, so
  packaging no longer needs a manual delete.
- `M257` - the login dialog is destroyed right after `exec()`, removing
  the exit-time access violation (#119).
- `M256` - SharePoint REST uses the canonical web, a POST digest and a
  folder fallback, and prints the real failed request.
- `M255` - node 06 sequence editor unified and step parameters
  clarified; Router Wi-Fi AP profiles are stored and the Equipment host
  info is filled from them.
- `M254c` - Test Work Flow became four tabs (ICT / DAQ / FCT / Console)
  with the new FCT table and case viewer, a compact header with a serial
  gate, and the three stalls removed; release 1.0.0 examples staged
  beside the exe.
- `M254a / M254b / M254h` - Overall Flow EN no longer logs on every
  login and the node lock banner is one line; node 02 restores the
  saved parse and keeps its table frame, node 03 fits without
  scrolling, SharePoint settings moved to their real homes; the
  96317 / 97122 ICT examples ship, plan PSU setpoints are applied on
  load, and FCT release power rows stay single.
- `M253` - the whole picture set was retaken on the **Windows bench PC**
  with `QT_QPA_PLATFORM=windows`: the offscreen set rendered every CJK
  glyph as a box on Windows, and a Virtual run now fills the ICT table
  with real simulated measurements and a real rails waveform. The capture
  run needs a real platform, so the Virtual notice skips its modal under
  `MTKGUI_NO_MODAL_NOTICE=1` (`mtkgui/main_window.py`, guard in
  `tests/gui/test_help_content.py`), and the station identity is
  desensitised to `STN-DEMO-01`.
- `M252d` - the seven node pages were re-entered with the page they
  describe: the blank line between every hard-wrapped line made each
  sentence its own paragraph, and a relative `*.md` link rendered as
  literal text. The renderer now resolves a chapter link to the sibling
  page (`mtkgui/gui/help_content.py`, guard in
  `tests/gui/test_help_content.py`), and `{#anchor}` markers that never
  rendered were removed from the eight reference chapters.
- `M252c` - chapters 14-19 rewritten: the FAQ gained an index, both
  worked examples were recounted against the shipped YAML (ICT demo 34
  rows / 31 enabled; FCT rev 1.3.2 43 rows, FAT block rows 15-40), the
  tips chapter points at real sections, and the deployment chapter now
  states the `<station>\app` + `<station>\work` sibling rule.
- `M252b` - chapters 08-13 rewritten: Yaml Build became a page chapter
  that links to the node pages instead of copying them, the Case Editor
  chapter was rewritten against the real English labels
  (`Save changes (snapshot + audit)`, `Lock case`, `R-GND / Voltage /
  Power-up timing tests`), and Reports / Audit lost their dead
  `DUT Report` folder and `Generate Report...` menu name.
- `M252` - chapters 1-7 rewritten as task-first pages: Where this chapter
  sits / Read next intro, numbered steps, page-only reference, one error
  table. Drift fixed with code evidence: Report menu items, `Save Yaml
  (current file)`, five themes, `event_<PROJECT>_<ts>.log`, and the
  version label from `mtkgui/gui_version.py`.
- `M251` - every module page carries a Help button
  (`mtkgui/gui/help_entry.py`, objectName `pageHelpButton`): Test Work
  Flow, the Yaml Build wizard, Reports, Audit, Case Editor and Config.
- `M250d` - the console scrollback budget is documented as the 5000-line
  per-channel view, not as a lost transcript.
- `M250c` - opening a project shows work instead of freezing the window.
- `M250b` - the console scrollback is bounded so a full shift stays
  responsive.
- `M250a` / `M250` - documentation drift batch: `Reset Background` and
  `DUT Report` folder removed everywhere, `Reset` / `Add to list` kept,
  the release file name and revision rules aligned with node 07.

- `M249a` - the Virtual-mode vocabulary test runs off a tracked plan
  instead of a fixture invented inside the test, so the suite exercises
  the same code a bench run does.
- `M249` - the DUT report carries a **TEST TIME** column and separates
  the PASS / FAIL / ERROR inks, so a reviewer can tell a judgement from
  a timestamp. The Virtual vocabulary follows the same wording.
- `M248` - the one-shot FAT suite contract is pinned: one `fat.py` run
  feeds every FAT row (see M238), and a second run is not allowed to
  re-derive rows behind the first.
- `M247` / `M247a` / `M247b` - the DUT console appendix is compacted
  with generic terminal rules and paged one row per line, and a cluster
  soak is compared against a serial baseline instead of a hand-picked
  number.
- `M246` - two drafts are compared by wall-clock time, not by
  `mktime`, so a draft saved before and after a DST change keeps its
  order.
- `M245` - the yamlbuild suite runs on Windows as well as macOS: the
  paths, fonts and line endings it asserted were true of one platform
  only.
- `M244` - the six Windows UI layout items from the 2026-12-12 review
  are closed (M243 recorded the debt and the GUI test font
  requirement first).
- `M241` / `M242` - GUI and roundtrip tests are isolated from
  station-local state (`work_dir` stores, station config), so a test PC
  with a real station file no longer changes a test result.
- `M240` / `M240a` - test assertions are platform-correct and the
  Windows host CLI path has its own coverage; `cmd` echo lines are
  trimmed out of the stderr split.
- `M239` - framed console channels are paced instead of written one
  character at a time, which is what the DUT line limit needs (M236).
- `M238` - one `fat.py` run feeds every FAT row of the walkthrough, so
  the record is one execution, not a composite.
- `M237` - the DUT report separates the verdict inks (PASS / FAIL /
  ERROR) from the body text.
- `M233` - the FCT-only YAML closes at the hardware-validated state and
  the row accounting is explicit in the records (45 rows in rev 1.3.1;
  rev 1.3.2 settles at 43 after two FAT rows merged into the dmesg scan).
- `M231` / `M232` - **Pull FAT log** writes `fat.log` into the run
  folder and host-paced ACKs are sent every console chunk.
- `M229` / `M228` / `M227` / `M226` - iperf3 JSON parsing survives a
  replayed console: transport control bytes and colon-terminated
  fragments are repaired first, and the parser waits for the JSON root
  brace instead of the `sum_received` key.
- `M225` - host CLI output is decoded as UTF-8 and falls back to the
  Windows OEM code page.
- `M221` / `M222` / `M223` / `M224` - the FCT Wi-Fi path requires a
  real association before the ping stage, waits on the current
  association instead of a neighbourhood scan, waits for the gateway
  data path and falls back for Windows RSSI, and uses the platform's
  own ping loss token.
- `M219` / `M230` - the BLE name the FCT RSSI row expects is
  advertised, and the host Bluetooth address is filled from the adapter
  while an unknown token is kept.
- `M216` - **iperf3 ships inside the bundle** (`tools\iperf3` in the
  Windows spec), the BT L2CAP tri-state is explicit, and the platform
  split is documented.
- `M212` / `M213` / `M214` - a plan-only FCT apply re-attaches the
  node-04 power rows, clocks are classified by kind at node 02 and
  allocated by rack capability at node 04, and clock values speak kHz
  end to end (Hz only at the driver boundary).
- `M203` / `M203b` / `M204` / `M205` - node 07 becomes the single
  release gate, Route B imports the minimum common set, and the clock
  rule grants a point inside 6 MHz.
- `M201` / `M202` - the node 06 sequence audit adds the read-only
  **Run variables** block, and node 07 gets its Apply & Save audit,
  export gates and concept map.
- `M199` - nodes 01-04 close: Route B validation, strict limits,
  Station Resource naming and the CLI flash idle timeout.
- `M196` / `M195` / `M194` / `M193` / `M193b` - the 2026-12-07 UI
  feedback batch, host wired-IP detection on macOS and Windows, Host PC
  auto-detect with clarified SSH DUT fields, the five-tab console with
  batched FCT capture, and the equipment cleanup with runtime console
  ports.

## Earlier activity (2026-11)

GUI head for this block: **`4974c85` (M156) - 2026-11-26**.

- `M156` - a node window can walk backwards, and every node explains itself.
  `← Back: <previous>` (objectName `nodeBackButton`) is the leftmost footer
  action, closes the window without writing a draft and re-opens the previous
  reachable node, skipping the Route C gap exactly like `Next` skips it
  forwards.  A `?` button (objectName `nodeHelpButton`, 44 px, drawn glyph)
  opens `docs/help/steps/<NN>_<node>.md` - one page per node with what the
  step produces, the prerequisite, numbered steps, the lock check and the real
  refusal messages - rendered by `help_content.open_step_help` and kept out of
  the User Guide chapter order on purpose.
- `M155` - node 02 parses with visible feedback.  The toolbar button is now
  `Parse nets` (objectName `parseNetsButton`), because "Re-parse" implied the
  first run had happened somewhere else; a Route A parse drives a determinate
  0-100 % foreground bar with the parser's stages, reads the live path typed on
  node 01 (the old code read only the saved model, so a fresh path parsed
  nothing and the button looked dead), and a missing file or an unparseable
  netlist now names itself in a modal warning plus a red summary line instead
  of a silent grey note.  Move Up / Move Down are two drawn arrow icons in the
  gutter between the tables (objectName `moveRowUp` / `moveRowDown`), and the
  two tables split the freed width with `Net Name` holding its whole header
  rather than being squeezed to "let Nam".
- `M154` - the footer padlock of every node dialog is an icon, not a label:
  a 44 px square shows a drawn padlock only - closed once the module is
  locked, shackle swung open while it is not - and clicking it flips both
  the node state and the drawing.  The glyph is painted from vectors at
  1x and 2x because a typed emoji renders differently on every platform (and
  not at all offscreen), and the two states share one set of coordinates so
  they cannot drift apart.  The state also lands on a `locked` property for
  tests and QSS, and the tooltip and accessible name spell the action out.
- `M153` - the Equipment page no longer lists `Boundary Scan Analyzer`: no
  driver implements it, so the grey `N/A` row only promised something that
  does not exist.  `Debugger` stays.  The row, its line in the Equipment
  chapter and its entry in the page test were removed together.
- `M152` - the Category cell holds "SE Clock" again: the combo's own
  sizeHint is measured before the cell widget is shown and comes back far
  too small, so the column is sized from the widest label measured with the
  cell font plus room for the arrow, the padding and the focus frame.  The
  sub-type pixel assertion went with it - the shared pytest session sizes
  that panel differently from the app, so the number it produced was neither
  a pass nor a failure of the real layout.
- `M151` - the label allowance is 18 px, the value that carries both
  platforms: the delegate's padding is not in `visualItemRect`, and Segoe UI
  runs a few pixels wider than Helvetica, so neither a fixed 12 px nor a
  measured decor held on both.
- `M150` - the 11 px / 10 px table and header sizes moved from the
  stylesheet onto the widget fonts.  A `font-size` in the QSS overrides the
  widget font when Qt paints but not what `QFontMetrics` measures, so
  columns were sized for one font and drawn in another - one character short
  on a 125 % display.
- `M149` - the label allowance grew from 8 px to 12 px: a cell spends its
  padding either side plus the grid line, and 8 px left "clock_single" at
  "clock_sin...".
- `M148` - the short label columns are sized by their widest value instead
  of their header, which is why "clock_single" elided; the net name keeps
  the remaining width and elides with a tooltip, and only gives space back
  when it would drop under 90 px.
- `M147` - the Category column reserves the widest category plus the margin
  the combo actually needs, which is not what the header font suggests.
- `M146` - the Category column is settled before the other six share what is
  left; sharing first scaled it back down to 66 px and clipped every combo.
- `M145` / `M144` - two attempts at a font-derived assertion for the label
  column are recorded here because they were wrong: the pytest session and
  the bench disagree on what the same string measures, so the number could
  not be derived from a font at all.
- `M143` - node 02 keeps its values readable with real data: the
  Category cell is a combo box, yet the column was sized from the header
  text alone and clipped every value to "Po" / "Ot" once a netlist filled
  the table; the column now reserves the widest category plus the arrow,
  and the combo sizes itself to its longest entry instead of a fixed nine
  characters (that hint was eating the net name column).  The deferred
  column fit also moved onto a panel-owned timer so a panel closed before
  the event ran can no longer fire into a deleted widget.
- `M142` - node 02 fits its tables on the first show: an empty netlist
  never resized the two tables, so they kept Qt's ~100 px default columns
  and each carried a horizontal bar plus a clipped last column - even
  though the dialog was wide enough.  The columns are now fitted when the
  panel is shown, when the viewport width is actually known.
- `M141` - Close Yaml also forgets the project's draft: the nodes keep a
  restart-safe draft (`config/yamlbuild_state.json`) and the reset used to
  leave it on disk, so the next launch reloaded the project that had just
  been closed.  `store.forget_project_state()` drops exactly that entry;
  the Yaml Build tests now pin their draft store to a temporary directory.
- `M140` - project isolation: Close Yaml (and loading another file) drops
  every project fact - parsed nets, channel allocation, ICT / FCT
  sequences, firmware and equipment config, marks, locks - because the
  reset used to clear only the module parameters and the state load
  merged instead of replacing.  The wizard rebuilds all seven panels, so
  an FCT-only project can no longer show the previous ICT project's nets
  or steps.  Nodes 02-07 print the current project on their first line
  (`Project / Core / SW / HW / Batch`); node 01 states that unlocking it
  keeps the same file and that node 07 decides overwrite vs save-as.
- `M139` - the Yaml Build flow loses its sharp edges: node 07's footer
  `Apply_Save yaml` now validates and writes (it used to only close, so
  it looked like a save that never happened) and locks 07 on success;
  `Next` reads `Lock & Next: <target>` and performs check + lock + jump
  in one click; locking node 01 parses the Route A netlist so node 02 is
  review only (`Re-parse nets…`); an Unlock closed without editing
  restores the locks it released; node 04 marks itself as the plan-level
  channel assignment with connections on the Equipment page.
- `M138` - the Equipment hardware list now fits a 900 px page without a
  vertical scrollbar: tighter group/body margins, tighter Config-button
  padding (same 26 px height), left column reserves the body width.
- `M137` - the node 02 window fits a default window without scrollbars:
  the two net tables share one grid row (identical height, note under the
  right table), columns share the table width instead of fixed 735 px, the
  headers/cells use a compact table font, and the dialog chrome allowance
  grew from 120 to 200 px.  The Equipment left column also reserves the
  body's own minimum width so the Config buttons are no longer clipped
  behind the (deliberately off) horizontal bar.
- `M136` - the Equipment left list nests `Debugger -> Boundary Scan
  Analyzer` under `Instruments`; both optional instruments stay greyed
  (`N/A`, not developed) and the analyzer is kept out of the test-module
  descriptions until its driver exists.
- `cb2573e` (M135) - the node padlock now names the action: `Lock` while
  the module is open (click = validate + lock), `Unlock` once it is
  locked. `Apply_Save yaml` is removed from nodes 01-06 - they close with
  `Exit` and keep writing what you type into the model; the YAML file is
  written on node 07 only.
- `cf50079` (M134) - Route B is labelled `ICT Excel Spreadsheet
  (Traditional)`.
- `0092b0a` (M133) - User Guide rebuilt for the seven-node wizard:
  node 01-07 descriptions, node 02's two-table parse view, node 03-04-07
  pages, the three-page tab list, and every Yaml Build / Console
  screenshot re-shot from the current code.
- `d1c0248` (M132) - Console drops the `Quick:` row: the dropdown plus
  `Save Cmd` / `Clear Cmd` and the `quick_commands.py` store are gone;
  `Font...` moves to the right end of the Send row, Tab completion keeps
  the sent history plus the AT catalog
- `c416481` -> `4b696fb` (M131) - node 04 Station Resource (formerly Equipment Config) becomes a
  seven-card launcher with one dialog per module; `Instruments` gates
  the other six (`LOCKED`); node dialogs size themselves from the
  panel's minimum height plus a 120px chrome reserve, so the four card
  rows fit without a scrollbar
- `1efcda8` (M130c) - read-only node and unchecked firmware slot force
  grey text on every child widget, not just the controls
- `2719f07` / `6a6ecf4` (M130) - node 03 keeps a single Pass keyword,
  the duplicate working-directory row is gone, disabled inputs are grey
  through the theme
- `1d89a66` / `e681264` (M129) - node 02 lays `Parsed Nets` and `Other
  Nets` side by side, 560px each
- `d02ee3a` (M128) - node dialogs are sized after layout activation, so
  node 01 is never clipped
- `b8c9c45` (M127/M128) - node dialogs own `Save Draft` / `Next`,
  padlocks, colour-coded cards and `Empty` / `Edited` / `Completed` badges
- `087d590` - design input two-column meta, revision dropdowns,
  side-by-side blocks
- `f58dd8b` - `File -> Restart GUI` restarts through the normal exit path
- `e01b6d5` - performance timing log on by default, runtime switch,
  stall watchdog and the live viewer
- `e165fd2` / `caaea2c` (M124) - node dialogs resizable and scrollable,
  capped inputs, `Next` inside the dialogs
- `d5f5fd0` (M123) - SharePoint REST calls follow the web that owns the
  folder
- `3ef9e3b` -> `d2395fe` (docs) - packaged builds name their commit and
  the User Guide is rebuilt against the live page

The complete commit-by-commit list follows below; release entries stay
above it, because `develop` commits do not bump the version.

## Development milestones (not releases)

Engineering traceability only: these are `develop` commits. They do
NOT bump the version and do NOT change what the application reports
as its current release.

- **M6** (2026-10-23, `7a179b6`) - BOM import in Design Input
  (`design_input.bom_file`; the shared `ict/netparse/bom.py` library
  serves both the GUI and the headless CLI); the Control IO DIO pool
  moved to the U2355A `DIO01` - `DIO24` (24-channel capacity,
  over-capacity reported as `gpio=24 (+4 over capacity)`, DAQM907A
  DIO stays fixture-reserved); the unused `mtkgui/gui/designinput/`
  package removed.
- **M7** (2026-10-23, `e7930ef`) - `U2355A DIO Read` (reference level
  log, always `Done`) and `U2355A DIO Write` (drive with
  `Channels` + `Pattern`) standard operations; DIO Write isolation
  preflight with three notice levels (not isolated / cannot confirm /
  passive-only), `Cancel` + `Force-Continue` modal and headless
  refusal; netparse `isolated` / `active_drivers` evidence in CSV,
  JSON and the Test Plan evidence markdown; the old 24-channel
  walking GPIO template row removed from the Test Work Flow page.
- **M8** (2026-10-26, `develop`) - Yaml Build page hang fix: the
  Channel Allocation tables refresh through a content fingerprint
  (`sha1` of the testable nets + allocation state), so re-entering
  the page no longer rebuilds all three tables unconditionally (800
  nets: 0.43 s full rebuild -> ~0.005 s on an unchanged model, with
  3 regression tests); `save_to_model` skips the write when the data
  is unchanged and re-renders only the visible rows on a hit.
- **M9** (2026-10-26, `develop`) - `File > Load Yaml…` now shows a
  **modal progress dialog** (`Loading project…`, staged 5 / 25 / 45 /
  95 / 100 %), mirroring the same stages on the global status bar, so
  large project loads (e.g. the 537 KB / 800-net 96624 plan) no
  longer look frozen.
- **M10** (2026-10-26, `develop`) - SharePoint sign-in bypass for
  tenants that reject the embedded login (e.g. AD account validation
  failures): `Open in System Browser` signs in outside the app and
  `Import Browser Session...` imports the `FedAuth` / `rtFa` cookies
  copied from the browser (F12 > Application > Cookies) with a site
  host check, followed by an automatic Test Connection. New dialog
  strings (`not signed in - use Connect & Sign in, or sign in in your
  own browser then Import Browser Session`) and 6 new unit tests.
- **M11** (2026-10-26, `develop`) - modal progress dialog for
  `Parse Nets for ICT` (progress bridge) and for the Auto-Channel
  Allocation card (four phases: power 33 % -> clock 33 % -> control
  IO 33 % -> validating 100 %); failures are caught and surfaced as
  an error dialog instead of a frozen GUI.
- **M12** (2026-10-26, `develop`) - every dialog of the application
  (21 QDialogs) re-checked for sizing and window controls: oversized
  dialogs are clamped to the work area (DialogCenterer cap 92% ->
  85%) and all dialogs gain **minimize / maximize** buttons plus a
  size grip (`mtkgui/gui/dialog_sizing.py`: `fit_dialog` /
  `enable_dialog_controls`), so bottom button rows stay reachable on
  high-DPI displays.
- **M13** (2026-10-26, `develop`) - startup splash
  (`mtkgui/splash.py`, tkinter launch window before the heavy
  PySide6 / QtWebEngine imports) was added, then **removed on request
  (2026-10-27)** - it flashed by too quickly on cold starts and the
  login window follows almost immediately; the timing marks
  (`splash shown` / `splash closed`) were removed with it.
- **M14** (2026-10-26, `develop`) - SharePoint browser-session
  workflow completed: `Open in System Browser…` now opens the site AND
  the `Import Browser Session…` dialog in one click (paste `FedAuth` /
  `rtFa` from F12 > Application > Cookies). An automatic Edge
  debug-port handover was implemented and then **verified blocked** on
  this company Edge (v156): `--remote-debugging-port` is ignored on
  the real profile (anti-debug protection), cookies are app-bound
  encrypted so a copied profile cannot decrypt them, and the
  `RemoteDebuggingAllowed` policies are locked - documented in the
  Help, the paste path stays as the working one on managed hosts.
- **M15** (2026-10-27, `develop`) - SharePoint Upload **temporarily
  disabled** (user direction): the `Report > SharePoint Upload…` menu
  item is greyed out with a tooltip, and the handler shows a notice
  instead of opening the dialog (double guard). The dialog, engine,
  state and Help guide stay intact; re-enable with
  `sp_upload_action.setEnabled(True)` in `main_window.py`.
- **M16** (2026-10-27, `develop`) - timing log upgraded from
  startup-only to **full-lifecycle performance logging**: session
  header per process run (time / pid / frozen / python version);
  **wall-clock timestamp column** per event (correlate slow deltas
  with the clock); category column derived from the label prefix
  (`ui:`, `twf:`, `testflow:`, `yamlbuild:`, `io:`, `page:` …) with
  explicit override; `[WAIT]` markers + waited-time on spans that wait
  for the OPERATOR; per-thread begin/end pairing (worker threads no
  longer cross-pair into false mismatches). Instrumentation now covers
  the runtime, not just startup: page switches, staged YAML load,
  YAML save (file pick + write), Auto-Channel Allocation, DIO-write
  isolation confirm, Parse-Nets Excel export / import (file pick), the
  Export page file pick, and the SPF / NET / BOM import file picks -
  every wait-on-user action is marked `[WAIT]`. `MTK_TIMING=0` still
  disables the file. 9 unit tests.
- **M17** (2026-10-27, `develop`) - Help **User Guide** chapters 15
  and 16 added: `15 · Example Build of ICT Test Case` (96317 /
  FRDM-IMXRT700: SPF / NET / BOM import -> Parse Nets -> limits
  review -> channel allocation -> build sequence -> save YAML ->
  export test-plan Excel for design review) and `16 · Example Build
  of FCT Test Case` (FRDM-IMX93: load the demo YAML -> Console /
  Wi-Fi / Bluetooth / Sequence editor -> DUT-side Linux script list
  (`/root/preflight.sh`, `/root/load_rf_drivers.sh`, `/root/fat.py`,
  `fat_result.json`, `fat.log`, `iperf3`) and the scp / sftp copy
  steps). Both chapters are driven by live GUI walks with 15 new
  screenshots (`18_01`…`18_10`, `19_01`…`19_05` - retired on
  2026-11-25 and replaced by the walkthrough shots of M122); the chapter
  mount list (`help_content.py` `CHAPTERS`) grows from fourteen to
  sixteen chapters.
- **M18** (2026-10-27, `develop`) - FCT SFTP result round-trip: the
  GUI FCT executor (`fct_exec.py`) now handles `sftp_get` / `sftp_put`
  rows (previously only the CLI demo runner did), supports the
  `{{dut_report}}` token in the SFTP local path (resolved to the
  `DUT Report` folder at run start), creates the local parent
  directory on demand, and **removes the DUT-side file after a
  successful fetch** - so `fat_result.json` / `fat.log` land in DUT
  Report every run and stale results can never leak into the next
  test. The FRDM-IMX93 demo YAML's "Retrieve fat_result.json (SFTP)"
  and "Retrieve fat.log (SFTP)" rows now point at
  `{{dut_report}}/...` instead of the macOS absolute path. 4 new unit
  tests (`test_fct_exec.py`).
- **M19** (2026-10-27, `develop`) - Packaging: **projects travel with
  the exe**. The Windows bundle now ships the whole `projects/` tree
  into `_internal\projects` (runtime products are stripped: `*.pyc`,
  `__pycache__`, `_run_work`, `reports`, `fat_result.json`,
  `fat.log`), and `resolve_tenant_base()` picks the projects workspace
  as `MTKGUI_TENANT_BASE` env -> `projects/` next to the exe ->
  built-in `_internal\projects` -> CWD `projects`; the post-Load
  auto-save follows the same workspace. **Output directory is now
  configurable**: `build_windows.ps1 -OutDir <path>` packages
  anywhere (`-SkipProjects` excludes the projects data, `-KeepRunning`
  skips the GUI auto-stop).
- **M77** (2026-11-06, `develop`) - Windows real-hardware runbook
  cross-reference: see `16 · Example Build of FCT Test Case`
  ("Windows real-hardware runbook") and `14 · FAQ` **Q17** for the
  Windows firewall setup; the same milestone makes the host ping
  cross-platform, makes the Wi-Fi connect step really consume its
  `timeout_s`, judges Bluetooth pair / A2DP on the DUT when the host
  CLI is unavailable, and auto-binds the SFTP `ssh` channel over the
  Wi-Fi DUT IP.
- **M78** (2026-11-06, `develop`) - timeout truth and run purity:
  one resolved wall-clock budget per step (the old 99999 ms clamp is
  gone, the Wi-Fi op budget covers association, the hidden 60 s iperf
  budget is gone, over-budget steps are aborted with
  `budget exceeded: Xs > Ys -> FAIL`), an application-level stall
  watchdog (`Tools > FCT Watchdog`, default 8.0 s, 0 = off, persisted
  across sessions), and **Console buffer semantics** - pressing Run
  clears the Console display and the channel read buffers before step
  1, one run reads only bytes produced during that run, the finished
  log stays on screen, and each report embeds exactly one run's log
  (see `docs/fct/B4-FCT-Execution-Design.md` §7.1).



- **M79** (2026-11-06, `develop`) - the sequence builder rejects a
  sequence that contains no real test (an operations-only plan is
  configuration, not a test plan).
- **M80-A** (2026-11-07, `develop`) - Equipment page layout pass:
  deletions, dialog merges, and the left column restructured.
- **M80-B** (2026-11-07, `develop`) - network mode selection with
  schema additions and auto-detect for the host/router links.
- **M80-C** (2026-11-08, `develop`) - mirror guard, mode-key
  preservation and the address-combo test fix.
- **M83** (2026-11-07, `develop`) - shared editor layout kit: every
  editor page is built from one set of spacing / button / dialog
  helpers instead of per-page magic numbers.
- **M84** (2026-11-08, `develop`) - `Tools > Config assets` removed;
  assets are project-owned.
- **M85** (2026-11-08, `develop`) - the Config assets panel and the
  `Sync from Equipment` helper removed.
- **M87** (2026-11-09, `develop`) - statistics history moved to
  `work\statistics\<PROJECT>\` as monthly JSONL.
- **M87-F** (2026-11-09, `develop`) - `append_run` shards by the
  record month, not the wall clock.
- **M90** (2026-11-08, `develop`) - the two Event Log entries folded
  into one Settings submenu.
- **M92** (2026-11-08, `develop`) - `Stop if any short` renamed to
  `Stop if any R-GND short`, so the policy names what it measures.
- **M93** (2026-11-08, `develop`) - the checked checkbox draws a real
  check mark in the indicator.
- **M95** (2026-11-08, `develop`) - the Console LEDs left the status
  bar; the channel state lives in the Console tabs.
- **M96** (2026-11-08, `develop`) - `DAQ CSV Data` entry removed and
  the report folders moved into Settings.
- **M97 / M98** (2026-11-08 / 2026-11-11, `develop`) - the
  supervisor password was briefly stored as a station hash (M97) and
  then restored as the single source constant in
  `mtkgui/permissions.py` (M98), so nobody has two places to change.
- **v2-0** (2026-11-18, `develop`) - housekeeping: the pending M99
  follow-ups landed before the v2 rework.
- **v2-1** (2026-11-18, `develop`) - **retired flash-probe vendors**:
  the five third-party debug-probe toolchains were removed everywhere;
  the acceptance is a grep test over `mtkgui/`, `tests/` and `docs/`.
- **v2-2 / v2-2b** (2026-11-18, `develop`) - config, settings and the
  event log moved out of the package into the station workspace, and
  the timing suite re-greened.
- **v2-3a** (2026-11-18, `develop`) - the seven-step Yaml Build shell
  landed; the tab presents it as five visible nodes (04 Build ICT is one
  editor, not three separate step pages).
- **v2-3b** (2026-11-18, `develop`) - node 01 rebuilt as three
  blocks: route select, product information, design files.
- **v2-3c / v2-3d** (2026-11-18, `develop`) - the demo clock row got
  its test point so 4 MHz routes to the U2355A counter, and the four
  suites the rebuild left stale went green.
- **v2-3e** (2026-11-19, `develop`) - the seven-step wizard mounted in
  the Yaml Build tab and shares one model with the page.
- **v2-4** (2026-11-19, `develop`) - Route B (traditional ICT Excel)
  importer plus the rules.v2 schema.
- **v2-5** (2026-11-19, `develop`) - node 03 Firmware Config panel.
- **v2-9a** (2026-11-18, `develop`) - the five fixture operations
  collapsed into one `Fixture Ready` verdict.
- **v2-9b** (2026-11-18, `develop`) - power rails captured with a
  DAQ AI `Start/End` operation pair, so the waveform is one run's
  data.
- **v2-9c** (2026-11-18, `develop`) - run without limits: rows report
  **TBD** and the board ends **Pending** instead of a false PASS.
- **v2-10** (2026-11-19, `develop`) - node 04 Station Resource
  (seven-tab model, panel, gate).
- **v2-11 / v2-11b** (2026-11-19, `develop`) - node 05 Build ICT
  sequence (flat model, six blocks) emitted as engine
  `ict_test_cases`.
- **v2-12a** (2026-11-19, `develop`) - Route A parse triggered from
  node 02's Parse button.
- **v2-13** (2026-11-19, `develop`) - `STEP_FLASH` became a one-class
  step type in the FCT model.
- **v2-14** (2026-11-20, `develop`) - `Message(Console)` OK also
  replies to the DUT console.
- **v2-15** (2026-11-20, `develop`) - the U2355A DIO Read/Write
  standard operations removed; GPIO drive/read/toggle is a test row.
- **v2-16** (2026-11-20, `develop`) - Command Snippet Helper with
  Linux / Windows CLI templates.
- **v2-17** (2026-11-20, `develop`) - node 07 Apply_Save Yaml panel
  (read-only preview plus publish).
- **v2-18** (2026-11-20, `develop`) - horizontal Yaml Build
  **flowchart** view with per-node dialog editing and jump-to-failed.
- **m100-A** (2026-11-21, `develop`) - Equipment left column:
  DUT group dropped, control board ungated, `mlan0` cleanup, optional
  placeholders.
- **m100-B** (2026-11-21, `develop`) - single-ended MUX default,
  one-wire SE resistance action, DIO split into `8R + 8W`.
- **m100-C** (2026-11-21, `develop`) - Peripherals split into
  **Host PC** and **Router** with an enable toggle and legacy
  migration.
- **m100-D** (2026-11-21, `develop`) - instrument LEDs moved to the
  left column, async `Refresh` and `Self-Test All`.
- **m101-A…E** (2026-11-21, `develop`) - Test Work Flow rework:
  `STEP_FLASH` names for the default flash rows, 2x2 body layout with
  chevron collapse, read-only float view on double-click, Console as
  a tab widget with the Command Helper, fixed 350 px status progress.
- **m102a / m102b** (2026-11-22, `develop`) - Route C: headless
  parser for the MTK ICT Excel Sheet, import on node 01, read-only
  skipped node 02.
- **m103a / m103b / m103c** (2026-11-22, `develop`) - four-sheet
  MTK ICT Excel writer with the node 07 export button, `File ▸ Excel`
  submenu and import flows, run-state lock and File-menu hygiene.
- **m104a / m104b** (2026-11-22, `develop`) - SharePoint Upload
  re-enabled for Supervisor, `Report > Event Log` renamed to
  `Event Log Folder…`, and the menu shortcuts
  (`Ctrl+O/S/Shift+S`, `Ctrl+Shift+D/E/T`).
- **m106** (2026-11-23, `develop`) - Yaml Build flowchart paint fixed,
  node dialogs scroll, caption band added.
- **m107a / m107b** (2026-11-23, `develop`) - `serial_pull` honours
  the `{{dut_report}}` local-path token; `fat.py` per-item Summary
  rows render in the FCT table.
- **m108** (2026-11-23, `develop`) - unified FCT capture early-exits
  on an expected or unexpected match instead of waiting out the
  window.
- **m109** (2026-11-23, `develop`) - `{{host_bt_addr}}` token
  available to FCT console commands.
- **m110** (2026-11-23, `develop`) - the DUT report lists every
  planned FCT/ICT item, so an omission is visible on the DUT.
- **m111 / m112 / m113** (2026-11-24, `develop`) - serial push
  confirms the heredoc close with `PUSH_DONE`, confirms command
  completion with a computed marker on the DUT, and the deploy step
  creates the remote parent directory and reports decode errors.
- **m115** (2026-11-24, `develop`) - the FCT stop policy honours the
  per-step `on_fail` and treats `Error` like `FAIL` when deciding to
  stop.
- **m116** (2026-11-24, `develop`) - stage rows roll up their child
  verdicts instead of always PASS; serial pull streams without a shell
  ACK round-trip; Wi-Fi console RSSI judges only the reply to its own
  command.
- **m117** (2026-11-24, `develop`) - Windows host Bluetooth BD
  address resolved without the WinRT `Await` (no WinRT dependency in
  the packaged build); BLE scan runs on a worker thread and tolerates
  a truncated advertising name; an unresolved token stays visible
  instead of turning into an empty address.
- **m118** (2026-11-24, `develop`) - console truth and budget truth:
  no PASS without a positive judge (a console row must name what it
  expects), the visible Timeout column is the single budget source,
  stale console bytes are drained before each send, and Yaml Build
  restores the stored 45-row FCT list instead of re-deriving 38.
- **m119 / m119b** (2026-11-24, `develop`) - CR-safe judge, echo
  strip, iperf JSON parsing, idle gate, plus the no-omit flag and an
  iperf server restart/health check.
- **m120** (2026-11-24, `develop`) - Bluetooth RSSI scan retry and the
  budget-vs-sub-timeout advisory (`budget <= sub-timeout + 1.0` logs a
  warning at run start instead of failing mid-run).
- **m121** (2026-11-25, `develop`) - the Virtual rack's `Power On/Off`
  honours the operation `state` and takes its setpoints from
  `equipment.psu.params`; a missing setpoint is an **Error**, never a
  silent 0 V. This is the defect that made an ICT plan fail every
  powered row in Virtual mode.
- **m122** (2026-11-25, `develop`) - **two reference plans shipped**:
  `examples\ict_96624\` (34 rows, 31 enabled, 12 rails, built by
  Route A from a 2 231-net netlist) and `examples\fct_frdm_imx93\`
  (45 rows, 3 disabled with a reason, the plan that passed on the
  bench). Plus: an empty stage clears the table on load instead of
  leaving the previous project's rows, the status colours come from
  the theme, a one-row stored FCT list no longer overrides the
  derived rows, and the FCT budget wall stops retries instead of
  re-judging a real FAIL as a platform ERROR. Suite:
  **3 370 passed, 12 skipped**.
