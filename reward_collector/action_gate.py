"""Whether the collector may act on what is in front right now (phone ActionGate).

A tap on a screen that does not belong to the target app is how a non-reward
app gets operated by mistake (phone 2026-11-12: HAHAGO received Back presses
for four minutes while the collector believed it was in LINE). The only safe
rule is positive identification: a tap needs the foreground to be the target
package; an unidentified foreground is treated as foreign.

Back on another app is allowed only on the exact package the run judged to be
its ad's redirect a moment ago, never on a launcher or system surface, and
never on an app the run knows nothing about - that is the user's.
"""
from __future__ import annotations

import time
from typing import Callable

from .ad_rules import is_remote_ad_surface
from .redirect import is_dual_app_chooser

ALLOW = "allow"
DENY = "deny"
UNKNOWN = "unknown"

TAP = "tap"
BACK = "back"

# A redirect judged a moment ago may take Back for this long.
BACK_AUTHORIZATION_SECONDS = 10.0


def decide(
    action: str,
    foreground: str | None,
    target: str,
    back_authorized: str | None = None,
    protected_surface: Callable[[str], bool] = lambda package: False,
    ad_host: str | None = None,
) -> str:
    fg = (foreground or "").strip()
    host = (ad_host or "").strip()
    if action == TAP:
        if not fg:
            return UNKNOWN
        if fg == target or (host and fg == host):
            return ALLOW
        return DENY
    if action == BACK:
        if not fg:
            return UNKNOWN
        if fg == target:
            return ALLOW
        if protected_surface(fg):
            return DENY
        if back_authorized and fg == back_authorized.strip():
            return ALLOW
        if host and fg == host:
            return ALLOW
        return DENY
    # An action this gate does not know is not allowed (review v0.4.3 P3-01).
    return DENY


class GatedAdb:
    """Wraps Adb: tap / swipe / BACK go through decide(); everything else passes through."""

    def __init__(
        self,
        adb,
        target: str,
        logger,
        app_key: str,
        protected_surface: Callable[[str], bool],
        touch_source: Callable[[], object] | None = None,
    ):
        self._adb = adb
        self._target = target
        self._logger = logger
        self._app_key = app_key
        self._protected = protected_surface
        self._touch_source = touch_source
        self._back_package: str | None = None
        self._back_until = 0.0
        self.ad_host: str | None = None
        self.last_action_at = 0.0
        self.last_home_at = 0.0
        self.screen_read_at = 0.0

    def __getattr__(self, name):
        return getattr(self._adb, name)

    def authorize_back(self, package: str) -> None:
        """The run judged `package` to be its ad's redirect: ONE Back may close it shortly.

        The authorization is used up by the Back it allows (review v0.4.3 P3-02);
        another Back needs another judgement of the screen.
        """
        self._back_package = package
        self._back_until = time.monotonic() + BACK_AUTHORIZATION_SECONDS

    def mark_screen_read(self) -> None:
        """The run is about to read the screen; targets found from now on are based on it."""
        self.screen_read_at = time.monotonic()

    def _user_touched_since_read(self) -> bool:
        """A real touch after the last screen read makes its targets stale (review v0.4.3 P1-03)."""
        if self._touch_source is None or self.screen_read_at <= 0.0:
            return False
        try:
            touch = self._touch_source()
        except Exception:  # noqa: BLE001 - no monitor means no evidence of a touch
            return False
        if touch is None or not getattr(touch, "available", False):
            return False
        last = getattr(touch, "last_touch_at", 0.0) or 0.0
        return last > self.screen_read_at

    def _stale_after_touch(self, action: str, detail: dict) -> bool:
        if not self._user_touched_since_read():
            return False
        self._logger.event(
            "action_denied", app=self._app_key, action=action, decision="user_touch", **detail
        )
        return True

    def _foreground(self) -> tuple[str, str]:
        try:
            fg = self._adb.foreground()
            return (getattr(fg, "package", None) or ""), (getattr(fg, "activity", None) or "")
        except Exception:  # noqa: BLE001 - an unreadable foreground is "unknown"
            return "", ""

    def _foreground_package(self) -> str:
        return self._foreground()[0]

    def _allowed(self, action: str, detail: dict) -> bool:
        fg, activity = self._foreground()
        back_ok = self._back_package if time.monotonic() < self._back_until else None
        effective_ad_host = self.ad_host if (self.ad_host and is_remote_ad_surface(fg, activity)) else None
        decision = decide(action, fg, self._target, back_ok, self._protected, effective_ad_host)
        if decision == ALLOW:
            if action == BACK and back_ok and fg == back_ok.strip() and fg != self._target:
                # The redirect authorization was used for this Back: one-shot.
                self._back_package = None
                self._back_until = 0.0
            return True
        self._logger.event(
            "action_denied", app=self._app_key, action=action, foreground=fg, decision=decision, **detail
        )
        return False

    def tap(self, x: int, y: int) -> bool:
        if self._stale_after_touch(TAP, {"x": x, "y": y}):
            return False
        if self._allowed(TAP, {"x": x, "y": y}):
            self._adb.tap(x, y)
            self.last_action_at = time.monotonic()
            return True
        return False

    def cancel_dual_app_chooser(self, x: int, y: int) -> bool:
        """Tap 取消 of the 雙開 sheet: the one tap allowed outside the target app."""
        if self._stale_after_touch(TAP, {"x": x, "y": y}) or not is_dual_app_chooser(*self._foreground()):
            return False
        self._adb.tap(x, y)
        self.last_action_at = time.monotonic()
        return True

    def swipe(self, x1: int, y1: int, x2: int, y2: int, duration_ms: int = 300) -> bool:
        if self._stale_after_touch(TAP, {"x": x1, "y": y1}):
            return False
        if self._allowed(TAP, {"x": x1, "y": y1}):
            self._adb.swipe(x1, y1, x2, y2, duration_ms)
            self.last_action_at = time.monotonic()
            return True
        return False

    def swipe_repeat(self, x1: int, y1: int, x2: int, y2: int, duration_ms: int, times: int) -> bool:
        if self._stale_after_touch(TAP, {"x": x1, "y": y1}):
            return False
        if self._allowed(TAP, {"x": x1, "y": y1}):
            self._adb.swipe_repeat(x1, y1, x2, y2, duration_ms, times)
            self.last_action_at = time.monotonic()
            return True
        return False

    def keyevent(self, key: str) -> None:
        if key == "BACK" and self._stale_after_touch(BACK, {}):
            return
        if key != "BACK" or self._allowed(BACK, {}):
            self._adb.keyevent(key)
            self.last_action_at = time.monotonic()
            if key == "HOME":
                self.last_home_at = time.monotonic()

    def launch(self, package: str) -> None:
        self._adb.launch(package)
        self.last_action_at = time.monotonic()

    def restart_app(self, package: str) -> None:
        self._adb.restart_app(package)
        self.last_action_at = time.monotonic()

    def start_activity(self, component: str) -> None:
        self._adb.start_activity(component)
        self.last_action_at = time.monotonic()

    def since_last_action(self) -> float:
        # Seconds since the guard's last action; -1.0 if it has not acted yet.
        if self.last_action_at == 0.0:
            return -1.0
        return time.monotonic() - self.last_action_at

    def since_home(self) -> float:
        # Seconds since the guard pressed HOME; -1.0 if it has not.
        if self.last_home_at == 0.0:
            return -1.0
        return time.monotonic() - self.last_home_at
