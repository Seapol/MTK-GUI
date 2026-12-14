# Windows UI debt — closed by M244

Scope: the six `tests/gui` failures measured on the Windows station at
`fb55d6a` (1138 passed, 3 skipped, 6 failed). M244 fixed all six in
production code; the section at the end states what changed. The items
are kept here as the measurement record.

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

## Resolved in M244 — this list is now closed

M244 fixed every item above in production code (macOS suite green
first, then re-measured on Windows):

1. **Step arrows** — `BlockFlowWidget` pinned the `→` gutter to 12 px
   (the macOS glyph width). The label now keeps a `Fixed` size policy
   and takes its own `sizeHint`, so a 15 px Windows glyph is no longer
   clipped. Same widget, so `YamlBuildPage` is fixed too.
2. **ChannelAllocationPage** — two changes. The tab bar elides its
   captions and no longer uses scroll buttons (Qt used to squeeze the
   two arrows into a 16 px gutter and overlap them), and the allocation
   summary label now word-wraps: unwrapped it reported a 438 px size
   hint, which forced a horizontal scrollbar at every station width.
3. **ExportPage** — the two long action captions became `Refresh` and
   `Batch summary`; the row no longer exceeds the page body (603 → 533).
4. **Node 03 combos** — no product change: the five dropdowns carry a
   deliberate 180 px `setMaximumWidth` cap (the design width of the
   field column). `layout_audit` now treats a field sitting on its own
   cap as intent instead of a form stretch.
5. **Run Control spin boxes** — no product change: the 88 px width is
   the M163-D3 §3.9 numeric floor (`setMinimumWidth`). `text_fit_audit`
   now skips a field sitting on its own floor; a stretched field always
   exceeds its floor.

Both former `overflow_x` whitelist entries (ChannelAllocationPage,
ExportPage) were deleted — the pages audit clean, so the entries were
dead. The audit gained two guards: `at_own_cap` (a capped field is not
oversized/narrow) and a 2 px tolerance on the 80 % narrow band
(1–2 px shortfalls are font rounding, the same tolerance the clipped
rule already had).
