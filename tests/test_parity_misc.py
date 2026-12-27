"""OCR corrections, 100 MB log cap, sequence stop rules, LINE points tab (S35)."""
from __future__ import annotations

import os
import tempfile
import time
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest import mock

from reward_collector.adb import Foreground
from reward_collector.apps.base import BaseApp
from reward_collector.apps.linewalk import LineWalkApp
from reward_collector.cli import should_start_next
from reward_collector.ocr import OcrLine, OcrResult, OcrWord
from reward_collector.ocr_corrections import apply, load, parse
from reward_collector.runlog import prune_old_runs
from reward_collector.screen import Snapshot, correct_ocr
from reward_collector.ui import Bounds


class CorrectionsTest(unittest.TestCase):
    def test_parse_and_apply(self):
        pairs = parse("# 註解\n\n搜物卡\t禮物卡\n缺欄\n同字\t同字\n禮物卡錯字長\t正\n")
        self.assertEqual(pairs[0][0], "禮物卡錯字長")
        self.assertIn(("搜物卡", "禮物卡"), pairs)
        self.assertEqual(len(pairs), 2)
        self.assertEqual(apply("立即領取搜物卡", pairs), "立即領取禮物卡")

    def test_bundled_table(self):
        self.assertIn(("澧物卡", "禮物卡"), load())

    def test_correct_ocr(self):
        ocr = OcrResult(1220, 2712, [OcrLine("搜物卡", Bounds(0, 0, 10, 10), (OcrWord("搜物卡", Bounds(0, 0, 10, 10)),))])
        fixed = correct_ocr(ocr, [("搜物卡", "禮物卡")])
        self.assertEqual(fixed.lines[0].text, "禮物卡")
        self.assertEqual(fixed.lines[0].words[0].text, "禮物卡")
        self.assertEqual(ocr.lines[0].text, "搜物卡")


class PruneTest(unittest.TestCase):
    def test_size_cap(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            now = time.time()
            for index in range(5):
                folder = root / f"run_{index}"
                folder.mkdir()
                (folder / "data.bin").write_bytes(b"x" * 1024 * 1024)
                os.utime(folder, (now - 3600 * (5 - index), now - 3600 * (5 - index)))
            removed, freed = prune_old_runs(root, days=7, now=now, max_bytes=int(2.5 * 1024 * 1024))
            self.assertEqual(sorted(p.name for p in root.iterdir()), ["run_3", "run_4"])
            self.assertEqual(removed, 3)
            self.assertEqual(freed, 3 * 1024 * 1024)

    def test_newest_kept(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            folder = root / "run_big"
            folder.mkdir()
            (folder / "data.bin").write_bytes(b"x" * 2048)
            prune_old_runs(root, max_bytes=1024)
            self.assertTrue(folder.exists())


class SequenceTest(unittest.TestCase):
    def test_rules(self):
        self.assertFalse(should_start_next(True, None, False))
        self.assertFalse(should_start_next(False, {"stop_all": True}, False))
        self.assertFalse(should_start_next(False, {"skipped_reason": "lottery_tickets_low"}, False))
        self.assertFalse(should_start_next(False, {}, True))
        self.assertTrue(should_start_next(False, {"skipped_reason": "no reward candidate on screen"}, False))
        self.assertTrue(should_start_next(False, None, False))


class TimeoutApp(BaseApp):
    key = "slow"
    name = "慢"
    package = "com.slow"

    def _collect_tabs(self, result, dry_run, max_rewards):
        for _ in range(3):
            self.capture("x")


def make_slow(clock):
    app = TimeoutApp.__new__(TimeoutApp)
    app.logger = SimpleNamespace(event=lambda name, **kw: None, console=lambda text: None)
    app.control = SimpleNamespace(checkpoint=lambda: None, paused_seconds=0.0)
    app._reward_target = None
    return app


class RunTimeoutTest(unittest.TestCase):
    def _run(self, stop_after):
        clock = [1000.0]

        def monotonic():
            clock[0] += 2000
            return clock[0]

        app = make_slow(clock)
        captured = []
        shot = SimpleNamespace(foreground=SimpleNamespace(package="com.slow", activity="Main"))
        with mock.patch("reward_collector.apps.base.capture", lambda *a, **k: captured.append(1) or shot), \
                mock.patch("reward_collector.apps.base.time.monotonic", monotonic):
            app.adb = SimpleNamespace(collapse_statusbar=lambda: None)
            app.out_dir = Path(".")
            result = app.collect(stop_after=stop_after)
        return result, captured

    def test_timeout_with_target(self):
        result, captured = self._run(5)
        self.assertEqual(result.skipped_reason, "run_timeout")
        self.assertTrue(result.stop_all)

    def test_no_target_no_timeout(self):
        result, captured = self._run(None)
        self.assertEqual(result.skipped_reason, "")
        self.assertEqual(len(captured), 3)


def snap(lines):
    ocr = OcrResult(1220, 2712, [OcrLine(t, Bounds(*b)) for t, b in lines])
    return Snapshot(image=Path("x.png"), foreground=Foreground(LineWalkApp.package, "Main"), ocr=ocr, tree=None)


@mock.patch("reward_collector.apps.linewalk.time.sleep", lambda s: None)
class LinePointsTest(unittest.TestCase):
    def test_points_then_retry(self):
        app = LineWalkApp.__new__(LineWalkApp)
        app.width, app.height = 1220, 2712
        app.logger = SimpleNamespace(event=lambda name, **kw: None, console=lambda text: None)
        taps = []
        app.adb = SimpleNamespace(tap=lambda x, y: taps.append((x, y)) or True)
        tries = []
        app._open_tab_once = lambda tab: tries.append(tab) or len(tries) == 2
        app.capture = lambda label: snap([("集點", (500, 2600, 640, 2660))])
        self.assertTrue(app.open_tab("步數"))
        self.assertEqual(tries, ["步數", "步數"])
        self.assertEqual(taps, [(570, 2630)])


if __name__ == "__main__":
    unittest.main()
