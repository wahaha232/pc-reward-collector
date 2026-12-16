"""Pause on real touch, yield to the user, auto resume (S20)."""
from __future__ import annotations

import threading
import time
import unittest
from types import SimpleNamespace
from unittest import mock

from reward_collector.adb import Foreground
from reward_collector.apps.base import BaseApp
from reward_collector.auto_resume import (
    MAX_AUTO_PAUSE,
    can_auto_resume,
    pause_times_out,
    user_left_resume,
)
from reward_collector.control import Control, RunStopped

TARGET = "jp.paddleinc.walk"


class CanAutoResumeTest(unittest.TestCase):
    def test_touch_quiet_target_front(self):
        self.assertTrue(can_auto_resume("touch", False, 100.0, 106.0, True))

    def test_touch_too_recent(self):
        self.assertFalse(can_auto_resume("touch", False, 100.0, 103.0, True))

    def test_target_not_in_front(self):
        self.assertFalse(can_auto_resume("touch", False, 100.0, 106.0, False))

    def test_locked(self):
        self.assertFalse(can_auto_resume("touch", True, 100.0, 106.0, True))

    def test_user_pause_never_auto(self):
        self.assertFalse(can_auto_resume("key", False, 100.0, 106.0, True))

    def test_keyguard_without_touch(self):
        self.assertTrue(can_auto_resume("keyguard", False, 0.0, 5.0, True))


class UserLeftResumeTest(unittest.TestCase):
    def test_target_front_quiet(self):
        self.assertEqual(user_left_resume(False, TARGET, TARGET, False, 10.0, 100.0, 106.0), "target_front")

    def test_target_front_recent_touch(self):
        self.assertIsNone(user_left_resume(False, TARGET, TARGET, False, 10.0, 100.0, 102.0))

    def test_home_idle_200(self):
        self.assertEqual(user_left_resume(False, "com.miui.home", TARGET, True, 100.0, 0.0, 300.0), "idle_home")

    def test_home_idle_100(self):
        self.assertIsNone(user_left_resume(False, "com.miui.home", TARGET, True, 100.0, 0.0, 200.0))

    def test_other_app(self):
        self.assertIsNone(user_left_resume(False, "com.whatsapp", TARGET, False, 100.0, 0.0, 900.0))

    def test_locked(self):
        self.assertIsNone(user_left_resume(True, TARGET, TARGET, False, 100.0, 0.0, 900.0))


class PauseTimesOutTest(unittest.TestCase):
    def test_reasons(self):
        self.assertTrue(pause_times_out("touch"))
        self.assertTrue(pause_times_out("keyguard"))
        self.assertFalse(pause_times_out("user_left"))
        self.assertFalse(pause_times_out("key"))


def run_checkpoint(control: Control, timeout: float = 5.0):
    box: dict = {}

    def worker():
        try:
            control.checkpoint()
            box["result"] = "returned"
        except RunStopped:
            box["result"] = "stopped"

    thread = threading.Thread(target=worker, daemon=True)
    thread.start()
    thread.join(timeout)
    return box.get("result")


class ControlResumeCheckTest(unittest.TestCase):
    def setUp(self):
        # CI consoles are cp1252: keep Control's Chinese prints off stdout.
        patcher = mock.patch("reward_collector.control.print", create=True)
        patcher.start()
        self.addCleanup(patcher.stop)

    def test_quiet_resumes_within_three_seconds(self):
        control = Control(enabled=False)
        seen = []
        control.resume_check = lambda reason, paused_for: seen.append(reason) or "quiet"
        control.pause("touch")
        self.assertEqual(control.pause_reason, "touch")
        started = time.monotonic()
        self.assertEqual(run_checkpoint(control), "returned")
        self.assertLess(time.monotonic() - started, 3.0)
        self.assertFalse(control.paused)
        self.assertIsNone(control.pause_reason)
        self.assertEqual(seen[0], "touch")

    def test_stop_raises(self):
        control = Control(enabled=False)
        control.resume_check = lambda reason, paused_for: "stop"
        control.pause("touch")
        self.assertEqual(run_checkpoint(control), "stopped")
        self.assertTrue(control.stopped)

    def test_check_error_keeps_pause(self):
        events = []
        logger = SimpleNamespace(event=lambda name, **kw: events.append(name))
        control = Control(enabled=False, logger=logger)

        def broken(reason, paused_for):
            raise RuntimeError("boom")

        control.resume_check = broken
        control.pause("touch")
        self.assertIsNone(run_checkpoint(control, timeout=1.6))
        self.assertTrue(control.paused)
        self.assertIn("resume_check_error", events)
        control.stop("test")

    def test_auto_resumed_event(self):
        events = []
        logger = SimpleNamespace(event=lambda name, **kw: events.append((name, kw)))
        control = Control(enabled=False, logger=logger)
        control.pause("touch")
        control.resume("auto_quiet")
        self.assertIn(("auto_resumed", {"reason": "quiet", "paused_reason": "touch"}), events)


class FakeControl:
    def __init__(self):
        self.pauses = []
        self.paused = False
        self.resume_check = None

    def pause(self, source):
        self.pauses.append(source)
        self.paused = True

    def checkpoint(self):
        self.paused = False


class FakeAdb:
    def __init__(self, package=TARGET, locked=False):
        self.package = package
        self.locked = locked

    def foreground(self):
        return Foreground(self.package, "Main")

    def is_keyguard_locked(self):
        return self.locked


def make_app(adb=None, touch=None):
    app = BaseApp.__new__(BaseApp)
    app.key = "test"
    app.name = "測試"
    app.package = TARGET
    events = []
    app.logger = SimpleNamespace(event=lambda name, **kw: events.append((name, kw)), console=lambda text: None)
    app.events = events
    app.control = FakeControl()
    app.adb = adb or FakeAdb()
    app.touch = touch
    app._touch_seen_at = 0.0
    app._user_left_at = 0.0
    return app


class CheckUserTouchTest(unittest.TestCase):
    def test_new_touch_pauses(self):
        touch = SimpleNamespace(available=True, last_touch_at=0.0)
        app = make_app(touch=touch)
        app._check_user_touch()
        self.assertEqual(app.control.pauses, [])
        touch.last_touch_at = 10.0
        app._check_user_touch()
        self.assertEqual(app.control.pauses, ["touch"])
        app.control.paused = False
        app._check_user_touch()  # same touch: no new pause
        self.assertEqual(app.control.pauses, ["touch"])
        touch.last_touch_at = 12.0
        app._check_user_touch()
        self.assertEqual(app.control.pauses, ["touch", "touch"])

    def test_unavailable_touch_ignored(self):
        app = make_app(touch=SimpleNamespace(available=False, last_touch_at=50.0))
        app._check_user_touch()
        self.assertEqual(app.control.pauses, [])


class ResumeCheckTest(unittest.TestCase):
    def test_touch_quiet_target_front(self):
        app = make_app(touch=SimpleNamespace(available=True, last_touch_at=0.0))
        self.assertEqual(app._resume_check("touch", 10.0), "quiet")

    def test_touch_times_out(self):
        app = make_app()
        self.assertEqual(app._resume_check("touch", MAX_AUTO_PAUSE + 1), "stop")

    def test_user_pause_none(self):
        app = make_app()
        self.assertIsNone(app._resume_check("key", 10.0))

    def test_user_left_target_front(self):
        app = make_app()
        app._user_left_at = time.monotonic() - 1
        self.assertEqual(app._resume_check("user_left", 1.0), "target_front")

    def test_user_left_other_app(self):
        app = make_app(adb=FakeAdb("com.whatsapp"))
        app._user_left_at = time.monotonic() - 1000
        self.assertIsNone(app._resume_check("user_left", 1000.0))

    def test_yield_to_user_pauses_and_recovers(self):
        app = make_app(adb=FakeAdb("com.whatsapp"))
        recovered = []
        app.recover_to_app = lambda: recovered.append(True)
        app._yield_to_user("com.whatsapp")
        self.assertEqual(app.control.pauses, ["user_left"])
        self.assertEqual(recovered, [True])
        self.assertTrue(any(name == "user_switched_app" for name, _ in app.events))


if __name__ == "__main__":
    unittest.main()
