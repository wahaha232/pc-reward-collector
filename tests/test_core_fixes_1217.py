"""Regression tests for 2026-12-17 core engine & ad handling fixes (P0 / P1 / P2)."""
from __future__ import annotations

import pathlib
import tempfile
import unittest
from types import SimpleNamespace
from unittest.mock import patch

from PIL import Image

from reward_collector import redirect, redirect_judge
from reward_collector.action_gate import GatedAdb
from reward_collector.ad_actions import is_next_ad_label
from reward_collector.ad_rules import MOLOCO_AD_TIMEOUT, screen_signature
from reward_collector.adb import AdbError, Foreground
from reward_collector.apps.base import AdSegmentState, BaseApp, RunTimeout
from reward_collector.auto_resume import REASON_USER_LEFT
from reward_collector.claim_rules import is_received_sheet
from reward_collector.close_detection import score_close
from reward_collector.control import Control
from reward_collector.grey_buttons import grey_verdict
from reward_collector.ocr import OcrLine, OcrResult
from reward_collector.screen import Snapshot, Target
from reward_collector.ui import Bounds


TARGET_PKG = "jp.paddleinc.walk"
FB_PKG = "com.facebook.katana"
FB_AD_ACT = "com.facebook.ads.internal.ipc.AudienceNetworkRemoteActivity"
FB_USER_ACT = "com.facebook.katana.LoginActivity"


class _StubAdb:
    def __init__(self, package: str = TARGET_PKG, activity: str = "MainActivity", tap_results=None):
        self.package = package
        self.activity = activity
        self.taps: list[tuple[int, int]] = []
        self.keys: list[str] = []
        self.swipes: list[tuple] = []
        self.launched: list[str] = []
        self._tap_results = list(tap_results) if tap_results is not None else None
        self.ad_host: str | None = None
        self._since_action = -1.0
        self._since_home = -1.0
        self.last_action_at = 0.0

    def screen_size(self):
        return 1220, 2712

    def foreground(self):
        return Foreground(self.package, self.activity)

    def tap(self, x: int, y: int) -> bool:
        if self._tap_results is not None:
            ok = self._tap_results.pop(0) if self._tap_results else True
            if not ok:
                return False
        self.taps.append((x, y))
        return True

    def swipe(self, *args):
        self.swipes.append(args)
        return True

    def keyevent(self, key: str):
        self.keys.append(key)

    def launch(self, package: str):
        self.launched.append(package)

    def restart_app(self, package: str):
        self.launched.append(f"restart:{package}")

    def wait_for_package(self, package: str, timeout: float = 8):
        return Foreground(self.package, self.activity)

    def wake(self):
        pass

    def collapse_statusbar(self):
        pass

    def is_keyguard_locked(self):
        return False

    def authorize_back(self, package: str):
        pass

    def since_last_action(self) -> float:
        return self._since_action

    def since_home(self) -> float:
        return self._since_home


class _DemoApp(BaseApp):
    key = "demo"
    name = "Demo"
    package = TARGET_PKG
    chrome_terms = ("首頁", "任務")
    reward_terms = ("看廣告",)


def _make_app(adb: _StubAdb | None = None):
    events: list[tuple[str, dict]] = []
    logger = SimpleNamespace(
        app_dir=lambda key: pathlib.Path("."),
        console=lambda *a, **k: None,
        event=lambda name, **k: events.append((name, k)),
    )
    stub = adb or _StubAdb()
    app = _DemoApp(stub, logger, Control(enabled=False))
    # Replace GatedAdb wrapper when tests supply _StubAdb directly for return-value control
    return app, stub, events


def _snap(
    lines: list[tuple[str, int, int, int, int]] | None = None,
    package: str = TARGET_PKG,
    activity: str = "MainActivity",
    image: pathlib.Path | None = None,
) -> Snapshot:
    ocr_lines = [OcrLine(text=t, bounds=Bounds(x1, y1, x2, y2)) for t, x1, y1, x2, y2 in (lines or [])]
    return Snapshot(
        image=image or pathlib.Path("dummy.png"),
        foreground=Foreground(package, activity),
        ocr=OcrResult(width=1220, height=2712, lines=ocr_lines),
        tree=None,
    )


class P0CoreFixesTest(unittest.TestCase):
    def test_p0_1_since_ad_frame_uses_elapsed_time_at_high_monotonic(self):
        app, stub, _ = _make_app()
        app.adb = stub
        stub._since_action = 25.0  # > OWN_ACTION_WINDOW
        app._last_ad_frame_at = 50000.0

        # 3 seconds after ad frame (< AD_REDIRECT_GRACE=10s) -> still treated as ad redirect (not user's app)
        with patch("reward_collector.apps.base.time.monotonic", return_value=50003.0):
            self.assertFalse(app._is_users_app("com.example.other", "OtherActivity"))

        # 15 seconds after ad frame (>= AD_REDIRECT_GRACE=10s) -> user's app
        with patch("reward_collector.apps.base.time.monotonic", return_value=50015.0):
            self.assertTrue(app._is_users_app("com.example.other", "OtherActivity"))

    def test_p0_2_gated_adb_ad_host_requires_remote_ad_surface(self):
        raw = _StubAdb(package=FB_PKG, activity=FB_AD_ACT)
        events = []
        logger = SimpleNamespace(event=lambda name, **k: events.append((name, k)))
        gated = GatedAdb(raw, TARGET_PKG, logger, "demo", protected_surface=lambda p: False)
        gated.ad_host = FB_PKG

        # On Meta remote ad activity -> allowed
        self.assertTrue(gated.tap(100, 100))
        gated.keyevent("BACK")
        self.assertEqual(raw.taps, [(100, 100)])
        self.assertEqual(raw.keys, ["BACK"])

        # Switch to user's own Facebook activity -> denied even though ad_host is still set
        raw.activity = FB_USER_ACT
        self.assertFalse(gated.tap(200, 200))
        gated.keyevent("BACK")
        self.assertEqual(raw.taps, [(100, 100)])
        self.assertEqual(raw.keys, ["BACK"])
        self.assertEqual([name for name, _ in events], ["action_denied", "action_denied"])

    def test_p0_2_handle_ad_clears_ad_host_on_exit_and_non_remote(self):
        app, stub, _ = _make_app()
        app.adb = stub
        app.ad_timeout = 0.05
        app.max_back_presses = 0
        frames = [
            _snap([("Ads served by Meta", 300, 2500, 900, 2550)], package=FB_PKG, activity=FB_AD_ACT),
            _snap([("首頁", 100, 2500, 300, 2600), ("任務", 500, 2500, 700, 2600)], package=TARGET_PKG, activity="Main"),
        ]
        seen_hosts = []

        def fake_capture(label):
            seen_hosts.append(stub.ad_host)
            return frames.pop(0) if frames else _snap(package=TARGET_PKG, activity="Main")

        app.capture = fake_capture
        with patch("reward_collector.apps.base.time.sleep", lambda *_: None):
            app.handle_ad()
        self.assertIsNone(stub.ad_host)
        # First frame set ad_host, second frame (non-remote) cleared it
        self.assertEqual(seen_hosts[0], None)
        self.assertEqual(seen_hosts[1], FB_PKG)

    def test_p0_3_after_reward_yields_to_users_app_instead_of_blocking(self):
        app, stub, events = _make_app()
        app.adb = stub
        stub._since_action = 30.0
        yielded = []
        app._yield_to_user = lambda pkg: yielded.append(pkg)
        before = _snap([("看廣告", 300, 1000, 700, 1100)])
        other = _snap([("Chats", 100, 200, 400, 300)], package="com.whatsapp", activity="HomeActivity")
        app.capture = lambda label: other
        with patch("reward_collector.apps.base.time.sleep", lambda *_: None):
            outcome = app.after_reward(before, "after_0")
        self.assertEqual(outcome, "user_left")
        self.assertEqual(yielded, ["com.whatsapp"])
        self.assertEqual(stub.keys, [])
        self.assertNotIn("blocked_redirect", [e for e, _ in events])

    def test_p0_3_handle_ad_yields_to_users_app_instead_of_blocking(self):
        app, stub, events = _make_app()
        app.adb = stub
        stub._since_action = 30.0
        yielded = []
        app._yield_to_user = lambda pkg: yielded.append(pkg)
        app.ad_timeout = 0.05
        app.max_back_presses = 0
        frames = [
            _snap([("Chats", 100, 200, 400, 300)], package="com.whatsapp", activity="HomeActivity"),
            _snap([("首頁", 100, 2500, 300, 2600), ("任務", 500, 2500, 700, 2600)], package=TARGET_PKG, activity="Main"),
        ]
        app.capture = lambda label: frames.pop(0) if frames else _snap(package=TARGET_PKG, activity="Main")
        with patch("reward_collector.apps.base.time.sleep", lambda *_: None):
            app.handle_ad(assume_ad=False)
        self.assertEqual(yielded, ["com.whatsapp"])
        self.assertNotIn("ad_redirect_blocked", [e for e, _ in events])

    def test_p0_4_join_tab_activity_caps_confirm_taps_and_checks_tap(self):
        app, stub, _ = _make_app()
        app.adb = stub
        app.join_terms = {"任務": ("參加",)}
        # First frame has 參加, subsequent frames always show 好 (confirm) AND 參加
        calls = {"n": 0}

        def fake_capture(label):
            calls["n"] += 1
            if calls["n"] == 1:
                return _snap([("參加", 400, 1000, 700, 1100)])
            return _snap([("好", 400, 1200, 600, 1300), ("參加", 400, 1000, 700, 1100)])

        app.capture = fake_capture
        with patch("reward_collector.apps.base.time.sleep", lambda *_: None):
            app._join_tab_activity("任務")
        # Should terminate with at most MAX_JOIN_TAPS + MAX_JOIN_CONFIRM_TAPS taps
        self.assertLessEqual(len(stub.taps), app.MAX_JOIN_TAPS + app.MAX_JOIN_CONFIRM_TAPS)

        # If tap() returns False, abort immediately
        stub2 = _StubAdb(tap_results=[False])
        app2, _, events2 = _make_app(stub2)
        app2.adb = stub2
        app2.join_terms = {"任務": ("參加",)}
        app2.capture = lambda label: _snap([("參加", 400, 1000, 700, 1100)])
        with patch("reward_collector.apps.base.time.sleep", lambda *_: None):
            app2._join_tab_activity("任務")
        self.assertEqual(stub2.taps, [])
        self.assertIn("tap_failed", [e for e, _ in events2])

    def test_p0_5_denied_taps_do_not_confirm_or_blacklist_close_x(self):
        # after_reward dialog confirm denied -> not "confirmed"
        stub = _StubAdb(tap_results=[False])
        app, _, _ = _make_app(stub)
        app.adb = stub
        before = _snap([("看廣告", 300, 1000, 700, 1100)])
        dialog = _snap([("恭喜獲得獎勵", 300, 900, 900, 1000), ("確定", 450, 1200, 750, 1300)])
        app.capture = lambda label: dialog
        with patch("reward_collector.apps.base.time.sleep", lambda *_: None):
            self.assertEqual(app.after_reward(before, "after"), "tap_failed")

        # _await_late_confirm denied -> returns False
        stub2 = _StubAdb(tap_results=[False, False, False, False, False, False])
        app2, _, _ = _make_app(stub2)
        app2.adb = stub2
        app2.LATE_CONFIRM_WAIT = 1.0
        app2.LATE_CONFIRM_POLL = 0.5
        app2.capture = lambda label: dialog
        with patch("reward_collector.apps.base.time.sleep", lambda *_: None):
            self.assertFalse(app2._await_late_confirm("late"))

        # _handle_ad tried_x: first tap denied, second tap succeeds at the SAME coordinate
        stub3 = _StubAdb(tap_results=[False, True])
        app3, _, _ = _make_app(stub3)
        app3.adb = stub3
        app3.ad_min_watch = 0.0
        app3.ad_timeout = 10.0
        ad_frame = _snap([("Sponsored", 50, 50, 300, 100), ("×", 1100, 100, 1180, 180)], activity="AdActivity")
        home_frame = _snap([("首頁", 100, 2500, 300, 2600), ("任務", 500, 2500, 700, 2600)], activity="Main")
        seq = [ad_frame, ad_frame, home_frame]
        app3.capture = lambda label: seq.pop(0) if seq else home_frame
        with patch("reward_collector.apps.base.time.sleep", lambda *_: None), \
             patch("reward_collector.apps.base.find_corner_buttons", return_value=[]), \
             patch("reward_collector.apps.base.find_x_close", return_value=[]), \
             patch("reward_collector.apps.base.find_next_arrows", return_value=[]), \
             patch("reward_collector.apps.base.screen_signature", return_value=None):
            outcome = app3.handle_ad(assume_ad=True)
        self.assertEqual(outcome, "ad_closed")
        self.assertEqual(stub3.taps, [(1140, 140)])


class P1CoreFixesTest(unittest.TestCase):
    def test_p1_1_late_ad_runs_before_dead_target_and_verifies_no_fill_and_balance(self):
        # skip_no_reward_repeat should not blacklist before _wait_for_late_ad
        app, stub, events = _make_app()
        app.adb = stub
        app.skip_no_reward_repeat = True
        app.launch = lambda: True
        app.ensure_ready = lambda: None
        app.dismiss_popups = lambda: None
        btn_snap = _snap([("首頁", 100, 2500, 300, 2600), ("任務", 500, 2500, 700, 2600), ("看廣告", 300, 1000, 700, 1100)])
        empty_snap = _snap([("首頁", 100, 2500, 300, 2600), ("任務", 500, 2500, 700, 2600)])
        ad_snap = _snap([("Sponsored", 50, 50, 300, 100)], activity="AdActivity")
        captures = [btn_snap, empty_snap]
        app.capture = lambda label: captures.pop(0) if captures else empty_snap
        app.after_reward = lambda before, label, expect_ad=False: (setattr(app, "_last_after", btn_snap) or "no_change")
        app._wait_for_late_ad = lambda label, expect_ad: (ad_snap, True)
        app.handle_ad = lambda assume_ad=False: "ad_closed"
        with patch("reward_collector.apps.base.time.sleep", lambda *_: None):
            res = app.collect(max_rewards=1)
        self.assertEqual(res.rewards, 1)
        self.assertNotIn("dead_target_skipped", [e for e, _ in events])

        # Late ad no_fill stops app after MAX_CONSECUTIVE_NO_FILL
        app2, stub2, events2 = _make_app()
        app2.adb = stub2
        app2.max_repeat_per_target = 5
        app2.launch = lambda: True
        app2.ensure_ready = lambda: None
        app2.dismiss_popups = lambda: None
        app2.capture = lambda label: btn_snap
        app2.after_reward = lambda before, label, expect_ad=False: (setattr(app2, "_last_after", btn_snap) or "no_change")
        app2._wait_for_late_ad = lambda label, expect_ad: (ad_snap, True)
        app2.handle_ad = lambda assume_ad=False: "ad_no_fill"
        with patch("reward_collector.apps.base.time.sleep", lambda *_: None):
            res2 = app2.collect(max_rewards=5)
        self.assertEqual(res2.rewards, 0)
        self.assertIn("ad_no_fill_stop", [e for e, _ in events2])

        # Default _late_ad_rewarded verifies balance when balance_pattern is configured
        import re
        app3, stub3, _ = _make_app()
        app3.adb = stub3
        app3.balance_pattern = re.compile(r"(\d+)\s*pts")
        app3.LATE_CONFIRM_WAIT = 0.0
        bal_same = _snap([("100 pts", 800, 200, 1000, 260)])
        app3.capture = lambda label: bal_same
        self.assertFalse(app3._late_ad_rewarded("ad_ended", bal_same, "late_bal"))

    def test_p1_2_moloco_deadline_not_shrunk_and_next_resets_segment_state(self):
        app, stub, _ = _make_app()
        app.adb = stub
        app.ad_timeout = 90.0
        app.ad_min_watch = 0.0
        app.max_back_presses = 0
        moloco_frame = _snap([("Sponsored", 50, 50, 300, 100)], activity="com.moloco.sdk.FullscreenWebviewActivity")
        other_frame = _snap([("Sponsored", 50, 50, 300, 100)], activity="com.other.WebViewActivity")
        home_frame = _snap([("首頁", 100, 2500, 300, 2600), ("任務", 500, 2500, 700, 2600)], activity="Main")

        # Simulated clock: frame 1 at t=1000 (Moloco -> deadline 1150), frame 2 at t=1010 (other -> must stay 1150),
        # frame 3 at t=1110 (> 1090, < 1150 -> must still be running and return ad_ended on home_frame!)
        clock = {"t": 1000.0}
        frames = [moloco_frame, other_frame, home_frame]
        times = [1000.0, 1010.0, 1110.0]

        def fake_capture(label):
            f = frames.pop(0) if frames else home_frame
            if times:
                clock["t"] = times.pop(0)
            return f

        app.capture = fake_capture
        with patch("reward_collector.apps.base.time.monotonic", side_effect=lambda: clock["t"]), \
             patch("reward_collector.apps.base.time.sleep", lambda *_: None), \
             patch("reward_collector.apps.base.find_corner_buttons", return_value=[]), \
             patch("reward_collector.apps.base.find_x_close", return_value=[]), \
             patch("reward_collector.apps.base.find_next_arrows", return_value=[]), \
             patch("reward_collector.apps.base.screen_signature", return_value=None):
            outcome = app.handle_ad(assume_ad=True)
        self.assertEqual(outcome, "ad_ended")

        # AdSegmentState clean reset on NEXT AD: same X coordinate can be tapped again in segment 2
        app2, stub2, _ = _make_app()
        app2.adb = stub2
        app2.ad_min_watch = 0.0
        app2.ad_timeout = 30.0
        seg1_x_and_next = _snap(
            [("Sponsored", 50, 50, 300, 100), ("×", 1100, 100, 1180, 180), ("Next Ad", 900, 100, 1080, 180)],
            activity="AdActivity",
        )
        seg2_x = _snap([("Sponsored", 50, 50, 300, 100), ("×", 1100, 100, 1180, 180)], activity="AdActivity")
        # Frame 1: tap X (stays ad -> seg1_x_and_next), then tap Next Ad (check -> seg2_x -> resets tried_x!),
        # Frame 2: tap X at same (1140, 140) -> check -> home_frame -> ad_closed!
        seq2 = [seg1_x_and_next, seg1_x_and_next, seg2_x, seg2_x, home_frame]
        app2.capture = lambda label: seq2.pop(0) if seq2 else home_frame
        with patch("reward_collector.apps.base.time.sleep", lambda *_: None), \
             patch("reward_collector.apps.base.find_corner_buttons", return_value=[]), \
             patch("reward_collector.apps.base.find_x_close", return_value=[]), \
             patch("reward_collector.apps.base.find_next_arrows", return_value=[]), \
             patch("reward_collector.apps.base.screen_signature", return_value=None):
            outcome2 = app2.handle_ad(assume_ad=True)
        self.assertEqual(outcome2, "ad_closed")
        self.assertEqual(stub2.taps.count((1140, 140)), 2)

    def test_p1_3_unified_store_and_browser_lists(self):
        self.assertIs(redirect.STORE_OR_BROWSER, redirect_judge.STORE_OR_BROWSER)
        for pkg in (
            "com.miui.browser",
            "com.mi.globalbrowser",
            "com.duckduckgo.mobile.android",
            "com.sec.android.app.samsungapps",
            "com.xiaomi.mipicks",
        ):
            self.assertIn(pkg, redirect.STORE_OR_BROWSER)
            self.assertTrue(redirect.should_block_redirect(pkg, TARGET_PKG))
            self.assertTrue(redirect_judge.is_ad_redirect(pkg, since_own_action=99.0))

    def test_p1_4_launcher_vs_system_overlay(self):
        app, stub, _ = _make_app()
        app.adb = stub
        stub._since_home = -1.0
        for overlay in ("com.miui.misound", "com.android.systemui", "com.google.android.inputmethod.latin"):
            self.assertFalse(app._is_launcher(overlay), overlay)
            self.assertTrue(app._is_system_overlay(overlay), overlay)
            self.assertFalse(app._is_users_app(overlay), overlay)
        self.assertTrue(app._is_launcher("com.miui.home"))
        self.assertFalse(app._is_system_overlay("com.miui.home"))

        # _resume_check must not trigger idle_home when foreground is com.miui.misound
        stub.package = "com.miui.misound"
        app._user_left_at = 100.0
        with patch("reward_collector.apps.base.time.monotonic", return_value=500.0):
            self.assertIsNone(app._resume_check(REASON_USER_LEFT, 400.0))

    def test_p1_5_claim_rules_received_sheet_handles_ocr_spaces(self):
        self.assertTrue(is_received_sheet(["2 p 已 領 取 ！"]))
        self.assertTrue(is_received_sheet(["10 P 已 領 取"]))
        self.assertFalse(is_received_sheet(["未 領 取"]))

    def test_p1_6_next_ad_store_cta_and_close_detection_edge_nfkc(self):
        self.assertFalse(is_next_ad_label(">>", content_desc="Install"))
        self.assertFalse(is_next_ad_label("▶", view_id="com.ad:id/cta_install"))

        # VIEW_ID in screen center must be rejected as REJECTED_NOT_EDGE
        center = Bounds(500, 1200, 600, 1300)
        res_center = score_close("", view_id="com.ad:id/iv_close", bounds=center, screen_width=1220, screen_height=2712)
        self.assertFalse(res_center.matched)
        self.assertEqual(res_center.method, "REJECTED_NOT_EDGE")

        # Full-width Ｘ in corner must match SYMBOL_TEXT
        corner = Bounds(1080, 120, 1160, 200)
        res_fw = score_close("Ｘ", bounds=corner, screen_width=1220, screen_height=2712)
        self.assertTrue(res_fw.matched)
        self.assertEqual(res_fw.method, "SYMBOL_TEXT")

    def test_p1_7_bounds_clamp_and_single_invalid_next_does_not_block_valid(self):
        app, stub, _ = _make_app()
        app.adb = stub
        s = _snap([("Sponsored", 50, 50, 300, 100)], activity="AdActivity")
        fake_match = SimpleNamespace(center=(5, 5), score=0.95)
        with patch("reward_collector.apps.base.find_corner_buttons", return_value=[]), \
             patch("reward_collector.apps.base.find_x_close", return_value=[fake_match]):
            targets = app._find_close_targets(s)
        self.assertEqual(len(targets), 1)
        self.assertEqual(targets[0].bounds, Bounds(0, 0, 25, 25))

        # Single invalid NEXT target followed by a valid NEXT target -> valid one is still tapped
        app.ad_min_watch = 0.0
        app.ad_timeout = 10.0
        invalid_t = Target(text="Next Ad", bounds=Bounds(-10, -10, 1250, 2750), score=100, source="next_ocr")
        valid_t = Target(text="Next Ad", bounds=Bounds(950, 100, 1150, 180), score=100, source="next_ocr")
        home_frame = _snap([("首頁", 100, 2500, 300, 2600), ("任務", 500, 2500, 700, 2600)], activity="Main")
        seq = [s, home_frame]
        app.capture = lambda label: seq.pop(0) if seq else home_frame
        app._find_next_targets = lambda snap: [invalid_t, valid_t]
        app._find_close_targets = lambda snap: []
        with patch("reward_collector.apps.base.time.sleep", lambda *_: None), \
             patch("reward_collector.apps.base.find_corner_buttons", return_value=[]), \
             patch("reward_collector.apps.base.screen_signature", return_value=None):
            outcome = app.handle_ad(assume_ad=True)
        self.assertEqual(outcome, "ad_ended")
        self.assertEqual(stub.taps, [(1050, 140)])

    def test_p1_recover_if_needed_catches_adb_error_and_unbounded_run_cap(self):
        app, stub, events = _make_app()
        app.adb = stub
        stub.foreground = lambda: (_ for _ in ()).throw(AdbError("offline"))
        app.recover_if_needed()  # must not raise
        self.assertIn("recover_error", [e for e, _ in events])

        # Unbounded run (no --stop-after): allowed at 4000s, times out at 7300s
        app._reward_target = None
        app._run_started = 1000.0
        app._run_paused_base = 0.0
        with patch("reward_collector.apps.base.time.monotonic", return_value=5000.0):
            app._check_run_time()  # 4000s <= 7200s -> OK
        with patch("reward_collector.apps.base.time.monotonic", return_value=8300.0):
            with self.assertRaises(RunTimeout):
                app._check_run_time()


class P2PerfAndHygieneTest(unittest.TestCase):
    def test_p2_grey_verdict_cropped_numpy_and_text_box_exclusion(self):
        img = Image.new("RGBA", (400, 400), (255, 0, 0, 255))
        # Paint a grey button region at (100, 100, 220, 160)
        for y in range(100, 160):
            for x in range(100, 220):
                img.putpixel((x, y), (160, 160, 160, 255))
        # Paint bright blue text inside a small text box that should be excluded
        for y in range(120, 140):
            for x in range(130, 170):
                img.putpixel((x, y), (0, 80, 255, 255))
        verdict = grey_verdict(img, Bounds(100, 100, 220, 160), text_boxes=[Bounds(130, 120, 170, 140)])
        self.assertIsNotNone(verdict)
        self.assertTrue(verdict.is_grey)

    def test_p2_screen_signature_zero_dimension_guard(self):
        class _ZeroImg:
            size = (0, 100)

            def __enter__(self):
                return self

            def __exit__(self, *a):
                return False

            def convert(self, mode):
                return self

        with patch("PIL.Image.open", return_value=_ZeroImg()):
            self.assertIsNone(screen_signature("fake.png"))

    def test_p2_redirect_judge_has_no_utf8_bom(self):
        raw = pathlib.Path("reward_collector/redirect_judge.py").read_bytes()
        self.assertFalse(raw.startswith(b"\xef\xbb\xbf"))


if __name__ == "__main__":
    unittest.main()
