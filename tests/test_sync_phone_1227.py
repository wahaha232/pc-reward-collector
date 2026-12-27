"""Fixes shared with the phone guard 1.2.98-1.2.101 (runs of 2026-12-24..27)."""
from __future__ import annotations

import json
import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest import mock

import cv2
import numpy as np

from reward_collector import plant_rules as plant
from reward_collector.action_gate import GatedAdb
from reward_collector.ad_rules import is_blank
from reward_collector.adb import Foreground
from reward_collector.apps.ahealth import AHealthApp
from reward_collector.apps.base import CollectResult
from reward_collector.ocr import OcrLine, OcrResult
from reward_collector.redirect import classify_destination
from reward_collector.screen import Snapshot
from reward_collector.ui import Bounds, normalize_loose
from reward_collector.vision import find_corner_buttons
from tests.test_p1_fixes import H, W, make_app

# Windows OCR of the real 培育植物 screens, 2026-12-23.
SCREENS = json.loads((Path(__file__).parent / "fixtures" / "ahealth_plant_ocr.json").read_text(encoding="utf-8"))
CHOOSER = Foreground("com.miui.securitycore", "com.miui.xspace.ui.activity.XSpaceResolveActivity")


def ocr(name, changes={}):
    lines = [OcrLine(changes.get(normalize_loose(t), t), Bounds(*b)) for t, *b in SCREENS[name]]
    return OcrResult(1220, 2712, lines, "test")


class PlantRulesTest(unittest.TestCase):
    def check(self, kind, text, screen, base_taken=True):
        step = plant.next_step(screen, base_taken)
        self.assertIsNotNone(step)
        self.assertEqual(step.kind, kind)
        if text is not None:
            self.assertIn(text, normalize_loose(step.target.text))
        return step

    def test_every_screen_is_the_plant_page(self):
        for name in SCREENS:
            self.assertEqual(plant.on_plant(ocr(name)), name != "welfare", name)

    def test_entry_is_the_plants_own_button(self):
        self.assertAlmostEqual(plant.entry(ocr("welfare")).center[1], 2103, delta=5)

    def test_page(self):
        home = ocr("home")
        self.check(plant.HOME, None, home)
        self.assertEqual(plant.water(home), 6193)
        self.assertEqual(plant.surprise_amount(home), "30g")
        for label in (*AHealthApp.PLANT_SHEETS, "喝水5次"):
            self.assertIsNotNone(plant.icon(home, label), label)

    def test_water_sheet(self):
        self.check(plant.CLAIM_BASE, "獲得", ocr("water_sheet"), base_taken=False)
        self.check(plant.AD_UNLOCKS, "立即前往", ocr("water_sheet"))
        ready = ocr("water_sheet", changes={"立即前往": "收水"})
        self.assertGreater(self.check(plant.CLAIM, "收水", ready).target.center[0], 800)
        self.check(plant.LEAVE, None, ocr("water_done"))

    def test_nutrition(self):
        self.check(plant.PRESS, "般肥料", ocr("nutrition"))
        used = {"剩下1次": "剩下 0 次", "剩下2次": "剩下 0 次"}
        self.check(plant.AD_UNLOCKS, "立即前往", ocr("nutrition", changes=used))
        ready = self.check(plant.CLAIM, "收集營養品", ocr("nutrition_ready", changes=used))
        self.assertGreater(ready.target.center[0], 800)

    def test_check_in_wheel_and_notices(self):
        self.assertGreater(self.check(plant.CLAIM, "簽到", ocr("checkin")).target.center[1], 2000)
        self.check(plant.LEAVE, None, ocr("checked_in"))
        self.check(plant.AD_UNLOCKS, "觀看廣告即可轉動輪盤", ocr("wheel"))
        self.check(plant.PRESS, "轉動轉盤並查看獎勵", ocr("wheel_ready"))
        self.check(plant.PRESS, "領取隨機禮物", ocr("random_gift"))
        self.check(plant.PRESS, "明天領取", ocr("surprise"))
        self.check(plant.CLAIM, "關閉", ocr("yesterday"))
        self.check(plant.PRESS, "去給你的植物澆水吧", ocr("tomorrow"))
        self.check(plant.PRESS, "去給你的植物澆水吧", ocr("stage"))

    def test_unread_confirm_is_found_under_the_text(self):
        # 確認 centres measured on the screenshots.
        for name, y in (("wheel_won", 2422), ("gift_chosen", 2422), ("all_goals", 1733)):
            x, found = plant.next_step(ocr(name), True).target.center
            self.assertEqual(x, 610)
            self.assertAlmostEqual(found, y, delta=30, msg=name)


class PlantRunTest(unittest.TestCase):
    def test_all_sheets_then_water_until_it_is_out(self):
        app = make_app(AHealthApp)
        used = {"剩下1次": "剩下 0 次", "立即前往": "明天可用"}
        # What the phone shows after each tap / Back, keyed by the tapped label.
        state = {"screen": "home", "water": 120, "base": True, "ads": 1}
        taps = []

        def screen():
            if state["screen"] == "home":
                return ocr("home", changes={"目前飲水量6193g": f"目前飲水量 {state['water']}g"})
            if state["screen"] == "water_sheet":
                label = {1: "立即前往", 0: "收水", -1: "明天可用"}[state["ads"]]
                return ocr("water_sheet", changes={"立即前往": label})
            if state["screen"] == "nutrition":
                return ocr("nutrition", changes=used)
            if state["screen"] == "wheel":
                return ocr("wheel", changes={"今天還剩5次機會": "今天還剩 0 次機會"})
            return ocr(state["screen"])

        def tap(x, y):
            line = min(screen().lines, key=lambda l: abs(l.center[0] - x) + abs(l.center[1] - y))
            text = normalize_loose(line.text)
            taps.append(text)
            if state["screen"] == "home":
                state["screen"] = {
                    "驚喜獎勵": "surprise", "明天的獎勵": "tomorrow", "簽到": "checkin", "營養補充品": "nutrition",
                    "收集水": "water_sheet", "隨機獎勵": "wheel",
                }.get(text, "home")
                if text == "喝水5次":
                    state["water"] -= 50
            elif state["screen"] == "checkin":
                state["screen"] = "checked_in"
            elif state["screen"] == "water_sheet":
                if text == "收水" and x > 800:
                    state["ads"], state["water"] = -1, state["water"] + 100
            else:
                state["screen"] = "home"
            return True

        def ad(target, pays, result):
            state["ads"] = 0
            return True

        app.adb = SimpleNamespace(tap=tap, keyevent=lambda key: state.update(screen="home"))
        app.capture = lambda label: Snapshot(Path("none.png"), Foreground(app.package, "Main"), screen())
        app._plant_ad = ad
        result = CollectResult(app="ahealth", package=app.package)
        with mock.patch("time.sleep"):
            self.assertEqual(app._run_plant(result), "water_out")
        self.assertEqual(state["water"], 20)
        self.assertEqual(taps.count("喝水5次"), 4)
        self.assertEqual(result.rewards, 3)  # check-in, base water, the ad's water
        self.assertFalse([t for t in taps if "邀請" in t])


class ChooserTest(unittest.TestCase):
    def test_only_cancel_is_allowed_on_the_dual_app_sheet(self):
        taps = []
        phone = SimpleNamespace(foreground=lambda: CHOOSER, tap=lambda x, y: taps.append((x, y)))
        gate = GatedAdb(phone, "com.app", SimpleNamespace(event=lambda *a, **k: None), "x", lambda p: True)
        self.assertFalse(gate.tap(1, 2))
        self.assertTrue(gate.cancel_dual_app_chooser(609, 2379))
        self.assertEqual(taps, [(609, 2379)])
        phone.foreground = lambda: Foreground("com.miui.securitycore", "Other")
        self.assertFalse(gate.cancel_dual_app_chooser(609, 2379))
        self.assertEqual(classify_destination("com.miui.securitycore", "com.app"), "SYSTEM")

    def test_capture_cancels_it_and_reads_the_screen_again(self):
        app = make_app(AHealthApp)
        sheet = OcrResult(W, H, [OcrLine("取 消", Bounds(560, 2350, 660, 2400))], "test")
        shots = [Snapshot(Path("a"), CHOOSER, sheet), Snapshot(Path("b"), Foreground(app.package, "Main"), sheet)]
        taps = []
        app.adb = SimpleNamespace(cancel_dual_app_chooser=lambda x, y: taps.append((x, y)) or True)
        app.adb.collapse_statusbar = lambda: None
        app.control = SimpleNamespace(checkpoint=lambda: None, paused_seconds=0.0)
        app.out_dir = Path(".")
        with mock.patch("time.sleep"), \
                mock.patch("reward_collector.apps.base.capture", lambda *a, **k: shots.pop(0)):
            self.assertEqual(app.capture("x").image, Path("b"))
        self.assertEqual(taps, [(610, 2375)])


class AdTest(unittest.TestCase):
    def run_ad(self, capture, tap=lambda x, y: True, back=lambda: None):
        app = make_app(AHealthApp)
        clock = [0.0]
        app.adb = SimpleNamespace(
            tap=tap, keyevent=lambda key: back(), foreground=lambda: Foreground(app.package, "Main"),
        )
        app.recover_to_app = app.recover_if_needed = lambda: None
        app._is_users_app = lambda *a: False
        app.capture = lambda label: capture()

        def sleep(seconds):
            clock[0] += seconds

        with mock.patch("time.sleep", sleep), mock.patch("time.monotonic", lambda: clock[0] + 1000.0):
            return app.handle_ad(assume_ad=True), clock[0]

    def test_black_ad_is_left_early(self):
        self.assertTrue(is_blank((0,) * 140 + (200,) * 4))
        self.assertFalse(is_blank((0,) * 100 + (200,) * 44))
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "black.png"
            cv2.imwrite(str(path), np.zeros((2712, 1220, 3), np.uint8))
            frame = Snapshot(path, Foreground(AHealthApp.package, "com.fyber.InneractiveFullscreenAdActivity"),
                             OcrResult(1220, 2712, [], "test"))
            outcome, seconds = self.run_ad(lambda: frame)
        self.assertEqual(outcome, "ad_timeout")
        self.assertLess(seconds, 35)

    def test_x_that_opened_a_shop_gets_one_more_press(self):
        """InMobi's X at (1127, 165): the first press opens Shopee, the second closes the ad."""
        empty = OcrResult(1220, 2712, [], "test")
        ad = Snapshot(Path("ad"), Foreground(AHealthApp.package, "com.inmobi.ads.InMobiAdActivity"), empty)
        shop = Snapshot(Path("shop"), Foreground("com.shopee.tw", "Home"), empty)
        page = Snapshot(Path("page"), Foreground(AHealthApp.package, "Main"), ocr("home"))
        now = [ad]
        taps = []

        def tap(x, y):
            taps.append((x, y))
            now[0] = shop if len(taps) == 1 else page
            return True

        x = SimpleNamespace(center=(1127, 165), text="[X]", source="image_x", score=90)
        with mock.patch.object(AHealthApp, "_find_close_targets", lambda self, s: [x] if s is ad else []), \
                mock.patch.object(AHealthApp, "_corner_buttons", lambda self, s: []), \
                mock.patch.object(AHealthApp, "_find_next_targets", lambda self, s: []):
            outcome, seconds = self.run_ad(lambda: now[0], tap, lambda: now.__setitem__(0, ad))
        self.assertEqual(outcome, "ad_closed")
        self.assertEqual(taps, [(1127, 165)] * 2)
        self.assertLess(seconds, 30)


class SkipLeftTest(unittest.TestCase):
    def test_skip_bar_is_found_top_left(self):
        path = Path(__file__).parent / "fixtures" / "applovin_skip_left.png"
        found = [b for b in find_corner_buttons(path) if b.kind == "next"]
        self.assertTrue(any(abs(b.center[0] - 83) < 12 and abs(b.center[1] - 196) < 12 for b in found), found)


if __name__ == "__main__":
    unittest.main()
