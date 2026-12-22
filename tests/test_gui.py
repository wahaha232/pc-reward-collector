"""Window interface: settings, output tee, and a real (hidden) Tk window driven
through 開始 / 暫停 / 繼續 / 結束 with a fake collection."""
from __future__ import annotations

import io
import os
import queue
import sys
import tempfile
import threading
import time
import unittest
from pathlib import Path
from unittest.mock import patch

from reward_collector import gui
from reward_collector.cli import parse_reward_count
from reward_collector.control import Control, RunStopped


class FindOnlineDevicesTest(unittest.TestCase):
    """2026-12-22: wireless debugging on a new port; the GUI must fall back to
    pick_device (remembered addresses, then mDNS) like `run`/`doctor`."""

    class FakeAdb:
        def __init__(self, before, after, pick_error=None):
            from reward_collector.adb import DeviceInfo
            self.lists = [[DeviceInfo(s, "device") for s in before], [DeviceInfo(s, "device") for s in after]]
            self.pick_error, self.picked = pick_error, 0

        def devices(self):
            return self.lists[min(self.picked, 1)]

        def pick_device(self):
            self.picked += 1
            if self.pick_error:
                raise self.pick_error

    def test_already_online_skips_connecting(self):
        adb = self.FakeAdb(["192.168.137.219:42781"], [])
        self.assertEqual([d.serial for d in gui.find_online_devices(adb)], ["192.168.137.219:42781"])
        self.assertEqual(adb.picked, 0)

    def test_none_online_connects_via_pick_device(self):
        adb = self.FakeAdb([], ["192.168.137.219:42781"])
        self.assertEqual([d.serial for d in gui.find_online_devices(adb)], ["192.168.137.219:42781"])
        self.assertEqual(adb.picked, 1)

    def test_pick_device_error_still_lists(self):
        from reward_collector.adb import AdbError
        adb = self.FakeAdb([], [], pick_error=AdbError("no online device"))
        self.assertEqual(gui.find_online_devices(adb), [])


class RewardCountTest(unittest.TestCase):
    def test_empty_means_no_limit(self):
        for raw in ("", "  ", "0", "全部", "all"):
            self.assertIsNone(parse_reward_count(raw), raw)

    def test_number(self):
        self.assertEqual(parse_reward_count("10"), 10)
        self.assertEqual(parse_reward_count(" 50 "), 50)

    def test_invalid(self):
        for raw in ("abc", "-3", "1000", "3.5"):
            with self.assertRaises(ValueError, msg=raw):
                parse_reward_count(raw)


class HelpersTest(unittest.TestCase):
    def test_tee_writes_console_and_queue(self):
        console = io.StringIO()
        sink: queue.Queue = queue.Queue()
        tee = gui.StreamTee(console, sink)
        print("[BITWALK] 已收取獎勵 3", file=tee)
        self.assertIn("已收取獎勵 3", console.getvalue())
        self.assertIn("已收取獎勵 3", "".join(sink.get_nowait()[1] for _ in range(sink.qsize())))

    def test_build_run_args(self):
        args = gui.build_run_args(["bitwalk"], None)
        self.assertEqual(args.apps, "bitwalk")
        self.assertIsNone(args.stop_after)
        self.assertTrue(args.no_window)  # the main window replaces the floating one
        self.assertEqual(gui.build_run_args(["bitwalk", "hahago"], 10, "usb").stop_after, 10)
        with self.assertRaises(ValueError):
            gui.build_run_args([], None)
        with self.assertRaises(ValueError):
            gui.build_run_args(["bitwalk"], 0)

    def test_latest_screenshot_comes_from_capture_not_a_scan(self):
        from reward_collector import screen

        root = Path(tempfile.gettempdir()) / "run_x"
        shot = root / "bitwalk" / "002_b.png"
        with patch.object(Path, "rglob", side_effect=AssertionError("no folder scan")):
            screen._set_latest(shot)
            self.assertEqual(gui.find_latest_screenshot(root), shot)
            # A screenshot of another run is not shown.
            self.assertIsNone(gui.find_latest_screenshot(Path(tempfile.gettempdir()) / "run_y"))
        self.assertIsNone(gui.find_latest_screenshot(None))

    def test_reward_total_sums_apps(self):
        text = "[BITWALK] 已收取獎勵 4\n[BITWALK] 已收取獎勵 5\n[WALK EARN] 已收取獎勵 2/10\n"
        totals = {}
        for match in gui.REWARD_RE.finditer(text):
            totals[match.group(1)] = int(match.group(2))
        self.assertEqual(sum(totals.values()), 7)  # max() used to show 5

    def test_keep_screenshots_flag(self):
        self.assertFalse(gui.build_run_args(["bitwalk"], None).keep_screenshots)
        self.assertTrue(gui.build_run_args(["bitwalk"], None, keep_screenshots=True).keep_screenshots)

    def test_serial_flag(self):
        self.assertIsNone(gui.build_run_args(["bitwalk"], None).serial)
        self.assertEqual(
            gui.build_run_args(["bitwalk"], None, serial="192.168.68.106:5555").serial,
            "192.168.68.106:5555",
        )

    def test_format_elapsed(self):
        self.assertEqual(gui.format_elapsed(65), "01:05")
        self.assertEqual(gui.format_elapsed(3725), "1:02:05")


class WindowTest(unittest.TestCase):
    """Real Tk widgets (window hidden); the collection is a fake cmd_run."""

    def setUp(self):
        try:
            import tkinter as tk

            self.root = tk.Tk()
        except Exception as exc:  # noqa: BLE001
            self.skipTest(f"Tk not available: {exc}")
        self.root.withdraw()
        self.addCleanup(self.root.destroy)
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        patcher = patch("reward_collector.gui.app_root", return_value=Path(self.tmp.name))
        patcher.start()
        self.addCleanup(patcher.stop)
        with patch.object(gui.RewardGui, "refresh_device", lambda self: None):
            self.window = gui.RewardGui(self.root)
        self.window.refresh_device = lambda: None
        self.console = io.StringIO()
        self.saved = sys.stdout
        sys.stdout = gui.StreamTee(self.console, self.window.events)
        self.addCleanup(lambda: setattr(sys, "stdout", self.saved))

    def pump(self, seconds=0.3):
        end = time.monotonic() + seconds
        while time.monotonic() < end:
            self.root.update()
            time.sleep(0.02)

    def wait_for(self, predicate, timeout=5.0):
        end = time.monotonic() + timeout
        while time.monotonic() < end:
            self.root.update()
            if predicate():
                return True
            time.sleep(0.02)
        return False

    def test_idle_poll_does_not_reconfigure_widgets(self):
        # 2026-12-22: re-setting unchanged states every 200 ms made the idle EXE lag.
        self.window._update_buttons()
        calls = []
        original = self.window.start_btn.config
        self.window.start_btn.config = lambda *a, **k: (calls.append(k), original(*a, **k))
        self.window._update_buttons()
        self.window._update_buttons()
        self.assertEqual(calls, [])

    def test_start_pause_resume_end(self):
        seen = {}

        def fake_run(args, control=None, on_started=None):
            seen["args"] = args
            on_started(Path(self.tmp.name) / "run_x", type("D", (), {"serial": "192.168.137.219:5555", "model": "2311DRK48G"})())
            for n in range(1, 1000):
                control.checkpoint()  # pause blocks here, 結束 raises RunStopped
                print(f"[BITWALK] 已收取獎勵 {n}", flush=True)
                control.set_status(f"BITWALK：已收取 {n} 個獎勵")
                time.sleep(0.05)
            return 0

        w = self.window
        w.count_mode.set("limit")
        w._sync_count()
        w.count_var.set("25")
        with patch("reward_collector.gui.cmd_run", fake_run):
            self.assertEqual(str(w.start_btn["state"]), "normal")
            w.start()
            self.assertTrue(self.wait_for(lambda: w.rewards >= 2))
            self.assertEqual(seen["args"].stop_after, 25)
            self.assertEqual(seen["args"].apps, "bitwalk")
            self.assertEqual(str(w.start_btn["state"]), "disabled")
            self.assertEqual(str(w.pause_btn["state"]), "normal")
            self.assertEqual(str(w.resume_btn["state"]), "disabled")

            w.pause()
            self.assertTrue(self.wait_for(lambda: w.state_var.get() == "⏸ 已暫停"))
            frozen = w.rewards
            self.pump(0.4)
            self.assertLessEqual(w.rewards, frozen + 1)  # at most the line in flight
            self.assertEqual(str(w.resume_btn["state"]), "normal")
            self.assertEqual(str(w.pause_btn["state"]), "disabled")

            w.resume()
            self.assertTrue(self.wait_for(lambda: w.rewards >= frozen + 3))

            with patch("tkinter.messagebox.askyesno", return_value=True):
                w.stop()
            self.assertTrue(self.wait_for(lambda: not w.running))
            self.assertTrue(self.wait_for(lambda: w.state_var.get() == "已結束"))
        self.assertEqual(str(w.start_btn["state"]), "normal")
        # The same lines went to the CMD window and to the window log.
        self.assertIn("已收取獎勵 1", self.console.getvalue())
        self.assertIn("已收取獎勵 1", w.log.get("1.0", "end"))

    def test_end_needs_confirmation(self):
        def fake_run(args, control=None, on_started=None):
            while True:
                control.checkpoint()
                time.sleep(0.05)

        w = self.window
        with patch("reward_collector.gui.cmd_run", fake_run):
            w.start()
            self.assertTrue(self.wait_for(lambda: w.running))
            with patch("tkinter.messagebox.askyesno", return_value=False):
                w.stop()
            self.pump(0.3)
            self.assertTrue(w.running)
            with patch("tkinter.messagebox.askyesno", return_value=True):
                w.stop()
            self.assertTrue(self.wait_for(lambda: not w.running))

    def test_no_app_selected_warns(self):
        w = self.window
        for var in w.app_vars.values():
            var.set(False)
        with patch("tkinter.messagebox.showwarning") as warn:
            w.start()
        warn.assert_called_once()
        self.assertFalse(w.running)

    def test_multi_device_selector_passes_chosen_serial(self):
        from reward_collector.adb import DeviceInfo

        d1 = DeviceInfo(serial="192.168.68.106:5555", state="device", model="G8341")
        d2 = DeviceInfo(
            serial="adb-797XJBXSGICEEIKZ-Iu4Wzo._adb-tls-connect._tcp",
            state="device",
            model="2311DRK48G",
        )
        w = self.window
        w.events.put(("devices", [d1, d2]))
        self.assertTrue(self.wait_for(lambda: w.selected_serial() == d1.serial))
        self.assertEqual(str(w.device_combo["state"]), "readonly")
        self.assertEqual(len(w.device_combo["values"]), 2)

        # Pick the second phone and verify start() passes its serial.
        second_label = gui.format_device_label(d2)
        w.device_var.set(second_label)
        w._on_device_selected()
        self.assertEqual(w.selected_serial(), d2.serial)

        seen = {}

        def fake_run(args, control=None, on_started=None):
            seen["args"] = args
            if control is not None:
                control.close()
            return 0

        with patch("reward_collector.gui.cmd_run", fake_run):
            w.start()
            self.assertTrue(self.wait_for(lambda: not w.running))
        self.assertEqual(seen["args"].serial, d2.serial)

        # Re-applying the same device list preserves the previously chosen phone.
        w.events.put(("devices", [d1, d2]))
        self.pump(0.3)
        self.assertEqual(w.selected_serial(), d2.serial)


if __name__ == "__main__":
    unittest.main()
