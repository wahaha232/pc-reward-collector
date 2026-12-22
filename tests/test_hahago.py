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


class OrangeMilestonesTest(unittest.TestCase):
    """2026-12-22 run_20261222_081445: Windows OCR read none of the orange
    2k..10k / 20 buttons on 首頁, so all six were skipped."""

    def _real(self):
        from reward_collector.ocr import parse_ocr_json

        base = Path(__file__).parent / "fixtures" / "app_hahago_home_milestones_1222"
        ocr = parse_ocr_json(base.with_suffix(".ocr.json").read_text(encoding="utf-8"))
        return Snapshot(base.with_suffix(".png"), Foreground(HahagoApp.package, "Main"), ocr, None)

    def test_found_by_colour(self):
        from reward_collector.apps.hahago import orange_milestones

        found = orange_milestones(self._real())
        self.assertEqual([l.text for l in found if l.text != "20"], ["2k", "4k", "6k", "8k", "10k"])
        self.assertIn("20", [l.text for l in found])
        self.assertTrue(all(1090 < l.center[1] < 1260 for l in found))

    def test_picked_as_reward(self):
        app = make_app()
        app.reward_terms, app.avoid_terms = HahagoApp.reward_terms, HahagoApp.avoid_terms
        target = app._pick_reward(self._real(), {}, "首頁")
        self.assertIsNotNone(target)
        self.assertIn(target.text, ("2k", "4k", "6k", "8k", "10k", "20"))

    def test_no_anchor_rows_no_guess(self):
        from reward_collector.apps.hahago import orange_milestones

        self.assertEqual(orange_milestones(snap([("首頁", (100, 2490, 180, 2530))])), [])


class OrangeUploadTest(unittest.TestCase):
    def _real(self, name):
        from reward_collector.ocr import parse_ocr_json

        base = Path(__file__).parent / "fixtures" / name
        ocr = parse_ocr_json(base.with_suffix(".ocr.json").read_text(encoding="utf-8"))
        return Snapshot(base.with_suffix(".png"), Foreground(HahagoApp.package, "Main"), ocr, None)

    def test_upload_button_found_star_ignored(self):
        from reward_collector.apps.hahago import orange_upload

        found = orange_upload(self._real("app_hahago_365_upload_1222"))
        self.assertEqual([l.text for l in found], ["上傳步數"])
        self.assertTrue(900 < found[0].center[0] < 1100 and 1550 < found[0].center[1] < 1720)

    def test_upload_picked(self):
        app = make_app()
        target = app._pick_reward(self._real("app_hahago_365_upload_1222"), {}, "365")
        self.assertEqual(target.text, "上傳步數")

    def test_claimed_grey_milestones_not_added(self):
        from reward_collector.apps.hahago import orange_milestones

        self.assertEqual(orange_milestones(self._real("app_hahago_home_claimed_1222")), [])
