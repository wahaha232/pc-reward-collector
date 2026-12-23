"""Ask for wireless debugging directly when `adb mdns services` finds nothing.

2026-12-23: on the laptop hotspot (192.168.137.x) adb's own mDNS listed no phone,
while the phone answered this query at once with its new random port, so the
remembered address stayed stale and the GUI said 未連線.
"""
from __future__ import annotations

import select
import socket
import struct
import time
from typing import Iterable

SERVICE = "_adb-tls-connect._tcp.local"
MDNS_PORT = 5353
TYPE_PTR, TYPE_SRV = 12, 33


def build_query() -> bytes:
    name = b"".join(bytes([len(label)]) + label.encode() for label in SERVICE.split(".")) + b"\0"
    # 0x8001: class IN + "answer me directly", so no multicast group has to be joined.
    return struct.pack(">6H", 0, 0, 1, 0, 0, 0) + name + struct.pack(">2H", TYPE_PTR, 0x8001)


def _read_name(data: bytes, pos: int) -> tuple[str, int]:
    labels: list[str] = []
    end = None
    for _ in range(64):  # a malformed packet may point to itself
        size = data[pos]
        if size >= 0xC0:
            end = end or pos + 2
            pos = struct.unpack_from(">H", data, pos)[0] & 0x3FFF
        elif size:
            labels.append(data[pos + 1 : pos + 1 + size].decode("utf-8", "replace"))
            pos += 1 + size
        else:
            return ".".join(labels), end or pos + 1
    raise ValueError("bad DNS name")


def parse_ports(data: bytes) -> list[int]:
    """Wireless-debugging ports in an mDNS answer; [] for anything else or malformed."""
    ports: list[int] = []
    try:
        _, _, questions, *records = struct.unpack_from(">6H", data)
        pos = 12
        for _ in range(questions):
            pos = _read_name(data, pos)[1] + 4
        for _ in range(sum(records)):
            name, pos = _read_name(data, pos)
            kind, _, _, size = struct.unpack_from(">2HIH", data, pos)
            pos += 10
            if kind == TYPE_SRV and name.endswith(SERVICE):
                ports.append(struct.unpack_from(">H", data, pos + 4)[0])
            pos += size
    except (struct.error, IndexError, ValueError):
        return []
    return ports


def query_mdns(known_ips: Iterable[str] = (), timeout: float = 2.0) -> list[str]:
    """ip:port of phones with wireless debugging on, asked on every local network
    and directly at `known_ips`."""
    query = build_query()
    sockets: list[socket.socket] = []
    found: list[str] = []
    try:
        for local in socket.gethostbyname_ex(socket.gethostname())[2]:
            sock = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
            sockets.append(sock)
            try:
                sock.bind((local, 0))
                sock.setsockopt(socket.IPPROTO_IP, socket.IP_MULTICAST_IF, socket.inet_aton(local))
            except OSError:
                continue
            for target in ("224.0.0.251", *known_ips):
                try:
                    sock.sendto(query, (target, MDNS_PORT))
                except OSError:
                    continue  # this network cannot reach that address
        deadline = time.monotonic() + timeout
        while sockets and (left := deadline - time.monotonic()) > 0:
            for sock in select.select(sockets, [], [], left)[0]:
                try:
                    data, (ip, _) = sock.recvfrom(9000)
                except OSError:
                    continue  # Windows reports an earlier unreachable target here
                for port in parse_ports(data):
                    if f"{ip}:{port}" not in found:
                        found.append(f"{ip}:{port}")
                        deadline = min(deadline, time.monotonic() + 0.3)
    except OSError:
        pass
    finally:
        for sock in sockets:
            sock.close()
    return found
