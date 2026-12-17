from __future__ import annotations

import os
import sys
from pathlib import Path


def is_frozen() -> bool:
    return bool(getattr(sys, "frozen", False))


def _is_writable_dir(path: Path) -> bool:
    probe = path / f".rc_write_probe_{os.getpid()}"
    try:
        path.mkdir(parents=True, exist_ok=True)
        probe.write_text("", encoding="utf-8")
        probe.unlink(missing_ok=True)
        return True
    except OSError:
        try:
            probe.unlink(missing_ok=True)
        except OSError:
            pass
        return False


def resource_root() -> Path:
    if is_frozen():
        return Path(getattr(sys, "_MEIPASS", Path(sys.executable).resolve().parent))
    return Path(__file__).resolve().parent.parent


def app_root() -> Path:
    if is_frozen():
        exe_dir = Path(sys.executable).resolve().parent
        if _is_writable_dir(exe_dir):
            return exe_dir
        local_app_data = os.environ.get("LOCALAPPDATA")
        fallback = (
            Path(local_app_data) if local_app_data else Path.home() / "AppData" / "Local"
        ) / "RewardCollector"
        try:
            fallback.mkdir(parents=True, exist_ok=True)
        except OSError:
            pass
        return fallback
    return Path(__file__).resolve().parent.parent


def known_devices_path() -> Path:
    """Wireless addresses that worked before (tried when mDNS finds nothing)."""
    return app_root() / "known_devices.json"


def runtime_root() -> Path:
    return app_root() / "runtime"
