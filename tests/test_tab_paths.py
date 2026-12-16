"""Tab paths, sub-pages and page scrolling (S22)."""
from __future__ import annotations

import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest import mock

from reward_collector.adb import Foreground
from reward_collector.apps.base import BaseApp, CollectResult, TabScroll
from reward_collector.ocr import OcrLine, OcrResult
from reward_collector.screen import Snapshot
from reward_collector.ui import Bounds

TARGET = "com.example.app"


class PathApp(BaseApp):
    key = "path"
    name = "路徑"
    package = TARGET
    chrome_terms = ("首頁", "個人")
    tab_paths = {"任務": ("個人", "任務")}
    alt_chrome_terms = ("每月任務",)
    reward_terms = ("領取",)


class FakeAdb:
    def __init__(self):
        self.taps = []
        self.swipes = []
        self.keys = []

    def foreground(self):
        return Foreground(TARGET, "Main")

    def tap(self, x, y):
        self.taps.append((x, y))
        return True

    def swipe(self, x1, y1, x2, y2, duration_ms=300):
        self.swipes.append((x1, y1, x2, y2, duration_ms))
        return True

    def keyevent(self, key):
        self.keys.append(key)
        return True


def snap(lines):
    ocr = OcrResult(width=1220, height=2712, lines=[OcrLine(text=t, bounds=Bounds(*b)) for t, b in lines])
    return Snapshot(image=Path("screen.png"), foreground=Foreground(TARGET, "Main"), ocr=ocr, tree=None)


BAR = [("首頁", (100, 2600, 200, 2650)), ("個人", (900, 2600, 1000, 2650))]
HOME = snap(BAR + [("任務", (500, 1200, 600, 1250))])
SUB = snap([("每月任務", (100, 300, 400, 350)), ("任務", (500, 1200, 600, 1250))])


def make_app(cls=PathApp, shots=()):
    app = cls.__new__(cls)
    app.width, app.height = 1220, 2712
    events = []
    app.events = events
    app.logger = SimpleNamespace(event=lambda name, **kw: events.append((name, kw)), console=lambda text: None)
    app.control = SimpleNamespace(set_status=lambda text: None, checkpoint=lambda: None)
    app.adb = FakeAdb()
    app._last_ad_frame_at = 0.0
    queue = list(shots)
    app.capture = lambda label: queue.pop(0) if len(queue) > 1 else queue[0]
    return app


@mock.patch("reward_collector.apps.base.time.sleep", lambda s: None)
class TabPathTest(unittest.TestCase):
    def test_path_taps_in_order(self):
        app = make_app(shots=[HOME, HOME, HOME])
        self.assertTrue(app.open_tab("任務"))
        self.assertEqual(app.adb.taps, [(950, 2625), (550, 1225)])

    def test_first_step_missing_fails(self):
        nothing = snap(BAR[:1])
        app = make_app(shots=[nothing])
        app.chrome_terms = ("首頁",)
        self.assertFalse(app.open_tab("任務"))
        self.assertEqual(app.adb.taps, [])

    def test_leaves_sub_page_first(self):
        app = make_app(shots=[SUB, HOME, HOME])
        app.open_tab("任務")
        self.assertEqual(app.adb.keys, ["BACK"])
        self.assertIn("leave_sub_page", [n for n, _ in app.events])


class SubPageTest(unittest.TestCase):
    def test_sub_page(self):
        app = make_app()
        self.assertTrue(app._on_sub_page(SUB))
        self.assertFalse(app._on_sub_page(snap(BAR + [("每月任務", (100, 300, 400, 350))])))
        app.alt_chrome_terms = ()
        self.assertFalse(app._on_sub_page(SUB))

    def test_alt_counts_as_chrome(self):
        app = make_app()
        self.assertTrue(app._has_app_chrome(SUB))
        self.assertFalse(app._has_app_chrome(SUB, include_alt=False))


class ScrollTest(unittest.TestCase):
    def test_horizontal(self):
        app = make_app()
        app._scroll_page(TabScroll(pages=3, horizontal=True, at_y=0.36), HOME)
        y = int(2712 * 0.36)
        self.assertEqual(app.adb.swipes, [(int(1220 * 0.85), y, int(1220 * 0.15), y, 400)])

    def test_vertical(self):
        app = make_app()
        app._scroll_page(TabScroll(pages=3), HOME)
        x = int(1220 * 0.7)
        self.assertEqual(app.adb.swipes, [(x, int(2712 * 0.72), x, int(2712 * 0.32), 400)])


class FlatApp(BaseApp):
    key = "flat"
    name = "平"
    package = TARGET
    chrome_terms = ()
    reward_terms = ("領取",)
    collection_tabs = ("任務",)


@mock.patch("reward_collector.apps.base.time.sleep", lambda s: None)
class CollectScrollTest(unittest.TestCase):
    def _app(self, shots, scrolls):
        app = make_app(FlatApp, shots)
        app.tab_scrolls = scrolls
        app.launch = lambda: True
        app.ensure_ready = lambda: None
        app.dismiss_popups = lambda: None
        app.open_tab = lambda tab: True
        app._recover_main_screen = lambda snapshot: False
        app.after_reward = lambda before, label, expect_ad=False: "confirmed"
        app.ad_trapped = False
        return app

    def test_scroll_then_tap(self):
        empty = snap([("說明", (100, 1000, 300, 1050))])
        reward = snap([("領取", (500, 1400, 640, 1460))])
        app = self._app([empty, reward, empty], {"任務": TabScroll(pages=1, horizontal=True, at_y=0.4)})
        result = CollectResult(app="flat", package=TARGET)
        app._collect_tabs(result, dry_run=False, max_rewards=1)
        self.assertEqual(len(app.adb.swipes), 1)
        self.assertIn("scroll_more", [n for n, _ in app.events])
        self.assertEqual(app.adb.taps, [(570, 1430)])

    def test_no_scroll_spec_ends_tab(self):
        empty = snap([("說明", (100, 1000, 300, 1050))])
        app = self._app([empty], {})
        result = CollectResult(app="flat", package=TARGET)
        app._collect_tabs(result, dry_run=False, max_rewards=2)
        self.assertEqual(app.adb.swipes, [])
        self.assertEqual(app.adb.taps, [])


if __name__ == "__main__":
    unittest.main()
