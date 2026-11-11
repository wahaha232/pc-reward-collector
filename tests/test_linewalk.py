"""LINE 散步趣 (com.linecorp.LGWKTW): "獲得XX" buttons and the reward choice sheet."""
from __future__ import annotations

import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import MagicMock, patch

from reward_collector.adb import Foreground
from reward_collector.apps.linewalk import LineWalkApp
from reward_collector.control import Control
from reward_collector.ocr import OcrLine, OcrResult, parse_ocr_json
from reward_collector.screen import Snapshot
from reward_collector.ui import Bounds

FIXTURES = Path(__file__).parent / "fixtures"
W, H = 1220, 2712
NAV = [("集 點", 110, 2500, 196, 2548), ("好 友", 414, 2500, 500, 2548),
       ("使 用", 718, 2500, 804, 2548), ("精 選", 1024, 2500, 1110, 2548)]
TABS = [("首 頁", 110, 325, 196, 370), ("步 數", 414, 325, 500, 370),
        ("時 間", 718, 325, 804, 370), ("遊 戲", 1024, 325, 1110, 370)]


def snap(lines, activity="com.linecorp.LGWALK.MainActivity"):
    ocr = OcrResult(width=W, height=H, lines=[OcrLine(t, Bounds(*b)) for t, *b in lines])
    return Snapshot(Path("missing.png"), Foreground(LineWalkApp.package, activity), ocr)


def centered(text, cx, cy, w=240, h=50):
    return (text, cx - w // 2, cy - h // 2, cx + w // 2, cy + h // 2)


# Home screen (11-10): main button and the adjoe "獲得金幣!!" ad banner.
HOME = TABS + NAV + [
    centered("0 速 度 x3", 172, 521),
    centered("◎ 獲 得 金 幣", 599, 1096, 300),
    centered("AD", 1091, 1778, 60),
    centered("獲 得 金 幣 !!", 875, 1837, 200),
    centered("開 始 遊 玩 >", 961, 1975, 220),
    centered("· 0 即 可 獲 得", 675, 2229, 260),
]
# "獲得金幣！" choice sheet (11-10) as read by OCR.
COIN_SHEET = TABS + [
    centered("獲 得 金 幣 !", 600, 1542, 260),
    centered("跳 過 廣 告", 624, 1765, 200),
    centered("060 獲 得", 624, 1831, 180),
    centered("紅 利", 284, 1950, 100),
    centered("0 60 獲 得", 624, 2031, 200),
    centered("15 獲 得", 646, 2266, 170),
    centered("取 消", 612, 2496, 90),
]


def make_app():
    app = LineWalkApp.__new__(LineWalkApp)
    app.width, app.height = W, H
    app.logger = SimpleNamespace(event=MagicMock(), console=lambda *a, **k: None)
    app.control = Control(enabled=False)
    app.adb = MagicMock()
    app.choice_ad_start_timeout = 0.05  # real-time wait; keep tests fast
    return app


class ButtonTest(unittest.TestCase):
    def test_main_button_is_picked_not_the_ad_banner(self):
        target = make_app()._pick_reward(snap(HOME), {})
        self.assertIsNotNone(target)
        self.assertEqual(target.center, (599, 1096))

    def test_banner_alone_is_not_a_reward(self):
        lines = [line for line in HOME if "◎" not in line[0]]
        self.assertIsNone(make_app()._pick_reward(snap(lines), {}))

    def test_bottom_nav_is_app_chrome(self):
        self.assertTrue(make_app()._has_app_chrome(snap(HOME)))


class ChoiceSheetTest(unittest.TestCase):
    def test_coin_sheet_options(self):
        sheet = make_app()._parse_choice_sheet(snap(COIN_SHEET))
        self.assertEqual(sheet.bonus.center, (624, 2031))  # 紅利 ▶ 60, not the grey 跳過廣告 60
        self.assertEqual(sheet.normal.center, (646, 2266))  # 15 獲得
        self.assertEqual(sheet.cancel.center, (612, 2496))

    def test_time_tab_sheet_has_only_the_normal_button(self):
        ocr = parse_ocr_json((FIXTURES / "line_time_ticket_sheet.ocr.json").read_text(encoding="utf-8"))
        snapshot = Snapshot(FIXTURES / "line_time_ticket_sheet.png", Foreground(LineWalkApp.package, "Main"), ocr)
        sheet = make_app()._parse_choice_sheet(snapshot)
        self.assertIsNotNone(sheet)
        self.assertIsNone(sheet.bonus)
        self.assertIn("8", sheet.normal.text)
        self.assertIsNotNone(sheet.cancel)

    def test_home_is_not_a_sheet(self):
        self.assertIsNone(make_app()._parse_choice_sheet(snap(HOME)))


AD = snap([], activity="com.google.android.gms.ads.AdActivity")


class ChoiceFlowTest(unittest.TestCase):
    def _run(self, frames):
        app = make_app()
        queue = list(frames)
        app.capture = lambda label: queue.pop(0) if len(queue) > 1 else queue[0]
        app.handle_ad = MagicMock(return_value="ad_ended")
        with patch("reward_collector.apps.linewalk.time.sleep", lambda *_: None), patch(
            "reward_collector.apps.base.time.sleep", lambda *_: None
        ):
            outcome = app.after_reward(snap(HOME), "after")
        return app, outcome, [c.args for c in app.adb.tap.call_args_list]

    def test_bonus_first_watches_the_ad(self):
        app, outcome, taps = self._run([snap(COIN_SHEET), AD, fixture("line_coin_dialog")])
        self.assertEqual(outcome, "ad_ended")
        self.assertEqual(taps, [(624, 2031), (610, 1864)])  # 紅利, then 關閉 on "獲得60枚金幣！"
        app.handle_ad.assert_called_once()

    def test_ad_without_reward_dialog_is_not_counted(self):
        # 載入中… then back to the home screen, coins unchanged (run_20261110_140932).
        app, outcome, taps = self._run([snap(COIN_SHEET), AD, snap(HOME)])
        self.assertEqual(outcome, "info_dialog")

    def test_bonus_unavailable_falls_back_to_normal(self):
        app, outcome, taps = self._run([snap(COIN_SHEET), snap(COIN_SHEET), snap(HOME)])
        self.assertEqual(outcome, "confirmed")
        self.assertEqual(taps, [(624, 2031), (646, 2266)])
        self.assertEqual(app._bonus_failures, 1)

    def test_after_two_failures_goes_straight_to_normal(self):
        app = make_app()
        app._bonus_failures = 2
        frames = [snap(COIN_SHEET), snap(HOME)]
        app.capture = lambda label: frames.pop(0) if len(frames) > 1 else frames[0]
        with patch("reward_collector.apps.linewalk.time.sleep", lambda *_: None):
            self.assertEqual(app.after_reward(snap(HOME), "after"), "confirmed")
        self.assertEqual([c.args for c in app.adb.tap.call_args_list], [(646, 2266)])

    def test_normal_button_that_plays_an_ad_is_handled_as_ad(self):
        sheet = [line for line in COIN_SHEET if "紅 利" not in line[0] and "0 60" not in line[0]]
        app, outcome, taps = self._run([snap(sheet), AD, fixture("line_coin_dialog")])
        self.assertEqual(outcome, "ad_ended")
        self.assertEqual(taps, [(646, 2266), (610, 1864)])

    def test_grey_skip_button_is_never_tapped(self):
        _, _, taps = self._run([snap(COIN_SHEET), snap(COIN_SHEET), snap(HOME)])
        self.assertNotIn((624, 1831), taps)


def fixture(name, activity="com.linecorp.LGWALK.MainActivity"):
    ocr = parse_ocr_json((FIXTURES / f"{name}.ocr.json").read_text(encoding="utf-8"))
    return Snapshot(FIXTURES / f"{name}.png", Foreground(LineWalkApp.package, activity), ocr)


class LotteryScreenTest(unittest.TestCase):
    """Real 抽抽樂 screenshots from 2026-11-10."""

    def test_sheet_buttons(self):
        buttons = make_app()._lottery_buttons(fixture("line_lottery_sheet"))
        self.assertEqual(set(buttons), {"free", "big", "normal"})
        self.assertEqual(buttons["normal"].center, (901, 1243))
        self.assertEqual(buttons["big"].center, (378, 1307))
        self.assertEqual(buttons["free"].center, (923, 1398))

    def test_free_draw_on_cooldown_is_not_offered(self):
        buttons = make_app()._lottery_buttons(fixture("line_lottery_cooldown"))
        self.assertNotIn("free", buttons)
        self.assertIn("normal", buttons)

    def test_result_close_is_the_close_button_not_the_ad_or_share(self):
        app = make_app()
        close = app._lottery_result_close(fixture("line_lottery_result"))
        self.assertEqual(close.center, (610, 2077))
        self.assertIsNone(app._lottery_buttons(fixture("line_lottery_result")))

    def test_home_is_not_the_lottery(self):
        self.assertIsNone(make_app()._lottery_buttons(snap(HOME)))
        self.assertIsNone(make_app()._lottery_result_close(snap(HOME)))

    def test_in_house_ad_close_is_found_by_image(self):
        app = make_app()
        snapshot = fixture("line_lottery_free_ad")
        self.assertFalse(app._has_app_chrome(snapshot))
        targets = [t for t in app._find_close_targets(snapshot) if t.source in ("corner_close", "image_x")]
        self.assertTrue(targets)
        self.assertLess(abs(targets[0].center[0] - 1132), 25)
        self.assertLess(abs(targets[0].center[1] - 207), 25)

    def test_loading_screen_is_still_the_sheet(self):
        # "載入中…" over the sheet: the sheet's own ✕ is visible, but nothing may be
        # closed while the sheet is showing (it would close the lottery).
        snapshot = fixture("line_lottery_loading")
        self.assertIsNotNone(make_app()._lottery_buttons(snapshot))


class LeftoverSheetTest(unittest.TestCase):
    """run_20261110_135548: the 抽抽樂 sheet was left open, so no tab could be used,
    and a nudge-scroll hid "查看獎項一覽" so the sheet was no longer recognised."""

    def test_scrolled_sheet_is_still_the_lottery(self):
        buttons = make_app()._lottery_buttons(fixture("line_lottery_scrolled"))
        self.assertIsNotNone(buttons)
        self.assertEqual(buttons["normal"].center, (901, 691))

    def test_left_open_sheet_is_closed_with_its_x(self):
        app = make_app()
        with patch("reward_collector.apps.linewalk.time.sleep", lambda *_: None):
            self.assertTrue(app._clear_overlays(fixture("line_lottery_left_open")))
        tap = app.adb.tap.call_args.args
        self.assertLess(abs(tap[0] - 1119), 25)
        self.assertLess(abs(tap[1] - 325), 25)

    def test_choice_sheet_left_open_is_cancelled(self):
        app = make_app()
        with patch("reward_collector.apps.linewalk.time.sleep", lambda *_: None):
            self.assertTrue(app._clear_overlays(snap(COIN_SHEET)))
        self.assertEqual(app.adb.tap.call_args.args, (612, 2496))

    def test_main_screen_has_nothing_to_clear(self):
        app = make_app()
        self.assertFalse(app._clear_overlays(snap(HOME)))
        app.adb.tap.assert_not_called()


class Run140123Test(unittest.TestCase):
    """run_20261110_140123: 突擊挑戰 popup, slow "載入中…" ads, "獲得8張票券！" dialog."""

    def test_grey_challenge_button_is_not_a_candidate(self):
        self.assertIsNone(make_app()._pick_reward(fixture("line_challenge_counting"), {}))

    def test_challenge_waits_for_finish_then_claims(self):
        app = make_app()
        frames = [fixture("line_challenge_finish")]
        app.capture = lambda label: frames.pop(0) if frames else snap(HOME)
        app.after_reward = MagicMock(return_value="confirmed")
        app._result = SimpleNamespace(rewards=0, ads_closed=0, tapped=[])
        app._reward_done = lambda res, kind: setattr(res, "rewards", res.rewards + 1)
        with patch("reward_collector.apps.linewalk.time.sleep", lambda *_: None):
            self.assertTrue(app._handle_challenge(fixture("line_challenge_counting")))
        tap = app.adb.tap.call_args.args
        self.assertLess(abs(tap[1] - 2414), 30)  # the (now red) 獲得金幣 button
        self.assertEqual(app._result.rewards, 1)

    def test_loading_overlay_is_an_ad_not_finished(self):
        app = make_app()
        snapshot = fixture("line_ad_loading")
        self.assertTrue(app._has_app_chrome(snapshot))  # why it looked finished before
        self.assertEqual(app._ad_evidence(snapshot), (True, "hard_ad_marker"))

    def test_ticket_dialog_is_closed(self):
        app = make_app()
        target = app._find_dialog_confirm(fixture("line_ticket_dialog"))
        self.assertIsNotNone(target)
        self.assertEqual(target.center, (610, 1864))

    def test_bonus_on_cooldown_takes_normal(self):
        sheet = make_app()._parse_choice_sheet(fixture("line_sheet_bonus_cooldown"))
        self.assertIsNone(sheet.bonus)
        self.assertIn("1", sheet.normal.text)

    def test_x1_sheet_bonus_is_not_the_grey_skip(self):
        sheet = make_app()._parse_choice_sheet(fixture("line_sheet_x1"))
        self.assertEqual(sheet.bonus.center, (767, 2301))


class Run142130Test(unittest.TestCase):
    def test_bonus15_sheet(self):
        sheet = make_app()._parse_choice_sheet(fixture("line_sheet_bonus15"))
        self.assertEqual(sheet.bonus.center, (670, 2035))  # under 紅利, not the grey 跳過廣告 15

    def test_late_ad_after_choice_is_followed(self):
        # Main screen for a while, then the ad starts: handle_ad must still run.
        app = make_app()
        frames = [snap(HOME), snap(HOME), AD]
        app.capture = lambda label: frames.pop(0) if len(frames) > 1 else frames[0]
        app.handle_ad = MagicMock(return_value="ad_ended")
        with patch("reward_collector.apps.linewalk.time.sleep", lambda *_: None):
            self.assertEqual(app._follow_choice(snap(HOME), "x", "bonus_choice"), "ad_ended")
        app.handle_ad.assert_called_once_with(assume_ad=True)


class TabSwitchTest(unittest.TestCase):
    def test_home_content_is_not_the_steps_tab(self):
        app = make_app()
        home = fixture("line_home_on_steps")
        self.assertTrue(app._on_tab(home, "首頁"))
        self.assertFalse(app._on_tab(home, "步數"))
        self.assertFalse(app._on_tab(home, "時間"))

    def test_coin_dialog_is_cleared_before_switching(self):
        app = make_app()
        with patch("reward_collector.apps.linewalk.time.sleep", lambda *_: None):
            self.assertTrue(app._clear_overlays(fixture("line_coin_dialog")))
        self.assertEqual(app.adb.tap.call_args.args, (610, 1864))

    def test_coin_balance(self):
        self.assertEqual(make_app()._coin_balance(fixture("line_home_on_steps")), 620)


class LotteryFlowTest(unittest.TestCase):
    def test_order_big_then_free_then_normal(self):
        """User order (2026-11-11): 1) BIG 50張 2) 免費抽 3) 一般 5張."""
        app = make_app()
        all_three, no_free, result = (
            fixture(n) for n in ("line_lottery_all_three", "line_lottery_cooldown", "line_lottery_result")
        )
        left = {"big": 2, "free": 1, "normal": 2}
        coords = {(378, 1307): "big", (923, 1398): "free", (901, 1243): "normal"}
        pending = {"ok": False}

        def tap(x, y):
            kind = coords.get((x, y))
            if kind is None:
                return
            pending["ok"] = left[kind] > 0
            if pending["ok"]:
                left[kind] -= 1

        def sheet():
            if left["normal"] == 0:
                return snap(HOME)  # lottery finished: sheet gone, stop
            return all_three if left["free"] else no_free

        def capture(label):
            if label.startswith(("lottery_big_", "lottery_free_", "lottery_normal_")):
                return result if pending["ok"] else sheet()
            return sheet()

        app.adb.tap.side_effect = tap
        app.capture = capture
        app._open_lottery = lambda: sheet() if app._lottery_buttons(sheet()) else None
        times = iter(range(0, 100000, 30))
        result_obj = SimpleNamespace(tapped=[], rewards=0)
        app._reward_done = lambda res, kind: setattr(res, "rewards", res.rewards + 1)
        with patch("reward_collector.apps.linewalk.time.sleep", lambda *_: None), patch(
            "reward_collector.apps.linewalk.time.monotonic", lambda: next(times)
        ):
            app._collect_lottery(result_obj)
        kinds = [t.split(":")[1] for t in result_obj.tapped]
        # BIG twice, then BIG is used up (2 failed tries), then the free draw, then normal.
        self.assertEqual(kinds[:2], ["big", "big"])
        self.assertLess(kinds.index("free"), kinds.index("normal"))
        self.assertEqual([k for k in kinds if k != "big"], ["free", "normal", "normal"])
        self.assertEqual(result_obj.rewards, 5)  # 2 BIG + 1 free + 2 normal
        taps = [c.args for c in app.adb.tap.call_args_list]
        self.assertIn((610, 2077), taps)  # 關閉 on each result
        self.assertNotIn((639, 1770), taps)  # never "▶ x1 獲得"

    def test_sheet_with_all_three(self):
        buttons = make_app()._lottery_buttons(fixture("line_lottery_all_three"))
        self.assertEqual(set(buttons), {"big", "free", "normal"})


class Run111317Test(unittest.TestCase):
    """run_20261111_111317: image >> misclick into Chrome, top-left ⓧ not found,
    repeated "載入中…" failures."""

    def test_image_arrow_only_trusted_top_right(self):
        from reward_collector.vision import XClose

        app = make_app()
        ad = snap([], activity="com.google.android.gms.ads.AdActivity")
        arrows = [XClose(Bounds(761, 184, 801, 224), 0.8), XClose(Bounds(1130, 130, 1170, 170), 0.8)]
        with patch("reward_collector.apps.base.find_next_arrows", return_value=arrows):
            centers = [t.center for t in app._find_next_targets(ad)]
        self.assertNotIn((781, 204), centers)  # top middle: ad artwork, opened Chrome
        self.assertIn((1150, 150), centers)  # top-right skip arrow still used

    def test_fullscreen_ad_topleft_x_is_found(self):
        app = make_app()
        targets = [t for t in app._find_close_targets(fixture("line_ad_topleft_x", "com.inmobi.ads.rendering.InMobiAdActivity"))
                   if t.source in ("corner_close", "image_x")]
        self.assertTrue(targets)
        self.assertLess(abs(targets[0].center[0] - 37), 20)
        self.assertLess(abs(targets[0].center[1] - 37), 20)

    def test_restart_after_repeated_load_failures(self):
        app = make_app()
        app.capture = lambda label: snap(HOME)
        app.ensure_ready = MagicMock()
        app.open_tab = MagicMock()
        app._current_tab = "步數"
        app.launch_wait = 0
        with patch("reward_collector.apps.linewalk.time.sleep", lambda *_: None):
            app._after_load_failure("a")
            app.adb.restart_app.assert_not_called()
            app._after_load_failure("b")
        app.adb.restart_app.assert_called_once_with(LineWalkApp.package)
        app.open_tab.assert_called_once_with("步數")

    def test_restarts_are_capped(self):
        app = make_app()
        app.capture = lambda label: snap(HOME)
        app.ensure_ready = MagicMock()
        app.launch_wait = 0
        with patch("reward_collector.apps.linewalk.time.sleep", lambda *_: None):
            for i in range(10):
                app._after_load_failure(str(i))
        self.assertEqual(app.adb.restart_app.call_count, app.max_restarts)


class Run123159Test(unittest.TestCase):
    """run_20261111_123159: late ads counted without a reward, the deep-breath
    challenge never showed FINISH, a card ad's ⓧ sat at (86, 510)."""

    def test_late_ad_without_reward_is_not_counted(self):
        app = make_app()
        app.capture = lambda label: snap(HOME)
        with patch("reward_collector.apps.linewalk.time.sleep", lambda *_: None):
            self.assertFalse(app._late_ad_rewarded("ad_ended", snap(HOME), "late"))

    def test_late_ad_with_reward_dialog_is_counted(self):
        app = make_app()
        app.capture = lambda label: fixture("line_coin_dialog")
        with patch("reward_collector.apps.linewalk.time.sleep", lambda *_: None):
            self.assertTrue(app._late_ad_rewarded("ad_ended", snap(HOME), "late"))

    def test_deep_breath_challenge_claims_after_it_ends(self):
        app = make_app()
        app.capture = lambda label: fixture("line_challenge_breath_done")
        app.after_reward = MagicMock(return_value="confirmed")
        app._result = SimpleNamespace(rewards=0, ads_closed=0, tapped=[])
        app._reward_done = lambda res, kind: setattr(res, "rewards", res.rewards + 1)
        with patch("reward_collector.apps.linewalk.time.sleep", lambda *_: None):
            self.assertTrue(app._handle_challenge(fixture("line_challenge_breath")))
        self.assertEqual(app._result.rewards, 1)

    def test_card_ad_x_is_found(self):
        app = make_app()
        targets = [t for t in app._find_close_targets(fixture("line_card_ad_x", "com.google.android.gms.ads.AdActivity"))
                   if t.source in ("corner_close", "image_x")]
        self.assertTrue(targets)
        self.assertLess(abs(targets[0].center[0] - 86), 25)
        self.assertLess(abs(targets[0].center[1] - 510), 25)


class LotteryOptionTest(unittest.TestCase):
    """LINE 散步趣［抽抽樂］is its own option, not part of the normal collection."""

    def test_linewalk_never_draws(self):
        app = make_app()
        app._collect_lottery = MagicMock()
        with patch("reward_collector.apps.base.BaseApp._collect_tabs"):
            app._collect_tabs(SimpleNamespace(launched=True), False, None)
        app._collect_lottery.assert_not_called()

    def test_lottery_option_only_draws(self):
        from reward_collector.apps.linewalk import LineLotteryApp

        app = LineLotteryApp.__new__(LineLotteryApp)
        app.logger = SimpleNamespace(event=MagicMock(), console=lambda *a, **k: None)
        app.launch = lambda: True
        app.ensure_ready = MagicMock()
        app._collect_lottery = MagicMock()
        tabs = MagicMock()
        app.open_tab = tabs
        result = SimpleNamespace(launched=False, errors=[])
        app._collect_tabs(result, False, None)
        app._collect_lottery.assert_called_once_with(result)
        tabs.assert_not_called()
        self.assertTrue(result.launched)

    def test_not_in_all(self):
        from reward_collector.apps import resolve_apps
        from reward_collector.apps.linewalk import LineLotteryApp

        self.assertFalse(LineLotteryApp.include_in_all)
        self.assertNotIn(LineLotteryApp, resolve_apps("all"))
        self.assertEqual(resolve_apps("lottery"), [LineLotteryApp])


class LotteryTicketStopTest(unittest.TestCase):
    """Normal draws continue until fewer than 5 tickets are left (badge 0)."""

    def test_badges_are_read(self):
        counts = make_app()._lottery_counts(fixture("line_lottery_all_three"))
        self.assertEqual(counts, {"big": 47, "normal": 479})

    def _sheet(self, normal_left, big=None):
        lines = [
            centered("抽 抽 樂", 609, 383, 200),
            centered("抽 1 次", 901, 1243, 160),
            centered("5 張", 935, 1193, 100),
            centered(str(normal_left), 1079, 1140, 80),
        ]
        if big is not None:
            lines += [centered("抽 1 次", 378, 1307, 160), centered(str(big), 555, 1176, 60)]
        return snap(lines)

    def test_stops_when_normal_badge_reaches_zero(self):
        app = make_app()
        left = {"n": 3}
        result = fixture("line_lottery_result")

        def tap(x, y):
            if (x, y) == (901, 1243) and left["n"] > 0:
                left["n"] -= 1

        app.adb.tap.side_effect = tap
        app.capture = lambda label: result if label.startswith("lottery_normal_") else self._sheet(left["n"])
        app._open_lottery = lambda: self._sheet(left["n"])
        result_obj = SimpleNamespace(tapped=[], rewards=0)
        app._reward_done = lambda res, kind: setattr(res, "rewards", res.rewards + 1)
        times = iter(range(0, 100000, 30))
        with patch("reward_collector.apps.linewalk.time.sleep", lambda *_: None), patch(
            "reward_collector.apps.linewalk.time.monotonic", lambda: next(times)
        ):
            app._collect_lottery(result_obj)
        self.assertEqual(result_obj.tapped, ["抽抽樂:normal"] * 3)  # 3 draws, then badge 0 -> stop
        self.assertEqual(result_obj.rewards, 3)
        done = [c for c in app.logger.event.call_args_list if c.args[0] == "lottery_done"]
        self.assertEqual(done[0].kwargs["reason"], "一般抽獎券不足 5 張")

    def test_big_with_zero_badge_is_skipped(self):
        app = make_app()
        buttons_snapshot = self._sheet(10, big=0)
        counts = app._lottery_counts(buttons_snapshot)
        self.assertEqual(counts, {"big": 0, "normal": 10})


class BigCooldownTest(unittest.TestCase):
    """BIG must count down before the next draw; the script never waits for it."""

    def _sheet(self):
        # As seen at 13:30 on 11-11: BIG and the free draw both counting down.
        return snap([
            centered("抽 抽 樂", 609, 383, 200),
            centered("回 復 還 需", 298, 1238, 200),
            centered("00 : 15 : 06", 349, 1300, 200),
            centered("479", 1079, 1140, 80),
            centered("5 張", 935, 1193, 100),
            centered("抽 1 次", 901, 1243, 160),
            centered("回 復 還 需 00 : 12 : 53", 886, 1399, 360),
        ])

    def test_countdowns_are_read_and_big_is_not_offered(self):
        app = make_app()
        sheet = self._sheet()
        self.assertEqual(app._lottery_cooldowns(sheet), {"big": "00:15:06", "free": "00:12:53"})
        self.assertEqual(set(app._lottery_buttons(sheet)), {"normal"})

    def test_goes_straight_to_normal_without_waiting(self):
        app = make_app()
        sheet = self._sheet()
        result = fixture("line_lottery_result")
        drawn = {"n": 0}

        def tap(x, y):
            if (x, y) == (901, 1243):
                drawn["n"] += 1

        app.adb.tap.side_effect = tap
        app.capture = lambda label: result if label.startswith("lottery_normal_") else (sheet if drawn["n"] < 2 else snap(HOME))
        app._open_lottery = lambda: sheet if drawn["n"] < 2 else None
        result_obj = SimpleNamespace(tapped=[], rewards=0)
        app._reward_done = lambda res, kind: setattr(res, "rewards", res.rewards + 1)
        sleeps = []
        times = iter(range(0, 100000, 30))
        with patch("reward_collector.apps.linewalk.time.sleep", sleeps.append), patch(
            "reward_collector.apps.linewalk.time.monotonic", lambda: next(times)
        ):
            app._collect_lottery(result_obj)
        self.assertEqual(result_obj.tapped, ["抽抽樂:normal", "抽抽樂:normal"])
        self.assertLess(max(sleeps), 10)  # no long wait for the 15-minute countdown
        cooldown = [c for c in app.logger.event.call_args_list if c.args[0] == "lottery_cooldown"]
        self.assertEqual(cooldown[0].kwargs["cooldowns"], {"big": "00:15:06", "free": "00:12:53"})
