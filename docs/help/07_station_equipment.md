# Station Equipment

> **Where this chapter sits:** the `Help` button on the Equipment page action
> bar opens exactly this chapter - the action bar belongs to the station file,
> not to the block diagram.
> **Read next:** [Equipment Page](05_equipment.md) for the editor itself,
> [Instruments](06_instruments.md) for the five models.

The station - rack instruments, HOST PC network, console channels and their
connection parameters, the fixture type - is described in **one** file:

```
<config_dir>/Station_Equipment_config.yaml
```

`<config_dir>` is the station's writable config folder
(`mtkgui.app_paths.config_dir()`): `<exe dir>\config` beside `MTK_GUI.exe` in a
package, `<repo>/config` when running from source. It lives there so it is
written and read in one predictable place; the package seed only supplies the
factory template.

The file used to be `work\Station_Equipment_config.yaml`. On the first launch
after the move, a missing `config` file is copied once from the legacy `work`
location (`Station config migrated from <legacy> to <new>`); the old file is
left in place and never deleted.

The project YAML is the opposite: **per product / project**. It stores an
import snapshot of the equipment (spec fields, instrument interface / address,
parameters and the host / router group values) plus the console channel
**names** - never a COM port and never a credential.

## Edit and save the station in five steps

1. Open the `Equipment` tab and press the `Config` button of the entry you need
   to change in the left `Hardware Configuration` list (`DAQ973A Mainframe`,
   `Host PC RJ45 Wired Network`, `Console Configuration`, …). Clicking a block
   in the diagram only opens its read-only `Hardware Info`.
2. Edit the fields and apply the window: `OK` in the form / group dialogs, or
   `Close` in an instrument window (it keeps the edited values).
3. Repeat for every entry you touched; nothing is written yet.
4. Press `Apply Save Station Config` on the action bar at the bottom of the
   page (tooltip: `Persist the station hardware into
   Station_Equipment_config.yaml`).
5. Confirm the Event Log line and, next launch, the
   `Station config loaded: <id> @ <host>, N instruments` line.

![The Equipment page - Hardware Configuration column, rack diagram and the bottom action bar with the page status line, Auto Detect Host, Apply Save Station Config and Help](images/07_station_equipment.png)

The action bar carries, left to right: a one-line page status (`Saved:
Station_Equipment_config.yaml`, the identify notice, the auto-detect progress),
`Auto Detect Host` (fills the Host PC network / Wi-Fi / Bluetooth fields from
this computer and stores the current AP as a profile), `Apply Save Station
Config` and the page `Help`. All three buttons are disabled when the station is
read-only.

`Apply Save Station Config` is the only writer of the equipment blocks,
console channels and fixture type. It collects the page configs, the console
channels and the current fixture type, then writes the file atomically
(`saved_at` is stamped and `revision` increments). The SharePoint Center's
`Save to station config` button writes only the `sharepoint:` section through
the same atomic station save (also bumping `revision`); neither path ever
writes the project YAML.

The single-source rule: **the station owns the ports, credentials and
SharePoint upload setup; the project stores the channel names and its DUT
report folder.**

Because the station file carries the rack, console, fixture type and the whole
`sharepoint:` section (site link, saved hash pairs, remote folder name, project
cards, push scheme, Session Check policy), copying
`Station_Equipment_config.yaml` to another machine carries that station setup
with it. Project YAML files remain per product/project and carry no
machine-specific ports or SharePoint credentials.

## What the file contains

| Block | Contents |
|---|---|
| `schema_version` | schema version, always `1` |
| `station` | `id` (e.g. `STN-DEMO-01`), `host`, `saved_at`, `revision` |
| `equipment` | every Equipment-page block: HOST PC, instruments, fixture, control board, host PC network, router |
| `sections` | per-section summary used by the capability checks (recomputed on every save / load) |
| `console` | console channels by name (`SER1`..`SER4`, `SSH1`) with their framing parameters |
| `capabilities` | human-readable snapshot: instruments, resources, fixture type, console names, peripherals, functions |
| `sharepoint` | optional station-scoped SharePoint Center settings: `profiles` (site link + saved FedAuth/rtFa pairs), `remote_folder_name` (default = computer name), project cards, `push_scheme` (real-time / daily / weekly), `session_check` policy |

`capabilities` and `sections` are a **snapshot, never a write source** - both are
recomputed from `equipment` + `console` + the fixture type on every save and
every load. Hand-editing `equipment` or `console` therefore shows up on the
Equipment page as soon as the file is loaded.

A load validates the file: `schema_version` must be `1`, `station.id` and
`station.host` are required, `equipment` must be a non-empty mapping and the
console channel names must be unique.

## Startup load

On every launch, before the first paint, the GUI reads the file:

| Situation | What happens |
|---|---|
| **Migrated from the old location** | the `config` file is missing but `work\Station_Equipment_config.yaml` exists: it is copied once, and the Event Log shows `Station config migrated from <legacy> to <new>`; the old file stays |
| **File missing** | a template is built from the factory defaults and saved (`Station config not found - created at <absolute path>`); the page then has a serial console (`SER1`) ready for its port |
| **File valid** | equipment configs and console channels are applied; the fixture type stored in the file is used by the station; the log shows `Station config loaded: <id> @ <host>, N instruments` |
| **File invalid** | the GUI starts **read-only**: `Station config invalid: <first error>; Equipment is read-only and Run is disabled`; the `Config` buttons, `Auto Detect Host` and `Apply Save Station Config` are disabled, Run is disabled, and the file is not overwritten |

The invalid-file case is the one to recognise: it protects a station from
running on a half-understood configuration. Fix the YAML (or delete it to let
the GUI recreate the template) and restart.

## Instrument availability

There is no probe on page load and no separate identify button. The
`Refresh` / `Self-Test All` buttons in the `Instruments` group title run
`probe_instruments()` on a background thread - a real VISA `*IDN?` query for the
three roles `DAQ973A`, `U2355A` and `N5747A`:

- a present instrument turns its left-column row LED green (`Self-Test All`) or
  yellow (`Refresh`, connected but self-test not confirmed);
- an absent one stays grey and the Event Log receives
  `Instrument <role>: not present (<reason>)`; without PyVISA or a VISA backend
  the reason says so, and no connection or serial number is ever invented;
- only instruments are probed - peripherals are never queried.

The station file's `capabilities.instruments` snapshot is filled from the saved
connection data at save time; it is informational and never a write source.

## Relation to the Equipment page

The [Equipment Page](05_equipment.md) is the editor for this file: its
`Apply Save Station Config` button is the only writer, and the startup load is
what fills the page. Wi-Fi, Bluetooth and router values stored here are the same
values the DUT-side scripts read, so a script never carries its own copy of an
SSID or password.
