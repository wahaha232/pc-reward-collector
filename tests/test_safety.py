import platform
import subprocess
import tempfile
import unittest
from pathlib import Path
from types import MethodType, SimpleNamespace
from unittest.mock import patch

from PIL import Image

from reward_collector.adb import Adb, AdbError, Foreground
from reward_collector.apps.base import BaseApp
from reward_collector.close_detection import is_edge_position, score_close
from reward_collector.ocr import OcrError, OcrLine, OcrResult, run_windows_ocr
from reward_collector.screen import Snapshot, Target
from reward_collector.ui import Bounds, UiTree

SCREEN = (1220, 2712)
CORNER = Bounds(1080, 120, 1160, 200)
CENTER = Bounds(500, 1200, 650, 1250)


def make_app():
    app = BaseApp.__new__(BaseApp)
    app.package = "com.example.app"
    app.chrome_terms = ("Home", "Mine")
    app.ad_markers = ("廣告", "Sponsored", "Learn more")
    app.ad_hard_markers = ("Sponsored", "Skip Ad", "廣告剩餘")
    app.close_terms = ("關閉", "Skip", "Close")
    app.popup_safe_terms = ("下次再說", "以後再說", "不再提醒")
    app.popup_context_terms = ("知道了", "稍後")
    app.popup_generic_terms = ("關閉", "Skip", "Close")
    app.use_nodes = False
    app.width, app.height = SCREEN
    app.ad_min_watch = 20.0
    app.logger = SimpleNamespace(event=lambda *a, **k: None)
    return app


def make_ocr(lines, x_offset=0, tree=None):
    ocr = OcrResult(
        width=SCREEN[0],
        height=SCREEN[1],
        lines=[
            OcrLine(
                text=text,
                bounds=Bounds(x_offset, index * 60, x_offset + 200, index * 60 + 40),
            )
            for index, text in enumerate(lines)
        ],
    )
    return Snapshot(Path("screen.png"), Foreground("com.example.app", "MainActivity"), ocr, tree)


class AdEvidenceSafetyTest(unittest.TestCase):
    def test_normal_app_close_word_is_not_an_ad(self):
        app = make_app()
        self.assertFalse(app._looks_like_ad(make_ocr(["Home", "Mine", "關閉"])))

    def test_skip_alone_is_not_an_ad(self):
        self.assertFalse(make_app()._looks_like_ad(make_ocr(["Skip"])))

    def test_close_alone_is_not_an_ad(self):
        self.assertFalse(make_app()._looks_like_ad(make_ocr(["Close"])))

    def test_short_unknown_screen_is_not_an_ad(self):
        self.assertFalse(make_app()._looks_like_ad(make_ocr(["A", "B", "C"])))

    def test_sponsored_marker_is_ad_evidence(self):
        self.assertTrue(make_app()._looks_like_ad(make_ocr(["Sponsored"])))

    def test_ad_word_with_countdown_and_geometry_is_ad_evidence(self):
        self.assertTrue(make_app()._looks_like_ad(make_ocr(["AD", "5"], x_offset=1000)))

    def test_ad_activity_is_still_detected(self):
        app = make_app()
        snapshot = make_ocr(["Home", "Mine"])
        snapshot.foreground = Foreground("com.example.app", "com.google.android.gms.ads.AdActivity")
        self.assertTrue(app._looks_like_ad(snapshot))


class PopupSafetyTest(unittest.TestCase):
    def _popup_app(self):
        app = make_app()
        app._has_dialog_context = MethodType(BaseApp._has_dialog_context, app)
        app._find_popup_target = MethodType(BaseApp._find_popup_target, app)
        return app

    def test_close_word_on_normal_screen_is_not_tapped(self):
        app = self._popup_app()
        self.assertIsNone(app._find_popup_target(make_ocr(["Home", "Mine", "關閉"])))

    def test_generic_close_on_non_dialog_is_not_tapped(self):
        app = self._popup_app()
        self.assertIsNone(app._find_popup_target(make_ocr(["Skip"])))

    def test_ambiguous_acknowledge_on_non_dialog_is_not_tapped(self):
        app = self._popup_app()
        self.assertIsNone(app._find_popup_target(make_ocr(["知道了"])))

    def test_safe_popup_phrase_is_tapped(self):
        app = self._popup_app()
        target = app._find_popup_target(make_ocr(["下次再說"]))
        self.assertIsNotNone(target)
        self.assertEqual(target.text, "下次再說")

    def test_dialog_generic_close_is_tapped(self):
        app = self._popup_app()
        tree = UiTree.parse(
            '<hierarchy><node text="關閉" class="android.app.Dialog" clickable="true" '
            'bounds="[500,1000][700,1100]" /></hierarchy>'
        )
        target = app._find_popup_target(make_ocr(["關閉"], tree=tree))
        self.assertIsNotNone(target)


class NextSafetyTest(unittest.TestCase):
    def test_next_requires_ad_context_and_min_watch(self):
        app = make_app()
        app._next_click_allowed = MethodType(BaseApp._next_click_allowed, app)
        self.assertFalse(app._next_click_allowed(False, 100))
        self.assertFalse(app._next_click_allowed(True, 19.9))
        self.assertTrue(app._next_click_allowed(True, 20))

    def test_find_next_targets_returns_a_list(self):
        app = make_app()
        app._find_next_targets = MethodType(BaseApp._find_next_targets, app)
        result = app._find_next_targets(make_ocr(["NEXT AD ->"]))
        self.assertIsInstance(result, list)
        self.assertTrue(result)


class CloseGeometrySafetyTest(unittest.TestCase):
    def test_close_word_in_center_is_rejected(self):
        self.assertFalse(score_close("Close", bounds=CENTER, screen_width=SCREEN[0], screen_height=SCREEN[1]).matched)

    def test_close_word_at_edge_is_allowed(self):
        self.assertTrue(score_close("Close", bounds=CORNER, screen_width=SCREEN[0], screen_height=SCREEN[1]).matched)

    def test_close_token_in_center_is_rejected(self):
        self.assertFalse(score_close("[close]", bounds=CENTER, screen_width=SCREEN[0], screen_height=SCREEN[1]).matched)

    def test_close_token_at_edge_is_allowed(self):
        self.assertTrue(score_close("[close]", bounds=CORNER, screen_width=SCREEN[0], screen_height=SCREEN[1]).matched)

    def test_edge_helper(self):
        self.assertTrue(is_edge_position(CORNER, SCREEN[0], SCREEN[1]))
        self.assertFalse(is_edge_position(CENTER, SCREEN[0], SCREEN[1]))


class ScaleSafetyTest(unittest.TestCase):
    def test_scale_point_uses_current_screen(self):
        app = BaseApp.__new__(BaseApp)
        app.width, app.height = 610, 1356
        self.assertEqual(app.scale_point((1220, 2712)), (610, 1356))
        self.assertTrue(app._point_in_screen((610, 1356)) is False)
        self.assertTrue(app._point_in_screen((609, 1355)))


class AdbSafetyTest(unittest.TestCase):
    def test_wlan_ip_falls_back_after_first_failure(self):
        adb = Adb.__new__(Adb)
        calls = iter(
            [
                AdbError("wlan0 unavailable"),
                "8.8.8.8 via 192.168.1.2 dev wlan0 src 192.168.1.2",
            ]
        )

        def shell(*args, **kwargs):
            value = next(calls)
            if isinstance(value, Exception):
                raise value
            return value

        adb.shell = shell
        self.assertEqual(adb.wlan_ip(), "192.168.1.2")

    def test_foreground_activity_fallback(self):
        adb = Adb.__new__(Adb)
        window = "mCurrentFocus=null"
        activity = (
            "topResumedActivity=ActivityRecord{123 u0 com.example.app/.MainActivity t1}"
        )
        responses = iter([window, activity])

        def shell(*args, **kwargs):
            return next(responses)

        adb.shell = shell
        self.assertEqual(adb.foreground(), Foreground("com.example.app", ".MainActivity"))


@unittest.skipUnless(platform.system() == "Windows", "Windows OCR bridge")
class OcrSafetyTest(unittest.TestCase):
    def setUp(self):
        self._daemon_patch = patch("reward_collector.ocr._USE_DAEMON", False)
        self._daemon_patch.start()
        self.addCleanup(self._daemon_patch.stop)

    def test_timeout_is_converted_to_ocr_error(self):
        with patch("reward_collector.ocr.subprocess.run", side_effect=subprocess.TimeoutExpired("ocr", 1)):
            with self.assertRaises(OcrError):
                run_windows_ocr(Path("does-not-matter.png"), timeout=1)

    def test_preprocess_temp_is_removed_after_exception(self):
        with tempfile.TemporaryDirectory() as tmp:
            image_path = Path(tmp) / "screen.png"
            Image.new("RGB", (20, 20), (0, 0, 0)).save(image_path)
            temp_path = image_path.with_name("screen.ocr2.bmp")
            with patch("reward_collector.ocr.subprocess.run", side_effect=subprocess.TimeoutExpired("ocr", 1)):
                with self.assertRaises(OcrError):
                    run_windows_ocr(image_path, timeout=1, scale=2.0)
            self.assertFalse(temp_path.exists())
            self.assertTrue(image_path.exists())


if __name__ == "__main__":
    unittest.main()
