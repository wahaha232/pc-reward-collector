"""Direct claims, received sheets, blocker screens, late confirms (S23)."""
from __future__ import annotations

import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest import mock

from reward_collector.adb import Foreground
from reward_collector.apps.base import BaseApp, CollectResult
from reward_collector.apps.linewalk import LineLotteryApp, LineWalkApp
from reward_collector.claim_rules import is_received_sheet, received_sheet_recount, refusal_text
from reward_collector.ocr import OcrLine, OcrResult
from reward_collector.screen import Snapshot
from reward_collector.ui import Bounds

TARGET = "com.example.health"


class RulesTest(unittest.TestCase):
    def test_refusal(self):
        self.assertEqual(refusal_text("今日已上傳過相同的步數！"), "已上傳過")
        self.assertIsNone(refusal_text("領取 10 點數"))
        self.assertEqual(refusal_text("Already claimed"), "already claimed")

    def test_received_sheet(self):
        self.assertTrue(is_received_sheet(["2p 已領取!"]))
        self.assertFalse(is_received_sheet(["已領取"]))
        self.assertTrue(is_received_sheet(["40 P 已領取"]))

    def test_recount(self):
        self.assertEqual(received_sheet_recount("changed"), "claimed")
        self.assertEqual(received_sheet_recount("ad_unconfirmed"), "ad_confirmed_late")
        self.assertIsNone(received_sheet_recount("confirmed"))

    def test_as_dict_has_unconfirmed(self):
        self.assertIn("unconfirmed", CollectResult(app="a", package="b").as_dict())

    def test_line_does_not_count_direct_claims(self):
        self.assertFalse(LineWalkApp.count_direct_claims)
        self.assertFalse(LineLotteryApp.count_direct_claims)
        self.assertTrue(BaseApp.count_direct_claims)


def snap(lines, package=TARGET):
    ocr = OcrResult(width=1220, height=2712, lines=[OcrLine(text=t, bounds=Bounds(*b)) for t, b in lines])
    return Snapshot(image=Path("screen.png"), foreground=Foreground(package, "Main"), ocr=ocr, tree=None)


class HealthApp(BaseApp):
    key = "health"
    name = "健康"
    package = TARGET
    chrome_terms = ("首頁", "我的")
    reward_terms = ("領取",)
    done_terms = ("完成",)
    blocker_screens = {"睡眠模式已開啟": "睡眠模式中，請手動按「我醒了」"}


class FakeAdb:
    def __init__(self):
        self.taps = []

    def foreground(self):
        return Foreground(TARGET, "Main")

    def tap(self, x, y):
        self.taps.append((x, y))
        return True

    def keyevent(self, key):
        return True


def make_app(cls=HealthApp, shots=()):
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
    app.launch = lambda: True
    app.ensure_ready = lambda: None
    app.dismiss_popups = lambda: None
    return app


BAR = [("首頁", (100, 2600, 200, 2650)), ("我的", (900, 2600, 1000, 2650))]
SLEEP = snap(BAR + [("睡眠模式已開啟", (300, 800, 900, 860)), ("我醒了", (400, 1800, 800, 1880)), ("領取", (500, 1400, 640, 1460))])
WITH_BUTTON = snap(BAR + [("領取", (500, 1400, 640, 1460))])
CLAIMED = snap(BAR + [("已領", (500, 1400, 640, 1460))])


@mock.patch("reward_collector.apps.base.time.sleep", lambda s: None)
class FlowTest(unittest.TestCase):
    def test_blocked(self):
        app = make_app()
        self.assertEqual(app._blocked(SLEEP), "睡眠模式中，請手動按「我醒了」")
        app.blocker_screens = {}
        self.assertIsNone(app._blocked(SLEEP))

    def test_blocker_stops_without_tap(self):
        app = make_app(shots=[SLEEP])
        result = CollectResult(app="health", package=TARGET)
        app._collect_tabs(result, dry_run=False, max_rewards=3)
        self.assertEqual(app.adb.taps, [])
        self.assertEqual(result.skipped_reason, "睡眠模式中，請手動按「我醒了」")

    def _collect_direct(self, cls):
        app = make_app(cls, shots=[WITH_BUTTON, WITH_BUTTON, CLAIMED])
        app.done_terms = ()
        app._recover_main_screen = lambda snapshot: False

        def after_reward(before, label, expect_ad=False):
            app._last_after = CLAIMED
            return "changed"

        app.after_reward = after_reward
        app.capture = lambda label, q=[WITH_BUTTON, WITH_BUTTON, CLAIMED]: q.pop(0) if len(q) > 1 else q[0]
        result = CollectResult(app="health", package=TARGET)
        app._collect_tabs(result, dry_run=False, max_rewards=2)
        return app, result

    def test_direct_claim_counts(self):
        app, result = self._collect_direct(HealthApp)
        self.assertEqual(result.rewards, 1)
        self.assertIn("reward_claimed_direct", [n for n, _ in app.events])

    def test_direct_claim_not_counted_for_line_style(self):
        class NoDirect(HealthApp):
            count_direct_claims = False

        app, result = self._collect_direct(NoDirect)
        self.assertEqual(result.rewards, 0)

    def test_done_sheet(self):
        sheet = snap([("2p 已領取!", (300, 900, 900, 960)), ("2倍點數", (300, 1500, 900, 1580)), ("完成", (500, 1700, 700, 1780))])
        app = make_app(shots=[sheet])
        self.assertTrue(app._close_done_sheet())
        self.assertEqual(app.adb.taps, [(600, 1740)])

    def test_no_done_button(self):
        sheet = snap([("2p 已領取!", (300, 900, 900, 960)), ("2倍點數", (300, 1500, 900, 1580))])
        app = make_app(shots=[sheet])
        self.assertFalse(app._close_done_sheet())
        self.assertEqual(app.adb.taps, [])

    def test_refused_returns_refused(self):
        refusal = snap([("今日已上傳過相同的步數", (200, 1000, 1000, 1060)), ("確認", (500, 1300, 700, 1380))])
        app = make_app(shots=[refusal])
        app.chrome_terms = ()
        outcome = app.after_reward(WITH_BUTTON, "after")
        self.assertEqual(outcome, "refused")
        self.assertEqual(app.adb.taps, [(600, 1340)])

    def test_late_confirm(self):
        dialog = snap([("恭喜獲得 10 點", (300, 1000, 900, 1060)), ("確定", (500, 1300, 700, 1380))])
        app = make_app(shots=[WITH_BUTTON, dialog])
        app.chrome_terms = ()
        self.assertTrue(app._await_late_confirm("late"))
        self.assertEqual(app.adb.taps, [(600, 1340)])


if __name__ == "__main__":
    unittest.main()
