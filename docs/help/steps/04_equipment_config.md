## 04 · Station Resources

Node 04 lays the test plan out against one station. It fits on a single
screen (1408 × 876 at the 1440 × 900 reference): a sticky header, an
`ATE FIXTURE` / `POWER` row, one full-width `ICT` card with tabs, and two
folded `CONSOLE` / `NETWORKING` bars.

The split is one-way (FV-34):

- **Capability is read-only.** The instrument rack, the fixture and the
  bench peripherals are owned by the Equipment page and the station file
  (`Station_Equipment_config.yaml`). Node 04 mirrors them, never edits
  them.
- **Assignment is editable.** What this plan uses - the net→channel rows,
  the clock rows, the rail rows, the power source - is plan data and is
  edited here.

### Before you start

- Nodes 02 and 03 are locked (both are prerequisites of this node).
- The station file is loaded. `Check availability` has answered `*IDN?`
  for the instruments; the match strip turns green when the plan and the
  station agree.

### What you see

1. **The sticky header** carries one mono line (plan / station / station
   config time), then a green match strip (`3 instruments answered *IDN?`,
   fixture type `ATE`, `12 rails`, `3 clocks`; serial numbers optional)
   with a `Details` control. `Check availability` and
   `Acquire configuration from Station` sit right-aligned.
2. **`ATE FIXTURE` and `POWER`** share the first row. `ATE FIXTURE` shows
   the eight fixture signals (read-only); `POWER` holds the source radios,
   the PSU voltage (0.1 V step) / current limit (0.05 A step), the fixture
   relay and the first rails with a `9 more rails` affordance.
3. **`ICT`** is one full-width card with three tabs - `Power nets`
   (80 rows, ten visible, sticky header), `Clocks` (3 rows) and `Rails`
   (12 rows). Only the active tab draws its own column set; each tab has
   an `Open editor` affordance.
4. **`CONSOLE` and `NETWORKING`** are two folded bars. Clicking a bar
   expands it in place; when folded it keeps its count, state and
   `Use in this plan` toggle, so nothing disappears silently.
5. **The bottom bar** shows the plan-parameter summary (DUT power, power
   nets, clocks, rails) and any note. The wizard's own chrome (`Back`,
   padlock, `Help`, `Save Draft`, `Lock & Next`, `Exit`) lives on the node
   window, not inside the panel.

### The requirements diff

When the plan uses a resource the station cannot provide (a PSU plan on an
adapter-only station, 80-point ICT on a manual fixture, a peripheral the
station lacks), node 04 draws a red strip under the match strip listing
every missing item as `code: message`. Saving is never blocked - a plan
may be prepared on station A for station B. The flow card for node 04
carries a red `N missing` badge, and Test Work Flow's Run preflight
refuses to start with the same list in a `Station Requirements` box.

### Check before you lock

- The instrument check has run, and a power-on source is selected.
- Every power and clock row is allocated to a channel or marked not
  tested.
- Adapter power needs the fixture relay channel or both prompts.
- The rail rows have their AI channel and no duplicate assignment.

### If the node refuses to lock

- `Not complete: instrument check not run` - press `Check availability`.
- `Not complete: power-on source not selected` - pick the source in
  `POWER`.
- `Not complete: <n> power nets not allocated` / `Not complete: <n> clock
  nets have no nominal frequency` - assign the missing channels, type the
  clock nominal or mark those rows not tested.
- `Not complete: adapter power needs the fixture relay or a prompt` - set
  the relay channel or both prompts.
