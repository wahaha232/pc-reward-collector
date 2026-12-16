"""Lowest brightness while collecting (S36).

The phone guard lays a black overlay over the screen; the PC cannot, so it
turns the brightness down and always restores it (also on errors / stop).
screencap is not affected by the brightness.
"""
from __future__ import annotations


class ScreenDimmer:
    def __init__(self, adb, logger=None):
        self.adb = adb
        self.logger = logger
        self._saved: tuple[str, str] | None = None

    def _log(self, name: str, **fields) -> None:
        if self.logger is not None:
            self.logger.event(name, **fields)

    def dim(self) -> bool:
        try:
            mode = self.adb.shell("settings", "get", "system", "screen_brightness_mode").strip()
            brightness = self.adb.shell("settings", "get", "system", "screen_brightness").strip()
            self._saved = (mode, brightness)
            self.adb.shell("settings", "put", "system", "screen_brightness_mode", "0")
            self.adb.shell("settings", "put", "system", "screen_brightness", "1")
        except Exception as exc:  # noqa: BLE001 - dimming is optional
            self._log("screen_dim_failed", error=str(exc))
            if self._saved is not None:
                self.restore()
            return False
        self._log("screen_dimmed", old_mode=mode, old_brightness=brightness)
        return True

    def restore(self) -> None:
        if self._saved is None:
            return
        mode, brightness = self._saved
        self._saved = None
        try:
            if brightness and brightness != "null":
                self.adb.shell("settings", "put", "system", "screen_brightness", brightness)
            if mode and mode != "null":
                self.adb.shell("settings", "put", "system", "screen_brightness_mode", mode)
        except Exception as exc:  # noqa: BLE001
            self._log("screen_restore_failed", error=str(exc))
            print("亮度還原失敗，請手動調整手機亮度", flush=True)
            return
        self._log("screen_restored", mode=mode, brightness=brightness)
