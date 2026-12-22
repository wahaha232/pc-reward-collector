"""AHEALTH run_20261222_115832 (real screens): Windows OCR missed the white
「領取」 on the step page's black pills and the sleep page's periwinkle pills,
and the 「完成」 of the 「5p 已領取!」 sheet, so 4 step and 4 sleep rewards
were skipped and the run ended on the sleep page."""
from __future__ import annotations

import unittest

from reward_collector.apps.ahealth import AHealthApp, pill_lines
from tests.test_p1_fixes import fixture_snapshot, make_app

WALK = "app_ahealth_walk_pills_1222"
SLEEP = "app_ahealth_sleep_pills_1222"
DONE = "app_ahealth_sleep_done_1222"


class PillsTest(unittest.TestCase):
    def test_walk_black_pills(self):
        centers = [l.bounds.center for l in pill_lines(fixture_snapshot(WALK, AHealthApp))]
        self.assertEqual(len(centers), 2)
        for (x, y), want_x in zip(sorted(centers), (363, 891)):
            self.assertLess(abs(x - want_x), 25)
            self.assertTrue(930 < y < 1005, y)

    def test_sleep_pills_not_the_more_points_button(self):
        centers = sorted(l.bounds.center for l in pill_lines(fixture_snapshot(SLEEP, AHealthApp)))
        self.assertEqual([round(x, -1) for x, _ in centers], [250, 580, 920])
        self.assertTrue(all(2050 < y < 2150 for _, y in centers))

    def test_pill_is_picked_as_reward(self):
        target = make_app(AHealthApp)._pick_reward(fixture_snapshot(WALK, AHealthApp), {})
        self.assertIsNotNone(target)
        self.assertTrue(930 < target.center[1] < 1005, target.center)

    def test_dimmed_pills_behind_sheet_ignored(self):
        self.assertEqual(pill_lines(fixture_snapshot(DONE, AHealthApp)), [])


class DoneSheetTest(unittest.TestCase):
    def test_done_button_under_received_text(self):
        app = make_app(AHealthApp)
        line = app._done_fallback(fixture_snapshot(DONE, AHealthApp))
        self.assertIsNotNone(line)
        self.assertTrue(2380 < line.center[1] < 2470, line.center)  # 完成 is at about y 2424

    def test_no_sheet_no_fallback(self):
        self.assertIsNone(make_app(AHealthApp)._done_fallback(fixture_snapshot(SLEEP, AHealthApp)))

    def test_sleep_page_is_a_sub_page_after_ad(self):
        # 「每睡滿2小時可獲得…」 was misread (獴) after the ad: 「新增睡眠」 still marks the page.
        app = make_app(AHealthApp)
        self.assertTrue(app._on_sub_page(fixture_snapshot(DONE, AHealthApp)))


if __name__ == "__main__":
    unittest.main()
