import unittest
from types import SimpleNamespace
from unittest.mock import MagicMock, patch

from reward_collector.adb import Adb, AdbError, DeviceInfo
from reward_collector.apps.base import BaseApp, CollectResult
from reward_collector.cli import cmd_scan, cmd_wireless


class FakeLogger:
    def __init__(self):
        self.root = "runtime-test"
        self.summary = MagicMock()
        self.event = MagicMock()


class FailingApp:
    key = "failing"
    name = "FAILING"
    package = "com.example.failing"

    def __init__(self, adb, logger, control=None):
        pass

    def scan(self):
        raise AdbError("scan failed")


class PassingApp:
    key = "passing"
    name = "PASSING"
    package = "com.example.passing"

    def __init__(self, adb, logger, control=None):
        pass

    def scan(self):
        return CollectResult(app=self.key, package=self.package)


def scan_args():
    return SimpleNamespace(apps="all", serial=None, connection="auto", out=None, quiet=True)


class ScanExitCodeTest(unittest.TestCase):
    @patch("reward_collector.cli.resolve_apps", return_value=[FailingApp])
    @patch("reward_collector.cli.connect", return_value=(object(), SimpleNamespace(serial="device-1")))
    @patch("reward_collector.cli.make_run_log", return_value=FakeLogger())
    def test_scan_failure_returns_nonzero(self, _log, _connect, _apps):
        self.assertEqual(cmd_scan(scan_args()), 2)

    @patch("reward_collector.cli.resolve_apps", return_value=[PassingApp])
    @patch("reward_collector.cli.connect", return_value=(object(), SimpleNamespace(serial="device-1")))
    @patch("reward_collector.cli.make_run_log", return_value=FakeLogger())
    def test_scan_success_returns_zero(self, _log, _connect, _apps):
        self.assertEqual(cmd_scan(scan_args()), 0)


class WirelessSelectionTest(unittest.TestCase):
    @patch("reward_collector.cli.Adb")
    def test_multiple_usb_devices_require_serial(self, adb_cls):
        adb = adb_cls.return_value
        adb.devices.return_value = [
            DeviceInfo("usb-one", "device"),
            DeviceInfo("usb-two", "device"),
        ]
        self.assertEqual(cmd_wireless(SimpleNamespace(serial=None, port=5555)), 2)
        adb.tcpip.assert_not_called()


class BoundsSafetyTest(unittest.TestCase):
    def test_huge_parent_bounds_are_rejected(self):
        app = BaseApp.__new__(BaseApp)
        app.width, app.height = 1220, 2712
        self.assertFalse(app._valid_tap_bounds(SimpleNamespace(width=1220, height=2712, x1=0, y1=0, x2=1220, y2=2712, area=1220 * 2712)))
        self.assertTrue(app._valid_tap_bounds(SimpleNamespace(width=200, height=60, x1=100, y1=100, x2=300, y2=160, area=12000)))


class WakeSafetyTest(unittest.TestCase):
    def test_wake_dismisses_keyguard_then_swipes(self):
        adb = Adb.__new__(Adb)
        calls = []
        adb.shell = lambda *args, **kwargs: calls.append(args) or ""
        adb.is_screen_on = MagicMock(return_value=False)
        adb.is_keyguard_locked = MagicMock(side_effect=[True, True, False])
        adb.screen_size = MagicMock(return_value=(1220, 2712))
        adb.wake()
        self.assertIn(("input", "keyevent", "KEYCODE_WAKEUP"), calls)
        self.assertIn(("wm", "dismiss-keyguard"), calls)
        self.assertTrue(any(call[:2] == ("input", "swipe") for call in calls))


if __name__ == "__main__":
    unittest.main()
