"""In-ad app-install card ("» Skip to Google Play" + "Install"): tap its "←"
(user request 2026-11-12; it kept BITWALK stuck 3+ min per ad in run_20261112_075404)."""
from __future__ import annotations

import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import MagicMock, patch

from reward_collector.adb import Foreground
from reward_collector.apps.bitwalk import BitWalkApp
from reward_collector.close_detection import is_store_cta
from reward_collector.control import Control
from reward_collector.ocr import parse_ocr_json
from reward_collector.redirect import is_unsafe_reward_text
from reward_collector.screen import Snapshot

FIXTURES = Path(__file__).parent / "fixtures"
AD = "com.google.android.gms.ads.AdActivity"


def shot(name, activity=AD):
    ocr = parse_ocr_json((FIXTURES / f"{name}.ocr.json").read_text(encoding="utf-8"))
    return Snapshot(FIXTURES / f"{name}.png", Foreground(BitWalkApp.package, activity), ocr)


def make_app():
    app = BitWalkApp.__new__(BitWalkApp)
    app.width, app.height = 1220, 2712
    app.logger = SimpleNamespace(event=MagicMock(), console=lambda *a, **k: None)
    app.control = Control(enabled=False)
    app.adb = MagicMock()
    return app


class InstallCardTest(unittest.TestCase):
    def test_back_arrow_found_on_portrait_card(self):
        back = make_app()._install_card_back(shot("ad_install_card"))
        self.assertIsNotNone(back)
        self.assertLess(abs(back.center[0] - 108), 15)
        self.assertLess(abs(back.center[1] - 626), 15)

    def test_back_arrow_found_on_landscape_card(self):
        back = make_app()._install_card_back(shot("ad_install_card_landscape"))
        self.assertIsNotNone(back)
        self.assertLess(abs(back.center[0] - 507), 20)
        self.assertLess(abs(back.center[1] - 328), 20)

    def test_no_card_yet_means_no_tap(self):
        self.assertIsNone(make_app()._install_card_back(shot("ad_install_card_loading")))

    def test_skip_to_google_play_is_never_a_target(self):
        self.assertTrue(is_store_cta("》 Skip to Goog Play"))
        self.assertTrue(is_unsafe_reward_text("》 Skip to Goog Play"))
        app = make_app()
        texts = [t.text for t in app._find_close_targets(shot("ad_install_card"))]
        self.assertFalse([t for t in texts if "Skip" in t or "nstall" in t], texts)

    def test_handle_ad_taps_the_back_arrow(self):
        app = make_app()
        app.ad_timeout = 0.2
        app.end_card_timeout = 0.05
        frames = [shot("ad_install_card")]
        app.capture = lambda label: frames[0]
        with patch("reward_collector.apps.base.time.sleep", lambda *_: None):
            app.handle_ad()
        taps = [c.args for c in app.adb.tap.call_args_list]
        self.assertTrue(taps)
        self.assertTrue(all(abs(x - 108) < 15 and abs(y - 626) < 15 for x, y in taps[:1]), taps)
        self.assertLessEqual(sum(1 for x, y in taps if abs(x - 108) < 15), app.max_install_card_backs)
        self.assertNotIn((612, 1406), taps)  # Install


if __name__ == "__main__":
    unittest.main()
