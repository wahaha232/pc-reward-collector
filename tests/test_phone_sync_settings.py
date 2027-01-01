"""App settings ported from phone guard 1.2.65-1.2.90 (12-17 sync, batch 2).

AHEALTH balance pill + 步行 pages=30 (scroll stops when a swipe changes
nothing), HAHAGO 補領 / 365 參加 / milestone split / unavailable pairs,
WALK EARN avoid terms, LINE 散步趣 "無法載入廣告" dialog, BITWALK
repeatable rewards (wait for ad supply).
"""
from __future__ import annotations

import time
import unittest
from unittest import mock

from reward_collector.apps.ahealth import AHealthApp
from reward_collector.apps.base import BaseApp, CollectResult, TabScroll, split_line
from reward_collector.apps.bitwalk import BitWalkApp
from reward_collector.apps.hahago import HahagoApp
from reward_collector.apps.linewalk import LineWalkApp
from reward_collector.apps.walkearn import WalkEarnApp
from reward_collector.ocr import OcrLine
from reward_collector.ui import Bounds, normalize_loose
from tests.test_p1_fixes import fixture_snapshot
from tests.test_p1_fixes import make_app as make_real
from tests.test_tab_paths import TARGET, make_app, snap


class AHealthSettingsTest(unittest.TestCase):
    def test_walk_strip_has_30_pages(self):
        self.assertEqual(AHealthApp.tab_scrolls["隨機點數"], TabScroll(pages=30, horizontal=True, at_y=0.36))

    def test_balance_is_the_top_right_pill_on_the_real_screen(self):
        app = make_real(AHealthApp)
        app.balance_pattern = AHealthApp.balance_pattern
        self.assertEqual(app._balance(fixture_snapshot("app_ahealth_survey_popup", AHealthApp)), 85306.0)

    def test_bare_numbers_lower_down_are_not_the_balance(self):
        app = make_real(AHealthApp)
        app.balance_pattern = AHealthApp.balance_pattern
        screen = snap([("160", (110, 1830, 280, 1900)), ("P 80 , 983", (880, 210, 1130, 256))])
        self.assertEqual(app._balance(screen), 80983.0)
        self.assertIsNone(app._balance(snap([("160", (110, 1830, 280, 1900))])))


class WalkEarnTest(unittest.TestCase):
    def test_descriptive_claim_lines_are_avoided(self):
        app = make_real(WalkEarnApp)
        for text in ("記錄昨晚睡眠即可領取點數", "領取 點數"):
            self.assertIsNone(app._pick_reward(snap([(text, (200, 1200, 1000, 1260))]), {}), text)
        self.assertIsNotNone(app._pick_reward(snap([("領取", (500, 1200, 700, 1260))]), {}))


class LineWalkInfoDialogTest(unittest.TestCase):
    def test_cannot_load_ad_dialog_is_closed_not_counted(self):
        app = make_real(LineWalkApp)
        screen = snap([
            ("無 法 載 入 廣 告", (380, 1150, 840, 1210)),
            ("請 稍 後 再 試 。", (400, 1240, 820, 1290)),
            ("關 閉", (540, 1420, 680, 1480)),
        ])
        target = app._find_info_dialog_close(screen)
        self.assertIsNotNone(target)
        self.assertEqual(normalize_loose(target.text), "關閉")


class SplitLineTest(unittest.TestCase):
    def line(self, text, x1=200, x2=1000):
        return OcrLine(text=text, bounds=Bounds(x1, 900, x2, 960))

    def test_merged_milestones_are_cut(self):
        pieces = split_line(self.line("4k 6k 8k 10k"), HahagoApp.split_pattern)
        self.assertEqual([p.text for p in pieces], ["4k", "6k", "8k", "10k"])
        self.assertTrue(all(a.bounds.x2 <= b.bounds.x1 for a, b in zip(pieces, pieces[1:])))

    def test_spaced_ocr_and_big_bubble(self):
        self.assertEqual([p.text for p in split_line(self.line("4 k 6 K"), HahagoApp.split_pattern)], ["4k", "6k"])
        self.assertEqual([p.text for p in split_line(self.line("20 H"), HahagoApp.split_pattern)], ["20"])

    def test_row_title_and_single_label_untouched(self):
        title = self.line("2K步數任務")
        self.assertEqual(split_line(title, HahagoApp.split_pattern), [title])
        single = self.line("4k")
        self.assertEqual(split_line(single, HahagoApp.split_pattern), [single])

    def test_hahago_taps_a_milestone_from_the_merged_line(self):
        app = make_real(HahagoApp)
        app.skip_grey_buttons = False
        target = app._pick_reward(snap([("4k 6k 8k 10k", (200, 900, 1000, 960))]), {})
        self.assertIsNotNone(target)
        self.assertEqual(target.text, "4k")


class HahagoSettingsTest(unittest.TestCase):
    def test_make_up_page(self):
        self.assertEqual(HahagoApp.collection_tabs, ("首頁", "365", "任務", "補領"))
        self.assertEqual(HahagoApp.tab_paths["補領"], ("首頁", "補領"))
        self.assertEqual(HahagoApp.tab_points["補領"], (1072, 270))
        self.assertEqual(HahagoApp.tab_scrolls["補領"], TabScroll(pages=4))
        self.assertIn("點數紀錄", HahagoApp.alt_chrome_terms)

    def test_record_page_icons_are_not_buttons(self):
        app = make_real(HahagoApp)
        app.skip_grey_buttons = False
        screen = snap([
            ("← 點 數 紀 錄", (60, 160, 400, 220)),
            ("2K", (80, 600, 160, 660)),
            ("2K步數任務", (200, 600, 520, 650)),
            ("狀 態 : 待 領 取", (200, 670, 520, 710)),
            ("領 取", (900, 610, 1060, 680)),
        ])
        target = app._pick_reward(screen, {})
        self.assertIsNotNone(target)
        self.assertEqual(normalize_loose(target.text), "領取")

    def test_join_button(self):
        app = make_real(HahagoApp)
        screen = snap([("活 動 統 計 期 間", (300, 900, 900, 950)), ("參 加", (520, 1020, 700, 1090))])
        self.assertEqual(normalize_loose(app._find_join_button(screen, "365").text), "參加")
        self.assertIsNone(app._find_join_button(screen, "任務"))
        joined = snap([("已 參 加", (520, 1020, 700, 1090))])
        self.assertIsNone(app._find_join_button(joined, "365"))
        # Not a reward either.
        self.assertIsNone(app._pick_reward(screen, {}))


class JoinApp(BaseApp):
    key = "join"
    name = "參加"
    package = TARGET
    chrome_terms = ()
    reward_terms = ("領取",)
    join_terms = {"365": ("參加",)}


@mock.patch("reward_collector.apps.base.time.sleep", lambda s: None)
class JoinFlowTest(unittest.TestCase):
    def test_join_then_confirm_then_done(self):
        join = snap([("參 加", (520, 1020, 700, 1090))])
        confirm = snap([("確 定 參 加 ?", (300, 1100, 900, 1150)), ("確 定", (520, 1300, 700, 1360))])
        done = snap([("已 參 加", (520, 1020, 700, 1090))])
        app = make_app(JoinApp, [join, confirm, done])
        app._join_tab_activity("365")
        self.assertEqual(app.adb.taps, [(610, 1055), (610, 1330)])
        self.assertIn("joined", [n for n, _ in app.events])

    def test_other_tabs_do_nothing(self):
        app = make_app(JoinApp, [snap([("參 加", (520, 1020, 700, 1090))])])
        app._join_tab_activity("任務")
        self.assertEqual(app.adb.taps, [])


class StripApp(BaseApp):
    key = "strip"
    name = "橫滑"
    package = TARGET
    chrome_terms = ()
    reward_terms = ("領取",)
    collection_tabs = ("步行",)


def collector(cls, shots, **attrs):
    app = make_app(cls, shots)
    for name, value in attrs.items():
        setattr(app, name, value)
    app.launch = lambda: True
    app.ensure_ready = lambda: None
    app.dismiss_popups = lambda: None
    app.open_tab = lambda tab: True
    app._recover_main_screen = lambda snapshot: False
    app.ad_trapped = False
    return app


@mock.patch("reward_collector.apps.base.time.sleep", lambda s: None)
class ScrollEndTest(unittest.TestCase):
    def test_unchanged_swipe_ends_a_long_strip(self):
        same = snap([("說明", (100, 1000, 300, 1050))])
        app = collector(StripApp, [same], tab_scrolls={"步行": TabScroll(pages=30, horizontal=True, at_y=0.36)})
        app._collect_tabs(CollectResult(app="strip", package=TARGET), dry_run=False, max_rewards=5)
        self.assertEqual(len(app.adb.swipes), 1)

    def test_changing_pages_keep_scrolling(self):
        pages = [snap([(f"第{i}頁", (100, 1000, 300, 1050))]) for i in range(5)]
        app = collector(StripApp, pages, tab_scrolls={"步行": TabScroll(pages=30, horizontal=True, at_y=0.36)})
        app._collect_tabs(CollectResult(app="strip", package=TARGET), dry_run=False, max_rewards=5)
        self.assertEqual(len(app.adb.swipes), 5)


class SupplyApp(StripApp):
    key = "supply"
    repeatable_rewards = True
    supply_wait_seconds = 0.0


@mock.patch("reward_collector.apps.base.time.sleep", lambda s: None)
class SupplyWaitTest(unittest.TestCase):
    def test_bitwalk_is_repeatable(self):
        self.assertTrue(BitWalkApp.repeatable_rewards)
        self.assertFalse(AHealthApp.repeatable_rewards)

    def test_no_fill_waits_three_times_then_ends(self):
        reward = snap([("領 取", (500, 1400, 640, 1460))])
        app = collector(SupplyApp, [reward])
        app.after_reward = lambda before, label, expect_ad=False: "info_dialog"
        app.info_retry_wait = 0.0
        app._collect_tabs(CollectResult(app="supply", package=TARGET), dry_run=False, max_rewards=3)
        waits = [kw["round"] for n, kw in app.events if n == "ad_supply_wait"]
        self.assertEqual(waits, [1, 2, 3])

    def test_no_wait_without_a_gap(self):
        empty = snap([("說明", (100, 1000, 300, 1050))])
        app = collector(SupplyApp, [empty])
        app._collect_tabs(CollectResult(app="supply", package=TARGET), dry_run=False, max_rewards=3)
        self.assertNotIn("ad_supply_wait", [n for n, _ in app.events])

    def test_not_repeatable_never_waits(self):
        reward = snap([("領 取", (500, 1400, 640, 1460))])
        app = collector(StripApp, [reward])
        app.after_reward = lambda before, label, expect_ad=False: "info_dialog"
        app.info_retry_wait = 0.0
        app._collect_tabs(CollectResult(app="strip", package=TARGET), dry_run=False, max_rewards=3)
        self.assertNotIn("ad_supply_wait", [n for n, _ in app.events])

    def test_wait_active_honours_checkpoint(self):
        app = collector(SupplyApp, [snap([])])
        calls = []
        app.control.checkpoint = lambda: calls.append(1)
        app._check_run_time = lambda: None
        start = time.monotonic()
        app._wait_active(0.0)
        self.assertTrue(calls)
        self.assertLess(time.monotonic() - start, 1.0)


if __name__ == "__main__":
    unittest.main()
