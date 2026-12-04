"""A watch-ad button's ad may start late: wait up to ad_start_wait (phone awaitAdStart)."""
from __future__ import annotations

import unittest
from types import SimpleNamespace
from unittest.mock import patch

from tests.test_p0_fixes import BITWALK_TABS, FakeAdb, make_bitwalk, snap

AD = [("廣 告", 30, 2600, 90, 2640), ("5", 1100, 200, 1140, 240)]


def recording_app(frames):
    app = make_bitwalk()
    events: list[str] = []
    app.logger = SimpleNamespace(event=lambda name, **k: events.append(name), console=lambda *a, **k: None)
    app.adb = FakeAdb()
    queue = list(frames)
    labels: list[str] = []

    def capture(label):
        labels.append(label)
        return queue.pop(0) if len(queue) > 1 else queue[0]

    app.capture = capture
    return app, events, labels


class AdStartWaitTest(unittest.TestCase):
    def test_late_ad_is_found(self):
        home = snap(BITWALK_TABS)
        ad = snap(AD, activity="com.mbridge.msdk.MBRewardVideoActivity")
        app, events, labels = recording_app([home, home, home, ad])
        with patch("reward_collector.apps.base.time.sleep", lambda *_: None):
            shot, late = app._wait_for_late_ad("recheck", expect_ad=True)
        self.assertTrue(late)
        self.assertIn("ad_started_late", events)
        self.assertEqual(len(labels), 4)

    def test_no_ad_stops_at_the_limit(self):
        home = snap(BITWALK_TABS)
        app, events, labels = recording_app([home])
        app.ad_start_wait = 12.0  # 2 + 1.2 + 3 already waited, then 2 s polls
        with patch("reward_collector.apps.base.time.sleep", lambda *_: None):
            shot, late = app._wait_for_late_ad("recheck", expect_ad=True)
        self.assertFalse(late)
        self.assertIn("ad_not_loaded", events)
        self.assertEqual(len(labels), 4)

    def test_not_an_ad_button_looks_once(self):
        home = snap(BITWALK_TABS)
        app, events, labels = recording_app([home])
        with patch("reward_collector.apps.base.time.sleep", lambda *_: None):
            app._wait_for_late_ad("recheck", expect_ad=False)
        self.assertEqual(len(labels), 1)


if __name__ == "__main__":
    unittest.main()
