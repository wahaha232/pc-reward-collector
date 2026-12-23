"""Keep a run alive when the phone disconnects (Wi-Fi drop, USB unplugged, the
user pausing and walking away). The run waits and continues by itself once the
phone is back; only the user's stop ends it (run_20261109_141534 ended with
"device '192.168.137.219:5555' not found" after a 30-minute pause)."""
from __future__ import annotations

import time
from typing import Callable

from .adb import Adb, AdbError, parse_devices, parse_mdns_services, _decode
from .control import Control
from .mdns import query_mdns
from .runlog import RunLog

RETRY_SECONDS = 3.0
REMIND_SECONDS = 60.0
CONNECT_TIMEOUT = 5.0


def hardware_id_of(adb: Adb, serial: str) -> str:
    """ro.serialno of `serial` (same value over USB and wireless debugging); "" if unreadable."""
    proc = adb.raw(["-s", serial, "shell", "getprop", "ro.serialno"], timeout=CONNECT_TIMEOUT)
    if proc is None or proc.returncode != 0:
        return ""
    return _decode(proc.stdout).strip()


def find_same_device(adb: Adb, known_model: str = "", hardware_id: str = "") -> str | None:
    """Serial of the phone this run was using, if it is online again.

    Wireless debugging may come back on a different port (or as an mDNS name)
    and the user may switch to USB, so the address alone cannot be required.
    A new address is accepted only when its hardware serial (ro.serialno)
    equals the one recorded at the start of the run - a phone of the same
    model is never taken over on the model alone (review v0.4.3 P1-01). When
    the hardware serial was not recorded, only the same IP on a new port is
    accepted, and only if exactly one such device is online.
    """
    old = adb.serial or ""
    if old and ":" in old and "_adb-tls" not in old:
        adb.raw(["connect", old], timeout=CONNECT_TIMEOUT)
    proc = adb.raw(["mdns", "services"], timeout=8)
    targets = parse_mdns_services(_decode(proc.stdout)) if proc is not None else []
    for target in targets or query_mdns(adb.known_ips()):
        adb.raw(["connect", target], timeout=CONNECT_TIMEOUT)
    proc = adb.raw(["devices", "-l"], timeout=8)
    if proc is None:
        return None
    online = [device for device in parse_devices(_decode(proc.stdout)) if device.online]
    for device in online:
        if device.serial == old:
            return device.serial
    ip = old.split(":", 1)[0] if ":" in old else ""
    same_ip = [device for device in online if ip and device.serial.startswith(ip + ":")]
    if not hardware_id:
        return same_ip[0].serial if len(same_ip) == 1 else None
    candidates = same_ip + [
        device for device in online
        if device not in same_ip and (not known_model or not device.model or device.model == known_model)
    ]
    matches = [device.serial for device in candidates if hardware_id_of(adb, device.serial) == hardware_id]
    return matches[0] if len(matches) == 1 else None


def make_reconnect_handler(
    control: Control,
    logger: RunLog | None,
    known_model: str = "",
    sleep: Callable[[float], None] = time.sleep,
    on_reconnected: Callable[[], None] | None = None,
    hardware_id: str = "",
) -> Callable[[Adb], None]:
    nesting = {"depth": 0}

    def notify(message: str, event: str | None = None, **fields) -> None:
        print(f"[連線] {message}", flush=True)
        control.set_status(message)
        if logger is not None and event:
            logger.event(event, **fields)

    def wait_online(adb: Adb) -> None:
        started = time.monotonic()
        last_remind = started
        notify(
            "手機連線中斷，等待重新連線…（重新開啟無線偵錯或接回 USB 後會自動繼續；可按停止結束）",
            "device_disconnected",
            serial=adb.serial,
        )
        while True:
            control.checkpoint()
            serial = find_same_device(adb, known_model, hardware_id)
            if serial:
                if serial != adb.serial:
                    notify(f"手機改用新的連線位址：{serial}", "device_serial_changed", old=adb.serial, new=serial)
                    adb.serial = serial
                waited = round(time.monotonic() - started)
                notify(f"手機已重新連線（等待 {waited} 秒），繼續執行", "device_reconnected", waited=waited)
                return
            now = time.monotonic()
            if now - last_remind >= REMIND_SECONDS:
                last_remind = now
                notify(f"仍在等待手機重新連線（已等 {round((now - started) / 60)} 分鐘）")
            sleep(RETRY_SECONDS)

    def handler(adb: Adb) -> None:
        nesting["depth"] += 1
        try:
            wait_online(adb)
            if nesting["depth"] == 1:
                # After a long disconnect the screen is usually off or locked.
                try:
                    adb.wait_until_usable(control.checkpoint, lambda msg: notify(msg, "device_lock_wait"))
                except AdbError as exc:
                    if logger is not None:
                        logger.event("device_usable_check_error", error=str(exc))
                if on_reconnected is not None:
                    try:
                        on_reconnected()
                    except Exception as exc:  # noqa: BLE001 - callback failure must not break reconnect
                        if logger is not None:
                            logger.event("device_reconnected_callback_error", error=str(exc))
        finally:
            nesting["depth"] -= 1

    return handler
