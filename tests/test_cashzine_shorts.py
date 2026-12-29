"""CASHZINE shorts and +600 extra rewards (S34)."""
from __future__ import annotations

import tempfile
import unittest
from unittest import mock

from reward_collector import cashzine_rules as cz
from reward_collector.adb import Foreground
from reward_collector.apps.base import CollectResult
from tests.test_cashzine_app import at, make_app, names, snap

PLAYER = Foreground(cz.PACKAGE, "com.novelah.page.shorts.PlayerActivity")
BAR = [("Home", at(150, 2600)), ("Shorts", at(450, 2600)), ("Invite", at(750, 2600))]
LISTING = snap(BAR + [("Continue", at(600, 600))])


def quiet(test):
    test = mock.patch("reward_collector.apps.cashzine.time.sleep", lambda s: None)(test)
    test = mock.patch("reward_collector.apps.cashzine.random.uniform", lambda a, b: a)(test)
    return test


class SwipeAdb:
    def __init__(self):
        self.swipes = []
        self.taps = []
        self.keys = []

    def swipe(self, *args):
        self.swipes.append(args)
        return True

    def tap(self, x, y):
        self.taps.append((x, y))
        return True

    def keyevent(self, key):
        self.keys.append(key)
        return True


@quiet
class ShortsTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)

    def _app(self, shots):
        app = make_app(self.tmp.name, shots)
        app.adb = SwipeAdb()
        app.opened = []
        app._cz_open_offer = lambda label: app.opened.append(label) or snap([])
        app._cz_claim_offer_tiers = lambda kind, label: 0
        app._cz_scroll_find = lambda label, pages, finder, quiet=False: (snap([]), cz.Target("Watch Now", cz.Bounds(900, 1000, 1100, 1060), 100, "x"))
        app.plays = []
        app._cz_shorts_play = lambda label: app.plays.append(label) or len(app.plays) == 1
        app._cz_after_award = lambda label, allow_extra=True: None
        app._result = CollectResult(app="cashzine", package=cz.PACKAGE)
        return app

    def test_cap_reached(self):
        app = self._app([snap([])])
        app._state.add_shorts(900)
        app._step_shorts()
        self.assertEqual(app.opened, [])

    def test_loop(self):
        award = snap([("Awarded", at(600, 1000)), ("+30 coins", at(600, 1100))], PLAYER)
        app = self._app([snap([], PLAYER), award, LISTING])
        app._step_shorts()
        self.assertEqual(len(app.adb.swipes), 1)
        self.assertEqual(app._result.rewards, 1)
        self.assertEqual(app._state.shorts_today(), 30)
        self.assertIn("cz_shorts_lost", names(app))

    def test_offer_page_after_a_claim_goes_back_to_the_player(self):
        award = snap([("Awarded", at(600, 1000)), ("+30 coins", at(600, 1100))], PLAYER)
        app = self._app([snap([], PLAYER), award, LISTING, snap([], PLAYER), award, LISTING])
        app._cz_shorts_play = lambda label: app.plays.append(label) or len(app.plays) in (1, 3)
        app._step_shorts()
        self.assertEqual(app.opened[:2], ["cz_shorts", "cz_shorts_resume1"])
        self.assertEqual(app._result.rewards, 2)

    def test_claim_opens_panel(self):
        claim = snap([("Claim", at(600, 1500))], PLAYER)
        panel = snap([("Earn coins daily", at(600, 500, 500))], PLAYER)
        app = self._app([claim, panel, LISTING])
        calls = []
        app._cz_claim_panel_tiers = lambda kind, track: calls.append(track)
        app._step_shorts()
        self.assertIn("shorts", calls)

    def test_panel_limit(self):
        panel = snap([("Earned by Watching Shorts", at(600, 500, 600))], PLAYER)
        app = self._app([panel])
        app._cz_claim_panel_tiers = lambda kind, track: None
        app._step_shorts()
        opens = [kw["count"] for name, kw in app.events if name == "cz_shorts_panel_open"]
        self.assertEqual(opens[-1], 6)

    def test_play_second_candidate(self):
        app = make_app(self.tmp.name, [snap(BAR + [("Continue", at(600, 600)), ("Hot drama recommendations", at(400, 900, 600)), ("Drama A", at(610, 1400, 300))]), snap([], PLAYER)])
        results = [False, True]
        app.adb.tap = lambda x, y: results.pop(0)
        self.assertTrue(app._cz_shorts_play("x"))


@quiet
class ExtraTest(unittest.TestCase):
    def test_cards(self):
        with tempfile.TemporaryDirectory() as tmp:
            screen = snap([
                ("Complete reading tasks to earn extra rewards", at(600, 600, 1000)),
                ("210/600", at(300, 800)),
                ("Claim", at(1000, 800)),
                ("Complete shorts tasks to earn extra rewards", at(600, 1300, 1000)),
                ("0/600", at(300, 1500)),
                ("Claim", at(1000, 1500)),
            ])
            app = make_app(tmp, [screen])
            app.adb = SwipeAdb()
            app._cz_open_offer = lambda label: screen
            rewards = []
            app._cz_ad_reward = lambda label, before, depth=0, extra=False: rewards.append((label, extra)) or True
            app._step_extra()
            self.assertEqual(rewards[0], ("cz_extra_reading", True))
            self.assertNotIn((1000, 1500), app.adb.taps)


if __name__ == "__main__":
    unittest.main()
