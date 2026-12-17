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


def _md_cell(value: object) -> str:
    text = "" if value is None else str(value)
    text = text.replace("\r\n", " ").replace("\r", " ").replace("\n", " ")
    return text.replace("|", r"\|")


def _accumulate_summary(totals: dict[str, dict[str, int]], summary: dict) -> None:
    if summary.get("mode") != "run":
        return
    for app in summary.get("apps", []):
        if not isinstance(app, dict):
            continue
        entry = totals.setdefault(app.get("app", "?"), {"runs": 0, "rewards": 0, "tapped": 0})
        entry["runs"] += 1
        entry["rewards"] += int(app.get("rewards") or 0)
        entry["tapped"] += len(app.get("tapped") or [])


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
        _accumulate_summary(totals, summary)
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
            f"| {_md_cell(app.get('app'))} | {app.get('rewards', 0)} | {len(app.get('tapped') or [])} "
            f"| {app.get('ads_closed', 0)} | {_md_cell(note or '-')} |"
        )
    lines += ["", f"## 今天累計（{day.isoformat()}）", "", "| App | 輪數 | 獎勵 | 點擊 |", "|---|---|---|---|"]
    for name, entry in sorted(daily.items()):
        lines.append(f"| {_md_cell(name)} | {entry['runs']} | {entry['rewards']} | {entry['tapped']} |")
    if not daily:
        lines.append("| - | 0 | 0 | 0 |")
    lines += ["", f"紀錄資料夾：{run_dir}", ""]
    return "\n".join(lines)


def write_report(summary: dict, run_dir: Path, day: date | None = None) -> Path:
    day = day or date.today()
    totals = daily_totals(run_dir.parent, day)
    if _run_day(run_dir) != day:
        _accumulate_summary(totals, summary)
    text = build_report(summary, run_dir, totals, day)
    path = run_dir / "report.md"
    path.write_text(text, encoding="utf-8")
    return path


def send_telegram(report: Path, script: str | None = None) -> int:
    """Send report with the shared send_report.ps1. Returns its exit code (127 = script missing)."""
    resolved = (script if script is not None else os.environ.get("RC_TELEGRAM_SCRIPT", "")).strip()
    if not resolved:
        print("[Telegram] 未設定環境變數 RC_TELEGRAM_SCRIPT，略過傳送", flush=True)
        return 127
    if not Path(resolved).is_file():
        return 127
    proc = subprocess.run(
        ["powershell", "-NoProfile", "-ExecutionPolicy", "Bypass", "-File", resolved, str(report)],
        capture_output=True,
        timeout=60,
        creationflags=CREATE_NO_WINDOW,
    )
    if proc.returncode != 0:
        raw_err = getattr(proc, "stderr", b"")
        if isinstance(raw_err, bytes):
            err = raw_err.decode("utf-8", errors="replace").strip()
        else:
            err = str(raw_err or "").strip()
        if err:
            print(f"[Telegram] send_report.ps1 錯誤：{err}", flush=True)
    return proc.returncode
