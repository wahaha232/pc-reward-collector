"""Back on an ad's store redirect: relaunch the app only if Back did not return to it."""
from __future__ import annotations

import unittest
from types import SimpleNamespace
from unittest.mock import patch

from reward_collector.adb import Foreground
from tests.test_p0_fixes import SOURCE, FakeAdb, make_bitwalk, snap


class RedirectClosedTest(unittest.TestCase):
    def _run(self, after_back_package):
        app = make_bitwalk()
        events: list[str] = []
        app.logger = SimpleNamespace(event=lambda name, **k: events.append(name), console=lambda *a, **k: None)
        adb = FakeAdb()
        adb.foreground = lambda: Foreground(after_back_package, "X")
        app.adb = adb
        app.ad_timeout = 0.05
        app.end_card_timeout = 0.05
        app.max_back_presses = 0
        store = snap([], package="com.android.vending", activity="com.google.android.finsky.activities.MainActivity")
        ad = snap([("廣 告", 30, 2600, 90, 2640)], activity="com.mbridge.msdk.MBRewardVideoActivity")
        frames = [store, ad]
        app.capture = lambda label: frames.pop(0) if len(frames) > 1 else frames[0]
        with patch("reward_collector.apps.base.time.sleep", lambda *_: None):
            app.handle_ad()
        return adb, events

    def test_back_returned_to_app_keeps_the_ad(self):
        adb, events = self._run(SOURCE)
        self.assertEqual(adb.keys[0], "BACK")
        self.assertIn("ad_redirect_closed", events)
        # Only the final timeout relaunches the app, not the redirect Back.
        self.assertEqual(adb.launches, 1)

    def test_back_left_elsewhere_relaunches(self):
        adb, events = self._run("com.android.vending")
        self.assertNotIn("ad_redirect_closed", events)
        self.assertEqual(adb.launches, 2)


if __name__ == "__main__":
    unittest.main()
