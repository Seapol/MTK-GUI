# ICT example — 96624, built by Route A (Parse nets for ICT)

This is the reference ICT plan for board **CORE 96624 / part S32N79-RDB-S** as
Route A produced it, untouched by hand. Load it in the GUI to see what a
complete ICT sequence built from a netlist looks like, then compare your own
plan against it.

## What is in the file

| Item | Count |
|---|---|
| ICT rows | 34 (31 enabled, 3 disabled with a reason) |
| Power rails captured by DAQ AI | 12 |
| Route A buckets | 82 power / 20 clock / 24 control IO / 4 GND / 1 432 filtered |
| Raw nets in the netlist | 2 230 |

The three disabled rows are the nets for which neither the SPF nor any
engineer sheet gave a limit:

- `Power Voltage - VBAT_SENSE`
- `Power Voltage - VCC_OSC_AUXCLKIN`
- `Power Voltage - VDD2_LP5X`

They stay in the plan because coverage is visible, and each carries a
`comment` saying why it is off. A limit-less row reports **TBD**, and TBD fails
the ICT stage, so an unmeasurable item must never gate a run — but it must
stay traceable. That is the production rule this example is meant to show.

## Verified result

Re-run in Virtual mode on 2026-12-15 (`develop @ 5b25231`):

```text
ICT rows      34   (31 enabled, 3 disabled)
Verdicts      30 Virtual PASS, 4 Virtual Ignore
Overall       Virtual PASS          run time ~1.7 s
```

The fourth Ignore is the `DAQ AI End` row: it is the capture-window marker and
carries `12 rails (virtual)` instead of a verdict. The other three are the
disabled rails above. Impedance rows pass on the 1.5 Ω short floor; voltage rows
on the auto-filled ±5 % window; the three clock rows on 32,768 Hz ±50 ppm.

Values move a little between runs — the virtual rack adds noise on purpose, so
the measured column is never identical twice. Compare limits and verdicts, not
digits.

`sample_output/` holds the certificate PDF, the MES CSV and the event log of
that run, so you can read the output without running anything.

Known cosmetic point, visible on purpose: the three limit-less rails carry
`nominal_v: 0.0`, so the rails chart draws them flat until a limit is
authored. That is the same gap as the disabled rows, drawn instead of
written.

## How to load it

1. Log in as **Supervisor** in **Virtual** mode.
2. `File → Load Project` (or `Yaml Build → Load current yaml`) and pick
   `S32N79-RDB-S_96624_EVT-Proto-1_HW-A_SW-A_rev-1.0.0.yaml`.
3. Open **Test Work Flow** and press **Run**. Expect PASS with the three
   disabled rows showing their comment.

No hardware is touched: no instrument is opened and no serial port is used, so
this runs on a laptop with nothing plugged in. That is why it is the example to
try first.

The YAML also carries the Parse Nets result under `yaml_build.parsed_nets`,
and the five design files it was built from ship flat beside it:
`NET-96624_A.net`, `BoM-750-96624.xlsx`, `SPF-96624_A.pdf`,
`94936_X-S32N79-RDB_SPREADSHEET_RevB2.xlsx` and the exported
`MTK_ICT_96624_revA.xlsx`. The Parse Nets tab therefore reopens filled
without re-importing anything.

## Rebuilding it

The five files above are byte copies of `projects/96624/` (customer data,
and `projects/` is ignored). With that folder present, rebuild both
examples with:

```bash
QT_QPA_PLATFORM=offscreen .venv/bin/python scripts/build_release_examples.py
```

Pins, classification and limits come from `parse_testable_nets` +
`build_allocation`; nothing in this example was typed by hand except the
N5747A setpoints (12.0 V / 3.0 A), which a plan must declare because a
`Power On DUT` row is a passive state carrier.
