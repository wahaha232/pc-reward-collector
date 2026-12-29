"""CASHZINE app skeleton, home recovery and ad rewards (S30)."""
from __future__ import annotations

import tempfile
import unittest
from datetime import date
from pathlib import Path
from types import SimpleNamespace
from unittest import mock

from reward_collector import cashzine_rules as cz
from reward_collector.adb import Foreground
from reward_collector.apps import all_apps, resolve_apps
from reward_collector.apps.base import CollectResult
from reward_collector.apps.cashzine import CashzineApp
from reward_collector.cashzine_state import CzState
from reward_collector.ocr import OcrLine
from reward_collector.ui import Bounds

W, H = 1220, 2712
OWN = Foreground(cz.PACKAGE, "com.novelah.page.main.HomeActivity")
AD = Foreground(cz.PACKAGE, "com.google.android.gms.ads.AdActivity")


def snap(lines, foreground=OWN):
    return SimpleNamespace(
        ocr=SimpleNamespace(lines=[OcrLine(text=t, bounds=Bounds(*b)) for t, b in lines], width=W, height=H, text=""),
        foreground=foreground,
        image=Path("missing.png"),
        size=lambda default: (W, H),
    )


def at(x, y, w=120, h=50):
    return (x - w // 2, y - h // 2, x + w // 2, y + h // 2)


class FakeAdb:
    def __init__(self):
        self.taps = []
        self.keys = []

    def tap(self, x, y):
        self.taps.append((x, y))
        return True

    def keyevent(self, key):
        self.keys.append(key)
        return True

    def foreground(self):
        return OWN


def make_app(tmp, shots=()):
    app = CashzineApp.__new__(CashzineApp)
    app.width, app.height = W, H
    events = []
    app.events = events
    app.logger = SimpleNamespace(event=lambda name, **kw: events.append((name, kw)), console=lambda text: None)
    app.control = SimpleNamespace(set_status=lambda text: None, checkpoint=lambda: None, paused_seconds=0.0)
    app.adb = FakeAdb()
    app._last_ad_frame_at = 0.0
    app._init_cz(CzState(Path(tmp) / "state.json"))
    queue = list(shots)
    app.capture = lambda label: queue.pop(0) if len(queue) > 1 else queue[0]
    return app


def names(app):
    return [name for name, _ in app.events]


class StateTest(unittest.TestCase):
    def test_state(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "state.json"
            day = [date(2026, 12, 4)]
            state = CzState(path, today=lambda: day[0])
            state.add_reading(100)
            state.add_reading(50)
            self.assertEqual(state.reading_today(), 150)
            state.mark_done("reading")
            self.assertTrue(state.done_today("reading"))
            self.assertEqual(CzState(path, today=lambda: day[0]).reading_today(), 150)
            day[0] = date(2026, 12, 5)
            self.assertEqual(state.reading_today(), 0)
            self.assertFalse(state.done_today("reading"))
            day[0] = date(2026, 12, 13)
            state.add_shorts(10)
            self.assertNotIn("reading_2026-12-04", path.read_text(encoding="utf-8"))
            state.watch_due_at = 123.0
            self.assertEqual(CzState(path, today=lambda: day[0]).watch_due_at, 123.0)


class RegistryTest(unittest.TestCase):
    def test_registered_first(self):
        self.assertIs(resolve_apps("cz")[0], CashzineApp)
        self.assertIs(all_apps()[0], CashzineApp)


@mock.patch("reward_collector.apps.cashzine.time.sleep", lambda s: None)
@mock.patch("reward_collector.apps.base.time.sleep", lambda s: None)
class FlowTest(unittest.TestCase):
    def _app(self, tmp):
        app = make_app(tmp, [snap([])])
        app.launch = lambda: True
        app.ensure_ready = lambda: None
        app.dismiss_popups = lambda: None
        app.homes = []
        app._cz_home = lambda label: app.homes.append(label) or True
        return app

    def test_all_steps_run(self):
        with tempfile.TemporaryDirectory() as tmp:
            app = self._app(tmp)
            for step in ("checkin", "watch60", "lucky", "coins", "reading", "shorts", "extra"):
                setattr(app, f"_step_{step}", lambda: None)
            app._collect_tabs(CollectResult(app="cashzine", package=cz.PACKAGE), False, None)
            steps = [kw["step"] for name, kw in app.events if name == "cz_step"]
            self.assertEqual(steps, list(cz.STEPS))
            # 8 steps, then the look-back pass over the 7 that are not "_again".
            rechecked = [kw["step"] for name, kw in app.events if name == "cz_recheck_step"]
            self.assertEqual(rechecked, [s for s in cz.STEPS if not s.endswith("_again")])
            self.assertEqual(len(app.homes), 15)

    def test_step_error_continues(self):
        with tempfile.TemporaryDirectory() as tmp:
            app = self._app(tmp)
            for step in ("checkin", "watch60", "lucky", "coins", "reading", "shorts", "extra"):
                setattr(app, f"_step_{step}", lambda: None)

            def broken():
                raise ValueError("boom")

            app._step_lucky = broken
            result = CollectResult(app="cashzine", package=cz.PACKAGE)
            app._collect_tabs(result, False, None)
            self.assertIn("cz_step_error", names(app))
            self.assertEqual(len([n for n in names(app) if n == "cz_step"]), 8)
            self.assertTrue(result.errors)

    def test_no_video(self):
        with tempfile.TemporaryDirectory() as tmp:
            app = make_app(tmp)
            screen = snap([("Video is not available currently", at(600, 1200, 800)), ("Confirm", at(600, 1500))])
            self.assertTrue(app._cz_close_no_video(screen, "x"))
            self.assertFalse(app._videos_out())
            self.assertTrue(app._cz_close_no_video(screen, "x"))
            self.assertTrue(app._videos_out())

    def test_mini_card(self):
        with tempfile.TemporaryDirectory() as tmp:
            app = make_app(tmp)
            card = snap([("Google Play", at(700, 800, 300)), ("安裝", at(1000, 900))], AD)
            with mock.patch("reward_collector.apps.cashzine.find_template", return_value=((1138, 696), 0.9)):
                for _ in range(3):
                    self.assertTrue(app._ad_frame_hook(card))
                self.assertFalse(app._ad_frame_hook(card))
            self.assertEqual(app.adb.taps, [(1138, 696)] * 3)
            self.assertIn("cz_mini_card_close", names(app))

    def test_ad_cap(self):
        with tempfile.TemporaryDirectory() as tmp:
            app = make_app(tmp, [snap([]), snap([])])
            self.assertEqual(app._ad_timeout_for("x"), 180.0)
            seen = []
            app.handle_ad = lambda assume_ad=False: seen.append(app._ad_timeout_for("x")) or "ad_closed"
            app._result = CollectResult(app="cashzine", package=cz.PACKAGE)
            app._cz_read_nodes = lambda label: None
            app._cz_ad_reward("extra", snap([]), depth=1, extra=True)
            self.assertEqual(seen, [90.0])
            self.assertEqual(app._ad_timeout_for("x"), 180.0)

    def test_ad_reward_counts(self):
        with tempfile.TemporaryDirectory() as tmp:
            awarded = snap([("Awarded", at(600, 1000)), ("+60 coins", at(600, 1100)), ("OK", at(600, 1500))])
            app = make_app(tmp, [snap([]), awarded, awarded, snap([])])
            app.handle_ad = lambda assume_ad=False: "ad_closed"
            app._cz_after_award = lambda label: None
            result = CollectResult(app="cashzine", package=cz.PACKAGE)
            app._result = result
            self.assertTrue(app._cz_ad_reward("watch60", snap([])))
            self.assertEqual(result.rewards, 1)
            amounts = [kw["amount"] for name, kw in app.events if name == "cz_reward"]
            self.assertEqual(amounts, [60])


if __name__ == "__main__":
    unittest.main()
