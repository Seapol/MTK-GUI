# -*- coding: utf-8 -*-
"""Shared command library (single source of truth for console helpers).

Commands are grouped by ``category``.  Each record has the shape
``{"category": str, "name": str, "command": str}``.

The built-in defaults below are used when ``config/command_library.json``
is missing or invalid; when the file exists its contents replace the
defaults.  The console page only reads entries whose category is
``linux`` (Wi-Fi / BT / Flash categories are configured elsewhere and
are never rendered by the console Command Helper).
"""

import json
import sys
from pathlib import Path
from typing import Iterator

#: Group names used by the Console Command Helper.  Diagnostics is
#: read-only; Control may change the DUT and always asks first.
GROUP_DIAGNOSTICS = "Diagnostics"
GROUP_CONTROL = "Control"

DEFAULT_COMMAND_LIBRARY = [
    # ---------------------------------------------------- Diagnostics
    {"category": "linux", "group": GROUP_DIAGNOSTICS,
     "name": "System info", "command": "uname -a"},
    {"category": "linux", "group": GROUP_DIAGNOSTICS,
     "name": "OS release", "command": "cat /etc/os-release"},
    {"category": "linux", "group": GROUP_DIAGNOSTICS,
     "name": "Uptime / load", "command": "uptime"},
    {"category": "linux", "group": GROUP_DIAGNOSTICS,
     "name": "CPU info", "command": "cat /proc/cpuinfo"},
    {"category": "linux", "group": GROUP_DIAGNOSTICS,
     "name": "Memory", "command": "free -h"},
    {"category": "linux", "group": GROUP_DIAGNOSTICS,
     "name": "Disk usage", "command": "df -h"},
    {"category": "linux", "group": GROUP_DIAGNOSTICS,
     "name": "Block devices", "command": "lsblk -f"},
    {"category": "linux", "group": GROUP_DIAGNOSTICS,
     "name": "Partitions", "command": "cat /proc/partitions"},
    {"category": "linux", "group": GROUP_DIAGNOSTICS,
     "name": "Mounts", "command": "mount"},
    {"category": "linux", "group": GROUP_DIAGNOSTICS,
     "name": "Kernel log tail", "command": "dmesg | tail -n 50"},
    {"category": "linux", "group": GROUP_DIAGNOSTICS,
     "name": "Journal tail",
     "command": "journalctl -n 50 --no-pager"},
    {"category": "linux", "group": GROUP_DIAGNOSTICS,
     "name": "Process list", "command": "ps aux"},
    {"category": "linux", "group": GROUP_DIAGNOSTICS,
     "name": "Top snapshot", "command": "top -bn1 | head -n 20"},
    {"category": "linux", "group": GROUP_DIAGNOSTICS,
     "name": "Open ports", "command": "ss -lntup"},
    {"category": "linux", "group": GROUP_DIAGNOSTICS,
     "name": "Interfaces", "command": "ip addr"},
    {"category": "linux", "group": GROUP_DIAGNOSTICS,
     "name": "Routes", "command": "ip route"},
    {"category": "linux", "group": GROUP_DIAGNOSTICS,
     "name": "Neighbours", "command": "ip neigh"},
    {"category": "linux", "group": GROUP_DIAGNOSTICS,
     "name": "Resolv.conf", "command": "cat /etc/resolv.conf"},
    {"category": "linux", "group": GROUP_DIAGNOSTICS,
     "name": "USB tree", "command": "lsusb -t"},
    {"category": "linux", "group": GROUP_DIAGNOSTICS,
     "name": "PCI devices", "command": "lspci -nn"},
    {"category": "linux", "group": GROUP_DIAGNOSTICS,
     "name": "Interrupts", "command": "cat /proc/interrupts"},
    {"category": "linux", "group": GROUP_DIAGNOSTICS,
     "name": "Thermal zone",
     "command": "cat /sys/class/thermal/thermal_zone0/temp"},
    {"category": "linux", "group": GROUP_DIAGNOSTICS,
     "name": "Device-tree model",
     "command": "cat /proc/device-tree/model"},
    {"category": "linux", "group": GROUP_DIAGNOSTICS,
     "name": "Ping 8.8.8.8", "command": "ping -c 4 8.8.8.8"},
    {"category": "linux", "group": GROUP_DIAGNOSTICS,
     "name": "Ping gateway", "command": "ping -c 4 192.168.1.1"},
    {"category": "linux", "group": GROUP_DIAGNOSTICS,
     "name": "Trace route", "command": "traceroute 8.8.8.8"},
    # -------------------------------------------------------- Control
    {"category": "linux", "group": GROUP_CONTROL,
     "name": "eth0 up", "command": "ip link set eth0 up",
     "confirm": "Bring eth0 up on the DUT?"},
    {"category": "linux", "group": GROUP_CONTROL,
     "name": "eth0 down", "command": "ip link set eth0 down",
     "confirm": "Bring eth0 down on the DUT? The console may drop."},
    {"category": "linux", "group": GROUP_CONTROL,
     "name": "Restart SSH", "command": "systemctl restart ssh",
     "confirm": "Restart the SSH service on the DUT?"},
    {"category": "linux", "group": GROUP_CONTROL,
     "name": "Drop caches",
     "command": "sync; echo 3 > /proc/sys/vm/drop_caches",
     "confirm": "Drop the DUT page cache? (reversible)"},
    # non-Linux categories stay available to other pages
    {"category": "wifi", "name": "Scan networks",
     "command": "iw dev wlan0 scan | grep SSID"},
    {"category": "bt", "name": "Scan devices",
     "command": "bluetoothctl scan on"},
    {"category": "flash", "name": "Flash image",
     "command": "uuu -b emmc image.bin"},
]


def candidate_paths() -> Iterator[Path]:
    """Locations searched for ``command_library.json``, in priority order."""
    pkg_root = Path(__file__).resolve().parent.parent
    yield pkg_root / "config" / "command_library.json"
    yield Path.cwd() / "config" / "command_library.json"
    if getattr(sys, "frozen", False):  # PyInstaller bundle
        yield (Path(sys.executable).resolve().parent
               / "config" / "command_library.json")


def load_command_library() -> list:
    """Return the command library as a list of
    ``{"category", "name", "command"}`` dicts.

    A present (even empty) ``config/command_library.json`` replaces the
    built-in defaults; malformed entries are dropped.  The defaults are
    used only when no valid file is found.
    """
    for path in candidate_paths():
        if path.is_file():
            try:
                data = json.loads(path.read_text(encoding="utf-8"))
            except (OSError, ValueError):
                continue
            if isinstance(data, list):
                commands = []
                for item in data:
                    if not isinstance(item, dict):
                        continue
                    category = str(item.get("category", "")).strip().lower()
                    name = str(item.get("name", "")).strip()
                    command = str(item.get("command", ""))
                    if not category or not name or not command:
                        continue
                    entry = {
                        "category": category,
                        "name": name,
                        "command": command,
                        "group": str(item.get("group")
                                      or GROUP_DIAGNOSTICS).strip(),
                    }
                    if item.get("confirm"):
                        entry["confirm"] = str(item["confirm"])
                    if item.get("description"):
                        entry["description"] = str(item["description"])
                    commands.append(entry)
                return commands  # file exists -> use it (even if empty)
    return [dict(c) for c in DEFAULT_COMMAND_LIBRARY]
