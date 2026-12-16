"""Daily runs with Windows Task Scheduler (phone CollectorSchedule, PC side).

Each entry is one task "PcRewardCollector_HHMM" that calls a small .cmd kept in
<app root>/schedules/, which runs run.bat without pausing. The PC must be on
and the phone connected at that time; nothing runs inside Python between runs.
"""
from __future__ import annotations

import re
import subprocess
from pathlib import Path

from .paths import app_root

TASK_PREFIX = "PcRewardCollector_"
_TIME = re.compile(r"^([01]?\d|2[0-3]):([0-5]\d)$")
_APPS = re.compile(r"^[a-z0-9,]+$")


def parse_time(value: str) -> tuple[int, int]:
    match = _TIME.match(value.strip())
    if not match:
        raise ValueError(f"時間格式要是 HH:MM（例如 08:30）：{value!r}")
    return int(match.group(1)), int(match.group(2))


def task_name(hour: int, minute: int) -> str:
    return f"{TASK_PREFIX}{hour:02d}{minute:02d}"


def script_text(root: Path, apps: str, telegram: bool) -> str:
    if not _APPS.match(apps):
        raise ValueError(f"App 名稱只能是小寫英數與逗號（例如 bitwalk,linewalk）：{apps!r}")
    extra = " --telegram" if telegram else ""
    return (
        "@echo off\r\n"
        "set RC_NO_PAUSE=1\r\n"
        f'call "{root / "run.bat"}" run --apps {apps} --no-window --no-notify{extra} --scheduled\r\n'
    )


def add(time_text: str, apps: str, telegram: bool = False, root: Path | None = None, runner=subprocess.run) -> str:
    hour, minute = parse_time(time_text)
    root = root or app_root()
    folder = root / "schedules"
    folder.mkdir(parents=True, exist_ok=True)
    name = task_name(hour, minute)
    script = folder / f"{name}.cmd"
    script.write_text(script_text(root, apps, telegram), encoding="utf-8")
    runner(
        ["schtasks", "/create", "/tn", name, "/sc", "daily", "/st", f"{hour:02d}:{minute:02d}", "/tr", f'"{script}"', "/f"],
        check=True,
        capture_output=True,
    )
    return name


def remove(time_text: str, root: Path | None = None, runner=subprocess.run) -> str:
    hour, minute = parse_time(time_text)
    name = task_name(hour, minute)
    runner(["schtasks", "/delete", "/tn", name, "/f"], check=True, capture_output=True)
    script = (root or app_root()) / "schedules" / f"{name}.cmd"
    if script.is_file():
        script.unlink()
    return name


def list_entries(root: Path | None = None) -> list[tuple[str, str]]:
    """(task name, command line) for every scheduled entry kept in schedules/."""
    folder = (root or app_root()) / "schedules"
    if not folder.is_dir():
        return []
    entries = []
    for script in sorted(folder.glob(f"{TASK_PREFIX}*.cmd")):
        lines = script.read_text(encoding="utf-8").splitlines()
        entries.append((script.stem, lines[-1] if lines else ""))
    return entries
