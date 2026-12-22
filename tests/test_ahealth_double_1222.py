"""AHEALTH 「2倍點數」 on the received sheet (run_20261222_122828, real screens).

User 12-22: take the doubling ad. Also the 「完成」 fallback used to land on the
top edge of the 2倍 button (0.066 h under 「4p 已領取!」)."""
from __future__ import annotations

import unittest
from types import SimpleNamespace

from reward_collector.adb import Foreground
from reward_collector.apps.ahealth import AHealthApp
from reward_collector.screen import Snapshot
from tests.test_p1_fixes import fixture_snapshot, make_app

WALK = "app_ahealth_walk_double_1222"
SLEEP = "app_ahealth_sleep_double_1222"
PLAIN = "app_ahealth_sleep_done_1222"  # received sheet without a 2倍 button
PAGE = "app_ahealth_walk_pills_1222"  # no sheet


def sheet_app(screens, ad_shows=True):
    app = make_app(AHealthApp)
    taps = []
    app.adb = SimpleNamespace(tap=lambda x, y: taps.append((x, y)) or True)
    shots = [fixture_snapshot(n, AHealthApp) for n in screens]
    app.capture = lambda label: shots.pop(0)
    ad_screen = Snapshot(shots[0].image, Foreground("com.facebook.katana", "Ad"), shots[0].ocr)
    after = ad_screen if ad_shows else fixture_snapshot(screens[0], AHealthApp)
    app._wait_for_late_ad = lambda label, expect: (after, ad_shows)
    app.handle_ad = lambda assume_ad=False: "ad_closed"
    app._after_ad_cleanup = lambda: None
    app._doubled = False
    import reward_collector.apps.base as base
    base.time.sleep = lambda s: None
    return app, taps


class DoubleLineTest(unittest.TestCase):
    def test_walk_sheet(self):
        line = make_app(AHealthApp)._double_line(fixture_snapshot(WALK, AHealthApp))
        self.assertTrue(2230 < line.center[1] < 2310, line.center)

    def test_sleep_sheet_button_not_the_hint(self):
        line = make_app(AHealthApp)._double_line(fixture_snapshot(SLEEP, AHealthApp))
        self.assertIn("獲得2倍點數", line.text.replace(" ", ""))

    def test_no_sheet_no_double(self):
        self.assertIsNone(make_app(AHealthApp)._double_line(fixture_snapshot(PAGE, AHealthApp)))
        self.assertIsNone(make_app(AHealthApp)._double_line(fixture_snapshot(PLAIN, AHealthApp)))

    def test_done_fallback_below_double_button(self):
        line = make_app(AHealthApp)._done_fallback(fixture_snapshot(WALK, AHealthApp))
        self.assertTrue(2410 < line.center[1] < 2480, line.center)  # 「完成」 is at about y 2445


class DoubleFlowTest(unittest.TestCase):
    def setUp(self):
        import reward_collector.apps.base as base
        self.addCleanup(setattr, base.time, "sleep", base.time.sleep)

    def test_double_ad_then_done(self):
        app, taps = sheet_app([WALK, PLAIN])
        self.assertTrue(app._close_done_sheet())
        self.assertTrue(app._doubled)
        self.assertTrue(2230 < taps[0][1] < 2310, taps)  # 2倍點數 first
        self.assertEqual(len(taps), 2)  # then 完成 of the doubled sheet

    def test_no_ad_closes_with_done(self):
        app, taps = sheet_app([WALK, WALK], ad_shows=False)
        app._has_app_chrome = lambda snapshot: True
        app._close_done_sheet()
        self.assertFalse(app._doubled)
        self.assertTrue(2410 < taps[-1][1] < 2480, taps)

    def test_sheet_without_double_just_done(self):
        app, taps = sheet_app([PLAIN])
        app._close_done_sheet()
        self.assertFalse(app._doubled)
        self.assertEqual(len(taps), 1)


if __name__ == "__main__":
    unittest.main()
