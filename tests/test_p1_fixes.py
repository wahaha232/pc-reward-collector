"""Regression tests for the P1 fixes in docs/REVIEW_2026-11-09.md (#6 - #13)."""
from __future__ import annotations

import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import MagicMock, patch

from reward_collector.ad_actions import is_next_ad_label
from reward_collector.adb import Adb, AdbError, Foreground, keyguard_locked_from_dump
from reward_collector.apps.base import BaseApp, CollectResult
from reward_collector.apps.bitwalk import BitWalkApp
from reward_collector.cli import cmd_run
from reward_collector.close_detection import score_close
from reward_collector.control import Control
from reward_collector.ocr import OcrLine, OcrResult
from reward_collector.runlog import RunLog
from reward_collector.screen import Snapshot, Target, capture
from reward_collector.ui import Bounds

W, H = 1220, 2712
SOURCE = "jp.paddleinc.walk"
TABS = [
    ("步 行", 100, 2520, 220, 2560),
    ("賺 取", 400, 2520, 520, 2560),
    ("步 驟 歷 史 記 錄", 650, 2520, 900, 2560),
    ("內 容", 1000, 2520, 1100, 2560),
]


def snap(lines, package=SOURCE):
    ocr = OcrResult(
        width=W,
        height=H,
        lines=[OcrLine(text=text, bounds=Bounds(x1, y1, x2, y2)) for text, x1, y1, x2, y2 in lines],
    )
    return Snapshot(Path("missing.png"), Foreground(package, "MainActivity"), ocr)


def make_bitwalk():
    app = BitWalkApp.__new__(BitWalkApp)
    app.width, app.height = W, H
    app.logger = SimpleNamespace(event=lambda *a, **k: None, console=lambda *a, **k: None)
    app.control = Control(enabled=False)
    return app


class NextLabelLengthTest(unittest.TestCase):
    def test_long_sentence_is_not_next(self):
        self.assertFalse(is_next_ad_label("距離下一個獎勵還有很久很久很久很久很久很久很久很久了喔"))
        self.assertFalse(is_next_ad_label("完 成 後 可 以 前 往 下 一 個 關 卡 繼 續 挑 戰 喔"))

    def test_short_ocr_labels_still_match(self):
        for label in ("看 下 一 個", "NEXT AD ->", "觀 看 下 一 則 廣 告", "Watch next"):
            self.assertTrue(is_next_ad_label(label), label)

    def test_description_alone_is_judged(self):
        self.assertTrue(is_next_ad_label("", content_desc="Next Ad"))
        self.assertFalse(is_next_ad_label("下載 應用程式", content_desc="Next Ad"))


class CaptureOrderTest(unittest.TestCase):
    def test_foreground_is_read_before_screenshot(self):
        calls: list[str] = []
        adb = MagicMock()
        adb.foreground.side_effect = lambda: calls.append("foreground") or Foreground(SOURCE, "Main")

        def screenshot(path):
            calls.append("screenshot")
            return path

        adb.screenshot.side_effect = screenshot
        result = OcrResult(width=W, height=H, lines=[])
        with tempfile.TemporaryDirectory() as tmp, patch(
            "reward_collector.screen.run_windows_ocr", side_effect=lambda *a, **k: calls.append("ocr") or result
        ):
            snapshot = capture(adb, Path(tmp), "x", RunLog(Path(tmp) / "log", quiet=True))
        self.assertEqual(calls, ["foreground", "screenshot", "ocr"])
        self.assertEqual(snapshot.foreground.package, SOURCE)

    def test_screenshot_labels_get_a_running_sequence(self):
        app = make_bitwalk()
        app.adb = MagicMock()
        app.out_dir = Path("unused")
        labels: list[str] = []
        shot = SimpleNamespace(foreground=Foreground(SOURCE, "Main"))
        with patch(
            "reward_collector.apps.base.capture",
            side_effect=lambda adb, out, label, *a, **k: labels.append(label) or shot,
        ):
            app.capture("ad_00")
            app.capture("ad_00")
            app.capture("popup_0")
        self.assertEqual(labels, ["001_ad_00", "002_ad_00", "003_popup_0"])


class AttemptKeyTest(unittest.TestCase):
    def test_ocr_jitter_and_tail_misread_share_a_key(self):
        a = Target("收 看 廣 告 影 片 , 獲 得 5 倍 的 BTC", Bounds(100, 1640, 746, 1696), 70, "ocr")
        b = Target("收 看 廣 告 影 片 , 獲 得 5 倍 的 BTO", Bounds(104, 1634, 748, 1690), 70, "ocr")
        self.assertEqual(BaseApp._attempt_key(a), BaseApp._attempt_key(b))

    def test_different_buttons_keep_different_keys(self):
        a = Target("領 取", Bounds(900, 700, 1000, 760), 100, "ocr")
        b = Target("領 取", Bounds(900, 1300, 1000, 1360), 100, "ocr")
        self.assertNotEqual(BaseApp._attempt_key(a), BaseApp._attempt_key(b))


class DialogConfirmTest(unittest.TestCase):
    def test_reward_dialog_confirm_is_found(self):
        app = make_bitwalk()
        snapshot = snap(TABS + [("恭 喜 獲 得 獎 勵", 360, 1100, 860, 1160), ("確 定", 520, 1500, 700, 1560)])
        self.assertTrue(app._looks_like_dialog(snapshot))
        confirm = app._find_dialog_confirm(snapshot)
        self.assertIsNotNone(confirm)
        self.assertEqual(confirm.center, (610, 1530))

    def test_status_label_on_main_page_is_not_a_dialog(self):
        # "已領取" is a status label next to tasks; with the tab bar visible it must
        # not turn the next task's 領取 button into a "confirm".
        app = make_bitwalk()
        snapshot = snap(TABS + [("已 領 取", 300, 900, 450, 950), ("領 取", 900, 1000, 1050, 1060)])
        self.assertFalse(app._looks_like_dialog(snapshot))
        self.assertIsNone(app._find_dialog_confirm(snapshot))

    def test_long_or_store_buttons_are_not_confirm(self):
        app = make_bitwalk()
        snapshot = snap(
            TABS
            + [
                ("恭 喜 獲 得 獎 勵", 360, 1100, 860, 1160),
                ("繼 續 觀 看 下 一 則 廣 告 領 更 多", 200, 1400, 1000, 1460),
                ("繼 續 下 載", 400, 1600, 800, 1660),
            ]
        )
        self.assertIsNone(app._find_dialog_confirm(snapshot))

    def test_weak_word_counts_without_tab_bar(self):
        app = make_bitwalk()
        snapshot = snap([("簽 到 成 功", 400, 1100, 820, 1160), ("知 道 了", 500, 1450, 720, 1510)])
        self.assertTrue(app._looks_like_dialog(snapshot))
        self.assertIsNotNone(app._find_dialog_confirm(snapshot))


FIXTURES = Path(__file__).parent / "fixtures"


def fixture_snapshot(name, app_cls):
    from reward_collector.ocr import parse_ocr_json

    ocr = parse_ocr_json((FIXTURES / f"{name}.ocr.json").read_text(encoding="utf-8"))
    return Snapshot(FIXTURES / f"{name}.png", Foreground(app_cls.package, "Main"), ocr)


def make_app(app_cls):
    app = app_cls.__new__(app_cls)
    # Static test screens never raise BITWALK's mBTC: the balance check has its
    # own tests (test_balance_confirm).
    app.balance_pattern = None
    app.width, app.height = W, H
    app.logger = SimpleNamespace(event=lambda *a, **k: None, console=lambda *a, **k: None)
    app.control = Control(enabled=False)
    return app


class RealScreenTest(unittest.TestCase):
    def test_bitwalk_reward_dialog_close_is_confirmed(self):
        # "您獲得了BTC！" dialog over the BITWALK main screen; its 關閉 is the way out.
        snapshot = fixture_snapshot("app_bitwalk_reward_dialog", BitWalkApp)
        app = make_app(BitWalkApp)
        self.assertTrue(app._looks_like_dialog(snapshot))
        confirm = app._find_dialog_confirm(snapshot)
        self.assertIsNotNone(confirm)
        self.assertEqual(confirm.center, (610, 2172))

    def test_hahago_promo_chevron_is_not_next(self):
        from reward_collector.apps.hahago import HahagoApp

        snapshot = fixture_snapshot("app_hahago_promo", HahagoApp)
        app = make_app(HahagoApp)
        self.assertTrue(app._has_app_chrome(snapshot))
        self.assertEqual(app._find_next_targets(snapshot), [])


class Run131612Test(unittest.TestCase):
    """run_20261109_131612: tapped "x5 GET" 4 times and an offerwall title."""

    def test_ad_video_button_beats_get_stamp(self):
        snapshot = fixture_snapshot("app_bitwalk_get_stamp", BitWalkApp)
        target = make_app(BitWalkApp)._pick_reward(snapshot, {})
        self.assertIsNotNone(target)
        self.assertIn("收看廣告影片", target.text.replace(" ", ""))

    def test_offerwall_title_is_not_a_reward(self):
        snapshot = fixture_snapshot("app_bitwalk_earn_offerwall", BitWalkApp)
        target = make_app(BitWalkApp)._pick_reward(snapshot, {})
        self.assertIsNone(target, target and target.text)

    def test_no_effect_button_is_tapped_once_then_next_one(self):
        snapshot = fixture_snapshot("app_bitwalk_get_stamp", BitWalkApp)
        app = make_app(BitWalkApp)
        app.repeatable_rewards = False  # one pass; supply waits: test_phone_sync_settings
        app.collection_tabs = ("步行",)
        app.out_dir = Path("unused")
        app.adb = MagicMock()
        app.launch = lambda: True
        app.ensure_ready = lambda: None
        app.dismiss_popups = lambda: None
        app.open_tab = lambda tab: True
        app.capture = lambda label: snapshot  # nothing on screen ever changes
        with patch("reward_collector.apps.base.time.sleep", lambda *_: None):
            result = app.collect()
        taps = [call.args for call in app.adb.tap.call_args_list]
        self.assertEqual(len(taps), len(set(taps)), taps)  # each button at most once
        self.assertEqual(len(taps), 2, taps)  # 收看廣告影片, then GET; then nothing left
        self.assertIn("收看廣告影片", result.tapped[0].replace(" ", ""))

    def test_late_ad_is_not_marked_no_effect(self):
        snapshot = fixture_snapshot("app_bitwalk_get_stamp", BitWalkApp)
        ad = Snapshot(
            snapshot.image,
            Foreground(BitWalkApp.package, "com.vungle.ads.internal.ui.VungleActivity"),
            OcrResult(width=W, height=H, lines=[]),
        )
        app = make_app(BitWalkApp)
        app.repeatable_rewards = False  # one pass; supply waits: test_phone_sync_settings
        app.collection_tabs = ("步行",)
        app.out_dir = Path("unused")
        app.adb = MagicMock()
        app.launch = lambda: True
        app.ensure_ready = lambda: None
        app.dismiss_popups = lambda: None
        app.open_tab = lambda tab: True
        frames = iter([snapshot, snapshot, ad])  # collect, after (too early), recheck = ad
        app.capture = lambda label: next(frames, snapshot)
        handled = []
        app.handle_ad = lambda **kwargs: handled.append(1) or "ad_closed"
        with patch("reward_collector.apps.base.time.sleep", lambda *_: None):
            result = app.collect(max_rewards=1)
        self.assertEqual(handled, [1])
        self.assertEqual(result.ads_closed, 1)


class Run132246Test(unittest.TestCase):
    """run_20261109_132246: an ad inside jp.paddleinc.walk.MainActivity was not
    recognised ("29s left to be rewarded"), and the reward dialog stayed open."""

    def test_rewarded_countdown_banner_is_ad_evidence(self):
        snapshot = fixture_snapshot("ad_inapp_rewarded", BitWalkApp)
        snapshot.foreground = Foreground(BitWalkApp.package, "jp.paddleinc.walk.MainActivity")
        self.assertEqual(make_app(BitWalkApp)._ad_evidence(snapshot), (True, "hard_ad_marker"))

    def test_spaced_chinese_hard_marker_matches(self):
        snapshot = snap([("廣 告 剩 餘 15 秒", 700, 150, 1150, 200)])
        self.assertTrue(make_app(BitWalkApp)._ad_evidence(snapshot)[0])

    def test_watch_button_then_no_tab_bar_is_assumed_ad(self):
        # Even with no readable marker at all, tapping 收看廣告影片 and losing the
        # tab bar means an ad is playing.
        app = make_app(BitWalkApp)
        app.adb = MagicMock()
        blank = snap([("你 就 衝 進 去 ?", 200, 800, 900, 860)])
        app.capture = lambda label: blank
        calls = []
        app.handle_ad = lambda **kwargs: calls.append(kwargs) or "ad_ended"
        before = fixture_snapshot("app_bitwalk_get_stamp", BitWalkApp)
        with patch("reward_collector.apps.base.time.sleep", lambda *_: None):
            outcome = app.after_reward(before, "after", expect_ad=True)
        self.assertEqual(outcome, "ad_ended")
        self.assertEqual(calls, [{"assume_ad": True}])

    def test_non_ad_button_does_not_assume_ad(self):
        app = make_app(BitWalkApp)
        app.adb = MagicMock()
        app.capture = lambda label: snap([("你 就 衝 進 去 ?", 200, 800, 900, 860)])
        app.handle_ad = lambda **kwargs: self.fail("handle_ad must not run")
        before = fixture_snapshot("app_bitwalk_get_stamp", BitWalkApp)
        with patch("reward_collector.apps.base.time.sleep", lambda *_: None):
            self.assertNotIn(app.after_reward(before, "after", expect_ad=False), ("ad_ended", "ad_closed"))

    def test_reward_dialog_after_ad_is_closed(self):
        dialog = fixture_snapshot("app_bitwalk_reward_dialog2", BitWalkApp)
        home = fixture_snapshot("app_bitwalk_get_stamp", BitWalkApp)
        app = make_app(BitWalkApp)
        app.adb = MagicMock()
        frames = iter([dialog])
        app.capture = lambda label: next(frames, home)
        with patch("reward_collector.apps.base.time.sleep", lambda *_: None):
            app._after_ad_cleanup()
        self.assertEqual([call.args for call in app.adb.tap.call_args_list], [(610, 2172)])


class LiveAdActivityTest(unittest.TestCase):
    def test_sdk_activities_seen_live_are_ads(self):
        app = make_app(BitWalkApp)
        for activity in (
            "com.mbridge.msdk.config.activity.MBRewardVideoActivity",
            "com.moloco.sdk.xenoss.sdkdevkit.android.adrenderer.internal.templates.renderer.fullscreen.FullscreenWebviewActivity",
        ):
            snapshot = snap(TABS)
            snapshot.foreground = Foreground(BitWalkApp.package, activity)
            self.assertEqual(app._ad_evidence(snapshot), (True, "ad_activity"), activity)


class StopAfterTest(unittest.TestCase):
    def _app(self, outcomes):
        snapshot = fixture_snapshot("app_bitwalk_get_stamp", BitWalkApp)
        app = make_app(BitWalkApp)
        app.repeatable_rewards = False  # one pass; supply waits: test_phone_sync_settings
        app.collection_tabs = ("步行",)
        app.out_dir = Path("unused")
        app.adb = MagicMock()
        app.launch = lambda: True
        app.ensure_ready = lambda: None
        app.dismiss_popups = lambda: None
        app.open_tab = lambda tab: True
        app.capture = lambda label: snapshot
        queue = list(outcomes)
        app.after_reward = lambda before, label, expect_ad=False: queue.pop(0) if queue else "no_change"
        return app

    def test_stops_after_target_rewards(self):
        app = self._app(["ad_ended"] * 10)
        with patch("reward_collector.apps.base.time.sleep", lambda *_: None):
            result = app.collect(stop_after=3)
        self.assertEqual(result.rewards, 3)
        self.assertEqual(app.adb.tap.call_count, 3)

    def test_timeouts_and_no_effect_do_not_count(self):
        app = self._app(["ad_timeout", "ad_ended", "ad_timeout", "ad_closed"])
        with patch("reward_collector.apps.base.time.sleep", lambda *_: None):
            result = app.collect(stop_after=2)
        self.assertEqual(result.rewards, 2)
        self.assertEqual(app.adb.tap.call_count, 4)

    def test_run_stops_before_next_app(self):
        class RewardApp(OkApp):
            def collect(self, dry_run=False, max_rewards=None, stop_after=None):
                calls.append(stop_after)
                return CollectResult(app=self.key, package=self.package, rewards=stop_after or 2)

        calls: list = []
        logger = FakeLogger()
        args = run_args()
        args.stop_after = 5
        with patch("reward_collector.cli.resolve_apps", return_value=[RewardApp, RewardApp]), patch(
            "reward_collector.cli.connect", return_value=(object(), SimpleNamespace(serial="device-1"))
        ), patch("reward_collector.cli.make_run_log", return_value=logger):
            cmd_run(args)
        self.assertEqual(calls, [5])  # first app got all 5, second app never started
        self.assertEqual(logger.summary.call_args[0][0]["total_rewards"], 5)


class FakeLogger:
    def __init__(self):
        self.root = "runtime-test"
        self.summary = MagicMock()
        self.event = MagicMock()


class CrashingApp:
    key = "crash"
    name = "CRASH"
    package = "com.example.crash"

    def __init__(self, adb, logger, control=None):
        pass

    def collect(self, dry_run=False, max_rewards=None, stop_after=None):
        raise RuntimeError("boom")


class OkApp:
    key = "ok"
    name = "OK"
    package = "com.example.ok"

    def __init__(self, adb, logger, control=None):
        pass

    def collect(self, dry_run=False, max_rewards=None, stop_after=None):
        return CollectResult(app=self.key, package=self.package, tapped=["領取"])


class InterruptedApp(OkApp):
    def collect(self, dry_run=False, max_rewards=None, stop_after=None):
        raise KeyboardInterrupt


def run_args():
    return SimpleNamespace(
        apps="all", serial=None, connection="auto", out=None, quiet=True,
        max_rewards=None, dry_run=False, no_notify=True, no_controls=True,
    )


class RunSummaryTest(unittest.TestCase):
    def _run(self, apps):
        logger = FakeLogger()
        with patch("reward_collector.cli.resolve_apps", return_value=apps), patch(
            "reward_collector.cli.connect", return_value=(object(), SimpleNamespace(serial="device-1"))
        ), patch("reward_collector.cli.make_run_log", return_value=logger):
            try:
                code = cmd_run(run_args())
            except KeyboardInterrupt:
                code = "interrupted"
        return logger, code

    def test_unexpected_error_is_recorded_and_next_app_runs(self):
        logger, code = self._run([CrashingApp, OkApp])
        self.assertEqual(code, 2)
        payload = logger.summary.call_args[0][0]
        self.assertEqual([item["app"] for item in payload["apps"]], ["crash", "ok"])
        self.assertIn("boom", payload["apps"][0]["errors"][0])
        self.assertTrue(any(call.args[0] == "app_crash" for call in logger.event.call_args_list))

    def test_ctrl_c_still_writes_summary(self):
        logger, code = self._run([OkApp, InterruptedApp])
        self.assertEqual(code, "interrupted")
        payload = logger.summary.call_args[0][0]
        self.assertTrue(payload["interrupted"])
        self.assertEqual([item["app"] for item in payload["apps"]], ["ok"])


class SymbolCloseTest(unittest.TestCase):
    def test_x_letter_mid_screen_is_not_close(self):
        result = score_close("X", bounds=Bounds(560, 1300, 620, 1360), screen_width=W, screen_height=H)
        self.assertFalse(result.matched)

    def test_x_symbol_in_corner_still_matches(self):
        result = score_close("×", bounds=Bounds(1100, 150, 1160, 210), screen_width=W, screen_height=H)
        self.assertTrue(result.matched)


class LockScreenTest(unittest.TestCase):
    def test_dump_parsing(self):
        self.assertFalse(keyguard_locked_from_dump("mDreamingLockscreen=false\n    isKeyguardShowing=false\n"))
        self.assertTrue(keyguard_locked_from_dump("mDreamingLockscreen=false\n    isKeyguardShowing=true\n"))
        self.assertFalse(
            keyguard_locked_from_dump("mKeyguardOccluded=true\n    isKeyguardShowing=true\n")
        )

    def test_wake_raises_when_still_locked(self):
        adb = Adb.__new__(Adb)
        adb.shell = lambda *args, **kwargs: ""
        adb.is_screen_on = MagicMock(return_value=True)
        adb.is_keyguard_locked = MagicMock(return_value=True)
        adb.screen_size = MagicMock(return_value=(W, H))
        with patch("reward_collector.adb.time.sleep", lambda *_: None):
            with self.assertRaises(AdbError) as ctx:
                adb.wake()
        self.assertIn("解鎖", str(ctx.exception))


if __name__ == "__main__":
    unittest.main()
