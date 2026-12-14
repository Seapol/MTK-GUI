# Windows UI debt — open layout items (M242 baseline)

Scope: `tests/gui` on the Windows station after the M240–M242 cleanup.
Baseline at `fb55d6a`: **1138 passed, 3 skipped, 6 failed** — the six
failures below are the entire remaining UI debt. They are visual only:
no engine, FCT, report or packaging behaviour depends on them, and the
packaged `MTK_GUI.exe` starts and runs with them open.

## How to reproduce

GUI tests need a font directory on Windows. The Qt `offscreen` platform
discovers **zero** font families by default, so every text metric falls
back to a wide substitute and layout measurements are meaningless
(the DUT report width test alone reports 936 px instead of 649 px).
Always run with both variables:

```powershell
$env:QT_QPA_PLATFORM = 'offscreen'
$env:QT_QPA_FONTDIR = 'C:\Windows\Fonts'
python -m pytest tests\gui -q --tb=line
```

With `QT_QPA_FONTDIR` set the platform reports 103 families and
`QFontMetrics(QFont("Arial", 8)).averageCharWidth()` is 5 px — identical
to the macOS run, which is why the macOS suite stays green.

## The six items

### 1. BlockFlowWidget step labels clipped by 3 px
`tests/gui/test_layout_audit.py::test_window_has_no_unwhitelisted_issue[BlockFlowWidget]`
and the same case for `YamlBuildPage` (four labels each).

- Measured: `QLabel width=12px < sizeHint=15px (minimumSizeHint=15px)`
- Cause: the flow block reserves a fixed slot for the step badge; the
  Windows font needs 15 px for the same two digits macOS fits in 12 px.
- Fix direction: give the badge `setMinimumWidth(sizeHint().width())`
  or drop the fixed slot and let the row layout size it.

### 2. ChannelAllocationPage horizontal scroll + tab scroll buttons
`test_layout_audit.py::... [ChannelAllocationPage]`

- `overflow_x`: content `sizeHint=428px > viewport=315px`
- two `QToolButton` tab-scroll arrows `width=16px < minimumSizeHint=24px`
  and overlapping by `1x39px` (severity **high**)
- Cause: the tab strip is wider than the panel, so Qt adds scroll arrows
  into a 16 px gutter that cannot hold them.
- Fix direction: reduce the tab minimum widths / elide tab text, or give
  the tab bar a minimum height/width so the arrows get their 24 px.

### 3. ExportPage horizontal scroll
`test_layout_audit.py::... [ExportPage]`

- `overflow_x`: content `sizeHint=597px > viewport=533px` (64 px over)
- Cause: one fixed-width child (the export option grid) does not shrink.
- Fix direction: wrap the grid in a layout with a stretchable spacer or
  lower its minimum width by 64 px.

### 4. Node 03 firmware dialog: oversized combo boxes
`tests/gui/test_m185_dialog_layout.py::test_seven_node_dialogs_fit_at_1440x900`

- Two `QComboBox` in `TemplateEditor` measure `width=180px` while their
  content is 2–3 characters (`sizeHint=50px`).
- Cause: the group box stretches the combo to the column width.
- Fix direction: `setMaximumWidth(2.2 * sizeHint)` or add a trailing
  stretch inside the group box row.

### 5. MainWindow spin box oversized
`tests/gui/test_text_fit_audit.py::test_text_fit_reports_zero_violations_on_the_main_window`

- `QSpinBox width=88px > 1.6 x sizeHint 45px` (the audit limit is 72 px).
- Cause: same column-stretch pattern in a `QGroupBox` on the main window.
- Fix direction: cap the spin box width or insert a stretch after it.

## Deliberately not changed in M242

Each fix above touches production layout code, needs a macOS regression
run and a Windows re-measure, and can shift the whitelist in
`test_layout_audit.py`. They are grouped as one follow-up task so the
layout work is reviewed as a unit instead of piecemeal.
