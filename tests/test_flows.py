import unittest
from pathlib import Path

from reward_collector.adb import Foreground
from reward_collector.apps.base import BaseApp
from reward_collector.ocr import OcrLine, OcrResult
from reward_collector.screen import Snapshot, Target
from reward_collector.ui import Bounds


def make_app() -> BaseApp:
    app = BaseApp.__new__(BaseApp)
    app.package = "com.example.app"
    app.chrome_terms = ("Home", "Mine")
    app.ad_markers = ("廣告", "Sponsored")
    app.ad_hard_markers = ("Sponsored", "Skip Ad", "廣告剩餘")
    app.close_terms = ("關閉", "Skip")
    app.use_nodes = False
    app.width = 1220
    app.height = 2712
    return app


def make_snapshot(lines, package="com.example.app", activity="MainActivity", x_offset=0) -> Snapshot:
    ocr = OcrResult(
        width=1220,
        height=2712,
        lines=[
            OcrLine(text=text, bounds=Bounds(x_offset, index * 50, x_offset + 300, index * 50 + 40))
            for index, text in enumerate(lines)
        ],
    )
    return Snapshot(
        image=Path("screen.png"),
        foreground=Foreground(package, activity),
        ocr=ocr,
        tree=None,
    )


class AdDetectionTest(unittest.TestCase):
    def test_embedded_banner_with_app_chrome_is_not_a_reward_ad(self):
        app = make_app()
        snapshot = make_snapshot(["Home", "Mine", "AD", "Coupang"])
        self.assertFalse(app._looks_like_ad(snapshot))

    def test_full_screen_ad_without_chrome_is_detected(self):
        app = make_app()
        snapshot = make_snapshot(["AD", "5", "Skip"], x_offset=1000)
        self.assertTrue(app._looks_like_ad(snapshot))

    def test_ad_activity_is_detected(self):
        app = make_app()
        snapshot = make_snapshot(["Home", "Mine"], activity="com.google.android.gms.ads.AdActivity")
        self.assertTrue(app._looks_like_ad(snapshot))

    def test_external_package_is_treated_as_ad_redirect(self):
        app = make_app()
        snapshot = make_snapshot(["Install"], package="com.android.vending")
        self.assertTrue(app._looks_like_ad(snapshot))


class AttemptKeyTest(unittest.TestCase):
    def test_same_label_at_different_centers_is_a_different_attempt(self):
        first = Target("領取", Bounds(10, 10, 100, 50), 100, "ocr")
        second = Target("領取", Bounds(10, 200, 100, 240), 100, "ocr")
        self.assertNotEqual(BaseApp._attempt_key(first), BaseApp._attempt_key(second))


if __name__ == "__main__":
    unittest.main()
