# Image Manifest

Every image under `docs/help/images` appears here exactly once, and every
row resolves to a file (enforced by `tests/docs/test_help_images.py`).

How the shots are produced: **`QWidget.grab()` only** - never a desktop
capture, so the desktop, the task bar, other windows and the mouse cursor can
never enter a picture. `scripts/capture_screens.py` builds the real window,
loads the bundled example plans (`examples/ict_96624`,
`examples/fct_frdm_imx93`) and grabs:

- page shots from a 2640 × 1800 window, saved at 2400 × 950, Ocean theme,
  100 % scaling;
- dialog and panel shots at the widget's own size hint (980 × 860 for an
  instrument dialog, 1200 × 1000 for a node panel).

There is no hand-editing, no mock-up and no blurring. A shot that would need
retouching is regenerated instead. Every value in a picture comes from the
example plans or from the station file; nothing is typed in for the camera.

Most shots were taken on the **Windows bench PC** with
`QT_QPA_PLATFORM=windows`, from a station root `C:\MTK\app` with its sibling
`C:\MTK\work`, so the rendering, the fonts and the paths are the ones a
customer sees - the earlier offscreen set rendered every CJK glyph as a box on
Windows. The `12_console.png` (refreshed with the Auto open/close checkbox)
and `16_04_fct_design_input.png` shots were retaken headlessly on macOS on
2026-12-24 with the same Ocean theme and the same example plan; they are
window-only grabs with no personal path or credential visible. The station identity is desensitised before the run
(`station.id: STN-DEMO-01`, `host: demo-station`); no serial number, user name or
personal path is in any picture.

The station on that bench was in **Virtual** mode, so the ICT table in
`02_test_workflow.png` shows real simulated measurements (`59.63 Ω`, `Virtual
PASS`) and the rails chart in `11_power_rails.png` shows a real captured
waveform watermarked `VIRTUAL DATA (simulated)`. FCT was not run on hardware for
these shots: the FCT plans appear loaded and `Pending`, which is what a reviewer
sees before a run.

The two `16_02` / `16_03` pictures are **historical Windows bench captures**
retained from 2026-12-19 (pre-M267 four-tab UI): full-window `QWidget.grab()`
shots of a real FRDM-IMX93 FCT run of the shipped rev-1.0.0 plan (station
`STN-DEMO-01`, serial `SN-DEMO-0001`, *Stop if failure* off). They are
embedded in chapter 16 with explicit historical captions as dated bench
evidence and do not depict the current two-tab layout.

Regenerate everything (then run `pytest tests/docs`):

```bash
# Windows bench set (fonts, paths and DPI as the customer sees them)
set MTKGUI_NO_MODAL_NOTICE=1
set QT_QPA_PLATFORM=windows
.venv\Scripts\python.exe -u scripts\capture_screens.py --examples --panels

# or headless (CI, macOS): every CJK glyph may render as a box on Windows
QT_QPA_PLATFORM=offscreen .venv/bin/python scripts/capture_screens.py --examples --panels
```

| chapter | file | captured from |
|---|---|---|
| 2. Getting Started | 01_login.png | login dialog at first start (Cancel button hidden) |
| 4. Test Work Flow Page | 02_test_workflow.png | Test Work Flow page, current two-tab layout (`ICT` \| `FCT`) with long light-blue fixed stage tabs and the `Open DAQ Power Rails` button left-aligned in the ICT pane (ICT shown), ICT 96624 example after a Virtual demo run; `DAQ AI Start` / `DAQ AI End` report `Done` |
| 4. Test Work Flow Page | 10_overall_flow.png | Overall Flow block: Project File, stop policies and the read-only EN stage table |
| 4. Test Work Flow Page | 11_power_rails.png | DAQ popup opened from the ICT tab after a Virtual run: 12-rail legend, captured waveform with the full VIRTUAL DATA (simulated) badge and the rail visibility checkboxes (ICT 96624 example) |
| 5. Equipment Page | 03_equipment.png | Equipment page: rack diagram, station action bar and Fixture type |
| 6. Instruments | 13_inst_daq973a.png | DAQ973A configuration dialog |
| 6. Instruments | 14_inst_daqm908a.png | reference capture of the internal DAQM908A module dialog class - not reachable from the current Equipment page (the module block opens read-only Hardware Info) |
| 6. Instruments | 15_inst_daqm907a.png | reference capture of the internal DAQM907A module dialog class - not reachable from the current Equipment page (the module block opens read-only Hardware Info) |
| 6. Instruments | 16_inst_u2355a.png | U2355A configuration dialog |
| 6. Instruments | 17_inst_n5747a.png | N5747A configuration dialog |
| 6. Instruments | DAQ973A.webp | product photo |
| 6. Instruments | DAQM907A.webp | product photo |
| 6. Instruments | DAQM908A.png | product photo |
| 7. Station Equipment | 07_station_equipment.png | whole Equipment page in Ocean theme: Hardware Configuration column, rack diagram, and the bottom action bar with the page status line (`Saved: Station_Equipment_config.yaml` after a real save) plus Auto Detect Host, Apply Save Station Config and Help |
| 9. Yaml Build Page | 04_yaml_build.png | Yaml Build page, seven-node flow |
| 9. Yaml Build Page | 05_channel_allocation.png | (archived) internal Channel Allocation page of the retired v1 Yaml Build page - allocation now lives in node 04 Station Resources, so this shot is not reachable from the seven-step tab |
| 9. Yaml Build Page | 06_yaml_design_input.png | full node 01 Design Input panel of the shipped 96624 plan: identity, the three ICT routes and the FCT test-type list |
| 9. Yaml Build Page | 07_yaml_parse_nets.png | node 02 of the shipped 96624 plan: Parse nets and Auto sort, the Power / Clock & GND / Other tables and the current summary line |
| 10. Console | 12_console.png | Console popup opened from the FCT tab: Auto open/close Selected port checkbox, SER1 selected, Port + Refresh, Config / Open / Close / Float, log options and the Send row |
| 11. Reports & Logs | 11_reports_page.png | (archived) internal ReportPage of the retired `reports` route - not reachable from the main window; the chapter documents the Report menu, the run folders and the Statistics dialog instead |
| 12. Audit & Security | 12_audit_page.png | (archived) internal AuditPage of the retired `audit` route - not reachable from the main window; the chapter documents the login roles, the permission matrix, the session record and the credential keyring instead |
| 13. Case Editor & Config | 13_case_editor.png | (archived) internal CaseEditorPage of the retired `cases` route - not reachable from the main window; test cases are edited in Yaml Build nodes 05 and 06 and on the Test Work Flow page |
| 13. Case Editor & Config | 13_config_page.png | (archived) internal ConfigPage of the retired `config` route - not reachable from the main window; configuration lives on the Equipment page and the Settings dialogs |
| 15. Example Build of ICT Test Case | 15_01_design_input.png | node 01 of the 96624 example: identity typed, ICT enabled, FCT disabled, no file imported yet |
| 15. Example Build of ICT Test Case | 15_02_spf_imported.png | node 01 after importing SPF-96624_A.pdf: title-block Product Part # and Core ID plus the advisory name-vs-Core-ID warning |
| 15. Example Build of ICT Test Case | 15_03_three_files.png | node 01 with all three Route A files imported (SPF, NET and the 3545-record BOM) |
| 15. Example Build of ICT Test Case | 15_04_parse_result.png | node 02 of the shipped 96624 plan: Power 82, SE Clock 20, GND 4, Other 2124, 106 warning rows |
| 15. Example Build of ICT Test Case | 15_05_build_ict.png | node 05 of the shipped plan: the 34-row ICT sequence (27 measurements, 7 operations) with the six block headers |
| 15. Example Build of ICT Test Case | 15_06_apply_save.png | node 07 of the shipped ICT-only plan: 4 / 4 required nodes valid and locked, plan scope ICT only, RELEASED rev-1.0.0 |
| 16. Example Build of FCT Test Case | 16_04_fct_design_input.png | node 01 of the shipped FRDM-IMX93 FCT-only example: product identity filled, ICT disabled, FCT enabled with Linux board software and `/root/fct_assets` |
| 16. Example Build of FCT Test Case | 16_01_fct_sequence.png | node 06 of the shipped 1.0.0 plan after the M263 reorder: 43 rows in the current table (Step / Type / Channel / Stop on fail / Not test) with the FAT suite as rows 8-33 before Wi-Fi rows 34-37 and Bluetooth rows 38-40 |
| 16. Example Build of FCT Test Case | 16_02_fct_run_finished.png | historical 2026-12-19 Windows bench PASS run of the reordered 43-row FCT plan on the pre-M267 four-tab UI: Overall Result PASS, case list scrolled to the bottom showing the FAT tail plus Wi-Fi and Bluetooth PASS rows, and the Event Log tail (STN-DEMO-01, SN-DEMO-0001) |
| 16. Example Build of FCT Test Case | 16_03_fct_case_list_top.png | the same 2026-12-19 PASS run on the pre-M267 four-tab UI, case list scrolled to the top (rows 1-20: boot and preparation rows then the FAT suite rows) with the Event Log tail |
| 16. Example Build of FCT Test Case | 32_example_fct_plan.png | (archived) Test Work Flow capture of an older FRDM-IMX93 plan with firmware-flash rows; not the shipped 1.0.0 plan |
| 19. SharePoint & Bitbucket | 20_sharepoint_upload_dialog.png | (archived) pre-SharePoint-Center Upload dialog, Advanced page; superseded by the three SharePoint Center pages below |
| 19. SharePoint & Bitbucket | 20_sharepoint_dashboard.png | SharePoint Upload dashboard (1360 × 900, Ocean theme): Report period `Last 7 days`, session pill, six KPI cards, upload volume/speed and speed-distribution charts, pack & upload efficiency, top projects table and recent incidents table with DATE + TIME columns; sanitised demo station `STN-DEMO-01` with synthetic local statistics |
| 19. SharePoint & Bitbucket | 20_sharepoint_connection.png | SharePoint Configuration page 1 Connection (1360 × 900): Address with saved link and editable `Remote folder name` (`STN-DEMO-01`), Hash Import rows for FedAuth (1,603 chars) and rtFa (632 chars) with `Edit…` buttons and live validation, Login / Test row; sanitised `contoso.sharepoint.com` link and masked dummy hash values |
| 19. SharePoint & Bitbucket | 20_sharepoint_hash_editor.png | `Edit FedAuth` full-value hash editor (730 × 380): multi-line value, expected length, live format/length status and character count, Clear / Cancel / Apply buttons; dummy `A` value |
| 19. SharePoint & Bitbucket | 20_sharepoint_local_folder_push.png | SharePoint Configuration page 2 Local Folder & Push (1360 × 900): three per-Core-ID project cards (2 of 3 enabled), Push Scheme cards (Real-time sync, Daily push, Weekly push at 17:30), pack progress and last runs, Session Check settings (enabled, 15 min / 10–15 min / 3 failures); sanitised `STN-DEMO-01` station |
| 19. SharePoint & Bitbucket | 21_sharepoint_signin.png | (archived) placeholder WebEngine sign-in capture; the corporate sign-in page is not reproducible headlessly and the current chapter does not use it |
| Step 3. Firmware Flash | steps_03_firmware.png | node 03 panel with one flash item |
| Step 4. Station Resources | steps_04_station_resource.png | node 04 with the shipped 96624 plan and a sanitised STN-DEMO-01 station: 82 power nets / 20 clocks / 12 rails and the genuine required-resources strip (82 nets vs 80 DAQM points) |
| Step 5. Build ICT Sequence | steps_05_build_ict.png | node 05 panel, fresh project |
| Step 6. Build FCT Sequence | steps_06_build_fct.png | node 06 panel with the shipped FRDM-IMX93 FCT plan: 43 rows, the six-column table, the selected-step editor and the Run variables / keyword tables |
| Step 7. Apply and Save | steps_07_apply_save.png | node 07 panel for an FCT-only plan: 01/03/04/06 NOT LOCKED, 02/05 SKIPPED, the release preview and the UNRELEASED state with its four findings |
| Step 7. Apply and Save | 07_apply_save_concept.png | concept diagram (drawn, not a UI shot) |
