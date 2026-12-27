"""Ad playback state machine and screenshot pruning mixin for BaseApp."""
from __future__ import annotations

import sys
import time
from dataclasses import dataclass, field
from pathlib import Path

from ..adb import AdbError
from ..ad_rules import (
    BLANK_AD_SECONDS,
    BLANK_MAX_LINES,
    MAX_KEEP_WATCH_TAPS,
    MAX_PLAY_ENDCARD_TAPS,
    MAX_PLAY_SHEET_DISMISSALS,
    MAX_SURVEY_BACKS,
    MAX_SURVEY_SKIPS,
    MINTEGRAL_PLACEHOLDER_WAIT,
    MOLOCO_AD_TIMEOUT,
    MOTION_PROGRESS_MAX,
    NO_PROGRESS_SECONDS,
    PLAY_ENDCARD_GRACE,
    SURVEY_BACK_EVERY,
    find_keep_watching,
    find_play_endcard_button,
    find_survey_skip,
    has_mintegral_reward_countdown,
    has_play_install_sheet,
    image_moved,
    in_remote_control_band,
    is_ad_survey,
    is_blank,
    is_mintegral_placeholder,
    is_play_store_endcard,
    is_remote_ad_surface,
    is_stuck,
    screen_signature,
)
from ..redirect import classify_destination, should_block_redirect
from ..screen import Snapshot, Target
from ..ui import normalize_loose


def _base_attr(name: str, default):
    mod = sys.modules.get("reward_collector.apps.base")
    return getattr(mod, name, default) if mod is not None else default


@dataclass
class AdSegmentState:
    """Per-ad-segment state; rebuilt cleanly when advancing via NEXT AD."""

    start: float
    tried_x: set[tuple[int, int]] = field(default_factory=set)
    # An X that opened a store / shop gets one more press (InMobi: 5 of 5 ads
    # closed on the second one, 2026-12-26); after that it stays in tried_x.
    redirected_x: set[tuple[int, int]] = field(default_factory=set)
    last_x: tuple[int, int] | None = None
    blank_since: float | None = None
    tried_skip: set[tuple[int, int]] = field(default_factory=set)
    corner_skips: int = 0
    install_backs: int = 0
    keep_watch_taps: int = 0
    play_endcard_since: float | None = None
    play_endcard_taps: int = 0
    play_sheet_dismissals: int = 0
    survey_frames: int = 0
    survey_skips: int = 0
    survey_backs: int = 0
    moloco_extended: bool = False
    saw_reward_countdown: bool = False
    last_progress: float = 0.0
    last_screen: str = ""
    last_signature: tuple[int, ...] | None = None

    def __post_init__(self) -> None:
        if self.last_progress == 0.0:
            self.last_progress = self.start


class AdSessionMixin:
    """Ad watching loop, SDK-specific quirks, and ad screenshot pruning."""

    keep_screenshots = False
    PRUNE_OUTCOMES = frozenset({"ad_closed", "ad_ended"})

    corner_skip_grace = 15.0
    max_corner_skips = 3
    system_surface_limit = 2
    max_back_presses = 2
    end_card_timeout = 40.0
    inmobi_ad_timeout = 60.0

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

    def _next_click_allowed(self, ad_seen: bool, elapsed: float) -> bool:
        return bool(ad_seen) and elapsed >= self.ad_min_watch

    def _ad_timeout_for(self, activity: str | None) -> float:
        if "inmobi" in (activity or "").lower():
            return min(self.ad_timeout, self.inmobi_ad_timeout)
        if "moloco" in (activity or "").lower():
            return max(self.ad_timeout, _base_attr("MOLOCO_AD_TIMEOUT", MOLOCO_AD_TIMEOUT))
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
            self._set_ad_host(None)
            self._ad_shots = outer
            if outer is not None:
                outer.extend(shots)
            else:
                self._prune_ad_shots(shots, outcome)

    def _handle_ad(self, assume_ad: bool = False) -> str:
        self._set_ad_host(None)
        start = time.monotonic()
        deadline = start + self.ad_timeout
        seg = AdSegmentState(start=start)
        ad_seen = assume_ad
        closed = False
        index = 0
        next_clicks = 0
        next_blocked = False
        system_hits = 0
        seq_total: int | None = None
        back_presses = 0
        stuck_reason: str | None = None
        remote_host_logged = False
        last_activity = ""
        paused_mark = self.control.paused_seconds
        while True:
            self.control.checkpoint()
            paused_delta = self.control.paused_seconds - paused_mark
            if paused_delta > 0:
                paused_mark += paused_delta
                deadline += paused_delta
                seg.start += paused_delta
                seg.last_progress += paused_delta
                if seg.play_endcard_since is not None:
                    seg.play_endcard_since += paused_delta
                if seg.blank_since is not None:
                    seg.blank_since += paused_delta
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
                seg.start = now - max(self.ad_min_watch, 4.0)
                seg.tried_x.clear()
                seg.tried_skip.clear()
            elapsed = time.monotonic() - seg.start
            snapshot = self.capture(f"ad_{index:02d}")
            index += 1
            foreground = snapshot.foreground
            last_activity = foreground.activity or ""
            ad_cap = self._ad_timeout_for(foreground.activity)
            moloco_cap = _base_attr("MOLOCO_AD_TIMEOUT", MOLOCO_AD_TIMEOUT)
            if "moloco" in (foreground.activity or "").lower():
                if not seg.moloco_extended:
                    seg.moloco_extended = True
                    deadline = max(deadline, seg.start + max(self.ad_timeout, moloco_cap, ad_cap))
            elif ad_cap < self.ad_timeout:
                deadline = min(deadline, seg.start + ad_cap)
            elif not seg.moloco_extended and ad_cap > self.ad_timeout:
                deadline = max(deadline, seg.start + ad_cap)
            frame_outcome = self._ad_frame_outcome(snapshot, elapsed, index == 1)
            if frame_outcome is not None:
                return frame_outcome
            if self._ad_frame_hook(snapshot):
                continue
            remote_ad = is_remote_ad_surface(foreground.package, foreground.activity)
            if remote_ad:
                ad_seen = True
                self._set_ad_host(foreground.package)
                if not remote_host_logged:
                    remote_host_logged = True
                    self.logger.event(
                        "ad_remote_host", app=self.key, package=foreground.package, activity=foreground.activity
                    )
            else:
                self._set_ad_host(None)
            if not remote_ad and foreground.package and foreground.package != self.package:
                kind = classify_destination(foreground.package, self.package)
                if should_block_redirect(foreground.package, self.package):
                    if self._is_users_app(foreground.package, foreground.activity):
                        self._yield_to_user(foreground.package)
                        continue
                    self.logger.event(
                        "ad_redirect_blocked",
                        app=self.key,
                        package=foreground.package,
                        activity=foreground.activity,
                        kind=kind,
                    )
                    if seg.last_x is not None and seg.last_x not in seg.redirected_x:
                        seg.redirected_x.add(seg.last_x)
                        seg.tried_x.discard(seg.last_x)
                    seg.last_x = None
                    self._authorize_back(foreground.package)
                    self.adb.keyevent("BACK")
                    time.sleep(1.5)
                    try:
                        returned = self.adb.foreground().package == self.package
                    except AdbError:
                        returned = False
                    if returned:
                        self.logger.event("ad_redirect_closed", app=self.key, package=foreground.package)
                    else:
                        self.recover_to_app()
                    ad_seen = True
                    continue
                if kind == "SYSTEM":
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
                seg.survey_frames += 1
                if seg.survey_frames == 1:
                    self.logger.console(f"[{self.name}] 廣告換成問卷，不作答，找略過")
                    self.logger.event("ad_survey", app=self.key, elapsed=round(elapsed, 1))
                width, height = self._dims(snapshot)
                skip = find_survey_skip(snapshot, width, height)
                if skip is not None and seg.survey_skips < MAX_SURVEY_SKIPS:
                    seg.survey_skips += 1
                    self.logger.event("ad_survey_skip", app=self.key, text=skip.text, center=skip.center)
                    self.adb.tap(*skip.center)
                    time.sleep(1.5)
                    continue
                if seg.survey_frames % SURVEY_BACK_EVERY == 0 and seg.survey_backs < MAX_SURVEY_BACKS:
                    seg.survey_backs += 1
                    self.logger.event("ad_survey_back", app=self.key, count=seg.survey_backs)
                    self.adb.keyevent("BACK")
                    time.sleep(1.5)
                    continue

            keep = find_keep_watching(snapshot)
            if keep is not None and seg.keep_watch_taps < MAX_KEEP_WATCH_TAPS:
                seg.keep_watch_taps += 1
                ad_seen = True
                self.logger.console(f"[{self.name}] 廣告問是否放棄獎勵，按「{keep.text}」繼續觀看")
                self.logger.event("ad_keep_watching", app=self.key, center=keep.center, count=seg.keep_watch_taps)
                self.adb.tap(*keep.center)
                time.sleep(1.5)
                now = time.monotonic()
                seg.start = now
                seg.last_progress = now
                deadline = max(deadline, now + self.ad_timeout)
                continue

            if has_mintegral_reward_countdown(snapshot):
                seg.saw_reward_countdown = True
            mintegral_wait = _base_attr("MINTEGRAL_PLACEHOLDER_WAIT", MINTEGRAL_PLACEHOLDER_WAIT)
            if (
                ad_seen
                and elapsed >= mintegral_wait
                and is_mintegral_placeholder(snapshot, seg.saw_reward_countdown, self._has_ad_countdown(snapshot))
            ):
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
            if back is not None and seg.install_backs < self.max_install_card_backs:
                seg.install_backs += 1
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
                x_targets = [target for target in self._find_close_targets(snapshot) if target.center not in seg.tried_x]
                if remote_ad:
                    x_targets = [t for t in x_targets if in_remote_control_band(t.center[1], self._dims(snapshot)[1])]
                for target in x_targets[:2]:
                    self.logger.console(f"[{self.name}] 偵測到廣告 [X]，關閉：{target.center}")
                    self.logger.event(
                        "close_ad_x",
                        app=self.key,
                        center=target.center,
                        source=target.source,
                        score=target.score,
                    )
                    if not self._tap_checked(target.center, target.text, "close_ad_x"):
                        continue
                    seg.tried_x.add(target.center)
                    seg.last_x = target.center
                    time.sleep(1.5)
                    check = self.capture(f"ad_x_check_{index:02d}")
                    if (
                        check.foreground.package == self.package
                        and not self._looks_like_ad(check)
                        and (self._has_app_chrome(check) or not self._find_close_targets(check))
                        and find_keep_watching(check) is None
                    ):
                        closed = True
                        break
                    if check.foreground.package != self.package:
                        break  # the X opened something: look again before pressing more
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
                chosen_next: Target | None = None
                for candidate_next in next_targets:
                    if not self._valid_tap_bounds(candidate_next.bounds, size=self._dims(snapshot)):
                        self.logger.event(
                            "next_invalid_bounds",
                            app=self.key,
                            text=candidate_next.text,
                            bounds=[
                                candidate_next.bounds.x1,
                                candidate_next.bounds.y1,
                                candidate_next.bounds.x2,
                                candidate_next.bounds.y2,
                            ],
                        )
                        continue
                    chosen_next = candidate_next
                    break
                if chosen_next is not None:
                    self.logger.console(
                        f"[{self.name}] 點擊 NEXT AD -> {chosen_next.text!r} @ {chosen_next.center}"
                    )
                    self.logger.event(
                        "next_ad",
                        app=self.key,
                        text=chosen_next.text,
                        center=chosen_next.center,
                        count=next_clicks + 1,
                    )
                    if self._tap_checked(chosen_next.center, chosen_next.text, "next_ad"):
                        time.sleep(1.5)
                        check = self.capture(f"ad_next_check_{index:02d}")
                        if self._looks_like_ad(check):
                            next_clicks += 1
                            now = time.monotonic()
                            seg = AdSegmentState(start=now)
                            deadline = max(deadline, now + self.ad_timeout)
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
            if ad_seen and not own_page and elapsed >= skip_wait and seg.corner_skips < self.max_corner_skips:
                skips = [
                    button
                    for button in self._corner_buttons(snapshot)
                    if button.kind == "next"
                    and button.center not in seg.tried_skip
                    and (not remote_ad or in_remote_control_band(button.center[1], self._dims(snapshot)[1]))
                ]
                if skips:
                    button = skips[0]
                    self.logger.console(f"[{self.name}] 點擊廣告右上角 >>：{button.center}")
                    self.logger.event(
                        "corner_skip",
                        app=self.key,
                        center=button.center,
                        score=round(button.score, 3),
                        final_ad=final_ad,
                        sequence=[current, seq_total],
                    )
                    if self._tap_checked(button.center, "[>>]", "corner_skip"):
                        seg.tried_skip.add(button.center)
                        seg.corner_skips += 1
                        time.sleep(1.5)
                        check = self.capture(f"ad_skip_check_{index:02d}")
                        if check.foreground.package == self.package and not self._looks_like_ad(check):
                            closed = True
                            break
                        continue

            play_grace = _base_attr("PLAY_ENDCARD_GRACE", PLAY_ENDCARD_GRACE)
            if ad_seen and is_play_store_endcard(snapshot):
                width, height = self._dims(snapshot)
                skip_line = find_play_endcard_button(snapshot, width, height)
                if (
                    skip_line is not None
                    and seg.play_sheet_dismissals < MAX_PLAY_SHEET_DISMISSALS
                    and has_play_install_sheet(snapshot)
                ):
                    seg.play_sheet_dismissals += 1
                    seg.play_endcard_since = None
                    self.logger.event(
                        "ad_play_sheet_dismiss",
                        app=self.key,
                        count=seg.play_sheet_dismissals,
                        center=skip_line.center,
                    )
                    self.adb.tap(*skip_line.center)
                    time.sleep(2.0)
                    seg.last_progress = time.monotonic()
                    continue
                if seg.play_endcard_since is None:
                    seg.play_endcard_since = time.monotonic()
                    self.logger.event("ad_play_endcard", app=self.key)
                elif time.monotonic() - seg.play_endcard_since >= play_grace:
                    if skip_line is not None and seg.play_endcard_taps < MAX_PLAY_ENDCARD_TAPS:
                        seg.play_endcard_taps += 1
                        seg.play_endcard_since = None
                        self.logger.console(f"[{self.name}] 只剩 Skip to Google Play，點一次讓 X 出現")
                        self.logger.event(
                            "ad_play_endcard_tap",
                            app=self.key,
                            count=seg.play_endcard_taps,
                            center=skip_line.center,
                        )
                        self.adb.tap(*skip_line.center)
                        time.sleep(2.5)
                        seg.last_progress = time.monotonic()
                        continue
                    stuck_reason = "only Skip to Google Play left"
                    break
            else:
                seg.play_endcard_since = None

            sig_fn = _base_attr("screen_signature", screen_signature)
            signature = sig_fn(snapshot.image)
            moving = elapsed < MOTION_PROGRESS_MAX and image_moved(seg.last_signature, signature)
            if signature is not None:
                seg.last_signature = signature
            if (
                ad_seen
                and is_blank(signature)
                and len(snapshot.ocr.lines) <= BLANK_MAX_LINES
                and not self._has_ad_countdown(snapshot)
            ):
                if seg.blank_since is None:
                    seg.blank_since = time.monotonic()
                elif time.monotonic() - seg.blank_since >= BLANK_AD_SECONDS:
                    stuck_reason = f"black screen for {BLANK_AD_SECONDS:g} s"
                    break
            else:
                seg.blank_since = None
            screen_text = normalize_loose(snapshot.text)
            if screen_text != seg.last_screen or self._has_ad_countdown(snapshot) or moving:
                seg.last_progress = time.monotonic()
                seg.last_screen = screen_text
            no_prog = _base_attr("NO_PROGRESS_SECONDS", NO_PROGRESS_SECONDS)
            stuck_fn = _base_attr("is_stuck", is_stuck)
            if stuck_fn(ad_seen, elapsed, self.ad_min_watch, time.monotonic() - seg.last_progress):
                stuck_reason = f"no countdown, no control, no change for {no_prog:g} s"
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
            # Remember it: if Back does not close it, the leftover-ad check must
            # not wait the whole timeout on the same ad again (BITWALK Fyber 12-18).
            self._given_up_ad = (last_activity, time.monotonic())
            self.adb.keyevent("BACK")
            time.sleep(1.5)
            self.recover_to_app()
            return "ad_timeout"
        return "no_ad"
