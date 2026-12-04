# -*- coding: utf-8 -*-
"""M186 A: *IDN? parsing and the three-role identify sweep."""
from __future__ import annotations

from mtkgui import station_config as sc


def test_parse_idn_full_and_short():
    assert sc.parse_idn(
        "Keysight Technologies,DAQ973A,MY01000001,A.01.10") == {
            "model": "DAQ973A", "serial": "MY01000001",
            "firmware": "A.01.10"}
    assert sc.parse_idn(
        "  Keysight , N5747A , MY57000001 ") == {
            "model": "N5747A", "serial": "MY57000001", "firmware": ""}


def test_identify_queries_only_three_roles():
    seen = []

    def query(role):
        seen.append(role)
        return f"Keysight,{role.upper()},SERIAL-{role},1.0"

    result = sc.identify_instruments(query)
    assert seen == ["daq973a", "u2355a", "n5747a"]
    assert set(result) == {"daq973a", "u2355a", "n5747a"}
    assert result["u2355a"]["model"] == "U2355A"
    assert result["u2355a"]["serial"] == "SERIAL-u2355a"


def test_identify_continues_after_one_failure():
    def query(role):
        if role == "daq973a":
            raise OSError("no GPIB link")
        return f"Keysight,{role.upper()},S-{role},1.0"

    result = sc.identify_instruments(query)
    assert result["daq973a"] == {
        "present": False, "error": "no GPIB link"}
    assert result["u2355a"]["present"] is True
    assert result["n5747a"]["present"] is True
