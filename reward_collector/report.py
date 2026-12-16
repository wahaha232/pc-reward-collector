"""Run report and today's totals (phone DailyRewardSummary / TelegramReporter, PC side).

report.md is written into the run folder; Telegram sending reuses the shared
send_report.ps1 so no bot token is kept in this repo.
"""
from __future__ import annotations

import json
import os
import subprocess
from datetime import date, datetime
from pathlib import Path

from .adb import CREATE_NO_WINDOW

DEFAULT_TELEGRAM_SCRIPT = r"D:\Claude\TELGRAM REPORT\send_report.ps1"


def _run_day(folder: Path) -> date | None:
    # run_YYYYMMDD_HHMMSS
    parts = folder.name.split("_")
    if len(parts) < 2 or parts[0] != "run":
        return None
    try:
        return datetime.strptime(parts[1], "%Y%m%d").date()
    except ValueError:
        return None


def daily_totals(runtime: Path, day: date) -> dict[str, dict[str, int]]:
    """Rewards and tapped buttons per app over all real runs of `day`."""
    totals: dict[str, dict[str, int]] = {}
    if not runtime.is_dir():
        return totals
    for folder in sorted(runtime.iterdir()):
        if not folder.is_dir() or _run_day(folder) != day:
            continue
        try:
            summary = json.loads((folder / "summary.json").read_text(encoding="utf-8"))
        except (OSError, ValueError):
            continue
        if summary.get("mode") != "run":
            continue
        for app in summary.get("apps", []):
            entry = totals.setdefault(app.get("app", "?"), {"runs": 0, "rewards": 0, "tapped": 0})
            entry["runs"] += 1
            entry["rewards"] += int(app.get("rewards") or 0)
            entry["tapped"] += len(app.get("tapped") or [])
    return totals


def build_report(summary: dict, run_dir: Path, daily: dict[str, dict[str, int]], day: date) -> str:
    lines = [
        f"# PC 獎勵守衛執行結果（{run_dir.name}）",
        "",
        f"- 裝置：{summary.get('device', '?')}",
        f"- 本次獎勵：{summary.get('total_rewards', 0)}",
    ]
    if summary.get("stopped"):
        lines.append("- 使用者停止")
    if summary.get("interrupted"):
        lines.append("- 中斷（Ctrl+C 或錯誤）")
    lines += ["", "## 本次各 App", "", "| App | 獎勵 | 點擊 | 廣告關閉 | 備註 |", "|---|---|---|---|---|"]
    for app in summary.get("apps", []):
        note = "；".join(filter(None, [app.get("skipped_reason") or "", *[str(e) for e in app.get("errors") or []]]))
        lines.append(
            f"| {app.get('app')} | {app.get('rewards', 0)} | {len(app.get('tapped') or [])} "
            f"| {app.get('ads_closed', 0)} | {note or '-'} |"
        )
    lines += ["", f"## 今天累計（{day.isoformat()}）", "", "| App | 輪數 | 獎勵 | 點擊 |", "|---|---|---|---|"]
    for name, entry in sorted(daily.items()):
        lines.append(f"| {name} | {entry['runs']} | {entry['rewards']} | {entry['tapped']} |")
    if not daily:
        lines.append("| - | 0 | 0 | 0 |")
    lines += ["", f"紀錄資料夾：{run_dir}", ""]
    return "\n".join(lines)


def write_report(summary: dict, run_dir: Path, day: date | None = None) -> Path:
    day = day or date.today()
    text = build_report(summary, run_dir, daily_totals(run_dir.parent, day), day)
    path = run_dir / "report.md"
    path.write_text(text, encoding="utf-8")
    return path


def send_telegram(report: Path, script: str | None = None) -> int:
    """Send report with the shared send_report.ps1. Returns its exit code (127 = script missing)."""
    script = script or os.environ.get("RC_TELEGRAM_SCRIPT") or DEFAULT_TELEGRAM_SCRIPT
    if not Path(script).is_file():
        return 127
    proc = subprocess.run(
        ["powershell", "-NoProfile", "-ExecutionPolicy", "Bypass", "-File", script, str(report)],
        capture_output=True,
        timeout=600,
        creationflags=CREATE_NO_WINDOW,
    )
    return proc.returncode
