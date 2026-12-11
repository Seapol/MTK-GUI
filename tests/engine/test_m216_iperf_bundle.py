# -*- coding: utf-8 -*-
"""M216: the Windows package carries its own iperf3 server.

A station must not install / PATH-configure iperf3; the bundled copy is
the first candidate, while PATH and WinGet stay as fallbacks.
"""
from __future__ import annotations

from mtkgui.engine import iperf_server


import pytest


@pytest.fixture(autouse=True)
def _windows(monkeypatch):
    monkeypatch.setattr(iperf_server, "PLATFORM", "nt")


def _fake_bundle(tmp_path):
    root = tmp_path / "station"
    folder = root / "tools" / "iperf3"
    folder.mkdir(parents=True)
    exe = folder / "iperf3.exe"
    exe.write_bytes(b"MZ")
    return root, exe


def test_bundled_exe_wins_over_path(monkeypatch, tmp_path):
    root, exe = _fake_bundle(tmp_path)
    monkeypatch.setattr(iperf_server.app_paths, "program_dir",
                        lambda: root)
    monkeypatch.setattr(iperf_server.shutil, "which",
                        lambda _name: r"C:\Tools\iperf3.exe")
    monkeypatch.delenv("MTKGUI_IPERF3", raising=False)
    monkeypatch.setattr(iperf_server.sys, "_MEIPASS", "", raising=False)
    assert iperf_server.find_binary() == str(exe)


def test_meipass_copy_is_found(monkeypatch, tmp_path):
    root, _exe = _fake_bundle(tmp_path)
    internal = root / "_internal" / "tools" / "iperf3"
    internal.mkdir(parents=True)
    exe = internal / "iperf3.exe"
    exe.write_bytes(b"MZ")
    monkeypatch.setattr(iperf_server.app_paths, "program_dir",
                        lambda: tmp_path / "elsewhere")
    monkeypatch.setattr(iperf_server.sys, "_MEIPASS", str(root / "_internal"), raising=False)
    monkeypatch.setattr(iperf_server.shutil, "which", lambda _name: "")
    monkeypatch.delenv("MTKGUI_IPERF3", raising=False)
    assert iperf_server.find_binary() == str(exe)


def test_env_override_can_point_at_a_lab_build(monkeypatch, tmp_path):
    exe = tmp_path / "lab" / "iperf3.exe"
    exe.parent.mkdir()
    exe.write_bytes(b"MZ")
    monkeypatch.setenv("MTKGUI_IPERF3", str(exe))
    monkeypatch.setattr(iperf_server.sys, "_MEIPASS", "", raising=False)
    monkeypatch.setattr(iperf_server.app_paths, "program_dir",
                        lambda: tmp_path / "station")
    monkeypatch.setattr(iperf_server.shutil, "which", lambda _name: "")
    assert iperf_server.find_binary() == str(exe)


def test_non_windows_uses_path_only(monkeypatch, tmp_path):
    monkeypatch.setattr(iperf_server, "PLATFORM", "posix")
    root, _exe = _fake_bundle(tmp_path)
    monkeypatch.setattr(iperf_server.app_paths, "program_dir",
                        lambda: root)
    monkeypatch.setattr(iperf_server.shutil, "which",
                        lambda _name: "/opt/homebrew/bin/iperf3")
    monkeypatch.setattr(iperf_server, "_bundled_candidates",
                        lambda platform_name=None: [])
    assert iperf_server.find_binary() == "/opt/homebrew/bin/iperf3"

def test_bundled_candidates_are_windows_only(monkeypatch, tmp_path):
    root, _exe = _fake_bundle(tmp_path)
    monkeypatch.setattr(iperf_server.app_paths, "program_dir",
                        lambda: root)
    monkeypatch.setattr(iperf_server.sys, "_MEIPASS", "", raising=False)
    monkeypatch.delenv("MTKGUI_IPERF3", raising=False)
    assert iperf_server._bundled_candidates("posix") == []
    assert iperf_server._bundled_candidates("nt")
