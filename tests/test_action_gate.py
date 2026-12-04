"""Taps / swipes / BACK only on the target app (phone ActionGate)."""
from __future__ import annotations

import unittest
from types import SimpleNamespace

from reward_collector.action_gate import ALLOW, BACK, DENY, TAP, UNKNOWN, GatedAdb, decide
from reward_collector.adb import Foreground

TARGET = "jp.paddleinc.walk"


class DecideTest(unittest.TestCase):
    def test_tap(self):
        self.assertEqual(decide(TAP, TARGET, TARGET), ALLOW)
        self.assertEqual(decide(TAP, "com.whatsapp", TARGET), DENY)
        self.assertEqual(decide(TAP, "", TARGET), UNKNOWN)
        self.assertEqual(decide(TAP, "com.facebook.katana", TARGET, ad_host="com.facebook.katana"), ALLOW)

    def test_back(self):
        self.assertEqual(decide(BACK, TARGET, TARGET), ALLOW)
        self.assertEqual(decide(BACK, "com.android.vending", TARGET, back_authorized="com.android.vending"), ALLOW)
        self.assertEqual(decide(BACK, "com.android.chrome", TARGET, back_authorized="com.android.vending"), DENY)
        self.assertEqual(decide(BACK, "com.whatsapp", TARGET), DENY)
        launcher = lambda package: package == "com.miui.home"
        self.assertEqual(
            decide(BACK, "com.miui.home", TARGET, back_authorized="com.miui.home", protected_surface=launcher), DENY
        )


class FakeRawAdb:
    def __init__(self, package):
        self.package = package
        self.taps, self.keys, self.swipes = [], [], []

    def foreground(self):
        return Foreground(self.package, "Main")

    def tap(self, x, y):
        self.taps.append((x, y))

    def swipe(self, *args):
        self.swipes.append(args)

    def keyevent(self, key):
        self.keys.append(key)

    def screen_size(self):
        return 1220, 2712


def gated(package):
    raw = FakeRawAdb(package)
    events = []
    logger = SimpleNamespace(event=lambda name, **k: events.append((name, k)))
    return raw, GatedAdb(raw, TARGET, logger, "bitwalk", protected_surface=lambda p: p == "com.miui.home"), events


class GatedAdbTest(unittest.TestCase):
    def test_tap_on_target_passes(self):
        raw, adb, events = gated(TARGET)
        adb.tap(10, 20)
        adb.swipe(1, 2, 3, 4)
        self.assertEqual(raw.taps, [(10, 20)])
        self.assertEqual(len(raw.swipes), 1)
        self.assertEqual(events, [])

    def test_tap_on_other_app_is_denied(self):
        raw, adb, events = gated("com.whatsapp")
        adb.tap(10, 20)
        adb.keyevent("BACK")
        self.assertEqual(raw.taps, [])
        self.assertEqual(raw.keys, [])
        self.assertEqual([name for name, _ in events], ["action_denied", "action_denied"])

    def test_authorized_redirect_back(self):
        raw, adb, events = gated("com.android.vending")
        adb.authorize_back("com.android.vending")
        adb.keyevent("BACK")
        self.assertEqual(raw.keys, ["BACK"])

    def test_launcher_never_gets_back(self):
        raw, adb, events = gated("com.miui.home")
        adb.authorize_back("com.miui.home")
        adb.keyevent("BACK")
        self.assertEqual(raw.keys, [])

    def test_other_keys_and_calls_pass_through(self):
        raw, adb, events = gated("com.whatsapp")
        adb.keyevent("WAKEUP")
        self.assertEqual(raw.keys, ["WAKEUP"])
        self.assertEqual(adb.screen_size(), (1220, 2712))


if __name__ == "__main__":
    unittest.main()
