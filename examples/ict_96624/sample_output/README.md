# What a successful ICT run leaves behind

Captured 2026-12-15 on `develop @ 5b25231`, Virtual mode, serial `DEMO-0001`,
plan `A-96624_ICT_Demo_v1.0.1.yaml`. Station id and operator name are normalised
to `STN-DEMO-01` / `operator`; the values themselves are the simulated rack's.

| File | What it is | Where the app writes it |
|---|---|---|
| `DUT_PASS_DEMO-0001_96624_A-96624_EVT-(Proto-1)_2026-12-15_23-04-31.pdf` | the certificate: report no., product identity, 34 items / 30 PASS / 0 FAIL, then 3 detail tables (R-GND, voltage, clocks) | `<report root>\<PROJECT>\runs\<run-id>\` |
| `DUT_detail_DEMO-0001_96624_A-96624_EVT-(Proto-1)_230431.csv` | the same rows as MES-ready text: `serial,station,user,timestamp,test,category,channel,duration,low,high,unit,result` | same run folder |
| `event_ict_96624_20261215T230425.log` | the Event Log of that session, one line per instrument call and per verdict | `<station>\logs\event\` (outside the report tree on purpose) |

Not included: `power_rails_*.csv` (~2 MB of 20 kHz samples) and its
`*_ai_review.txt`. Both are real outputs of the same run; they are left out
only to keep the example small.

## What to look at

- Rows 3-14 in the PDF are **two-wire resistance to GND** with a `>= 1.5 Ω`
  floor and no upper bound — a short check has no nominal value, so the report
  prints `—` in LOW and the floor in HIGH.
- Rows 18-25 are **rail voltages** with the auto-filled ±5 % window
  (`11.400 / 12.600` around `12.000`).
- Rows 26-29 print `—` and `Virtual Ignore`: those three rails have no limit in
  the netlist and stay in the plan on purpose, each with a written reason. A
  measurement without a limit is never scored PASS or FAIL.
- The three clock rows read `32,768 Hz` with a `±50 ppm` window.
