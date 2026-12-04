"""report.md and today's totals across run folders."""
from __future__ import annotations

import json
import tempfile
import unittest
from datetime import date
from pathlib import Path
from unittest.mock import patch

from reward_collector.report import build_report, daily_totals, send_telegram, write_report

DAY = date(2026, 12, 4)


def make_run(root: Path, name: str, mode: str, apps: list[dict]) -> Path:
    folder = root / name
    folder.mkdir(parents=True)
    (folder / "summary.json").write_text(json.dumps({"mode": mode, "apps": apps, "total_rewards": 0}), "utf-8")
    return folder


class ReportTest(unittest.TestCase):
    def test_daily_totals_counts_only_todays_real_runs(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            make_run(root, "run_20261204_080000", "run", [{"app": "bitwalk", "rewards": 3, "tapped": ["a", "b", "c"]}])
            make_run(root, "run_20261204_120000", "run", [{"app": "bitwalk", "rewards": 2, "tapped": ["a"]}])
            make_run(root, "run_20261204_130000", "dry-run", [{"app": "bitwalk", "rewards": 9, "tapped": []}])
            make_run(root, "run_20261203_230000", "run", [{"app": "bitwalk", "rewards": 7, "tapped": []}])
            make_run(root, "scan_20261204_090000", "run", [{"app": "bitwalk", "rewards": 7, "tapped": []}])
            totals = daily_totals(root, DAY)
        self.assertEqual(totals, {"bitwalk": {"runs": 2, "rewards": 5, "tapped": 4}})

    def test_report_text(self):
        summary = {
            "device": "abc",
            "total_rewards": 4,
            "apps": [{"app": "bitwalk", "rewards": 4, "tapped": ["x"], "ads_closed": 4, "errors": [], "skipped_reason": None}],
        }
        text = build_report(summary, Path("run_20261204_080000"), {"bitwalk": {"runs": 1, "rewards": 4, "tapped": 1}}, DAY)
        self.assertIn("本次獎勵：4", text)
        self.assertIn("| bitwalk | 4 | 1 | 4 | - |", text)
        self.assertIn("| bitwalk | 1 | 4 | 1 |", text)

    def test_write_report_includes_this_run(self):
        with tempfile.TemporaryDirectory() as tmp:
            run = make_run(Path(tmp), "run_20261204_080000", "run", [{"app": "hahago", "rewards": 1, "tapped": ["a"]}])
            summary = json.loads((run / "summary.json").read_text("utf-8"))
            path = write_report(summary, run, DAY)
            self.assertIn("| hahago | 1 | 1 | 1 |", path.read_text("utf-8"))

    def test_send_telegram_missing_script(self):
        self.assertEqual(send_telegram(Path("r.md"), script=r"Z:\no\such\send_report.ps1"), 127)

    def test_send_telegram_calls_powershell(self):
        with tempfile.TemporaryDirectory() as tmp:
            script = Path(tmp) / "send_report.ps1"
            script.write_text("exit 0", "utf-8")
            with patch("reward_collector.report.subprocess.run") as run:
                run.return_value.returncode = 0
                self.assertEqual(send_telegram(Path("r.md"), script=str(script)), 0)
            args = run.call_args[0][0]
            self.assertEqual(args[0], "powershell")
            self.assertEqual(args[-2:], [str(script), "r.md"])


if __name__ == "__main__":
    unittest.main()
