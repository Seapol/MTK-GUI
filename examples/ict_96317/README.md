# ICT example — 96317, simple board (FRDM-IMXRT700)

This is the simple ICT release plan for **CORE 96317 / part
FRDM-IMXRT700**, built through the Yaml Build pipeline
(`plan.kind: release`, `plan_version: 1.0.0`, `locked: true`).

## What is in the plan

| Item | Count |
|---|---|
| ICT rows | 22 (all enabled) |
| R-GND short rows | 7 |
| Power voltage rows | 7 |
| Clock row | 1 (`DMIC_CLK`, `TP_C2`, 3 072 kHz ±50 ppm) |
| Operation rows | 7 (instrument init/reset, fixture, DAQ AI, power on/off) |
| Power rails captured by DAQ AI | 7 |
| Route A buckets | 7 power / 1 clock / 2 GND / 60 other |
| PSU setpoints | 5.0 V / 3.0 A |

The five design files it was built from ship flat beside the YAML:
`NET-96317_A.net`, `BOM-750-96317.xlsx`, `SPF-96317_a.pdf`,
`96317_FRDM-IMXRT700_SPREADSHEET_revA_for production(1).xlsx` and the
exported `MTK_ICT_96317_revC.xlsx`. The Parse Nets result stays inside the
release (`yaml_build.parsed_nets`) and the Station Resource allocation is
carried under `yaml_build.channel_allocation`.

## Verified result

Run in Virtual mode (no hardware):

```text
ICT rows      22   (22 enabled, 0 disabled)
Verdicts      21 Virtual PASS, 1 Virtual Ignore
Overall       Virtual PASS
```

The single Ignore is the `DAQ AI End` capture-window marker (it records
`7 rails (virtual)` instead of a verdict).

## How to load it

1. Log in as **Supervisor** in **Virtual** mode.
2. `File → Load Project` and pick
   `FRDM-IMXRT700_96317_EVT-Proto-1_HW-Rev-A_SW-Rev-A_rev-1.0.0.yaml`.
3. Open **Test Work Flow** and press **Run**.

## Rebuilding it

With `projects/96317/` present, run:

```bash
python scripts/build_release_examples.py
```