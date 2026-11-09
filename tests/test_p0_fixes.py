"""Regression tests for the P0 fixes in docs/REVIEW_2026-11-09.md.

Fixtures are real screenshots from runtime/ (1220x2712 phone):
- ad_next_circle_2of2.png: "第 2 則廣告，共 2 則" with a round >> at (1141, 241);
  the old flow timed out on it (run_20261108_115750).
- ad_close_circle.png: round X at (1129, 234) (run_20261107_232019, also timed out).
- app_bitwalk_walk.png: normal BITWALK main screen, must give no corner buttons.
"""
from __future__ import annotations

import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch

from PIL import Image

from reward_collector.adb import Foreground, parse_component_packages
from reward_collector.apps.base import BaseApp
from reward_collector.apps.bitwalk import BitWalkApp
from reward_collector.control import Control
from reward_collector.ocr import OcrLine, OcrResult
from reward_collector.redirect import (
    classify_destination,
    register_device_system_packages,
    should_block_redirect,
)
from reward_collector.screen import Snapshot
from reward_collector.ui import Bounds
from reward_collector.vision import TEMPLATE_DIR, find_corner_buttons

FIXTURES = Path(__file__).parent / "fixtures"
NEXT_AD = FIXTURES / "ad_next_circle_2of2.png"
CLOSE_AD = FIXTURES / "ad_close_circle.png"
APP_SCREEN = FIXTURES / "app_bitwalk_walk.png"
W, H = 1220, 2712
SOURCE = "jp.paddleinc.walk"


def near(center, expected, tolerance=25):
    return abs(center[0] - expected[0]) <= tolerance and abs(center[1] - expected[1]) <= tolerance


def ocr(lines, width=W, height=H):
    """lines: (text, x1, y1, x2, y2)."""
    return OcrResult(
        width=width,
        height=height,
        lines=[OcrLine(text=text, bounds=Bounds(x1, y1, x2, y2)) for text, x1, y1, x2, y2 in lines],
    )


def snap(lines, package=SOURCE, activity="MainActivity", image=Path("missing.png"), width=W, height=H):
    return Snapshot(image, Foreground(package, activity), ocr(lines, width, height))


BITWALK_TABS = [
    ("步 行", 100, 2520, 220, 2560),
    ("賺 取", 400, 2520, 520, 2560),
    ("步 驟 歷 史 記 錄", 650, 2520, 900, 2560),
    ("內 容", 1000, 2520, 1100, 2560),
]


def make_bitwalk():
    app = BitWalkApp.__new__(BitWalkApp)
    app.width, app.height = W, H
    app.logger = SimpleNamespace(event=lambda *a, **k: None, console=lambda *a, **k: None)
    app.control = Control(enabled=False)
    return app


# --- #1 round >> / X corner buttons -------------------------------------------------


class CornerButtonTest(unittest.TestCase):
    def test_round_next_arrow_from_timed_out_ad(self):
        buttons = find_corner_buttons(NEXT_AD)
        self.assertTrue(buttons)
        self.assertEqual(buttons[0].kind, "next")
        self.assertTrue(near(buttons[0].center, (1141, 241)), buttons[0].center)
        self.assertGreaterEqual(buttons[0].score, 0.9)

    def test_round_close_x(self):
        buttons = find_corner_buttons(CLOSE_AD)
        self.assertTrue(buttons)
        self.assertEqual(buttons[0].kind, "close")
        self.assertTrue(near(buttons[0].center, (1129, 234)), buttons[0].center)

    def test_normal_app_screen_has_no_corner_buttons(self):
        self.assertEqual(find_corner_buttons(APP_SCREEN), [])

    def test_landscape_close_button_is_found(self):
        template = Image.open(TEMPLATE_DIR / "close_circle.png")
        canvas = Image.new("L", (H, W), 20)  # 2712x1220 landscape
        canvas.paste(template, (2580, 90))
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "landscape.png"
            canvas.save(path)
            buttons = find_corner_buttons(path)
        self.assertTrue(buttons)
        self.assertEqual(buttons[0].kind, "close")
        self.assertTrue(near(buttons[0].center, (2608, 118)), buttons[0].center)

    def test_ad_sequence_parsing(self):
        self.assertEqual(BaseApp._ad_sequence(snap([("第 2 則 廣 告 , 共 2 則", 800, 300, 1170, 340)])), (2, 2))
        self.assertEqual(BaseApp._ad_sequence(snap([("則 廣 告 , 共 2 則", 890, 300, 1170, 340)])), (None, 2))
        self.assertEqual(BaseApp._ad_sequence(snap([("首 頁", 100, 2500, 200, 2540)])), (None, None))


class FakeAdb:
    def __init__(self, package=SOURCE):
        self.taps: list[tuple[int, int]] = []
        self.keys: list[str] = []
        self.launches = 0
        self.package = package

    def tap(self, x, y):
        self.taps.append((x, y))

    def keyevent(self, key):
        self.keys.append(key)

    def launch(self, package):
        self.launches += 1

    def wait_for_package(self, package, timeout=0):
        return Foreground(package, "MainActivity")

    def foreground(self):
        return Foreground(self.package, "MainActivity")


class HandleAdFlowTest(unittest.TestCase):
    def _run(self, frames, **attrs):
        app = make_bitwalk()
        app.adb = FakeAdb()
        for key, value in attrs.items():
            setattr(app, key, value)
        queue = list(frames)
        captured: list[str] = []

        def capture(label):
            captured.append(label)
            return queue.pop(0) if len(queue) > 1 else queue[0]

        app.capture = capture
        with patch("reward_collector.apps.base.time.sleep", lambda *_: None):
            outcome = app.handle_ad()
        return app, outcome, captured

    def test_final_ad_round_next_arrow_is_tapped(self):
        ad = snap(
            [("第 2 則 廣 告 , 共 2 則", 800, 300, 1170, 340), ("廣 告", 30, 2600, 90, 2640)],
            activity="com.bytedance.sdk.openadsdk.activity.TTRewardWebActivity",
            image=NEXT_AD,
        )
        home = snap(BITWALK_TABS)
        app, outcome, _ = self._run([ad, home], ad_min_watch=0.0)
        self.assertEqual(outcome, "ad_closed")
        self.assertEqual(len(app.adb.taps), 1)
        self.assertTrue(near(app.adb.taps[0], (1141, 241)), app.adb.taps)

    def test_round_close_x_is_tapped(self):
        ad = snap([], activity="com.bytedance.sdk.openadsdk.activity.TTRewardWebActivity", image=CLOSE_AD)
        home = snap(BITWALK_TABS)
        app, outcome, _ = self._run([ad, home], ad_min_watch=0.0)
        self.assertEqual(outcome, "ad_closed")
        self.assertTrue(near(app.adb.taps[0], (1129, 234)), app.adb.taps)

    def test_non_final_round_arrow_waits_for_grace(self):
        ad = snap(
            [("第 1 則 廣 告 , 共 2 則", 800, 300, 1170, 340)],
            activity="com.bytedance.sdk.openadsdk.activity.TTRewardWebActivity",
            image=NEXT_AD,
        )
        # A tiny timeout gives one look; elapsed < ad_min_watch + grace, so no tap.
        app, outcome, captured = self._run([ad], ad_min_watch=0.0, ad_timeout=0.05, end_card_timeout=0.05)
        self.assertEqual(app.adb.taps, [])
        self.assertEqual(outcome, "ad_timeout")


# --- #2 redirect classification -----------------------------------------------------


class RedirectClassificationTest(unittest.TestCase):
    def tearDown(self):
        register_device_system_packages(())

    def test_substring_hints_no_longer_hide_external_apps(self):
        for package in ("com.playrix.homescapes", "com.netflix.anime", "com.example.timer", "jp.example.homepage"):
            self.assertEqual(classify_destination(package, SOURCE), "EXTERNAL_APP", package)
            self.assertTrue(should_block_redirect(package, SOURCE), package)

    def test_installer_and_settings_are_blocked(self):
        for package in ("com.google.android.packageinstaller", "com.android.packageinstaller"):
            self.assertEqual(classify_destination(package, SOURCE), "INSTALLER")
            self.assertTrue(should_block_redirect(package, SOURCE))
        self.assertEqual(classify_destination("com.android.settings", SOURCE), "SETTINGS")
        self.assertTrue(should_block_redirect("com.android.settings", SOURCE))

    def test_known_and_device_launchers_are_system(self):
        self.assertEqual(classify_destination("com.sec.android.app.launcher", SOURCE), "SYSTEM")
        self.assertEqual(classify_destination("com.vendor.customhome", SOURCE), "EXTERNAL_APP")
        register_device_system_packages({"com.vendor.customhome"})
        self.assertEqual(classify_destination("com.vendor.customhome", SOURCE), "SYSTEM")
        self.assertFalse(should_block_redirect("com.vendor.customhome", SOURCE))

    def test_parse_component_packages(self):
        resolve = "priority=0 preferredOrder=0 match=0x108000 specificIndex=-1 isDefault=true\n" \
            "com.google.android.apps.nexuslauncher/.NexusLauncherActivity\n"
        ime = "com.google.android.inputmethod.latin/com.android.inputmethod.latin.LatinIME\n" \
            "com.google.android.apps.inputmethod.zhuyin/.ZhuyinInputMethodService\n"
        self.assertEqual(
            parse_component_packages(resolve + ime),
            {
                "com.google.android.apps.nexuslauncher",
                "com.google.android.inputmethod.latin",
                "com.google.android.apps.inputmethod.zhuyin",
            },
        )
        self.assertEqual(parse_component_packages("null\nNo activity found\n"), set())


# --- #3 app chrome must be the bottom tab bar ---------------------------------------


class AppChromeTest(unittest.TestCase):
    def test_bottom_tab_bar_is_chrome(self):
        self.assertTrue(make_bitwalk()._has_app_chrome(snap(BITWALK_TABS)))

    def test_ad_copy_with_tab_words_is_not_chrome(self):
        # "內容" and "步行" in the middle of an ad must not count as the app's tab bar.
        lines = [("精 彩 內 容 等 你 來 看", 100, 1200, 900, 1260), ("每 天 步 行 一 萬 步", 100, 1300, 900, 1360)]
        self.assertFalse(make_bitwalk()._has_app_chrome(snap(lines)))

    def test_single_bottom_term_is_not_enough(self):
        self.assertFalse(make_bitwalk()._has_app_chrome(snap([("內 容", 1000, 2520, 1100, 2560)])))

    def test_hard_marker_beats_chrome(self):
        snapshot = snap(BITWALK_TABS + [("Sponsored", 100, 300, 300, 340)])
        self.assertEqual(make_bitwalk()._ad_evidence(snapshot), (True, "hard_ad_marker"))

    def test_launcher_is_not_ad_evidence(self):
        snapshot = snap([], package="com.sec.android.app.launcher", activity="LauncherActivity")
        self.assertFalse(make_bitwalk()._ad_evidence(snapshot)[0])


# --- #4 landscape screenshots -------------------------------------------------------


class LandscapeTest(unittest.TestCase):
    def test_top_right_close_in_landscape_is_valid(self):
        app = make_bitwalk()
        landscape = snap([("關 閉", 2560, 60, 2680, 110)], width=H, height=W)
        targets = app._find_close_targets(landscape)
        self.assertTrue(targets)
        self.assertTrue(near(targets[0].center, (2620, 85)))
        self.assertTrue(app._valid_tap_bounds(targets[0].bounds, size=app._dims(landscape)))
        # The old fixed portrait size would reject the same bounds.
        self.assertFalse(app._valid_tap_bounds(targets[0].bounds))


# --- Windows OCR spaces every CJK character ("關 閉") --------------------------------


class SpacedOcrTextTest(unittest.TestCase):
    def test_spaced_close_word_scores(self):
        from reward_collector.close_detection import score_close

        corner = Bounds(1080, 120, 1160, 200)
        for label in ("關 閉", "略 過", "跳 過", "關 閉 廣 告"):
            self.assertTrue(score_close(label, bounds=corner, screen_width=W, screen_height=H).matched, label)
        self.assertTrue(score_close("Skip Ad", bounds=corner, screen_width=W, screen_height=H).matched)

    def test_spaced_store_cta_is_rejected(self):
        from reward_collector.close_detection import is_store_cta
        from reward_collector.redirect import is_unsafe_reward_text

        self.assertTrue(is_store_cta("下 載 應 用 程 式"))
        self.assertTrue(is_unsafe_reward_text("下 載 應 用 程 式"))
        self.assertTrue(is_unsafe_reward_text("立 即 安 裝"))
        self.assertFalse(is_unsafe_reward_text("收 看 廣 告 影 片 , 獲 得 5 倍 的 BTC"))
        self.assertFalse(is_unsafe_reward_text("領 取"))


# --- run_20261109_100600: Vungle ad, misclick on content, no X for 2 minutes -------

VUNGLE_AD = FIXTURES / "ad_vungle_misclick.png"
VUNGLE_END_CARD = FIXTURES / "ad_vungle_endcard.png"
VUNGLE = "com.vungle.ads.internal.ui.VungleActivity"


class VungleRunTest(unittest.TestCase):
    def test_content_x_shape_is_not_a_close_target(self):
        # The old margin-wide synthetic X tapped (150, 1707): a highlight box over text.
        app = make_bitwalk()
        targets = app._find_close_targets(snap([], activity=VUNGLE, image=VUNGLE_AD))
        self.assertFalse([t for t in targets if near(t.center, (150, 1707), 60)], targets)
        self.assertEqual(targets, [])

    def test_end_card_has_no_false_close_target(self):
        app = make_bitwalk()
        self.assertEqual(app._find_close_targets(snap([], activity=VUNGLE, image=VUNGLE_END_CARD)), [])

    def test_timeout_presses_back_and_keeps_watching_end_card(self):
        app = make_bitwalk()
        app.adb = FakeAdb()
        app.ad_min_watch = 0.0
        app.ad_timeout = 0.05
        app.end_card_timeout = 5.0
        ad = snap([], activity=VUNGLE, image=VUNGLE_AD)
        home = snap(BITWALK_TABS)

        def capture(label):
            # Ad until BACK is pressed; then the app's main screen comes back.
            return home if app.adb.keys else ad

        app.capture = capture
        with patch("reward_collector.apps.base.time.sleep", lambda *_: None):
            outcome = app.handle_ad()
        self.assertEqual(outcome, "ad_ended")
        self.assertEqual(app.adb.keys, ["BACK"])
        self.assertEqual(app.adb.taps, [])

    def test_gives_up_after_max_back_presses(self):
        app = make_bitwalk()
        app.adb = FakeAdb()
        app.ad_min_watch = 0.0
        app.ad_timeout = 0.05
        app.end_card_timeout = 0.05
        ad = snap([], activity=VUNGLE, image=VUNGLE_AD)
        app.capture = lambda label: ad
        with patch("reward_collector.apps.base.time.sleep", lambda *_: None):
            outcome = app.handle_ad()
        self.assertEqual(outcome, "ad_timeout")
        # max_back_presses while watching, then the final BACK before giving up.
        self.assertEqual(app.adb.keys, ["BACK"] * (app.max_back_presses + 1))
        self.assertEqual(app.adb.taps, [])


# --- #5 system surfaces do not spin until the timeout -------------------------------


class SystemSurfaceTest(unittest.TestCase):
    def test_launcher_returns_quickly_without_ad(self):
        app = make_bitwalk()
        app.adb = FakeAdb()
        launcher = snap([], package="com.sec.android.app.launcher", activity="LauncherActivity")
        calls: list[str] = []
        app.capture = lambda label: calls.append(label) or launcher
        with patch("reward_collector.apps.base.time.sleep", lambda *_: None):
            outcome = app.handle_ad()
        self.assertEqual(outcome, "no_ad")
        self.assertEqual(len(calls), app.system_surface_limit)
        self.assertEqual(app.adb.launches, 1)


if __name__ == "__main__":
    unittest.main()
