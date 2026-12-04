"""An ad that does not change for NO_PROGRESS_SECONDS is left early (phone AdStuck)."""
from __future__ import annotations

import tempfile
import time
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch

from PIL import Image

from reward_collector.ad_rules import image_moved, is_stuck, screen_signature
from tests.test_p0_fixes import FakeAdb, make_bitwalk, snap


class StuckRuleTest(unittest.TestCase):
    def test_is_stuck(self):
        self.assertTrue(is_stuck(True, 70.0, 20.0, 60.0))
        self.assertFalse(is_stuck(False, 70.0, 20.0, 60.0))
        self.assertFalse(is_stuck(True, 10.0, 20.0, 60.0))
        self.assertFalse(is_stuck(True, 70.0, 20.0, 59.0))

    def test_signature_and_motion(self):
        with tempfile.TemporaryDirectory() as tmp:
            black = Path(tmp) / "black.png"
            white = Path(tmp) / "white.png"
            dot = Path(tmp) / "dot.png"
            Image.new("RGB", (240, 480), (0, 0, 0)).save(black)
            Image.new("RGB", (240, 480), (255, 255, 255)).save(white)
            image = Image.new("RGB", (240, 480), (0, 0, 0))
            image.putpixel((10, 20), (255, 255, 255))
            image.save(dot)
            a, b, c = screen_signature(black), screen_signature(white), screen_signature(dot)
            self.assertEqual(len(a), 144)
            self.assertTrue(image_moved(a, b))
            self.assertFalse(image_moved(a, c))
            self.assertFalse(image_moved(None, b))
            self.assertIsNone(screen_signature(Path(tmp) / "missing.png"))


class StuckFlowTest(unittest.TestCase):
    def test_frozen_ad_is_left_early(self):
        app = make_bitwalk()
        events: list[str] = []
        app.logger = SimpleNamespace(event=lambda name, **k: events.append(name), console=lambda *a, **k: None)
        app.adb = FakeAdb()
        app.ad_timeout = 30.0
        app.end_card_timeout = 30.0
        app.max_back_presses = 0
        app.ad_min_watch = 0.0
        ad = snap([("開始演奏", 400, 1200, 820, 1260)], activity="com.mbridge.msdk.MBRewardVideoActivity")
        app.capture = lambda label: ad
        started = time.monotonic()
        with patch("reward_collector.apps.base.time.sleep", lambda *_: None), patch(
            "reward_collector.apps.base.NO_PROGRESS_SECONDS", 0.05
        ), patch("reward_collector.ad_rules.NO_PROGRESS_SECONDS", 0.05):
            outcome = app.handle_ad(assume_ad=True)
        self.assertEqual(outcome, "ad_timeout")
        self.assertIn("ad_stuck", events)
        self.assertLess(time.monotonic() - started, 5.0)


if __name__ == "__main__":
    unittest.main()
