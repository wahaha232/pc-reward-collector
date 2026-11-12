from __future__ import annotations

import sys
from pathlib import Path


def is_frozen() -> bool:
    return bool(getattr(sys, "frozen", False))


def resource_root() -> Path:
    if is_frozen():
        return Path(getattr(sys, "_MEIPASS", Path(sys.executable).resolve().parent))
    return Path(__file__).resolve().parent.parent


def app_root() -> Path:
    if is_frozen():
        return Path(sys.executable).resolve().parent
    return Path(__file__).resolve().parent.parent


def known_devices_path() -> Path:
    """Wireless addresses that worked before (tried when mDNS finds nothing)."""
    return app_root() / "known_devices.json"


def runtime_root() -> Path:
    return app_root() / "runtime"
