"""真人觸控偵測模組（getevent）"""
import re
import subprocess
import time
import threading
from typing import Optional

from .adb import Adb


def find_touch_device(getevent_pl_output: str) -> Optional[str]:
    """從 getevent -l 輸出中找到第一個含 ABS_MT_POSITION_X 的觸控裝置路徑。"""
    in_device_block = False
    device_path: Optional[str] = None

    for line in getevent_pl_output.splitlines():
        line = line.strip()
        if line.startswith("add device"):
            in_device_block = True
            device_path = None
            match = re.match(r"add device \d+: ([\S]+)", line)
            if match:
                device_path = match.group(1)
        elif in_device_block and line.startswith("events:"):
            if device_path and "ABS_MT_POSITION_X" in line:
                return device_path
            in_device_block = False

    return None


def is_touch_down(line: str) -> bool:
    """判斷 getevent -l 的一行是否表示觸控按下。"""
    line = line.strip()
    if not line:
        return False

    tokens = line.split()
    if len(tokens) < 3:
        return False

    if "BTN_TOUCH" in tokens and "DOWN" in tokens:
        return True

    if "ABS_MT_TRACKING_ID" in tokens:
        last_token = tokens[-1]
        return last_token.upper() != "FFFFFFFF"

    return False


class TouchMonitor:
    """真人觸控偵測器（getevent）。"""

    def __init__(self, adb: Adb, logger=None):
        self.adb = adb
        self.logger = logger
        self._process: Optional[subprocess.Popen] = None
        self._daemon: Optional[threading.Thread] = None
        self.available = False
        self.last_touch_at: float = 0.0
        self.touches = 0
        self._last_touch_ts: float = 0.0
        self.unavailable_reason: Optional[str] = None

    def _log(self, event: str, **kwargs):
        if self.logger:
            self.logger.event(event, **kwargs)

    def start(self) -> bool:
        try:
            output = self.adb.shell("getevent", "-pl", timeout=10)
            device = find_touch_device(output)
            if not device:
                self.unavailable_reason = "no_touch_device"
                self._log("touch_monitor_unavailable", reason="no_touch_device")
                self.available = False
                return False

            cmd = self.adb._cmd(["shell", "getevent", "-l", device])
            self._process = subprocess.Popen(
                cmd,
                stdout=subprocess.PIPE,
                stderr=subprocess.PIPE,
                text=True,
                errors="replace",
                creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0),
            )

            def reader():
                try:
                    for line in self._process.stdout:
                        if is_touch_down(line):
                            now = time.monotonic()
                            if now - self._last_touch_ts >= 0.3:
                                self.touches += 1
                                self.last_touch_at = now
                                self._last_touch_ts = now
                except Exception:
                    pass
                finally:
                    self.available = False
                    self._log("touch_monitor_unavailable", reason="process_ended")

            self._daemon = threading.Thread(target=reader, daemon=True)
            self._daemon.start()
            self.available = True
            self._log("touch_monitor_started", device=device)
            return True
        except Exception as e:
            self.unavailable_reason = str(e)
            self._log("touch_monitor_unavailable", reason=str(e))
            self.available = False
            return False

    def stop(self):
        if self._process:
            self._process.terminate()
            try:
                self._process.wait(timeout=2)
            except subprocess.TimeoutExpired:
                self._process.kill()
                self._process.wait()
            self._process = None
        if self._daemon:
            self._daemon = None

    def touched_since(self, t: float) -> bool:
        return self.last_touch_at > t and t >= 0


if __name__ == "__main__":
    import sys
    from reward_collector import adb as adb_mod

    adb_inst = adb_mod.Adb()
    adb_inst.connect()
    tm = TouchMonitor(adb_inst)
    if tm.start():
        print("觸控偵測已啟動。按 Ctrl+C 停止。")
        try:
            while tm.available:
                time.sleep(0.5)
                if tm.touches > 0:
                    print(f"偵測到觸控（第 {tm.touches} 次）")
        except KeyboardInterrupt:
            pass
        finally:
            tm.stop()
            print(f"總觸控次數：{tm.touches}")
    else:
        print("無法讀取觸控事件。")
        sys.exit(2)
