"""HAHAGO 365 and monthly tasks tabs like the phone (S26)."""
from __future__ import annotations

import unittest
from pathlib import Path
from types import SimpleNamespace

from reward_collector.adb import Foreground
from reward_collector.apps.hahago import HahagoApp
from reward_collector.ocr import OcrLine, OcrResult
from reward_collector.screen import Snapshot
from reward_collector.ui import Bounds


def snap(lines):
    ocr = OcrResult(width=1220, height=2712, lines=[OcrLine(text=t, bounds=Bounds(*b)) for t, b in lines])
    return Snapshot(image=Path("missing.png"), foreground=Foreground(HahagoApp.package, "Main"), ocr=ocr, tree=None)


def make_app():
    app = HahagoApp.__new__(HahagoApp)
    app.width, app.height = 1220, 2712
    app.logger = SimpleNamespace(event=lambda name, **kw: None, console=lambda text: None)
    return app


class SettingsTest(unittest.TestCase):
    def test_settings(self):
        self.assertEqual(HahagoApp.collection_tabs, ("首頁", "365", "任務", "補領"))
        self.assertEqual(HahagoApp.tab_paths["任務"], ("個人", "任務"))
        self.assertIs(HahagoApp.tab_scrolls["任務"].horizontal, False)
        self.assertTrue(HahagoApp.skip_no_reward_repeat)
        self.assertTrue(HahagoApp.skip_grey_buttons)
        self.assertEqual(HahagoApp.max_rewards, 12)


class CandidateTest(unittest.TestCase):
    def pick(self, text):
        return make_app()._pick_reward(snap([(text, (300, 1400, 900, 1480))]), {})

    def test_candidates(self):
        self.assertIsNotNone(self.pick("上傳步數"))
        self.assertIsNone(self.pick("今日上傳步數：9,977 步"))
        self.assertIsNotNone(self.pick("簽到"))
        self.assertIsNone(self.pick("每日7500步簽到"))
        self.assertIsNotNone(self.pick("4k"))
        self.assertIsNone(self.pick("12 / 7分"))
        self.assertIsNone(self.pick("前往"))

    def test_sub_page(self):
        self.assertTrue(make_app()._on_sub_page(snap([("每月任務", (100, 300, 500, 360))])))


if __name__ == "__main__":
    unittest.main()
