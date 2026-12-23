from __future__ import annotations

import json
import os
import re
import shlex
import shutil
import subprocess
import sys
import time
from dataclasses import dataclass
from pathlib import Path
from typing import Callable, Iterable, Sequence

from .mdns import query_mdns
from .paths import app_root, resource_root

CREATE_NO_WINDOW = getattr(subprocess, "CREATE_NO_WINDOW", 0)


class AdbError(RuntimeError):
    pass


def connection_kind(serial: str) -> str:
    if ":" in serial or "_adb-tls" in serial:
        return "wireless"
    return "usb"


@dataclass(frozen=True)
class DeviceInfo:
    serial: str
    state: str
    product: str = ""
    model: str = ""
    transport_id: str = ""

    @property
    def online(self) -> bool:
        return self.state == "device"


@dataclass(frozen=True)
class Foreground:
    package: str
    activity: str

    @property
    def component(self) -> str:
        return f"{self.package}/{self.activity}" if self.activity else self.package


def find_adb() -> str:
    candidates: list[str] = []
    if getattr(sys, "frozen", False):
        candidates.extend(
            [
                str(resource_root() / "platform-tools" / "adb.exe"),
                str(app_root() / "platform-tools" / "adb.exe"),
            ]
        )
    if os.environ.get("ADB"):
        candidates.append(os.environ["ADB"])
    if os.environ.get("ANDROID_HOME"):
        candidates.append(str(Path(os.environ["ANDROID_HOME"]) / "platform-tools" / "adb.exe"))
    if os.environ.get("ANDROID_SDK_ROOT"):
        candidates.append(str(Path(os.environ["ANDROID_SDK_ROOT"]) / "platform-tools" / "adb.exe"))
    candidates.extend(
        [
            r"D:\AndroidSDK\platform-tools\adb.exe",
            r"C:\Android\platform-tools\adb.exe",
            shutil.which("adb") or "",
        ]
    )
    for candidate in candidates:
        if candidate and Path(candidate).exists():
            return candidate
    raise AdbError("adb not found. Set ADB or ANDROID_HOME, or install platform-tools.")


def _decode(data: bytes) -> str:
    return data.decode("utf-8", errors="replace")


def parse_devices(output: str) -> list[DeviceInfo]:
    devices: list[DeviceInfo] = []
    for line in output.splitlines():
        line = line.strip()
        # "* daemon not running; starting now at tcp:5037" is a status line, not a device.
        if not line or line.startswith("List of devices") or line.startswith("*"):
            continue
        parts = line.split()
        if len(parts) < 2:
            continue
        serial, state = parts[0], parts[1]
        fields = {}
        for item in parts[2:]:
            if ":" in item:
                key, value = item.split(":", 1)
                fields[key] = value
        devices.append(
            DeviceInfo(
                serial=serial,
                state=state,
                product=fields.get("product", ""),
                model=fields.get("model", ""),
                transport_id=fields.get("transport_id", ""),
            )
        )
    return devices


class Adb:
    # Where wireless addresses that worked are remembered (None = off).
    known_path: Path | None = None

    # Called (with this Adb) when a command failed because the phone is gone.
    # It must block until the phone is back (or raise, e.g. RunStopped); the
    # command is then retried. None = old behaviour: the error propagates.
    reconnect_handler: "Callable[[Adb], None] | None" = None
    max_reconnect_retries = 3

    def __init__(self, path: str | None = None, serial: str | None = None):
        self.path = path or find_adb()
        self.serial = serial
        self.reconnect_handler = None

    def _cmd(self, args: Sequence[str]) -> list[str]:
        cmd = [self.path]
        if self.serial:
            cmd.extend(["-s", self.serial])
        cmd.extend(args)
        return cmd

    def _exec(self, args: Sequence[str], timeout: float) -> subprocess.CompletedProcess[bytes]:
        return subprocess.run(
            self._cmd(args),
            capture_output=True,
            timeout=timeout,
            creationflags=CREATE_NO_WINDOW,
        )

    def raw(self, args: Sequence[str], timeout: float = 15) -> subprocess.CompletedProcess[bytes] | None:
        """adb command without -s and without reconnect handling (for the reconnect loop)."""
        try:
            return subprocess.run(
                [self.path, *args],
                capture_output=True,
                timeout=timeout,
                creationflags=CREATE_NO_WINDOW,
            )
        except (subprocess.TimeoutExpired, OSError):
            return None

    def device_state(self) -> str:
        """'device' when the selected phone is online; otherwise the reason."""
        if not self.serial:
            return "unknown"
        proc = self.raw(["-s", self.serial, "get-state"], timeout=8)
        if proc is None:
            return "timeout"
        if proc.returncode == 0:
            return _decode(proc.stdout).strip() or "unknown"
        return _decode(proc.stderr).strip() or "offline"

    def run(self, args: Sequence[str], timeout: float = 30) -> subprocess.CompletedProcess[bytes]:
        handler = self.reconnect_handler
        handled = handler is not None and bool(args) and args[0] not in NO_RECONNECT_COMMANDS
        for attempt in range(self.max_reconnect_retries + 1):
            try:
                proc = self._exec(args, timeout)
            except subprocess.TimeoutExpired as exc:
                # A dropped Wi-Fi link usually shows up as a hang: check the phone.
                if handled and attempt < self.max_reconnect_retries and self.device_state() != "device":
                    handler(self)
                    continue
                raise AdbError(f"adb {args[0]} timed out after {timeout:g}s") from exc
            if (
                handled
                and attempt < self.max_reconnect_retries
                and proc.returncode != 0
                and is_disconnect_error(_decode(proc.stderr) + _decode(proc.stdout))
            ):
                handler(self)
                continue
            return proc
        return proc

    def shell(self, *args: str, timeout: float = 30) -> str:
        proc = self.run(["shell", *args], timeout=timeout)
        if proc.returncode != 0:
            raise AdbError(_decode(proc.stderr).strip() or f"adb shell {' '.join(args)} failed")
        return _decode(proc.stdout)

    def exec_out(self, *args: str, timeout: float = 60) -> bytes:
        proc = self.run(["exec-out", *args], timeout=timeout)
        if proc.returncode != 0:
            raise AdbError(_decode(proc.stderr).strip() or f"adb exec-out {' '.join(args)} failed")
        return proc.stdout

    def version(self) -> str:
        return _decode(self.run(["version"]).stdout).strip()

    def devices(self) -> list[DeviceInfo]:
        return parse_devices(_decode(self.run(["devices", "-l"]).stdout))

    def mdns_services(self) -> list[str]:
        proc = self.run(["mdns", "services"], timeout=10)
        return parse_mdns_services(_decode(proc.stdout)) or query_mdns(self.known_ips())

    def known_ips(self) -> list[str]:
        """IPs of the current and remembered wireless addresses (the port may have changed)."""
        endpoints = load_known_endpoints(self.known_path) if self.known_path else []
        if _ENDPOINT_RE.match(self.serial or ""):
            endpoints.insert(0, self.serial)
        return list(dict.fromkeys(endpoint.split(":")[0] for endpoint in endpoints))

    def connect(self, target: str, timeout: float = 20) -> str:
        proc = self.run(["connect", target], timeout=timeout)
        text = (_decode(proc.stdout) + _decode(proc.stderr)).strip()
        return text

    def connect_known(self) -> list[str]:
        """adb connect to remembered wireless addresses; returns those that connected.

        mDNS finds nothing on some networks (e.g. a laptop hotspot 192.168.137.x)
        while a plain `adb connect ip:port` works, so remembered addresses are
        tried first.
        """
        if self.known_path is None:
            return []
        connected = []
        for target in load_known_endpoints(self.known_path):
            try:
                if type(self).connect is Adb.connect:
                    text = self.connect(target, timeout=5).casefold()
                else:
                    text = self.connect(target).casefold()
            except AdbError:
                continue
            if "connected to" in text and "cannot" not in text and "failed" not in text:
                connected.append(target)
        if connected:
            time.sleep(1)
        return connected

    def pick_device(
        self,
        serial: str | None = None,
        autoconnect: bool = True,
        connection: str = "auto",
    ) -> DeviceInfo:
        device = self._pick_device(serial, autoconnect, connection)
        if self.known_path is not None and connection_kind(device.serial) == "wireless":
            remember_endpoint(self.known_path, device.serial)
        return device

    def _pick_device(
        self,
        serial: str | None = None,
        autoconnect: bool = True,
        connection: str = "auto",
    ) -> DeviceInfo:
        wanted = serial or self.serial
        devices = self.devices()
        if wanted:
            for device in devices:
                if device.serial == wanted:
                    if device.online:
                        self.serial = wanted
                        return device
                    if device.state == "unauthorized":
                        raise AdbError(f"device {wanted!r} is unauthorized; accept the USB debugging prompt on the phone")
                    raise AdbError(f"device {wanted!r} is {device.state}, not online")
            if autoconnect and ":" in wanted:
                self.connect(wanted)
                time.sleep(1)
                return self._pick_device(wanted, autoconnect=False, connection=connection)
            raise AdbError(f"device {wanted!r} is not online")

        online = [device for device in devices if device.online]
        if connection in ("usb", "wireless"):
            online = [device for device in online if connection_kind(device.serial) == connection]
        if len(online) == 1:
            self.serial = online[0].serial
            return online[0]
        if len(online) > 1:
            if connection == "auto":
                usb = [device for device in online if connection_kind(device.serial) == "usb"]
                if len(usb) == 1:
                    self.serial = usb[0].serial
                    return usb[0]
            names = ", ".join(f"{device.serial} ({connection_kind(device.serial)})" for device in online)
            raise AdbError(f"multiple devices are online; pass --serial. Devices: {names}")

        unauthorized = [device for device in devices if device.state == "unauthorized"]
        if unauthorized:
            names = ", ".join(device.serial for device in unauthorized)
            raise AdbError(
                f"device is unauthorized ({names}); accept the USB debugging prompt on the phone"
            )

        if autoconnect and connection in ("auto", "wireless"):
            if self.connect_known():
                online = [device for device in self.devices() if device.online]
                if connection == "wireless":
                    online = [device for device in online if connection_kind(device.serial) == "wireless"]
                if len(online) == 1:
                    self.serial = online[0].serial
                    return online[0]
            for target in self.mdns_services():
                self.connect(target)
                time.sleep(1)
                online = [device for device in self.devices() if device.online]
                if connection == "wireless":
                    online = [device for device in online if connection_kind(device.serial) == "wireless"]
                if len(online) == 1:
                    self.serial = online[0].serial
                    return online[0]
        if connection == "usb":
            raise AdbError("no USB device. Connect the cable and accept the USB debugging prompt.")
        raise AdbError("no online device. Connect USB or enable/pair wireless debugging, then retry.")

    def wait_for_device(self, timeout: float = 20) -> None:
        proc = self.run(["wait-for-device"], timeout=timeout)
        if proc.returncode != 0:
            raise AdbError("device did not become ready")

    def foreground(self) -> Foreground:
        text = self.shell("dumpsys", "window", timeout=20)
        matches = re.findall(r"mCurrentFocus=Window\{\S+\s+\S+\s+([^/\s}]+)/([^\s}]+)", text)
        if not matches:
            matches = re.findall(r"mFocusedApp=ActivityRecord\{\S+\s+\S+\s+([^/\s}]+)/([^\s}]+)", text)
        if not matches:
            try:
                activity_text = self.shell("dumpsys", "activity", "activities", timeout=15)
                matches = re.findall(
                    r"(?:topResumedActivity|mResumedActivity)=ActivityRecord\{\S+\s+\S+\s+([^/\s}]+)/([^\s}]+)",
                    activity_text,
                )
            except AdbError:
                matches = []
        if not matches:
            return Foreground("", "")
        package, activity = matches[-1]
        return Foreground(package.replace("}", ""), activity.replace("}", ""))

    def screen_size(self) -> tuple[int, int]:
        text = self.shell("wm", "size")
        overrides = re.findall(r"Override size:\s*(\d+)x(\d+)", text)
        if overrides:
            width, height = overrides[-1]
            return int(width), int(height)
        sizes = re.findall(r"Physical size:\s*(\d+)x(\d+)", text)
        if not sizes:
            raise AdbError(f"cannot parse screen size: {text.strip()}")
        width, height = sizes[-1]
        return int(width), int(height)

    def is_screen_on(self) -> bool:
        text = self.shell("dumpsys", "power", timeout=15)
        return "mWakefulness=Awake" in text or "mWakefulness=Interactive" in text

    def is_keyguard_locked(self) -> bool:
        text = self.shell("dumpsys", "window", timeout=15)
        return keyguard_locked_from_dump(text)

    def wake(self) -> None:
        was_off = not self.is_screen_on()
        if was_off:
            self.shell("input", "keyevent", "KEYCODE_WAKEUP")
            time.sleep(1)
        if not self.is_keyguard_locked():
            return
        try:
            self.shell("wm", "dismiss-keyguard", timeout=10)
            time.sleep(0.5)
        except AdbError:
            pass
        if self.is_keyguard_locked():
            width, height = self.screen_size()
            self.swipe(width // 2, int(height * 0.85), width // 2, int(height * 0.25), 300)
            time.sleep(0.8)
        # A PIN / pattern lock cannot be opened by ADB; collecting on the lock
        # screen would only OCR and tap the lock screen, so stop with a clear reason.
        if self.is_keyguard_locked():
            raise AdbError("手機仍在鎖定畫面，請先手動解鎖手機再執行（有 PIN／圖形鎖時腳本無法代為解鎖）")

    def wait_until_usable(
        self,
        checkpoint: Callable[[], None],
        notify: Callable[[str], None],
        poll: float = 3.0,
    ) -> None:
        """Wake the screen and wait until the phone is unlocked.

        Never gives up on its own (the user may be away for a while); `checkpoint`
        is called every round so pause/stop still work while waiting.
        """
        told = False
        swiped = False
        while True:
            checkpoint()
            try:
                if not self.is_screen_on():
                    self.shell("input", "keyevent", "KEYCODE_WAKEUP")
                    time.sleep(1)
                if not self.is_keyguard_locked():
                    if told:
                        notify("手機已解鎖，繼續執行")
                    return
            except AdbError:
                time.sleep(poll)
                continue
            try:
                self.shell("wm", "dismiss-keyguard", timeout=10)
                time.sleep(0.5)
            except AdbError:
                pass
            try:
                if not swiped and self.is_keyguard_locked():
                    swiped = True
                    width, height = self.screen_size()
                    self.swipe(width // 2, int(height * 0.85), width // 2, int(height * 0.25), 300)
                    time.sleep(0.8)
                if not self.is_keyguard_locked():
                    continue
            except AdbError:
                time.sleep(poll)
                continue
            if not told:
                told = True
                notify("手機在鎖定畫面，請手動解鎖；解鎖後會自動繼續（也可以按停止結束）")
            time.sleep(poll)

    def collapse_statusbar(self) -> None:
        try:
            # No wait needed: capture() reads the foreground (0.3 s+) before the screenshot.
            self.shell("cmd", "statusbar", "collapse", timeout=5)
        except AdbError:
            pass

    def tap(self, x: int, y: int) -> None:
        self.shell("input", "tap", str(int(x)), str(int(y)))

    def swipe(self, x1: int, y1: int, x2: int, y2: int, duration_ms: int = 300) -> None:
        self.shell("input", "swipe", str(int(x1)), str(int(y1)), str(int(x2)), str(int(y2)), str(int(duration_ms)))

    def swipe_repeat(self, x1: int, y1: int, x2: int, y2: int, duration_ms: int, times: int) -> None:
        """The same swipe `times` times in one adb call (each call costs a Wi-Fi round trip)."""
        one = f"input swipe {int(x1)} {int(y1)} {int(x2)} {int(y2)} {int(duration_ms)}"
        self.shell("; sleep 0.35; ".join([one] * times))

    def keyevent(self, key: str) -> None:
        self.shell("input", "keyevent", key)

    def input_text(self, text: str) -> None:
        escaped = shlex.quote(text.replace(" ", "%s"))
        self.shell("input", "text", escaped)

    def launch(self, package: str) -> None:
        proc = self.run(
            ["shell", "monkey", "-p", package, "-c", "android.intent.category.LAUNCHER", "1"],
            timeout=20,
        )
        combined = _decode(proc.stdout) + _decode(proc.stderr)
        if proc.returncode != 0 or "No activities found" in combined:
            raise AdbError(f"cannot launch {package}: {combined.strip()}")

    def start_activity(self, component: str) -> None:
        self.shell("am", "start", "-n", component, timeout=20)

    def restart_app(self, package: str) -> None:
        """Force-stop this one app and launch it again (only the given package;
        used when its ads keep failing to load and the app itself says to restart)."""
        self.shell("am", "force-stop", package, timeout=15)
        time.sleep(1.5)
        self.launch(package)

    def wait_for_package(self, package: str, timeout: float = 15) -> Foreground:
        deadline = time.monotonic() + timeout
        last = Foreground("", "")
        while time.monotonic() < deadline:
            last = self.foreground()
            if last.package == package:
                return last
            time.sleep(0.5)
        return last

    def screenshot(self, path: Path) -> Path:
        path.parent.mkdir(parents=True, exist_ok=True)
        data = self.exec_out("screencap", "-p", timeout=30)
        if not data.startswith(b"\x89PNG"):
            raise AdbError("screencap did not return a PNG")
        path.write_bytes(data)
        return path

    def ui_dump_xml(self, retries: int = 2) -> str | None:
        remote = "/sdcard/reward_collector_ui.xml"
        for attempt in range(retries + 1):
            args = ["uiautomator", "dump"]
            if attempt:
                args.append("--compressed")
            args.append(remote)
            try:
                self.shell(*args, timeout=20)
                data = self.exec_out("cat", remote, timeout=20)
                try:
                    self.shell("rm", "-f", remote)
                except AdbError:
                    pass
                if data.strip().startswith(b"<?xml"):
                    return _decode(data)
            except AdbError:
                pass
            time.sleep(0.5)
        return None

    def system_packages(self) -> set[str]:
        """Packages of the phone's home launcher and enabled input methods."""
        packages: set[str] = set()
        queries = (
            (
                "cmd", "package", "resolve-activity", "--brief",
                "-a", "android.intent.action.MAIN", "-c", "android.intent.category.HOME",
            ),
            ("ime", "list", "-s"),
            ("settings", "get", "secure", "default_input_method"),
        )
        for query in queries:
            try:
                text = self.shell(*query, timeout=10)
            except AdbError:
                continue
            packages.update(parse_component_packages(text))
        return packages

    def package_installed(self, package: str) -> bool:
        output = self.shell("pm", "list", "packages", package)
        target = f"package:{package}"
        return any(line.strip() == target for line in output.splitlines())

    def wlan_ip(self) -> str | None:
        commands = (
            ("ip", "-f", "inet", "addr", "show", "wlan0"),
            ("ip", "route", "get", "8.8.8.8"),
        )
        for command in commands:
            try:
                text = self.shell(*command)
            except AdbError:
                continue
            match = re.search(r"inet\s+(\d+\.\d+\.\d+\.\d+)", text)
            if not match:
                match = re.search(r"\bsrc\s+(\d+\.\d+\.\d+\.\d+)", text)
            if match:
                return match.group(1)
        return None

    def tcpip(self, port: int = 5555) -> str:
        proc = self.run(["tcpip", str(port)], timeout=20)
        return (_decode(proc.stdout) + _decode(proc.stderr)).strip()

    def close(self) -> None:
        pass


def parse_mdns_services(output: str) -> list[str]:
    """Parsed separately so the parser can be unit-tested without a device."""
    targets: list[str] = []
    for line in output.splitlines():
        line = line.strip()
        if "_adb-tls-connect._tcp" not in line:
            continue
        parts = line.split()
        if len(parts) == 1:
            targets.append(parts[0])
            continue
        endpoint = parts[-1]
        if re.match(r"^\d+\.\d+\.\d+\.\d+:\d+$", endpoint):
            targets.append(endpoint)
        else:
            targets.append(parts[0])
    return targets


# Commands that manage connections themselves: never wrap them in reconnect.
NO_RECONNECT_COMMANDS = frozenset(
    {"connect", "disconnect", "devices", "mdns", "version", "pair", "tcpip", "get-state", "wait-for-device"}
)
_DISCONNECT_PATTERNS = (
    re.compile(r"device '[^']*' not found", re.IGNORECASE),
    re.compile(r"no devices/emulators found", re.IGNORECASE),
    re.compile(r"device offline", re.IGNORECASE),
    re.compile(r"device still authorizing", re.IGNORECASE),
    re.compile(r"\berror: closed\b", re.IGNORECASE),
    re.compile(r"protocol fault", re.IGNORECASE),
    re.compile(r"connection reset", re.IGNORECASE),
    re.compile(r"failed to connect", re.IGNORECASE),
)


def is_disconnect_error(text: str) -> bool:
    """True when adb failed because the phone is not reachable (not a command error)."""
    return any(pattern.search(text or "") for pattern in _DISCONNECT_PATTERNS)


KEYGUARD_MARKERS = (
    "isKeyguardShowing=true",  # Android 10+ / HyperOS (verified on 2311DRK48G)
    "mShowingLockscreen=true",  # older Android
    "mKeyguardShowing=true",
    "mDreamingLockscreen=true",
)


def keyguard_locked_from_dump(text: str) -> bool:
    """True when `dumpsys window` says the lock screen is showing and not covered
    by an app allowed over it (mKeyguardOccluded=true)."""
    if "mKeyguardOccluded=true" in text:
        return False
    return any(marker in text for marker in KEYGUARD_MARKERS)


_ENDPOINT_RE = re.compile(r"^\d{1,3}(?:\.\d{1,3}){3}:\d{1,5}$")
MAX_KNOWN_ENDPOINTS = 5


def load_known_endpoints(path: Path) -> list[str]:
    """Remembered wireless addresses, most recent first ("192.168.137.219:5555")."""
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return []
    items = data.get("wireless", []) if isinstance(data, dict) else []
    return [item for item in items if isinstance(item, str) and _ENDPOINT_RE.match(item)]


def remember_endpoint(path: Path, serial: str) -> None:
    """Keep an ip:port that worked (mDNS service names are not stored)."""
    if not _ENDPOINT_RE.match(serial or ""):
        return
    items = [serial] + [item for item in load_known_endpoints(path) if item != serial]
    try:
        path.write_text(json.dumps({"wireless": items[:MAX_KNOWN_ENDPOINTS]}, indent=2), encoding="utf-8")
    except OSError:
        pass


def parse_component_packages(output: str) -> set[str]:
    """Package names from lines like 'com.pkg/.Activity' (resolve-activity, ime list)."""
    packages: set[str] = set()
    for line in output.splitlines():
        match = re.match(r"^\s*([A-Za-z][\w.]*\w)/[\w.$]+\s*$", line)
        if match and "." in match.group(1):
            packages.add(match.group(1))
    return packages


def serials(devices: Iterable[DeviceInfo]) -> list[str]:
    return [device.serial for device in devices]
