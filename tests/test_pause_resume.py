"""Pause / resume / stop controls and the 'no automatic stop' rule (2026-11-09)."""
from __future__ import annotations

import tempfile
import threading
import time
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import MagicMock, patch

from reward_collector.adb import Foreground
from reward_collector.apps.bitwalk import BitWalkApp
from reward_collector.control import PAUSE_FILE, STOP_FILE, Control, RunStopped
from reward_collector.ocr import OcrLine, OcrResult, parse_ocr_json
from reward_collector.screen import Snapshot
from reward_collector.ui import Bounds

FIXTURES = Path(__file__).parent / "fixtures"


def wait_until(predicate, timeout=3.0):
    deadline = time.monotonic() + timeout
    while time.monotonic() < deadline:
        if predicate():
            return True
        time.sleep(0.05)
    return False


class ControlFileTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.dir = Path(self.tmp.name)

    def tearDown(self):
        self.tmp.cleanup()

    def _control(self):
        # enabled=True starts the file watcher; no window in tests.
        with patch.object(Control, "_start_keyboard", lambda self: None):
            control = Control(enabled=True, control_dir=self.dir)
        self.addCleanup(control.close)
        return control

    def test_pause_file_pauses_and_deleting_it_resumes(self):
        control = self._control()
        (self.dir / PAUSE_FILE).touch()
        self.assertTrue(wait_until(lambda: control.paused))
        (self.dir / PAUSE_FILE).unlink()
        self.assertTrue(wait_until(lambda: not control.paused))

    def test_stop_file_stops(self):
        control = self._control()
        (self.dir / STOP_FILE).touch()
        self.assertTrue(wait_until(lambda: control.stopped))
        with self.assertRaises(RunStopped):
            control.checkpoint()

    def test_stale_files_from_old_run_are_ignored(self):
        (self.dir / PAUSE_FILE).touch()
        (self.dir / STOP_FILE).touch()
        control = self._control()
        time.sleep(0.8)
        self.assertFalse(control.paused)
        self.assertFalse(control.stopped)

    def test_resume_from_window_removes_pause_file(self):
        control = self._control()
        (self.dir / PAUSE_FILE).touch()
        self.assertTrue(wait_until(lambda: control.paused))
        control.resume("window")
        self.assertFalse((self.dir / PAUSE_FILE).exists())
        time.sleep(0.8)
        self.assertFalse(control.paused)


class PausedTimeTest(unittest.TestCase):
    def test_paused_seconds_accumulate(self):
        control = Control(enabled=False)
        control.pause()
        threading.Timer(0.3, control.resume).start()
        control.checkpoint()
        self.assertGreaterEqual(control.paused_seconds, 0.25)

    def test_status_text(self):
        control = Control(enabled=False)
        control.set_status("BITWALK：已收取 3 個獎勵")
        self.assertEqual(control.status, "BITWALK：已收取 3 個獎勵")


def make_bitwalk(control=None):
    app = BitWalkApp.__new__(BitWalkApp)
    # Static test screens: the mBTC balance check (test_balance_confirm) is off here.
    app.balance_pattern = None
    app.width, app.height = 1220, 2712
    app.logger = SimpleNamespace(event=lambda *a, **k: None, console=lambda *a, **k: None)
    app.control = control or Control(enabled=False)
    return app


class PauseAwareAdTest(unittest.TestCase):
    def test_pause_during_ad_does_not_cause_instant_back(self):
        class PausingControl:
            """Pretends the user paused for 0.4 s right after the first look."""

            def __init__(self):
                self.calls = 0

            def checkpoint(self):
                self.calls += 1

            @property
            def paused_seconds(self):
                return 0.0 if self.calls <= 1 else 0.4

            def set_status(self, text):
                pass

        app = make_bitwalk(PausingControl())
        app.adb = MagicMock()
        app.ad_min_watch = 100.0  # never look for X / skip in this test
        app.ad_timeout = 0.1
        app.end_card_timeout = 0.05
        ad = Snapshot(
            Path("missing.png"),
            Foreground(BitWalkApp.package, "com.vungle.ads.internal.ui.VungleActivity"),
            OcrResult(width=1220, height=2712, lines=[]),
        )
        app.capture = lambda label: ad
        back_times: list[float] = []
        app.adb.keyevent.side_effect = lambda key: back_times.append(time.monotonic())
        start = time.monotonic()
        with patch("reward_collector.apps.base.time.sleep", lambda *_: None):
            app.handle_ad()
        # Without the shift the first BACK comes after ~0.1 s; the 0.4 s pause moves it.
        self.assertGreaterEqual(back_times[0] - start, 0.45)


def fixture(name):
    return Snapshot(
        FIXTURES / f"{name}.png",
        Foreground(BitWalkApp.package, "jp.paddleinc.walk.MainActivity"),
        parse_ocr_json((FIXTURES / f"{name}.ocr.json").read_text(encoding="utf-8")),
    )


class HelpDialogTest(unittest.TestCase):
    """run_20261109_153230 stopped behind BITWALK's "什麼時候可以收到BTC？" dialog,
    shown instead of an ad when none is available."""

    def test_help_dialog_close_is_found(self):
        target = make_bitwalk()._find_info_dialog_close(fixture("app_bitwalk_help_dialog"))
        self.assertIsNotNone(target)
        self.assertLess(abs(target.center[0] - 610), 40)
        self.assertLess(abs(target.center[1] - 1940), 40)

    def test_help_dialog_is_not_a_reward_dialog_or_ad(self):
        app = make_bitwalk()
        snapshot = fixture("app_bitwalk_help_dialog")
        self.assertIsNone(app._find_dialog_confirm(snapshot))
        self.assertFalse(app._looks_like_ad(snapshot))

    def test_normal_screen_has_no_help_dialog(self):
        self.assertIsNone(make_bitwalk()._find_info_dialog_close(fixture("app_bitwalk_get_stamp")))

    def test_after_tap_help_dialog_is_closed_and_not_counted(self):
        app = make_bitwalk()
        app.adb = MagicMock()
        help_screen = fixture("app_bitwalk_help_dialog")
        app.capture = lambda label: help_screen
        with patch("reward_collector.apps.base.time.sleep", lambda *_: None):
            outcome = app.after_reward(fixture("app_bitwalk_get_stamp"), "after", expect_ad=True)
        self.assertEqual(outcome, "info_dialog")
        app.adb.tap.assert_called_once()

    def test_button_skipped_after_repeated_help_dialogs(self):
        app = make_bitwalk()
        app.repeatable_rewards = False  # one pass; supply waits: test_phone_sync_settings
        app.collection_tabs = ("步行",)
        app.out_dir = Path("unused")
        app.adb = MagicMock()
        app.launch = lambda: True
        app.ensure_ready = lambda: None
        app.dismiss_popups = lambda: None
        app.open_tab = lambda tab: True
        home = fixture("app_bitwalk_get_stamp")
        app.capture = lambda label: home
        outcomes = ["ad_ended", "info_dialog", "info_dialog"]
        app.after_reward = lambda before, label, expect_ad=False: outcomes.pop(0) if outcomes else "no_change"
        with patch("reward_collector.apps.base.time.sleep", lambda *_: None):
            result = app.collect()
        self.assertEqual(result.rewards, 1)  # help dialogs are not rewards
        ad_taps = [c for c in app.adb.tap.call_args_list if abs(c.args[1] - 1677) < 30]
        self.assertEqual(len(ad_taps), 3)  # 1 ad + 2 tries that showed the help dialog, then skipped


class NoAutoStopTest(unittest.TestCase):
    def test_bitwalk_limits_allow_fifty_ads(self):
        self.assertGreaterEqual(BitWalkApp.max_repeat_per_target, 50)
        self.assertGreaterEqual(BitWalkApp.max_rewards, 50)

    def test_keeps_collecting_past_five_without_stop_after(self):
        snapshot = Snapshot(
            FIXTURES / "app_bitwalk_get_stamp.png",
            Foreground(BitWalkApp.package, "Main"),
            parse_ocr_json((FIXTURES / "app_bitwalk_get_stamp.ocr.json").read_text(encoding="utf-8")),
        )
        app = make_bitwalk()
        app.repeatable_rewards = False  # one pass; supply waits: test_phone_sync_settings
        app.collection_tabs = ("步行",)
        app.out_dir = Path("unused")
        app.adb = MagicMock()
        app.launch = lambda: True
        app.ensure_ready = lambda: None
        app.dismiss_popups = lambda: None
        app.open_tab = lambda tab: True
        app.capture = lambda label: snapshot
        outcomes = ["ad_ended"] * 12
        app.after_reward = lambda before, label, expect_ad=False: outcomes.pop(0) if outcomes else "no_change"
        with patch("reward_collector.apps.base.time.sleep", lambda *_: None):
            result = app.collect()
        self.assertEqual(result.rewards, 12)


if __name__ == "__main__":
    unittest.main()
