# Version History

Release and commit log of the MTK GUI. **Newest entries are at the top and older entries run downward.**

**Recording rule:** every clean-worktree push to GitHub adds one new entry at the top of this file. Each entry records the pushed commit hash, its local commit time (UTC+8) and a short summary of what was added, updated, removed or fixed. Documentation-only pushes are recorded too.

**Versioning rule:** the application carries one current release version (starts at `v1.0.0.0`). A Release bumps that version and adds a release entry; between releases the application keeps showing the current release version while the commit log below still records each push.

## Recent commits (newest first)

| Commit | Commit time (UTC+8) | Change |
|---|---|---|
| `8adfaa6` | 2026-12-24 22:29 | Synced the User Guide for the SharePoint Center: rewrote chapter 19, updated menu, station config, reports, FAQ, tips, deployment and Node 01 docs, added four sanitised screenshots and refreshed the doc history ledger. |
| `acdbce2` | 2026-12-24 22:10 | Compact SharePoint Configuration page 1 so Address, Hash Import and Login / Test are all visible without an outer vertical scroll at 1360×900 and 1132×720. |
| `3d55ad2` | 2026-12-24 22:03 | Hide idle Delta ZIP queue cards on page 2, lock button widths and project-grid scrolling so extra projects never stretch the dialog; add layout regression tests. |
| `177cf09` | 2026-12-24 21:57 | Add the full-value hash editor dialog behind each `Edit…` button: live format/length validation, character count and Clear / Cancel / Apply. |
| `995110a` | 2026-12-24 21:49 | Compact the editable `Remote folder name` field and rebalance SharePoint Configuration page 1/2 layouts. |
| `458ab8c` | 2026-12-24 21:38 | Add SharePoint Center (dashboard, Connection page 1, Local Folder & Push page 2), station-scoped SharePoint configuration, per-Core-ID Delta ZIPs under `<Remote folder name>/<Core ID>/`, upload history dashboard, Session Check and the Node 01 Generate Project Folder dialog. |
| `4fe7033` | 2026-12-24 17:00 | Record the `e562d1d` docs push in Version History. |
| `e562d1d` | 2026-12-24 16:59 | Merged FCT reference chapters 22-28 into 22. FCT Step Types, rewrote the ICT and FCT examples with more screenshots, documented Console auto open/close, and rewrote Version History newest-first with per-commit entries. |
| `15aca01` | 2026-12-24 16:12 | Stabilize virtual ICT readings and avoid PySide6 spacer wrappers |
| `bdeda4e` | 2026-12-24 14:31 | Harden console auto-open, serial push recovery, and test teardown |
| `9b2dc43` | 2026-12-24 02:56 | Allow 45 seconds for Bluetooth RSSI row |
| `ef833b9` | 2026-12-24 02:51 | Paint visible ICT/FCT captions on vertical workflow tabs |
| `6753a08` | 2026-12-24 02:11 | Give RF rows enough budget for ping and Bluetooth discovery |
| `891bb0a` | 2026-12-24 01:22 | Improve FCT console automation, clean DUT root assets, and RF diagnostics |
| `4193e34` | 2026-12-21 23:57 | docs(M272): record Handle Draft baseline in documentation history |
| `3ac9a0d` | 2026-12-21 23:56 | M272: Handle Draft menu right of Yaml Build Help replaces resume strip |
| `fcd6d94` | 2026-12-21 19:23 | docs(M271): record workspace tab geometry and palette history |
| `c858316` | 2026-12-21 19:23 | M271: fixed-width light-blue workspace tabs for all three top pages |
| `4ec11a8` | 2026-12-21 18:26 | docs(M270): record DAQ Done/Error operation results and screenshot history |
| `86d8c22` | 2026-12-21 18:25 | M270: retake Test Work Flow guide shot for DAQ Done rows |
| `40925e6` | 2026-12-21 18:22 | M270: DAQ AI Start/End report unjudged Done/Error in both modes |
| `c0113f8` | 2026-12-21 17:54 | docs(M269): record workflow tabs, Console jump and screenshot history |
| `38b791e` | 2026-12-21 17:53 | M269: retake Test Work Flow guide shot for long light-blue tabs |
| `16bdfc7` | 2026-12-21 17:42 | M269: long light-blue workflow tabs with running sweep; open FCT Console popup from jump |
| `9bcae71` | 2026-12-21 14:08 | docs(M268): record M267 screenshot refresh and popup fixes in doc history |
| `522bc29` | 2026-12-21 14:07 | M268: retake M267 UI guide shots; fix popup close and virtual badge clipping |
| `fe652f3` | 2026-12-21 11:27 | docs(M267): record workflow-popup and IGNORE guide baseline at 0f1ca74 |
| `0f1ca74` | 2026-12-21 11:26 | M267: two workflow tabs with DAQ/Console popups; fold FAT WARN to IGNORE |
| `ffce59d` | 2026-12-21 10:50 | docs(M266): record node 06 help baseline at b8d7790 |
| `b8d7790` | 2026-12-21 10:50 | M266: summarize FCT failures in Event Log and pass on first capture hit |
| `531ed43` | 2026-12-19 19:39 | M265: sync User Guide ch16 with reordered FRDM-IMX93 FCT example |
| `83bc578` | 2026-12-19 17:15 | M264: widen Wi-Fi connect timeout in FRDM-IMX93 FCT example |
| `52b7f58` | 2026-12-19 16:51 | M263: run FAT suite before Wi-Fi/Bluetooth in FRDM-IMX93 FCT example |
| `cca39af` | 2026-12-19 11:42 | M262: retake FCT bench screenshots and refresh doc history |
| `f68dfbd` | 2026-12-19 11:22 | M262: clean FCT sub-item rows and widen Batch field |
| `744f859` | 2026-12-19 09:47 | M262: update ICT guide clock wording and doc history ledger |
| `26cdc1e` | 2026-12-19 09:45 | M262: align Equipment and Statistics labels with actual behavior |
| `c857cc2` | 2026-12-19 09:44 | M262: remove dead toggle_stages permission key |
| `d3231c6` | 2026-12-19 09:44 | M262: move SharePoint session state under persistent work dir |
| `26660cb` | 2026-12-19 09:43 | M262: stamp Windows builds inside PyInstaller DISTPATH |
| `c107f3d` | 2026-12-19 09:43 | M262: sanitize FCT example credentials and complete its deploy list |
| `b8a4dbe` | 2026-12-19 09:42 | M262: preserve released ICT sequence in node 05 and use kHz clock labels |
| `7ea270e` | 2026-12-19 01:56 | M261: record Wave 4 image re-verification baselines |
| `06a3854` | 2026-12-19 01:53 | M261: refresh User Guide version history |
| `25df055` | 2026-12-19 01:52 | M261: refresh User Guide ref 28 FCT Bluetooth |
| `e3c7ede` | 2026-12-19 01:51 | M261: refresh User Guide ref 27 FCT Wifi |
| `0284b2f` | 2026-12-19 01:51 | M261: refresh User Guide ref 26 FCT External GUI |
| `e62544d` | 2026-12-19 01:50 | M261: refresh User Guide ref 25 FCT Transfer |
| `1a8d047` | 2026-12-19 01:48 | M261: refresh User Guide ref 24 FCT Message |
| `01d28be` | 2026-12-19 01:47 | M261: refresh User Guide ref 23 FCT Console |
| `c63b941` | 2026-12-19 01:46 | M261: refresh User Guide ref 22 FCT Operation |
| `6e54770` | 2026-12-19 01:45 | M261: keep ref 21 step-type coverage and canonical anchors |
| `240602c` | 2026-12-19 01:44 | M261: refresh User Guide ref 21 ICT Step Types |
| `f1f2284` | 2026-12-19 01:43 | M261: refresh User Guide ref 20 Standard Operations |
| `ce61bbe` | 2026-12-19 01:42 | M261: refresh User Guide steps 07 Apply and Save |
| `b885723` | 2026-12-19 01:39 | M261: refresh User Guide steps 06 Build FCT Sequence and screenshot |
| `4cb2328` | 2026-12-19 01:36 | M261: refresh User Guide steps 05 Build ICT Sequence |
| `22b25da` | 2026-12-19 01:35 | M261: refresh User Guide steps 04 Station Resources and screenshot |
| `8171ae6` | 2026-12-19 01:27 | M261: refresh User Guide steps 03 Firmware Config |
| `05c8038` | 2026-12-19 01:26 | M261: refresh User Guide steps 02 Parse Nets and screenshot |
| `47aba54` | 2026-12-19 01:23 | M261: refresh User Guide steps 01 Design Input and screenshot |
| `f629863` | 2026-12-19 01:17 | M261: fix Wave 3 acceptance findings |
| `3599a5e` | 2026-12-19 01:12 | M261: refresh User Guide chapter 19 SharePoint and Bitbucket |
| `16bdbd7` | 2026-12-19 01:09 | M261: refresh User Guide chapter 18 Windows deployment |
| `5caec2a` | 2026-12-19 01:06 | M261: refresh User Guide chapter 17 tips |
| `7f2e8ca` | 2026-12-19 01:04 | M261: refresh User Guide chapter 16 FCT example and screenshot |
| `06456f5` | 2026-12-19 00:59 | M261: refresh User Guide chapter 15 ICT example and screenshots |
| `a7e4456` | 2026-12-19 00:34 | M261: refresh User Guide chapter 14 FAQ |
| `5900c14` | 2026-12-19 00:29 | M261: fix Wave 2 acceptance findings |
| `091c20d` | 2026-12-19 00:20 | M261: refresh User Guide chapter 13 Case Editor and Configuration |
| `57feec4` | 2026-12-19 00:19 | M261: refresh User Guide chapter 12 Audit and Security |
| `df14d2e` | 2026-12-19 00:18 | M261: refresh User Guide chapter 11 Reports and Logs |
| `e6e8274` | 2026-12-19 00:16 | M261: refresh User Guide chapter 10 Console |
| `861c0be` | 2026-12-19 00:15 | M261: refresh User Guide chapter 09 Yaml Build |
| `8683101` | 2026-12-19 00:12 | M261: refresh User Guide chapter 08 Hardware BoM |
| `691e45d` | 2026-12-19 00:10 | M261: refresh User Guide chapter 07 Station Equipment and screenshot |
| `97d2f9f` | 2026-12-19 00:07 | M261: fix chapter 03/06 acceptance findings |
| `b94dd79` | 2026-12-19 00:02 | M261: record chapter 06 image re-verification baselines |
| `5ff5fb0` | 2026-12-19 00:00 | M261: refresh User Guide chapter 06 Instruments |
| `27129af` | 2026-12-18 23:58 | M261: refresh User Guide chapter 05 Equipment Page |
| `2df1230` | 2026-12-18 23:54 | M261: refresh User Guide chapter 04 Test Work Flow and screenshot |
| `914f4a0` | 2026-12-18 23:38 | M261: refresh User Guide chapter 03 Menus Reference |
| `c62f25b` | 2026-12-18 14:31 | M260: refresh User Guide chapter 2 Getting Started and retake the login screenshot |
| `db5a945` | 2026-12-18 14:18 | M259: refresh User Guide chapter 1 Overview and retake its four screenshots |
| `ad117b2` | 2026-12-18 14:06 | M259: add User Guide code-baseline history ledger and freshness checker |
| `c59feb4` | 2026-12-18 10:18 | M258: let the iron-rules gate skip the shipped examples folder so packaging no longer needs a manual delete |

## Earlier commits (condensed, newest first)

| Commit | Commit time (UTC+8) | Change |
|---|---|---|
| `80f31c5` | 2026-12-17 13:56 | M255: unified the Node 06 sequence editor and clarified step parameters; stored Router Wi-Fi AP profiles and auto-filled Equipment host info. |
| `bc0be30` | 2026-12-16 16:27 | M254c: rebuilt Test Work Flow with the new FCT table, case viewer and compact header; staged release 1.0.0 examples beside the exe. |
| `9e37320` | 2026-12-15 22:06 | M245/M246 + docs: applied bench fixes found by the first real FRDM-IMX93 FCT run. |
| `519f5ea` | 2026-12-15 11:37 | M253: retook every screenshot on the real Windows desktop with the Ocean theme and desensitised station identity. |
| `78aad9d` | 2026-12-13 21:29 | M238: changed the FAT block to one full fat.py run feeding every per-item row. |
| `4bfebb2` | 2026-12-11 22:54 | M233: closed the FCT-only YAML at the hardware-validated state with explicit 41-row accounting. |
| `70283c5` | 2026-12-11 20:35 | M218: fixed Windows FCT blockers found on FRDM-IMX93. |
| `1c34f5c` | 2026-12-09 13:16 | M199: closed nodes 01-04 with Route B validation, strict limits and Station Resource support. |
| `a258d64` | 2026-12-08 01:56 | M196: delivered the 2026-12-07 UI feedback batch. |

## v1.0.0.0 - 2026-10-14

- Initial release baseline of the MTK GUI versioning scheme.
- Feature set at baseline: ICT / FCT test execution engine with
  stop policies, breakpoints and Long Run; Yaml Build plan authoring
  with embedded channel allocation, Excel import / export and
  Draft / Final publishing with archive; Equipment rack block diagram
  with DAQ973A / DAQM908A / DAQM907A / U2355A / N5747A; multi-channel
  serial / SSH console; Real-mode honesty; DUT report / Event Log /
  Statistics; role and permission management; five GUI themes; Windows
  packaging via PyInstaller + GitHub Actions.
