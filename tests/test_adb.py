import unittest

from reward_collector.adb import connection_kind, parse_devices, parse_mdns_services


class AdbParsingTest(unittest.TestCase):
    def test_parse_devices(self):
        output = """List of devices attached
adb-123._adb-tls-connect._tcp device product:duchamp model:2311DRK48G transport_id:12
emulator-5554 offline transport_id:3
"""
        devices = parse_devices(output)
        self.assertEqual(len(devices), 2)
        self.assertEqual(devices[0].serial, "adb-123._adb-tls-connect._tcp")
        self.assertTrue(devices[0].online)
        self.assertEqual(devices[0].model, "2311DRK48G")
        self.assertFalse(devices[1].online)

    def test_parse_mdns_services(self):
        output = """List of discovered mdns services
adb-123._adb-tls-connect._tcp 192.168.1.5:37000
adb-pair._adb-tls-pairing._tcp 192.168.1.5:37001
"""
        self.assertEqual(parse_mdns_services(output), ["192.168.1.5:37000"])

    def test_connection_kind(self):
        self.assertEqual(connection_kind("R58M123456"), "usb")
        self.assertEqual(connection_kind("192.168.1.5:5555"), "wireless")
        self.assertEqual(connection_kind("adb-123._adb-tls-connect._tcp"), "wireless")


if __name__ == "__main__":
    unittest.main()
