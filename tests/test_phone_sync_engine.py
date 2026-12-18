"""Shared engine fixes ported from phone guard 1.2.69-1.2.90 (12-17 sync, batch 3).

fb1975b (refusals, late-confirm order, Moloco 150 s, Play end card tap, grey
small boxes), af82952 (misound overlay, success text, claim question),
47cc0a1 (365 points cap, the question's own button), fc2054e (Google survey
ad), cb36c5f (Meta ad in Facebook: top bar only), 52ae709 (Play install
sheet, leaving a store a relaunch cannot).
"""
from __future__ import annotations

import time
import unittest
from types import SimpleNamespace
from unittest.mock import patch

from reward_collector.ad_rules import (
    find_play_endcard_button,
    find_survey_skip,
    has_play_install_sheet,
    in_remote_control_band,
    is_ad_survey,
)
from reward_collector.adb import Foreground
from reward_collector.apps.hahago import HahagoApp
from reward_collector.claim_rules import claim_question_buttons, is_claim_question, refusal_text, success_text
from reward_collector.redirect import classify_destination
from tests.test_p0_fixes import FakeAdb, H, W, make_bitwalk, snap
from tests.test_p1_fixes import make_app

AD = "com.google.android.gms.ads.AdActivity"


def events_of(app):
    names: list[tuple[str, dict]] = []
    app.logger = SimpleNamespace(event=lambda name, **k: names.append((name, k)), console=lambda *a, **k: None)
    return names


class ClaimRulesTest(unittest.TestCase):
    def test_new_refusals(self):
        for text in ("今日已達上限", "已領取過了", "上傳成功 您已達每日可獲得積分上限 3 分 所以無法獲得積分喔"):
            self.assertIsNotNone(refusal_text(text), text)

    def test_success_only_when_new(self):
        self.assertEqual(success_text("簽 到 成 功", "每 月 任 務"), "簽到成功")
        self.assertIsNone(success_text("簽到成功", "簽到成功"))

    def test_claim_question(self):
        self.assertTrue(is_claim_question("您今日累計步數為 18,367 步 是 否 確 認 上 傳 ?"))
        self.assertFalse(is_claim_question("上傳步數"))

    def test_refusal_is_not_a_reward_dialog(self):
        app = make_app(HahagoApp)
        screen = snap([("恭 喜", 400, 1100, 800, 1160), ("您 已 領 取 過 了", 380, 1200, 840, 1250), ("確 認", 540, 1400, 680, 1460)])
        self.assertIsNone(app._dialog_anchor(screen))
        self.assertIsNone(app._find_dialog_confirm(screen))

    def test_misound_overlay_is_system(self):
        self.assertEqual(classify_destination("com.miui.misound", HahagoApp.package), "SYSTEM")


def hahago_after(frames):
    app = make_app(HahagoApp)
    app.adb = FakeAdb(HahagoApp.package)
    queue = list(frames)
    app.capture = lambda label: queue.pop(0) if len(queue) > 1 else queue[0]
    return app


@patch("reward_collector.apps.base.time.sleep", lambda *_: None)
class AfterRewardTest(unittest.TestCase):
    PAGE = [("每 月 任 務", 60, 160, 400, 220), ("簽 到", 900, 600, 1060, 660)]

    def test_success_sheet_counts_and_is_closed(self):
        before = snap(self.PAGE, package=HahagoApp.package)
        after = snap(self.PAGE + [("簽 到 成 功", 420, 1150, 800, 1210), ("確 認", 540, 1400, 680, 1460)],
                     package=HahagoApp.package)
        app = hahago_after([after])
        self.assertEqual(app.after_reward(before, "after"), "confirmed")
        self.assertEqual(app.adb.taps, [(610, 1430)])

    def test_success_with_points_cap_is_refused(self):
        before = snap(self.PAGE, package=HahagoApp.package)
        after = snap(self.PAGE + [("上 傳 成 功", 420, 1100, 800, 1150), ("所 以 無 法 獲 得 積 分 喔", 300, 1200, 920, 1250),
                                  ("確 認", 540, 1400, 680, 1460)], package=HahagoApp.package)
        app = hahago_after([after])
        self.assertEqual(app.after_reward(before, "after"), "refused")

    def test_question_then_its_button_waits_for_the_answer(self):
        before = snap(self.PAGE, package=HahagoApp.package)
        question = snap(self.PAGE + [("是 否 確 認 上 傳 ?", 380, 1150, 840, 1210), ("上 傳 步 數", 640, 1400, 900, 1460)],
                        package=HahagoApp.package)
        # The question is answered at once (12-18: waiting for the next sweep
        # left it open); the dialog closes, then the cap notice comes.
        closed = snap(self.PAGE + [("載 入 中", 500, 1200, 700, 1250)], package=HahagoApp.package)
        capped = snap(self.PAGE + [("所 以 無 法 獲 得 積 分 喔", 300, 1200, 920, 1250), ("確 認", 540, 1400, 680, 1460)],
                      package=HahagoApp.package)
        app = hahago_after([question, closed, capped])
        self.assertEqual(app.after_reward(before, "q"), "changed")
        self.assertEqual(app.adb.taps[0], (770, 1430))
        self.assertFalse(app._answering_question)

    # The 12-18 365 dialog: OCR read 「稍候再試」 but not the green 「上傳步數」.
    QUESTION_1218 = [
        ("您 今 日 累 計 步 數 為 22 , 838 步", 215, 1566, 1004, 1634),
        ("是 否 確 認 上 傳 ?", 403, 1648, 806, 1704),
        ("稍 候 再 試", 319, 1824, 507, 1869),
    ]

    def test_unread_answer_button_is_the_mirror_of_decline(self):
        before = snap(self.PAGE, package=HahagoApp.package)
        question = snap(self.PAGE + self.QUESTION_1218, package=HahagoApp.package)
        done = snap(self.PAGE + [("上 傳 成 功", 420, 1100, 800, 1150), ("確 認", 540, 1400, 680, 1460)],
                    package=HahagoApp.package)
        app = hahago_after([question, done])
        self.assertEqual(app.after_reward(before, "q"), "confirmed")
        self.assertEqual(app.adb.taps[0], (W - 413, 1846))

    def test_question_still_open_after_answer_is_closed(self):
        before = snap(self.PAGE, package=HahagoApp.package)
        question = snap(self.PAGE + self.QUESTION_1218, package=HahagoApp.package)
        app = hahago_after([question])
        self.assertEqual(app.after_reward(before, "q"), "claim_question")
        # Answer, then (still open) 稍候再試 so it blocks nothing afterwards.
        self.assertEqual(app.adb.taps, [(W - 413, 1846), (413, 1846)])


class ClaimQuestionButtonsTest(unittest.TestCase):
    def lines(self, rows):
        return snap(rows).ocr.lines

    def test_read_answer_wins(self):
        rows = [("是 否 確 認 上 傳 ?", 380, 1150, 840, 1210), ("稍 候 再 試", 300, 1400, 500, 1460),
                ("上 傳 步 數", 700, 1400, 900, 1460)]
        self.assertEqual(claim_question_buttons(self.lines(rows), W, H), ((800, 1430), (400, 1430)))

    def test_no_question_no_buttons(self):
        rows = [("稍 候 再 試", 300, 1400, 500, 1460)]
        self.assertEqual(claim_question_buttons(self.lines(rows), W, H), (None, None))

    def test_centred_decline_is_not_mirrored(self):
        rows = [("是 否 確 認 上 傳 ?", 380, 1150, 840, 1210), ("取 消", 560, 1400, 660, 1460)]
        self.assertEqual(claim_question_buttons(self.lines(rows), W, H), (None, (610, 1430)))

    def test_buttons_far_below_are_ignored(self):
        rows = [("是 否 確 認 上 傳 ?", 380, 1150, 840, 1210), ("上 傳 步 數", 700, 2400, 900, 2460)]
        self.assertEqual(claim_question_buttons(self.lines(rows), W, H), (None, None))


@patch("reward_collector.apps.base.time.sleep", lambda *_: None)
@patch("reward_collector.apps.tab_nav.time.sleep", lambda *_: None)
class TabBehindQuestionTest(unittest.TestCase):
    TABS = [("首 頁", 106, 2495, 174, 2529), ("365", 288, 2496, 367, 2529), ("個 人", 1046, 2496, 1114, 2528)]

    def test_question_is_closed_before_the_tab_tap(self):
        question = snap(self.TABS + AfterRewardTest.QUESTION_1218, package=HahagoApp.package)
        clear = snap(self.TABS, package=HahagoApp.package)
        app = hahago_after([question, clear])
        app.TAB_WATCH_SECONDS = 0
        self.assertTrue(app._open_tab_step("個人"))
        self.assertEqual(app.adb.taps, [(413, 1846), (1080, 2512)])

    def test_question_that_stays_blocks_the_tab(self):
        question = snap(self.TABS + AfterRewardTest.QUESTION_1218, package=HahagoApp.package)
        app = hahago_after([question])
        self.assertFalse(app._open_tab_step("個人"))
        self.assertEqual(app.adb.taps, [(413, 1846)])


class GivenUpAdTest(unittest.TestCase):
    FYBER = "com.fyber.inneractive.sdk.activities.InneractiveFullscreenAdActivity"

    def test_same_ad_right_after_giving_up(self):
        app = make_bitwalk()
        app._given_up_ad = (self.FYBER, time.monotonic())
        self.assertTrue(app._same_ad_given_up(snap([], activity=self.FYBER)))
        self.assertFalse(app._same_ad_given_up(snap([], activity=AD)))
        app._given_up_ad = (self.FYBER, time.monotonic() - 120)
        self.assertFalse(app._same_ad_given_up(snap([], activity=self.FYBER)))

    def test_leftover_given_up_ad_restarts_without_waiting(self):
        app = make_bitwalk()
        app.adb = FakeAdb()
        app.adb.restart_app = lambda package: None
        app.clean_restarts = 0
        app.max_clean_restarts = 5
        app.launch_wait = 0
        app._given_up_ad = (self.FYBER, time.monotonic())
        app._looks_like_ad = lambda snapshot: True
        app.handle_ad = lambda *a, **k: self.fail("waited on the given-up ad again")
        with patch("reward_collector.apps.base.time.sleep", lambda *_: None):
            self.assertTrue(app._recover_main_screen(snap([], activity=self.FYBER)))
        self.assertEqual(app.clean_restarts, 1)
        self.assertIsNone(app._given_up_ad)

    def test_late_refusal_ends_the_wait_unpaid(self):
        capped = snap([("無 法 獲 得 積 分", 300, 1200, 920, 1250), ("確 認", 540, 1400, 680, 1460)],
                      package=HahagoApp.package)
        app = hahago_after([capped])
        self.assertFalse(app._await_late_confirm("late"))
        self.assertEqual(app.adb.taps, [(610, 1430)])


class AdRulesTest(unittest.TestCase):
    def test_survey(self):
        screen = snap([("回 答 問 題 以 獲 得 獎 勵", 200, 400, 1000, 460), ("略 過", 980, 2400, 1120, 2460)], activity=AD)
        self.assertTrue(is_ad_survey(screen))
        self.assertEqual(find_survey_skip(screen, W, H).text, "略 過")
        self.assertFalse(is_ad_survey(snap([("Install", 300, 2300, 700, 2360)])))

    def test_play_sheet(self):
        sheet = snap([("» Skip to Google Play", 300, 600, 920, 660), ("923K reviews", 200, 1900, 500, 1950),
                      ("Install", 300, 2300, 920, 2380)], activity=AD)
        self.assertTrue(has_play_install_sheet(sheet))
        self.assertIsNotNone(find_play_endcard_button(sheet, W, H))
        self.assertFalse(has_play_install_sheet(snap([("» Skip to Google Play", 300, 600, 920, 660)])))

    def test_control_band(self):
        self.assertTrue(in_remote_control_band(200, H))
        self.assertFalse(in_remote_control_band(337, H))


class HandleAdTest(unittest.TestCase):
    def run_ad(self, frames, **attrs):
        app = make_bitwalk()
        names = events_of(app)
        app.adb = FakeAdb()
        app.ad_timeout = 30.0
        app.end_card_timeout = 30.0
        app.max_back_presses = 0
        for key, value in attrs.items():
            setattr(app, key, value)
        queue = list(frames)
        app.capture = lambda label: queue.pop(0) if len(queue) > 1 else queue[0]
        with patch("reward_collector.apps.base.time.sleep", lambda *_: None), patch(
            "reward_collector.apps.base.PLAY_ENDCARD_GRACE", 0.05
        ):
            outcome = app.handle_ad(assume_ad=True)
        return app, outcome, [n for n, _ in names]

    def test_play_endcard_skip_tapped_twice_then_stuck(self):
        card = snap([("» Skip to Google Play", 300, 2300, 920, 2360)], activity=AD)
        app, outcome, names = self.run_ad([card])
        self.assertEqual(names.count("ad_play_endcard_tap"), 2)
        self.assertIn("ad_stuck", names)
        self.assertEqual(outcome, "ad_timeout")

    def test_play_sheet_dismissed_without_using_skip_taps(self):
        sheet = snap([("» Skip to Google Play", 300, 600, 920, 660), ("10M Downloads", 200, 1900, 500, 1950),
                      ("Install", 300, 2300, 920, 2380)], activity=AD)
        app, outcome, names = self.run_ad([sheet])
        self.assertEqual(names.count("ad_play_sheet_dismiss"), 2)
        self.assertEqual(names.count("ad_play_endcard_tap"), 2)

    def test_survey_skip_is_tapped_never_answered(self):
        survey = snap([("回 答 問 題 以 獲 得 獎 勵", 200, 400, 1000, 460), ("完 成", 520, 2000, 700, 2060),
                       ("略 過", 980, 2400, 1120, 2460)], activity=AD)
        app, outcome, names = self.run_ad([survey], ad_timeout=0.5)
        self.assertEqual(names.count("ad_survey_skip"), 2)
        self.assertNotIn((610, 2030), app.adb.taps)
        self.assertIn((1050, 2430), app.adb.taps)

    def test_moloco_gets_150_seconds(self):
        frame = snap([("Sponsored", 100, 300, 400, 340)], activity="com.moloco.sdk.FullscreenWebviewActivity")
        app = make_bitwalk()
        names = events_of(app)
        app.adb = FakeAdb()
        app.ad_timeout = 0.2
        app.max_back_presses = 0
        app.capture = lambda label: frame
        clock = [1000.0]

        def fake_sleep(seconds):
            clock[0] += max(seconds, 1.0)

        with patch("reward_collector.apps.base.time.sleep", fake_sleep), patch(
            "reward_collector.apps.base.time.monotonic", lambda: clock[0]
        ), patch("reward_collector.apps.base.is_stuck", lambda *a: False):
            app.handle_ad(assume_ad=True)
        self.assertGreaterEqual(clock[0] - 1000.0, 140.0)


class RecoverStoreTest(unittest.TestCase):
    def test_back_out_of_play_then_fresh_start(self):
        app = make_bitwalk()
        names = events_of(app)

        class StoreAdb(FakeAdb):
            restarts = 0

            def wait_for_package(self, package, timeout=0):
                return Foreground("com.android.vending", "Main")

            def restart_app(self, package):
                StoreAdb.restarts += 1

        app.adb = StoreAdb()
        app._authorize_back = lambda package: None
        with patch("reward_collector.apps.base.time.sleep", lambda *_: None):
            app.recover_to_app()
        self.assertEqual(app.adb.keys, ["BACK", "BACK", "HOME"])
        self.assertEqual(StoreAdb.restarts, 1)
        self.assertIn("recover_store_fresh", [n for n, _ in names])

    def test_plain_recover_unchanged(self):
        app = make_bitwalk()
        events_of(app)
        app.adb = FakeAdb()
        with patch("reward_collector.apps.base.time.sleep", lambda *_: None):
            app.recover_to_app()
        self.assertEqual(app.adb.keys, [])
        self.assertEqual(app.adb.launches, 1)


class RemoteAdBandTest(unittest.TestCase):
    def test_site_banner_x_below_the_bar_is_not_tapped(self):
        app = make_bitwalk()
        events_of(app)
        app.adb = FakeAdb()
        app.ad_timeout = 0.3
        app.ad_min_watch = 0.0
        app.max_back_presses = 0
        # A readable "Close" low on the page (the site's translate banner).
        frame = snap([("Preview of ihg.com", 200, 150, 900, 200), ("Close", 1000, 320, 1100, 360)],
                     package="com.facebook.katana", activity="com.facebook.ads.AudienceNetworkRemoteActivity")
        app.capture = lambda label: frame
        with patch("reward_collector.apps.base.time.sleep", lambda *_: None):
            app.handle_ad(assume_ad=True)
        self.assertNotIn((1050, 340), app.adb.taps)


if __name__ == "__main__":
    unittest.main()


class NotifyNoRewardsTest(unittest.TestCase):
    def test_rewards_without_taps_are_not_empty(self):
        from reward_collector import cli

        sent: list[str] = []
        with patch.object(cli, "notify", lambda title, body: sent.append(body)):
            cli.notify_no_rewards([{"app": "cashzine", "tapped": [], "rewards": 4, "errors": []}], False, False)
            self.assertEqual(sent, [])
            cli.notify_no_rewards([{"app": "cashzine", "tapped": [], "rewards": 0, "errors": []}], False, False)
            self.assertEqual(sent, ["目前選取的 App 都沒有可收取獎勵。"])


class CashzineCapitalIMisreadTest(unittest.TestCase):
    # 12-18 home bar as Windows OCR read it: "Invite" came out as "lnvite".
    BAR = [("Home", 69, 2510, 175, 2541), ("Shorts", 308, 2510, 422, 2541),
           ("lnvite", 563, 2510, 658, 2541), ("Follow", 798, 2510, 912, 2541)]

    def test_invite_tab_read_as_lnvite(self):
        from reward_collector import cashzine_rules as rules

        bar = snap(self.BAR, package=rules.PACKAGE)
        self.assertEqual(rules.bottom_tab(bar, "Invite").text, "lnvite")
        self.assertEqual(rules.bottom_tab(bar, "Follow").text, "Follow")
        self.assertIsNone(rules.bottom_tab(bar, "Me"))

    def test_money_bag_opens_offer_when_invite_is_unread(self):
        from reward_collector import cashzine_rules as rules

        title = [("Cashzine", 448, 162, 771, 228)]
        no_invite = [line for line in self.BAR if line[0] != "lnvite"]
        home = snap(title + no_invite, package=rules.PACKAGE)
        self.assertIsNone(rules.bottom_tab(home, "Invite"))
        # The tap that opened Invite > Offer on the phone (12-18) was (98, 197).
        self.assertEqual(rules.money_bag(home).center, (98, 195))
        # Not on other pages: no title, or no bottom bar.
        self.assertIsNone(rules.money_bag(snap(no_invite, package=rules.PACKAGE)))
        self.assertIsNone(rules.money_bag(snap(title, package=rules.PACKAGE)))


class CashzineMergedCoinTest(unittest.TestCase):
    """12-18: a coin over yellow cover lettering ("Heiress") joined it into one
    155x188 blob (fill 0.48) and was never tapped."""

    @staticmethod
    def image():
        import numpy as np
        import cv2

        img = np.full((2712, 1220, 3), 255, np.uint8)
        gold = (40, 200, 245)  # BGR, inside the coin hue band
        cv2.circle(img, (293, 1648), 58, gold, -1)
        cv2.rectangle(img, (281, 1612), (297, 1628), (200, 230, 250), -1)  # small pale icon
        for x in (210, 260, 310):  # 12 px letter strokes touching the coin
            cv2.line(img, (x, 1690), (x + 30, 1760), gold, 12)
        cv2.circle(img, (1110, 1900), 50, gold, 14)  # promo bag: a thick ring, 14 px
        return img

    def test_merged_coin_found_ring_not(self):
        from reward_collector import cashzine_rules as rules

        coins = rules.find_coins(self.image())
        self.assertEqual(len(coins), 1, coins)
        cx, cy = coins[0].center
        self.assertLess(abs(cx - 293), 45)
        self.assertLess(abs(cy - 1648), 45)
