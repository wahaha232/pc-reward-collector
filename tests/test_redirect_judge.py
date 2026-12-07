"""Ad-redirect judge and user-app check (S19)."""
from __future__ import annotations

import time
import unittest
from types import SimpleNamespace

from reward_collector.action_gate import GatedAdb
from reward_collector.adb import Foreground
from reward_collector.redirect_judge import is_ad_redirect, is_users_app

TARGET = "jp.paddleinc.walk"


class IsAdRedirectTest(unittest.TestCase):
    def test_store_is_redirect_even_after_long_silence(self):
        self.assertTrue(is_ad_redirect("com.android.vending", 30))

    def test_other_app_within_own_action_window_is_redirect(self):
        self.assertTrue(is_ad_redirect("com.whatsapp", 3))

    def test_other_app_after_window_is_not_redirect(self):
        self.assertFalse(is_ad_redirect("com.whatsapp", 9))

    def test_no_own_action_yet_is_not_redirect(self):
        self.assertFalse(is_ad_redirect("com.whatsapp", -1))

    def test_user_touched_is_never_redirect(self):
        self.assertFalse(is_ad_redirect("com.android.vending", 1, user_touched=True))

    def test_unknown_foreground_is_redirect(self):
        self.assertTrue(is_ad_redirect("", 0))
        self.assertTrue(is_ad_redirect(None, 0))

    def test_boundary_in_window(self):
        self.assertTrue(is_ad_redirect("com.whatsapp", 8))


def users_app(package, **kw):
    defaults = dict(
        since_own_action=-1.0,
        user_touched=False,
        is_launcher=False,
        is_settings=False,
        since_own_home=-1.0,
        remote_ad=False,
        since_ad_frame=-1.0,
    )
    defaults.update(kw)
    return is_users_app(package, TARGET, **defaults)


class IsUsersAppTest(unittest.TestCase):
    def test_target_and_systemui_are_not_users_app(self):
        self.assertFalse(users_app(TARGET))
        self.assertFalse(users_app("com.android.systemui"))

    def test_user_touched_any_app_is_users_app(self):
        self.assertTrue(users_app("com.whatsapp", user_touched=True))

    def test_guard_app_without_touch_is_not_users_app(self):
        self.assertFalse(users_app("com.rewardadguard.app"))
        self.assertTrue(users_app("com.rewardadguard.app", user_touched=True))

    def test_home_after_own_home_is_not_users_app(self):
        self.assertFalse(users_app("com.miui.home", is_launcher=True, since_own_home=2))
        self.assertTrue(users_app("com.miui.home", is_launcher=True, since_own_home=-1))
        self.assertFalse(users_app("com.android.settings", is_settings=True, since_own_home=0))

    def test_remote_ad_is_not_users_app(self):
        self.assertFalse(users_app("com.facebook.katana", remote_ad=True))

    def test_app_switched_right_after_ad_frame_is_not_users_app(self):
        self.assertFalse(users_app("com.shopback", since_ad_frame=3))

    def test_late_app_after_ad_frame_is_users_app(self):
        self.assertTrue(users_app("com.shopback", since_ad_frame=15))

    def test_late_app_without_touch_is_users_app(self):
        self.assertTrue(users_app("com.twitter.android", since_own_action=20))


class FakeRawAdb:
    def __init__(self, package):
        self.package = package
        self.taps, self.keys, self.swipes = [], [], []
        self.launches, self.starts, self.restarts = [], [], []

    def foreground(self):
        return Foreground(self.package, "Main")

    def tap(self, x, y):
        self.taps.append((x, y))

    def swipe(self, *args):
        self.swipes.append(args)

    def keyevent(self, key):
        self.keys.append(key)

    def launch(self, package):
        self.launches.append(package)

    def restart_app(self, package):
        self.restarts.append(package)

    def start_activity(self, component):
        self.starts.append(component)

    def screen_size(self):
        return 1220, 2712


def gated(package):
    raw = FakeRawAdb(package)
    events = []
    logger = SimpleNamespace(event=lambda name, **k: events.append((name, k)))
    return raw, GatedAdb(raw, TARGET, logger, "bitwalk", protected_surface=lambda p: p == "com.miui.home"), events


class GatedAdbTimestampTest(unittest.TestCase):
    def test_allowed_tap_updates_last_action(self):
        raw, adb, events = gated(TARGET)
        self.assertTrue(adb.tap(10, 20))
        self.assertEqual(raw.taps, [(10, 20)])
        self.assertGreaterEqual(adb.since_last_action(), 0.0)
        self.assertLess(adb.since_last_action(), 1.0)

    def test_denied_tap_returns_false_and_keeps_time(self):
        raw, adb, events = gated("com.whatsapp")
        self.assertFalse(adb.tap(10, 20))
        self.assertEqual(raw.taps, [])
        self.assertEqual(adb.last_action_at, 0.0)
        self.assertEqual(adb.since_last_action(), -1.0)
        self.assertEqual([name for name, _ in events], ["action_denied"])

    def test_denied_swipe_returns_false(self):
        raw, adb, events = gated("com.whatsapp")
        self.assertFalse(adb.swipe(1, 2, 3, 4))
        self.assertEqual(raw.swipes, [])

    def test_home_updates_last_home(self):
        raw, adb, events = gated(TARGET)
        adb.keyevent("HOME")
        self.assertEqual(raw.keys, ["HOME"])
        self.assertGreaterEqual(adb.since_home(), 0.0)
        self.assertGreaterEqual(adb.since_last_action(), 0.0)

    def test_launch_updates_last_action(self):
        raw, adb, events = gated("com.whatsapp")
        adb.launch(TARGET)
        self.assertEqual(raw.launches, [TARGET])
        self.assertLess(adb.since_last_action(), 1.0)

    def test_restart_app_and_start_activity_pass_through(self):
        raw, adb, events = gated("com.whatsapp")
        adb.restart_app(TARGET)
        adb.start_activity("TARGET/.MainActivity")
        self.assertEqual(raw.restarts, [TARGET])
        self.assertEqual(raw.starts, ["TARGET/.MainActivity"])
        self.assertLess(adb.since_last_action(), 1.0)


if __name__ == "__main__":
    unittest.main()
