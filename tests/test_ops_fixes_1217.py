"""Regression tests for 2026-12-17 CLI / GUI / Control / RunLog / Schedule / Report fixes."""
from __future__ import annotations

import io
import json
import os
import queue
import subprocess
import sys
import tempfile
import threading
import time
import unittest
from datetime import date
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import MagicMock, patch

from reward_collector import cli, gui, notify, paths, report, runlog, schedule, theme
from reward_collector.adb import AdbError
from reward_collector.control import Control
from reward_collector.guard_coexist import guard_collecting, recently_collected
from reward_collector.screen_dim import ScreenDimmer


class ControlFixesTest(unittest.TestCase):
    def test_concurrent_pause_resume_never_leaves_paused_without_reason(self):
        control = Control(enabled=False)
        anomalies: list[str] = []
        stop_flag = threading.Event()

        def pauser():
            for i in range(300):
                control.pause(f"touch_{i}")

        def resumer():
            for i in range(300):
                control.resume(f"auto_{i}")

        def observer():
            while not stop_flag.is_set():
                with control._lock:
                    if control._paused.is_set() and control._pause_reason is None:
                        anomalies.append("paused_without_reason")

        t1 = threading.Thread(target=pauser)
        t2 = threading.Thread(target=resumer)
        t3 = threading.Thread(target=observer)
        t3.start()
        t1.start()
        t2.start()
        t1.join(timeout=5)
        t2.join(timeout=5)
        stop_flag.set()
        t3.join(timeout=5)
        self.assertEqual(anomalies, [])

    def test_close_joins_spawned_threads(self):
        control = Control(enabled=False)
        finished = threading.Event()

        def bg():
            while not control._closed.is_set():
                time.sleep(0.02)
            finished.set()

        control._spawn(bg, "test-bg")
        control.close()
        self.assertTrue(finished.is_set())
        self.assertFalse(control._threads[0].is_alive())


class RunLogFixesTest(unittest.TestCase):
    def test_event_concurrent_writes_and_error_degradation(self):
        with tempfile.TemporaryDirectory() as tmp:
            log = runlog.RunLog(Path(tmp), quiet=True)
            errors: list[Exception] = []

            def writer(tid: int):
                try:
                    for i in range(40):
                        log.event("tick", tid=tid, seq=i)
                except Exception as exc:  # noqa: BLE001
                    errors.append(exc)

            threads = [threading.Thread(target=writer, args=(i,)) for i in range(5)]
            for t in threads:
                t.start()
            for t in threads:
                t.join(timeout=5)
            self.assertEqual(errors, [])
            lines = log.events_path.read_text(encoding="utf-8").splitlines()
            self.assertEqual(len(lines), 200)
            for line in lines:
                parsed = json.loads(line)
                self.assertEqual(parsed["event"], "tick")

            # Writing failure must degrade gracefully without raising.
            with patch.object(Path, "open", side_effect=PermissionError("locked")):
                log.event("after_lock", ok=False)

    def test_start_console_log_is_idempotent(self):
        with tempfile.TemporaryDirectory() as tmp:
            log = runlog.RunLog(Path(tmp), quiet=True)
            buf_out = io.StringIO()
            buf_err = io.StringIO()
            with patch.object(sys, "stdout", buf_out), patch.object(sys, "stderr", buf_err):
                p1 = log.start_console_log()
                first_stdout = sys.stdout
                p2 = log.start_console_log()
                self.assertEqual(p1, p2)
                self.assertIs(sys.stdout, first_stdout)
                log.stop_console_log()
                self.assertIs(sys.stdout, buf_out)
                self.assertIs(sys.stderr, buf_err)

    def test_prune_old_runs_always_keeps_newest_even_when_all_expired(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            now = 1_700_000_000.0
            old1 = root / "run_20200101_000001"
            old2 = root / "run_20200102_000001"
            for folder, age_days in ((old1, 30), (old2, 20)):
                folder.mkdir()
                (folder / "a.txt").write_text("hello", encoding="utf-8")
                ts = now - age_days * 86400
                os.utime(folder, (ts, ts))
            removed, _ = runlog.prune_old_runs(root, days=7, now=now)
            self.assertEqual(removed, 1)
            self.assertFalse(old1.exists())
            self.assertTrue(old2.exists())


class GuardCoexistFixesTest(unittest.TestCase):
    def test_guard_collecting_uses_phone_clock_and_rejects_future_skew(self):
        class PhoneClockAdb:
            def __init__(self, phone_now: int, mtime: int):
                self.phone_now = phone_now
                self.mtime = mtime

            def shell(self, *args, timeout=30):
                if args[:2] == ("ls", "-1t"):
                    return "run_20261217_090000\n"
                if args[0] == "ls":
                    raise RuntimeError("no summary")
                if args[0] == "stat":
                    return f"{self.mtime}\n"
                if args[:2] == ("date", "+%s"):
                    return f"{self.phone_now}\n"
                raise AssertionError(args)

        # Phone clock is 1000s ahead of PC clock, but mtime is 300s older than phone clock -> NOT collecting.
        self.assertFalse(guard_collecting(PhoneClockAdb(phone_now=2_000_000, mtime=1_999_700)))
        # Phone clock delta is 30s -> collecting.
        self.assertTrue(guard_collecting(PhoneClockAdb(phone_now=2_000_000, mtime=1_999_970)))
        # mtime > phone_now + 5 (delta < -5) -> NOT collecting.
        self.assertFalse(guard_collecting(PhoneClockAdb(phone_now=2_000_000, mtime=2_000_030)))
        # Small negative jitter (-3s) is tolerated.
        self.assertTrue(guard_collecting(PhoneClockAdb(phone_now=2_000_000, mtime=2_000_003)))

    def test_recently_collected_ignores_errors_and_aborted_zero_reward_runs(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            now = time.time()

            def write_summary(name: str, payload: dict):
                folder = root / name
                folder.mkdir()
                p = folder / "summary.json"
                p.write_text(json.dumps(payload), encoding="utf-8")
                os.utime(p, (now - 60, now - 60))

            write_summary("run_err", {"mode": "run", "apps": [{"app": "bitwalk", "rewards": 0, "errors": ["adb fail"]}]})
            write_summary(
                "run_abort",
                {"mode": "run", "interrupted": True, "apps": [{"app": "hahago", "rewards": 0, "errors": []}]},
            )
            write_summary(
                "run_partial",
                {"mode": "run", "stopped": True, "apps": [{"app": "ahealth", "rewards": 2, "errors": []}]},
            )
            self.assertFalse(recently_collected(root, "bitwalk", now))
            self.assertFalse(recently_collected(root, "hahago", now))
            self.assertTrue(recently_collected(root, "ahealth", now))


class ScheduleFixesTest(unittest.TestCase):
    def test_script_text_utf8_percent_escape_custom_apps_and_frozen(self):
        root = Path(r"C:\Users\測試%USER%\collector")
        with patch("reward_collector.schedule.is_frozen", return_value=False):
            text = schedule.script_text(root, "bitwalk,custom_1", False)
        self.assertIn("chcp 65001 >nul", text)
        self.assertIn("%%USER%%", text)
        self.assertIn("bitwalk,custom_1", text)
        self.assertIn('call "C:\\Users\\測試%%USER%%\\collector\\run.bat"', text)

        with patch("reward_collector.schedule.is_frozen", return_value=True):
            frozen_text = schedule.script_text(root, "custom_2", True)
        self.assertIn("RewardCollector.exe", frozen_text)
        self.assertNotIn("run.bat", frozen_text)
        self.assertIn("--telegram", frozen_text)

    def test_rejects_empty_app_items_and_unsafe_paths(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            for bad_apps in ("", ",", "bitwalk,", ",bitwalk", "bitwalk,,hahago"):
                with self.assertRaises(ValueError, msg=bad_apps):
                    schedule.script_text(root, bad_apps, False)
            with self.assertRaises(ValueError):
                schedule.script_text(Path('C:\\bad"path'), "bitwalk", False)
            with self.assertRaises(ValueError):
                schedule.script_text(Path("C:\\bad\npath"), "bitwalk", False)

    def test_remove_cleans_cmd_even_when_schtasks_fails(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            folder = root / "schedules"
            folder.mkdir()
            script = folder / "PcRewardCollector_0830.cmd"
            script.write_text("@echo off\r\n", encoding="utf-8")

            def failing_runner(*args, **kwargs):
                raise subprocess.CalledProcessError(1, args[0])

            with self.assertRaises(subprocess.CalledProcessError):
                schedule.remove("08:30", root=root, runner=failing_runner)
            self.assertFalse(script.exists())


class ScreenDimAndCliFixesTest(unittest.TestCase):
    def test_restore_keeps_saved_on_failure_and_allows_retry(self):
        class FlakyAdb:
            def __init__(self):
                self.calls = 0
                self.fail_put = False

            def shell(self, *args, timeout=30):
                if args[1] == "get":
                    return "1\n" if args[3] == "screen_brightness_mode" else "120\n"
                self.calls += 1
                if self.fail_put:
                    raise RuntimeError("disconnected")
                return ""

        adb = FlakyAdb()
        dimmer = ScreenDimmer(adb)
        self.assertTrue(dimmer.dim())
        adb.fail_put = True
        dimmer.restore()
        self.assertIsNotNone(dimmer._saved)
        adb.fail_put = False
        dimmer.restore()
        self.assertIsNone(dimmer._saved)

    def test_scheduled_waits_interruptible_by_control_stopped(self):
        control = Control(enabled=False)
        control.stop("window")
        logger = SimpleNamespace(event=lambda *a, **k: None)
        adb = SimpleNamespace(is_keyguard_locked=lambda: True)
        monitor = SimpleNamespace(available=True, last_touch_at=time.monotonic())

        self.assertFalse(cli._wait_scheduled_unlock(adb, logger, control=control))
        with patch("reward_collector.guard_coexist.guard_collecting", return_value=True):
            self.assertFalse(cli._wait_guard_idle(adb, logger, True, control=control))
        self.assertFalse(cli._wait_phone_idle(monitor, logger, control=control))

    def test_interactive_menu_second_prompt_ctrl_c_returns_130(self):
        with patch("reward_collector.custom_apps.load", return_value=(set(), [])), patch(
            "builtins.input", side_effect=["1", KeyboardInterrupt()]
        ):
            self.assertEqual(cli.interactive_menu(), 130)

    def test_cmd_run_closes_external_control_on_connect_failure(self):
        with tempfile.TemporaryDirectory() as tmp:
            log = runlog.RunLog(Path(tmp) / "run_x", quiet=True)
            control = Control(enabled=False)
            args = cli.RunOptions(apps="bitwalk", quiet=True, no_notify=True, no_controls=True)
            with patch("reward_collector.cli.make_run_log", return_value=log), patch(
                "reward_collector.cli.connect", side_effect=AdbError("no device")
            ), patch.object(sys, "stdout", io.StringIO()), patch.object(sys, "stderr", io.StringIO()):
                with self.assertRaises(AdbError):
                    cli.cmd_run(args, control=control)
            self.assertTrue(control._closed.is_set())

    def test_cmd_run_wires_on_reconnected_when_supported(self):
        captured = {}

        def fake_make_reconnect(control, logger, known_model="", on_reconnected=None):
            captured["on_reconnected"] = on_reconnected
            return lambda adb: None

        class DummyMonitor:
            def __init__(self, adb, logger):
                self.unavailable_reason = "test"

            def start(self):
                return False

            def stop(self):
                pass

            def restart(self):
                return True

        class DummyApp:
            key = "dummy"
            name = "Dummy"
            package = "com.example.dummy"

            def __init__(self, adb, logger, control):
                pass

            def collect(self, **kwargs):
                return SimpleNamespace(
                    tapped=[], ads_closed=0, rewards=0, candidates=[], errors=[],
                    as_dict=lambda: {"app": "dummy", "rewards": 0, "tapped": [], "errors": []},
                )

        with tempfile.TemporaryDirectory() as tmp:
            log = runlog.RunLog(Path(tmp) / "run_x", quiet=True)
            adb = SimpleNamespace(reconnect_handler=None, is_keyguard_locked=lambda: False)
            device = SimpleNamespace(serial="dev1", model="M1")
            args = cli.RunOptions(apps="dummy", quiet=True, no_notify=True, no_window=True)
            with patch("reward_collector.cli.make_run_log", return_value=log), patch(
                "reward_collector.cli.connect", return_value=(adb, device)
            ), patch("reward_collector.cli.resolve_apps", return_value=[DummyApp]), patch(
                "reward_collector.guard_coexist.guard_collecting", return_value=False
            ), patch("reward_collector.touch_monitor.TouchMonitor", DummyMonitor), patch(
                "reward_collector.cli.make_reconnect_handler", fake_make_reconnect
            ), patch.object(sys, "stdout", io.StringIO()), patch.object(sys, "stderr", io.StringIO()):
                code = cli.cmd_run(args)
        self.assertEqual(code, 0)
        self.assertTrue(callable(captured.get("on_reconnected")))

    def test_run_options_fields_consistent_across_cli_and_gui(self):
        opts = gui.build_run_args(["bitwalk"], 5)
        self.assertIsInstance(opts, cli.RunOptions)
        for field in ("dim", "scheduled", "telegram", "stop_after", "keep_screenshots"):
            self.assertTrue(hasattr(opts, field), field)


class ReportFixesTest(unittest.TestCase):
    def test_send_telegram_no_hardcoded_path_timeout_60_and_stderr(self):
        with patch.dict(os.environ, {}, clear=True), patch.object(sys, "stdout", io.StringIO()) as out:
            self.assertEqual(report.send_telegram(Path("r.md")), 127)
            self.assertIn("RC_TELEGRAM_SCRIPT", out.getvalue())

        with tempfile.TemporaryDirectory() as tmp:
            script = Path(tmp) / "send.ps1"
            script.write_text("exit 1", encoding="utf-8")
            with patch("reward_collector.report.subprocess.run") as run_mock, patch.object(
                sys, "stdout", io.StringIO()
            ) as out:
                run_mock.return_value = SimpleNamespace(returncode=1, stderr=b"bad token")
                code = report.send_telegram(Path("r.md"), script=str(script))
            self.assertEqual(code, 1)
            self.assertEqual(run_mock.call_args.kwargs["timeout"], 60)
            self.assertIn("bad token", out.getvalue())

    def test_markdown_table_escapes_pipe_and_newline_and_custom_out(self):
        with tempfile.TemporaryDirectory() as tmp:
            custom_dir = Path(tmp) / "custom_out"
            custom_dir.mkdir()
            summary = {
                "mode": "run",
                "device": "abc",
                "total_rewards": 2,
                "apps": [
                    {
                        "app": "bit|walk",
                        "rewards": 2,
                        "tapped": ["a", "b"],
                        "ads_closed": 1,
                        "errors": ["err1|err2\nline2"],
                        "skipped_reason": None,
                    }
                ],
            }
            path = report.write_report(summary, custom_dir, date(2026, 12, 17))
            text = path.read_text(encoding="utf-8")
        self.assertIn(r"bit\|walk", text)
        self.assertIn(r"err1\|err2 line2", text)
        # Custom --out folder should still be included in today's totals.
        self.assertIn(r"| bit\|walk | 1 | 2 | 2 |", text)


class PathsThemeNotifyFixesTest(unittest.TestCase):
    def test_paths_frozen_writable_vs_readonly_fallback(self):
        with tempfile.TemporaryDirectory() as tmp:
            exe = Path(tmp) / "RewardCollector.exe"
            with patch.object(sys, "frozen", True, create=True), patch.object(
                sys, "executable", str(exe)
            ):
                self.assertEqual(paths.app_root(), Path(tmp).resolve())
                with patch("reward_collector.paths._is_writable_dir", return_value=False), patch.dict(
                    os.environ, {"LOCALAPPDATA": str(Path(tmp) / "LocalAppData")}
                ):
                    self.assertEqual(paths.app_root(), Path(tmp) / "LocalAppData" / "RewardCollector")

    def test_theme_icon_uses_resource_root_with_fallback(self):
        with tempfile.TemporaryDirectory() as tmp:
            ico_dir = Path(tmp) / "reward_collector" / "assets" / "icon"
            ico_dir.mkdir(parents=True)
            (ico_dir / "app.ico").write_bytes(b"ico")
            with patch("reward_collector.theme.resource_root", return_value=Path(tmp)):
                self.assertEqual(theme._resolve_icon_dir(), ico_dir)
            with patch("reward_collector.theme.resource_root", return_value=Path(tmp) / "missing"):
                self.assertTrue(str(theme._resolve_icon_dir()).endswith(str(Path("assets") / "icon")))

    def test_notify_never_passes_empty_strings(self):
        with patch("reward_collector.notify.platform.system", return_value="Windows"), patch.object(
            Path, "exists", return_value=True
        ), patch("reward_collector.notify.shutil.which", return_value="powershell.exe"), patch(
            "reward_collector.notify.subprocess.run"
        ) as run_mock:
            run_mock.return_value = SimpleNamespace(returncode=0, stderr=b"")
            ok = notify.notify("   ", "")
        self.assertTrue(ok)
        cmd = run_mock.call_args.args[0]
        title_val = cmd[cmd.index("-Title") + 1]
        msg_val = cmd[cmd.index("-Message") + 1]
        self.assertTrue(title_val.strip())
        self.assertTrue(msg_val.strip())


class GuiFixesTest(unittest.TestCase):
    def test_stream_tee_attaches_console_log_without_replacing_sys_stdout(self):
        console = io.StringIO()
        sink: queue.Queue = queue.Queue()
        tee_out = gui.StreamTee(console, sink)
        tee_err = gui.StreamTee(console, sink)
        with tempfile.TemporaryDirectory() as tmp:
            log = runlog.RunLog(Path(tmp), quiet=True)
            with patch.object(sys, "stdout", tee_out), patch.object(sys, "stderr", tee_err):
                path = log.start_console_log()
                self.assertIs(sys.stdout, tee_out)
                self.assertIs(sys.stderr, tee_err)
                print("hello gui")
                log.stop_console_log()
                self.assertIs(sys.stdout, tee_out)
            content = path.read_text(encoding="utf-8")
        self.assertIn("hello gui", content)

    def test_doctor_mutex_and_structured_progress_and_control_close(self):
        try:
            import tkinter as tk

            root = tk.Tk()
        except Exception as exc:  # noqa: BLE001
            self.skipTest(f"Tk not available: {exc}")
        root.withdraw()
        self.addCleanup(root.destroy)
        with tempfile.TemporaryDirectory() as tmp:
            with patch("reward_collector.gui.app_root", return_value=Path(tmp)), patch.object(
                gui.RewardGui, "refresh_device", lambda self: None
            ):
                w = gui.RewardGui(root)
            w.refresh_device = lambda: None

            # 1. Doctor disables start_btn while running.
            gate = threading.Event()
            started = threading.Event()

            def slow_doctor(_args):
                started.set()
                gate.wait(timeout=3)
                return 0

            with patch("reward_collector.gui.cmd_doctor", slow_doctor):
                w.run_doctor()
                self.assertTrue(started.wait(timeout=2))
                root.update()
                self.assertEqual(str(w.start_btn["state"]), "disabled")
                self.assertEqual(str(w.doctor_btn["state"]), "disabled")
                gate.set()
                end = time.monotonic() + 3
                while time.monotonic() < end and w.doctor_running:
                    root.update()
                    time.sleep(0.02)
                self.assertFalse(w.doctor_running)
                self.assertEqual(str(w.start_btn["state"]), "normal")

            # 2. Structured progress callback updates rewards and worker failure still closes control.
            ctrl = Control(enabled=False)
            with patch("reward_collector.gui.cmd_run", side_effect=RuntimeError("boom")):
                w._run_worker(cli.RunOptions(apps="bitwalk"), ctrl)
            self.assertTrue(ctrl._closed.is_set())

            w.rewards = 0
            w.app_rewards = {}
            w._structured_progress = False
            w._on_progress_event("reward_collected", {"app": "bitwalk", "count": 3})
            w._on_progress_event("reward_collected", {"app": "hahago", "count": 2})
            w._poll()
            self.assertEqual(w.rewards, 5)


if __name__ == "__main__":
    unittest.main()
