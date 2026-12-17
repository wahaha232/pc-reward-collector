"""AHEALTH 「聽聽好話」 survey dialog (run_20261217_105911, 12-17).

The dialog covered the tab bar; the small 「AD 中化裕民健康生活+」 banner under
it plus the status-bar battery "98" (read as a countdown) made _ad_evidence
report ad_marker_with_geometry, so the run waited 3 minutes for an ad and
collected nothing. The dialog must be closed with its round ✕ and
「參與問卷調查」 must never be tapped. The screen is the real capture.
"""
from __future__ import annotations

import unittest
from pathlib import Path
from types import SimpleNamespace

from reward_collector.adb import Foreground
from reward_collector.apps.ahealth import AHealthApp
from reward_collector.ocr import OcrLine, OcrResult
from reward_collector.screen import Snapshot
from reward_collector.ui import Bounds
from tests.test_p1_fixes import fixture_snapshot, make_app

FIXTURE = "app_ahealth_survey_popup"


def snap(lines, package=AHealthApp.package, activity="com.tracerofficial.MainActivity"):
    ocr = OcrResult(
        width=1220,
        height=2712,
        lines=[OcrLine(text=t, bounds=Bounds(*b)) for t, b in lines],
    )
    return Snapshot(Path("missing.png"), Foreground(package, activity), ocr)


class SurveyDialogTest(unittest.TestCase):
    def setUp(self):
        self.app = make_app(AHealthApp)
        self.screen = fixture_snapshot(FIXTURE, AHealthApp)

    def test_real_screen_is_not_an_ad(self):
        self.assertEqual(self.app._ad_evidence(self.screen), (False, "insufficient_evidence"))

    def test_real_screen_closes_with_the_round_x(self):
        target = self.app._find_popup_target(self.screen)
        self.assertIsNotNone(target)
        self.assertEqual(target.source, "x_dialog_close")
        x, y = target.center
        # ✕ is drawn at about (183, 1062) on the 1220x2712 screen.
        self.assertTrue(140 <= x <= 230 and 1010 <= y <= 1110, target.center)

    def test_join_survey_is_never_a_reward(self):
        target = self.app._pick_reward(self.screen, {})
        self.assertTrue(target is None or "問" not in target.text, target and target.text)
        line = snap([("參 與 問 卷 調 查", (467, 1615, 752, 1661))])
        self.assertIsNone(self.app._pick_reward(line, {}))

    def test_dismiss_popups_taps_the_x(self):
        taps = []
        screens = [self.screen, snap([("首 頁", (198, 2394, 266, 2427))])]
        self.app.capture = lambda label: screens.pop(0) if screens else snap([])
        self.app.adb = SimpleNamespace(tap=lambda x, y: taps.append((x, y)) or True)
        import reward_collector.apps.base as base

        sleep = base.time.sleep
        base.time.sleep = lambda s: None
        try:
            self.app.dismiss_popups()
        finally:
            base.time.sleep = sleep
        self.assertEqual(len(taps), 1)
        self.assertLess(taps[0][1], 1200)


class OwnBannerTest(unittest.TestCase):
    def setUp(self):
        self.app = make_app(AHealthApp)

    def test_bottom_banner_ad_on_own_activity_is_ignored(self):
        screen = snap([
            ("98", (1063, 42, 1098, 66)),
            ("AD 中 化 裕 民 健 康 生 活 +", (393, 2507, 771, 2541)),
        ])
        self.assertFalse(self.app._ad_evidence(screen)[0])

    def test_same_banner_in_another_package_is_still_an_ad(self):
        screen = snap(
            [("98", (1063, 42, 1098, 66)), ("AD 中 化 裕 民", (393, 2507, 771, 2541))],
            package="com.example.adhost",
        )
        self.assertTrue(self.app._ad_evidence(screen)[0])

    def test_ad_label_higher_on_screen_still_counts(self):
        screen = snap([
            ("15", (1080, 150, 1120, 190)),
            ("AD", (60, 150, 110, 180)),
            ("立 即 下 載", (400, 2300, 800, 2360)),
        ])
        self.assertEqual(self.app._ad_evidence(screen), (True, "ad_marker_with_geometry"))


if __name__ == "__main__":
    unittest.main()
