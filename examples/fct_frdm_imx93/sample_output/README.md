# What an FCT run leaves behind (real bench, 2026-12-11)

From the Windows bench run of **this** plan against a live FRDM-IMX93
(serial `FRDM-IMX93-1104`, station `DLRM9K3`). Unlike the ICT example these
numbers are real measurements, not a simulated rack — which is why one file
below is a FAIL certificate: the board under test stopped answering at
"Boot wait for prompt".

| File | What it is |
|---|---|
| `DUT_FAIL_FRDM-IMX93-1104_2026-12-11_16-50-00.pdf` | the certificate of a failing unit: the failing row is highlighted, the console excerpt that decided it sits underneath |
| `DUT_detail_FRDM-IMX93-1104_165000.csv` | the MES rows of that unit — `Power On DUT → Done`, `Boot wait for prompt → FAIL`, then the rows that were never reached |
| `DUT_PASS_FRDM-IMX93-1104_172358_console_log.txt` | the raw DUT console transcript of a later, passing attempt: every command the plan sent and every line the board answered |

A PASS certificate differs only in the header (`DUT-PASS-…`, green verdict) and
in having no red row. The row list and the columns are identical.

The complete evidence set of that session — including the drive script log —
lives in `docs/fct/evidence/2026-12-11-windows/`.

## What to look at

- The console log shows the shape every `Console.serial` row has: send a line,
  wait for a pattern, decide. There is no scripting language in between.
- `Boot wait for prompt` fails on a **timeout**, not on a wrong answer — the
  distinction matters when you read a red row: TIMEOUT means "the board said
  nothing", FAIL means "the board said the wrong thing".
- Transfer rows (`serial_put` / `serial_pull`) move files over the same console
  channel; the pulled `fat_result.json` is what the DUT's own fat.py wrote.
