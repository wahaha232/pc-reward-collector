"""AHEALTH home page after the 12-18 「完整記錄飲食」 card (run_20261218_215906).

The new card at the top pushed the 健康年齡獎勵 strip behind the bottom tab bar
and the 步行/睡眠 cards off screen, so only one reward was collected. The home
page is now stepped slowly until the wanted title is in the upper half, never
toward 「更多健康習慣」 (exercise tracking). Screens are real captures.
"""
from __future__ import annotations

import unittest
from types import SimpleNamespace

from reward_collector.apps.ahealth import AHealthApp
from reward_collector.apps.tab_nav import TabScroll
from tests.test_p1_fixes import fixture_snapshot, make_app

TOP = "app_ahealth_home_top_1218"
STRIP = "app_ahealth_home_strip_1218"
HABITS = "app_ahealth_home_habits_1218"


class HomeRevealTest(unittest.TestCase):
    def setUp(self):
        self.app = make_app(AHealthApp)
        self.swipes = []
        self.app.adb = SimpleNamespace(swipe=lambda *a: self.swipes.append(a) or True)
        self.app._on_sub_page = lambda snapshot: False

    def run_reveal(self, names, term, exact):
        screens = [fixture_snapshot(n, AHealthApp) for n in names]
        self.app.capture = lambda label: screens.pop(0) if len(screens) > 1 else screens[0]
        import reward_collector.apps.ahealth as mod
        sleep, mod.time.sleep = mod.time.sleep, lambda s: None
        try:
            return self.app._reveal_home_text(term, exact)
        finally:
            mod.time.sleep = sleep

    def test_strip_behind_tab_bar_scrolls_up_slowly(self):
        self.assertTrue(self.run_reveal([TOP, STRIP], "健康年齡獎勵", exact=False))
        self.assertEqual(len(self.swipes), 1)
        x1, y1, x2, y2, duration = self.swipes[0]
        self.assertGreater(y1, y2)  # content moves up
        self.assertLessEqual(y1 - y2, int(2712 * 0.35) + 1)
        self.assertGreaterEqual(duration, 800)

    def test_strip_already_visible_no_scroll(self):
        self.assertTrue(self.run_reveal([STRIP], "健康年齡獎勵", exact=False))
        self.assertEqual(self.swipes, [])

    def test_bottom_tab_is_not_the_strip_title(self):
        line = self.app._home_line(fixture_snapshot(TOP, AHealthApp), "健康年齡", exact=True)
        self.assertIsNone(line)

    def test_walk_card_found(self):
        self.assertTrue(self.run_reveal([STRIP], "步行", exact=True))
        self.assertEqual(self.swipes, [])

    def test_exercise_list_scrolls_back_up(self):
        self.run_reveal([HABITS, STRIP], "健康年齡獎勵", exact=False)
        self.assertTrue(self.swipes)
        x1, y1, x2, y2, _ = self.swipes[0]
        self.assertLess(y1, y2)  # content moves down, away from the list

    def test_never_scrolls_toward_exercise_list(self):
        self.assertFalse(self.run_reveal([HABITS], "步行", exact=True))
        self.assertTrue(all(s[1] < s[3] for s in self.swipes))


class SleepCard1222Test(HomeRevealTest):
    """run_20261222_112508: OCR missed the bold 「睡眠」 title, then the reveal
    bounced between 餐食 and 更多健康習慣 and the sleep page was skipped."""

    SLEEP = "app_ahealth_home_sleep_1222"
    DIET = "app_ahealth_home_diet_1222"
    HABITS22 = "app_ahealth_home_habits_1222"

    def test_sleep_card_found_by_sleep_time_line(self):
        self.assertTrue(self.run_reveal([self.SLEEP], "睡眠", exact=True))
        self.assertEqual(self.swipes, [])

    def test_sleep_time_line_is_the_tap_target(self):
        target = fixture_snapshot(self.SLEEP, AHealthApp).find(["睡眠"], prefer_nodes=False)
        self.assertIsNotNone(target)
        self.assertTrue(1250 < target.center[1] < 1420, target.center)

    def test_after_exercise_list_keeps_scrolling_up(self):
        self.run_reveal([self.HABITS22, self.DIET, self.DIET, self.SLEEP], "睡眠", exact=True)
        self.assertGreaterEqual(len(self.swipes), 2)
        self.assertTrue(all(s[1] < s[3] for s in self.swipes), self.swipes)  # never back down

    def test_home_more_points_is_a_reward(self):
        from dataclasses import replace

        app = make_app(AHealthApp)
        snapshot = fixture_snapshot("app_ahealth_home_morepoints_1222", AHealthApp)
        # The strip's 「領取」 comes first; once it is claimed the ad button is next.
        lines = [l for l in snapshot.ocr.lines if l.text.replace(" ", "") not in ("領取", "0領取", "○領取")]
        snapshot = replace(snapshot, ocr=replace(snapshot.ocr, lines=lines))
        target = app._pick_reward(snapshot, {})
        self.assertIsNotNone(target)
        self.assertIn("獲得更多點數", target.text.replace(" ", ""))


class StripSwipeTest(unittest.TestCase):
    def test_swipe_lands_on_cards_under_title(self):
        app = make_app(AHealthApp)
        swipes = []
        app.adb = SimpleNamespace(swipe=lambda *a: swipes.append(a) or True)
        app._collect_tab = "首頁"
        app._scroll_page(TabScroll(pages=6, horizontal=True, at_y=0.75), fixture_snapshot(STRIP, AHealthApp))
        x1, y1, x2, y2, _ = swipes[0]
        self.assertEqual(y1, y2)
        # The cards span about y 660-1006 on the real screen.
        self.assertTrue(660 < y1 < 1006, y1)
        self.assertGreater(x1, x2)

    def test_falls_back_without_title(self):
        app = make_app(AHealthApp)
        swipes = []
        app.adb = SimpleNamespace(swipe=lambda *a: swipes.append(a) or True)
        app._collect_tab = "首頁"
        app._scroll_page(TabScroll(pages=6, horizontal=True, at_y=0.75), fixture_snapshot(HABITS, AHealthApp))
        self.assertEqual(swipes[0][1], int(2712 * 0.75))


class OpenStepTest(unittest.TestCase):
    def test_card_steps_reveal_before_tapping(self):
        app = make_app(AHealthApp)
        calls = []
        app._reveal_home_text = lambda term, exact: calls.append((term, exact)) or True
        import reward_collector.apps.tab_nav as nav
        orig = nav.TabNavMixin._open_tab_step
        nav.TabNavMixin._open_tab_step = lambda self, tab: calls.append(("open", tab)) or True
        try:
            app._open_tab_step("首頁")
            app._open_tab_step("步行")
            app._open_tab_step("睡眠")
        finally:
            nav.TabNavMixin._open_tab_step = orig
        self.assertEqual(
            calls,
            [("open", "首頁"), ("健康年齡獎勵", False), ("步行", True), ("open", "步行"), ("睡眠", True), ("open", "睡眠")],
        )


if __name__ == "__main__":
    unittest.main()
