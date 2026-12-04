"""Mintegral no-fill placeholder: leave early; three in a row stop the app."""
from __future__ import annotations

import unittest
from types import SimpleNamespace
from unittest.mock import patch

from reward_collector.ad_rules import has_mintegral_reward_countdown, is_mintegral_placeholder
from reward_collector.apps.base import CollectResult
from reward_collector.screen import Target
from reward_collector.ui import Bounds
from tests.test_p0_fixes import BITWALK_TABS, FakeAdb, make_bitwalk, snap

MBRIDGE = "com.mbridge.msdk.reward.player.MBRewardVideoActivity"
PLACEHOLDER = [("In-Stream Video", 400, 1200, 820, 1260), ("Click now for details", 350, 2300, 870, 2360)]


class NoFillRuleTest(unittest.TestCase):
    def test_placeholder(self):
        self.assertTrue(is_mintegral_placeholder(snap(PLACEHOLDER, activity=MBRIDGE), False, False))

    def test_other_sdk_is_not_placeholder(self):
        self.assertFalse(is_mintegral_placeholder(snap(PLACEHOLDER, activity="com.inmobi.ads.X"), False, False))

    def test_reward_countdown_means_real_video(self):
        lines = PLACEHOLDER + [("12s left to be rewarded", 700, 200, 1150, 250)]
        shot = snap(lines, activity=MBRIDGE)
        self.assertTrue(has_mintegral_reward_countdown(shot))
        self.assertFalse(is_mintegral_placeholder(shot, False, False))
        self.assertFalse(is_mintegral_placeholder(snap(PLACEHOLDER, activity=MBRIDGE), True, False))
        self.assertFalse(is_mintegral_placeholder(snap(PLACEHOLDER, activity=MBRIDGE), False, True))


def recording_app():
    app = make_bitwalk()
    events: list[str] = []
    app.logger = SimpleNamespace(event=lambda name, **k: events.append(name), console=lambda *a, **k: None)
    app.adb = FakeAdb()
    return app, events


class NoFillFlowTest(unittest.TestCase):
    def test_handle_ad_returns_no_fill(self):
        app, events = recording_app()
        app.ad_timeout = 30.0
        ad = snap(PLACEHOLDER, activity=MBRIDGE)
        app.capture = lambda label: ad
        with patch("reward_collector.apps.base.time.sleep", lambda *_: None), patch(
            "reward_collector.apps.base.MINTEGRAL_PLACEHOLDER_WAIT", 0.0
        ):
            outcome = app.handle_ad(assume_ad=True)
        self.assertEqual(outcome, "ad_no_fill")
        self.assertIn("ad_no_fill", events)
        self.assertIn("BACK", app.adb.keys)

    def test_three_in_a_row_stop_the_app(self):
        app, events = recording_app()
        app.collection_tabs = ("",)
        app.max_repeat_per_target = 10
        app.launch = lambda: True
        app.ensure_ready = lambda: None
        app.dismiss_popups = lambda: None
        app.capture = lambda label: snap(BITWALK_TABS)
        button = Target(text="觀看廣告", bounds=Bounds(400, 1200, 800, 1300), score=10, source="ocr")
        app._pick_reward = lambda snapshot, attempts: button
        calls: list[str] = []
        app.after_reward = lambda before, label, expect_ad=False: calls.append(label) or "ad_no_fill"
        result = CollectResult(app="bitwalk", package=app.package)
        with patch("reward_collector.apps.base.time.sleep", lambda *_: None):
            app._collect_tabs(result, dry_run=False, max_rewards=10)
        self.assertEqual(len(calls), 3)
        self.assertIn("ad_no_fill_stop", events)
        self.assertEqual(result.skipped_reason, "ads not loading (no fill)")


if __name__ == "__main__":
    unittest.main()
