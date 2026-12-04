"""Meta's ad drawn inside the Facebook app is this run's ad, not a redirect."""
from __future__ import annotations

import unittest
from types import SimpleNamespace
from unittest.mock import patch

from reward_collector.ad_rules import is_remote_ad_surface
from tests.test_p0_fixes import FakeAdb, make_bitwalk, snap

FB = "com.facebook.katana"
FB_AD = "com.facebook.ads.internal.ipc.AudienceNetworkRemoteActivity"


class RemoteAdHostTest(unittest.TestCase):
    def test_rule(self):
        self.assertTrue(is_remote_ad_surface(FB, FB_AD))
        self.assertTrue(is_remote_ad_surface("com.facebook.lite", FB_AD))
        self.assertFalse(is_remote_ad_surface(FB, "com.facebook.katana.LoginActivity"))
        self.assertFalse(is_remote_ad_surface("com.android.vending", FB_AD))
        self.assertFalse(is_remote_ad_surface(None, None))

    def test_handle_ad_does_not_press_back_on_it(self):
        app = make_bitwalk()
        events: list[str] = []
        app.logger = SimpleNamespace(event=lambda name, **k: events.append(name), console=lambda *a, **k: None)
        app.adb = FakeAdb()
        app.ad_timeout = 0.05
        app.end_card_timeout = 0.05
        app.max_back_presses = 0
        ad = snap([("Ads served by Meta", 300, 2500, 900, 2550)], package=FB, activity=FB_AD)
        app.capture = lambda label: ad
        with patch("reward_collector.apps.base.time.sleep", lambda *_: None):
            outcome = app.handle_ad()
        self.assertIn("ad_remote_host", events)
        self.assertNotIn("ad_redirect_blocked", events)
        self.assertEqual(outcome, "ad_timeout")
        # Only the final timeout Back, none for a "redirect".
        self.assertEqual(app.adb.keys, ["BACK"])


if __name__ == "__main__":
    unittest.main()
