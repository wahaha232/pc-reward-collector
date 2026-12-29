"""CASHZINE check-in, hourly +60 and lucky draw (S31)."""
from __future__ import annotations

import tempfile
import time
import unittest
from pathlib import Path
from unittest import mock

from reward_collector import cashzine_rules as cz
from reward_collector.apps.base import CollectResult
from tests.test_cashzine_app import at, make_app, names, snap


def quiet(test):
    test = mock.patch("reward_collector.apps.cashzine.time.sleep", lambda s: None)(test)
    test = mock.patch("reward_collector.apps.cashzine.random.uniform", lambda a, b: a)(test)
    return test


@quiet
class CheckinTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)

    def _app(self, page):
        app = make_app(self.tmp.name, [page])
        app._cz_open_offer = lambda label: page
        app.rewards = []
        app._cz_ad_reward = lambda label, before, depth=0, extra=False: app.rewards.append(label) or True
        return app

    def test_ready(self):
        app = self._app(snap([("Check-in", at(900, 1200))]))
        app._step_checkin()
        self.assertEqual(app.adb.taps, [(900, 1200)])
        self.assertEqual(app.rewards, ["cz_checkin"])

    def test_done(self):
        app = self._app(snap([("Receive another 20 coins tomorrow", at(600, 1200, 900))]))
        app._step_checkin()
        self.assertIn("cz_checkin_done_today", names(app))
        self.assertEqual(app.adb.taps, [])


@quiet
class Watch60Test(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)

    def _app(self, page, sheet=None):
        app = make_app(self.tmp.name, [sheet or snap([])])
        app.opened = []
        app._cz_open_invite = lambda label, keep_watch_dialog=False: app.opened.append(label) or page
        app._cz_ad_reward = lambda label, before, depth=0, extra=False: True
        return app

    def test_cooldown_in_state(self):
        app = self._app(snap([]))
        app._state.watch_due_at = time.time() + 600
        app._step_watch60()
        self.assertEqual(app.opened, [])

    def test_cooldown_on_pill(self):
        app = self._app(snap([("59:00", at(1100, 150))]))
        app._step_watch60()
        self.assertAlmostEqual(app._state.watch_due_at, time.time() + 3540, delta=5)

    def test_ready_and_rewarded(self):
        sheet = snap([("Watch videos +60", at(600, 1500, 500))])
        app = self._app(snap([("+60", at(1100, 150))]), sheet)
        app._step_watch60()
        self.assertAlmostEqual(app._state.watch_due_at, time.time() + 3600, delta=5)
        self.assertEqual(app.adb.taps, [(1100, 150), (600, 1500)])

    def test_videos_out(self):
        app = self._app(snap([]))
        app._no_video = 2
        app._step_watch60()
        self.assertIn("cz_skip_no_video", names(app))


WHEEL = [("Spinning wheel", at(600, 300, 400))]


@quiet
class LuckyTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)

    def test_no_hour_gate(self):
        # 19:27 on 12-18 fell between the old table's sessions and was skipped;
        # the wheel page decides now, so the step always opens it.
        app = make_app(self.tmp.name, [snap([])])
        app._current_hour = lambda: 19
        opened: list[str] = []
        app._cz_open_offer = lambda label: opened.append(label)
        app._step_lucky()
        self.assertEqual(opened, ["cz_lucky"])
        self.assertIn("cz_lucky_try", names(app))
        self.assertNotIn("cz_lucky_closed", names(app))

    def _app(self, wheel, shots):
        app = make_app(self.tmp.name, shots)
        app._current_hour = lambda: 12
        app._cz_open_offer = lambda label: snap([])
        app._cz_open_wheel = lambda label: wheel
        app._result = CollectResult(app="cashzine", package=cz.PACKAGE)
        app._cz_after_award = lambda label, allow_extra=True: None
        return app

    def test_try_again_then_win(self):
        wheel = snap(WHEEL + [("Remaining Chances: 2", at(600, 900, 500)), ("GO", at(610, 1640))])
        empty = snap(WHEEL + [("the gift package is empty", at(600, 1200, 700)), ("Try Again", at(600, 1500))])
        won = snap(WHEEL + [("Congratulations", at(600, 1100)), ("+25 coins", at(600, 1200)), ("Collect", at(600, 1700))])
        after = snap(WHEEL + [("Remaining Chances: 0", at(600, 900, 500))])
        app = self._app(wheel, [empty, won, after])
        app._step_lucky()
        self.assertEqual(app._result.rewards, 1)
        self.assertEqual(app.adb.taps.count((600, 1500)), 1)  # Try Again
        self.assertEqual(app.adb.taps.count((610, 1640)), 1)  # GO

    def test_double_chance_is_closed_and_the_draws_go_on(self):
        # Phone 2026-12-28: never closed, counted as nine wins.
        wheel = snap(WHEEL + [("Remaining Chances: 2", at(600, 900, 500)), ("GO", at(610, 1640))])
        double = snap(WHEEL + [
            ("Congratulations, you have 1 chances to double", at(600, 1100, 800)),
            ("the prize wheel reward", at(600, 1160, 500)),
            ("Double Now", at(600, 1700, 300)),
        ])
        left = snap(WHEEL + [("Remaining Chances: 1", at(600, 900, 500)), ("GO", at(610, 1640))])
        won = snap(WHEEL + [("Congratulations", at(600, 1100)), ("+25 coins", at(600, 1200)), ("Collect", at(600, 1700))])
        after = snap(WHEEL + [("Remaining Chances: 0", at(600, 900, 500))])
        app = self._app(wheel, [double, left, won, after])
        app._step_lucky()
        self.assertEqual(app._result.rewards, 1)
        self.assertEqual(app.adb.taps.count((610, 1640)), 2)
        self.assertIn((1061, 889), app.adb.taps)
        self.assertNotIn((600, 1700), app.adb.taps[:2])

    def test_between_sessions(self):
        app = self._app(snap(WHEEL + [("For Next Session Starts: 00:04:14", at(600, 900, 700))]), [snap([])])
        app._step_lucky()
        self.assertEqual(app.adb.taps, [])
        self.assertIn("cz_lucky_between_sessions", names(app))

    def test_no_chances(self):
        wheel = snap(WHEEL + [("Remaining Chances: 0", at(600, 900, 500)), ("GO", at(610, 1640))])
        app = self._app(wheel, [wheel])
        app._step_lucky()
        self.assertEqual(app.adb.taps, [])


if __name__ == "__main__":
    unittest.main()
