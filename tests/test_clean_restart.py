"""A leftover ad Back cannot leave: restart the app up to 5 times, then leave it to the user."""
from __future__ import annotations

import unittest
from types import SimpleNamespace
from unittest.mock import patch

from tests.test_p0_fixes import FakeAdb, make_bitwalk, snap

AD = snap([("廣 告", 30, 2600, 90, 2640)], activity="com.mbridge.msdk.MBRewardVideoActivity")


class RestartAdb(FakeAdb):
    def __init__(self):
        super().__init__()
        self.restarts = 0

    def restart_app(self, package):
        self.restarts += 1


def make_app(outcome):
    app = make_bitwalk()
    events: list[str] = []
    app.logger = SimpleNamespace(event=lambda name, **k: events.append(name), console=lambda *a, **k: None)
    app.adb = RestartAdb()
    app.launch_wait = 0.0
    app.handle_ad = lambda assume_ad=False: outcome
    app._looks_like_ad = lambda snapshot: True
    app.dismiss_popups = lambda: None
    return app, events


class CleanRestartTest(unittest.TestCase):
    def test_restarts_then_traps(self):
        app, events = make_app("ad_timeout")
        with patch("reward_collector.apps.base.time.sleep", lambda *_: None):
            results = [app._recover_main_screen(AD) for _ in range(6)]
        self.assertEqual(results, [True] * 5 + [False])
        self.assertEqual(app.adb.restarts, 5)
        self.assertTrue(app.ad_trapped)
        self.assertIn("ad_trapped", events)

    def test_closed_ad_does_not_restart(self):
        app, events = make_app("ad_closed")
        with patch("reward_collector.apps.base.time.sleep", lambda *_: None):
            self.assertTrue(app._recover_main_screen(AD))
        self.assertEqual(app.adb.restarts, 0)
        self.assertFalse(app.ad_trapped)


if __name__ == "__main__":
    unittest.main()
