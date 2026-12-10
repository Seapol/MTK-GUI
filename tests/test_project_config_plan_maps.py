"""Plan-level equipment maps must survive a save -> open cycle.

``equipment.measure_channels`` (step name -> channel) and
``equipment.rail_channels`` (DAQ AI rails) are siblings of the device
groups in the YAML, not devices.  Loading a saved plan used to crash on
them because every top-level key was treated as a device entry.
"""

from __future__ import annotations

from mtkgui.project_config import _equipment_from_yaml, _equipment_to_yaml


def _configs() -> dict:
    return {
        "daq973a": {"title": "DAQ973A", "params": {"GPIB": "0"}},
        "u2355a": {"title": "U2355A"},
        "plan_maps": {
            "measure_channels": {"R-GND - 5V_SDA": "DAQM908A #1 CH101",
                                 "Power Voltage - 5V_SDA": "DAQM908A #1 CH201"},
            "rail_channels": ["AI01", "AI02"],
        },
    }


def test_plan_maps_travel_to_yaml():
    data = _equipment_to_yaml(_configs())
    assert data["measure_channels"]["R-GND - 5V_SDA"] == "DAQM908A #1 CH101"
    assert data["rail_channels"] == ["AI01", "AI02"]
    # the devices are still plain entries and plan_maps never leaks as one
    assert data["daq973a"]["title"] == "DAQ973A"
    assert "plan_maps" not in data


def test_plan_maps_survive_a_reload():
    data = _equipment_to_yaml(_configs())
    restored = _equipment_from_yaml(data)
    assert restored["plan_maps"]["rail_channels"] == ["AI01", "AI02"]
    assert restored["plan_maps"]["measure_channels"]["Power Voltage - 5V_SDA"] \
        == "DAQM908A #1 CH201"
    assert restored["daq973a"]["title"] == "DAQ973A"
    # a second save keeps the same shape
    again = _equipment_to_yaml(restored)
    assert again["rail_channels"] == ["AI01", "AI02"]


def test_equipment_without_plan_maps_keeps_old_shape():
    restored = _equipment_from_yaml({"daq973a": {"title": "DAQ973A"}})
    assert "plan_maps" not in restored
    assert _equipment_to_yaml(restored) == {
        "daq973a": {"title": "DAQ973A"}}
