"""Tab redirects judged at once, safe tab fallback, foreground check (S21)."""
from __future__ import annotations

import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest import mock

from reward_collector.adb import Foreground
from reward_collector.apps.base import BaseApp, CollectResult
from reward_collector.ocr import OcrLine, OcrResult
from reward_collector.screen import Snapshot
from reward_collector.ui import Bounds

TARGET = "jp.naver.line.walk"


class FakeAdb:
    def __init__(self, packages):
        self.packages = list(packages)
        self.taps = []
        self.keys = []
        self.launches = []
        self.last_action_at = 0.0

    def foreground(self):
        package = self.packages.pop(0) if len(self.packages) > 1 else self.packages[0]
        return Foreground(package, "Main")

    def tap(self, x, y):
        self.taps.append((x, y))
        return True

    def keyevent(self, key):
        self.keys.append(key)
        return True

    def launch(self, package):
        self.launches.append(package)

    def wait_for_package(self, package, timeout=0):
        return Foreground(package, "Main")

    def authorize_back(self, package):
        pass

    def since_last_action(self):
        return 1.0

    def since_home(self):
        return -1.0


def snapshot(lines, package=TARGET):
    ocr = OcrResult(
        width=1220,
        height=2712,
        lines=[OcrLine(text=text, bounds=Bounds(*box)) for text, box in lines],
    )
    return Snapshot(image=Path("screen.png"), foreground=Foreground(package, "Main"), ocr=ocr, tree=None)


def make_app(packages, shots=None, touch=None):
    app = BaseApp.__new__(BaseApp)
    app.key = "test"
    app.name = "測試"
    app.package = TARGET
    app.chrome_terms = ()
    app.tab_points = {"步數": (458, 347)}
    app.use_nodes = False
    app.width, app.height = 1220, 2712
    app._last_ad_frame_at = 0.0
    events = []
    app.events = events
    app.logger = SimpleNamespace(event=lambda name, **kw: events.append((name, kw)), console=lambda text: None)
    app.control = SimpleNamespace(set_status=lambda text: None, checkpoint=lambda: None)
    app.adb = FakeAdb(packages)
    app.touch = touch
    queue = list(shots or [])
    app.capture = lambda label: queue.pop(0) if len(queue) > 1 else queue[0]
    app.recovered = []
    app.recover_to_app = lambda: app.recovered.append(True)
    app.yielded = []
    app._yield_to_user = lambda package: app.yielded.append(package)
    return app


def names(app):
    return [name for name, _ in app.events]


TAB_SHOT = snapshot([("步數", (400, 2600, 520, 2660))])
NO_TAB_SHOT = snapshot([("今天", (100, 100, 300, 150))])


@mock.patch("reward_collector.apps.base.time.sleep", lambda s: None)
class TabRedirectTest(unittest.TestCase):
    def test_stays_on_target(self):
        app = make_app([TARGET], [TAB_SHOT])
        self.assertTrue(app.open_tab("步數"))
        self.assertEqual(app.adb.keys, [])

    def test_redirect_pressed_back(self):
        app = make_app([TARGET, "com.facebook.katana", TARGET], [TAB_SHOT])
        self.assertFalse(app.open_tab("步數"))
        self.assertEqual(app.adb.keys, ["BACK"])
        self.assertIn("tab_left_app", names(app))
        self.assertIn("tab_redirect_closed", names(app))

    def test_fallback_redirect_disables_fallback(self):
        app = make_app([TARGET, "com.facebook.katana", TARGET], [NO_TAB_SHOT])
        app._fallback_disabled = set()
        self.assertFalse(app.open_tab("步數"))
        self.assertIn("步數", app._fallback_disabled)
        taps = len(app.adb.taps)
        self.assertFalse(app.open_tab("步數"))
        self.assertEqual(len(app.adb.taps), taps)
        self.assertIn("tab_fallback_disabled_skip", names(app))

    def test_users_app_yields(self):
        touch = SimpleNamespace(available=True, last_touch_at=99.0, touched_since=lambda t: True)
        app = make_app([TARGET, "com.whatsapp"], [TAB_SHOT], touch=touch)
        self.assertFalse(app.open_tab("步數"))
        self.assertEqual(app.yielded, ["com.whatsapp"])
        self.assertEqual(app.adb.keys, [])

    def test_fallback_on_ad_not_tapped(self):
        shot = snapshot([("Sponsored", (380, 320, 560, 370))])
        app = make_app([TARGET], [shot])
        self.assertFalse(app.open_tab("步數"))
        self.assertEqual(app.adb.taps, [])
        self.assertIn("tab_fallback_on_ad", names(app))

    def test_refused_tap_logged(self):
        app = make_app([TARGET], [TAB_SHOT])
        app.adb.tap = lambda x, y: False
        self.assertFalse(app.open_tab("步數"))
        self.assertIn("tap_failed", names(app))


class FallbackPointIsAdTest(unittest.TestCase):
    def setUp(self):
        self.app = make_app([TARGET], [TAB_SHOT])

    def test_sponsored(self):
        self.assertTrue(self.app._fallback_point_is_ad(snapshot([("Sponsored", (400, 330, 520, 360))]), (458, 347)))

    def test_tab_word(self):
        self.assertFalse(self.app._fallback_point_is_ad(snapshot([("步數", (400, 330, 520, 360))]), (458, 347)))

    def test_add_is_not_ad(self):
        self.assertFalse(self.app._fallback_point_is_ad(snapshot([("ADD", (400, 330, 520, 360))]), (458, 347)))

    def test_ad_word(self):
        self.assertTrue(self.app._fallback_point_is_ad(snapshot([("AD", (400, 330, 520, 360))]), (458, 347)))

    def test_far_line_ignored(self):
        self.assertFalse(self.app._fallback_point_is_ad(snapshot([("Sponsored", (900, 1300, 1100, 1360))]), (458, 347)))


@mock.patch("reward_collector.apps.base.time.sleep", lambda s: None)
class CollectForegroundTest(unittest.TestCase):
    def test_other_app_recovers_without_reward_tap(self):
        other = snapshot([("獲得金幣", (400, 1000, 700, 1080))], package="com.facebook.katana")
        app = make_app([TARGET], [other])
        app.reward_terms = ("獲得金幣",)
        app.collection_tabs = ()
        app.launch = lambda: True
        app.ensure_ready = lambda: None
        app.dismiss_popups = lambda: None
        result = CollectResult(app="test", package=TARGET)
        app._collect_tabs(result, dry_run=False, max_rewards=3)
        self.assertEqual(app.recovered, [True])
        self.assertEqual(app.adb.taps, [])
        self.assertIn("wrong_package", names(app))
        self.assertIn("wrong_package_persisted", names(app))

    def test_shade_waits_without_tapping(self):
        shade = snapshot([], package="com.android.systemui")
        target = snapshot([], package=TARGET)
        app = make_app([TARGET], [shade, target])
        result = app._ensure_target_front(shade, "x")
        self.assertIs(result, target)
        self.assertIn("shade_open_wait", names(app))
        self.assertEqual(app.adb.taps, [])


if __name__ == "__main__":
    unittest.main()
