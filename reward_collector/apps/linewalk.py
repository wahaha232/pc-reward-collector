from __future__ import annotations

import math
import re
import time
from dataclasses import dataclass

from ..ad_rules import REMOTE_AD_HOSTS
from ..adb import AdbError
from ..ocr import OcrLine
from ..screen import Snapshot, Target
from ..ui import Bounds, normalize_loose
from .base import BaseApp

# "60 獲得" / "0 60 獲得" (coin icon read as 0) / "15 獲得"
AMOUNT_RE = re.compile(r"(\d+)獲得$")


@dataclass
class ChoiceSheet:
    """Bottom sheet shown after tapping 獲得金幣 / 獲得票券 (seen 2026-11-10):

    跳過廣告 · 60 獲得   (grey, needs an ad-skip pass; never tapped)
    [紅利] ▶ 60 獲得     (watch an ad, 4x reward)
    15 獲得              (normal reward, no ad)
    取消
    """

    bonus: Target | None
    normal: Target | None
    cancel: Target | None


class LineWalkApp(BaseApp):
    key = "linewalk"
    count_direct_claims = False  # LINE only counts reward dialogs / coin increases
    name = "LINE 散步趣"
    package = "com.linecorp.LGWKTW"
    use_nodes = False
    collection_tabs = ("首頁", "步數", "時間")
    tab_points = {
        "首頁": (152, 347),
        "步數": (458, 347),
        "時間": (762, 347),
    }
    # The user's rule: what can be collected directly is a "獲得XX" button.
    reward_terms = ("獲得金幣", "獲得票券")
    avoid_terms = (
        "開始遊玩",  # adjoe "輕鬆賺 獲得金幣!!" ad banner
        "輕鬆賺",
        "即可獲得",  # "完成任務 即可獲得 大量金幣" banner
        "雙重",  # "LINE POINTS GAME 獲得雙重獎勵" banner
        "POINTS",
        "完成任務",
        "挑戰",
        "Sponsored",
        # The 邀請好友 promotion ("雙方都可獲得金幣!") is never a reward (phone
        # 2026-11-13 15:02, tapped three times).
        "可獲得",
        "雙方都",
        "邀請",
        "最高可獲",
        "快來領取",
        # Help text, not a button: "獲得金幣的流程" (phone 2026-11-13 20:09).
        "的流程",
        "說明",
        "如何",
    )
    chrome_terms = ("集點", "好友", "使用", "精選")  # bottom navigation bar
    # "無法載入廣告 / 請稍後再試 / 關閉": LINE has no ad right now. Not recognised,
    # the button behind it was tapped 20+ times (phone 2026-11-13 14:33).
    info_dialog_terms = ("無法載入廣告", "請稍後再試")
    # "載入中…" is the ad loading overlay; the bottom bar stays visible behind it,
    # which made a loading ad look finished (run_20261110_140123).
    # OCR mostly reads it as 「入中…」, but one of its two hint lines was readable on
    # every overlay frame (run_20261228_172613).
    loading_markers = ("載入中", "重新啟動應用程式", "廣告載入時間")
    ad_hard_markers = BaseApp.ad_hard_markers + loading_markers
    loading_max_wait: float | None = 45.0  # then 取消, same as the phone app
    # After two failed ads the app is restarted; give the button one more try then.
    info_dialog_retries = 2
    # "獲得8張票券！ / 關閉" appears after a ticket ad; close it like a reward dialog.
    dialog_terms = BaseApp.dialog_terms + ("張票券", "枚金幣")
    dialog_strong_terms = BaseApp.dialog_strong_terms + ("張票券", "枚金幣")
    challenge_timeout = 60.0
    max_rewards = 40
    max_repeat_per_target = 40
    launch_wait = 8.0
    ad_min_watch = 10.0
    ad_timeout = 100.0
    # Stop trying the 紅利 (ad) option after this many failures in a row and
    # take the normal reward instead ("先紅利再普通").
    max_bonus_failures = 2
    ad_banner_markers = ("ad", "sponsored", "sponsoredby", "開始遊玩")
    ad_banner_distance = 300

    # ------------------------------------------------------------ candidates

    def _candidate_allowed(self, candidate: Target, snapshot: Snapshot) -> bool:
        """The real buttons are wide, centred buttons; the adjoe banner that also
        says "獲得金幣!!" sits right of centre next to an "AD" / "Sponsored" label."""
        width, _ = self._dims(snapshot)
        cx, cy = candidate.center
        if not (width * 0.25 <= cx <= width * 0.75):
            return False
        if self._is_challenge(snapshot):
            return False  # handled by _handle_challenge (grey until FINISH)
        for line in snapshot.ocr.lines:
            value = normalize_loose(line.text)
            if not any(value == marker or value.startswith(marker) for marker in self.ad_banner_markers):
                continue
            if abs(line.center[1] - cy) <= self.ad_banner_distance:
                return False
        return True

    # ------------------------------------------------------------ choice sheet

    def _parse_choice_sheet(self, snapshot: Snapshot) -> ChoiceSheet | None:
        _, height = self._dims(snapshot)
        amounts: list[OcrLine] = []
        bonus_label = skip_label = cancel = None
        for line in snapshot.ocr.lines:
            value = normalize_loose(line.text)
            if value == "紅利":
                bonus_label = line
            elif "跳過廣告" in value:
                skip_label = line
            elif value == "取消":
                cancel = line
            if AMOUNT_RE.search(value) and len(value) <= 10 and line.center[1] > height * 0.4:
                amounts.append(line)
        if not amounts or (bonus_label is None and skip_label is None and cancel is None):
            return None

        def below(label: OcrLine | None, limit: float) -> OcrLine | None:
            if label is None:
                return None
            hits = [a for a in amounts if label.bounds.y1 - 20 <= a.center[1] <= label.bounds.y2 + limit]
            return min(hits, key=lambda a: a.center[1]) if hits else None

        skip = below(skip_label, height * 0.06)
        bonus = below(bonus_label, height * 0.08)
        if bonus is skip:
            bonus = None
        others = [a for a in amounts if a is not skip and a is not bonus]
        normal = max(others, key=lambda a: a.center[1]) if others else None

        def target(line: OcrLine | None, source: str) -> Target | None:
            return Target(text=line.text, bounds=line.bounds, score=100, source=source) if line else None

        return ChoiceSheet(target(bonus, "choice_bonus"), target(normal, "choice_normal"), target(cancel, "choice_cancel"))

    # ------------------------------------------------------------ reward check

    @staticmethod
    def _coin_balance(snapshot: Snapshot) -> int | None:
        """Coin counter at the top left ("510"), if readable."""
        width = snapshot.ocr.width or 1220
        height = snapshot.ocr.height or 2712
        min_y = height * 0.035
        max_y = height * (260 / 2712)
        min_x = width * (150 / 1220)
        max_x = width * (500 / 1220)
        for line in snapshot.ocr.lines:
            if ":" in line.text or "：" in line.text:
                continue
            if min_y <= line.bounds.y1 < max_y and min_x < line.bounds.x1 < max_x:
                digits = re.sub(r"\D", "", line.text)
                if digits:
                    return int(digits)
        return None

    def _confirm_reward_dialog(self, label: str, before_coins: int | None) -> bool:
        """After an ad: close "獲得60枚金幣！／獲得8張票券！" and report whether a reward
        was really given (dialog seen, or the coin counter went up)."""
        for index in range(3):
            snapshot = self.capture(f"{label}_reward_{index}")
            target = self._find_dialog_confirm(snapshot)
            if target is not None:
                self.logger.event("reward_dialog", app=self.key, text=target.text, center=target.center)
                self.adb.tap(*target.center)
                time.sleep(1.2)
                return True
            coins = self._coin_balance(snapshot)
            if before_coins is not None and coins is not None and coins > before_coins:
                return True
            time.sleep(2.0)
        return False

    def _late_ad_rewarded(self, outcome: str, before: Snapshot, label: str) -> bool:
        """Late-starting ads go through the base class; count them only with the
        reward dialog / coin increase (run_20261111_123159 counted 2 that paid nothing)."""
        if outcome not in ("ad_closed", "ad_ended"):
            if outcome == "ad_timeout":
                self._after_load_failure(label)
            return False
        if self._confirm_reward_dialog(label, self._coin_balance(before)):
            self._load_failures = 0
            return True
        self.logger.console(f"[{self.name}] 廣告結束但沒有看到獲得獎勵畫面，不計入")
        self.logger.event("ad_reward_not_seen", app=self.key, outcome=outcome, late=True)
        self._after_load_failure(label)
        return False

    def after_reward(self, before: Snapshot, label: str, expect_ad: bool = False) -> str:
        before_coins = self._coin_balance(before)
        outcome = self._after_reward_choice(before, label, expect_ad)
        if outcome in ("ad_closed", "ad_ended", "confirmed"):
            if self._confirm_reward_dialog(label, before_coins) or outcome == "confirmed":
                self._load_failures = 0
                return outcome
            # 載入中… then nothing (no ad loaded / nothing left): run_20261110_140932
            # counted 3 such "ads" while the coins stayed at 680.
            self.logger.console(f"[{self.name}] 廣告結束但沒有看到獲得獎勵畫面，不計入")
            self.logger.event("ad_reward_not_seen", app=self.key, outcome=outcome)
            self._after_load_failure(label)
            return "info_dialog"
        if outcome == "ad_timeout":
            self._after_load_failure(label)
        return outcome

    # The app's own hint on a stuck "載入中…" is to restart it; after this many
    # failed ads in a row it is restarted (force-stop of LINE 散步趣 only).
    restart_after_failures = 2
    max_restarts = 2

    def _after_load_failure(self, label: str) -> None:
        snapshot = self.capture(f"{label}_load_fail")
        if self._is_loading(snapshot):
            self._cancel_loading(snapshot)
        self._load_failures = getattr(self, "_load_failures", 0) + 1
        restarts = getattr(self, "_restarts", 0)
        if self._load_failures < self.restart_after_failures or restarts >= self.max_restarts:
            return
        self._restarts = restarts + 1
        self._load_failures = 0
        self.logger.console(f"[{self.name}] 廣告連續載入失敗，重新啟動 App（第 {self._restarts} 次）")
        self.logger.event("app_restart", app=self.key, count=self._restarts)
        try:
            self.adb.restart_app(self.package)
            self.adb.wait_for_package(self.package, timeout=self.launch_wait + 6)
            time.sleep(self.launch_wait)
            self.ensure_ready()
            tab = getattr(self, "_current_tab", None)
            if tab:
                self.open_tab(tab)
        except AdbError as exc:
            self.logger.event("app_restart_error", app=self.key, error=str(exc))

    def _is_loading(self, snapshot: Snapshot) -> bool:
        text = normalize_loose(snapshot.ocr.text)
        return any(marker in text for marker in self.loading_markers)

    def _cancel_loading(self, snapshot: Snapshot) -> None:
        cancel = next((l for l in snapshot.ocr.lines if normalize_loose(l.text) == "取消"), None)
        if cancel is None:
            return
        self.logger.event("loading_cancel", app=self.key)
        self.adb.tap(*cancel.center)
        time.sleep(1.5)

    def handle_ad(self, assume_ad: bool = False) -> str:
        """Sit out 「載入中…」 first, so it does not count as watching the ad."""
        if self.loading_max_wait is not None and not self._wait_loading():
            return "ad_ended"  # after_reward sees no reward dialog: not counted, tried again
        return super().handle_ad(assume_ad)

    def _wait_loading(self) -> bool:
        """False when the overlay was still there after loading_max_wait and was cancelled."""
        start = time.monotonic()
        paused = self.control.paused_seconds
        index = 0
        while True:
            self.control.checkpoint()
            snapshot = self.capture(f"loading_{index:02d}")
            index += 1
            if not self._is_loading(snapshot):
                return True
            waited = time.monotonic() - start - (self.control.paused_seconds - paused)
            if waited >= self.loading_max_wait:
                self.logger.console(f"[{self.name}] 廣告載入 {round(waited)} 秒仍未開始，取消後重試")
                self.logger.event("loading_timeout", app=self.key, waited=round(waited, 1))
                self._cancel_loading(snapshot)
                return False
            time.sleep(2.0)

    choice_ad_start_timeout = 20.0

    def _follow_choice(self, after: Snapshot, label: str, reason: str, default: str = "changed") -> str:
        """After tapping an option: the ad can start 6+ s later (run_20261110_142130
        left too early and the ad that followed was never counted). Watch until an
        ad starts or the reward dialog shows, up to choice_ad_start_timeout."""
        deadline = time.monotonic() + self.choice_ad_start_timeout
        snapshot = after
        index = 0
        while True:
            if self._looks_like_ad(snapshot) or not self._has_app_chrome(snapshot):
                self.logger.event("ad_detected", app=self.key, foreground=snapshot.foreground.component,
                                  reason=reason)
                return self.handle_ad(assume_ad=True)  # we chose an ad option
            if self._find_dialog_confirm(snapshot) is not None:
                return "confirmed"  # reward given directly; after_reward closes the dialog
            if time.monotonic() >= deadline:
                self.logger.event("choice_no_ad_started", app=self.key, reason=reason)
                return default
            time.sleep(2.5)
            snapshot = self.capture(f"{label}_wait_{index:02d}")
            self._last_after = snapshot
            index += 1

    def _after_reward_choice(self, before: Snapshot, label: str, expect_ad: bool = False) -> str:
        time.sleep(self.settle_wait)
        snapshot = self.capture(f"{label}_choice")
        sheet = self._parse_choice_sheet(snapshot)
        if sheet is None:
            return super().after_reward(before, label, expect_ad)
        self._last_after = snapshot
        failures = getattr(self, "_bonus_failures", 0)
        if sheet.bonus is not None and failures < self.max_bonus_failures:
            self.logger.console(f"[{self.name}] 選擇紅利（看廣告）：{sheet.bonus.text!r}")
            self.logger.event("choice_bonus", app=self.key, text=sheet.bonus.text, center=sheet.bonus.center)
            self.adb.tap(*sheet.bonus.center)
            time.sleep(self.settle_wait + 1.0)
            after = self.capture(f"{label}_bonus")
            self._last_after = after
            still = self._parse_choice_sheet(after)
            if still is None:
                self._bonus_failures = 0
                return self._follow_choice(after, label, "bonus_choice")
            self._bonus_failures = failures + 1
            self.logger.console(f"[{self.name}] 紅利廣告目前無法觀看，改收普通獎勵")
            self.logger.event("bonus_unavailable", app=self.key, failures=self._bonus_failures)
            sheet = still
        if sheet.normal is not None:
            self.logger.console(f"[{self.name}] 選擇普通獎勵：{sheet.normal.text!r}")
            self.logger.event("choice_normal", app=self.key, text=sheet.normal.text, center=sheet.normal.center)
            self.adb.tap(*sheet.normal.center)
            # The 時間 tab sheet has a single "▶ 8 獲得" button (play icon): it may
            # still play an ad, so look before counting it as collected.
            time.sleep(self.settle_wait)
            after = self.capture(f"{label}_normal")
            self._last_after = after
            if self._parse_choice_sheet(after) is None:
                return self._follow_choice(after, label, "normal_choice", default="confirmed")
            return "confirmed"
        # Nothing usable on the sheet: close it, treat like "no reward right now".
        if sheet.cancel is not None:
            self.adb.tap(*sheet.cancel.center)
            time.sleep(1.2)
        self.logger.event("choice_nothing_usable", app=self.key)
        return "info_dialog"

    # ------------------------------------------------------------ 抽抽樂 (lottery)
    #
    # Seen 2026-11-10: the 抽抽樂 sheet has
    #   BIG 抽抽樂  "▶ 50張 抽1次"  (ad + 50 tickets, count badge e.g. 44)  left
    #   抽抽樂      "5張 抽1次"     (5 tickets, badge e.g. 441)             right
    #   "▶ 免費抽1次" (ad; then "回復還需 00:59:29", once per hour)
    # A draw plays an animation (SKIP), then "XX枚金幣中獎囉！" with
    # "▶ x1 獲得" / "分享給好友" / "關閉"; only 關閉 is tapped.
    # The free draw first shows "載入中…" and a full-screen in-house ad whose
    # round ✕ (top right) appears after a countdown.

    # User-set priority (2026-11-11): 1) BIG 50張 (time-limited) 2) 免費抽 3) 一般 5張.
    # Each draw picks the first one that is currently on the sheet.
    lottery_order = ("big", "free", "normal")
    lottery_max_draws = 600  # safety cap; the app's own counts stop it first
    # A draw can be followed by a full-screen ad before its result shows; that ad
    # alone took ~150 s in run_20261111_123159 and the result arrived too late.
    lottery_result_timeout = 240.0
    lottery_failures_allowed = 2

    # LINE 散步趣 1.21.0 (phone 1.2.85-1.2.88): the sheet opens slowly, often
    # behind 「載入中…」 and an entry interstitial; the title may be misread.
    lottery_open_wait = 60.0
    max_lottery_entry_ads = 2
    lottery_retap_after = 15.0
    max_lottery_retaps = 2
    LOTTERY_TITLE_MAX_LEN = 6

    @staticmethod
    def _lottery_marker_kinds(snapshot: Snapshot) -> int:
        """How many different kinds of the open sheet's own labels are on screen
        (the home page has none)."""
        kinds: set[str] = set()
        for line in snapshot.ocr.lines:
            value = normalize_loose(line.text)
            if "免費抽" in value:
                kinds.add("free")
            elif value.endswith("抽1次"):
                kinds.add("draw")
            elif value.startswith("回復還需"):
                kinds.add("cooldown")
            elif "查看獎項" in value or "獎項一覽" in value:
                kinds.add("prizes")
        return len(kinds)

    def _lottery_buttons(self, snapshot: Snapshot) -> dict[str, Target] | None:
        """Draw buttons on the open 抽抽樂 sheet, or None if it is not open."""
        width, height = self._dims(snapshot)
        lines = snapshot.ocr.lines
        values = [(line, normalize_loose(line.text)) for line in lines]
        # 1.21.0: the title may carry extra glyphs, anywhere in the top quarter.
        title = any(
            "抽抽樂" in v and len(v) <= self.LOTTERY_TITLE_MAX_LEN and line.center[1] < height * 0.25
            for line, v in values
        )
        # The title may also be misread or missing: two different kinds of the
        # sheet's own labels are proof enough (phone 1.2.88).
        markers = self._lottery_marker_kinds(snapshot)
        if markers == 0 or (not title and markers < 2):
            return None
        buttons: dict[str, Target] = {}
        draws = [line for line, v in values if v.endswith("抽1次") and "免費" not in v]
        for line, v in values:
            if "免費抽1次" in v:
                buttons["free"] = Target(line.text, line.bounds, 100, "lottery_free")
        for line in draws:
            key = "big" if line.center[0] < width / 2 else "normal"
            buttons.setdefault(key, Target(line.text, line.bounds, 100, f"lottery_{key}"))
        return buttons

    def _lottery_cooldowns(self, snapshot: Snapshot) -> dict[str, str]:
        """Countdowns that replace a button: "回復還需 00:15:06" on the left = BIG,
        on the right = the free draw (run_20261111_130140). The script never waits
        for them; it draws the next option instead."""
        width, _ = self._dims(snapshot)
        lines = snapshot.ocr.lines
        cooldowns: dict[str, str] = {}
        for line in lines:
            if not normalize_loose(line.text).startswith("回復還需"):
                continue
            kind = "big" if line.center[0] < width / 2 else "free"
            match = re.search(r"\d{1,2}\s*:\s*\d{2}\s*:\s*\d{2}", line.text)
            if match is None:  # the time can be on its own line just below
                below = [l for l in lines if 0 < l.center[1] - line.center[1] <= 120
                         and abs(l.center[0] - line.center[0]) <= 200]
                match = next((re.search(r"\d{1,2}\s*:\s*\d{2}\s*:\s*\d{2}", l.text) for l in below
                              if re.search(r"\d{1,2}\s*:\s*\d{2}\s*:\s*\d{2}", l.text)), None)
            cooldowns.setdefault(kind, re.sub(r"\s", "", match.group(0)) if match else "")
        return cooldowns

    def _lottery_counts(self, snapshot: Snapshot) -> dict[str, int]:
        """Remaining draws shown as a red badge to the upper right of each ticket
        button (11-11: BIG "47", normal "479"). The normal count is tickets ÷ 5, so
        0 means fewer than 5 tickets are left. Missing / unreadable badges are left out."""
        buttons = self._lottery_buttons(snapshot) or {}
        counts: dict[str, int] = {}
        for kind in ("big", "normal"):
            button = buttons.get(kind)
            if button is None:
                continue
            bx, by = button.center
            for line in snapshot.ocr.lines:
                value = normalize_loose(line.text)
                if not value.isdigit():
                    continue
                lx, ly = line.center
                if by - 220 <= ly <= by - 40 and bx + 60 <= lx <= bx + 320:
                    counts[kind] = int(value)
                    break
        return counts

    def _lottery_result_close(self, snapshot: Snapshot) -> Target | None:
        if not any("中獎" in normalize_loose(line.text) for line in snapshot.ocr.lines):
            return None
        for line in snapshot.ocr.lines:
            if normalize_loose(line.text) == "關閉":
                return Target(line.text, line.bounds, 100, "lottery_close")
        return None

    def _lottery_entry(self, snapshot: Snapshot):
        """The home page's 抽抽樂 label; the open sheet prints 抽抽樂 on its prize
        boxes, which is not the entry (phone 1.2.87 re-tapped the BIG box)."""
        if self._lottery_marker_kinds(snapshot) > 0:
            return None
        entry = None
        for line in snapshot.ocr.lines:
            if normalize_loose(line.text) == "抽抽樂" and line.center[1] < self._dims(snapshot)[1] * 0.8:
                entry = line
        if entry is not None:
            return entry
        # 2026-12-21: Windows OCR read 賓果 and 糖果 but dropped the small 抽抽樂
        # label between them (run_20261221_173700); the 4 icons are evenly spaced.
        row = {normalize_loose(line.text): line for line in snapshot.ocr.lines
               if normalize_loose(line.text) in ("賓果", "糖果")}
        bingo, candy = row.get("賓果"), row.get("糖果")
        if bingo is None or candy is None or abs(bingo.center[1] - candy.center[1]) > 30:
            return None
        if candy.center[0] <= bingo.center[0]:
            return None
        x = (bingo.center[0] + candy.center[0]) // 2
        b = bingo.bounds
        return OcrLine("抽抽樂", Bounds(x - (b.x2 - b.x1) // 2, b.y1, x + (b.x2 - b.x1) // 2, b.y2))

    def _screen_texts(self, event: str, snapshot: Snapshot) -> None:
        """OCR text with positions, to fix a rule that missed this screen."""
        texts = " | ".join(f"{line.text}@{line.center[0]},{line.center[1]}" for line in snapshot.ocr.lines[:60])
        self.logger.event(event, app=self.key, texts=texts)

    def _open_lottery(self) -> Snapshot | None:
        snapshot = self.capture("lottery_open_before")
        if self._lottery_buttons(snapshot) is not None:
            return snapshot
        entry = self._lottery_entry(snapshot)
        if entry is None:
            self.logger.event("lottery_entry_not_found", app=self.key)
            return None
        # The label sits under the icon; tap the icon.
        x, y = entry.center
        self.adb.tap(x, max(0, y - 70))
        # 1.21.0 (phone 1.2.85-1.2.87): wait up to 60 s for the sheet, never
        # cancel 「載入中…」, sit out up to two entry ads, tap again when the home
        # page is still there 15 s after a tap; the home page is never an ad.
        started = last_tap = time.monotonic()
        entry_ads = retaps = index = 0
        texts_logged = False
        while time.monotonic() - started < self.lottery_open_wait:
            time.sleep(2.0)
            snapshot = self.capture("lottery_open" if index == 0 else f"lottery_open_retry{index}")
            index += 1
            if self._lottery_buttons(snapshot) is not None:
                if index > 1 or entry_ads:
                    self.logger.event(
                        "lottery_open_late", app=self.key, waited=round(time.monotonic() - started, 1),
                        entry_ads=entry_ads, retaps=retaps,
                    )
                return snapshot
            if "載入中" in normalize_loose(snapshot.ocr.text):
                last_tap = time.monotonic()
                continue
            foreign = bool(snapshot.foreground.package) and snapshot.foreground.package != self.package
            home_entry = None if foreign else self._lottery_entry(snapshot)
            if home_entry is not None:
                if time.monotonic() - last_tap >= self.lottery_retap_after and retaps < self.max_lottery_retaps:
                    retaps += 1
                    hx, hy = home_entry.center
                    self.logger.event("lottery_open_retap", app=self.key, count=retaps, x=hx, y=max(0, hy - 70))
                    self.adb.tap(hx, max(0, hy - 70))
                    last_tap = time.monotonic()
                continue
            if not foreign and self._lottery_marker_kinds(snapshot) > 0:
                # The sheet's labels without the sheet being recognised: never an
                # entry ad; keep its text so the rule can be fixed from the log.
                if not texts_logged:
                    texts_logged = True
                    self._screen_texts("lottery_sheet_unrecognised", snapshot)
                continue
            ad_on_screen = self._looks_like_ad(snapshot) or (
                foreign and snapshot.foreground.package in REMOTE_AD_HOSTS
            )
            if ad_on_screen and entry_ads < self.max_lottery_entry_ads:
                entry_ads += 1
                self.logger.console(f"[{self.name}] 抽抽樂：先看完入口廣告")
                self.logger.event("lottery_entry_ad", app=self.key, count=entry_ads)
                t0 = time.monotonic()
                self.handle_ad(assume_ad=True)
                started += time.monotonic() - t0
                last_tap = time.monotonic()
                snapshot = self.capture(f"lottery_open_after_ad{entry_ads}")
                if self._lottery_buttons(snapshot) is not None:
                    self.logger.event(
                        "lottery_open_late", app=self.key, waited=round(time.monotonic() - started, 1),
                        entry_ads=entry_ads, retaps=retaps,
                    )
                    return snapshot
        if self._lottery_buttons(snapshot) is None:
            self._screen_texts("lottery_open_failed_screen", snapshot)
            return None
        return snapshot

    def _wait_lottery_result(self, label: str) -> Snapshot | None:
        """After tapping a draw button: get through ads / animation to the result."""
        start = time.monotonic()
        tried_close: list[tuple[int, int]] = []
        index = 0
        while time.monotonic() - start < self.lottery_result_timeout:
            time.sleep(2.5)
            snapshot = self.capture(f"{label}_{index:02d}")
            index += 1
            close = self._lottery_result_close(snapshot)
            if close is not None:
                return snapshot
            foreground = snapshot.foreground.package
            if (foreground and foreground != self.package) or self._looks_like_ad(snapshot):
                # A real ad SDK screen or a redirect: the normal ad flow handles it.
                self.handle_ad()
                continue
            skip = next((l for l in snapshot.ocr.lines if normalize_loose(l.text) == "skip"), None)
            if skip is not None:
                self.adb.tap(*skip.center)
                continue
            elapsed = time.monotonic() - start
            on_sheet = self._lottery_buttons(snapshot) is not None  # its own ✕ closes the sheet
            if not on_sheet and not self._has_app_chrome(snapshot) and elapsed >= self.ad_min_watch:
                # Full-screen in-house ad: close it once its ✕ shows up.
                # Only the round ✕ found in the image: OCR words such as the
                # "取消" under "載入中…" would cancel the ad instead.
                for target in self._find_close_targets(snapshot):
                    if target.source not in ("corner_close", "image_x"):
                        continue
                    cx, cy = target.center
                    if any(math.hypot(cx - tx, cy - ty) < 30 for tx, ty in tried_close):
                        continue
                    tried_close.append(target.center)
                    self.logger.console(f"[{self.name}] 關閉抽獎廣告：{target.center}")
                    self.logger.event("lottery_ad_close", app=self.key, center=target.center, source=target.source)
                    self.adb.tap(*target.center)
                    break
            if on_sheet and elapsed >= 20:
                # Back on the sheet without a result: the draw did not start. If the
                # ad is stuck on "載入中…" (run_20261110_142130), cancel it so the
                # next draw is not tapped under the overlay.
                cancel = next((l for l in snapshot.ocr.lines if normalize_loose(l.text) == "取消"), None)
                if cancel is not None:
                    self.logger.event("lottery_loading_cancel", app=self.key)
                    self.adb.tap(*cancel.center)
                    time.sleep(1.5)
                return None
        return None

    def _collect_lottery(self, result) -> None:
        snapshot = self._open_lottery()
        if snapshot is None:
            self.logger.console(f"[{self.name}] 找不到抽抽樂，略過抽獎")
            return
        self.logger.console(f"[{self.name}] 開始抽抽樂（BIG 50張 → 免費抽 → 一般 5張）")
        failures = {kind: 0 for kind in self.lottery_order}
        draws = 0
        while draws < self.lottery_max_draws:
            self.control.checkpoint()
            buttons = self._lottery_buttons(snapshot) or {}
            counts = self._lottery_counts(snapshot)
            for used_up in [k for k, n in counts.items() if n <= 0]:
                buttons.pop(used_up, None)
            kind = next(
                (k for k in self.lottery_order if k in buttons and failures[k] < self.lottery_failures_allowed),
                None,
            )
            if kind is None:
                # BIG and the free draw are gone (used up / cooling down), and the
                # normal draw has no tickets left (badge 0 = fewer than 5 tickets).
                reason = "一般抽獎券不足 5 張" if counts.get("normal") == 0 else "沒有可抽的選項"
                self.logger.console(f"[{self.name}] {reason}，抽抽樂結束（共抽 {draws} 次）")
                self.logger.event("lottery_done", app=self.key, reason=reason, draws=draws, counts=counts)
                if counts.get("normal") == 0:
                    # Phone rule (S35): tickets low ends the whole sequence, back to home.
                    result.skipped_reason = "lottery_tickets_low"
                    result.stop_all = True
                    self.logger.event("lottery_tickets_low", app=self.key, draws=draws)
                    self.adb.keyevent("HOME")
                break
            cooldowns = self._lottery_cooldowns(snapshot)
            waiting = {k: t for k, t in cooldowns.items() if k not in buttons}
            if waiting and waiting != getattr(self, "_told_cooldowns", None):
                # Never wait for a countdown: say so once and draw the next option.
                self._told_cooldowns = dict(waiting)
                names = {"big": "BIG", "free": "免費抽"}
                parts = "、".join(f"{names[k]} 倒數中（{t or '?'}）" for k, t in waiting.items())
                self.logger.console(f"[{self.name}] {parts}，不等待，先抽其他")
                self.logger.event("lottery_cooldown", app=self.key, cooldowns=waiting)
            if kind == "normal" and "normal" in counts:
                self.control.set_status(f"{self.name}：一般抽獎剩 {counts['normal']} 次")
            target = buttons[kind]
            names = {"free": "免費抽", "big": "BIG 抽抽樂", "normal": "一般抽抽樂"}
            self.logger.console(f"[{self.name}] {names[kind]}：{target.text!r} @ {target.center}")
            self.logger.event("lottery_draw", app=self.key, kind=kind, center=target.center)
            self.adb.tap(*target.center)
            result.tapped.append(f"抽抽樂:{kind}")
            draws += 1
            outcome = self._wait_lottery_result(f"lottery_{kind}_{draws}")
            if outcome is None:
                failures[kind] += 1
                self.logger.event("lottery_no_result", app=self.key, kind=kind, failures=failures[kind])
                snapshot = self.capture("lottery_after_fail")
                if self._lottery_buttons(snapshot) is None:
                    snapshot = self._open_lottery()
                    if snapshot is None:
                        break
                continue
            failures[kind] = 0
            prize = next((l.text for l in outcome.ocr.lines if "中獎" in normalize_loose(l.text)), "")
            self.logger.event("lottery_prize", app=self.key, kind=kind, prize=prize)
            close = self._lottery_result_close(outcome)
            if close is not None:
                self.adb.tap(*close.center)
                time.sleep(1.5)
            self._reward_done(result, f"lottery_{kind}")
            snapshot = self.capture("lottery_sheet")
            if self._lottery_buttons(snapshot) is None:
                snapshot = self._open_lottery()
                if snapshot is None:
                    break

    def _collect_tabs(self, result, dry_run: bool, max_rewards: int | None) -> None:
        self._result = result  # popups such as 突擊挑戰 are counted from helpers
        super()._collect_tabs(result, dry_run, max_rewards)

    # ------------------------------------------------------------ leftovers

    def _close_lottery_sheet(self, snapshot: Snapshot) -> bool:
        """Tap the sheet's round ✕ (top right); BACK if it cannot be seen."""
        from ..vision import find_x_close

        width, height = self._dims(snapshot)
        top_right = [(int(width * 0.6), int(height * 0.06), width, int(height * 0.2))]
        hits = find_x_close(snapshot.image, width, height, regions=top_right)
        if hits:
            self.adb.tap(*hits[0].center)
            self.logger.event("lottery_sheet_close", app=self.key, center=hits[0].center)
        else:
            self.adb.keyevent("BACK")
            self.logger.event("lottery_sheet_back", app=self.key)
        time.sleep(1.5)
        return True

    # 突擊挑戰 ("stand up for a few seconds"): a popup whose "獲得金幣" is grey
    # during a countdown and turns red after "FINISH!" (run_20261110_140123).

    @staticmethod
    def _is_challenge(snapshot: Snapshot) -> bool:
        return any("突擊挑戰" in normalize_loose(line.text) for line in snapshot.ocr.lines)

    def _handle_challenge(self, snapshot: Snapshot) -> bool:
        if not self._is_challenge(snapshot):
            return False
        self.logger.console(f"[{self.name}] 出現突擊挑戰，等挑戰結束再領取")
        self.logger.event("challenge_seen", app=self.key)
        width, height = self._dims(snapshot)
        deadline = time.monotonic() + self.challenge_timeout
        while True:
            # "FINISH!" (stand-up variant) or "…下次再挑戰看看吧" (10-second deep-breath
            # variant, run_20261111_123159, which never shows FINISH).
            text = normalize_loose(snapshot.ocr.text)
            finished = "finish" in text or "下次再" in text
            button = next(
                (l for l in snapshot.ocr.lines
                 if "獲得金幣" in normalize_loose(l.text) and l.center[1] > height * 0.6),
                None,
            )
            if finished and button is not None:
                self.logger.console(f"[{self.name}] 突擊挑戰結束，領取：{button.text!r}")
                self.logger.event("challenge_claim", app=self.key, center=button.center)
                self.adb.tap(*button.center)
                outcome = self.after_reward(snapshot, "challenge")
                result = getattr(self, "_result", None)
                if outcome in ("ad_closed", "ad_ended", "ad_timeout"):
                    self._after_ad_cleanup()
                if result is not None and outcome in ("ad_closed", "ad_ended", "confirmed"):
                    if outcome != "confirmed":
                        result.ads_closed += 1
                    self._reward_done(result, "challenge")
                return True
            if time.monotonic() >= deadline:
                from ..vision import find_x_close

                region = [(int(width * 0.6), int(height * 0.25), width, int(height * 0.42))]
                hits = find_x_close(snapshot.image, width, height, regions=region)
                if hits:
                    self.adb.tap(*hits[0].center)
                else:
                    self.adb.keyevent("BACK")
                self.logger.event("challenge_closed", app=self.key)
                time.sleep(1.5)
                return True
            time.sleep(3.0)
            snapshot = self.capture("challenge_wait")
            if not self._is_challenge(snapshot):
                return True

    max_event_popup_closes = 6

    def _close_event_popup(self, snapshot: Snapshot) -> bool:
        """Close an event popup (「限時幸運獎勵機會!」) with its X; it covers the page at
        every app start (run_20261228_172613). Its 立即前往報名 is never tapped."""
        if "不再顯示" not in normalize_loose(snapshot.ocr.text):
            return False
        closes = getattr(self, "_event_popup_closes", 0)
        if closes >= self.max_event_popup_closes:
            return False
        from ..vision import find_x_close

        width, height = self._dims(snapshot)
        region = (int(width * 0.6), int(height * 0.16), width, int(height * 0.26))
        # 0.8: the X scores 0.87, letters of the title up to 0.71.
        hits = find_x_close(snapshot.image, width, height, threshold=0.8, regions=[region])
        if not hits:
            self.logger.event("event_popup_no_x", app=self.key)
            return False
        self._event_popup_closes = closes + 1
        center = max(hits, key=lambda hit: hit.score).bounds.center
        self.logger.console(f"[{self.name}] 關閉活動視窗")
        self.logger.event("event_popup_closed", app=self.key, center=center)
        self.adb.tap(*center)
        time.sleep(1.5)
        return True

    def _clear_overlays(self, snapshot: Snapshot) -> bool:
        """Close sheets left open (e.g. by the user) that hide the tabs. True if one was closed."""
        if self._handle_challenge(snapshot) or self._close_event_popup(snapshot):
            return True
        reward = self._find_dialog_confirm(snapshot)
        if reward is not None:
            # "獲得60枚金幣！ / 關閉": a tab tap made under it was lost (140932).
            self.adb.tap(*reward.center)
            time.sleep(1.2)
            return True
        close = self._lottery_result_close(snapshot)
        if close is not None:
            self.adb.tap(*close.center)
            time.sleep(1.5)
            return True
        if self._lottery_buttons(snapshot) is not None:
            self.logger.console(f"[{self.name}] 畫面停在抽抽樂，先關閉")
            return self._close_lottery_sheet(snapshot)
        sheet = self._parse_choice_sheet(snapshot)
        if sheet is not None and sheet.cancel is not None:
            self.logger.console(f"[{self.name}] 畫面停在獎勵選項，先按取消")
            self.adb.tap(*sheet.cancel.center)
            time.sleep(1.2)
            return True
        return False

    def ensure_ready(self) -> None:
        for index in range(3):
            if not self._clear_overlays(self.capture(f"overlay_{index}")):
                break
        super().ensure_ready()

    def open_tab(self, tab: str) -> bool:
        opened = self._open_tab_once(tab)
        if opened:
            return True
        # Stuck on another bottom tab (精選 survey page): tap 集點 first, then retry once.
        snapshot = self.capture(f"tab_{tab}_points")
        _, height = self._dims(snapshot)
        points = next(
            (
                line for line in snapshot.ocr.lines
                if normalize_loose(line.text) == "集點" and line.bounds.y1 >= height * 0.85
            ),
            None,
        )
        if points is None:
            return False
        self.logger.event("line_points_tab", app=self.key, tab=tab, center=points.center)
        if not self._tap_checked(points.center, "集點", "tab"):
            return False
        time.sleep(2.0)
        return self._open_tab_once(tab)

    def _open_tab_once(self, tab: str) -> bool:
        self._current_tab = tab
        snapshot = self.capture(f"tab_{tab}_overlay")
        if self._clear_overlays(snapshot):
            self.logger.event("overlay_closed_before_tab", app=self.key, tab=tab)
        self._rescanned = False
        opened = super().open_tab(tab)
        if opened and not self._on_tab(self.capture(f"tab_{tab}_check"), tab):
            # A dialog that appeared late swallowed the tap: clear it and tap again.
            self.logger.event("tab_not_switched", app=self.key, tab=tab)
            retry = self.capture(f"tab_{tab}_retry")
            self._clear_overlays(retry)
            point = self.scale_point(self.tab_points[tab])
            # The fallback point may be an ad banner (12-04 phone log): same checks
            # as the base fallback, and judge a redirect right after the tap.
            if not self._fallback_allowed(retry, tab, point):
                return False
            if not self._tap_checked(point, tab, "tab"):
                return False
            return self._watch_after_tab_tap(tab, fallback=True)
        return opened

    TAB_MARKERS = {
        "首頁": ("速度x3", "獲得金幣"),
        "步數": ("今天的步數",),
        "時間": ("獲得票券",),
    }

    def _on_tab(self, snapshot: Snapshot, tab: str) -> bool:
        text = normalize_loose(snapshot.ocr.text)
        if tab == "時間" and "今天的步數" in text:
            return False
        markers = self.TAB_MARKERS.get(tab, ())
        return not markers or any(normalize_loose(m) in text for m in markers)

    # ------------------------------------------------------------ OCR misses

    def _recover_main_screen(self, snapshot: Snapshot) -> bool:
        if self._handle_challenge(snapshot) or self._close_event_popup(snapshot):
            return True
        if super()._recover_main_screen(snapshot):
            return True
        if getattr(self, "_rescanned", False):
            return False
        # OCR once missed the white "獲得票券" on the red button (11-10): nudge the
        # page a little and look again before deciding this tab is done.
        self._rescanned = True
        width, height = self._dims(snapshot)
        self.adb.swipe(width // 2, int(height * 0.62), width // 2, int(height * 0.55), 300)
        time.sleep(1.2)
        return True


class LineLotteryApp(LineWalkApp):
    """LINE 散步趣［抽抽樂］as its own option (user request, 2026-11-11).

    抽抽樂 is special (it spends tickets and plays its own ads), so it is not
    part of the normal collection and not included in "全部"; pick it on its own.
    Only the lottery runs here: BIG 50張 → 免費抽 → 一般 5張.
    """

    key = "linelottery"
    count_direct_claims = False
    name = "LINE 散步趣［抽抽樂］"
    include_in_all = False
    info_dialog_terms = ()  # like the phone's LINE_LOTTERY profile
    # The draw flow has its own waits for 「載入中…」 (_wait_lottery_result).
    ad_hard_markers = BaseApp.ad_hard_markers + ("載入中",)
    loading_max_wait = None

    def _collect_tabs(self, result, dry_run: bool, max_rewards: int | None) -> None:
        self._result = result
        if not self.launch():
            result.errors.append("app did not reach the foreground")
            return
        result.launched = True
        self.ensure_ready()
        if not dry_run:
            self._collect_lottery(result)
