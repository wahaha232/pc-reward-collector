"""Disconnects must not end a run (run_20261109_141534: paused 30 min, phone
dropped off Wi-Fi, run ended with "device ... not found" and reported 0 rewards
although 24 were collected)."""
from __future__ import annotations

import subprocess
import unittest
from types import SimpleNamespace
from unittest.mock import MagicMock, patch

from reward_collector.adb import Adb, AdbError, is_disconnect_error
from reward_collector.apps.base import CollectResult
from reward_collector.cli import cmd_run
from reward_collector.control import Control, RunStopped
from reward_collector.reconnect import find_same_device, make_reconnect_handler


def setUpModule():
    # Never send real mDNS queries from these fakes.
    patcher = patch("reward_collector.reconnect.query_mdns", return_value=[])
    patcher.start()
    unittest.addModuleCleanup(patcher.stop)


def proc(code=0, out=b"", err=b""):
    return subprocess.CompletedProcess(args=[], returncode=code, stdout=out, stderr=err)


def bare_adb(serial="192.168.137.219:5555"):
    adb = Adb.__new__(Adb)
    adb.path = "adb.exe"
    adb.serial = serial
    adb.reconnect_handler = None
    return adb


class DisconnectPatternTest(unittest.TestCase):
    def test_disconnect_messages(self):
        for text in (
            "adb.exe: device '192.168.137.219:5555' not found",
            "error: device offline",
            "adb: no devices/emulators found",
            "error: closed",
            "adb: protocol fault (couldn't read status): connection reset",
        ):
            self.assertTrue(is_disconnect_error(text), text)

    def test_command_errors_are_not_disconnects(self):
        for text in ("/system/bin/sh: foo: not found", "Error: Unknown option: -z", "Security exception"):
            self.assertFalse(is_disconnect_error(text), text)


class RunRetryTest(unittest.TestCase):
    def test_disconnect_calls_handler_then_retries(self):
        adb = bare_adb()
        calls = []
        adb.reconnect_handler = lambda a: calls.append("reconnect")
        results = [proc(1, err=b"adb.exe: device '192.168.137.219:5555' not found"), proc(0, out=b"ok")]
        with patch.object(Adb, "_exec", lambda self, args, timeout: results.pop(0)):
            self.assertEqual(adb.shell("echo"), "ok")
        self.assertEqual(calls, ["reconnect"])

    def test_without_handler_the_error_still_raises(self):
        adb = bare_adb()
        with patch.object(Adb, "_exec", lambda self, args, timeout: proc(1, err=b"error: device offline")):
            with self.assertRaises(AdbError):
                adb.shell("echo")

    def test_timeout_with_phone_gone_reconnects(self):
        adb = bare_adb()
        calls = []
        adb.reconnect_handler = lambda a: calls.append("reconnect")
        state = {"n": 0}

        def fake_exec(self, args, timeout):
            state["n"] += 1
            if state["n"] == 1:
                raise subprocess.TimeoutExpired(cmd="adb", timeout=timeout)
            return proc(0, out=b"done")

        with patch.object(Adb, "_exec", fake_exec), patch.object(Adb, "device_state", lambda self: "offline"):
            self.assertEqual(adb.shell("echo"), "done")
        self.assertEqual(calls, ["reconnect"])

    def test_connection_commands_are_not_wrapped(self):
        adb = bare_adb()
        adb.reconnect_handler = lambda a: self.fail("connect must not trigger reconnect")
        with patch.object(Adb, "_exec", lambda self, args, timeout: proc(1, err=b"failed to connect")):
            adb.connect("192.168.137.219:5555")


class FindDeviceTest(unittest.TestCase):
    def _adb(self, devices_output, mdns=b""):
        adb = bare_adb()
        connects = []

        def raw(args, timeout=15):
            if args[0] == "connect":
                connects.append(args[1])
                return proc(0)
            if args[0] == "mdns":
                return proc(0, out=mdns)
            if args[0] == "devices":
                return proc(0, out=devices_output)
            return proc(1)

        adb.raw = raw
        return adb, connects

    def test_same_serial_back_online(self):
        adb, connects = self._adb(b"List of devices attached\n192.168.137.219:5555 device model:2311DRK48G\n")
        self.assertEqual(find_same_device(adb), "192.168.137.219:5555")
        self.assertIn("192.168.137.219:5555", connects)

    def test_wireless_debugging_back_on_new_port(self):
        adb, _ = self._adb(b"List of devices attached\n192.168.137.219:41235 device model:2311DRK48G\n")
        self.assertEqual(find_same_device(adb), "192.168.137.219:41235")

    def test_same_model_over_usb_needs_hardware_id(self):
        # Review v0.4.3 P1-01: the model alone never identifies the phone.
        adb, _ = self._adb(b"List of devices attached\nABC123 device model:2311DRK48G\n")
        self.assertIsNone(find_same_device(adb, known_model="2311DRK48G"))

    def test_other_phone_is_not_taken(self):
        adb, _ = self._adb(b"List of devices attached\nXYZ device model:Pixel_8\n")
        self.assertIsNone(find_same_device(adb, known_model="2311DRK48G"))


class HandlerTest(unittest.TestCase):
    def test_waits_until_phone_is_back_then_checks_lock(self):
        adb = bare_adb()
        adb.wait_until_usable = MagicMock()
        answers = iter([None, None, "192.168.137.219:41235"])
        sleeps = []
        handler = make_reconnect_handler(Control(enabled=False), None, sleep=sleeps.append)
        with patch("reward_collector.reconnect.find_same_device", lambda a, m="", h="": next(answers)):
            handler(adb)
        self.assertEqual(adb.serial, "192.168.137.219:41235")
        self.assertEqual(len(sleeps), 2)
        adb.wait_until_usable.assert_called_once()

    def test_stop_while_waiting_ends_the_run(self):
        adb = bare_adb()
        control = Control(enabled=False)
        handler = make_reconnect_handler(control, None, sleep=lambda s: control.stop())
        with patch("reward_collector.reconnect.find_same_device", lambda a, m="", h="": None):
            with self.assertRaises(RunStopped):
                handler(adb)


class WaitUsableTest(unittest.TestCase):
    def test_waits_for_unlock_and_tells_the_user(self):
        adb = bare_adb()
        adb.shell = lambda *a, **k: ""
        adb.screen_size = lambda: (1220, 2712)
        adb.swipe = lambda *a, **k: None
        adb.is_screen_on = lambda: True
        locked = iter([True, True, True, True, True, False])
        adb.is_keyguard_locked = lambda: next(locked, False)
        messages = []
        checks = []
        with patch("reward_collector.adb.time.sleep", lambda *_: None):
            adb.wait_until_usable(lambda: checks.append(1), messages.append)
        self.assertTrue(any("解鎖" in m for m in messages[:1]), messages)
        self.assertIn("手機已解鎖，繼續執行", messages)
        self.assertGreaterEqual(len(checks), 2)


class PartialResultTest(unittest.TestCase):
    def _run(self, app_cls):
        logger = SimpleNamespace(root="runtime-test", summary=MagicMock(), event=MagicMock())
        args = SimpleNamespace(
            apps="bitwalk", serial=None, connection="auto", out=None, quiet=True,
            max_rewards=None, dry_run=False, no_notify=True, no_controls=True, stop_after=None,
        )
        with patch("reward_collector.cli.resolve_apps", return_value=[app_cls]), patch(
            "reward_collector.cli.connect", return_value=(object(), SimpleNamespace(serial="d1", model="m"))
        ), patch("reward_collector.cli.make_run_log", return_value=logger):
            cmd_run(args)
        return logger.summary.call_args[0][0]

    def test_error_keeps_collected_rewards(self):
        class Dropped:
            key, name, package = "bitwalk", "BITWALK", "jp.paddleinc.walk"

            def __init__(self, adb, logger, control=None):
                pass

            def collect(self, dry_run=False, max_rewards=None, stop_after=None):
                self.last_result = CollectResult(app=self.key, package=self.package, launched=True, rewards=24)
                raise AdbError("adb.exe: device '192.168.137.219:5555' not found")

        payload = self._run(Dropped)
        self.assertEqual(payload["apps"][0]["rewards"], 24)
        self.assertEqual(payload["total_rewards"], 24)
        self.assertIn("not found", payload["apps"][0]["errors"][0])

    def test_manual_stop_keeps_collected_rewards(self):
        class Stopped:
            key, name, package = "bitwalk", "BITWALK", "jp.paddleinc.walk"

            def __init__(self, adb, logger, control=None):
                pass

            def collect(self, dry_run=False, max_rewards=None, stop_after=None):
                self.last_result = CollectResult(app=self.key, package=self.package, launched=True, rewards=7)
                raise RunStopped("stopped by user")

        payload = self._run(Stopped)
        self.assertTrue(payload["stopped"])
        self.assertEqual(payload["apps"][0]["rewards"], 7)
        self.assertEqual(payload["total_rewards"], 7)


if __name__ == "__main__":
    unittest.main()
