# ICT example — 97122, medium board (X-RING-OPTIC-ETH)

This is the medium ICT release plan for **CORE 97122 / part
X-RING-OPTIC-ETH**, built through the Yaml Build pipeline
(`plan.kind: release`, `plan_version: 1.0.0`, `locked: true`).

## What is in the plan

| Item | Count |
|---|---|
| ICT rows | 135 (95 enabled, 40 disabled with a reason) |
| R-GND short rows | 64 |
| Power voltage rows | 64 (24 enabled with limits, 40 disabled) |
| Operation rows | 7 (instrument init/reset, fixture, DAQ AI, power on/off) |
| Power rails captured by DAQ AI | 12 |
| Route A buckets | 64 power / 4 clock / 2 GND / 1 603 other |
| PSU setpoints | 12.0 V / 3.0 A |

The 40 disabled voltage rows are the parsed power nets for which neither
the SPF nor the engineer spreadsheet gave a voltage limit. They stay in
the plan for coverage visibility and each carries a `comment` explaining
why it is off. The 64 R-GND rows have no per-net threshold in the source
data; the virtual rack applies the short-check floor and reports PASS.

The five design files it was built from ship flat beside the YAML:
`NET-97122_A.net`, `BOM-750-97122.xlsx`, `spf-97122_A.pdf`,
`97122_X-RING-OPTIC-ETH_SPREADSHEET_revA2.xlsx` and the exported
`MTK_ICT_97122_revA.xlsx`. The Parse Nets result stays inside the release
(`yaml_build.parsed_nets`) and the Station Resource allocation is carried
under `yaml_build.channel_allocation`.

## Verified result

Run in Virtual mode (no hardware):

```text
ICT rows      135  (95 enabled, 40 disabled)
Verdicts      94 Virtual PASS, 41 Virtual Ignore
Overall       Virtual PASS
```

The 41 Ignore rows are the 40 disabled voltage rows plus the `DAQ AI End`
capture-window marker.

## How to load it

1. Log in as **Supervisor** in **Virtual** mode.
2. `File → Load Project` and pick
   `X-RING-OPTIC-ETH_97122_EVT-Proto-1_HW-A_SW-A_rev-1.0.0.yaml`.
3. Open **Test Work Flow** and press **Run**.

## Rebuilding it

With `projects/97122/` present, run:

```bash
python scripts/build_release_examples.py
```