"""InMobi ads get min(ad_timeout, 60 s) (phone adTimeoutNow)."""
from __future__ import annotations

import time
import unittest
from unittest.mock import patch

from tests.test_p0_fixes import FakeAdb, make_bitwalk, snap

INMOBI = "com.inmobi.ads.rendering.InMobiAdActivity"


class InMobiTimeoutTest(unittest.TestCase):
    def test_timeout_for_activity(self):
        app = make_bitwalk()
        app.ad_timeout = 120.0
        self.assertEqual(app._ad_timeout_for(INMOBI), 60.0)
        self.assertEqual(app._ad_timeout_for("com.mbridge.msdk.MBRewardVideoActivity"), 120.0)
        self.assertEqual(app._ad_timeout_for(None), 120.0)
        app.ad_timeout = 45.0
        self.assertEqual(app._ad_timeout_for(INMOBI), 45.0)

    def test_inmobi_ad_gives_up_at_its_own_cap(self):
        app = make_bitwalk()
        app.adb = FakeAdb()
        app.ad_timeout = 5.0
        app.inmobi_ad_timeout = 0.05
        app.end_card_timeout = 0.05
        app.max_back_presses = 0
        ad = snap([("廣 告", 30, 2600, 90, 2640)], activity=INMOBI)
        app.capture = lambda label: ad
        started = time.monotonic()
        with patch("reward_collector.apps.base.time.sleep", lambda *_: None):
            outcome = app.handle_ad(assume_ad=True)
        self.assertEqual(outcome, "ad_timeout")
        self.assertLess(time.monotonic() - started, 3.0)


if __name__ == "__main__":
    unittest.main()
