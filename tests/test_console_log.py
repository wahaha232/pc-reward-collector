"""<run>/console.log keeps every printed line (for test runs done away from the PC)."""
from __future__ import annotations

import io
import sys
import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch

from reward_collector.adb import AdbError
from reward_collector.cli import cmd_run
from reward_collector.runlog import RunLog


class ConsoleLogTest(unittest.TestCase):
    def test_printed_lines_are_copied_with_time_stamps(self):
        with tempfile.TemporaryDirectory() as tmp:
            log = RunLog(Path(tmp), quiet=True)
            screen = io.StringIO()
            with patch.object(sys, "stdout", screen):
                path = log.start_console_log()
                print("[LINE 散步趣] 已收取獎勵 1")
                print("第二行", end="")
                print("，同一行")
                log.stop_console_log()
                self.assertIs(sys.stdout, screen)  # restored
            text = path.read_text(encoding="utf-8")
        self.assertIn("已收取獎勵 1", screen.getvalue())  # still shown on screen
        lines = text.splitlines()
        self.assertRegex(lines[0], r"^\d\d:\d\d:\d\d \[LINE 散步趣\] 已收取獎勵 1$")
        self.assertRegex(lines[1], r"^\d\d:\d\d:\d\d 第二行，同一行$")

    def test_connection_failure_is_written_to_the_log(self):
        with tempfile.TemporaryDirectory() as tmp:
            log = RunLog(Path(tmp) / "run_x", quiet=True)
            args = SimpleNamespace(apps="linewalk", serial=None, connection="auto", out=None, quiet=True,
                                   max_rewards=None, dry_run=False, no_notify=True, no_controls=True,
                                   stop_after=None)
            with patch("reward_collector.cli.make_run_log", return_value=log), patch(
                "reward_collector.cli.connect", side_effect=AdbError("no online device")
            ), patch.object(sys, "stdout", io.StringIO()), patch.object(sys, "stderr", io.StringIO()):
                with self.assertRaises(AdbError):
                    cmd_run(args)
            text = (Path(tmp) / "run_x" / "console.log").read_text(encoding="utf-8")
        self.assertIn("no online device", text)
        self.assertIn("Traceback", text)


if __name__ == "__main__":
    unittest.main()
