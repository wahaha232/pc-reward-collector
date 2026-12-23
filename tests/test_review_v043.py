"""Safety fixes from the v0.4.3 code review (2026-12-19).

P1-01 reconnect never takes over a phone on the model alone.
P1-02 scheduled runs are cancelled when the touch monitor is unavailable or dies.
P1-03 a real touch after the screen was read makes its targets stale.
P3-01 unknown ActionGate actions are denied.
P3-02 a redirect BACK authorization is used up by one BACK.
"""
from __future__ import annotations

import subprocess
import unittest
from types import SimpleNamespace
from unittest.mock import MagicMock, patch

from reward_collector import cli
from reward_collector.action_gate import ALLOW, DENY, TAP, GatedAdb, decide
from reward_collector.adb import Adb, Foreground
from reward_collector.control import Control
from reward_collector.reconnect import find_same_device, make_reconnect_handler

TARGET = "jp.paddleinc.walk"
HW = "797XJBXSTEST0001"


def setUpModule():
    # Never send real mDNS queries from these fakes.
    patcher = patch("reward_collector.reconnect.query_mdns", return_value=[])
    patcher.start()
    unittest.addModuleCleanup(patcher.stop)


def proc(code=0, out=b""):
    return subprocess.CompletedProcess(args=[], returncode=code, stdout=out, stderr=b"")


def fake_adb(devices: bytes, hardware: dict[str, str], serial="192.168.137.219:5555"):
    adb = Adb.__new__(Adb)
    adb.path = "adb.exe"
    adb.serial = serial
    adb.reconnect_handler = None
    asked = []

    def raw(args, timeout=15):
        if args[0] == "connect":
            return proc(0)
        if args[0] == "mdns":
            return proc(0)
        if args[0] == "devices":
            return proc(0, out=devices)
        if args[0] == "-s" and args[2:] == ["shell", "getprop", "ro.serialno"]:
            asked.append(args[1])
            value = hardware.get(args[1])
            return proc(0, out=(value + "\n").encode()) if value is not None else proc(1)
        return proc(1)

    adb.raw = raw
    return adb, asked


class ReconnectIdentityTest(unittest.TestCase):
    HEADER = b"List of devices attached\n"

    def test_same_serial_needs_no_check(self):
        adb, asked = fake_adb(self.HEADER + b"192.168.137.219:5555 device model:2311DRK48G\n", {})
        self.assertEqual(find_same_device(adb, "2311DRK48G", HW), "192.168.137.219:5555")
        self.assertEqual(asked, [])

    def test_usb_with_matching_hardware_id(self):
        adb, _ = fake_adb(self.HEADER + b"797XJBXSTEST0001 device model:2311DRK48G\n", {"797XJBXSTEST0001": HW})
        self.assertEqual(find_same_device(adb, "2311DRK48G", HW), "797XJBXSTEST0001")

    def test_other_phone_of_same_model_is_not_taken(self):
        adb, _ = fake_adb(self.HEADER + b"OTHER0001 device model:2311DRK48G\n", {"OTHER0001": "OTHERHW"})
        self.assertIsNone(find_same_device(adb, "2311DRK48G", HW))

    def test_new_port_with_other_hardware_is_not_taken(self):
        adb, _ = fake_adb(self.HEADER + b"192.168.137.219:41235 device model:2311DRK48G\n",
                          {"192.168.137.219:41235": "OTHERHW"})
        self.assertIsNone(find_same_device(adb, "2311DRK48G", HW))

    def test_new_port_with_matching_hardware(self):
        adb, _ = fake_adb(self.HEADER + b"192.168.137.219:41235 device model:2311DRK48G\n",
                          {"192.168.137.219:41235": HW})
        self.assertEqual(find_same_device(adb, "2311DRK48G", HW), "192.168.137.219:41235")

    def test_unreadable_hardware_id_is_not_taken(self):
        adb, _ = fake_adb(self.HEADER + b"ABC123 device model:2311DRK48G\n", {})
        self.assertIsNone(find_same_device(adb, "2311DRK48G", HW))

    def test_original_phone_found_among_same_models(self):
        adb, _ = fake_adb(
            self.HEADER + b"OTHER0001 device model:2311DRK48G\n797XJBXSTEST0001 device model:2311DRK48G\n",
            {"OTHER0001": "OTHERHW", "797XJBXSTEST0001": HW},
        )
        self.assertEqual(find_same_device(adb, "2311DRK48G", HW), "797XJBXSTEST0001")

    def test_ambiguous_hardware_match_stops(self):
        adb, _ = fake_adb(
            self.HEADER + b"A1 device model:2311DRK48G\nB2 device model:2311DRK48G\n", {"A1": HW, "B2": HW}
        )
        self.assertIsNone(find_same_device(adb, "2311DRK48G", HW))

    def test_without_hardware_id_two_same_ip_ports_are_ambiguous(self):
        adb, _ = fake_adb(
            self.HEADER + b"192.168.137.219:41235 device model:X\n192.168.137.219:41300 device model:X\n", {}
        )
        self.assertIsNone(find_same_device(adb, "X"))

    def test_handler_passes_hardware_id(self):
        seen = []
        adb = Adb.__new__(Adb)
        adb.serial = "192.168.137.219:5555"
        adb.wait_until_usable = MagicMock()
        handler = make_reconnect_handler(Control(enabled=False), None, "M", sleep=lambda s: None, hardware_id=HW)

        def fake_find(a, model="", hardware_id=""):
            seen.append((model, hardware_id))
            return "192.168.137.219:5555"

        with patch("reward_collector.reconnect.find_same_device", fake_find):
            handler(adb)
        self.assertEqual(seen, [("M", HW)])


class ScheduledFailClosedTest(unittest.TestCase):
    def setUp(self):
        self.logger = SimpleNamespace(events=[])
        self.logger.event = lambda name, **k: self.logger.events.append(name)

    def test_unavailable_monitor_cancels(self):
        monitor = SimpleNamespace(available=False, last_touch_at=0.0, unavailable_reason="no_touch_device")
        self.assertFalse(cli._wait_phone_idle(monitor, self.logger))
        self.assertIn("scheduled_no_touch_check", self.logger.events)

    def test_missing_monitor_cancels(self):
        self.assertFalse(cli._wait_phone_idle(None, self.logger))

    def test_dead_process_cancels(self):
        monitor = SimpleNamespace(available=True, last_touch_at=0.0, _process=SimpleNamespace(poll=lambda: 1))
        self.assertFalse(cli._wait_phone_idle(monitor, self.logger))

    def test_monitor_dying_while_waiting_cancels(self):
        monitor = SimpleNamespace(available=True, last_touch_at=0.0)

        def die(seconds, control):
            monitor.available = False
            return True

        with patch("reward_collector.cli._sleep_interruptible", die):
            self.assertFalse(cli._wait_phone_idle(monitor, self.logger))
        self.assertIn("scheduled_touch_monitor_lost", self.logger.events)

    def test_quiet_phone_with_live_monitor_starts(self):
        monitor = SimpleNamespace(available=True, last_touch_at=0.0, _process=SimpleNamespace(poll=lambda: None))
        clock = iter([0.0, 0.0, cli.SCHEDULED_IDLE_SECONDS + 1])
        with patch("reward_collector.cli.time.monotonic", lambda: next(clock)), patch(
            "reward_collector.cli._sleep_interruptible", lambda s, c: True
        ):
            self.assertTrue(cli._wait_phone_idle(monitor, self.logger))

    def test_touch_monitor_alive(self):
        self.assertFalse(cli._touch_monitor_alive(SimpleNamespace(available=False)))
        self.assertTrue(cli._touch_monitor_alive(SimpleNamespace(available=True)))
        self.assertFalse(cli._touch_monitor_alive(SimpleNamespace(available=True, _process=SimpleNamespace(poll=lambda: 0))))


class RawAdb:
    def __init__(self, package=TARGET):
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


def gated(package=TARGET, touch=None):
    raw = RawAdb(package)
    events = []
    logger = SimpleNamespace(event=lambda name, **k: events.append((name, k)))
    holder = {"touch": touch}
    adb = GatedAdb(raw, TARGET, logger, "bitwalk", protected_surface=lambda p: False,
                   touch_source=lambda: holder["touch"])
    return raw, adb, events, holder


class TouchAfterReadTest(unittest.TestCase):
    def test_touch_after_screen_read_blocks_tap_swipe_back(self):
        touch = SimpleNamespace(available=True, last_touch_at=0.0)
        raw, adb, events, _ = gated(touch=touch)
        adb.mark_screen_read()
        touch.last_touch_at = adb.screen_read_at + 0.5  # user touched during OCR
        self.assertFalse(adb.tap(10, 20))
        self.assertFalse(adb.swipe(1, 2, 3, 4))
        adb.keyevent("BACK")
        self.assertEqual((raw.taps, raw.swipes, raw.keys), ([], [], []))
        self.assertTrue(all(k.get("decision") == "user_touch" for _, k in events))
        self.assertEqual(len(events), 3)

    def test_new_screen_read_clears_the_stale_state(self):
        touch = SimpleNamespace(available=True, last_touch_at=0.0)
        raw, adb, _, _ = gated(touch=touch)
        adb.mark_screen_read()
        touch.last_touch_at = adb.screen_read_at + 0.5
        self.assertFalse(adb.tap(10, 20))
        adb.screen_read_at = touch.last_touch_at + 5.0  # re-captured after the quiet period
        self.assertTrue(adb.tap(10, 20))
        self.assertEqual(raw.taps, [(10, 20)])

    def test_touch_before_read_does_not_block(self):
        touch = SimpleNamespace(available=True, last_touch_at=1.0)
        raw, adb, _, _ = gated(touch=touch)
        adb.mark_screen_read()
        self.assertTrue(adb.tap(5, 5))

    def test_without_monitor_or_read_taps_pass(self):
        raw, adb, _, holder = gated(touch=None)
        adb.mark_screen_read()
        self.assertTrue(adb.tap(1, 1))
        holder["touch"] = SimpleNamespace(available=False, last_touch_at=1e12)
        self.assertTrue(adb.tap(2, 2))
        raw2, adb2, _, _ = gated(touch=SimpleNamespace(available=True, last_touch_at=1e12))
        self.assertTrue(adb2.tap(3, 3))  # nothing read yet

    def test_app_capture_marks_screen_read(self):
        from reward_collector.apps import base

        self.assertIn("mark_screen_read", base.BaseApp.capture.__code__.co_consts)


class GatePolicyTest(unittest.TestCase):
    def test_unknown_action_denied(self):
        self.assertEqual(decide("swipe_typo", TARGET, TARGET), DENY)
        self.assertEqual(decide("", TARGET, TARGET), DENY)
        self.assertEqual(decide(TAP, TARGET, TARGET), ALLOW)

    def test_redirect_back_is_one_shot(self):
        raw, adb, events, _ = gated("com.android.vending")
        adb.authorize_back("com.android.vending")
        adb.keyevent("BACK")
        adb.keyevent("BACK")
        self.assertEqual(raw.keys, ["BACK"])
        self.assertEqual(events[-1][1].get("decision"), DENY)

    def test_reauthorize_allows_another_back(self):
        raw, adb, _, _ = gated("com.android.vending")
        adb.authorize_back("com.android.vending")
        adb.keyevent("BACK")
        adb.authorize_back("com.android.vending")
        adb.keyevent("BACK")
        self.assertEqual(raw.keys, ["BACK", "BACK"])

    def test_back_on_target_does_not_consume(self):
        raw, adb, _, _ = gated(TARGET)
        adb.authorize_back("com.android.vending")
        adb.keyevent("BACK")
        raw.package = "com.android.vending"
        adb.keyevent("BACK")
        self.assertEqual(raw.keys, ["BACK", "BACK"])


if __name__ == "__main__":
    unittest.main()
