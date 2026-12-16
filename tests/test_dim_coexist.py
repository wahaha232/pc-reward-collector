"""Dim screen, phone-guard coexistence, scheduled waits (S36)."""
from __future__ import annotations

import json
import os
import tempfile
import time
import unittest
from pathlib import Path
from types import SimpleNamespace

from reward_collector import schedule
from reward_collector.guard_coexist import GUARD_RUNS, guard_collecting, parse_latest_run, recently_collected
from reward_collector.screen_dim import ScreenDimmer


class DimAdb:
    def __init__(self, answers, fail=False):
        self.answers = list(answers)
        self.calls = []
        self.fail = fail

    def shell(self, *args, timeout=30):
        if self.fail:
            raise RuntimeError("no adb")
        self.calls.append(" ".join(args))
        return self.answers.pop(0) if args[1] == "get" else ""


def logger():
    events = []
    return SimpleNamespace(event=lambda name, **kw: events.append(name), events=events)


class DimmerTest(unittest.TestCase):
    def test_dim_and_restore(self):
        adb = DimAdb(["1\n", "128\n"])
        dimmer = ScreenDimmer(adb, logger())
        self.assertTrue(dimmer.dim())
        puts = [c for c in adb.calls if " put " in c]
        self.assertTrue(puts[0].endswith("screen_brightness_mode 0"))
        self.assertTrue(puts[1].endswith("screen_brightness 1"))
        dimmer.restore()
        restored = [c for c in adb.calls if " put " in c][2:]
        self.assertEqual(restored, ["settings put system screen_brightness 128", "settings put system screen_brightness_mode 1"])
        count = len(adb.calls)
        dimmer.restore()
        self.assertEqual(len(adb.calls), count)

    def test_dim_failure(self):
        log = logger()
        self.assertFalse(ScreenDimmer(DimAdb([], fail=True), log).dim())
        self.assertIn("screen_dim_failed", log.events)


class GuardAdb:
    def __init__(self, ls="run_20261204_154000\nrun_1\n", summary=False, mtime=None, ls_fails=False):
        self.ls, self.summary, self.mtime, self.ls_fails = ls, summary, mtime, ls_fails

    def shell(self, *args, timeout=30):
        if args[:2] == ("ls", "-1t"):
            if self.ls_fails:
                raise RuntimeError("No such file")
            return self.ls
        if args[0] == "ls":
            if self.summary:
                return args[1]
            raise RuntimeError("No such file")
        if args[0] == "stat":
            if self.mtime is None:
                raise RuntimeError("stat failed")
            return f"{int(self.mtime)}\n"
        raise AssertionError(args)


class CoexistTest(unittest.TestCase):
    def test_parse(self):
        self.assertEqual(parse_latest_run("run_20261204_154000\nrun_20261204_120000\n"), "run_20261204_154000")
        self.assertIsNone(parse_latest_run(""))

    def test_guard_collecting(self):
        now = 1_000_000.0
        self.assertFalse(guard_collecting(GuardAdb(summary=True, mtime=now), now))
        self.assertTrue(guard_collecting(GuardAdb(mtime=now - 30), now))
        self.assertFalse(guard_collecting(GuardAdb(mtime=now - 600), now))
        self.assertFalse(guard_collecting(GuardAdb(ls_fails=True), now))
        self.assertTrue(GUARD_RUNS.endswith("collector_runs"))

    def test_recently_collected(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            now = time.time()
            for name, app, age in (("run_a", "bitwalk", 300), ("run_b", "linewalk", 1200)):
                folder = root / name
                folder.mkdir()
                summary = folder / "summary.json"
                summary.write_text(json.dumps({"mode": "run", "apps": [{"app": app}]}), encoding="utf-8")
                os.utime(summary, (now - age, now - age))
            self.assertTrue(recently_collected(root, "bitwalk", now))
            self.assertFalse(recently_collected(root, "linewalk", now))
            self.assertFalse(recently_collected(root, "ahealth", now))


class ScheduleCommandTest(unittest.TestCase):
    def test_scheduled_flag(self):
        with tempfile.TemporaryDirectory() as tmp:
            self.assertIn("--scheduled", schedule.script_text(Path(tmp), "bitwalk", False))


if __name__ == "__main__":
    unittest.main()
