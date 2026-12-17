"""Do not collect while the phone guard is collecting; scheduled-run helpers (S36)."""
from __future__ import annotations

import json
import time
from pathlib import Path

GUARD_RUNS = "/sdcard/Android/data/com.rewardadguard.app/files/collector_runs"
ACTIVE_SECONDS = 120


def parse_latest_run(ls_output: str) -> str | None:
    """First run_ entry of ``ls -1t`` (newest first)."""
    for line in (ls_output or "").splitlines():
        name = line.strip().rstrip("/")
        if name.startswith("run_"):
            return name
    return None


def guard_collecting(adb, now_epoch: float | None = None) -> bool:
    """The guard's newest run has no summary.json and its events.jsonl changed in the last 2 min."""
    try:
        latest = parse_latest_run(adb.shell("ls", "-1t", GUARD_RUNS))
    except Exception:  # noqa: BLE001 - no folder / no guard
        return False
    if latest is None:
        return False
    run = f"{GUARD_RUNS}/{latest}"
    try:
        adb.shell("ls", f"{run}/summary.json")
        return False  # the run has finished
    except Exception:  # noqa: BLE001 - missing summary = maybe still running
        pass
    try:
        mtime = float(adb.shell("stat", "-c", "%Y", f"{run}/events.jsonl").strip())
    except Exception:  # noqa: BLE001
        return False
    if now_epoch is None:
        try:
            now = float(adb.shell("date", "+%s").strip())
        except Exception:  # noqa: BLE001
            now = time.time()
    else:
        now = now_epoch
    delta = now - mtime
    return -5 <= delta <= ACTIVE_SECONDS


def recently_collected(runtime_root: Path, app_key: str, now: float, window: float = 600) -> bool:
    """Was ``app_key`` collected by a PC run that ended within ``window`` seconds?"""
    if not runtime_root.is_dir():
        return False
    for folder in runtime_root.glob("run_*"):
        summary = folder / "summary.json"
        try:
            ended = summary.stat().st_mtime
        except OSError:
            continue
        if now - ended > window or ended > now + 60:
            continue
        try:
            data = json.loads(summary.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            continue
        if data.get("mode") == "dry-run":
            continue
        run_aborted = bool(data.get("interrupted") or data.get("stopped"))
        for item in data.get("apps") or []:
            if not isinstance(item, dict) or item.get("app") != app_key:
                continue
            rewards = int(item.get("rewards") or 0)
            has_errors = bool(item.get("errors"))
            if has_errors or (run_aborted and rewards == 0):
                continue
            return True
    return False
