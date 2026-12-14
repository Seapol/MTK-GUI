# Image Manifest

Every image under `docs/help/images` appears here exactly once, and every
row resolves to a file (enforced by `tests/docs/test_help_images.py`).

How the shots are produced: **`QWidget.grab()` only** — never a desktop
capture, so the desktop, the task bar, other windows and the mouse cursor
can never enter a picture. `scripts/capture_screens.py` builds the real
window offscreen, loads the bundled example plans
(`examples/ict_96624`, `examples/fct_frdm_imx93`), and grabs:

- page shots from a 2640 × 1800 window, saved at 2400 × 950, Ocean theme,
  100 % scaling;
- dialog and panel shots at the widget's own size hint (980 × 860 for an
  instrument dialog, 1200 × 1000 for a node panel).

There is no hand-editing, no mock-up and no blurring. A shot that would
need retouching is regenerated instead. Because the window is built
offscreen, no real station ID, serial number, path or user name can
appear; the values shown come from the example plans.

Regenerate everything (then run `pytest tests/docs`):

```bash
QT_QPA_PLATFORM=offscreen .venv/bin/python scripts/capture_screens.py --examples --panels
```

| chapter | file | captured from |
|---|---|---|
| 2. Getting Started | 01_login.png | login dialog |
| 4. Test Work Flow Page | 02_test_workflow.png | Test Work Flow page, ICT 96624 demo plan |
| 4. Test Work Flow Page | 10_overall_flow.png | Overall Flow block |
| 4. Test Work Flow Page | 11_power_rails.png | Power rails chart after a Virtual run |
| 5. Equipment Page | 03_equipment.png | Equipment page rack diagram |
| 6. Instruments | 13_inst_daq973a.png | DAQ973A configuration dialog |
| 6. Instruments | 14_inst_daqm908a.png | DAQM908A configuration dialog |
| 6. Instruments | 15_inst_daqm907a.png | DAQM907A configuration dialog |
| 6. Instruments | 16_inst_u2355a.png | U2355A configuration dialog |
| 6. Instruments | 17_inst_n5747a.png | N5747A configuration dialog |
| 6. Instruments | DAQ973A.webp | product photo |
| 6. Instruments | DAQM907A.webp | product photo |
| 6. Instruments | DAQM908A.png | product photo |
| 7. Station Equipment | 07_station_equipment.png | station save / identify / help bar |
| 9. Yaml Build Page | 04_yaml_build.png | Yaml Build page, five-card flow |
| 9. Yaml Build Page | 05_channel_allocation.png | Channel Allocation card |
| 9. Yaml Build Page | 06_yaml_design_input.png | node 01 Design Input panel |
| 9. Yaml Build Page | 07_yaml_parse_nets.png | node 02 Parse Nets block |
| 10. Console | 12_console.png | Console panel |
| 11. Reports & Logs | 11_reports_page.png | Reports page with sample records |
| 12. Audit & Security | 12_audit_page.png | Audit page |
| 13. Case Editor & Config | 13_case_editor.png | Case Editor page |
| 13. Case Editor & Config | 13_config_page.png | Config page |
| 15. Example Build of ICT Test Case | 15_01_design_input.png | node 01 in the walkthrough |
| 15. Example Build of ICT Test Case | 15_02_spf_imported.png | imported SPF |
| 15. Example Build of ICT Test Case | 15_03_three_files.png | three source files |
| 15. Example Build of ICT Test Case | 15_04_parse_result.png | parse result |
| 15. Example Build of ICT Test Case | 15_05_build_ict.png | node 05 sequence |
| 16. Example Build of FCT Test Case | 16_01_fct_sequence.png | node 06 sequence |
| 16. Example Build of FCT Test Case | 32_example_fct_plan.png | FCT plan on the Test Work Flow page |
| 19. SharePoint & Bitbucket | 20_sharepoint_upload_dialog.png | SharePoint upload dialog |
| 19. SharePoint & Bitbucket | 21_sharepoint_signin.png | SharePoint sign-in dialog |
| Step 3. Firmware Flash | steps_03_firmware.png | node 03 panel with one flash item |
| Step 4. Station Resources | steps_04_station_resource.png | node 04 panel |
| Step 5. Build ICT Sequence | steps_05_build_ict.png | node 05 panel, fresh project |
| Step 6. Build FCT Sequence | steps_06_build_fct.png | node 06 panel |
| Step 7. Apply and Save | steps_07_apply_save.png | node 07 panel |
| Step 7. Apply and Save | 07_apply_save_concept.png | concept diagram (drawn, not a UI shot) |
