"""Wireless debugging when mDNS finds nothing (2026-11-12): a laptop hotspot
(192.168.137.x) gave no mDNS results, so the script failed with "no online
device" although `adb connect 192.168.137.219:5555` worked."""
from __future__ import annotations

import tempfile
import unittest
from pathlib import Path

from reward_collector.adb import Adb, AdbError, DeviceInfo, load_known_endpoints, remember_endpoint


class KnownEndpointFileTest(unittest.TestCase):
    def test_remember_keeps_most_recent_first_and_dedupes(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "known_devices.json"
            remember_endpoint(path, "192.168.137.219:5555")
            remember_endpoint(path, "192.168.1.50:41235")
            remember_endpoint(path, "192.168.137.219:5555")
            self.assertEqual(load_known_endpoints(path), ["192.168.137.219:5555", "192.168.1.50:41235"])

    def test_only_ip_port_is_stored(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "known_devices.json"
            remember_endpoint(path, "adb-797XJBXSGICEEIKZ-abc._adb-tls-connect._tcp")
            remember_endpoint(path, "797XJBXSGICEEIKZ")  # USB serial
            self.assertEqual(load_known_endpoints(path), [])

    def test_missing_or_broken_file(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "known_devices.json"
            self.assertEqual(load_known_endpoints(path), [])
            path.write_text("not json", encoding="utf-8")
            self.assertEqual(load_known_endpoints(path), [])


class FakeAdb(Adb):
    """adb with no mDNS results; `adb connect` brings the phone online."""

    def __init__(self, known: Path, reachable: set[str]):
        self.path = "adb"
        self.serial = None
        self.reconnect_handler = None
        self.known_path = known
        self.reachable = reachable
        self.online: list[str] = []
        self.connect_calls: list[str] = []

    def devices(self):
        return [DeviceInfo(serial=s, state="device", model="2311DRK48G") for s in self.online]

    def mdns_services(self):
        return []

    def connect(self, target):
        self.connect_calls.append(target)
        if target in self.reachable:
            self.online = [target]
            return f"connected to {target}"
        return f"cannot connect to {target}: No connection could be made (10061)"


class PickDeviceTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.known = Path(self.tmp.name) / "known_devices.json"

    def test_remembered_address_is_used_when_mdns_finds_nothing(self):
        remember_endpoint(self.known, "192.168.137.219:5555")
        adb = FakeAdb(self.known, {"192.168.137.219:5555"})
        import reward_collector.adb as adb_module

        saved = adb_module.time.sleep
        adb_module.time.sleep = lambda *_: None
        try:
            device = adb.pick_device(connection="auto")
        finally:
            adb_module.time.sleep = saved
        self.assertEqual(device.serial, "192.168.137.219:5555")
        self.assertEqual(adb.serial, "192.168.137.219:5555")

    def test_successful_wireless_device_is_remembered(self):
        adb = FakeAdb(self.known, set())
        adb.online = ["192.168.137.219:5555"]
        adb.pick_device(connection="auto")
        self.assertEqual(load_known_endpoints(self.known), ["192.168.137.219:5555"])

    def test_usb_mode_does_not_try_wireless(self):
        remember_endpoint(self.known, "192.168.137.219:5555")
        adb = FakeAdb(self.known, {"192.168.137.219:5555"})
        with self.assertRaises(AdbError):
            adb.pick_device(connection="usb")
        self.assertEqual(adb.connect_calls, [])

    def test_unreachable_address_still_fails_clearly(self):
        remember_endpoint(self.known, "192.168.137.219:5555")
        adb = FakeAdb(self.known, set())
        import reward_collector.adb as adb_module

        saved = adb_module.time.sleep
        adb_module.time.sleep = lambda *_: None
        try:
            with self.assertRaises(AdbError):
                adb.pick_device(connection="auto")
        finally:
            adb_module.time.sleep = saved
        self.assertEqual(adb.connect_calls, ["192.168.137.219:5555"])


if __name__ == "__main__":
    unittest.main()
