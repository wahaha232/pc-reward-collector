"""Tab navigation, sub-page scrolling, and join-activity mixin for BaseApp."""
from __future__ import annotations

import re
import time
from dataclasses import dataclass

from ..adb import AdbError
from ..claim_rules import is_claim_question
from ..redirect import is_dual_app_chooser
from ..screen import Snapshot, Target
from ..ui import normalize_loose


@dataclass(frozen=True)
class TabScroll:
    """How to scroll a tab's page to find more reward buttons (S22)."""

    pages: int
    horizontal: bool = False
    at_y: float = 0.5


MAX_SUB_PAGE_REOPENS = 2


class TabNavMixin:
    """Tab switching, tab redirect watching, sub-page scrolling, and activity joining."""

    TAB_WATCH_SECONDS = 3.0
    TAB_WATCH_POLL = 0.5
    TAB_FALLBACK_AD_WORDS = (
        "Sponsored",
        "贊助",
        "廣告",
        "AD",
        "Ad",
        "安裝",
        "Install",
        "下載",
        "Download",
        "立即",
        "開啟",
    )

    # Per tab: a button that must be pressed before the tab's rewards can be
    # collected and is never a reward itself (HAHAGO 365's weekly 「參加」,
    # phone 1.2.68). Exact labels only.
    join_terms: dict[str, tuple[str, ...]] = {}
    JOIN_DONE_TERMS = ("已參加", "參加中", "已報名", "已加入")
    JOIN_CONFIRM_TERMS = ("確定", "確認", "好", "好的", "OK", "我知道了")
    MAX_JOIN_TAPS = 3
    MAX_JOIN_CONFIRM_TAPS = 3

    def open_tab(self, tab: str) -> bool:
        if self.alt_chrome_terms:
            where = self.capture(f"tab_{tab}_where")
            if self._on_sub_page(where):
                # A sub-page has no bottom tab bar to tap: go back first.
                self.logger.event("leave_sub_page", app=self.key, tab=tab)
                self.adb.keyevent("BACK")
                time.sleep(1.5)
        path = self.tab_paths.get(tab)
        if not path:
            return self._open_tab_step(tab)
        for step in path:
            if not self._open_tab_step(step):
                self.logger.event("tab_path_failed", app=self.key, tab=tab, step=step)
                return False
        time.sleep(1.2)
        return True

    def _open_tab_step(self, tab: str) -> bool:
        snapshot = self.capture(f"tab_{tab}_before")
        if is_claim_question(snapshot.ocr.text):
            # A modal question covers the tab bar: taps behind it do nothing,
            # yet OCR still reads the dimmed tab names (HAHAGO 12-18).
            self.logger.console(f"[{self.name}] 切換頁籤前先關閉確認框")
            self._close_claim_question(snapshot)
            snapshot = self.capture(f"tab_{tab}_before_cleared")
            if is_claim_question(snapshot.ocr.text):
                self.logger.console(f"[{self.name}] 確認框關不掉，無法切換頁籤 {tab!r}")
                self.logger.event("tab_blocked_by_dialog", app=self.key, tab=tab)
                return False
        target = snapshot.find([tab], avoid=(), prefer_nodes=self.use_nodes)
        fallback = False
        if target is not None:
            if not self._valid_tap_bounds(target.bounds, max_area_ratio=0.2, size=self._dims(snapshot)):
                self.logger.event("tab_invalid_bounds", app=self.key, tab=tab, center=target.center)
                return False
            self.logger.console(f"[{self.name}] 切換頁籤：{tab}")
            self.logger.event("open_tab", app=self.key, tab=tab, source=target.source, center=target.center)
            point = target.center
        else:
            if not self._has_app_chrome(snapshot):
                self.logger.console(f"[{self.name}] 找不到頁籤 {tab!r}，且目前不是主畫面，略過")
                self.logger.event("tab_not_found_no_chrome", app=self.key, tab=tab)
                return False
            raw_point = self.tab_points.get(tab)
            if raw_point is None:
                self.logger.console(f"[{self.name}] 找不到頁籤 {tab!r}，略過")
                self.logger.event("tab_not_found", app=self.key, tab=tab)
                return False
            point = self.scale_point(raw_point)
            if not self._point_in_screen(point):
                self.logger.console(f"[{self.name}] 頁籤座標超出畫面，略過：{point}")
                self.logger.event("tab_fallback_out_of_bounds", app=self.key, tab=tab, center=point)
                return False
            if not self._fallback_allowed(snapshot, tab, point):
                return False
            self.logger.console(f"[{self.name}] 頁籤 {tab!r} 使用備用座標 {point}")
            self.logger.event("open_tab_fallback", app=self.key, tab=tab, center=point)
            fallback = True
        if not self._tap_checked(point, tab, "tab"):
            return False
        return self._watch_after_tab_tap(tab, fallback)

    def _fallback_point_is_ad(self, snapshot: Snapshot, point: tuple[int, int]) -> bool:
        """Does the fallback tab point fall on an ad / install text?"""
        x, y = point
        words = [normalize_loose(w) for w in self.TAB_FALLBACK_AD_WORDS if w.casefold() != "ad"]
        for line in snapshot.ocr.lines:
            box = line.bounds
            if not (box.x1 - 40 <= x <= box.x2 + 40 and box.y1 - 40 <= y <= box.y2 + 40):
                continue
            value = normalize_loose(line.text)
            if any(word and word in value for word in words) or re.search(r"\bAD\b", line.text, re.IGNORECASE):
                self._fallback_ad_text = line.text
                return True
        return False

    def _fallback_allowed(self, snapshot: Snapshot, tab: str, point: tuple[int, int]) -> bool:
        disabled = getattr(self, "_fallback_disabled", None)
        if disabled is None:
            disabled = self._fallback_disabled = set()
        if tab in disabled:
            self.logger.event("tab_fallback_disabled_skip", app=self.key, tab=tab)
            return False
        if self._fallback_point_is_ad(snapshot, point):
            self.logger.console(f"[{self.name}] 頁籤 {tab!r} 的備用座標上是廣告，不點")
            self.logger.event(
                "tab_fallback_on_ad",
                app=self.key,
                tab=tab,
                point=point,
                text=getattr(self, "_fallback_ad_text", ""),
            )
            return False
        return True

    def _watch_after_tab_tap(self, tab: str, fallback: bool) -> bool:
        """Follow the foreground for 3 s after a tab tap; judge a switch at once."""
        start = time.monotonic()
        waited = 0.0
        while True:
            try:
                foreground = self.adb.foreground()
            except AdbError as exc:
                self.logger.event("tab_watch_error", app=self.key, tab=tab, error=str(exc))
                return True
            package = foreground.package
            # The 雙開 sheet is cancelled by the next capture().
            chooser = is_dual_app_chooser(package, foreground.activity)
            if package and package != self.package and package != "com.android.systemui" and not chooser:
                seconds = round(time.monotonic() - start, 1)
                self.logger.event(
                    "tab_left_app",
                    app=self.key,
                    tab=tab,
                    package=package,
                    activity=foreground.activity,
                    seconds=seconds,
                    fallback=fallback,
                )
                if self._is_users_app(package, foreground.activity):
                    self._yield_to_user(package)
                    return False
                self.logger.console(f"[{self.name}] 切換頁籤後跳到 {package}，按返回")
                self._authorize_back(package)
                self.adb.keyevent("BACK")
                time.sleep(1.5)
                try:
                    if self.adb.foreground().package != self.package:
                        self.recover_to_app()
                except AdbError:
                    self.recover_to_app()
                self.logger.event("tab_redirect_closed", app=self.key, tab=tab, package=package, fallback=fallback)
                if fallback:
                    disabled = getattr(self, "_fallback_disabled", None)
                    if disabled is None:
                        disabled = self._fallback_disabled = set()
                    disabled.add(tab)
                    self.logger.event("tab_fallback_disabled", app=self.key, tab=tab)
                return False
            if waited >= self.TAB_WATCH_SECONDS:
                return True
            time.sleep(self.TAB_WATCH_POLL)
            waited += self.TAB_WATCH_POLL

    def _find_join_button(self, snapshot: Snapshot, tab: str) -> Target | None:
        terms = self.join_terms.get(tab, ())
        if not terms:
            return None
        width, height = self._dims(snapshot)
        for target in snapshot.candidates(
            terms, avoid=self.JOIN_DONE_TERMS, prefer_nodes=self.use_nodes, exact_terms=terms
        ):
            cy = target.center[1]
            if self._valid_tap_bounds(target.bounds, size=(width, height)) and height * 0.1 < cy < height * 0.88:
                return target
        return None

    def _find_join_confirm(self, snapshot: Snapshot) -> Target | None:
        width, height = self._dims(snapshot)
        terms = self.JOIN_CONFIRM_TERMS
        for target in snapshot.candidates(terms, avoid=(), prefer_nodes=self.use_nodes, exact_terms=terms):
            cy = target.center[1]
            if self._valid_tap_bounds(target.bounds, size=(width, height)) and height * 0.15 < cy < height * 0.88:
                return target
        return None

    def _join_tab_activity(self, tab: str) -> None:
        if not self.join_terms.get(tab):
            return
        taps = 0
        confirm_taps = 0
        while taps < self.MAX_JOIN_TAPS:
            snapshot = self.capture(f"join_{tab}_{taps}")
            if snapshot.foreground.package and snapshot.foreground.package != self.package:
                return
            confirm = (
                self._find_join_confirm(snapshot)
                if (taps > 0 and confirm_taps < self.MAX_JOIN_CONFIRM_TAPS)
                else None
            )
            if confirm is not None:
                self.logger.event("join_confirm", app=self.key, tab=tab, text=confirm.text)
                if not self._tap_checked(confirm.center, confirm.text, "join_confirm"):
                    return
                confirm_taps += 1
                time.sleep(1.5)
                continue
            join = self._find_join_button(snapshot, tab)
            if join is None:
                if taps > 0:
                    self.logger.console(f"[{self.name}] 已參加活動")
                    self.logger.event("joined", app=self.key, tab=tab)
                return
            self.logger.console(f"[{self.name}] 先按「{join.text}」參加活動（不算獎勵）")
            self.logger.event("join_tap", app=self.key, tab=tab, text=join.text, center=join.center)
            if not self._tap_checked(join.center, join.text, "join"):
                return
            taps += 1
            time.sleep(2.0)
        if self._find_join_button(self.capture(f"join_{tab}_after"), tab) is not None:
            self.logger.console(f"[{self.name}] 「參加」按了沒反應，請手動參加活動")
            self.logger.event("join_failed", app=self.key, tab=tab)
        else:
            self.logger.event("joined", app=self.key, tab=tab)

    def _on_sub_page(self, snapshot: Snapshot) -> bool:
        """On one of the app's sub-pages (alt words shown, no bottom tab bar)."""
        if not self.alt_chrome_terms:
            return False
        loose = normalize_loose(snapshot.ocr.text)
        if not any(normalize_loose(term) in loose for term in self.alt_chrome_terms if term):
            return False
        if not self.chrome_terms:
            return True
        return not self._has_app_chrome(snapshot, include_alt=False)

    def _scroll_page(self, spec: TabScroll, snapshot: Snapshot | None) -> None:
        width, height = self._dims(snapshot)
        if spec.horizontal:
            y = int(height * spec.at_y)
            self.adb.swipe(int(width * 0.85), y, int(width * 0.15), y, 400)
        else:
            x = int(width * 0.7)
            self.adb.swipe(x, int(height * 0.72), x, int(height * 0.32), 400)

    def _scroll_to_top(self) -> None:
        width, height = self.width, self.height
        x = int(width * 0.7)
        # 6 swipes, with the foreground checked before each 3 (one check per swipe took 20 s+).
        for _ in range(2):
            self.adb.swipe_repeat(x, int(height * 0.3), x, int(height * 0.8), 300, 3)
            time.sleep(0.35)
        time.sleep(0.8)
