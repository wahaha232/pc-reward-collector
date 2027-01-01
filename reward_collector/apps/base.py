from __future__ import annotations

import re
import time
from dataclasses import dataclass, field
from pathlib import Path

from ..action_gate import GatedAdb
from ..adb import Adb, AdbError
from ..ad_rules import (
    MAX_CONSECUTIVE_NO_FILL,
    MINTEGRAL_PLACEHOLDER_WAIT,
    MOLOCO_AD_TIMEOUT,
    NO_PROGRESS_SECONDS,
    PLAY_ENDCARD_GRACE,
    is_remote_ad_surface,
    is_stuck,
    screen_signature,
)
from ..claim_rules import (
    REFUSAL_CLOSE_TERMS,
    claim_question_buttons,
    find_exact,
    is_claim_question,
    is_received_sheet,
    received_sheet_recount,
    refusal_text,
    success_text,
)
from ..control import Control
from ..grey_buttons import MIN_SAMPLES as GREY_MIN_SAMPLES, NoRewardTracker, grey_verdict
from ..ocr import OcrLine, OcrResult
from ..redirect import (
    KNOWN_LAUNCHERS,
    STORE_OR_BROWSER,
    classify_destination,
    is_dual_app_chooser,
    is_launcher_package,
    is_system_overlay,
    is_unsafe_reward_text,
    should_block_redirect,
)
from ..redirect_judge import is_users_app
from ..runlog import RunLog
from ..screen import Snapshot, Target, capture
from ..ui import Bounds, normalize_loose
from ..vision import find_corner_buttons, find_next_arrows, find_template, find_x_close
from .ad_session import AdSegmentState, AdSessionMixin
from .tab_nav import MAX_SUB_PAGE_REOPENS, TabNavMixin, TabScroll
from .targets import TargetFinderMixin
from .user_guard import UserGuardMixin

AD_OUTCOMES = frozenset({"ad_closed", "ad_ended", "ad_timeout"})


class RewardTargetReached(Exception):
    """Raised inside collect() once --stop-after rewards have been collected."""


class RunTimeout(Exception):
    """One app ran longer than MAX_RUN_SECONDS / MAX_UNBOUNDED_RUN_SECONDS (S35)."""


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


class BaseApp(AdSessionMixin, TargetFinderMixin, TabNavMixin, UserGuardMixin):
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
    # Strips whose next coins stand where the collected ones stood.
    fresh_after_swipe: tuple[str, ...] = ()
    alt_chrome_terms: tuple[str, ...] = ()
    # S23: "完成" of a received sheet, screens that must never be touched, and
    # whether a reward button that just vanished counts as a collected reward.
    done_terms: tuple[str, ...] = ()
    # Button on the received sheet that doubles the points after an ad (AHEALTH 「2倍點數」).
    double_terms: tuple[str, ...] = ()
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
        "to be rewarded",
        "rewarded in",
        "秒後獲得獎勵",
        "秒後可獲得獎勵",
        "秒後可領取獎勵",
    )
    ad_button_words: tuple[str, ...] = ("廣告", "影片", "watch", "video")
    chrome_terms: tuple[str, ...] = ()
    page_markers: tuple[str, ...] = ()
    confirm_terms: tuple[str, ...] = (
        "確定", "確認", "知道了", "OK", "Got it", "Continue", "繼續", "領取", "關閉",
    )
    dialog_terms: tuple[str, ...] = ("恭喜", "成功", "已獲得", "獲得獎勵", "已領取", "您獲得了")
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

    MAX_RUN_SECONDS = 3600
    MAX_UNBOUNDED_RUN_SECONDS = 7200
    attempt_grid = 60
    attempt_text_chars = 6
    no_effect_recheck_wait = 3.0
    ad_start_wait = 20.0
    ad_start_poll = 2.0
    split_pattern: re.Pattern[str] | None = None
    balance_pattern: re.Pattern[str] | None = None
    balance_top_ratio = 1.0
    balance_left_ratio = 0.0
    no_candidate_retries = 2
    max_clean_restarts = 5
    clean_restarts = 0
    ad_trapped = False
    repeatable_rewards = False
    max_supply_waits = 3
    supply_wait_seconds = 60.0
    LATE_CONFIRM_WAIT = 3.0
    LATE_CONFIRM_POLL = 0.5

    def __init__(self, adb: Adb, logger: RunLog, control: Control | None = None):
        # Every tap / swipe / BACK must be on the target app (phone ActionGate).
        self.adb = GatedAdb(
            adb,
            self.package,
            logger,
            self.key,
            protected_surface=lambda package: classify_destination(package, self.package) == "SYSTEM",
            touch_source=lambda: getattr(self, "touch", None),
        )
        self.logger = logger
        self.control = control or Control(enabled=False)
        self.out_dir = logger.app_dir(self.key)
        self.width, self.height = adb.screen_size()
        # Explicit instance state (replaces scattered dynamic attributes).
        self.last_result: CollectResult | None = None
        self.clean_restarts: int = 0
        self.ad_trapped: bool = False
        self._last_ad_frame_at: float = 0.0
        self._user_left_at: float = 0.0
        self._touch_seen_at: float = 0.0
        self._reward_target: int | None = None
        self._run_started: float | None = None
        self._run_paused_base: float = 0.0
        self._paused_seen: float = 0.0
        self._shot_seq: int = 0
        self._ad_shots: list[Path] | None = None
        self._fallback_disabled: set[str] = set()
        self._fallback_ad_text: str = ""
        self._dead_targets: NoRewardTracker | None = None
        self._ad_supply_gaps: int = 0
        self._collect_tab: str = ""
        self._grey_image: tuple[Snapshot, object] | None = None
        self._corner_cache: tuple | None = None
        self._last_after: Snapshot | None = None
        self._answering_question: bool = False
        self._blocked_term: str = ""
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

    def _tap_checked(self, point: tuple[int, int], text: str, where: str) -> bool:
        """Tap; a tap refused by the action gate is logged as tap_failed."""
        sent = self.adb.tap(*point)
        if sent is False:
            self.logger.event("tap_failed", app=self.key, text=text, center=point, where=where)
            return False
        return True

    def launch(self) -> bool:
        self.logger.console(f"[{self.name}] 啟動 {self.package}")
        self.logger.event("launch", app=self.key, package=self.package)
        try:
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

    def _check_run_time(self) -> None:
        """With a reward target, one app runs at most MAX_RUN_SECONDS; without one,
        a looser safety cap (MAX_UNBOUNDED_RUN_SECONDS) still applies (pauses excluded)."""
        started = getattr(self, "_run_started", None)
        if started is None:
            return
        cap = self.MAX_RUN_SECONDS if getattr(self, "_reward_target", None) else self.MAX_UNBOUNDED_RUN_SECONDS
        paused = getattr(self.control, "paused_seconds", 0.0) - getattr(self, "_run_paused_base", 0.0)
        elapsed = time.monotonic() - started - paused
        if elapsed > cap:
            self.logger.event("run_timeout", app=self.key, seconds=round(elapsed), cap=cap)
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
            self._paused_seen = paused
            self._wait_until_usable()
        self.adb.collapse_statusbar()
        self._shot_seq = getattr(self, "_shot_seq", 0) + 1
        mark = getattr(self.adb, "mark_screen_read", None)
        if callable(mark):
            # A real touch after this point makes targets from this snapshot stale.
            mark()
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
        if label.count("_dual") < 3 and self._cancel_dual_app_chooser(snapshot):
            return self.capture(f"{label}_dual")
        return snapshot

    def _cancel_dual_app_chooser(self, snapshot: Snapshot) -> bool:
        """The 雙開 sheet over an ad: press its 取消 and the ad goes on."""
        if not is_dual_app_chooser(snapshot.foreground.package, snapshot.foreground.activity):
            return False
        cancel = find_exact(snapshot.ocr.lines, ("取消",))
        if cancel is None or not self.adb.cancel_dual_app_chooser(*cancel.center):
            return False
        self.logger.event("dual_app_cancel", app=self.key, center=cancel.center)
        time.sleep(1.0)
        return True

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

    def _after_ad_cleanup(self) -> None:
        """Close the app's own reward dialog left after an ad."""
        try:
            self.dismiss_popups()
        except AdbError as exc:
            self.logger.event("after_ad_cleanup_error", app=self.key, error=str(exc))

    @classmethod
    def _attempt_key(cls, candidate: Target) -> str:
        """Key for the per-button repeat limit."""
        cx, cy = candidate.center
        grid = cls.attempt_grid
        prefix = normalize_loose(candidate.text)[: cls.attempt_text_chars]
        return f"{prefix}@{round(cx / grid)},{round(cy / grid)}"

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
            b = candidate.bounds
            pad = 20
            wider = Bounds(
                max(0, b.x1 - pad),
                max(0, b.y1 - pad),
                min(image.size[0], b.x2 + pad),
                min(image.size[1], b.y2 + pad),
            )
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

    def _candidate_allowed(self, candidate: Target, snapshot: Snapshot) -> bool:
        """App-specific last check on a reward candidate (default: allowed)."""
        return True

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
                continue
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
        """Whether a late-starting ad really paid (balance / late confirm).
        Apps with their own verifier (LINE 散步趣) override this."""
        if outcome not in ("ad_closed", "ad_ended"):
            return False
        if self._ad_reward_confirmed(before, label):
            return True
        return self._await_late_confirm(f"{label}_confirm")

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

    GIVEN_UP_AD_SECONDS = 60.0

    def _same_ad_given_up(self, snapshot: Snapshot) -> bool:
        """The ad on screen is the one just given up on (Back did not close it)."""
        given_up = getattr(self, "_given_up_ad", None)
        if not given_up:
            return False
        activity, when = given_up
        if time.monotonic() - when > self.GIVEN_UP_AD_SECONDS:
            return False
        return bool(activity) and activity == (snapshot.foreground.activity or "")

    def _recover_main_screen(self, snapshot: Snapshot) -> bool:
        """Try to get back to the app's main screen."""
        if self._looks_like_ad(snapshot):
            self.logger.event("leftover_ad", app=self.key, foreground=snapshot.foreground.component)
            if self._same_ad_given_up(snapshot):
                self.logger.console(f"[{self.name}] 剛判定卡住的同一則廣告還在，不再重等")
                self.logger.event("leftover_ad_given_up", app=self.key, foreground=snapshot.foreground.component)
                outcome = "ad_timeout"
            else:
                outcome = self.handle_ad()
            if outcome == "ad_timeout":
                if self.clean_restarts < self.max_clean_restarts:
                    self.clean_restarts += 1
                    self.logger.console(
                        f"[{self.name}] 廣告關不掉，重新開啟 App（{self.clean_restarts}/{self.max_clean_restarts}）"
                    )
                    self.logger.event("clean_restart", app=self.key, count=self.clean_restarts)
                    self._given_up_ad = None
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
        info_hits: dict[str, int] = {}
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
            extra = 0
            index = -1
            rewards_seen = result.rewards
            while True:
                index += 1
                if index >= limit + extra:
                    break
                if result.rewards > rewards_seen:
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
                    last_scroll_text = normalize_loose(snapshot.ocr.text)
                    scrolled += 1
                    self.logger.event("scroll_more", app=self.key, tab=tab, page=scrolled)
                    self._scroll_page(scroll, snapshot)
                    if tab in self.fresh_after_swipe:
                        attempts.clear()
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
                    retries = 0 if getattr(self, "_supply_retry_round", False) else self.info_dialog_retries
                    if info_hits[key] > retries:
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
                    self.logger.event("reward_claimed_direct", app=self.key, tab=tab, text=candidate.text)
                    self._reward_done(result, "claimed")
                    outcome = "claimed"
                if self.done_terms:
                    self._doubled = False
                    received = self._close_done_sheet()
                    if self._doubled:
                        self._reward_done(result, "double")
                    recount = received_sheet_recount(outcome) if received else None
                    if recount == "claimed":
                        self._reward_done(result, "claimed")
                    elif recount == "ad_confirmed_late":
                        result.unconfirmed = max(0, result.unconfirmed - 1)
                        self._reward_done(result, "ad_sheet_late")
                if outcome in ("no_change", "changed") and after is not None and self._still_offered(candidate, after):
                    recheck, late_ad = self._wait_for_late_ad(f"recheck_{tab or 'home'}_{index}", expect_ad)
                    if late_ad or (expect_ad and not self._has_app_chrome(recheck)):
                        self.logger.event("ad_detected_late", app=self.key, foreground=recheck.foreground.component)
                        late_outcome = self.handle_ad(assume_ad=not late_ad)
                        if late_outcome == "ad_no_fill":
                            self._ad_supply_gaps += 1
                            consecutive_no_fill += 1
                            self._after_ad_cleanup()
                            if consecutive_no_fill >= MAX_CONSECUTIVE_NO_FILL:
                                self.logger.console(f"[{self.name}] 連續 {consecutive_no_fill} 個空白廣告，先停止這個 App")
                                self.logger.event("ad_no_fill_stop", app=self.key, consecutive=consecutive_no_fill)
                                result.skipped_reason = result.skipped_reason or "ads not loading (no fill)"
                                return
                            continue
                        if late_outcome in ("ad_closed", "ad_ended"):
                            consecutive_no_fill = 0
                            info_hits.pop(key, None)
                            result.ads_closed += 1
                        self._after_ad_cleanup()
                        rewarded = self._late_ad_rewarded(late_outcome, snapshot, f"late_{tab or 'home'}_{index}")
                        if rewarded:
                            self._reward_done(result, "ad")
                        elif late_outcome in ("ad_closed", "ad_ended"):
                            result.unconfirmed += 1
                        continue
                    if not self._still_offered(candidate, recheck):
                        continue
                    if self.skip_no_reward_repeat:
                        self._dead_targets.record(tab, candidate.text, candidate.center)
                        self.logger.event(
                            "dead_target_skipped",
                            app=self.key,
                            tab=tab,
                            text=candidate.text,
                            center=candidate.center,
                            outcome=outcome,
                        )
                    attempts[key] = self.max_repeat_per_target
                    self.logger.console(f"[{self.name}] 點擊後沒有反應，改找下一個按鈕：{candidate.text!r}")
                    self.logger.event("tap_no_effect", app=self.key, tab=tab, text=candidate.text, outcome=outcome)
                    continue
                if self.skip_no_reward_repeat and (
                    outcome == "no_change" or (outcome == "changed" and result.rewards == rewards_before_tap)
                ):
                    self._dead_targets.record(tab, candidate.text, candidate.center)
                    attempts[key] = self.max_repeat_per_target
                    self.logger.event(
                        "dead_target_skipped",
                        app=self.key,
                        tab=tab,
                        text=candidate.text,
                        center=candidate.center,
                        outcome=outcome,
                    )
                if outcome == "no_change" and self.skip_no_reward_repeat:
                    continue
                if outcome == "no_change":
                    self.logger.console(f"[{self.name}] 畫面沒有變化，停止此頁籤")
                    self.logger.event("no_change", app=self.key, tab=tab, text=candidate.text)
                    break

    def _sweep_tab_order(self, result: CollectResult, attempts: dict, info_hits: dict):
        supply_waits = 0
        rewards_at_wait = -1
        self._supply_retry_round = False
        while True:
            yield from self.collection_tabs or ("",)
            self._supply_retry_round = False
            if not self.repeatable_rewards or getattr(self, "_ad_supply_gaps", 0) <= 0:
                return
            if result.rewards > rewards_at_wait:
                supply_waits = 0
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
            attempts.clear()
            info_hits.clear()
            # After a supply wait one "no ad" answer is enough: skip the extra
            # 8 s retry per button (BITWALK 12-18 spent ~6 min on 3 empty rounds).
            self._supply_retry_round = True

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
                if self._is_users_app(foreground.package, foreground.activity):
                    self._yield_to_user(foreground.package)
                    return "user_left"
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
            self.logger.console(f"[{self.name}] 目前沒有廣告可看（App 顯示說明視窗），關閉說明視窗")
            self.logger.event("info_dialog", app=self.key, center=info_close.center)
            self.adb.tap(*info_close.center)
            time.sleep(1.2)
            return "info_dialog"
        if expect_ad and not self._has_app_chrome(snapshot) and (
            not foreground.package or foreground.package == self.package
        ):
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
            self.logger.console(f"[{self.name}] App 顯示「{success}」，算已領取")
            self.logger.event("claim_success_text", app=self.key, message=success)
            self._close_after_success(snapshot)
            return "confirmed"
        if is_claim_question(snapshot.ocr.text):
            self.logger.event("claim_question", app=self.key)
            if not answered:
                # Answer it now: OCR may not read the answer button at all, so
                # waiting for the next sweep left the dialog open (HAHAGO 12-18).
                answer, _decline = claim_question_buttons(snapshot.ocr.lines, *self._dims(snapshot))
                if answer is not None:
                    self.logger.console(f"[{self.name}] 確認框：按確認 @ {answer}")
                    self.logger.event("claim_question_answer", app=self.key, center=answer)
                    if self._tap_checked(answer, "claim_answer", "claim_answer"):
                        self._answering_question = True
                        return self.after_reward(snapshot, f"{label}_answer", expect_ad=expect_ad)
            self._close_claim_question(snapshot)
            return "claim_question"
        if self._looks_like_dialog(snapshot):
            confirm = self._find_dialog_confirm(snapshot)
            if confirm is not None:
                self.logger.console(f"[{self.name}] 確認獎勵：{confirm.text!r} @ {confirm.center}")
                self.logger.event("confirm_reward", app=self.key, text=confirm.text, center=confirm.center)
                if not self._tap_checked(confirm.center, confirm.text, "confirm_reward"):
                    return "tap_failed"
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
            self.logger.event("question_answered", app=self.key)
            return "confirmed" if self._await_late_confirm(f"{label}_answer", before) else "changed"
        return "changed"

    def _close_claim_question(self, snapshot: Snapshot) -> bool:
        """Close a claim question that could not be answered, so it blocks nothing."""
        if not is_claim_question(snapshot.ocr.text):
            return False
        _answer, decline = claim_question_buttons(snapshot.ocr.lines, *self._dims(snapshot))
        self.logger.event("claim_question_closed", app=self.key, center=decline)
        if decline is not None:
            self.adb.tap(*decline)
        else:
            self.adb.keyevent("BACK")
        time.sleep(1.2)
        return True

    def _close_after_success(self, snapshot: Snapshot) -> None:
        close = self._find_dialog_confirm(snapshot)
        if close is None:
            line = find_exact(snapshot.ocr.lines, REFUSAL_CLOSE_TERMS)
            if line is not None and self._valid_tap_bounds(line.bounds, max_area_ratio=0.2, size=self._dims(snapshot)):
                close = Target(text=line.text, bounds=line.bounds, score=100, source="success_close")
        if close is not None:
            self.adb.tap(*close.center)
            time.sleep(1.0)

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

    def _double_line(self, snapshot: Snapshot):
        if not self.double_terms or not is_received_sheet(l.text for l in snapshot.ocr.lines):
            return None
        for line in snapshot.ocr.lines:
            value = normalize_loose(line.text)
            if any(normalize_loose(term) in value for term in self.double_terms):
                if self._valid_tap_bounds(line.bounds, max_area_ratio=0.2, size=self._dims(snapshot)):
                    return line
        return None

    def _watch_double(self, line) -> None:
        self.logger.console(f"[{self.name}] 看廣告領 2 倍點數")
        self.logger.event("double_points", app=self.key, text=line.text)
        self.adb.tap(*line.center)
        after, late_ad = self._wait_for_late_ad("double_after", True)
        if not late_ad and self._has_app_chrome(after) and self._double_line(after) is not None:
            # Still the same sheet: no ad today (daily limit / no fill).
            self.logger.event("double_no_ad", app=self.key)
            return
        outcome = self.handle_ad(assume_ad=not late_ad)
        self._after_ad_cleanup()
        self.logger.event("double_outcome", app=self.key, outcome=outcome)
        self._doubled = outcome in ("ad_closed", "ad_ended")

    def _done_fallback(self, snapshot: Snapshot):
        """Where 「完成」 is when OCR did not read it (app-specific); None = unknown."""
        return None

    def _close_done_sheet(self, allow_double: bool = True) -> bool:
        """Take the sheet's 「2倍點數」 ad once, then tap "完成"; returns whether it was a received sheet."""
        if not self.done_terms:
            return False
        snapshot = self.capture("done_check")
        double = self._double_line(snapshot) if allow_double else None
        if double is not None:
            self._watch_double(double)
            self._close_done_sheet(allow_double=False)
            return True
        line = find_exact(snapshot.ocr.lines, self.done_terms) or self._done_fallback(snapshot)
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
        """A reward dialog that shows up shortly after the ad: confirm it."""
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
            if not self._tap_checked(confirm.center, confirm.text, "late_confirm"):
                continue
            time.sleep(1.0)
            return True
        return False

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
