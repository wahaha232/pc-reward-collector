"""Wireless debugging moved to a new port and adb's own mDNS saw nothing (2026-12-23)."""
import json
import socket
import struct
import subprocess
import tempfile
import threading
import unittest
from pathlib import Path
from unittest.mock import patch

from reward_collector import mdns
from reward_collector.adb import Adb
from reward_collector.reconnect import find_same_device


def answer(port=34023, service=b"\x10_adb-tls-connect"):
    """Same layout as the phone's real answer: PTR, then SRV/A using name pointers."""
    head = struct.pack(">6H", 0, 0x8400, 1, 1, 0, 2)
    question = service + b"\x04_tcp\x05local\x00" + struct.pack(">2H", 12, 0x8001)
    ptr = b"\xc0\x0c" + struct.pack(">2HIH", 12, 1, 10, 11) + b"\x08adb-TEST\xc0\x0c"
    owner = struct.pack(">H", 0xC000 | (len(head) + len(question) + 12))
    srv_data = struct.pack(">3H", 0, 0, port) + b"\x07Android\x00"
    srv = owner + struct.pack(">2HIH", 33, 1, 10, len(srv_data)) + srv_data
    a = b"\x07Android\x00" + struct.pack(">2HIH", 1, 1, 10, 4) + bytes([192, 168, 137, 219])
    return head + question + ptr + srv + a


class ParseTest(unittest.TestCase):
    def test_port_from_answer(self):
        self.assertEqual(mdns.parse_ports(answer()), [34023])

    def test_other_service_is_ignored(self):
        self.assertEqual(mdns.parse_ports(answer(service=b"\x10_adb-tls-pairing")), [])

    def test_malformed_packets(self):
        whole = answer()
        for data in (b"", b"\x00" * 5, whole[:60], struct.pack(">6H", 0, 0, 1, 0, 0, 0) + b"\xc0\x0c"):
            self.assertEqual(mdns.parse_ports(data), [])


class QueryTest(unittest.TestCase):
    def test_known_ip_is_asked_directly(self):
        phone = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
        self.addCleanup(phone.close)
        phone.bind(("127.0.0.1", 0))
        phone.settimeout(5)

        def reply():
            _, sender = phone.recvfrom(9000)
            phone.sendto(answer(), sender)

        threading.Thread(target=reply, daemon=True).start()
        with patch.object(mdns, "MDNS_PORT", phone.getsockname()[1]), patch.object(
            mdns.socket, "gethostbyname_ex", return_value=("pc", [], ["127.0.0.1"])
        ):
            self.assertEqual(mdns.query_mdns(["127.0.0.1"], timeout=5), ["127.0.0.1:34023"])


class FallbackTest(unittest.TestCase):
    def _adb(self, serial=None):
        adb = Adb.__new__(Adb)
        adb.path, adb.serial, adb.reconnect_handler = "adb.exe", serial, None
        return adb

    def test_pick_device_connects_to_the_new_port(self):
        adb = self._adb()
        online = []

        def fake_exec(self, args, timeout):
            out = b""
            if args[0] == "devices":
                out = b"List of devices attached\n" + b"".join(s.encode() + b" device\n" for s in online)
            elif args[0] == "connect":
                if args[1].endswith(":34023"):
                    online.append(args[1])
                    out = b"connected to " + args[1].encode()
                else:
                    out = b"cannot connect to " + args[1].encode()
            return subprocess.CompletedProcess(args, 0, out, b"")

        with tempfile.TemporaryDirectory() as tmp:
            adb.known_path = Path(tmp) / "known_devices.json"
            adb.known_path.write_text(json.dumps({"wireless": ["192.168.137.219:38955"]}), encoding="utf-8")
            with patch.object(Adb, "_exec", fake_exec), patch("reward_collector.adb.time.sleep"), patch(
                "reward_collector.adb.query_mdns", return_value=["192.168.137.219:34023"]
            ) as query:
                self.assertEqual(adb.pick_device().serial, "192.168.137.219:34023")
            query.assert_called_once_with(["192.168.137.219"])
            self.assertIn("34023", adb.known_path.read_text(encoding="utf-8"))

    def test_reconnect_uses_the_new_port(self):
        adb = self._adb("192.168.137.219:38955")
        connects = []

        def raw(args, timeout=15):
            if args[0] == "connect":
                connects.append(args[1])
            out = b"List of devices attached\n192.168.137.219:34023 device\n" if args[0] == "devices" else b""
            return subprocess.CompletedProcess(args, 0, out, b"")

        adb.raw = raw
        with patch("reward_collector.reconnect.query_mdns", return_value=["192.168.137.219:34023"]):
            self.assertEqual(find_same_device(adb), "192.168.137.219:34023")
        self.assertIn("192.168.137.219:34023", connects)


if __name__ == "__main__":
    unittest.main()
