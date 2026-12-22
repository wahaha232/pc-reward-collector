"""AHEALTH home strip, walk and sleep tabs like the phone (S24)."""
from __future__ import annotations

import unittest
from pathlib import Path
from types import SimpleNamespace

from reward_collector.adb import Foreground
from reward_collector.apps.ahealth import AHealthApp
from reward_collector.ocr import OcrLine, OcrResult
from reward_collector.screen import Snapshot
from reward_collector.ui import Bounds


def snap(lines):
    ocr = OcrResult(width=1220, height=2712, lines=[OcrLine(text=t, bounds=Bounds(*b)) for t, b in lines])
    return Snapshot(image=Path("screen.png"), foreground=Foreground(AHealthApp.package, "Main"), ocr=ocr, tree=None)


def make_app():
    app = AHealthApp.__new__(AHealthApp)
    app.width, app.height = 1220, 2712
    app.logger = SimpleNamespace(event=lambda name, **kw: None, console=lambda text: None)
    return app


class SettingsTest(unittest.TestCase):
    def test_settings(self):
        self.assertEqual(AHealthApp.collection_tabs, ("首頁", "步行", "睡眠"))
        self.assertEqual(AHealthApp.tab_paths, {"步行": ("首頁", "步行"), "睡眠": ("首頁", "睡眠")})
        self.assertEqual(set(AHealthApp.tab_scrolls), {"首頁", "步行", "睡眠"})
        self.assertTrue(all(spec.horizontal for spec in AHealthApp.tab_scrolls.values()))
        self.assertEqual(AHealthApp.done_terms, ("完成",))
        self.assertIn("睡眠模式已開啟", AHealthApp.blocker_screens)
        self.assertEqual(AHealthApp.max_rewards, 60)

    def test_avoid_terms(self):
        self.assertNotIn("更多", AHealthApp.avoid_terms)
        self.assertIn("更多健康習慣", AHealthApp.avoid_terms)


class CandidateTest(unittest.TestCase):
    def pick(self, text):
        app = make_app()
        return app._pick_reward(snap([(text, (300, 1400, 900, 1480))]), {})

    def test_more_points_is_candidate(self):
        self.assertIsNotNone(self.pick("獲得更多積分"))

    def test_renamed_more_points_is_candidate(self):
        # 12-21 rename; PC skipped it on 首頁/步行/睡眠 (run_20261222_112508).
        self.assertIsNotNone(self.pick("獲得更多點數"))

    def test_short_video_is_not(self):
        self.assertIsNone(self.pick("觀看 1 部健康短影音並領取點數"))

    def test_double_points_is_not(self):
        self.assertIsNone(self.pick("2倍點數"))

    def test_claim_is_candidate(self):
        self.assertIsNotNone(self.pick("領取"))

    def test_sub_page(self):
        app = make_app()
        self.assertTrue(app._on_sub_page(snap([("每500步數獲得隨機點數", (100, 300, 900, 360))])))


if __name__ == "__main__":
    unittest.main()
