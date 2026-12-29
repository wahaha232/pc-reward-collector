"""CASHZINE fixes ported from phone guard 1.2.65-1.2.82 (12-17 sync, batch 4).

d2562c9 step order, 9bcbe0d / d5f6422 look-back pass, fb1975b +60 sheet,
3984ced "Watch another video", af82952 own screen / doubling chances,
3ea122e Invite page without "Invitation", 9a8ca5c Tapjoy promo, d5f6422
Offer retry and ad time off the reading cap, 9df7495 Offer-page tiers,
non-600 extra cards and the shorts extra card's Watch Now.
"""
from __future__ import annotations

import tempfile
import unittest
from unittest import mock

from reward_collector import cashzine_rules as cz
from reward_collector.adb import Foreground
from reward_collector.apps.base import CollectResult
from tests.test_cashzine_app import AD, H, OWN, W, at, make_app, names, snap

TOP = lambda x: at(x, 120, 200, 60)  # noqa: E731 - a top tab


class StepOrderTest(unittest.TestCase):
    def test_reading_shorts_extra_run_last(self):
        self.assertEqual(
            cz.STEPS, ("checkin", "watch60", "lucky", "coins", "watch60_again", "reading", "shorts", "extra")
        )

    def test_recheck_caps(self):
        self.assertIsNone(cz.recheck_cap("reading", entered_in_main_run=False))
        self.assertEqual(cz.recheck_cap("reading", entered_in_main_run=True), cz.RECHECK_STEP_SECONDS)
        self.assertEqual(cz.recheck_cap("checkin", entered_in_main_run=False), cz.RECHECK_STEP_SECONDS)
        self.assertFalse(cz.recheck_time_cap_skips("extra", True))
        self.assertFalse(cz.recheck_time_cap_skips("shorts", False))
        self.assertTrue(cz.recheck_time_cap_skips("shorts", True))
        self.assertTrue(cz.recheck_time_cap_skips("lucky", False))


class RulesTest(unittest.TestCase):
    def test_invite_page_without_invitation_tab(self):
        page = snap([("Offer", TOP(700)), ("My Invitation Code", at(600, 600, 500))])
        self.assertTrue(cz.on_invite_page(page))
        self.assertFalse(cz.on_invite_page(snap([("Offer", TOP(700))])))

    def test_watch_videos_dialog(self):
        sheet = snap([
            ("Watch videos to get rewards", at(600, 800, 700)),
            ("Watch videos + 60 coins", at(600, 1500, 600)),
            ("My balance: 10,790 Coins", at(600, 1700, 600)),
        ])
        self.assertTrue(cz.is_watch_videos_dialog(sheet))
        self.assertTrue(cz.on_invite_page(sheet))
        self.assertEqual(cz.watch_dialog_balance(sheet), 10790)
        close = cz.watch_dialog_close_button(sheet)
        self.assertEqual(close.source, "watch_dialog_close_fallback")
        self.assertEqual(close.center, (int(W * 0.852), int(H * 0.273)))

    def test_more_video_dialog(self):
        dialog = snap([
            ("Watch another video to earn extra 69 coins", at(600, 1000, 900)),
            ("AD Claim rewards", at(600, 1500, 500)),
            ("Insist on exiting", at(600, 1700, 400)),
        ])
        self.assertTrue(cz.more_video_dialog(dialog))
        self.assertEqual(cz.more_video_claim(dialog).text, "AD Claim rewards")
        self.assertEqual(cz.more_video_exit(dialog).text, "Insist on exiting")

    def test_tapjoy_promo(self):
        promo = snap([("By Complete Tapjoy Game Tasks", at(600, 900, 800)), ("CLICK TO COMPLETE TASK NOW", at(600, 1654, 700))])
        self.assertTrue(cz.tapjoy_promo(promo))
        close = cz.tapjoy_promo_close(promo)
        self.assertEqual(close.center, (600, int(1654 + H * 0.078)))
        self.assertFalse(cz.tapjoy_promo(snap([("Tapjoy", at(600, 900))])))
        # What Windows OCR really read on 2026-12-29.
        torn = ["By Complete oy", "Game Tasks", "You get ca", "0 in 1 step", "CASH-OUT", "CLICKTO C E"]
        self.assertTrue(cz.tapjoy_promo(snap([(t, at(600, 900 + i * 60, 400)) for i, t in enumerate(torn)])))

    def test_own_screen_over_stale_ad_activity(self):
        wheel = snap([("Spinning Wheel", at(600, 300, 400)), ("Remaining Chances: 3", at(600, 1200, 400))], foreground=AD)
        self.assertTrue(cz.is_own_screen(wheel))
        self.assertFalse(cz.is_own_screen(snap([("Sponsored", at(600, 300))], foreground=AD)))

    def test_doubling_chances(self):
        wheel = snap([("Remaining Chances for Doubling: 0", at(600, 1300, 700)), ("Remaining Chances: 5", at(600, 1200, 400))])
        self.assertEqual(cz.doubling_chances(wheel), 0)
        self.assertEqual(cz.remaining_chances(wheel), 5)
        split = snap([("Remaining Chances for Doubling", at(500, 1300, 600)), ("2", at(900, 1300, 40))])
        self.assertEqual(cz.doubling_chances(split), 2)

    def test_extra_card_with_1200_total(self):
        offer = snap([
            ("Complete reading tasks to earn extra rewards", at(600, 1300, 900)),
            ("700/1200", at(300, 1500, 200)),
            ("Claim", at(1000, 1500, 160)),
        ])
        cards = cz.extra_cards(offer)
        self.assertEqual(len(cards), 1)
        self.assertEqual((cards[0]["kind"], cards[0]["saved"], cards[0]["total"]), ("reading", 700, 1200))

    def test_offer_tier_claim_and_watch_now(self):
        offer = snap([
            ("Claimed", at(200, 1100, 160)),
            ("Claim", at(420, 1100, 160)),
            ("Claim", at(640, 1100, 160)),
            ("Earn Extra Rewards by Watching Shorts", at(600, 1300, 900)),
            ("0/600", at(300, 1450, 160)),
            ("Watch Now", at(1000, 1450, 200)),
        ])
        self.assertEqual(cz.offer_tier_claim(offer, "shorts").center, (420, 1100))
        self.assertIsNone(cz.offer_tier_claim(offer, "reading"))
        self.assertEqual(cz.shorts_extra_watch_now(offer).center, (1000, 1450))
        done = snap([("Today's tasks are complete", at(600, 1100, 600)),
                     ("Earn Extra Rewards by Watching Shorts", at(600, 1300, 900))])
        self.assertTrue(cz.offer_tasks_complete(done, "shorts"))


@mock.patch("reward_collector.apps.cashzine.time.sleep", lambda s: None)
@mock.patch("reward_collector.apps.cashzine.random.uniform", lambda a, b: a)
class FlowTest(unittest.TestCase):
    def test_ad_reward_counts_more_video_and_claims_one_more(self):
        with tempfile.TemporaryDirectory() as tmp:
            dialog = snap([
                ("Watch another video to earn extra 69 coins", at(600, 1000, 900)),
                ("AD Claim rewards", at(600, 1500, 500)),
                ("Insist on exiting", at(600, 1700, 400)),
            ])
            plain = snap([("Home", at(100, 2600)), ("Shorts", at(400, 2600))])
            app = make_app(tmp, [plain, dialog, dialog])
            app._result = CollectResult(app="cashzine", package=cz.PACKAGE)
            app._reward_done = lambda result, kind: setattr(result, "rewards", result.rewards + 1)
            outcomes = iter(["ad_stuck", "ad_ended"])
            app.handle_ad = lambda assume_ad=False: next(outcomes, "ad_ended")
            self.assertTrue(app._cz_ad_reward("cz_shorts_tier", plain, depth=1))
            self.assertIn("cz_more_video", names(app))
            self.assertGreaterEqual(app._result.rewards, 1)

    def test_more_video_exit_when_no_videos_left(self):
        with tempfile.TemporaryDirectory() as tmp:
            dialog = snap([("Watch another video to earn extra 9 coins", at(600, 1000, 900)),
                           ("AD Claim rewards", at(600, 1500, 500)), ("Insist on exiting", at(600, 1700, 400))])
            gone = snap([("Home", at(100, 2600)), ("Shorts", at(400, 2600))])
            app = make_app(tmp, [dialog, gone])
            app._no_video = app.NO_VIDEO_LIMIT
            app._cz_more_video("x", dialog, depth=1)
            self.assertIn((600, 1700), app.adb.taps)
            self.assertNotIn((600, 1500), app.adb.taps)

    def test_tapjoy_promo_closed_by_its_x(self):
        with tempfile.TemporaryDirectory() as tmp:
            promo = snap([("CLICK TO COMPLETE TASK NOW", at(600, 1654, 700))])
            page = snap([("Offer", TOP(700)), ("Invitation", TOP(300))])
            app = make_app(tmp, [page])
            out = app._cz_close_tapjoy_promo(promo, "t")
            self.assertIs(out, page)
            self.assertEqual(app.adb.taps, [(600, int(1654 + H * 0.078))])
            self.assertIn("cz_tapjoy_closed", names(app))

    def test_offer_retried_once(self):
        with tempfile.TemporaryDirectory() as tmp:
            app = make_app(tmp, [snap([])])
            calls = []
            app._cz_open_offer_once = lambda label: calls.append(label) or None
            self.assertIsNone(app._cz_open_offer("cz_read"))
            self.assertEqual(calls, ["cz_read", "cz_read_retry"])
            self.assertIn("cz_offer_retry", names(app))

    def test_lucky_award_skips_double_at_zero(self):
        with tempfile.TemporaryDirectory() as tmp:
            award = snap([("Awarded +30 coins", at(600, 1000, 500)), ("Win double rewards", at(600, 1500, 500))])
            app = make_app(tmp, [award, snap([])])
            app._cz_close_awarded = lambda label: True
            taken = []
            app._cz_ad_reward = lambda *a, **k: taken.append(a) or True
            app._cz_after_award("lucky", allow_extra=False)
            self.assertEqual(taken, [])
            self.assertIn("cz_extra_skipped", names(app))

    def test_offer_tiers_claimed(self):
        with tempfile.TemporaryDirectory() as tmp:
            awarded = snap([("Awarded +30 coins", at(600, 1000, 500))])
            app = make_app(tmp, [awarded])
            app._result = CollectResult(app="cashzine", package=cz.PACKAGE)
            app._reward_done = lambda result, kind: setattr(result, "rewards", result.rewards + 1)
            app._cz_open_offer = lambda label: snap([])
            tiers = iter([cz.Target("Claim", cz.Bounds(380, 1080, 460, 1120), 100, "t")] * 2)
            app._cz_scroll_find = lambda label, pages, finder, quiet=False: (
                (snap([]), t) if (t := next(tiers, None)) is not None else None
            )
            app._cz_screen = lambda label: awarded
            app._cz_after_award = lambda label, allow_extra=True: None
            self.assertEqual(app._cz_claim_offer_tiers("shorts", "cz_shorts"), 2)
            self.assertEqual(app._result.rewards, 2)
            self.assertEqual(app._state.shorts_today(), 60)

    def test_shorts_tasks_complete_marks_done(self):
        with tempfile.TemporaryDirectory() as tmp:
            app = make_app(tmp, [snap([])])
            app._cz_claim_offer_tiers = lambda kind, label: 0
            app._cz_open_offer = lambda label: snap([])
            app._cz_scroll_find = lambda label, pages, finder, quiet=False: (snap([]), "complete")
            app._step_shorts()
            self.assertTrue(app._state.done_today("shorts"))
            self.assertIn("cz_shorts_tasks_complete", names(app))


class AdHookTest(unittest.TestCase):
    def test_more_video_appearing_ends_the_ad(self):
        with tempfile.TemporaryDirectory() as tmp:
            app = make_app(tmp)
            ad = snap([("Sponsored", at(600, 300))], foreground=AD)
            dialog = snap([("Watch another video to earn extra 9 coins", at(600, 1000, 900))])
            self.assertIsNone(app._ad_frame_outcome(ad, 1.0, True))
            self.assertEqual(app._ad_frame_outcome(dialog, 6.0, False), "ad_ended")

    def test_dialog_already_up_is_not_the_end(self):
        with tempfile.TemporaryDirectory() as tmp:
            app = make_app(tmp)
            dialog = snap([("Watch another video to earn extra 9 coins", at(600, 1000, 900))], foreground=AD)
            self.assertIsNone(app._ad_frame_outcome(dialog, 1.0, True))

    def test_back_on_wheel_after_sdk_page_ends_the_ad(self):
        with tempfile.TemporaryDirectory() as tmp:
            app = make_app(tmp)
            sdk = snap([("Sponsored", at(600, 300))], foreground=Foreground("com.mbridge.ads", "X"))
            wheel = snap([("Spinning Wheel", at(600, 300, 400))], foreground=AD)
            self.assertIsNone(app._ad_frame_outcome(sdk, 1.0, True))
            self.assertEqual(app._ad_frame_outcome(wheel, 8.0, False), "ad_ended")
            self.assertTrue(app._skip_ad_controls(wheel))


if __name__ == "__main__":
    unittest.main()
