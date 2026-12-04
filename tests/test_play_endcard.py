"""Only "Skip to Google Play" left: leave after PLAY_ENDCARD_GRACE, not the full timeout."""
from __future__ import annotations

import time
import unittest
from types import SimpleNamespace
from unittest.mock import patch

from reward_collector.ad_rules import is_play_store_endcard
from tests.test_p0_fixes import FakeAdb, make_bitwalk, snap

ENDCARD = [("» Skip to Google Play", 300, 2300, 920, 2360)]


class PlayEndcardTest(unittest.TestCase):
    def test_rule(self):
        self.assertTrue(is_play_store_endcard(snap(ENDCARD)))
        self.assertTrue(is_play_store_endcard(snap([("Skip to Goog", 300, 2300, 700, 2360)])))
        self.assertFalse(is_play_store_endcard(snap([("Install", 300, 2300, 700, 2360)])))

    def test_endcard_ends_the_ad_early(self):
        app = make_bitwalk()
        events: list[str] = []
        app.logger = SimpleNamespace(event=lambda name, **k: events.append(name), console=lambda *a, **k: None)
        app.adb = FakeAdb()
        app.ad_timeout = 30.0
        app.end_card_timeout = 30.0
        app.max_back_presses = 0
        ad = snap(ENDCARD, activity="com.google.android.gms.ads.AdActivity")
        app.capture = lambda label: ad
        started = time.monotonic()
        with patch("reward_collector.apps.base.time.sleep", lambda *_: None), patch(
            "reward_collector.apps.base.PLAY_ENDCARD_GRACE", 0.05
        ):
            outcome = app.handle_ad(assume_ad=True)
        self.assertEqual(outcome, "ad_timeout")
        self.assertIn("ad_play_endcard", events)
        self.assertIn("ad_stuck", events)
        self.assertLess(time.monotonic() - started, 5.0)


if __name__ == "__main__":
    unittest.main()
