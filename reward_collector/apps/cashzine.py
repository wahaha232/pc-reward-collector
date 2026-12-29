"""CASHZINE (com.sky.sea.cashzine): the phone guard's step engine on the PC.

Steps (phone 1.2.82 order): check-in -> hourly +60 -> lucky draw -> home
coins -> +60 again -> reading -> shorts -> +600 x2, then one look-back pass
over every step for rewards missed the first time. Screen rules are in
``cashzine_rules``; the daily progress is kept in ``cashzine_state``.

12-04 phone log improvements: the "Watch videos + N coins" extra ad after a
reward is capped at 90 s, and a Google Play mini card laid over an ad has its
✕ tapped on every ad frame.
"""
from __future__ import annotations

import random
import time

from .. import cashzine_rules as rules
from ..adb import AdbError
from ..cashzine_state import CzState
from ..control import RunStopped
from ..screen import Snapshot, Target
from ..vision import find_template
from .base import BaseApp, CollectResult

MINI_CARD_TEMPLATES = ("close_circle.png", "thin_close.png", "outline_close.png", "ring_close.png", "edge_close.png")
AD_PLAYED = ("ad_closed", "ad_ended", "ad_stuck", "ad_timeout", "ad_unconfirmed")
AD_OUTCOME_KINDS = ("ad_closed", "ad_ended", "ad_timeout", "ad_stuck", "ad_no_fill", "no_ad", "ad_not_loaded")


class CashzineApp(BaseApp):
    key = "cashzine"
    name = "CASHZINE"
    package = rules.PACKAGE
    collection_tabs = ()
    reward_terms = ("Check-in",)
    avoid_terms = rules.AVOID_TERMS
    chrome_terms = rules.CHROME_TERMS
    dialog_terms = BaseApp.dialog_terms + ("Awarded",)
    ad_min_watch = 5.0
    ad_timeout = 150.0
    max_rewards = 200
    max_repeat_per_target = 1
    launch_wait = 10.0
    AD_TOTAL_CAP = 180.0
    EXTRA_AD_CAP = 90.0
    NO_VIDEO_LIMIT = 2
    HOME_FRESH_LIMIT = 2
    HOME_STUCK_ADS = 2
    MINI_CARD_MAX_TAPS = 3
    MORE_VIDEO_MAX_DEPTH = 3
    PROMO_CLOSE_ATTEMPTS = 3
    OFFER_TIER_CLAIMS = 6

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self._init_cz()

    def _init_cz(self, state: CzState | None = None) -> None:
        self._state = state if state is not None else CzState()
        self._ad_cap = self.AD_TOTAL_CAP
        self._no_video = 0
        self._mini_taps = 0
        self._mini_missed_logged = False
        self._fresh_restarts = 0
        self._result: CollectResult | None = None
        self._reward_limit: int | None = None
        self._entered: set[str] = set()  # long steps that reached reader / player
        self._recheck_cap: float | None = None  # look-back time cap for reading / shorts
        self._ad_saw_sdk = False
        self._ad_left_more_video = False

    # ---------------------------------------------------------------- flow

    def _collect_tabs(self, result: CollectResult, dry_run: bool, max_rewards: int | None) -> None:
        self._result = result
        limit = self.max_rewards if max_rewards is None else max_rewards
        self._reward_limit = limit
        try:
            if not self.launch():
                result.errors.append("app did not reach the foreground")
                return
            result.launched = True
            self.ensure_ready()
            self.dismiss_popups()
            if dry_run:
                snapshot = self.capture("cz_dry_run")
                where = (
                    "offer" if rules.on_offer_page(snapshot)
                    else "invite" if rules.on_invite_page(snapshot)
                    else "home" if rules.has_bottom_bar(snapshot)
                    else "other"
                )
                self.logger.console(f"[{self.name}] [DRY-RUN] 目前畫面：{where}")
                self.logger.event("cz_dry_run", app=self.key, page=where)
                return
            self._entered.clear()
            for name in rules.STEPS:
                self.control.checkpoint()
                if self.ad_trapped:
                    break
                if limit and result.rewards >= limit:
                    self.logger.event("cz_limit", app=self.key, rewards=result.rewards)
                    break
                self.logger.event("cz_step", app=self.key, step=name, rewards=result.rewards)
                self._run_step(name, name, result)
                self._cz_home(f"cz_after_{name}")
            self._recheck(result, limit)
        finally:
            self._reward_limit = None

    def _run_step(self, name: str, label: str, result: CollectResult) -> None:
        step = getattr(self, "_step_watch60" if name == "watch60_again" else f"_step_{name}")
        try:
            step()
        except (RunStopped, KeyboardInterrupt):
            raise
        except Exception as exc:  # noqa: BLE001 - one step must not end the run
            result.errors.append(f"{label}: {exc}")
            self.logger.event("cz_step_error", app=self.key, step=label, error=str(exc))

    def _recheck(self, result: CollectResult, limit: int) -> None:
        """One look back over the whole run (phone 1.2.66 / 1.2.80): a step can
        miss its reward (no video for a while, a coin that came later, +60 still
        cooling). Done steps guard themselves and pass quickly; reading / Shorts
        get 5 minutes each unless they never started, and the pass stops taking
        capped steps after 15 minutes."""
        if self.ad_trapped or (limit and result.rewards >= limit):
            return
        started = time.monotonic()
        paused_base = self.control.paused_seconds
        before = result.rewards
        self.logger.console(f"[{self.name}] CASHZINE：回頭檢查有沒有漏收的獎勵")
        self.logger.event("cz_recheck_start", app=self.key, rewards=result.rewards)
        try:
            for name in rules.STEPS:
                if name.endswith("_again"):
                    continue
                self.control.checkpoint()
                if self.ad_trapped or (limit and result.rewards >= limit):
                    break
                entered = name in self._entered
                active = time.monotonic() - started - (self.control.paused_seconds - paused_base)
                if active >= rules.RECHECK_MAX_SECONDS and rules.recheck_time_cap_skips(name, entered):
                    self.logger.event("cz_recheck_time_cap", app=self.key, step=name)
                    continue
                self._recheck_cap = rules.recheck_cap(name, entered)
                if self._recheck_cap is None:
                    self.logger.event("cz_recheck_full_time", app=self.key, step=name)
                step_before = result.rewards
                self._run_step(name, f"recheck_{name}", result)
                self.logger.event("cz_recheck_step", app=self.key, step=name, gained=result.rewards - step_before)
                if self.ad_trapped:
                    break
                self._cz_home(f"cz_after_recheck_{name}")
        finally:
            self._recheck_cap = None
        self.logger.event(
            "cz_recheck_end", app=self.key, gained=result.rewards - before,
            seconds=round(time.monotonic() - started),
        )

    def ensure_ready(self) -> None:
        # The Tapjoy promo can be up right at launch (phone 1.2.76).
        first = self.capture("cz_ready_promo")
        if rules.tapjoy_promo(first):
            self.logger.event("startup_tapjoy_promo", app=self.key)
            self._cz_close_tapjoy_promo(first, "cz_ready")
        super().ensure_ready()

    def _not_ready(self, step: str) -> None:
        self.logger.event("cz_step_not_ready", app=self.key, step=step)

    # ------------------------------------------------- S31: check-in, +60, lucky

    LUCKY_MAX_DRAWS = 12
    LUCKY_RESULT_WAIT = 15.0
    LUCKY_REOPENS = 2

    def _step_checkin(self) -> None:
        page = self._cz_open_offer("cz_checkin")
        if page is None:
            return

        def finder(snapshot):
            state, button = rules.check_in(snapshot)
            return (state, button) if state != "not_found" else None

        found = self._cz_scroll_find("cz_checkin_find", 2, finder)
        if found is None:
            return
        page, (state, button) = found
        if state == "done":
            self.logger.event("cz_checkin_done_today", app=self.key)
            return
        self.logger.console(f"[{self.name}] CASHZINE：每日簽到（看廣告）")
        if self._cz_tap(button, "cz_checkin_tap"):
            self._cz_ad_reward("cz_checkin", page)

    def _step_watch60(self) -> None:
        if self._videos_out():
            self.logger.event("cz_skip_no_video", app=self.key, step="watch60")
            return
        due = self._state.watch_due_at
        if due > time.time():
            self.logger.event("cz_watch_cooldown", app=self.key, due_in_seconds=round(due - time.time()))
            return
        page = self._cz_open_invite("cz_watch", keep_watch_dialog=True)
        if page is None:
            return
        if rules.is_watch_videos_dialog(page):
            # The +60 sheet was already open over Invite: use it (phone 1.2.69).
            button = rules.watch_videos_button(page)
            if button is not None:
                self.logger.console(f"[{self.name}] CASHZINE：每小時 +60（看廣告）")
                if self._cz_tap(button, "cz_watch_tap") and self._cz_ad_reward("cz_watch60", page):
                    self._state.watch_due_at = time.time() + rules.WATCH_COOLDOWN
            self._cz_dismiss_watch_dialog(self.capture("cz_watch_post"), "cz_watch_post")
            return
        state, pill, seconds = rules.watch_state(page)
        if state == "cooldown":
            self._state.watch_due_at = time.time() + seconds
            self.logger.event("cz_watch_cooldown", app=self.key, due_in_seconds=round(seconds))
            return
        if state == "unknown" or pill is None:
            self.logger.event("cz_watch_pill_missing", app=self.key)
            return
        if not self._cz_tap(pill, "cz_watch_pill"):
            return
        time.sleep(1.8)
        sheet = self.capture("cz_watch_sheet")
        if self._cz_close_no_video(sheet, "cz_watch"):
            return
        button = rules.watch_videos_button(sheet)
        if button is None:
            self.logger.event("cz_watch_button_missing", app=self.key)
            self.adb.keyevent("BACK")
            return
        if not self._cz_tap(button, "cz_watch_tap"):
            return
        if self._cz_ad_reward("cz_watch60", sheet):
            self._state.watch_due_at = time.time() + rules.WATCH_COOLDOWN
        self._cz_dismiss_watch_dialog(self.capture("cz_watch_post"), "cz_watch_post")

    def _current_hour(self) -> int:
        return time.localtime().tm_hour

    def _cz_open_wheel(self, label: str) -> Snapshot | None:
        found = self._cz_scroll_find(f"{label}_find", 8, rules.lucky_entry)
        if found is None:
            return None
        _, entry = found
        if not self._cz_tap(entry, "cz_lucky_entry"):
            return None
        for attempt in range(6):
            time.sleep(1.5)
            snapshot = self.capture(f"{label}_wheel{attempt}")
            if rules.on_wheel(snapshot):
                return snapshot
        return None

    def _limit_reached(self) -> bool:
        result = self._result
        if result is None:
            return False
        target = getattr(self, "_reward_target", None)
        if target and result.rewards >= target:
            return True
        limit = getattr(self, "_reward_limit", None)
        return bool(limit and result.rewards >= limit)

    def _step_lucky(self) -> None:
        # No hour gate: the sessions changed (user 12-18: three a day now, the
        # old four-session table skipped 19:27). The wheel page itself says
        # whether it can spin (chances 0 / no GO), so always look.
        hour = self._current_hour()
        self.logger.event(
            "cz_lucky_try", app=self.key, hour=hour, old_table_open=rules.lucky_session_open(hour)
        )
        if self._cz_open_offer("cz_lucky") is None:
            return
        wheel = self._cz_open_wheel("cz_lucky")
        if wheel is None:
            return
        draws = 0
        misses = 0
        reopens = 0
        remaining: int | None = None
        doubling: int | None = None  # "Remaining Chances for Doubling" (None: not read)
        started_by_try_again = False
        while draws < self.LUCKY_MAX_DRAWS and not self._limit_reached():
            if not started_by_try_again:
                if rules.wheel_between_sessions(wheel):
                    self.logger.event("cz_lucky_between_sessions", app=self.key)
                    break
                chances = rules.remaining_chances(wheel)
                if chances is not None:
                    remaining = chances
                doubling_now = rules.doubling_chances(wheel)
                if doubling_now is not None:
                    doubling = doubling_now
                self.logger.event("cz_lucky_chances", app=self.key, chances=chances, draws=draws, doubling=doubling)
                if remaining == 0:
                    break
                go = rules.go_button(wheel)
                retries = 0
                while go is None and retries < 2:
                    retries += 1
                    time.sleep(1.5)
                    wheel = self.capture(f"cz_lucky_go{draws}_{retries}")
                    go = rules.go_button(wheel)
                if go is None:
                    go = rules.go_button_fallback(wheel)
                    if go is not None:
                        self.logger.event("cz_lucky_go_fallback", app=self.key)
                if go is None:
                    self.logger.event("cz_lucky_no_go", app=self.key)
                    break
                self._cz_pause(1.5, 4.0)
                if not self._cz_tap(go, "cz_lucky_go"):
                    break
            started_by_try_again = False
            draws += 1
            if remaining is not None:
                remaining = max(0, remaining - 1)
            outcome = None
            waited = 0.0
            while waited < self.LUCKY_RESULT_WAIT:
                time.sleep(1.5)
                waited += 1.5
                screen = self.capture(f"cz_lucky_result{draws}")
                if not rules.on_wheel(screen) and self._cz_real_ad(screen):
                    self.handle_ad(assume_ad=True)
                    continue
                outcome = rules.draw_result(screen)
                if outcome is not None:
                    break
            if outcome is None:
                misses += 1
                self.logger.event("cz_lucky_no_result", app=self.key, draws=draws)
                if misses >= 2:
                    break
                wheel = self.capture(f"cz_lucky_again{draws}")
                continue
            misses = 0
            reopens = 0
            _, won, text, close = outcome
            self.logger.event("cz_lucky_result", app=self.key, won=won, text=text, close=close.text if close else None)
            if won and self._result is not None:
                self._reward_done(self._result, "cz_lucky")
            if won and close is None:
                # No doubling left on the wheel: the double ad pays nothing (phone 1.2.71).
                self._cz_after_award(f"cz_lucky_award_{draws}", allow_extra=doubling != 0)
                if doubling is not None and doubling > 0:
                    doubling -= 1
            elif close is not None and rules.loose(close.text) == "tryagain":
                if remaining != 0 and draws < self.LUCKY_MAX_DRAWS and not self._limit_reached():
                    self._cz_pause(1.5, 3.5)
                    if self._cz_tap(close, "cz_lucky_try_again"):
                        started_by_try_again = True
                        continue
                # Back on a lost draw leaves the whole wheel page: only at the end.
                self.adb.keyevent("BACK")
                break
            elif close is not None:
                self._cz_tap(close, "cz_lucky_close")
            else:
                self.adb.keyevent("BACK")
            time.sleep(1.5)
            wheel = self.capture(f"cz_lucky_after{draws}")
            if rules.double_chance_close(wheel) is not None:
                # The X did not take: leave the wheel and come back to it.
                self.adb.keyevent("BACK")
                time.sleep(1.5)
                wheel = self.capture(f"cz_lucky_after{draws}_back")
            if not rules.on_wheel(wheel):
                self.logger.event("cz_lucky_left", app=self.key, draws=draws)
                if reopens < self.LUCKY_REOPENS and remaining != 0:
                    reopens += 1
                    if self._cz_open_offer("cz_lucky_reopen") is None:
                        break
                    wheel = self._cz_open_wheel("cz_lucky_reopen")
                    if wheel is None:
                        break
                else:
                    break

    # ------------------------------------------------------ S32: home coins

    COINS_MAX = 12

    def _read_bgr(self, image):
        try:
            import cv2
            import numpy as np
        except ImportError:
            return None
        try:
            raw = np.fromfile(str(image), dtype=np.uint8)
            if raw.size == 0:
                return None
            return cv2.imdecode(raw, cv2.IMREAD_COLOR)
        except (OSError, ValueError):
            return None

    def _step_coins(self) -> None:
        if not self._cz_home("cz_coins"):
            return
        found = 0
        misses = 0
        tried: list[tuple[int, int]] = []
        while found < self.COINS_MAX and not self._limit_reached():
            snapshot = self._cz_screen("cz_coins_scan")
            if snapshot is None or rules.awarded(snapshot):
                misses += 1
                if misses >= 3 or not self._cz_home("cz_coins_retry"):
                    break
                continue
            coins = rules.find_coins(self._read_bgr(snapshot.image))
            coin = next(
                (
                    c for c in coins
                    if not any(abs(c.center[0] - x) < 80 and abs(c.center[1] - y) < 80 for x, y in tried)
                ),
                None,
            )
            if coin is None:
                break
            tried.append(coin.center)
            self._cz_pause(1.0, 2.5)
            self._cz_tap(Target(text="[coin]", bounds=coin, score=100, source="coin"), "cz_coin_tap")
            time.sleep(2.0)
            award = self.capture(f"cz_coin_award_{len(tried)}")
            if not rules.awarded(award):
                self.logger.event("cz_coin_no_award", app=self.key, center=coin.center)
                misses += 1
                if misses >= 3:
                    break
                self._cz_home(f"cz_coin_miss_{len(tried)}")
                continue
            found += 1
            misses = 0
            self.logger.event("cz_reward", app=self.key, kind="cz_coin", amount=rules.awarded_amount(award))
            if self._result is not None:
                self._reward_done(self._result, "cz_coin")
            double = rules.double_button(award)
            if double is not None and not self._videos_out():
                if self._cz_tap(double, "cz_coin_double"):
                    self._cz_ad_reward(f"cz_coin_double_{found}", award, depth=1, extra=True)
            else:
                self._cz_close_awarded(f"cz_coin_{found}")
            self._cz_home(f"cz_coin_after_{found}")

    # ------------------------------------------- S33: reading via ui dump

    READING_MAX = 45 * 60
    READING_STALL = 15 * 60
    READING_RESUME_AFTER = 8 * 60
    LONG_STEP_RESUMES = 3  # in a row without progress; reading and shorts
    READING_REOPENS = 2
    NODE_FAIL_LIMIT = 3
    NODE_SAVE_EVERY = 20

    def _cz_read_nodes(self, label: str):
        self.control.checkpoint()
        try:
            xml = self.adb.ui_dump_xml()
        except AdbError as exc:
            self.logger.event("ui_dump_error", app=self.key, error=str(exc))
            return None
        if not xml:
            return None
        try:
            from ..ui import UiTree

            tree = UiTree.parse(xml)
        except Exception as exc:  # noqa: BLE001 - malformed dump
            self.logger.event("ui_dump_parse_error", app=self.key, error=str(exc))
            return None
        size = getattr(self, "_node_size", None)
        if size is None:
            size = self._node_size = self.adb.screen_size()
        nodes = rules.lines_from_tree(tree, *size)
        try:
            nodes.foreground = self.adb.foreground()
        except AdbError:
            from ..adb import Foreground

            nodes.foreground = Foreground("", "")
        self._node_reads = getattr(self, "_node_reads", 0) + 1
        if self._node_reads == 1 or self._node_reads % self.NODE_SAVE_EVERY == 0:
            try:
                (self.out_dir / f"{label}.ui.xml").write_text(xml, encoding="utf-8")
            except (OSError, AttributeError):
                pass
        self.logger.event("cz_nodes", app=self.key, label=label, lines=len(nodes.ocr.lines))
        return nodes

    def _cz_on_reader(self, screen) -> bool:
        activity = getattr(screen.foreground, "activity", "") if screen.foreground is not None else ""
        return (
            rules.is_reading_activity(activity)
            or rules.reader_counter(screen) is not None
            or rules.reader_claim(screen) is not None
        )

    def _cz_enter_reader(self, label: str):
        nodes = self._cz_read_nodes(f"{label}_enter")
        if nodes is not None and self._cz_on_reader(nodes):
            return nodes
        start = rules.start_reading_button(nodes) if nodes is not None else None
        if start is None:
            shot = self.capture(f"{label}_enter_shot")
            start = rules.start_reading_button(shot)
            if start is None:
                # Landed on the home page (not FLAG_SECURE): pick a book cover.
                for cover in rules.book_cover_candidates(shot):
                    if self._cz_tap(cover, "cz_read_book"):
                        time.sleep(3.0)
                        nodes = self._cz_read_nodes(f"{label}_book")
                        if nodes is not None and self._cz_on_reader(nodes):
                            return nodes
                        shot = self.capture(f"{label}_book_shot")
                        start = rules.start_reading_button(shot)
                        break
                else:
                    self.logger.event("cz_read_no_book", app=self.key)
                    return None
        if start is None:
            self.logger.event("cz_reading_not_open", app=self.key)
            return None
        self._cz_tap(start, "cz_start_reading")
        time.sleep(3.0)
        nodes = self._cz_read_nodes(f"{label}_reader")
        if nodes is not None and self._cz_on_reader(nodes):
            return nodes
        self.logger.event("cz_reading_not_open", app=self.key)
        return None

    def _step_reading(self) -> None:
        state = self._state
        if state.reading_today() >= rules.READING_DAILY_CAP:
            self.logger.event("cz_reading_cap_reached", app=self.key, coins=state.reading_today())
            return
        if state.done_today("reading"):
            self.logger.event("cz_reading_all_claimed_skip", app=self.key)
            return
        if not self._cz_go_reading("cz_read"):
            return
        self._cz_read_on()

    def _cz_go_reading(self, label: str) -> bool:
        """Offer > "Read now" > the reader; False when it is not open (or all done)."""
        if self._cz_open_offer(label) is None:
            return False

        def finder(snapshot):
            # The extra card keeps its "Read now" after the day's reading is done
            # (phone 2026-12-23 16:45: read on for 7 minutes, 0 coins).
            if rules.offer_tasks_complete(snapshot, "reading"):
                return "complete"
            return rules.read_now_button(snapshot)

        found = self._cz_scroll_find(f"{label}_find", 6, finder)
        if found is None:
            return False
        if found[1] == "complete":
            self.logger.event("cz_reading_tasks_complete", app=self.key)
            self.logger.console(f"[{self.name}] CASHZINE：今天的閱讀獎勵已達上限，跳過")
            self._state.mark_done("reading")
            return False
        if not self._cz_tap(found[1], "cz_read_now"):
            return False
        time.sleep(3.0)
        return self._cz_enter_reader(label) is not None

    def _cz_read_on(self) -> None:
        state = self._state
        self._entered.add("reading")
        cap = self._recheck_cap if self._recheck_cap is not None else self.READING_MAX
        start = time.monotonic()
        paused_mark = self.control.paused_seconds
        paused_total = 0.0
        # Time in ads (a tier's extra video, a stray ad) is not reading time
        # (phone 1.2.80: an InMobi ad ate 2 of the look-back's 5 minutes).
        ad_seconds = 0.0
        last_progress = start
        last_coins: int | None = None
        swipes = node_fails = lost = reopens = overlays = resumes = 0
        stall_resumed = False
        up = True

        def resume(reason: str) -> bool:
            """Back into the book through Offer: the day's reading is not finished."""
            nonlocal resumes, lost, reopens, overlays
            if resumes >= self.LONG_STEP_RESUMES or self.ad_trapped:
                return False
            resumes += 1
            self.logger.console(f"[{self.name}] CASHZINE：回到小說繼續閱讀")
            self.logger.event("cz_reading_resume", app=self.key, count=resumes, reason=reason)
            lost = reopens = overlays = 0
            return self._cz_go_reading(f"cz_read_resume{resumes}")

        while True:
            self.control.checkpoint()
            paused_now = self.control.paused_seconds
            if paused_now > paused_mark:
                last_progress += paused_now - paused_mark
                paused_total += paused_now - paused_mark
                paused_mark = paused_now
            now = time.monotonic()
            if self._limit_reached():
                break
            if now - start - paused_total - ad_seconds >= cap:
                self.logger.event("cz_reading_time_cap", app=self.key, ad_seconds=round(ad_seconds))
                break
            if now - last_progress >= self.READING_RESUME_AFTER and not stall_resumed:
                # Tiers come at most 6.5 minutes apart: something may cover the book.
                stall_resumed = True
                if not resume("no_progress"):
                    break
            if now - last_progress >= self.READING_STALL:
                self.logger.event("cz_reading_stalled", app=self.key, swipes=swipes)
                break
            w, h = getattr(self, "_node_size", None) or (self.width, self.height)
            x = int(w * random.uniform(0.35, 0.65))
            low = int(h * random.uniform(0.58, 0.66))
            high = int(h * random.uniform(0.34, 0.42))
            duration = int(random.uniform(280, 520))
            if up:
                self.adb.swipe(x, low, x, high, duration)
            else:
                self.adb.swipe(x, high, x, low, duration)
            up = not up
            swipes += 1
            self._cz_pause(3.0, 5.0)
            screen = self._cz_read_nodes(f"cz_read_{swipes}")
            if screen is None:
                node_fails += 1
                if node_fails >= self.NODE_FAIL_LIMIT:
                    self.logger.console(f"[{self.name}] 閱讀頁讀不到畫面內容，這一步交給手機守衛")
                    self.logger.event("cz_reading_unavailable", app=self.key, reason="ui_dump_failed")
                    break
                continue
            node_fails = 0
            # A dialog left over the book: the activity still reads as the reader and
            # the swipes went nowhere for 15 minutes (phone 2026-12-26).
            if rules.more_video_dialog(screen) or rules.awarded(screen) or rules.earn_panel(screen):
                overlays += 1
                self.logger.event("cz_reading_overlay", app=self.key, count=overlays)
                t0 = time.monotonic()
                if overlays <= 3:
                    if rules.more_video_dialog(screen):
                        self._cz_more_video(f"cz_read_more_{swipes}", screen, depth=1)
                    elif rules.awarded(screen):
                        self._cz_after_award(f"cz_read_stray_{swipes}")
                    else:
                        self._cz_claim_panel_tiers("cz_read_tier", track="reading")
                elif not resume("dialog_stays"):
                    break
                ad_seconds += time.monotonic() - t0
                last_progress += time.monotonic() - t0
                if state.done_today("reading"):
                    break
                continue
            if not self._cz_on_reader(screen):
                lost += 1
                self.logger.event("cz_reading_lost", app=self.key, count=lost)
                if self._cz_real_ad(screen):
                    t0 = time.monotonic()
                    self.handle_ad(assume_ad=True)
                    ad_seconds += time.monotonic() - t0
                    lost = 0
                elif reopens < self.READING_REOPENS:
                    reopens += 1
                    if self._cz_enter_reader(f"cz_read_reopen{reopens}") is not None:
                        lost = 0
                if lost >= 3 and not resume("lost"):
                    break
                continue
            lost = overlays = 0
            coins = rules.reader_coins(screen)
            plus = rules.reader_plus(screen)
            if (coins is not None and coins != last_coins) or plus is not None:
                self.logger.event("cz_read_corner", app=self.key, coins=coins, plus=plus, swipes=swipes)
                last_progress = time.monotonic()
                stall_resumed = False
                resumes = 0
                last_coins = coins if coins is not None else last_coins
            claim = rules.reader_claim(screen)
            if coins is not None and coins >= rules.READING_DAILY_CAP:
                self.logger.event("cz_reading_cap_reached", app=self.key, coins=coins)
                if claim is not None and self._cz_tap(claim, "cz_reader_claim"):
                    time.sleep(2.0)
                    self._cz_claim_panel_tiers("cz_read_tier", track="reading")
                break
            if claim is not None:
                if self._cz_tap(claim, "cz_reader_claim"):
                    time.sleep(2.0)
                    t0 = time.monotonic()
                    self._cz_claim_panel_tiers("cz_read_tier", track="reading")
                    ad_seconds += time.monotonic() - t0
                last_progress = time.monotonic()
                stall_resumed = False
                if state.done_today("reading") or state.reading_today() >= rules.READING_DAILY_CAP:
                    break
        self.logger.event(
            "cz_reading_done", app=self.key, swipes=swipes, minutes=round((time.monotonic() - start) / 60, 1)
        )

    def _cz_panel_screen(self, label: str):
        shot = self.capture(label)
        if shot.ocr.lines:
            return shot
        nodes = self._cz_read_nodes(f"{label}_nodes")
        return nodes if nodes is not None else shot

    def _cz_count_award(self, award, track: str, kind: str) -> None:
        if self._result is not None:
            self._reward_done(self._result, kind)
        amount = rules.awarded_amount(award)
        self.logger.event("cz_reward", app=self.key, kind=kind, amount=amount)
        if amount:
            if track == "reading":
                self._state.add_reading(amount)
            else:
                self._state.add_shorts(amount)

    def _cz_claim_panel_tiers(self, kind: str, track: str) -> None:
        screen = None
        for index in range(6):
            screen = self._cz_panel_screen(f"{kind}_{index}")
            if rules.more_video_dialog(screen):
                self._cz_more_video(f"{kind}_more_{index}", screen, depth=1)
                continue
            if rules.awarded(screen):
                self._cz_count_award(screen, track, kind)
                self._cz_after_award(f"{kind}_award_{index}")
                continue
            tier = rules.tier_claim(screen)
            if not rules.earn_panel(screen) and tier is None:
                if index == 0:
                    self.logger.event("cz_panel_missing", app=self.key, kind=kind)
                return
            if tier is None:
                self.logger.event("cz_panel_no_tier", app=self.key, kind=kind)
                if rules.panel_all_claimed(screen):
                    self._state.mark_done(track)
                    self.logger.event("cz_done_today", app=self.key, kind=track)
                break
            self._cz_pause(0.8, 1.8)
            self._cz_tap(tier, "cz_tier_claim")
            time.sleep(2.0)
            award = self._cz_panel_screen(f"{kind}_{index}_award")
            if not rules.awarded(award):
                self.logger.event("cz_tier_no_award", app=self.key, kind=kind)
                screen = award
                break
            self._cz_count_award(award, track, kind)
            self._cz_after_award(f"cz_tier_award_{index}")
            screen = None
        if screen is not None and rules.earn_panel(screen):
            self.adb.keyevent("BACK")
            time.sleep(1.5)

    # ------------------------------------------- S34: shorts and +600 cards

    SHORTS_MAX = 30 * 60
    SHORTS_PANEL_OPENS = 5
    SHORTS_REPLAYS = 3
    SHORTS_WATCH = (12.0, 25.0)

    def _screen_text(self, screen) -> str:
        return " ".join(line.text for line in screen.ocr.lines)[:1500]

    def _cz_shorts_play(self, label: str) -> bool:
        listing = self.capture(f"{label}_list")
        candidates = rules.shorts_play_candidates(listing)
        if not candidates:
            self.logger.event("cz_shorts_list_screen", app=self.key, text=self._screen_text(listing))
            return False
        for candidate in candidates:
            if self._cz_tap(candidate, "cz_shorts_play"):
                break
        else:
            self.logger.event("cz_shorts_not_playing", app=self.key)
            return False
        time.sleep(4.0)
        player = self.capture(f"{label}_player")
        if rules.on_shorts_list(player):
            self.logger.event("cz_shorts_not_playing", app=self.key)
            return False
        if not getattr(self, "_player_logged", False):
            self._player_logged = True
            self.logger.event("cz_shorts_player_screen", app=self.key, text=self._screen_text(player))
        return True

    def _step_shorts(self) -> None:
        state = self._state
        if state.shorts_today() >= rules.SHORTS_DAILY_CAP:
            self.logger.event("cz_shorts_cap_reached", app=self.key, coins=state.shorts_today())
            return
        if state.done_today("shorts"):
            self.logger.event("cz_shorts_all_claimed_skip", app=self.key)
            return
        # Ready tiers sit on the Offer page: claim them first (phone 1.2.82).
        self._cz_claim_offer_tiers("shorts", "cz_shorts")
        if self._cz_go_shorts("cz_shorts"):
            self._cz_watch_on()

    def _cz_go_shorts(self, label: str) -> bool:
        """Offer > "Watch Now" > the player; False when it is not open (or all done)."""
        if self._cz_open_offer(label) is None:
            return False

        def finder(snapshot):
            if rules.offer_tasks_complete(snapshot, "shorts"):
                return "complete"
            return rules.shorts_entry(snapshot) or rules.shorts_extra_watch_now(snapshot)

        found = self._cz_scroll_find(f"{label}_find", 6, finder, quiet=True)
        if found is not None and found[1] == "complete":
            self.logger.event("cz_shorts_tasks_complete", app=self.key)
            self._state.mark_done("shorts")
            return False
        if found is None:
            self.logger.event("cz_not_found", app=self.key, label=f"{label}_find")
            return False
        if not self._cz_tap(found[1], "cz_shorts_entry"):
            return False
        time.sleep(3.0)
        return self._cz_shorts_play(f"{label}_open")

    def _cz_watch_on(self) -> None:
        state = self._state
        self._entered.add("shorts")
        shorts_cap = self._recheck_cap if self._recheck_cap is not None else self.SHORTS_MAX
        start = time.monotonic()
        paused_mark = self.control.paused_seconds
        paused_total = 0.0
        videos = panel_opens = lost = resumes = 0
        ad_seconds = 0.0  # tiers' extra videos are not watching time (as in reading)

        def timed(action, *args, **kwargs) -> None:
            nonlocal ad_seconds
            t0 = time.monotonic()
            try:
                action(*args, **kwargs)
            finally:
                ad_seconds += time.monotonic() - t0

        def resume(reason: str) -> bool:
            """Back to the player through Offer: the day's shorts are not finished."""
            nonlocal resumes, lost, panel_opens
            if resumes >= self.LONG_STEP_RESUMES or self.ad_trapped:
                return False
            resumes += 1
            self.logger.console(f"[{self.name}] CASHZINE：回到短劇繼續觀看")
            self.logger.event("cz_shorts_resume", app=self.key, count=resumes, reason=reason)
            lost = panel_opens = 0
            return self._cz_go_shorts(f"cz_shorts_resume{resumes}")

        while True:
            self.control.checkpoint()
            paused_now = self.control.paused_seconds
            if paused_now > paused_mark:
                paused_total += paused_now - paused_mark
                paused_mark = paused_now
            if self._limit_reached() or state.shorts_today() >= rules.SHORTS_DAILY_CAP or state.done_today("shorts"):
                break
            if time.monotonic() - start - paused_total - ad_seconds >= shorts_cap:
                self.logger.event("cz_shorts_time_cap", app=self.key)
                break
            self._cz_pause(*self.SHORTS_WATCH)
            screen = self.capture(f"cz_shorts_{videos}")
            if rules.more_video_dialog(screen):
                timed(self._cz_more_video, f"cz_shorts_more_{videos}", screen, depth=1)
                continue
            if rules.awarded(screen):
                resumes = 0
                self._cz_count_award(screen, "shorts", "cz_shorts")
                timed(self._cz_after_award, f"cz_shorts_award_{videos}")
                continue
            if self._cz_close_no_video(screen, "cz_shorts"):
                continue
            claim = rules.shorts_claim(screen)
            if claim is not None:
                self._cz_tap(claim, "cz_shorts_claim")
                time.sleep(2.0)
                after = self.capture(f"cz_shorts_claim_{videos}")
                if rules.awarded(after):
                    resumes = 0
                    self._cz_count_award(after, "shorts", "cz_shorts")
                    timed(self._cz_after_award, f"cz_shorts_claim_award_{videos}")
                elif rules.earn_panel(after) or rules.tier_claim(after) is not None:
                    timed(self._cz_claim_panel_tiers, "cz_shorts_tier", track="shorts")
                else:
                    self.logger.event("cz_shorts_claim_no_award", app=self.key)
                    self.adb.keyevent("BACK")
                continue
            if rules.earn_panel(screen) and not rules.on_offer_page(screen):
                panel_opens += 1
                self.logger.event("cz_shorts_panel_open", app=self.key, count=panel_opens)
                if panel_opens > self.SHORTS_PANEL_OPENS:
                    if not resume("panel_stays"):
                        break
                    continue
                timed(self._cz_claim_panel_tiers, "cz_shorts_tier", track="shorts")
                continue
            if self._cz_real_ad(screen):
                timed(self.handle_ad, assume_ad=True)
                continue
            # The player has no bottom bar: Offer, Home or the drama list, where a
            # claim or an ad left us. Go back and watch the rest.
            on_list = rules.on_shorts_list(screen)
            if on_list or rules.on_offer_page(screen) or rules.has_bottom_bar(screen):
                lost += 1
                self.logger.event("cz_shorts_lost", app=self.key, count=lost, offer=not on_list)
                if on_list and lost <= self.SHORTS_REPLAYS and self._cz_shorts_play(f"cz_shorts_replay{lost}"):
                    continue
                if not resume("left_player"):
                    break
                continue
            w, h = self._dims(screen)
            x = int(w * random.uniform(0.40, 0.60))
            self.adb.swipe(
                x, int(h * random.uniform(0.70, 0.78)), x, int(h * random.uniform(0.22, 0.30)),
                int(random.uniform(250, 450)),
            )
            videos += 1
            if videos % 10 == 0:
                self.logger.event("cz_shorts_screen", app=self.key, videos=videos, text=self._screen_text(screen))
        self.logger.event(
            "cz_shorts_done", app=self.key, videos=videos, minutes=round((time.monotonic() - start) / 60, 1)
        )

    def _step_extra(self) -> None:
        # Tiers first (no ad needed): their coins fill the extra cards' pools.
        for kind in rules.EXTRA_CARD_KINDS:
            self._cz_claim_offer_tiers(kind, f"cz_extra_{kind}")
        if self._videos_out():
            self.logger.event("cz_skip_no_video", app=self.key, step="extra")
            return
        if self._cz_open_offer("cz_extra") is None:
            return
        seen: set[str] = set()
        cards_seen = 0
        for page in range(7):
            screen = self.capture(f"cz_extra_p{page}")
            reopened = False
            for card in rules.extra_cards(screen):
                kind = card["kind"]
                if kind in seen:
                    continue
                cards_seen += 1
                button = card["button"]
                self.logger.event(
                    "cz_extra_card", app=self.key, kind=kind, saved=card["saved"], total=card["total"],
                    button=button.text if button else None, row=card["row"],
                )
                if card["saved"] <= 0:
                    seen.add(kind)
                    continue
                if button is None:
                    seen.add(kind)
                    self.logger.event("cz_extra_no_button", app=self.key, kind=kind)
                    continue
                seen.add(kind)
                if self._cz_tap(button, "cz_extra_claim"):
                    self._cz_ad_reward(f"cz_extra_{kind}", screen, depth=1, extra=True)
                if {"reading", "shorts"} <= seen:
                    break
                if self._cz_open_offer("cz_extra_again") is None:
                    self.logger.event("cz_extra_done", app=self.key, cards=cards_seen)
                    return
                reopened = True
                break
            if {"reading", "shorts"} <= seen:
                break
            if reopened:
                continue
            w, h = self._dims(screen)
            x = int(w * random.uniform(0.55, 0.75))
            self.adb.swipe(x, int(h * 0.70), x, int(h * 0.40), 450)
            self._cz_pause(1.2, 1.8)
        self.logger.event("cz_extra_done", app=self.key, cards=cards_seen)

    # ----------------------------------------------------------- ad hooks

    def _ad_timeout_for(self, activity: str | None) -> float:
        return getattr(self, "_ad_cap", self.AD_TOTAL_CAP)

    def _skip_ad_controls(self, snapshot: Snapshot) -> bool:
        return rules.is_own_screen(snapshot)

    def _ad_frame_outcome(self, snapshot: Snapshot, elapsed: float, first: bool) -> str | None:
        if first:
            self._ad_saw_sdk = False
            self._ad_left_more_video = False
        if snapshot.foreground.package != self.package:
            self._ad_saw_sdk = True
            return None
        # "Watch another video to earn extra" = the ad is over and paid; its X is
        # not the ad's (phone 1.2.70). A dialog up before the ad is not the end.
        if rules.more_video_dialog(snapshot):
            if self._ad_left_more_video:
                self.logger.event("ad_ended_more_video", app=self.key, elapsed=round(elapsed, 1))
                return "ad_ended"
        else:
            self._ad_left_more_video = True
        # Back on Cashzine's own page after an ad SDK page: the ad is over, even
        # with the activity still reading AdActivity (phone 1.2.71).
        own = rules.is_own_screen(snapshot)
        if not own:
            self._ad_saw_sdk = True
        elif self._ad_saw_sdk and elapsed >= 4.0:
            self.logger.event("ad_ended_own_page", app=self.key, elapsed=round(elapsed, 1))
            return "ad_ended"
        return None

    def _ad_frame_hook(self, snapshot: Snapshot) -> bool:
        card = rules.play_mini_card(snapshot)
        if card is None:
            return False
        if self._mini_taps >= self.MINI_CARD_MAX_TAPS:
            return False
        w, h = self._dims(snapshot)
        for region in rules.mini_card_close_regions(card, w, h):
            for name in MINI_CARD_TEMPLATES:
                found = find_template(snapshot.image, name, region)
                if found is None:
                    continue
                point = found[0]
                self._mini_taps += 1
                self.logger.event("cz_mini_card_close", app=self.key, region=list(region), point=list(point))
                self.adb.tap(*point)
                time.sleep(1.5)
                return True
        if not self._mini_missed_logged:
            self._mini_missed_logged = True
            self.logger.event("cz_mini_card_no_close", app=self.key)
        return False

    # ------------------------------------------------------ shared actions

    def _cz_screen(self, label: str) -> Snapshot | None:
        snapshot = self.capture(label)
        if snapshot.foreground.package == "com.android.systemui":
            time.sleep(1.5)
            snapshot = self.capture(f"{label}_shade")
        package = snapshot.foreground.package
        if not package or package == self.package:
            if rules.tapjoy_promo(snapshot):
                return self._cz_close_tapjoy_promo(snapshot, label)
            return snapshot
        if self._is_users_app(package, snapshot.foreground.activity):
            self._yield_to_user(package)
        else:
            self.logger.event("cz_wrong_package", app=self.key, package=package)
            self.recover_to_app()
        snapshot = self.capture(f"{label}_again")
        if snapshot.foreground.package and snapshot.foreground.package != self.package:
            return None
        return snapshot

    def _cz_tap(self, target: Target, event: str) -> bool:
        self.logger.event(event, app=self.key, text=target.text, center=target.center)
        sent = self.adb.tap(*target.center)
        if sent is False:
            self.logger.event("tap_failed", app=self.key, text=target.text, center=target.center, where=event)
            return False
        return True

    def _cz_real_ad(self, snapshot: Snapshot) -> bool:
        foreground = snapshot.foreground
        package = foreground.package
        if not package or package == "com.android.systemui":
            return False
        if package != self.package:
            return True
        return not rules.is_own_page(package, foreground.activity)

    def _cz_pause(self, low: float, high: float) -> None:
        time.sleep(random.uniform(low, high))

    def _cz_close_no_video(self, snapshot: Snapshot, label: str) -> bool:
        target = rules.video_unavailable(snapshot)
        if target is None:
            return False
        self._no_video += 1
        self.logger.event("cz_no_video", app=self.key, count=self._no_video, label=label)
        if target.source == "no_video_back":
            self.adb.keyevent("BACK")
        else:
            self._cz_tap(target, "cz_no_video_confirm")
        time.sleep(1.2)
        return True

    def _videos_out(self) -> bool:
        return self._no_video >= self.NO_VIDEO_LIMIT

    def _cz_close_awarded(self, label: str) -> bool:
        for attempt in range(4):
            snapshot = self._cz_panel_screen(f"{label}_award_close{attempt}")
            if not rules.awarded(snapshot):
                return True
            if attempt == 0:
                time.sleep(1.5)  # the dialog's 1 s countdown
            # One press: the OK can belong to a dialog under this one (phone
            # 2026-12-26: pressed 14 times in a row for nothing).
            ok = rules.ok_button(snapshot) if attempt == 0 else None
            if ok is not None:
                self._cz_tap(ok, "cz_award_ok")
            else:
                self.adb.keyevent("BACK")
            time.sleep(1.5)
        return not rules.awarded(self._cz_panel_screen(f"{label}_award_closed"))

    def _cz_after_award(self, label: str, allow_extra: bool = True) -> None:
        dialog = self._cz_panel_screen(f"{label}_award")
        if not allow_extra:
            self.logger.event("cz_extra_skipped", app=self.key, label=label, reason="no_doubling_left")
        offer = rules.extra_ad_offer(dialog) if allow_extra else None
        if offer is not None and not self._videos_out():
            self.logger.event("cz_extra_offer", app=self.key, text=offer.text)
            if self._cz_tap(offer, "cz_extra_offer_tap"):
                self._cz_ad_reward(f"{label}_extra", dialog, depth=1, extra=True)
        self._cz_close_awarded(label)

    def _cz_home(self, label: str) -> bool:
        stuck_ads = 0
        for attempt in range(5):
            snapshot = self.capture(f"{label}_home{attempt}")
            if rules.awarded(snapshot):
                self._cz_close_awarded(f"{label}_home{attempt}")
                continue
            if rules.more_video_dialog(snapshot):
                self._cz_more_video(f"{label}_more_{attempt}", snapshot, depth=1)
                continue
            if rules.tapjoy_promo(snapshot):
                self._cz_close_tapjoy_promo(snapshot, f"{label}_home{attempt}")
                continue
            if not rules.has_bottom_bar(snapshot) and self._cz_real_ad(snapshot):
                self.logger.event("cz_home_ad", app=self.key, activity=snapshot.foreground.activity)
                outcome = self.handle_ad(assume_ad=True)
                if outcome in ("ad_stuck", "ad_timeout"):
                    stuck_ads += 1
                    if stuck_ads >= self.HOME_STUCK_ADS:
                        break
                continue
            home = rules.bottom_tab(snapshot, "Home")
            if home is not None:
                self._cz_tap(home, "cz_home_tap")
                time.sleep(1.5)
                return True
            self.adb.keyevent("BACK")
            time.sleep(1.2)
        if self._fresh_restarts >= self.HOME_FRESH_LIMIT:
            return False
        self._fresh_restarts += 1
        self.logger.event("cz_home_fresh_restart", app=self.key, count=self._fresh_restarts)
        try:
            self.adb.restart_app(self.package)
        except AdbError as exc:
            self.logger.event("cz_restart_error", app=self.key, error=str(exc))
        time.sleep(self.launch_wait)
        for attempt in range(3):
            snapshot = self.capture(f"{label}_fresh{attempt}")
            home = rules.bottom_tab(snapshot, "Home")
            if home is not None:
                self._cz_tap(home, "cz_home_tap")
                time.sleep(1.5)
                return True
            time.sleep(2.0)
        return False

    def _cz_open_invite(self, label: str, keep_watch_dialog: bool = False) -> Snapshot | None:
        if not self._cz_home(f"{label}_home"):
            return None
        snapshot = self.capture(f"{label}_bar")
        invite = rules.bottom_tab(snapshot, "Invite")
        event = "cz_invite_tap"
        if invite is None:
            invite = rules.money_bag(snapshot)
            event = "cz_money_bag_tap"
        if invite is None or not self._cz_tap(invite, event):
            self.logger.event("cz_invite_not_open", app=self.key)
            return None
        time.sleep(2.0)
        snapshot = self._cz_screen(f"{label}_invite")
        if snapshot is None:
            self.logger.event("cz_invite_not_open", app=self.key)
            return None
        if not keep_watch_dialog and rules.is_watch_videos_dialog(snapshot):
            snapshot = self._cz_dismiss_watch_dialog(snapshot, label)
        if not rules.on_invite_page(snapshot):
            self.logger.event("cz_invite_not_open", app=self.key)
            return None
        return snapshot

    def _cz_open_offer(self, label: str) -> Snapshot | None:
        """Invite > Offer, tried twice: an ad on the way can open another app
        (phone 1.2.80: reading was skipped for the whole main run)."""
        page = self._cz_open_offer_once(label)
        if page is not None or self.ad_trapped:
            return page
        self.logger.event("cz_offer_retry", app=self.key, label=label)
        return self._cz_open_offer_once(f"{label}_retry")

    def _cz_open_offer_once(self, label: str) -> Snapshot | None:
        snapshot = self._cz_open_invite(label)
        if snapshot is None:
            return None
        offer = rules.top_tab(snapshot, "Offer")
        if offer is None or not self._cz_tap(offer, "cz_offer_tap"):
            self.logger.event("cz_offer_not_open", app=self.key)
            return None
        time.sleep(2.0)
        self._scroll_to_top()
        snapshot = self._cz_screen(f"{label}_offer")
        if snapshot is None or not rules.on_offer_page(snapshot):
            self.logger.event("cz_offer_not_open", app=self.key)
            return None
        return snapshot

    def _cz_scroll_find(self, label: str, pages: int, finder, quiet: bool = False):
        seen, still = None, 0
        for page in range(pages + 1):
            snapshot = self._cz_screen(f"{label}_p{page}")
            if snapshot is None:
                return None
            found = finder(snapshot)
            if found:
                return snapshot, found
            # Two swipes that moved nothing: the bottom (one may be a dropped swipe).
            lines = [line.text for line in snapshot.ocr.lines if line.bounds.y1 > snapshot.ocr.height * 0.05]
            still = still + 1 if lines and lines == seen else 0
            seen = lines
            if page == pages or still >= 2:
                break
            w, h = self._dims(snapshot)
            x = int(w * random.uniform(0.55, 0.75))
            self.adb.swipe(x, int(h * 0.70), x, int(h * 0.40), 450)
            self._cz_pause(1.2, 1.8)
        if not quiet:
            self.logger.event("cz_not_found", app=self.key, label=label)
        return None

    def _cz_ad_reward(self, label: str, before: Snapshot, depth: int = 0, extra: bool = False) -> bool:
        self._mini_taps = 0
        self._mini_missed_logged = False
        previous_cap = self._ad_cap
        if extra:
            self._ad_cap = self.EXTRA_AD_CAP
        try:
            time.sleep(self.settle_wait)
            first = self.capture(f"{label}_first")
            if self._cz_close_no_video(first, label):
                self.logger.event("cz_ad_outcome", app=self.key, label=label, outcome="no_video")
                return False
            if rules.awarded(before):
                outcome = self._cz_wait_dialog_gone(label, before)
                if outcome is None:
                    outcome = self.handle_ad(assume_ad=True)
            elif rules.awarded(first):
                outcome = "awarded_at_once"
            else:
                outcome = self.handle_ad(assume_ad=True)
            self.logger.event("cz_ad_outcome", app=self.key, label=label, outcome=outcome)
            after = self._cz_panel_screen(f"{label}_after")
            played = outcome in AD_PLAYED
            # The +60 dialog's "My balance" rising proves the reward (phone 1.2.69);
            # "Watch another video" comes up only once the ad paid (1.2.70).
            was = rules.watch_dialog_balance(before)
            now = rules.watch_dialog_balance(after)
            balance_rose = was is not None and now is not None and now > was and played
            more_video = rules.more_video_dialog(after)
            success = (
                rules.awarded(after)
                or outcome in ("awarded_at_once", "confirmed", "ad_closed", "ad_ended")
                or balance_rose
                or (more_video and played)
            )
            if success:
                amount = rules.awarded_amount(after) or (now - was if balance_rose else None)
                if self._result is not None:
                    self._reward_done(self._result, label)
                self.logger.event("cz_reward", app=self.key, kind=label, amount=amount)
            else:
                self.logger.event("cz_reward_unconfirmed", app=self.key, label=label, outcome=outcome)
                if self._result is not None and outcome in AD_OUTCOME_KINDS:
                    self._result.unconfirmed += 1
            if rules.awarded(after):
                if depth == 0:
                    self._cz_after_award(label)
                else:
                    self._cz_close_awarded(label)
            elif more_video:
                self._cz_more_video(label, after, depth + 1)
            return success
        finally:
            self._ad_cap = previous_cap

    def _cz_more_video(self, label: str, dialog: Snapshot, depth: int) -> None:
        """"Watch another video to earn extra N coins": press "Claim rewards" for
        one more ad, at most MORE_VIDEO_MAX_DEPTH deep; past that, or with no
        videos left, "Insist on exiting". Never leaves the dialog up."""
        claim = rules.more_video_claim(dialog)
        if claim is not None and depth <= self.MORE_VIDEO_MAX_DEPTH and not self._videos_out():
            self.logger.event("cz_more_video", app=self.key, label=label, depth=depth)
            self.logger.console(f"[{self.name}] CASHZINE：再看一支廣告（Claim rewards）")
            self._cz_pause(0.8, 1.5)
            if self._cz_tap(claim, "cz_more_video_claim"):
                self._cz_ad_reward(f"{label}_more", dialog, depth=depth)
        for attempt in range(2):
            screen = self._cz_panel_screen(f"{label}_more_end_{attempt}")
            if not rules.more_video_dialog(screen):
                return
            exit_button = rules.more_video_exit(screen)
            if exit_button is not None:
                self._cz_tap(exit_button, "cz_more_video_exit")
            else:
                self.adb.keyevent("BACK")
            time.sleep(1.5)

    def _cz_dismiss_watch_dialog(self, snapshot: Snapshot, label: str) -> Snapshot:
        """Close the "+60 Watch videos" sheet over Invite if it is open."""
        if not rules.is_watch_videos_dialog(snapshot):
            return snapshot
        close = rules.watch_dialog_close_button(snapshot)
        if close is not None:
            self._cz_tap(close, "cz_watch_dialog_close")
        else:
            self.adb.keyevent("BACK")
        time.sleep(1.2)
        return self.capture(f"{label}_watch_dismissed")

    def _cz_close_tapjoy_promo(self, first: Snapshot, label: str) -> Snapshot | None:
        """Close the Tapjoy promo: its round X, Back on the last try, never the
        green button (phone 1.2.76). The screen after, or None if it stays."""
        snapshot = first
        for attempt in range(self.PROMO_CLOSE_ATTEMPTS):
            if not rules.tapjoy_promo(snapshot):
                if attempt:
                    self.logger.event("cz_tapjoy_closed", app=self.key)
                return snapshot
            close = rules.tapjoy_promo_close(snapshot) if attempt < self.PROMO_CLOSE_ATTEMPTS - 1 else None
            if close is not None:
                self._cz_tap(close, "cz_tapjoy_close")
            else:
                self.logger.event("cz_tapjoy_back", app=self.key, attempt=attempt)
                self.adb.keyevent("BACK")
            time.sleep(1.5)
            snapshot = self.capture(f"{label}_tapjoy_{attempt}")
            package = snapshot.foreground.package
            if package and package != self.package:
                # The tap opened the offer wall or a store after all: go back.
                self.logger.event("cz_tapjoy_left_app", app=self.key, package=package)
                self.recover_to_app()
                snapshot = self.capture(f"{label}_tapjoy_back_{attempt}")
                if snapshot.foreground.package and snapshot.foreground.package != self.package:
                    return None
        if rules.tapjoy_promo(snapshot):
            self.logger.event("cz_tapjoy_stuck", app=self.key)
            self._notify_user("CASHZINE：Tapjoy 彈窗關不掉，請手動按下方的 ✕")
            return None
        self.logger.event("cz_tapjoy_closed", app=self.key)
        return snapshot

    def _cz_claim_offer_tiers(self, kind: str, label: str) -> int:
        """Claim the ready tiers of "shorts" / "reading" right on the Offer page
        (phone 1.2.82: they sat there as Claim all day, the +600 stayed at 0)."""
        claimed = 0
        award_kind = "cz_shorts_tier" if kind == "shorts" else "cz_read_tier"
        for index in range(self.OFFER_TIER_CLAIMS):
            self.control.checkpoint()
            if self.ad_trapped or self._limit_reached():
                break
            if self._cz_open_offer(f"{label}_tiers_{index}") is None:
                break
            found = self._cz_scroll_find(
                f"{label}_tier_find_{index}", 6, lambda s: rules.offer_tier_claim(s, kind), quiet=True
            )
            if found is None:
                break
            self._cz_pause(0.8, 1.6)
            if not self._cz_tap(found[1], "cz_offer_tier_claim"):
                break
            time.sleep(2.0)
            after = self._cz_screen(f"{label}_tier_after_{index}")
            if after is None:
                break
            if not rules.awarded(after):
                self.logger.event("cz_offer_tier_no_award", app=self.key, kind=kind)
                break
            claimed += 1
            self._cz_count_award(after, "shorts" if kind == "shorts" else "reading", award_kind)
            self._cz_after_award(f"{label}_tier_award_{index}")
        self.logger.event("cz_offer_tiers_done", app=self.key, kind=kind, claimed=claimed)
        return claimed

    def _cz_wait_dialog_gone(self, label: str, dialog: Snapshot) -> str | None:
        """After tapping the offer on an Awarded dialog: wait until the ad replaces it."""
        retapped = False
        for second in range(20):
            time.sleep(1.0)
            snapshot = self._cz_panel_screen(f"{label}_wait{second}")
            if self._cz_real_ad(snapshot) or not rules.awarded(snapshot):
                return None
            if second >= 5 and not retapped:
                offer = rules.extra_ad_offer(snapshot)
                if offer is not None:
                    retapped = True
                    self.logger.event("cz_double_retap", app=self.key)
                    self._cz_tap(offer, "cz_extra_offer_tap")
        self.logger.event("cz_double_no_ad", app=self.key, label=label)
        return "ad_not_loaded"
