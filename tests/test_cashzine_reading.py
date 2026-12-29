"""CASHZINE reading via ui dump and tier panel (S33)."""
from __future__ import annotations

import tempfile
import unittest
from types import SimpleNamespace
from unittest import mock

from reward_collector import cashzine_rules as cz
from reward_collector.adb import Foreground
from reward_collector.apps.base import CollectResult
from reward_collector.ui import UiTree
from tests.test_cashzine_app import at, make_app, names, snap

XML = """<?xml version='1.0' encoding='UTF-8' standalone='yes' ?>
<hierarchy rotation="0">
  <node text="Claim" class="android.widget.TextView" bounds="[1000,40][1180,120]" />
  <node text="" content-desc="" class="android.view.View" bounds="[0,0][1220,2712]" />
  <node text="640" class="android.widget.TextView" bounds="[800,40][900,120]" />
</hierarchy>"""

READER = Foreground(cz.PACKAGE, "com.novelah.page.read.ReadActivity")


def nodes(lines, foreground=READER):
    shot = snap(lines, foreground)
    return shot


def quiet(test):
    test = mock.patch("reward_collector.apps.cashzine.time.sleep", lambda s: None)(test)
    test = mock.patch("reward_collector.apps.cashzine.random.uniform", lambda a, b: a)(test)
    return test


class LinesFromTreeTest(unittest.TestCase):
    def test_convert(self):
        screen = cz.lines_from_tree(UiTree.parse(XML), 1220, 2712)
        self.assertEqual([line.text for line in screen.ocr.lines], ["Claim", "640"])
        self.assertEqual(screen.ocr.lines[0].bounds.x1, 1000)
        self.assertEqual(screen.ocr.width, 1220)


class FakeAdb:
    def __init__(self):
        self.swipes = []
        self.taps = []
        self.keys = []

    def swipe(self, x1, y1, x2, y2, duration_ms=300):
        self.swipes.append((x1, y1, x2, y2))
        return True

    def tap(self, x, y):
        self.taps.append((x, y))
        return True

    def keyevent(self, key):
        self.keys.append(key)
        return True


@quiet
class ReadingTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)

    def _app(self, reads):
        app = make_app(self.tmp.name, [snap([])])
        app.adb = FakeAdb()
        app.opened = []
        app._cz_open_offer = lambda label: app.opened.append(label) or snap([])
        app._cz_scroll_find = lambda label, pages, finder: (snap([]), cz.Target("Read now", cz.Bounds(500, 900, 700, 960), 100, "x"))
        app._cz_enter_reader = lambda label: nodes([])
        queue = list(reads)
        app._cz_read_nodes = lambda label: queue.pop(0) if queue else None
        return app

    def test_ui_dump_unavailable(self):
        app = self._app([None, None, None])
        app._step_reading()
        self.assertIn("cz_reading_unavailable", names(app))

    def test_done_today_skips(self):
        app = self._app([])
        app._state.mark_done("reading")
        app._step_reading()
        self.assertEqual(app.opened, [])

    def test_claim_opens_panel(self):
        app = self._app([nodes([("Claim", at(1100, 80))])])
        calls = []

        def panel(kind, track):
            calls.append((kind, track))
            app._state.mark_done("reading")

        app._cz_claim_panel_tiers = panel
        app._step_reading()
        self.assertEqual(calls, [("cz_read_tier", "reading")])

    def test_dialog_over_the_book_is_handled_then_reading_goes_on(self):
        more = nodes([("Watch another video to get extra coins", at(600, 1200, 800))])
        self.assertTrue(cz.more_video_dialog(more))
        app = self._app([more, nodes([("12s", at(1100, 80))]), None, None, None])
        handled = []
        app._cz_more_video = lambda label, screen, depth: handled.append(label)
        app._step_reading()
        self.assertEqual(len(handled), 1)
        self.assertGreaterEqual(len(app.adb.swipes), 1)

    def test_goes_back_to_the_book_through_offer(self):
        more = nodes([("Watch another video to get extra coins", at(600, 1200, 800))])
        app = self._app([more] * 100)
        app._cz_more_video = lambda label, screen, depth: None
        app._step_reading()
        self.assertEqual(app.opened, ["cz_read", "cz_read_resume1", "cz_read_resume2", "cz_read_resume3"])

    def test_swipes_alternate(self):
        app = self._app([nodes([("12s", at(1100, 80))]), nodes([("13s", at(1100, 80))]), None, None, None])
        app._step_reading()
        self.assertGreaterEqual(len(app.adb.swipes), 2)
        first, second = app.adb.swipes[0], app.adb.swipes[1]
        self.assertGreater(first[1], first[3])  # first swipe goes up
        self.assertLess(second[1], second[3])  # second goes down


PANEL = [("Earn coins daily", at(600, 500, 500))] + [(f"tier {i}", at(300, 900 + i * 120, 300)) for i in range(8)]


@quiet
class PanelTest(unittest.TestCase):
    def test_claim_then_all_done(self):
        with tempfile.TemporaryDirectory() as tmp:
            with_claim = snap(PANEL + [("Claim", at(900, 1400))])
            award = snap([("Awarded", at(600, 1000)), ("+30 coins", at(600, 1100))])
            done = snap(PANEL)
            app = make_app(tmp, [with_claim, award, done])
            app._cz_after_award = lambda label: None
            app._result = CollectResult(app="cashzine", package=cz.PACKAGE)
            app._cz_claim_panel_tiers("cz_read_tier", track="reading")
            self.assertEqual(app._result.rewards, 1)
            self.assertEqual(app._state.reading_today(), 30)
            self.assertTrue(app._state.done_today("reading"))


if __name__ == "__main__":
    unittest.main()
