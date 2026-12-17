"""User-activity guard, foreground recovery, and auto-resume mixin for BaseApp."""
from __future__ import annotations

import time

from ..adb import AdbError
from ..ad_rules import is_remote_ad_surface
from ..auto_resume import (
    MAX_AUTO_PAUSE,
    REASON_KEYGUARD,
    REASON_TOUCH,
    REASON_USER_LEFT,
    can_auto_resume,
    pause_times_out,
    user_left_resume,
)
from ..redirect import STORE_OR_BROWSER, is_launcher_package, is_system_overlay
from ..redirect_judge import is_users_app
from ..screen import Snapshot


class UserGuardMixin:
    """Foreground verification, yielding to the user, and app recovery."""

    SHADE_WAIT_POLL = 1.5
    SHADE_WAIT_MAX = 20
    max_recover_store_backs = 2

    def _ensure_target_front(self, snapshot: Snapshot, label: str) -> Snapshot | None:
        """Before looking for rewards: the screenshot must be the target app.

        Returns the snapshot to use, or None when the target cannot be brought back.
        """
        shade_hits = 0
        while snapshot.foreground.package == "com.android.systemui" and shade_hits < self.SHADE_WAIT_MAX:
            if shade_hits == 0:
                self.logger.event("shade_open_wait", app=self.key)
            shade_hits += 1
            time.sleep(self.SHADE_WAIT_POLL)
            snapshot = self.capture(f"{label}_shade{shade_hits}")
        package = snapshot.foreground.package
        if not package or package == self.package or package == "com.android.systemui":
            return snapshot
        self.logger.event("wrong_package", app=self.key, package=package, activity=snapshot.foreground.activity)
        if self._is_users_app(package, snapshot.foreground.activity):
            self._yield_to_user(package)
        else:
            self.recover_to_app()
        snapshot = self.capture(f"{label}_refront")
        if snapshot.foreground.package and snapshot.foreground.package != self.package:
            self.logger.event("wrong_package_persisted", app=self.key, package=snapshot.foreground.package)
            return None
        return snapshot

    def _authorize_back(self, package: str) -> None:
        """Let the next BACK close `package`, judged to be this run's redirect."""
        authorize = getattr(self.adb, "authorize_back", None)
        if authorize is not None:
            authorize(package)

    def _set_ad_host(self, package: str | None) -> None:
        adb = getattr(self, "adb", None)
        if adb is not None and hasattr(adb, "ad_host"):
            adb.ad_host = package

    def recover_to_app(self) -> None:
        try:
            self.adb.launch(self.package)
            after = self.adb.wait_for_package(self.package, timeout=8)
            package = getattr(after, "package", "") or ""
            if package in STORE_OR_BROWSER:
                self._leave_store_over_app(package)
            time.sleep(1.5)
        except AdbError as exc:
            self.logger.event("recover_error", app=self.key, error=str(exc))

    def _leave_store_over_app(self, store: str) -> None:
        """Google Play opened by an ad sits in the app's task, so launching the
        app shows Play again (phone 1.2.90: 39 recover_to_app in a row). Back
        returns to the ad below it; if not, Home and start the app afresh."""
        for attempt in range(self.max_recover_store_backs):
            self._authorize_back(store)
            self.adb.keyevent("BACK")
            now = self.adb.wait_for_package(self.package, timeout=8)
            package = getattr(now, "package", "") or ""
            self.logger.event(
                "recover_store_back",
                app=self.key,
                package=store,
                attempt=attempt + 1,
                returned=package == self.package,
            )
            if package == self.package or package not in STORE_OR_BROWSER:
                return
        self.logger.event("recover_store_fresh", app=self.key, package=store)
        self.adb.keyevent("HOME")
        time.sleep(0.8)
        self.adb.restart_app(self.package)
        self.adb.wait_for_package(self.package, timeout=8)

    def recover_if_needed(self) -> None:
        try:
            foreground = self.adb.foreground()
        except AdbError as exc:
            self.logger.event("recover_error", app=self.key, error=str(exc))
            return
        if foreground.package != self.package:
            self.recover_to_app()

    def _since_own_action(self) -> float:
        """Seconds since the guard's last action; -1.0 if it never acted."""
        fn = getattr(self.adb, "since_last_action", None)
        return fn() if callable(fn) else -1.0

    def _since_own_home(self) -> float:
        """Seconds since the guard pressed HOME; -1.0 if it has not."""
        fn = getattr(self.adb, "since_home", None)
        return fn() if callable(fn) else -1.0

    def _user_touched_since_action(self) -> bool:
        """True when a real finger touched the screen after the guard's last action."""
        touch = getattr(self, "touch", None)
        if touch is None or not getattr(touch, "available", False):
            return False
        last_action_at = getattr(self.adb, "last_action_at", None)
        return bool(last_action_at is not None and touch.touched_since(last_action_at))

    def _is_system_overlay(self, package: str) -> bool:
        """System overlay / IME: never the user's app and never the home launcher."""
        return is_system_overlay(package)

    def _is_launcher(self, package: str) -> bool:
        """Real home launcher only (excludes system overlays such as MIUI sound or IMEs)."""
        return is_launcher_package(package)

    def _is_users_app(self, package: str, activity: str = "") -> bool:
        """Is the foreground app the user's own app (not the ad, not a redirect)?

        Checks in order, first match wins (see redirect_judge.is_users_app).
        """
        if self._is_system_overlay(package):
            return False
        since_own_action = self._since_own_action()
        user_touched = self._user_touched_since_action()
        last_ad = getattr(self, "_last_ad_frame_at", 0.0)
        since_ad_frame = (time.monotonic() - last_ad) if last_ad else -1.0
        result = is_users_app(
            package,
            self.package,
            since_own_action=since_own_action,
            user_touched=user_touched,
            is_launcher=self._is_launcher(package),
            is_settings=package == "com.android.settings",
            since_own_home=self._since_own_home(),
            remote_ad=is_remote_ad_surface(package, activity),
            since_ad_frame=since_ad_frame,
        )
        self.logger.event(
            "user_app_check",
            app=self.key,
            package=package,
            result=result,
            since_action=round(since_own_action, 1) if since_own_action >= 0 else -1.0,
            touched=user_touched,
        )
        return result

    def _yield_to_user(self, package: str) -> None:
        """The user switched to another app: pause without BACK / relaunch."""
        self.logger.event("user_switched_app", app=self.key, package=package)
        self.logger.console(
            f"[{self.name}] 你正在使用其他 App（{package}），已暫停；"
            f"回到 {self.name} 或停在桌面 3 分鐘會自動繼續"
        )
        self._user_left_at = time.monotonic()
        self.control.pause(REASON_USER_LEFT)
        self.control.checkpoint()
        try:
            if self.adb.foreground().package != self.package:
                self.recover_to_app()
        except AdbError as exc:
            self.logger.event("recover_error", app=self.key, error=str(exc))

    def _check_user_touch(self) -> None:
        """A new real touch pauses the run (resumes after 5 quiet seconds)."""
        touch = getattr(self, "touch", None)
        if touch is None or not getattr(touch, "available", False):
            return
        last = getattr(touch, "last_touch_at", 0.0) or 0.0
        if last <= getattr(self, "_touch_seen_at", 0.0):
            return
        self._touch_seen_at = last
        if getattr(self.control, "paused", False):
            return
        self.logger.event("user_touch_pause", app=self.key)
        self.logger.console(f"[{self.name}] 偵測到你在操作手機，已暫停；放開 5 秒後自動繼續")
        self.control.pause(REASON_TOUCH)

    def _resume_check(self, reason: str, paused_for: float) -> str | None:
        """control.resume_check: why an automatic pause may end, "stop", or None."""
        if reason not in (REASON_TOUCH, REASON_KEYGUARD, REASON_USER_LEFT):
            return None
        try:
            foreground = self.adb.foreground()
            front = foreground.package
        except Exception:  # noqa: BLE001 - phone briefly unreachable
            front = None
        try:
            locked = bool(self.adb.is_keyguard_locked())
        except Exception:  # noqa: BLE001
            locked = False
        now = time.monotonic()
        touch = getattr(self, "touch", None)
        last = (getattr(touch, "last_touch_at", 0.0) or 0.0) if touch is not None else 0.0
        if reason in (REASON_TOUCH, REASON_KEYGUARD):
            if pause_times_out(reason) and paused_for >= MAX_AUTO_PAUSE:
                self.logger.event("paused_too_long", app=self.key, reason=reason, seconds=round(paused_for))
                self.logger.console(f"[{self.name}] 暫停超過 {MAX_AUTO_PAUSE / 60:g} 分鐘，停止這次收取")
                return "stop"
            if can_auto_resume(reason, locked, last, now, target_in_front=front == self.package):
                return "quiet"
            return None
        return user_left_resume(
            locked,
            front,
            self.package,
            bool(front) and self._is_launcher(front),
            getattr(self, "_user_left_at", 0.0),
            last,
            now,
        )
