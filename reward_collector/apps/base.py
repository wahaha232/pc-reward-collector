from __future__ import annotations

import re
import time
from dataclasses import dataclass, field
from pathlib import Path

from ..action_gate import GatedAdb
from ..adb import Adb, AdbError
from ..ad_actions import is_next_ad_label
from ..grey_buttons import MIN_SAMPLES as GREY_MIN_SAMPLES, NoRewardTracker, grey_verdict
from ..auto_resume import (
    MAX_AUTO_PAUSE,
    REASON_KEYGUARD,
    REASON_TOUCH,
    REASON_USER_LEFT,
    can_auto_resume,
    pause_times_out,
    user_left_resume,
)
from ..claim_rules import (
    REFUSAL_CLOSE_TERMS,
    find_exact,
    is_claim_question,
    is_received_sheet,
    success_text,
    received_sheet_recount,
    refusal_text,
)
from ..close_detection import close_token, is_edge_position, is_store_cta, score_close
from ..control import Control
from ..ad_rules import (
    MAX_CONSECUTIVE_NO_FILL,
    MAX_KEEP_WATCH_TAPS,
    MINTEGRAL_PLACEHOLDER_WAIT,
    MOTION_PROGRESS_MAX,
    NO_PROGRESS_SECONDS,
    MAX_PLAY_ENDCARD_TAPS,
    MAX_PLAY_SHEET_DISMISSALS,
    MAX_SURVEY_BACKS,
    MAX_SURVEY_SKIPS,
    MOLOCO_AD_TIMEOUT,
    PLAY_ENDCARD_GRACE,
    SURVEY_BACK_EVERY,
    find_keep_watching,
    find_play_endcard_button,
    find_survey_skip,
    has_play_install_sheet,
    in_remote_control_band,
    is_ad_survey,
    has_mintegral_reward_countdown,
    image_moved,
    is_mintegral_placeholder,
    is_play_store_endcard,
    is_remote_ad_surface,
    is_stuck,
    screen_signature,
)
from ..redirect import KNOWN_LAUNCHERS, classify_destination, is_unsafe_reward_text, should_block_redirect
from ..redirect_judge import STORE_OR_BROWSER
from ..redirect_judge import is_users_app
from ..runlog import RunLog
from ..ocr import OcrLine, OcrResult
from ..screen import Snapshot, Target, capture
from ..ui import Bounds, normalize_loose
from ..vision import find_corner_buttons, find_next_arrows, find_template, find_x_close

AD_OUTCOMES = frozenset({"ad_closed", "ad_ended", "ad_timeout"})


@dataclass(frozen=True)
class TabScroll:
    """How to scroll a tab's page to find more reward buttons (S22)."""

    pages: int
    horizontal: bool = False
    at_y: float = 0.5


MAX_SUB_PAGE_REOPENS = 2


class RewardTargetReached(Exception):
    """Raised inside collect() once --stop-after rewards have been collected."""


class RunTimeout(Exception):
    """One app ran longer than MAX_RUN_SECONDS with a reward target set (S35)."""


@dataclass
class CollectResult:
    app: str
    package: str
    launched: bool = False
    candidates: list[str] = field(default_factory=list)
    tapped: list[str] = field(default_factory=list)
    ads_closed: int = 0
    rewards: int = 0
    errors: list[str] = field(default_factory=list)
    skipped_reason: str = ""
    unconfirmed: int = 0
    stop_all: bool = False  # do not open the next app (S35)

    def as_dict(self) -> dict:
        return {
            "app": self.app,
            "package": self.package,
            "launched": self.launched,
            "candidates": self.candidates,
            "tapped": self.tapped,
            "ads_closed": self.ads_closed,
            "rewards": self.rewards,
            "errors": self.errors,
            "skipped_reason": self.skipped_reason,
            "unconfirmed": self.unconfirmed,
            "stop_all": self.stop_all,
        }


def split_line(line: OcrLine, pattern: re.Pattern[str]) -> list[OcrLine]:
    """Cut one OCR line into one box per pattern match (phone CollectorRules.splitBox)."""
    text = line.text
    if not text:
        return [line]
    found = list(pattern.finditer(text))
    if not found:
        return [line]

    def label(match: re.Match[str]) -> str:
        value = next((g for g in match.groups() if g is not None), match.group(0))
        return re.sub(r"\s+", "", value).lower()

    if len(found) == 1 and label(found[0]) == text.strip().lower():
        return [line]
    box = line.bounds
    width = box.x2 - box.x1
    pieces = []
    for match in found:
        left = box.x1 + width * match.start() // len(text)
        right = box.x1 + width * match.end() // len(text)
        pieces.append(OcrLine(text=label(match), bounds=Bounds(left, box.y1, max(right, left + 1), box.y2)))
    return pieces


class BaseApp:
    key = ""
    name = ""
    package = ""
    touch = None
    use_nodes = False
    collection_tabs: tuple[str, ...] = ()
    tab_points: dict[str, tuple[int, int]] = {}
    # Multi-step tabs ({"步行": ("首頁", "步行")}), page scrolling and words only
    # a sub-page (no bottom tab bar) shows (S22).
    tab_paths: dict[str, tuple[str, ...]] = {}
    tab_scrolls: dict[str, TabScroll] = {}
    alt_chrome_terms: tuple[str, ...] = ()
    # S23: "完成" of a received sheet, screens that must never be touched, and
    # whether a reward button that just vanished counts as a collected reward.
    done_terms: tuple[str, ...] = ()
    blocker_screens: dict[str, str] = {}
    count_direct_claims = True
    # S25 (HAHAGO): skip buttons that gave nothing this round / grey done buttons.
    skip_no_reward_repeat = False
    skip_grey_buttons = False
    reward_terms: tuple[str, ...] = ()
    avoid_terms: tuple[str, ...] = ()
    exact_terms: tuple[str, ...] = ()
    unavailable_pairs: tuple[tuple[str, str], ...] = ()
    status_terms: tuple[str, ...] = (
        "準備中",
        "距離下次",
        "還有",
        "分鐘",
        "小時",
        "剩餘",
        "已結束",
        "尚未開始",
        "活動期間",
        "今日已",
        "今天還可以",
        "明日再",
        "明天恢復",
        "下次抽獎",
    )
    popup_safe_terms: tuple[str, ...] = (
        "以後再說",
        "下次再說",
        "今日不再提醒",
        "不再提醒",
        "No thanks",
        "Not now",
    )
    popup_context_terms: tuple[str, ...] = (
        "知道了",
        "稍後",
        "不同意",
        "Later",
    )
    popup_generic_terms: tuple[str, ...] = (
        "關閉",
        "略過",
        "跳過",
        "Close",
        "Skip",
    )
    popup_terms: tuple[str, ...] = popup_safe_terms
    close_terms: tuple[str, ...] = (
        "關閉",
        "略過",
        "跳過",
        "關閉廣告",
        "Close",
        "Skip",
        "Skip Ad",
        "Dismiss",
        "[close]",
    )
    ad_markers: tuple[str, ...] = (
        "廣告",
        "觀看廣告",
        "觀看影片",
        "Sponsored",
        "Learn more",
        "LEARN MORE",
        "Skip Ad",
        "廣告剩餘",
        "[close]",
    )
    ad_hard_markers: tuple[str, ...] = (
        "Sponsored",
        "Skip Ad",
        "廣告剩餘",
        # Reward-countdown banners of in-activity ads ("29s left to be rewarded",
        # run_20261109_132246: the ad played inside jp.paddleinc.walk.MainActivity).
        "to be rewarded",
        "rewarded in",
        "秒後獲得獎勵",
        "秒後可獲得獎勵",
        "秒後可領取獎勵",
    )
    # Words of a "watch an ad" button: if the app's tab bar is gone right after
    # tapping one, an ad is playing even when no marker can be read.
    ad_button_words: tuple[str, ...] = ("廣告", "影片", "watch", "video")
    chrome_terms: tuple[str, ...] = ()
    page_markers: tuple[str, ...] = ()
    confirm_terms: tuple[str, ...] = (
        "確定", "確認", "知道了", "OK", "Got it", "Continue", "繼續", "領取", "關閉",
    )
    dialog_terms: tuple[str, ...] = ("恭喜", "成功", "已獲得", "獲得獎勵", "已領取", "您獲得了")
    external_packages: tuple[str, ...] = (
        "com.android.vending",
        "com.google.android.packageinstaller",
        "com.android.chrome",
        "com.kiwibrowser.browser",
        "org.mozilla.firefox",
    )
    max_rewards = 5
    max_repeat_per_target = 2
    include_in_all = True  # part of "全部" / --apps all
    max_next_ads = 8
    BASE_WIDTH = 1220
    BASE_HEIGHT = 2712
    launch_wait = 6.0
    settle_wait = 2.0
    ad_min_watch = 8.0
    ad_timeout = 90.0
    poll_interval = 2.0
    ocr_scale = 2.0

    def __init__(self, adb: Adb, logger: RunLog, control: Control | None = None):
        # Every tap / swipe / BACK must be on the target app (phone ActionGate).
        self.adb = GatedAdb(
            adb,
            self.package,
            logger,
            self.key,
            protected_surface=lambda package: classify_destination(package, self.package) == "SYSTEM",
        )
        self.logger = logger
        self.control = control or Control(enabled=False)
        self.out_dir = logger.app_dir(self.key)
        self.width, self.height = adb.screen_size()
        self._last_ad_frame_at = 0.0
        self._user_left_at = 0.0
        self._touch_seen_at = 0.0
        # The control is shared: each app sets its own check when it is created.
        self.control.resume_check = self._resume_check

    def scale_point(self, pt: tuple[int, int]) -> tuple[int, int]:
        x, y = pt
        return (
            round(x * self.width / self.BASE_WIDTH),
            round(y * self.height / self.BASE_HEIGHT),
        )

    def _point_in_screen(self, pt: tuple[int, int]) -> bool:
        x, y = pt
        return 0 <= x < self.width and 0 <= y < self.height

    def _dims(self, snapshot: Snapshot | None) -> tuple[int, int]:
        """Size of the given screenshot (landscape ads rotate it); falls back to wm size."""
        if snapshot is None:
            return self.width, self.height
        return snapshot.size((self.width, self.height))

    def _valid_tap_bounds(
        self,
        bounds: Bounds,
        max_area_ratio: float = 0.35,
        size: tuple[int, int] | None = None,
    ) -> bool:
        width, height = size or (self.width, self.height)
        return (
            bounds.width > 0
            and bounds.height > 0
            and bounds.x1 >= 0
            and bounds.y1 >= 0
            and bounds.x2 <= width
            and bounds.y2 <= height
            and bounds.area <= int(width * height * max_area_ratio)
        )

    @property
    def tab_avoid(self) -> tuple[str, ...]:
        return tuple(self.tab_points.keys()) + tuple(self.collection_tabs)

    def launch(self) -> bool:
        self.logger.console(f"[{self.name}] 啟動 {self.package}")
        self.logger.event("launch", app=self.key, package=self.package)
        try:
            # Wake the screen; if it is locked, wait for the user instead of failing.
            self._wait_until_usable()
            self.adb.launch(self.package)
            foreground = self.adb.wait_for_package(self.package, timeout=self.launch_wait + 6)
            if foreground.package != self.package:
                self.logger.console(f"[{self.name}] 目前前景為 {foreground.component or 'unknown'}")
                return False
            time.sleep(self.launch_wait)
            return True
        except AdbError as exc:
            self.logger.event("launch_error", app=self.key, error=str(exc))
            raise

    def _notify_user(self, message: str) -> None:
        self.logger.console(f"[{self.name}] {message}")
        self.logger.event("user_notice", app=self.key, message=message)
        self.control.set_status(message)

    def _wait_until_usable(self) -> None:
        waiter = getattr(self.adb, "wait_until_usable", None)
        if callable(waiter):
            waiter(self.control.checkpoint, self._notify_user)
        else:  # simple test doubles
            self.adb.wake()

    MAX_RUN_SECONDS = 3600

    def _check_run_time(self) -> None:
        """With a reward target, one app runs at most an hour (pauses not counted)."""
        started = getattr(self, "_run_started", None)
        if started is None or not getattr(self, "_reward_target", None):
            return
        paused = getattr(self.control, "paused_seconds", 0.0) - getattr(self, "_run_paused_base", 0.0)
        elapsed = time.monotonic() - started - paused
        if elapsed > self.MAX_RUN_SECONDS:
            self.logger.event("run_timeout", app=self.key, seconds=round(elapsed))
            result = getattr(self, "last_result", None)
            if result is not None:
                result.stop_all = True
            raise RunTimeout

    def capture(self, label: str) -> Snapshot:
        self._check_user_touch()
        self.control.checkpoint()
        self._check_run_time()
        paused = getattr(self.control, "paused_seconds", 0.0)
        if paused > getattr(self, "_paused_seen", 0.0):
            # Back from a pause: the screen may have turned off or locked meanwhile.
            self._paused_seen = paused
            self._wait_until_usable()
        self.adb.collapse_statusbar()
        # A run-wide sequence number keeps every screenshot: labels such as ad_00 or
        # popup_0 restart on each call and used to overwrite earlier evidence.
        self._shot_seq = getattr(self, "_shot_seq", 0) + 1
        snapshot = capture(
            self.adb,
            self.out_dir,
            f"{self._shot_seq:03d}_{label}",
            self.logger,
            use_ui_tree=self.use_nodes,
            ocr_scale=self.ocr_scale,
        )
        shots = getattr(self, "_ad_shots", None)
        if shots is not None:
            shots.append(snapshot.image)
        return snapshot

    # Delete the in-between polling screenshots of an ad that ended normally
    # (a full BITWALK day was ~700 MB); the first and last frame are kept, and
    # everything is kept for ads that timed out or were blocked.
    keep_screenshots = False
    PRUNE_OUTCOMES = frozenset({"ad_closed", "ad_ended"})

    def _prune_ad_shots(self, shots: list[Path], outcome: str) -> None:
        if self.keep_screenshots or outcome not in self.PRUNE_OUTCOMES or len(shots) <= 2:
            return
        removed = 0
        freed = 0
        for image in shots[1:-1]:
            for path in (image, image.with_name(image.stem + ".ocr.json"), image.with_name(image.stem + ".ui.xml")):
                try:
                    size = path.stat().st_size
                    path.unlink()
                except OSError:
                    continue
                removed += 1
                freed += size
        if removed:
            self.logger.event("ad_shots_pruned", app=self.key, files=removed, freed_mb=round(freed / 1e6, 1))

    def ensure_ready(self) -> None:
        for index in range(4):
            snapshot = self.capture(f"ready_{index}")
            text = normalize_loose(snapshot.ocr.text)
            if self._looks_like_ad(snapshot):
                self.logger.console(f"[{self.name}] 啟動時偵測到廣告，先關閉")
                self.logger.event("startup_ad", app=self.key)
                self.handle_ad()
                continue
            if not self._has_app_chrome(snapshot) and any(
                normalize_loose(marker) in text for marker in self.page_markers if marker
            ):
                self.logger.console(f"[{self.name}] 回到主畫面")
                self.logger.event("recover_from_page", app=self.key)
                self.adb.keyevent("BACK")
                time.sleep(1.2)
                self.recover_if_needed()
                continue
            if self._has_app_chrome(snapshot) or not self.page_markers:
                return
            time.sleep(2)
        return

    def _has_dialog_context(self, snapshot: Snapshot) -> bool:
        if snapshot.tree is None:
            return False
        for node in snapshot.tree.nodes:
            cls = node.cls.casefold()
            if "dialog" in cls or "popupwindow" in cls or "alertdialog" in cls:
                return True
        return False

    def _next_click_allowed(self, ad_seen: bool, elapsed: float) -> bool:
        return bool(ad_seen) and elapsed >= self.ad_min_watch

    def _after_ad_cleanup(self) -> None:
        """Close the app's own reward dialog left after an ad ("您獲得了BTC！ / 關閉").

        It stayed on screen in run_20261109_132246, hiding the next reward button.
        """
        try:
            self.dismiss_popups()
        except AdbError as exc:
            self.logger.event("after_ad_cleanup_error", app=self.key, error=str(exc))

    # Title words of the app's own help / explanation dialog. It appears instead
    # of an ad when none is available; it is closed but never counted as a reward.
    info_dialog_terms: tuple[str, ...] = ()
    info_dialog_retries = 1
    info_retry_wait = 8.0
    info_close_terms: tuple[str, ...] = ("關閉", "知道了", "確定", "OK", "Close")

    def _find_info_dialog_close(self, snapshot: Snapshot) -> Target | None:
        if not self.info_dialog_terms:
            return None
        width, height = self._dims(snapshot)
        wanted = [normalize_loose(term) for term in self.info_dialog_terms if term]
        anchor = next(
            (line for line in snapshot.ocr.lines if any(term in normalize_loose(line.text) for term in wanted)),
            None,
        )
        if anchor is None:
            return None
        closers = {normalize_loose(term) for term in self.info_close_terms}
        for line in snapshot.ocr.lines:
            cx, cy = line.center
            if normalize_loose(line.text) not in closers:
                continue
            if not (width * 0.2 <= cx <= width * 0.8):
                continue
            if not (anchor.bounds.y1 < cy <= anchor.bounds.y2 + height * 0.6):
                continue
            return Target(text=line.text, bounds=line.bounds, score=100, source="info_dialog_close")
        return None

    # Words of an app dialog whose only safe exit is a round ✕ icon above its
    # text (AHEALTH 「聽聽好話」 survey, 12-17: its one button joins the survey).
    # OCR cannot read the ✕, so it is found by image matching above the text.
    x_dialog_terms: tuple[str, ...] = ()

    def _find_x_dialog_close(self, snapshot: Snapshot) -> Target | None:
        if not self.x_dialog_terms:
            return None
        width, height = self._dims(snapshot)
        wanted = [normalize_loose(term) for term in self.x_dialog_terms if term]
        lines = sorted(snapshot.ocr.lines, key=lambda line: line.bounds.y1)
        anchor = next(
            (
                line for line in lines
                if height * 0.15 <= line.center[1] <= height * 0.85
                and any(term in normalize_loose(line.text) for term in wanted)
            ),
            None,
        )
        if anchor is None:
            return None
        # Walk up through the dialog's text block (lines close together).
        top = anchor.bounds.y1
        for line in reversed([item for item in lines if item.bounds.y1 < anchor.bounds.y1]):
            if top - line.bounds.y2 > 160 or not (width * 0.05 <= line.center[0] <= width * 0.95):
                break
            top = line.bounds.y1
        region = (int(width * 0.04), max(0, top - 330), int(width * 0.96), max(0, top - 10))
        if region[3] - region[1] < 60:
            return None
        found = find_x_close(snapshot.image, width, height, regions=[region])
        if not found:
            self.logger.event("x_dialog_no_close", app=self.key, text=anchor.text)
            return None
        best = found[0]
        return Target(text="[X]", bounds=best.bounds, score=round(best.score * 100), source="x_dialog_close")

    def _find_popup_target(self, snapshot: Snapshot) -> Target | None:
        info_close = self._find_info_dialog_close(snapshot)
        if info_close is not None:
            return info_close
        x_close = self._find_x_dialog_close(snapshot)
        if x_close is not None:
            return x_close
        target = snapshot.find(self.popup_safe_terms, avoid=(), prefer_nodes=self.use_nodes)
        if target is None and self._has_dialog_context(snapshot):
            target = snapshot.find(
                self.popup_context_terms + self.popup_generic_terms,
                avoid=(),
                prefer_nodes=self.use_nodes,
            )
        if target is None and not self._looks_like_ad(snapshot):
            # Reward dialogs ("恭喜…／您獲得了…" with 確定/關閉) are popups too.
            target = self._find_dialog_confirm(snapshot)
        if target is not None and not self._valid_tap_bounds(
            target.bounds, max_area_ratio=0.25, size=self._dims(snapshot)
        ):
            self.logger.event("popup_invalid_bounds", app=self.key, text=target.text)
            return None
        return target

    def dismiss_popups(self) -> None:
        for index in range(3):
            snapshot = self.capture(f"popup_{index}")
            target = self._find_popup_target(snapshot)
            if target is None:
                return
            self.logger.console(f"[{self.name}] 關閉彈窗：{target.text!r}")
            self.logger.event("dismiss_popup", app=self.key, text=target.text, center=target.center)
            self.adb.tap(*target.center)
            time.sleep(1.5)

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

    # ------------------------------------------ tab redirects (S21, 12-04 log)

    TAB_WATCH_SECONDS = 3.0
    TAB_WATCH_POLL = 0.5
    TAB_FALLBACK_AD_WORDS = ("Sponsored", "贊助", "廣告", "AD", "Ad", "安裝", "Install", "下載", "Download", "立即", "開啟")
    SHADE_WAIT_POLL = 1.5
    SHADE_WAIT_MAX = 20

    def _tap_checked(self, point: tuple[int, int], text: str, where: str) -> bool:
        """Tap; a tap refused by the action gate is logged as tap_failed."""
        sent = self.adb.tap(*point)
        if sent is False:
            self.logger.event("tap_failed", app=self.key, text=text, center=point, where=where)
            return False
        return True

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
                "tab_fallback_on_ad", app=self.key, tab=tab, point=point, text=getattr(self, "_fallback_ad_text", "")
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
            if package and package != self.package and package != "com.android.systemui":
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

    def _ensure_target_front(self, snapshot: Snapshot, label: str) -> Snapshot | None:
        """Before looking for rewards: the screenshot must be the target app.

        Returns the snapshot to use, or None when the target cannot be brought back."""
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
        if hasattr(self.adb, "ad_host"):
            self.adb.ad_host = package

    max_recover_store_backs = 2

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
                "recover_store_back", app=self.key, package=store, attempt=attempt + 1,
                returned=package == self.package,
            )
            if package == self.package or package not in STORE_OR_BROWSER:
                return
        self.logger.event("recover_store_fresh", app=self.key, package=store)
        self.adb.keyevent("HOME")
        time.sleep(0.8)
        self.adb.restart_app(self.package)
        self.adb.wait_for_package(self.package, timeout=8)

    attempt_grid = 60
    attempt_text_chars = 6

    @classmethod
    def _attempt_key(cls, candidate: Target) -> str:
        """Key for the per-button repeat limit.

        OCR jitters by a few pixels and misreads tails ("…BTC" / "…BTO"), so an
        exact text+center key let the same button escape max_repeat_per_target.
        Use the start of the label and a coarse grid cell instead.
        """
        cx, cy = candidate.center
        grid = cls.attempt_grid
        prefix = normalize_loose(candidate.text)[: cls.attempt_text_chars]
        return f"{prefix}@{round(cx / grid)},{round(cy / grid)}"

    no_effect_recheck_wait = 3.0
    # A watch-ad button's ad may take this long to load (phone awaitAdStart:
    # 20 s, telling "started late" from "not loaded"). Counted from the tap.
    ad_start_wait = 20.0
    ad_start_poll = 2.0

    def _wait_for_late_ad(self, label: str, expect_ad: bool) -> tuple[Snapshot, bool]:
        """Look again for an ad after a tap that seemed to do nothing."""
        time.sleep(self.no_effect_recheck_wait)
        recheck = self.capture(label)
        late_ad = self._looks_like_ad(recheck)
        if late_ad or not expect_ad or not self._has_app_chrome(recheck):
            return recheck, late_ad
        waited = self.settle_wait + 1.2 + self.no_effect_recheck_wait
        tries = 0
        while waited < self.ad_start_wait:
            time.sleep(self.ad_start_poll)
            waited += self.ad_start_poll
            tries += 1
            recheck = self.capture(f"{label}_wait{tries}")
            if self._looks_like_ad(recheck) or not self._has_app_chrome(recheck):
                self.logger.event("ad_started_late", app=self.key, waited=round(waited, 1))
                return recheck, self._looks_like_ad(recheck)
        self.logger.event("ad_not_loaded", app=self.key, waited=round(waited, 1))
        self._ad_supply_gaps = getattr(self, "_ad_supply_gaps", 0) + 1
        return recheck, False

    def _term_priority(self, candidate: Target) -> int:
        """Index of the first reward term the label matches (lower = tap first)."""
        label = normalize_loose(candidate.text)
        exact = {normalize_loose(term) for term in self.exact_terms if term}
        for index, term in enumerate(self.reward_terms):
            value = normalize_loose(term)
            if not value:
                continue
            if (value in exact and label == value) or (value not in exact and value in label):
                return index
        return len(self.reward_terms)

    def _still_offered(self, candidate: Target, after: Snapshot) -> bool:
        """The same button is still on screen after tapping it."""
        key = self._attempt_key(candidate)
        after = self._split_snapshot(after)
        return any(
            self._attempt_key(other) == key
            for other in after.candidates(
                self.reward_terms,
                avoid=self.avoid_terms,
                prefer_nodes=self.use_nodes,
                exact_terms=self.exact_terms,
            )
        )

    def _is_grey_candidate(self, candidate: Target, snapshot: Snapshot) -> bool:
        cache = getattr(self, "_grey_image", None)
        if cache is None or cache[0] is not snapshot:
            try:
                from PIL import Image

                with Image.open(snapshot.image) as opened:
                    image = opened.convert("RGB")
            except Exception:  # noqa: BLE001 - no image: never skip
                image = None
            cache = self._grey_image = (snapshot, image)
        image = cache[1]
        if image is None:
            return False
        text_boxes = [line.bounds for line in snapshot.ocr.lines if line.bounds != candidate.bounds]
        verdict = grey_verdict(image, candidate.bounds, text_boxes)
        if verdict is not None and verdict.samples < GREY_MIN_SAMPLES:
            # A tight OCR box on a round milestone (HAHAGO 2k/4k) leaves too few
            # background pixels: look 20 px around it (phone 1.2.69).
            b = candidate.bounds
            pad = 20
            wider = Bounds(max(0, b.x1 - pad), max(0, b.y1 - pad), min(image.size[0], b.x2 + pad), min(image.size[1], b.y2 + pad))
            verdict = grey_verdict(image, wider, text_boxes) or verdict
        if verdict is None or not verdict.is_grey:
            return False
        self.logger.event(
            "grey_button_skipped",
            app=self.key,
            text=candidate.text,
            center=candidate.center,
            grey_fraction=round(verdict.grey_fraction, 2),
            median=round(verdict.median_saturation, 3),
        )
        return True

    # Buttons OCR reads as one line ("4k 6k 8k 10k" on HAHAGO's step bar): a line
    # with two or more matches is cut into one box per match so exact terms can
    # match each (phone splitPattern, 12-09). Group 1/2 is the label.
    split_pattern: re.Pattern[str] | None = None

    def _split_snapshot(self, snapshot: Snapshot) -> Snapshot:
        pattern = getattr(self, "split_pattern", None)
        if pattern is None:
            return snapshot
        lines: list[OcrLine] = []
        changed = False
        for line in snapshot.ocr.lines:
            pieces = split_line(line, pattern)
            changed = changed or pieces != [line]
            lines.extend(pieces)
        if not changed:
            return snapshot
        ocr = OcrResult(width=snapshot.ocr.width, height=snapshot.ocr.height, lines=lines, engine=snapshot.ocr.engine)
        return Snapshot(snapshot.image, snapshot.foreground, ocr, snapshot.tree)

    def _pick_reward(self, snapshot: Snapshot, attempts: dict[str, int], tab: str = "") -> Target | None:
        tab = tab or getattr(self, "_collect_tab", "")
        snapshot = BaseApp._split_snapshot(self, snapshot)  # tests pass bare namespaces
        dead = getattr(self, "_dead_targets", None)
        candidates = snapshot.candidates(
            self.reward_terms,
            avoid=self.avoid_terms,
            prefer_nodes=self.use_nodes,
            exact_terms=self.exact_terms,
        )
        # reward_terms is ordered by priority. Sorting only by match score let an
        # exact short label ("GET" on a stamp icon) beat BITWALK's main button
        # "收看廣告影片…" (prefix match) in run_20261109_131612.
        candidates = sorted(candidates, key=self._term_priority)
        seen_centers: set[tuple[int, int]] = set()
        page_text = normalize_loose(snapshot.ocr.text)
        for candidate in candidates:
            label = normalize_loose(candidate.text)
            if not label:
                continue
            if is_unsafe_reward_text(candidate.text):
                self.logger.event("skip_unsafe_cta", app=self.key, text=candidate.text)
                continue
            if any(normalize_loose(term) in label for term in self.status_terms if term):
                self.logger.event("skip_status_text", app=self.key, text=candidate.text)
                continue
            if any(
                normalize_loose(term) in label and normalize_loose(marker) in page_text
                for term, marker in self.unavailable_pairs
                if term and marker
            ):
                self.logger.event("skip_unavailable", app=self.key, text=candidate.text)
                continue
            center = candidate.center
            if center in seen_centers:
                continue
            seen_centers.add(center)
            if attempts.get(self._attempt_key(candidate), 0) >= self.max_repeat_per_target:
                continue
            width, height = self._dims(snapshot)
            if candidate.bounds.y1 < int(height * 0.035) or candidate.bounds.y2 > int(height * 0.99):
                continue
            if not self._valid_tap_bounds(candidate.bounds, size=(width, height)):
                self.logger.event("skip_invalid_bounds", app=self.key, text=candidate.text)
                continue
            # getattr: older tests call _pick_reward with a bare namespace.
            if getattr(self, "skip_no_reward_repeat", False) and dead is not None and dead.is_skipped(
                tab, candidate.text, center
            ):
                continue
            if getattr(self, "skip_grey_buttons", False) and self._is_grey_candidate(candidate, snapshot):
                continue
            allowed = getattr(self, "_candidate_allowed", None)
            if allowed is not None and not allowed(candidate, snapshot):
                self.logger.event("skip_not_allowed", app=self.key, text=candidate.text)
                continue
            return candidate
        return None

    max_install_card_backs = 3

    def _install_card_back(self, snapshot: Snapshot) -> Target | None:
        """The "←" of an in-ad app-install card, if this screen is one.

        Recognised by OCR "Skip to Goog(le) Play" plus the "←" template between
        that line and "Install" in the left 40% (portrait and landscape cards).
        """
        skip = next((l for l in snapshot.ocr.lines if "skipto" in normalize_loose(l.text)), None)
        if skip is None:
            return None
        width, height = self._dims(snapshot)
        install = next(
            (l for l in snapshot.ocr.lines if normalize_loose(l.text) in ("install", "lnstall", "安裝", "立即安裝")),
            None,
        )
        bottom = install.bounds.y1 if install is not None and install.bounds.y1 > skip.bounds.y2 else int(height * 0.6)
        found = find_template(snapshot.image, "back_arrow.png", (0, skip.bounds.y2, int(width * 0.4), bottom))
        if found is None:
            return None
        (cx, cy), score = found
        return Target(text="←", bounds=Bounds(cx - 30, cy - 30, cx + 30, cy + 30), score=round(score * 100),
                      source="install_card_back")

    def _candidate_allowed(self, candidate: Target, snapshot: Snapshot) -> bool:
        """App-specific last check on a reward candidate (default: allowed)."""
        return True

    # The app's balance on screen, group 1 the number (BITWALK "0.123 mBTC").
    # When it can be read before and after an ad, the reward counts only if it
    # rose (phone RewardConfirmation: an ad ending is not a payment).
    balance_pattern: re.Pattern[str] | None = None
    # Only read the balance in the top / right part when bare numbers appear
    # elsewhere (AHEALTH's top-right points pill, phone 12-07: 0.16 / 0.55).
    balance_top_ratio = 1.0
    balance_left_ratio = 0.0

    def _balance(self, snapshot: Snapshot) -> float | None:
        if self.balance_pattern is None:
            return None
        width, height = self._dims(snapshot)
        for line in snapshot.ocr.lines:
            if self.balance_top_ratio < 1.0 and line.bounds.y2 > height * self.balance_top_ratio:
                continue
            if self.balance_left_ratio > 0.0 and line.bounds.x1 < width * self.balance_left_ratio:
                continue
            if self.balance_top_ratio < 1.0 and line.bounds.y1 < height * 0.035:
                continue  # status bar: the battery "98" is not the balance
            # Windows OCR spaces out separators ("85 , 306", "0 · 000269").
            text = re.sub(r"\s*([,.·．])\s*", r"\1", line.text)
            match = self.balance_pattern.search(text)
            if not match:
                continue
            raw = re.sub(r"\s+", "", match.group(1)).replace(",", "").replace("·", ".").replace("．", ".")
            try:
                return float(raw)
            except ValueError:
                continue
        return None

    def _ad_reward_confirmed(self, before: Snapshot, label: str) -> bool:
        was = self._balance(before)
        if was is None:
            return True
        after = self.capture(label)
        now = self._balance(after)
        if now is None or now > was or self._looks_like_dialog(after):
            return True
        self.logger.console(f"[{self.name}] 廣告結束但餘額沒有增加（{was:g}），不計入獎勵")
        self.logger.event("reward_unconfirmed", app=self.key, before=was, after=now)
        return False

    def _late_ad_rewarded(self, outcome: str, before: Snapshot, label: str) -> bool:
        """Whether a late-starting ad really paid (default: it ended normally).
        Apps that can verify the reward (LINE 散步趣) override this."""
        return outcome in ("ad_closed", "ad_ended")

    def _reward_done(self, result: CollectResult, kind: str) -> None:
        """Count one collected reward (a finished ad or a confirmed reward dialog)."""
        result.rewards += 1
        target = getattr(self, "_reward_target", None)
        self.logger.event("reward_collected", app=self.key, kind=kind, count=result.rewards, target=target)
        progress = f"{result.rewards}/{target}" if target else str(result.rewards)
        self.logger.console(f"[{self.name}] 已收取獎勵 {progress}")
        self.control.set_status(f"{self.name}：已收取 {progress} 個獎勵")
        if target and result.rewards >= target:
            raise RewardTargetReached

    def collect(
        self,
        dry_run: bool = False,
        max_rewards: int | None = None,
        stop_after: int | None = None,
    ) -> CollectResult:
        self.control.checkpoint()
        result = CollectResult(app=self.key, package=self.package)
        # Kept on the app so a stop / error / Ctrl+C can still report what was collected.
        self.last_result = result
        self._reward_target = stop_after if stop_after and stop_after > 0 else None
        self._run_started = time.monotonic()
        self._run_paused_base = getattr(self.control, "paused_seconds", 0.0)
        try:
            self._collect_tabs(result, dry_run, max_rewards)
        except RewardTargetReached:
            self.logger.console(f"[{self.name}] 已收滿 {result.rewards} 個獎勵，停止")
            self.logger.event("reward_target_reached", app=self.key, rewards=result.rewards)
            result.skipped_reason = ""
        except RunTimeout:
            self.logger.console(f"[{self.name}] 這個 App 已跑超過 {self.MAX_RUN_SECONDS // 60} 分鐘，停止")
            result.skipped_reason = "run_timeout"
            result.stop_all = True
        finally:
            self._run_started = None
        return result

    no_candidate_retries = 2

    # A leftover ad Back cannot leave: force-stop and reopen the app this many
    # times per run, then leave the app to the user (phone restartAppClean /
    # ad_trapped, 2026-11-13: a playable held BITWALK nine minutes).
    max_clean_restarts = 5
    clean_restarts = 0
    ad_trapped = False

    def _recover_main_screen(self, snapshot: Snapshot) -> bool:
        """Try to get back to the app's main screen. Returns False when the main
        screen is already showing (so looking again would not change anything)."""
        if self._looks_like_ad(snapshot):
            self.logger.event("leftover_ad", app=self.key, foreground=snapshot.foreground.component)
            outcome = self.handle_ad()
            if outcome == "ad_timeout":
                if self.clean_restarts < self.max_clean_restarts:
                    self.clean_restarts += 1
                    self.logger.console(f"[{self.name}] 廣告關不掉，重新開啟 App（{self.clean_restarts}/{self.max_clean_restarts}）")
                    self.logger.event("clean_restart", app=self.key, count=self.clean_restarts)
                    try:
                        self.adb.restart_app(self.package)
                        self.adb.wait_for_package(self.package, timeout=self.launch_wait + 6)
                        time.sleep(self.launch_wait)
                    except AdbError as exc:
                        self.logger.event("clean_restart_error", app=self.key, error=str(exc))
                    return True
                self.ad_trapped = True
                self.logger.console(f"[{self.name}] 廣告無法關閉，請手動關閉後再收")
                self.logger.event("ad_trapped", app=self.key)
                return False
            self._after_ad_cleanup()
            return True
        if self._looks_like_dialog(snapshot) or not self._has_app_chrome(snapshot):
            self.logger.event("recover_main_screen", app=self.key, foreground=snapshot.foreground.component)
            self.dismiss_popups()
            if not self._has_app_chrome(self.capture("recover_check")):
                self.adb.keyevent("BACK")
                time.sleep(1.5)
                self.recover_if_needed()
            return True
        return False

    def _collect_tabs(self, result: CollectResult, dry_run: bool, max_rewards: int | None) -> None:
        limit = self.max_rewards if max_rewards is None else max_rewards
        if not self.launch():
            result.errors.append("app did not reach the foreground")
            return
        result.launched = True
        self.ensure_ready()
        if self.blocker_screens and self._stop_on_blocker(result, self.capture("blocker_check")):
            return
        self.dismiss_popups()

        attempts: dict[str, int] = {}
        info_hits: dict[str, int] = {}  # "no ad available" help dialogs per button
        consecutive_no_fill = 0
        self.clean_restarts = 0
        self.ad_trapped = False
        self._fallback_disabled = set()
        self._dead_targets = NoRewardTracker()
        self._ad_supply_gaps = 0
        for tab in self._sweep_tab_order(result, attempts, info_hits):
            self._collect_tab = tab
            scroll = self.tab_scrolls.get(tab) if tab else None
            if tab:
                self.open_tab(tab)
                if self.blocker_screens and self._stop_on_blocker(result, self.capture(f"blocker_{tab}")):
                    return
                self.dismiss_popups()
                if not dry_run:
                    self._join_tab_activity(tab)
                if scroll is not None and not scroll.horizontal:
                    self._scroll_to_top()
            scrolled = 0
            last_scroll_text: str | None = None
            sub_reopens = 0
            extra = 0  # scroll passes do not use up a collection attempt
            index = -1
            rewards_seen = result.rewards
            while True:
                index += 1
                if index >= limit + extra:
                    break
                if result.rewards > rewards_seen:
                    # A reward may reveal new buttons on pages already scrolled past.
                    rewards_seen = result.rewards
                    scrolled = 0
                snapshot = self.capture(f"collect_{tab or 'home'}_{index}")
                checked = self._ensure_target_front(snapshot, f"collect_{tab or 'home'}_{index}")
                if checked is None:
                    break
                snapshot = checked
                if tab in self.tab_paths and self.alt_chrome_terms and not self._on_sub_page(snapshot):
                    sub_reopens += 1
                    self.logger.event("sub_page_lost", app=self.key, tab=tab, count=sub_reopens)
                    if sub_reopens > MAX_SUB_PAGE_REOPENS or not self.open_tab(tab):
                        break
                    extra += 1
                    continue
                candidate = self._pick_reward(snapshot, attempts)
                retries = 0
                while candidate is None and retries < self.no_candidate_retries:
                    # The screen may still be an ad end card, a dialog or a page
                    # left by the previous reward: recover and look again before
                    # deciding that nothing is left to collect on this tab.
                    retries += 1
                    if not self._recover_main_screen(snapshot):
                        break
                    snapshot = self.capture(f"collect_{tab or 'home'}_{index}_retry{retries}")
                    candidate = self._pick_reward(snapshot, attempts)
                if self.ad_trapped:
                    result.skipped_reason = "ad could not be closed (left to the user)"
                    return
                if (
                    candidate is None
                    and scroll is not None
                    and scrolled < scroll.pages
                    and not (scrolled > 0 and normalize_loose(snapshot.ocr.text) == last_scroll_text)
                ):
                    # A swipe that changed nothing is the end of the page, so a
                    # long strip can have a high page cap (phone 1.2.71: AHEALTH
                    # 步行 coins, pages=30).
                    last_scroll_text = normalize_loose(snapshot.ocr.text)
                    scrolled += 1
                    self.logger.event("scroll_more", app=self.key, tab=tab, page=scrolled)
                    self._scroll_page(scroll, snapshot)
                    time.sleep(1.2)
                    extra += 1
                    continue
                if candidate is None:
                    result.skipped_reason = result.skipped_reason or "no reward candidate on screen"
                    self.logger.event(
                        "no_reward",
                        app=self.key,
                        tab=tab,
                        ocr_text=snapshot.ocr.text[-1200:],
                    )
                    break
                result.candidates.append(candidate.text)
                key = self._attempt_key(candidate)
                count = attempts.get(key, 0)
                if count >= self.max_repeat_per_target:
                    break
                if dry_run:
                    self.logger.console(f"[{self.name}] [DRY-RUN] 可點擊：{candidate.text!r} @ {candidate.center}")
                    self.logger.event("dry_run_candidate", app=self.key, text=candidate.text, center=candidate.center)
                    attempts[key] = count + 1
                    break
                attempts[key] = count + 1
                self.logger.console(f"[{self.name}] 點擊：{candidate.text!r} @ {candidate.center}")
                self.logger.event(
                    "tap_reward",
                    app=self.key,
                    tab=tab,
                    text=candidate.text,
                    center=candidate.center,
                    source=candidate.source,
                )
                if not self._tap_checked(candidate.center, candidate.text, "reward"):
                    break
                rewards_before_tap = result.rewards
                result.tapped.append(candidate.text)
                self.control.set_status(
                    f"{self.name}：已收取 {result.rewards} 個，正在處理第 {len(result.tapped)} 次點擊"
                )
                self._last_after = None
                label = normalize_loose(candidate.text)
                expect_ad = any(normalize_loose(word) in label for word in self.ad_button_words if word)
                outcome = self.after_reward(snapshot, f"after_{tab or 'home'}_{index}", expect_ad=expect_ad)
                if outcome == "ad_no_fill":
                    self._ad_supply_gaps += 1
                    consecutive_no_fill += 1
                    self._after_ad_cleanup()
                    if consecutive_no_fill >= MAX_CONSECUTIVE_NO_FILL:
                        self.logger.console(f"[{self.name}] 連續 {consecutive_no_fill} 個空白廣告，先停止這個 App")
                        self.logger.event("ad_no_fill_stop", app=self.key, consecutive=consecutive_no_fill)
                        result.skipped_reason = result.skipped_reason or "ads not loading (no fill)"
                        return
                    continue
                if outcome in ("ad_closed", "ad_ended"):
                    consecutive_no_fill = 0
                if outcome in AD_OUTCOMES:
                    info_hits.pop(key, None)
                    if outcome in ("ad_closed", "ad_ended"):
                        result.ads_closed += 1
                    self._after_ad_cleanup()
                    if outcome in ("ad_closed", "ad_ended"):
                        if self._ad_reward_confirmed(snapshot, f"confirm_{tab or 'home'}_{index}"):
                            self._reward_done(result, "ad")
                        elif self._await_late_confirm(f"late_confirm_{tab or 'home'}_{index}"):
                            self._reward_done(result, "ad_late_confirm")
                        else:
                            outcome = "ad_unconfirmed"
                            result.unconfirmed += 1
                elif outcome == "confirmed":
                    self._reward_done(result, "confirmed")
                elif outcome == "refused":
                    attempts[key] = self.max_repeat_per_target
                    continue
                elif outcome == "info_dialog":
                    self._ad_supply_gaps += 1
                    info_hits[key] = info_hits.get(key, 0) + 1
                    if info_hits[key] > self.info_dialog_retries:
                        attempts[key] = self.max_repeat_per_target
                        self.logger.console(f"[{self.name}] 這個按鈕暫時沒有廣告可看，先略過：{candidate.text!r}")
                        self.logger.event("ad_unavailable", app=self.key, tab=tab, text=candidate.text)
                    else:
                        self.logger.console(f"[{self.name}] 等 {self.info_retry_wait:g} 秒後再試一次")
                        time.sleep(self.info_retry_wait)
                    continue
                time.sleep(1.2)
                after = self._last_after
                if (
                    outcome == "changed"
                    and self.count_direct_claims
                    and after is not None
                    and not self._still_offered(candidate, after)
                    and self._has_app_chrome(after)
                    and refusal_text(after.ocr.text) is None
                ):
                    # The button turned into "已領取" without an ad or dialog: a
                    # direct claim (AHEALTH "領取 10 點數", 2026-11-12).
                    self.logger.event("reward_claimed_direct", app=self.key, tab=tab, text=candidate.text)
                    self._reward_done(result, "claimed")
                    outcome = "claimed"
                if self.done_terms:
                    received = self._close_done_sheet()
                    recount = received_sheet_recount(outcome) if received else None
                    if recount == "claimed":
                        self._reward_done(result, "claimed")
                    elif recount == "ad_confirmed_late":
                        result.unconfirmed = max(0, result.unconfirmed - 1)
                        self._reward_done(result, "ad_sheet_late")
                if self.skip_no_reward_repeat and (
                    outcome == "no_change" or (outcome == "changed" and result.rewards == rewards_before_tap)
                ):
                    # Same button, same round: do not tap it again (grey "簽到"/"2k"
                    # were tapped 15-20 times a round, phone 2026-11-26 / 12-02).
                    self._dead_targets.record(tab, candidate.text, candidate.center)
                    attempts[key] = self.max_repeat_per_target
                    self.logger.event(
                        "dead_target_skipped", app=self.key, tab=tab, text=candidate.text,
                        center=candidate.center, outcome=outcome,
                    )
                if outcome in ("no_change", "changed") and after is not None and self._still_offered(candidate, after):
                    # Ads can take a few seconds to load: look once more before
                    # deciding the tap did nothing.
                    recheck, late_ad = self._wait_for_late_ad(f"recheck_{tab or 'home'}_{index}", expect_ad)
                    if late_ad or (expect_ad and not self._has_app_chrome(recheck)):
                        self.logger.event("ad_detected_late", app=self.key, foreground=recheck.foreground.component)
                        late_outcome = self.handle_ad(assume_ad=not late_ad)
                        rewarded = self._late_ad_rewarded(late_outcome, snapshot, f"late_{tab or 'home'}_{index}")
                        if late_outcome in ("ad_closed", "ad_ended"):
                            result.ads_closed += 1
                        self._after_ad_cleanup()
                        if rewarded:
                            self._reward_done(result, "ad")
                        continue
                    if not self._still_offered(candidate, recheck):
                        continue
                    # No ad, no dialog, and the button is still there: this tap does
                    # nothing. Skip this button and try the next one instead of
                    # retrying it (a rotating banner ad kept "changed" true) or
                    # giving up the whole tab.
                    attempts[key] = self.max_repeat_per_target
                    self.logger.console(f"[{self.name}] 點擊後沒有反應，改找下一個按鈕：{candidate.text!r}")
                    self.logger.event("tap_no_effect", app=self.key, tab=tab, text=candidate.text, outcome=outcome)
                    continue
                if outcome == "no_change" and self.skip_no_reward_repeat:
                    continue  # try the next button instead of ending the tab
                if outcome == "no_change":
                    self.logger.console(f"[{self.name}] 畫面沒有變化，停止此頁籤")
                    self.logger.event("no_change", app=self.key, tab=tab, text=candidate.text)
                    break

    # ------------------------------------------ sweeps and join buttons (1.2.68 / 1.2.85)

    # One button pays again and again (BITWALK's ad button). Its ad network
    # sometimes has nothing for a few minutes and the button vanishes meanwhile
    # (phone 2026-12-14 13:56): when ads failed to load this run, wait and look
    # through the tabs again before calling the app finished.
    repeatable_rewards = False
    max_supply_waits = 3
    supply_wait_seconds = 60.0

    def _sweep_tab_order(self, result: CollectResult, attempts: dict, info_hits: dict):
        supply_waits = 0
        rewards_at_wait = -1
        while True:
            yield from self.collection_tabs or ("",)
            if not self.repeatable_rewards or getattr(self, "_ad_supply_gaps", 0) <= 0:
                return
            if result.rewards > rewards_at_wait:
                supply_waits = 0  # supply came back after the last wait
            if supply_waits >= self.max_supply_waits:
                return
            supply_waits += 1
            rewards_at_wait = result.rewards
            self._ad_supply_gaps = 0
            seconds = self.supply_wait_seconds
            self.logger.console(
                f"[{self.name}] 廣告暫時沒有，等 {seconds:g} 秒再找（第 {supply_waits}/{self.max_supply_waits} 次）"
            )
            self.logger.event("ad_supply_wait", app=self.key, round=supply_waits, seconds=seconds)
            self._wait_active(seconds)
            # Buttons parked as "no ad right now" may pay again.
            attempts.clear()
            info_hits.clear()

    def _wait_active(self, seconds: float) -> None:
        """Wait, still answering pause / stop and the run-time limit."""
        end = time.monotonic() + seconds
        while True:
            self.control.checkpoint()
            self._check_run_time()
            left = end - time.monotonic()
            if left <= 0:
                return
            time.sleep(min(1.0, left))

    # Per tab: a button that must be pressed before the tab's rewards can be
    # collected and is never a reward itself (HAHAGO 365's weekly 「參加」,
    # phone 1.2.68). Exact labels only.
    join_terms: dict[str, tuple[str, ...]] = {}
    JOIN_DONE_TERMS = ("已參加", "參加中", "已報名", "已加入")
    JOIN_CONFIRM_TERMS = ("確定", "確認", "好", "好的", "OK", "我知道了")
    MAX_JOIN_TAPS = 3

    def _find_join_button(self, snapshot: Snapshot, tab: str) -> Target | None:
        terms = self.join_terms.get(tab, ())
        if not terms:
            return None
        width, height = self._dims(snapshot)
        for target in snapshot.candidates(terms, avoid=self.JOIN_DONE_TERMS, prefer_nodes=self.use_nodes, exact_terms=terms):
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
        while taps < self.MAX_JOIN_TAPS:
            snapshot = self.capture(f"join_{tab}_{taps}")
            if snapshot.foreground.package and snapshot.foreground.package != self.package:
                return
            confirm = self._find_join_confirm(snapshot) if taps > 0 else None
            if confirm is not None:
                self.logger.event("join_confirm", app=self.key, tab=tab, text=confirm.text)
                self.adb.tap(*confirm.center)
                time.sleep(1.5)
                continue
            join = self._find_join_button(snapshot, tab)
            if join is None:
                if taps > 0:
                    self.logger.console(f"[{self.name}] 已參加活動")
                    self.logger.event("joined", app=self.key, tab=tab)
                return
            taps += 1
            self.logger.console(f"[{self.name}] 先按「{join.text}」參加活動（不算獎勵）")
            self.logger.event("join_tap", app=self.key, tab=tab, text=join.text, center=join.center)
            self.adb.tap(*join.center)
            time.sleep(2.0)
        if self._find_join_button(self.capture(f"join_{tab}_after"), tab) is not None:
            self.logger.console(f"[{self.name}] 「參加」按了沒反應，請手動參加活動")
            self.logger.event("join_failed", app=self.key, tab=tab)
        else:
            self.logger.event("joined", app=self.key, tab=tab)

    def after_reward(self, before: Snapshot, label: str, expect_ad: bool = False) -> str:
        answered = getattr(self, "_answering_question", False)
        self._answering_question = False
        time.sleep(self.settle_wait)
        snapshot = self.capture(label)
        self._last_after = snapshot
        foreground = snapshot.foreground
        self.logger.event(
            "after_tap",
            app=self.key,
            foreground=foreground.component,
            chrome=self._has_app_chrome(snapshot),
            expect_ad=expect_ad,
        )
        if is_remote_ad_surface(foreground.package, foreground.activity):
            self.logger.console(f"[{self.name}] Facebook 內的 Meta 廣告，等待觀看完畢")
            return self.handle_ad(assume_ad=True)
        if foreground.package and foreground.package != self.package:
            kind = classify_destination(foreground.package, self.package)
            self.logger.event(
                "foreground_other",
                app=self.key,
                package=foreground.package,
                activity=foreground.activity,
                kind=kind,
            )
            if should_block_redirect(foreground.package, self.package):
                self.logger.console(f"[{self.name}] 攔截跳轉（{kind}）：{foreground.package}")
                self.logger.event("blocked_redirect", app=self.key, package=foreground.package, kind=kind)
                self._authorize_back(foreground.package)
                self.adb.keyevent("BACK")
                time.sleep(1.5)
                self.recover_to_app()
                return "blocked_redirect"
            if kind == "SYSTEM":
                self.logger.event("system_surface", app=self.key, package=foreground.package)
                return "system_surface"

        ad_seen, ad_reason = self._ad_evidence(snapshot)
        if ad_seen:
            self.logger.console(f"[{self.name}] 偵測到廣告（{ad_reason}），等待觀看完畢")
            self.logger.event(
                "ad_detected",
                app=self.key,
                foreground=foreground.component,
                reason=ad_reason,
            )
            return self.handle_ad()
        info_close = self._find_info_dialog_close(snapshot)
        if info_close is not None:
            # The app answered the tap with its help dialog instead of an ad: no ad
            # is available right now (BITWALK "什麼時候可以收到BTC？",
            # run_20261109_153230 stopped behind it). Close it; not a reward.
            self.logger.console(f"[{self.name}] 目前沒有廣告可看（App 顯示說明視窗），關閉說明視窗")
            self.logger.event("info_dialog", app=self.key, center=info_close.center)
            self.adb.tap(*info_close.center)
            time.sleep(1.2)
            return "info_dialog"
        if expect_ad and not self._has_app_chrome(snapshot) and (
            not foreground.package or foreground.package == self.package
        ):
            # A watch-ad button was tapped and the app's tab bar is gone: an ad is
            # playing even if it shows no readable marker and runs inside the app's
            # own activity (run_20261109_132246). Checked before the content-page /
            # store-text rules so a real ad is not answered with BACK (lost reward).
            self.logger.console(f"[{self.name}] 點擊看廣告後主畫面消失，視為廣告播放中，等待觀看完畢")
            self.logger.event("ad_assumed", app=self.key, foreground=foreground.component)
            return self.handle_ad(assume_ad=True)
        if not self._has_app_chrome(snapshot) and any(
            normalize_loose(marker) in normalize_loose(snapshot.ocr.text) for marker in self.page_markers if marker
        ):
            self.logger.console(f"[{self.name}] 進入內容頁，返回 App")
            self.logger.event("content_page_back", app=self.key)
            self.adb.keyevent("BACK")
            time.sleep(1.2)
            self.recover_if_needed()
            return "page_back"
        if not self._has_app_chrome(snapshot) and is_unsafe_reward_text(snapshot.ocr.text):
            self.logger.console(f"[{self.name}] 攔截商店／網頁引導，返回 App")
            self.logger.event("blocked_web_page", app=self.key)
            self.adb.keyevent("BACK")
            time.sleep(1.2)
            self.recover_if_needed()
            return "blocked_web_page"
        success = success_text(snapshot.ocr.text, before.ocr.text)
        if success is not None and refusal_text(snapshot.ocr.text) is None:
            # "簽到成功" fading in over the page (phone 1.2.71): a reward.
            self.logger.console(f"[{self.name}] App 顯示「{success}」，算已領取")
            self.logger.event("claim_success_text", app=self.key, message=success)
            self._close_after_success(snapshot)
            return "confirmed"
        if is_claim_question(snapshot.ocr.text):
            # Only the question opened; its own button (picked next) claims.
            self.logger.event("claim_question", app=self.key)
            self._answering_question = True
            return "claim_question"
        if self._looks_like_dialog(snapshot):
            confirm = self._find_dialog_confirm(snapshot)
            if confirm is not None:
                self.logger.console(f"[{self.name}] 確認獎勵：{confirm.text!r} @ {confirm.center}")
                self.logger.event("confirm_reward", app=self.key, text=confirm.text, center=confirm.center)
                self.adb.tap(*confirm.center)
                time.sleep(1.0)
                return "confirmed"
        refused = refusal_text(snapshot.ocr.text)
        if refused is not None:
            self.logger.console(f"[{self.name}] App 表示這次沒有獎勵（{refused}），改找下一個按鈕")
            self.logger.event("reward_refused", app=self.key, text=refused)
            closer = find_exact(snapshot.ocr.lines, REFUSAL_CLOSE_TERMS)
            if closer is not None and self._valid_tap_bounds(closer.bounds, max_area_ratio=0.2, size=self._dims(snapshot)):
                self.adb.tap(*closer.center)
                time.sleep(1.0)
            return "refused"
        before_text = normalize_loose(before.text)
        after_text = normalize_loose(snapshot.text)
        if before_text and after_text and before_text == after_text:
            return "no_change"
        if answered:
            # The question's own button (HAHAGO 365 上傳步數, phone 1.2.73): the
            # dialog closing is no proof; only the late answer decides.
            self.logger.event("question_answered", app=self.key)
            return "confirmed" if self._await_late_confirm(f"{label}_answer", before) else "changed"
        return "changed"

    def _close_after_success(self, snapshot: Snapshot) -> None:
        close = self._find_dialog_confirm(snapshot)
        if close is None:
            line = find_exact(snapshot.ocr.lines, REFUSAL_CLOSE_TERMS)
            if line is not None and self._valid_tap_bounds(line.bounds, max_area_ratio=0.2, size=self._dims(snapshot)):
                close = Target(text=line.text, bounds=line.bounds, score=100, source="success_close")
        if close is not None:
            self.adb.tap(*close.center)
            time.sleep(1.0)

    # The app's own bottom tab bar must be visible: only the bottom band of the
    # screenshot counts, and at least this many distinct tab labels must be read.
    # (Matching anywhere on screen let ad copy such as "內容"/"Home"/"Minecraft"
    # pass as app chrome, ending ads early.)
    chrome_band = 0.82
    chrome_min_terms = 2

    def _has_app_chrome(self, snapshot: Snapshot, include_alt: bool = True) -> bool:
        if include_alt and self.alt_chrome_terms:
            loose = normalize_loose(snapshot.ocr.text)
            if any(normalize_loose(term) in loose for term in self.alt_chrome_terms if term):
                return True
        if not self.chrome_terms:
            return True
        _, height = self._dims(snapshot)
        band_top = int(height * self.chrome_band)
        band_text = [
            normalize_loose(line.text) for line in snapshot.ocr.lines if line.bounds.y1 >= band_top
        ]
        terms = {normalize_loose(term) for term in self.chrome_terms if term}
        hits = {term for term in terms if term and any(term in text for text in band_text)}
        return len(hits) >= min(self.chrome_min_terms, len(terms))

    # Words that alone prove a reward dialog. Weak words ("成功", "已領取") are also
    # status labels on the app's own pages, so they only count when the app's tab
    # bar is not visible.
    # "您獲得了" is BITWALK's own reward dialog ("您獲得了BTC！" with a 關閉 button).
    dialog_strong_terms: tuple[str, ...] = ("恭喜", "已獲得", "獲得獎勵", "您獲得了")
    confirm_max_len = 8

    def _dialog_anchor(self, snapshot: Snapshot):
        """OCR line with a dialog word in the central area, or None."""
        # A refusal notice ("已領取過", "已達成過") is never a reward dialog even
        # though it may say "已領取" and have a 確認 button (phone 1.2.69).
        if refusal_text(snapshot.ocr.text) is not None:
            return None
        width, height = self._dims(snapshot)
        terms = set(self.dialog_terms)
        if self._has_app_chrome(snapshot):
            terms = set(self.dialog_strong_terms) & terms or set(self.dialog_strong_terms)
        wanted = [normalize_loose(term) for term in terms if term]
        for line in snapshot.ocr.lines:
            cx, cy = line.center
            if not (width * 0.1 <= cx <= width * 0.9 and height * 0.15 <= cy <= height * 0.8):
                continue
            value = normalize_loose(line.text)
            if any(term and term in value for term in wanted):
                return line
        return None

    def _looks_like_dialog(self, snapshot: Snapshot) -> bool:
        # OCR text is "恭 喜" (spaced); the old raw substring test never matched it.
        return self._dialog_anchor(snapshot) is not None or self._has_dialog_context(snapshot)

    def _find_dialog_confirm(self, snapshot: Snapshot) -> Target | None:
        """Short confirm button below the dialog text, inside the central area."""
        if self.use_nodes and snapshot.tree is not None and self._has_dialog_context(snapshot):
            return snapshot.find(self.confirm_terms, avoid=("取消", "Cancel"), prefer_nodes=True)
        anchor = self._dialog_anchor(snapshot)
        if anchor is None:
            return None
        width, height = self._dims(snapshot)
        confirm = {normalize_loose(term) for term in self.confirm_terms if term}
        best: Target | None = None
        for line in snapshot.ocr.lines:
            value = normalize_loose(line.text)
            if not value or len(value) > self.confirm_max_len:
                continue
            if "取消" in value or "cancel" in value or is_unsafe_reward_text(line.text):
                continue
            if not any(value == term or value.startswith(term) for term in confirm):
                continue
            cx, cy = line.center
            if not (width * 0.1 <= cx <= width * 0.9):
                continue
            if not (anchor.bounds.y1 <= cy <= anchor.bounds.y2 + height * 0.45):
                continue
            if not self._valid_tap_bounds(line.bounds, max_area_ratio=0.1, size=(width, height)):
                continue
            target = Target(text=line.text, bounds=line.bounds, score=100, source="dialog_confirm")
            if best is None or cy < best.center[1]:
                best = target
        return best

    corner_safe_band = 0.15

    def _find_close_targets(self, snapshot: Snapshot) -> list[Target]:
        width, height = self._dims(snapshot)
        size = (width, height)
        targets: list[Target] = []
        for line in snapshot.ocr.lines:
            score = score_close(
                line.text,
                bounds=line.bounds,
                screen_width=width,
                screen_height=height,
            )
            if close_token(line.text) and is_edge_position(line.bounds, width, height):
                score = type(score)(True, 100, "AD_CLOSE_TOKEN")
            if score.matched:
                targets.append(
                    Target(
                        text=line.text,
                        bounds=line.bounds,
                        score=score.score,
                        source=f"close_ocr:{score.method}",
                    )
                )
        if snapshot.tree is not None:
            for node in snapshot.tree.nodes:
                if not node.enabled or node.bounds.area == 0:
                    continue
                score = score_close(
                    node.text,
                    node.content_desc,
                    node.resource_id,
                    node.cls,
                    node.bounds,
                    width,
                    height,
                )
                if score.matched:
                    tap_bounds = node.click_target.bounds
                    if not self._valid_tap_bounds(tap_bounds, max_area_ratio=0.2, size=size):
                        tap_bounds = node.bounds
                    if not self._valid_tap_bounds(tap_bounds, max_area_ratio=0.2, size=size):
                        self.logger.event("skip_invalid_close_bounds", app=self.key, text=node.label)
                        continue
                    targets.append(
                        Target(
                            text=node.label or "[X]",
                            bounds=tap_bounds,
                            score=score.score,
                            source=f"close_node:{score.method}",
                            node=node,
                        )
                    )
        for button in self._corner_buttons(snapshot):
            if button.kind != "close":
                continue
            targets.append(
                Target(
                    text="[X]",
                    bounds=button.bounds,
                    score=100 + round(button.score * 10),
                    source="corner_close",
                )
            )
        for item in find_x_close(snapshot.image, width, height):
            targets.append(
                Target(
                    text="[X]",
                    bounds=Bounds(
                        item.center[0] - 20,
                        item.center[1] - 20,
                        item.center[0] + 20,
                        item.center[1] + 20,
                    ),
                    score=round(item.score * 100),
                    source="image_x",
                )
            )
        # Image matches in the 15%-22% band are trusted only on full-screen ads:
        # with the app's own bottom bar visible that band holds app artwork (LINE
        # 散步趣 trains/buildings, BITWALK's coupang banner matched there).
        if self._has_app_chrome(snapshot):
            targets = [
                t for t in targets
                if t.source not in ("corner_close", "image_x") or t.center[1] <= height * self.corner_safe_band
            ]
        # Keep the highest-confidence close control per area.
        result: list[Target] = []
        for target in sorted(targets, key=lambda item: item.score, reverse=True):
            if is_store_cta(target.text):
                continue
            if any(
                abs(target.center[0] - other.center[0]) < 40
                and abs(target.center[1] - other.center[1]) < 40
                for other in result
            ):
                continue
            result.append(target)
        return result

    @staticmethod
    def _near_store(box: Bounds, store_box: Bounds, pad_x: int = 260, pad_y: int = 120) -> bool:
        return not (
            box.x2 < store_box.x1 - pad_x
            or box.x1 > store_box.x2 + pad_x
            or box.y2 < store_box.y1 - pad_y
            or box.y1 > store_box.y2 + pad_y
        )

    def _find_next_targets(self, snapshot: Snapshot) -> list[Target]:
        width, height = self._dims(snapshot)
        size = (width, height)
        targets: list[Target] = []
        for line in snapshot.ocr.lines:
            if is_next_ad_label(line.text):
                targets.append(
                    Target(text=line.text, bounds=line.bounds, score=100, source="next_ocr")
                )
        if snapshot.tree is not None:
            for node in snapshot.tree.nodes:
                if not node.enabled or node.bounds.area == 0:
                    continue
                if is_next_ad_label(node.text, node.content_desc, node.resource_id):
                    tap_bounds = node.click_target.bounds
                    if not self._valid_tap_bounds(tap_bounds, max_area_ratio=0.2, size=size):
                        tap_bounds = node.bounds
                    if not self._valid_tap_bounds(tap_bounds, max_area_ratio=0.2, size=size):
                        self.logger.event("skip_invalid_next_bounds", app=self.key, text=node.label)
                        continue
                    targets.append(
                        Target(
                            text=node.label or "NEXT AD",
                            bounds=tap_bounds,
                            score=100,
                            source="next_node",
                            node=node,
                        )
                    )
        store_boxes = [line.bounds for line in snapshot.ocr.lines if is_store_cta(line.text)]
        # With the app's own tab bar visible this is not an ad: the synthetic >>
        # matched a chevron inside HAHAGO's promo banner (run_20261107_222411).
        arrows = [] if self._has_app_chrome(snapshot) else find_next_arrows(snapshot.image, width, height)
        # An icon-only >> found by image matching is trusted only in the top-right
        # corner (where skip arrows sit). One matched at (781, 204), top middle of an
        # AdMob ad, was ad artwork and opened Chrome (run_20261111_111317). OCR-read
        # "Next Ad" labels above are not affected.
        arrows = [a for a in arrows if a.center[0] >= width * 0.75 and a.center[1] <= height * 0.2]
        for item in arrows:
            box = Bounds(
                item.center[0] - 20,
                item.center[1] - 20,
                item.center[0] + 20,
                item.center[1] + 20,
            )
            if any(self._near_store(box, store_box) for store_box in store_boxes):
                self.logger.event("skip_store_next", app=self.key, center=item.center)
                continue
            targets.append(
                Target(
                    text="[>>]",
                    bounds=box,
                    score=round(item.score * 100),
                    source="image_next",
                )
            )
        result: list[Target] = []
        for target in targets:
            if any(
                abs(target.center[0] - other.center[0]) < 40
                and abs(target.center[1] - other.center[1]) < 40
                for other in result
            ):
                continue
            result.append(target)
        return result

    def _has_ad_countdown(self, snapshot: Snapshot) -> bool:
        width, height = self._dims(snapshot)
        for line in snapshot.ocr.lines:
            value = normalize_loose(line.text)
            if not re.fullmatch(r"\d{1,2}(?:s|sec|秒)?", value):
                continue
            if line.bounds.x1 >= width * 0.6 and line.bounds.y1 <= height * 0.35:
                return True
        return False

    def _corner_buttons(self, snapshot: Snapshot):
        """Round >> / X ad buttons in the top corners (cached per screenshot)."""
        cache = getattr(self, "_corner_cache", None)
        if cache is not None and cache[0] == snapshot.image and cache[1] is snapshot:
            return cache[2]
        buttons = find_corner_buttons(snapshot.image)
        self._corner_cache = (snapshot.image, snapshot, buttons)
        return buttons

    @staticmethod
    def _ad_sequence(snapshot: Snapshot) -> tuple[int | None, int | None]:
        """Parse '第 N 則廣告，共 M 則' -> (N, M); either part may be unreadable."""
        for line in snapshot.ocr.lines:
            value = normalize_loose(line.text)
            match = re.search(r"(?:第(\d+))?則廣告共(\d+)則", value)
            if match:
                current = int(match.group(1)) if match.group(1) else None
                return current, int(match.group(2))
        return None, None

    def _has_close_glyph(self, snapshot: Snapshot) -> bool:
        for line in snapshot.ocr.lines:
            if normalize_loose(line.text) in {"x", "×", "✕", "✖", "✗", "╳"}:
                return True
        return False

    own_banner_band = 0.9

    def _ad_evidence(self, snapshot: Snapshot) -> tuple[bool, str]:
        """Return (is_ad, reason). Evidence must be positive; close words alone are not enough."""
        activity = snapshot.foreground.activity.casefold()
        package = snapshot.foreground.package.casefold()
        if any(
            marker in activity
            for marker in (
                "adactivity",
                "interstitial",
                "rewarded",
                "ads.",
                "applovin",
                "adview",
                "openadsdk",
                "ttreward",
                "pangle",
                "bytedance",
                "unityads",
                "vungle",
                "ironsource",
                "admob",
                "chartboost",
                "mintegral",
                "inmobi",
                "adcolony",
                # Seen live in run_20261109_135428 but missing above:
                "mbridge",  # Mintegral: com.mbridge.msdk...MBRewardVideoActivity
                "moloco",  # com.moloco.sdk...FullscreenWebviewActivity
                "rewardvideo",
            )
        ):
            return True, "ad_activity"
        if (
            package
            and package != self.package.casefold()
            and classify_destination(snapshot.foreground.package, self.package) != "SYSTEM"
        ):
            return True, "external_package"

        text = snapshot.ocr.text.casefold()
        # Compare without spaces: Windows OCR returns "廣 告 剩 餘", so the raw
        # substring test never matched the Chinese markers.
        loose = normalize_loose(snapshot.ocr.text)
        if any(normalize_loose(marker) in loose for marker in self.ad_hard_markers if marker):
            return True, "hard_ad_marker"
        if self._has_app_chrome(snapshot):
            return False, "app_chrome"

        countdown = self._has_ad_countdown(snapshot)
        close_glyph = self._has_close_glyph(snapshot)
        if package == self.package.casefold():
            # On the app's own activity a small banner at the very bottom
            # ("AD 中化裕民…" under AHEALTH's tab bar, run_20261217_105911) is not
            # a full-screen ad: its AD / 廣告 does not count. A survey dialog
            # hid the tab bar there, and the battery "98" read as a countdown.
            _, height = self._dims(snapshot)
            kept = [
                line for line in snapshot.ocr.lines
                if not (line.bounds.y1 >= height * self.own_banner_band and line.bounds.height <= height * 0.03)
            ]
            text = " ".join(line.text for line in kept).casefold()
            loose = normalize_loose(" ".join(line.text for line in kept))
        has_ad_word = re.search(r"\bAD\b", text, re.IGNORECASE) is not None
        if (has_ad_word or any(normalize_loose(marker) in loose for marker in self.ad_markers if marker)) and (
            countdown or close_glyph
        ):
            return True, "ad_marker_with_geometry"
        if countdown and close_glyph:
            return True, "ad_timer_with_close"
        return False, "insufficient_evidence"

    def _looks_like_ad(self, snapshot: Snapshot) -> bool:
        return self._ad_evidence(snapshot)[0]

    # Wait this much longer than ad_min_watch before using the top-right round >>
    # (a skip arrow) on a non-final ad; an X usually appears first and is preferred.
    corner_skip_grace = 15.0
    max_corner_skips = 3
    system_surface_limit = 2
    # When no close control appears before the deadline, press BACK and keep
    # watching instead of giving up: SDKs such as Vungle answer BACK by moving to
    # an end card whose X shows up later (run_20261109_100600 left that card on
    # screen). System BACK never triggers an ad click-through.
    max_back_presses = 2
    end_card_timeout = 40.0
    # InMobi ads are the ones that hang: give them 60 s, not the app's 120 s
    # (phone CollectorEngine.adTimeoutNow, 2026-11-17).
    inmobi_ad_timeout = 60.0

    def _ad_timeout_for(self, activity: str | None) -> float:
        if "inmobi" in (activity or "").lower():
            return min(self.ad_timeout, self.inmobi_ad_timeout)
        if "moloco" in (activity or "").lower():
            return max(self.ad_timeout, MOLOCO_AD_TIMEOUT)
        return self.ad_timeout

    def _ad_frame_hook(self, snapshot: Snapshot) -> bool:
        """App-specific handling of one ad frame; True = handled, look again."""
        return False

    def _ad_frame_outcome(self, snapshot: Snapshot, elapsed: float, first: bool) -> str | None:
        """App-specific end of an ad seen on this frame ("ad_ended"), or None."""
        return None

    def _skip_ad_controls(self, snapshot: Snapshot) -> bool:
        """True on the app's own page: no >> / corner skip there (CASHZINE banners)."""
        return False

    def handle_ad(self, assume_ad: bool = False) -> str:
        outer = getattr(self, "_ad_shots", None)
        shots: list[Path] = []
        self._ad_shots = shots
        outcome = "error"
        try:
            outcome = self._handle_ad(assume_ad)
            return outcome
        finally:
            self._ad_shots = outer
            if outer is not None:
                outer.extend(shots)
            else:
                self._prune_ad_shots(shots, outcome)

    def _handle_ad(self, assume_ad: bool = False) -> str:
        self._set_ad_host(None)
        start = time.monotonic()
        deadline = start + self.ad_timeout
        segment_start = start
        # assume_ad: the caller already knows an ad is playing (a watch-ad button was
        # tapped and the app's tab bar vanished) even if no marker can be read.
        ad_seen = assume_ad
        closed = False
        index = 0
        tried_x: set[tuple[int, int]] = set()
        tried_skip: set[tuple[int, int]] = set()
        corner_skips = 0
        next_clicks = 0
        next_blocked = False
        system_hits = 0
        seq_total: int | None = None
        back_presses = 0
        install_backs = 0
        keep_watch_taps = 0
        stuck_reason: str | None = None
        play_endcard_since: float | None = None
        play_endcard_taps = 0
        play_sheet_dismissals = 0
        survey_frames = 0
        survey_skips = 0
        survey_backs = 0
        moloco_extended = False
        saw_reward_countdown = False
        last_progress = start
        last_screen = ""
        last_signature: tuple[int, ...] | None = None
        remote_host_logged = False
        paused_mark = self.control.paused_seconds
        while True:
            self.control.checkpoint()
            # Time spent paused (here or inside capture) does not count against the
            # ad: shift the clocks so resuming does not trigger an instant timeout.
            paused_delta = self.control.paused_seconds - paused_mark
            if paused_delta > 0:
                paused_mark += paused_delta
                deadline += paused_delta
                segment_start += paused_delta
                last_progress += paused_delta
                if play_endcard_since is not None:
                    play_endcard_since += paused_delta
            now = time.monotonic()
            if now >= deadline:
                if not ad_seen or back_presses >= self.max_back_presses:
                    break
                back_presses += 1
                self.logger.console(
                    f"[{self.name}] 廣告 {round(now - start)} 秒仍無關閉鈕，按返回後繼續等待"
                    f"（{back_presses}/{self.max_back_presses}）"
                )
                self.logger.event("ad_back", app=self.key, count=back_presses, elapsed=round(now - start, 1))
                self.adb.keyevent("BACK")
                time.sleep(2.0)
                now = time.monotonic()
                deadline = now + self.end_card_timeout
                # The end card's X may be tapped at once; the min watch is over.
                segment_start = now - max(self.ad_min_watch, 4.0)
                tried_x.clear()
                tried_skip.clear()
            elapsed = time.monotonic() - segment_start
            snapshot = self.capture(f"ad_{index:02d}")
            index += 1
            foreground = snapshot.foreground
            # Per-ad cap (InMobi 60 s; apps such as CASHZINE set their own). The
            # default _ad_timeout_for returns ad_timeout, so other ads keep their deadline.
            deadline = min(deadline, segment_start + self._ad_timeout_for(foreground.activity))
            if not moloco_extended and "moloco" in (foreground.activity or "").lower():
                moloco_extended = True
                deadline = max(deadline, segment_start + max(self.ad_timeout, MOLOCO_AD_TIMEOUT))
            frame_outcome = self._ad_frame_outcome(snapshot, elapsed, index == 1)
            if frame_outcome is not None:
                return frame_outcome
            if self._ad_frame_hook(snapshot):
                continue
            remote_ad = is_remote_ad_surface(foreground.package, foreground.activity)
            if remote_ad:
                # Meta's ad drawn inside Facebook: handle it like an in-app ad.
                ad_seen = True
                self._set_ad_host(foreground.package)
                if not remote_host_logged:
                    remote_host_logged = True
                    self.logger.event(
                        "ad_remote_host", app=self.key, package=foreground.package, activity=foreground.activity
                    )
            if not remote_ad and foreground.package and foreground.package != self.package:
                kind = classify_destination(foreground.package, self.package)
                if should_block_redirect(foreground.package, self.package):
                    self.logger.event(
                        "ad_redirect_blocked",
                        app=self.key,
                        package=foreground.package,
                        activity=foreground.activity,
                        kind=kind,
                    )
                    self._authorize_back(foreground.package)
                    self.adb.keyevent("BACK")
                    time.sleep(1.5)
                    if self.adb.foreground().package == self.package:
                        # Back closed only the store page laid over the ad: the ad
                        # and its reward are still there (phone ad_redirect_closed).
                        self.logger.event("ad_redirect_closed", app=self.key, package=foreground.package)
                    else:
                        self.recover_to_app()
                    ad_seen = True
                    continue
                if kind == "SYSTEM":
                    # Launcher / system UI is not an ad. Do not poll it until the
                    # timeout: bring the reward app back, and stop if no ad was seen.
                    system_hits += 1
                    self.logger.event(
                        "ad_system_surface", app=self.key, package=foreground.package, count=system_hits
                    )
                    if system_hits >= self.system_surface_limit:
                        self.recover_to_app()
                        if not ad_seen:
                            return "no_ad"
                        system_hits = 0
                    else:
                        time.sleep(self.poll_interval)
                    continue
                ad_seen = True
            system_hits = 0
            if self._looks_like_ad(snapshot):
                ad_seen = True
                self._last_ad_frame_at = time.monotonic()

            if ad_seen and is_ad_survey(snapshot):
                survey_frames += 1
                if survey_frames == 1:
                    self.logger.console(f"[{self.name}] 廣告換成問卷，不作答，找略過")
                    self.logger.event("ad_survey", app=self.key, elapsed=round(elapsed, 1))
                width, height = self._dims(snapshot)
                skip = find_survey_skip(snapshot, width, height)
                if skip is not None and survey_skips < MAX_SURVEY_SKIPS:
                    survey_skips += 1
                    self.logger.event("ad_survey_skip", app=self.key, text=skip.text, center=skip.center)
                    self.adb.tap(*skip.center)
                    time.sleep(1.5)
                    continue
                if survey_frames % SURVEY_BACK_EVERY == 0 and survey_backs < MAX_SURVEY_BACKS:
                    survey_backs += 1
                    self.logger.event("ad_survey_back", app=self.key, count=survey_backs)
                    self.adb.keyevent("BACK")
                    time.sleep(1.5)
                    continue

            keep = find_keep_watching(snapshot)
            if keep is not None and keep_watch_taps < MAX_KEEP_WATCH_TAPS:
                # "确认关闭？…不会获得任何奖励": the X came too early. Keep watching
                # and give the video its full time again (phone 1.2.64).
                keep_watch_taps += 1
                ad_seen = True
                self.logger.console(f"[{self.name}] 廣告問是否放棄獎勵，按「{keep.text}」繼續觀看")
                self.logger.event("ad_keep_watching", app=self.key, center=keep.center, count=keep_watch_taps)
                self.adb.tap(*keep.center)
                time.sleep(1.5)
                now = time.monotonic()
                segment_start = now
                last_progress = now
                deadline = max(deadline, now + self.ad_timeout)
                continue

            if has_mintegral_reward_countdown(snapshot):
                saw_reward_countdown = True
            if (
                ad_seen
                and elapsed >= MINTEGRAL_PLACEHOLDER_WAIT
                and is_mintegral_placeholder(snapshot, saw_reward_countdown, self._has_ad_countdown(snapshot))
            ):
                # Grey Mintegral placeholder, no video: leave now instead of waiting
                # out the timeout for a reward that never comes (phone ad_no_fill).
                self.logger.console(f"[{self.name}] 廣告沒有載入影片（空白廣告），提早離開")
                self.logger.event("ad_no_fill", app=self.key, elapsed=round(elapsed, 1), activity=foreground.activity)
                for target in self._find_close_targets(snapshot)[:2]:
                    self.adb.tap(*target.center)
                    time.sleep(1.2)
                    check = self.capture(f"ad_no_fill_check_{index:02d}")
                    if check.foreground.package == self.package and not self._looks_like_ad(check):
                        return "ad_no_fill"
                self.adb.keyevent("BACK")
                time.sleep(1.2)
                self.recover_to_app()
                return "ad_no_fill"

            if (
                ad_seen
                and elapsed >= 4
                and foreground.package == self.package
                and self._has_app_chrome(snapshot)
                and not self._looks_like_ad(snapshot)
            ):
                self.logger.event("ad_ended", app=self.key, elapsed=round(elapsed, 1))
                return "ad_ended"

            back = self._install_card_back(snapshot)
            if back is not None and install_backs < self.max_install_card_backs:
                # In-ad "app install" card ("» Skip to Google Play" + a white sheet
                # with "Install"): its "←" (top left of the sheet) closes it. Never
                # tap Install / Skip to Google Play. It kept BITWALK stuck for 3+ min
                # per ad (run_20261112_075404).
                install_backs += 1
                self.logger.console(f"[{self.name}] 關閉 App 安裝卡（←）：{back.center}")
                self.logger.event("install_card_back", app=self.key, center=back.center, score=back.score)
                self.adb.tap(*back.center)
                time.sleep(1.5)
                continue

            current, total = self._ad_sequence(snapshot)
            if total:
                seq_total = total
            if current is None and seq_total:
                current = next_clicks + 1
            final_ad = bool(seq_total and current and current >= seq_total)

            if ad_seen and elapsed >= self.ad_min_watch:
                x_targets = [target for target in self._find_close_targets(snapshot) if target.center not in tried_x]
                if remote_ad:
                    # Meta ad in Facebook: only its top bar holds its controls.
                    x_targets = [t for t in x_targets if in_remote_control_band(t.center[1], self._dims(snapshot)[1])]
                for target in x_targets[:2]:
                    tried_x.add(target.center)
                    self.logger.console(f"[{self.name}] 偵測到廣告 [X]，關閉：{target.center}")
                    self.logger.event(
                        "close_ad_x",
                        app=self.key,
                        center=target.center,
                        source=target.source,
                        score=target.score,
                    )
                    self.adb.tap(*target.center)
                    time.sleep(1.5)
                    check = self.capture(f"ad_x_check_{index:02d}")
                    if (
                        check.foreground.package == self.package
                        and not self._looks_like_ad(check)
                        and not self._find_close_targets(check)
                        and find_keep_watching(check) is None
                    ):
                        closed = True
                        break
                if closed:
                    break

            own_page = self._skip_ad_controls(snapshot)
            if (
                ad_seen
                and not own_page
                and not next_blocked
                and next_clicks < self.max_next_ads
                and self._next_click_allowed(ad_seen, elapsed)
            ):
                next_targets = self._find_next_targets(snapshot)
                if remote_ad:
                    next_targets = [
                        t for t in next_targets if in_remote_control_band(t.center[1], self._dims(snapshot)[1])
                    ]
                if next_targets:
                    target = next_targets[0]
                    if not self._valid_tap_bounds(target.bounds, size=self._dims(snapshot)):
                        self.logger.event(
                            "next_invalid_bounds",
                            app=self.key,
                            text=target.text,
                            bounds=[target.bounds.x1, target.bounds.y1, target.bounds.x2, target.bounds.y2],
                        )
                        next_blocked = True
                    else:
                        self.logger.console(
                            f"[{self.name}] 點擊 NEXT AD -> {target.text!r} @ {target.center}"
                        )
                        self.logger.event(
                            "next_ad",
                            app=self.key,
                            text=target.text,
                            center=target.center,
                            count=next_clicks + 1,
                        )
                        self.adb.tap(*target.center)
                        time.sleep(1.5)
                        check = self.capture(f"ad_next_check_{index:02d}")
                        if self._looks_like_ad(check):
                            next_clicks += 1
                            segment_start = time.monotonic()
                            tried_skip.clear()
                            # Each ad in a multi-ad sequence gets its own time budget.
                            deadline = max(deadline, segment_start + self.ad_timeout)
                            continue
                        if check.foreground.package == self.package and self._has_app_chrome(check):
                            return "ad_ended"
                        self.logger.event(
                            "next_unconfirmed",
                            app=self.key,
                            foreground=check.foreground.component,
                        )
                        next_blocked = True

            skip_wait = self.ad_min_watch + (0 if final_ad else self.corner_skip_grace)
            if ad_seen and not own_page and elapsed >= skip_wait and corner_skips < self.max_corner_skips:
                skips = [
                    button
                    for button in self._corner_buttons(snapshot)
                    if button.kind == "next" and button.center not in tried_skip
                    and (not remote_ad or in_remote_control_band(button.center[1], self._dims(snapshot)[1]))
                ]
                if skips:
                    button = skips[0]
                    tried_skip.add(button.center)
                    corner_skips += 1
                    self.logger.console(f"[{self.name}] 點擊廣告右上角 >>：{button.center}")
                    self.logger.event(
                        "corner_skip",
                        app=self.key,
                        center=button.center,
                        score=round(button.score, 3),
                        final_ad=final_ad,
                        sequence=[current, seq_total],
                    )
                    self.adb.tap(*button.center)
                    time.sleep(1.5)
                    check = self.capture(f"ad_skip_check_{index:02d}")
                    if check.foreground.package == self.package and not self._looks_like_ad(check):
                        closed = True
                        break
                    continue

            if ad_seen and is_play_store_endcard(snapshot):
                width, height = self._dims(snapshot)
                skip_line = find_play_endcard_button(snapshot, width, height)
                if (
                    skip_line is not None
                    and play_sheet_dismissals < MAX_PLAY_SHEET_DISMISSALS
                    and has_play_install_sheet(snapshot)
                ):
                    # Google Play's install sheet is over the end card: a tap
                    # outside it (on Skip) only dismisses it (phone 1.2.90).
                    play_sheet_dismissals += 1
                    play_endcard_since = None
                    self.logger.event("ad_play_sheet_dismiss", app=self.key, count=play_sheet_dismissals,
                                      center=skip_line.center)
                    self.adb.tap(*skip_line.center)
                    time.sleep(2.0)
                    last_progress = time.monotonic()
                    continue
                if play_endcard_since is None:
                    play_endcard_since = time.monotonic()
                    self.logger.event("ad_play_endcard", app=self.key)
                elif time.monotonic() - play_endcard_since >= PLAY_ENDCARD_GRACE:
                    if skip_line is not None and play_endcard_taps < MAX_PLAY_ENDCARD_TAPS:
                        # No X after the grace: the store opens, Back (redirect
                        # handling above) returns to the ad, whose X then shows.
                        play_endcard_taps += 1
                        play_endcard_since = None
                        self.logger.console(f"[{self.name}] 只剩 Skip to Google Play，點一次讓 X 出現")
                        self.logger.event("ad_play_endcard_tap", app=self.key, count=play_endcard_taps,
                                          center=skip_line.center)
                        self.adb.tap(*skip_line.center)
                        time.sleep(2.5)
                        last_progress = time.monotonic()
                        continue
                    stuck_reason = "only Skip to Google Play left"
                    break
            else:
                play_endcard_since = None

            # No countdown, nothing changes, nothing to tap for a minute: stuck.
            signature = screen_signature(snapshot.image)
            moving = elapsed < MOTION_PROGRESS_MAX and image_moved(last_signature, signature)
            if signature is not None:
                last_signature = signature
            screen_text = normalize_loose(snapshot.text)
            if screen_text != last_screen or self._has_ad_countdown(snapshot) or moving:
                last_progress = time.monotonic()
                last_screen = screen_text
            if is_stuck(ad_seen, elapsed, self.ad_min_watch, time.monotonic() - last_progress):
                stuck_reason = f"no countdown, no control, no change for {NO_PROGRESS_SECONDS:g} s"
                break

            if not ad_seen and elapsed >= 6:
                break
            time.sleep(self.poll_interval)

        if closed:
            time.sleep(1.2)
            self.recover_if_needed()
            return "ad_closed"

        if stuck_reason is not None:
            self.logger.console(f"[{self.name}] 廣告卡住（{stuck_reason}），提早離開")
            self.logger.event("ad_stuck", app=self.key, reason=stuck_reason)
        if ad_seen:
            self.logger.console(f"[{self.name}] 廣告未見關閉鈕，返回 App")
            self.logger.event("ad_timeout", app=self.key, back_presses=back_presses)
            self.adb.keyevent("BACK")
            time.sleep(1.5)
            self.recover_to_app()
            return "ad_timeout"
        return "no_ad"

    def _since_own_action(self) -> float:
        """Seconds since the guard's last action; -1.0 if it never acted."""
        fn = getattr(self.adb, "since_last_action", None)
        return fn() if callable(fn) else -1.0

    def _user_touched_since_action(self) -> bool:
        """True when a real finger touched the screen after the guard's last action."""
        touch = getattr(self, "touch", None)
        if touch is None or not getattr(touch, "available", False):
            return False
        last_action_at = getattr(self.adb, "last_action_at", None)
        return bool(last_action_at is not None and touch.touched_since(last_action_at))

    def _is_launcher(self, package: str) -> bool:
        """Launcher / system surface: not the user's app, not an ad."""
        return package in KNOWN_LAUNCHERS or classify_destination(package, self.package) == "SYSTEM"

    def _is_users_app(self, package: str, activity: str = "") -> bool:
        """Is the foreground app the user's own app (not the ad, not a redirect)?

        Checks in order, first match wins (see redirect_judge.is_users_app)."""
        since_own_action = self._since_own_action()
        user_touched = self._user_touched_since_action()
        since_ad_frame = self._last_ad_frame_at if self._last_ad_frame_at else -1.0
        result = is_users_app(
            package,
            self.package,
            since_own_action=since_own_action,
            user_touched=user_touched,
            is_launcher=self._is_launcher(package),
            is_settings=package == "com.android.settings",
            since_own_home=self.adb.since_home(),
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

    # ------------------------------------------------ yield to the user (S20)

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

    # ------------------------------------- claims, sheets and blockers (S23)

    LATE_CONFIRM_WAIT = 3.0
    LATE_CONFIRM_POLL = 0.5

    def _blocked(self, snapshot: Snapshot) -> str | None:
        """Message of a screen that must never be touched (AHEALTH sleep mode)."""
        if not self.blocker_screens:
            return None
        loose = normalize_loose(snapshot.ocr.text)
        for term, message in self.blocker_screens.items():
            if term and normalize_loose(term) in loose:
                self._blocked_term = term
                return message
        return None

    def _stop_on_blocker(self, result: CollectResult, snapshot: Snapshot) -> bool:
        message = self._blocked(snapshot)
        if message is None:
            return False
        self.logger.event("blocker_screen", app=self.key, term=getattr(self, "_blocked_term", ""))
        self.logger.console(f"[{self.name}] {message}")
        result.skipped_reason = message
        return True

    def _close_done_sheet(self) -> bool:
        """Tap "完成" of a sheet (never "2倍點數"); returns whether it was a received sheet."""
        if not self.done_terms:
            return False
        snapshot = self.capture("done_check")
        line = find_exact(snapshot.ocr.lines, self.done_terms)
        if line is None:
            return False
        if not self._valid_tap_bounds(line.bounds, max_area_ratio=0.2, size=self._dims(snapshot)):
            return False
        received = is_received_sheet(l.text for l in snapshot.ocr.lines)
        self.logger.event("done_sheet", app=self.key, text=line.text, received=received)
        self.adb.tap(*line.center)
        time.sleep(1.0)
        return received

    def _await_late_confirm(self, label: str, before: Snapshot | None = None) -> bool:
        """A reward dialog that shows up shortly after the ad: confirm it.
        A refusal ends the wait unpaid; a new success word counts (phone 1.2.73)."""
        waited = 0.0
        tries = 0
        while waited < self.LATE_CONFIRM_WAIT:
            time.sleep(self.LATE_CONFIRM_POLL)
            waited += self.LATE_CONFIRM_POLL
            tries += 1
            snapshot = self.capture(f"{label}_{tries}")
            if snapshot.foreground.package and snapshot.foreground.package != self.package:
                continue
            refused = refusal_text(snapshot.ocr.text)
            if refused is not None:
                self.logger.event("claim_refused", app=self.key, message=refused, late=True)
                closer = find_exact(snapshot.ocr.lines, REFUSAL_CLOSE_TERMS)
                if closer is not None:
                    self.adb.tap(*closer.center)
                    time.sleep(1.0)
                return False
            success = success_text(snapshot.ocr.text, before.ocr.text if before is not None else None)
            if success is not None:
                self.logger.event("claim_success_text", app=self.key, message=success, late=True)
                self._close_after_success(snapshot)
                return True
            if not self._looks_like_dialog(snapshot):
                continue
            confirm = self._find_dialog_confirm(snapshot)
            if confirm is None:
                continue
            self.logger.event("confirm_reward", app=self.key, text=confirm.text, center=confirm.center, late=True)
            self.adb.tap(*confirm.center)
            time.sleep(1.0)
            return True
        return False

    # ------------------------------------------- sub-pages and scrolling (S22)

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
        for _ in range(6):
            self.adb.swipe(x, int(height * 0.3), x, int(height * 0.8), 300)
            time.sleep(0.35)
        time.sleep(0.8)

    def recover_if_needed(self) -> None:
        foreground = self.adb.foreground()
        if foreground.package != self.package:
            self.recover_to_app()

    def scan(self) -> CollectResult:
        result = CollectResult(app=self.key, package=self.package)
        if not self.launch():
            result.errors.append("app did not reach the foreground")
            return result
        result.launched = True
        snapshot = self.capture("scan")
        candidates = snapshot.candidates(
            self.reward_terms,
            avoid=self.avoid_terms,
            prefer_nodes=self.use_nodes,
            exact_terms=self.exact_terms,
        )
        seen: set[str] = set()
        for candidate in candidates:
            label = candidate.text.strip()
            if not label or label in seen:
                continue
            seen.add(label)
            result.candidates.append(label)
            self.logger.console(
                f"[{self.name}] 候選：{label!r} @ {candidate.center} ({candidate.source}, score={candidate.score})"
            )
        result.skipped_reason = "no candidates" if not result.candidates else ""
        self.logger.event(
            "scan",
            app=self.key,
            package=self.package,
            foreground=snapshot.foreground.component,
            candidates=result.candidates,
            ocr_text=snapshot.ocr.text[-2000:],
        )
        return result

    def probe(self) -> Snapshot:
        if not self.launch():
            raise AdbError(f"{self.name} did not reach the foreground")
        return self.capture("probe")



