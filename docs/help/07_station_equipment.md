# Station Equipment

The station hardware - the rack instruments, the HOST PC, the console
channels and their connection parameters - is described in ONE file,
the **station equipment configuration**:

```
<work_dir>/Station_Equipment_config.yaml
```

`<work_dir>` is the station work folder (`mtkgui.app_paths.work_dir()`).
The file is deliberately **not** stored under `config/` or the package
directory: a package upgrade replaces those trees, while the station
configuration must survive it.

The project YAML is the opposite: it is **per product / project** and
stores only an **import snapshot** of the equipment plus the console
channel **names** - never a COM port, IP address or password. Those
live here, in the station file.

## What the file contains

`Station_Equipment_config.yaml` carries five top-level blocks, in this
order:

| Block | Contents |
|---|---|
| `schema_version` | the schema version (always `1`) |
| `station` | `id` (e.g. `STN-SEAPOLSHEN-MACBOOK-PRO`), `host`, `saved_at`, `revision` |
| `equipment` | every Equipment-page block (HOST PC, instruments, fixture, control board, host PC, router) |
| `console` | the console channels by name (`SER1`..`SER4`, `SSH1`) with their connection parameters |
| `capabilities` | a human-readable snapshot: instruments, resources, fixture type, console names, peripherals |

The `capabilities` block is a **snapshot, never the write source** - it
is recomputed from `equipment` + `console` + the fixture type on every
save and every load. Hand-editing `equipment` or `console` therefore
shows up on the Equipment page as soon as the file is loaded.

## Who writes what

- **`Apply Save Station Config`** on the Equipment page writes the
  station file. Its tooltip reads
  `Persist the station hardware into Station_Equipment_config.yaml`.
  It collects the Equipment-page configs, the console channels and the
  current fixture type, then writes `Station_Equipment_config.yaml`
  atomically. It **never** writes the project YAML.
- The **project YAML** (`Apply & Save Yaml` on node 07, or the File
  menu) keeps the per-project equipment snapshot and the console channel
  **names only** - no ports or credentials.

The single-source rule: **the station owns the ports and credentials;
the project stores the channel names.**

## Startup load

On every launch, before the first paint, the GUI reads
`<work_dir>/Station_Equipment_config.yaml`:

- **File missing** - the GUI builds a template from the factory
  equipment defaults, saves it, and logs
  `Station config not found - created at <absolute path>`. The page then
  has a serial console (`SER1`) ready to fill in its port.
- **File valid** - the equipment configs and the console ports are
  applied; the fixture type in the file wins over the login choice; the
  Event Log shows `Station config loaded: <id> @ <host>, N instruments`.
- **File invalid** - the GUI starts in a **read-only** state:
  `Station config invalid: <first error>; Equipment is read-only and Run
  is disabled`. The Equipment page configuration (and its save button)
  are disabled and the Run button is disabled. The file is not
  overwritten.

## Identify instruments

The Equipment page has an **Identify instruments** button. It queries
`*IDN?` on the three station instrument roles - `DAQ973A`, `U2355A`,
`N5747A` - and stores the model, serial and firmware, then refreshes
each instrument row's `Status` field to `online - <model> <serial>`.

With no instrument link configured on the machine, the page status line
reads `Identify needs a transport; no instrument link is configured on
this machine` and no identification is fabricated. The identify sweep
touches instruments only - peripherals are never queried.

## Relation to the Equipment page

The Equipment page (chapter `05_equipment.md`) is the editor for this
file: its `Apply Save Station Config` button is the only thing that
writes it, and the startup load is what fills the page. The page's
`Help` button opens this chapter.
