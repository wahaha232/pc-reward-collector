"""run --telegram: write report.md and hand it to send_report.ps1."""
from __future__ import annotations

import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch

from reward_collector import cli


class CliTelegramTest(unittest.TestCase):
    def test_flag_is_parsed(self):
        parser_args = ["run", "--apps", "bitwalk", "--telegram"]
        with patch.object(cli, "cmd_run", return_value=0) as run:
            cli.main(parser_args)
        self.assertTrue(run.call_args[0][0].telegram)

    def test_send_run_report(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp) / "run_20261204_080000"
            root.mkdir()
            events = []
            logger = SimpleNamespace(root=root, event=lambda name, **k: events.append((name, k)))
            summary = {"device": "x", "apps": [], "total_rewards": 0, "mode": "run"}
            with patch.object(cli, "send_telegram", return_value=0) as send:
                code = cli.send_run_report(logger, summary)
            self.assertEqual(code, 0)
            self.assertTrue((root / "report.md").is_file())
            self.assertEqual(send.call_args[0][0], root / "report.md")
            self.assertEqual(events[0][0], "telegram")

    def test_logger_without_root(self):
        self.assertEqual(cli.send_run_report(SimpleNamespace(event=lambda *a, **k: None), {}), 127)


if __name__ == "__main__":
    unittest.main()
