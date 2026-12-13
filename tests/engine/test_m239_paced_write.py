# -*- coding: utf-8 -*-
"""M239: the send hardening must not shatter a command into one line
per character on a channel whose ``write`` frames its argument.

``SerialFctChannel.write`` appends the line terminator and
``SshFctChannel.write`` executes the argument, so a per-character
throttle produced ``-sh: c: command not found`` for every letter of the
command.  Such channels declare ``frames_lines`` and get one paced
write instead.
"""
from __future__ import annotations

import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from mtkgui.engine.serial_transport import write_throttled  # noqa: E402


class _FramedChannel:
    """Stand-in for SerialFctChannel: write() terminates the payload."""

    kind = "serial"
    frames_lines = True

    def __init__(self) -> None:
        self.lines: list = []
        self.paced: list = []
        self.paced_kwargs: list = []

    def write(self, data) -> None:
        text = str(data)
        self.lines.append(text if text.endswith("\n") else text + "\n")

    def write_paced(self, data, piece_bytes: int = 16,
                    delay_s: float = 0.0015) -> None:
        self.paced.append(str(data))
        self.paced_kwargs.append((piece_bytes, delay_s))

    def read_lines(self, max_lines: int = 100, timeout_s: float = 0.0):
        return []


class _VerboseChannel:
    """Stand-in for ConsoleBufferChannel: write() sends bytes verbatim."""

    kind = "serial"

    def __init__(self) -> None:
        self.chunks: list = []

    def write(self, data) -> None:
        self.chunks.append(str(data))


class _FramedNoPaced:
    """A framed channel without a paced writer."""

    kind = "ssh"
    frames_lines = True

    def __init__(self) -> None:
        self.lines: list = []

    def write(self, data) -> None:
        self.lines.append(str(data))


def test_framed_channel_gets_one_paced_write() -> None:
    chan = _FramedChannel()
    write_throttled(chan, "cd /root/fct_assets && python3 -u fat.py\n", 5,
                    sleep=lambda _s: None)
    assert chan.lines == []
    assert chan.paced == ["cd /root/fct_assets && python3 -u fat.py\n"]
    piece_bytes, delay_s = chan.paced_kwargs[0]
    assert piece_bytes == 1
    assert abs(delay_s - 0.005) < 1e-9


def test_framed_channel_never_splits_the_command() -> None:
    """The regression: one write() per character produced N commands."""
    chan = _FramedChannel()
    command = "pwd\n"
    write_throttled(chan, command, 5, sleep=lambda _s: None)
    joined = "".join(chan.lines)
    assert joined.count("\n") == 0
    assert "".join(chan.paced) == command


def test_framed_channel_without_paced_writer_writes_once() -> None:
    chan = _FramedNoPaced()
    write_throttled(chan, "reboot\n", 5, sleep=lambda _s: None)
    assert chan.lines == ["reboot\n"]


def test_verbatim_channel_keeps_per_character_throttle() -> None:
    chan = _VerboseChannel()
    write_throttled(chan, "abc", 5, sleep=lambda _s: None)
    assert chan.chunks == ["a", "b", "c"]


def test_zero_delay_is_still_one_write_for_verbatim_channel() -> None:
    chan = _VerboseChannel()
    write_throttled(chan, "abc", 0, sleep=lambda _s: None)
    assert chan.chunks == ["abc"]


def test_framed_classes_declare_the_flag() -> None:
    from mtkgui.engine.fct_channels import SerialFctChannel, SshFctChannel
    assert getattr(SerialFctChannel, "frames_lines", False) is True
    assert getattr(SshFctChannel, "frames_lines", False) is True


def test_console_buffer_channel_stays_verbatim() -> None:
    from mtkgui.engine.fct_channels import ConsoleBufferChannel
    assert getattr(ConsoleBufferChannel, "frames_lines", False) is False
