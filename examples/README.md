# Examples — the plans that ship with MTK GUI

Complete, working plans. Load one, press **Run**, and you see what a real plan,
a real run and a real report look like — before you build your own. They are
project data, not templates.

| Folder | Board | Stage | Needs hardware | What it shows |
|---|---|---|---|---|
| `ict_96624/` | CORE `96624` / part `S32N79-RDB-S` | ICT only | **no** — Virtual mode | 34 rows built by Route A from a netlist: 12 R-GND shorts, 9 rail voltages, 3 clocks, the PSU / DAQ lifecycle rows, and 3 rows disabled with a written reason |
| `ict_96317/` | CORE `96317` / part `FRDM-IMXRT700` | ICT only | **no** — Virtual mode | Simple board: 22 rows (7 R-GND, 7 voltages, 1 clock, 7 ops), 7 rails, 22 Virtual PASS/Ignore |
| `ict_97122/` | CORE `97122` / part `X-RING-OPTIC-ETH` | ICT only | **no** — Virtual mode | Medium board: 135 rows (64 R-GND, 64 voltages, 7 ops; 40 voltage rows disabled with a reason), 12 rails |
| `fct_frdm_imx93/` | FRDM-IMX93 (i.MX93), CORE `96411` | FCT only | **yes** — DUT + its UART | 43 console / transfer / RF rows against a live Linux DUT, plus the reference `assets/` set (scripts, config template, audio, sequence templates) |

Each folder carries its own README (what every number means). The 96624
and FCT folders also carry a `sample_output/` holding what a run leaves
behind — the certificate PDF, the MES CSV and the event log — so you can
read the output before running anything.

## 60 seconds: ICT only, no hardware

1. Start `MTK_GUI.exe` (or `python main.py` in a source checkout).
2. Log in as **Supervisor**; set the mode selector to **Virtual**.
3. `File → Load Project…` → `examples\ict_96624\S32N79-RDB-S_96624_EVT-Proto-1_HW-A_SW-A_rev-1.0.0.yaml`.
4. Open **Test Work Flow** → **Run**.
5. Expect `Overall Result: Virtual PASS` — 30 rows PASS, 4 Ignore (3 disabled
   rows + the DAQ capture-window row), about 2 s.

The two additional ICT examples follow the same steps:

- `ict_96317/FRDM-IMXRT700_96317_EVT-Proto-1_HW-Rev-A_SW-Rev-A_rev-1.0.0.yaml`
  → 22 rows, 21 Virtual PASS + 1 Ignore, overall Virtual PASS.
- `ict_97122/X-RING-OPTIC-ETH_97122_EVT-Proto-1_HW-A_SW-A_rev-1.0.0.yaml`
  → 135 rows (95 enabled), 94 Virtual PASS + 41 Ignore, overall Virtual PASS.

Nothing is measured: the rack is simulated. Every value still travels the same
path a real one does — instrument call, limit check, verdict, report row.

## 60 seconds: FCT only, on the bench

Same three steps, but with the board wired up:

1. `File → Load Project…` → `examples\fct_frdm_imx93\FRDM-IMX93_96411_EVT-Proto-1_HW-Rev-A_SW-Rev-A_rev-1.0.0.yaml`.
2. **Equipment → Host PC → Serial**: set the DUT UART to your COM port
   (the file carries the authoring bench's `COM4`).
3. **Run**. The plan powers the DUT from its own adapter — the row is a GO
   prompt, no PSU is driven.

Without a DUT the run stops on the first console row: nothing answers, and the
row fails on its timeout. That is the expected result, not a broken install.

## Rules of the road

- **These folders are read-only reference.** Do not author here. Copy the YAML
  into your own project folder (`projects\<your project>\`) and edit that.
- Run artifacts never land in `examples/` — reports go to the report root
  (`Settings → Report Folders…`), event logs to `<station>\logs\event\`.
- Wi-Fi SSID and password are site data. The FCT example still carries the
  authoring bench's values so the row count and the exchange stay exactly as
  they were verified; treat them as placeholders, **re-enter your own on the
  Equipment page**, and never commit a credential that is still live.

## M254h: release 1.0.0, built by the pipeline

Both plans are **release 1.0.0** files (`plan.kind: release`,
`plan_version: 1.0.0`, `locked: true`, every required node in
`nodes_locked`) produced by `scripts/build_release_examples.py` - the real
Yaml Build pipeline, never hand-written YAML.  The retired demo files
(`A-96624_ICT_Demo_v1.0.1.yaml`, `..._rev_1.3.1.yaml`, `..._rev_1.3.2.yaml`)
are gone: they carried no `plan:` section and were refused by the Run release
gate.

`design_files/` holds read-only copies of the other projects' NET / BoM / SPF /
spreadsheet files so a station can open them straight from the shipped
`examples/` folder (see `design_files/README.md`).
