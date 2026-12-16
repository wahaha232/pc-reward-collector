"""CASHZINE (com.sky.sea.cashzine): the phone guard's step engine on the PC.

Steps (phone order): check-in -> hourly +60 -> lucky draw -> home coins ->
reading -> shorts -> +600 x2 -> +60 again. Screen rules are in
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

    # ---------------------------------------------------------------- flow

    def _collect_tabs(self, result: CollectResult, dry_run: bool, max_rewards: int | None) -> None:
        self._result = result
        limit = self.max_rewards if max_rewards is None else max_rewards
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
        for name in rules.STEPS:
            self.control.checkpoint()
            if self.ad_trapped:
                break
            if limit and result.rewards >= limit:
                self.logger.event("cz_limit", app=self.key, rewards=result.rewards)
                break
            self.logger.event("cz_step", app=self.key, step=name, rewards=result.rewards)
            step = getattr(self, "_step_watch60" if name == "watch60_again" else f"_step_{name}")
            try:
                step()
            except (RunStopped, KeyboardInterrupt):
                raise
            except Exception as exc:  # noqa: BLE001 - one step must not end the run
                result.errors.append(f"{name}: {exc}")
                self.logger.event("cz_step_error", app=self.key, step=name, error=str(exc))
            self._cz_home(f"cz_after_{name}")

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
        page = self._cz_open_invite("cz_watch")
        if page is None:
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
        target = getattr(self, "_reward_target", None)
        result = self._result
        return bool(target and result is not None and result.rewards >= target)

    def _step_lucky(self) -> None:
        hour = self._current_hour()
        if not rules.lucky_session_open(hour):
            self.logger.event("cz_lucky_closed", app=self.key, hour=hour)
            return
        if self._cz_open_offer("cz_lucky") is None:
            return
        wheel = self._cz_open_wheel("cz_lucky")
        if wheel is None:
            return
        draws = 0
        misses = 0
        reopens = 0
        remaining: int | None = None
        started_by_try_again = False
        while draws < self.LUCKY_MAX_DRAWS and not self._limit_reached():
            if not started_by_try_again:
                chances = rules.remaining_chances(wheel)
                if chances is not None:
                    remaining = chances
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
            _, won, text, close = outcome
            self.logger.event("cz_lucky_result", app=self.key, won=won, text=text, close=close.text if close else None)
            if won and self._result is not None:
                self._reward_done(self._result, "cz_lucky")
            if won and close is None:
                self._cz_after_award(f"cz_lucky_award_{draws}")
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
        except ImportError:
            return None
        return cv2.imread(str(image))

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
    READING_REOPENS = 2
    NODE_FAIL_LIMIT = 3
    NODE_SAVE_EVERY = 20

    def _cz_read_nodes(self, label: str):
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
        if self._cz_open_offer("cz_read") is None:
            return
        found = self._cz_scroll_find("cz_read_find", 6, rules.read_now_button)
        if found is None:
            return
        if not self._cz_tap(found[1], "cz_read_now"):
            return
        time.sleep(3.0)
        if self._cz_enter_reader("cz_read") is None:
            return
        start = time.monotonic()
        paused_mark = self.control.paused_seconds
        paused_total = 0.0
        last_progress = start
        last_coins: int | None = None
        swipes = node_fails = lost = reopens = 0
        up = True
        while True:
            paused_now = self.control.paused_seconds
            if paused_now > paused_mark:
                last_progress += paused_now - paused_mark
                paused_total += paused_now - paused_mark
                paused_mark = paused_now
            now = time.monotonic()
            if self._limit_reached():
                break
            if now - start - paused_total >= self.READING_MAX:
                self.logger.event("cz_reading_time_cap", app=self.key)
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
            if not self._cz_on_reader(screen):
                lost += 1
                self.logger.event("cz_reading_lost", app=self.key, count=lost)
                if rules.awarded(screen):
                    self._cz_close_awarded(f"cz_read_lost_{swipes}")
                elif rules.earn_panel(screen):
                    self.adb.keyevent("BACK")
                elif self._cz_real_ad(screen):
                    self.handle_ad(assume_ad=True)
                elif reopens < self.READING_REOPENS:
                    reopens += 1
                    if self._cz_enter_reader(f"cz_read_reopen{reopens}") is not None:
                        lost = 0
                if lost >= 3:
                    break
                continue
            coins = rules.reader_coins(screen)
            plus = rules.reader_plus(screen)
            if (coins is not None and coins != last_coins) or plus is not None:
                self.logger.event("cz_read_corner", app=self.key, coins=coins, plus=plus, swipes=swipes)
                last_progress = time.monotonic()
                last_coins = coins if coins is not None else last_coins
            claim = rules.reader_claim(screen)
            if coins is not None and coins >= rules.READING_DAILY_CAP:
                self.logger.event("cz_reading_cap_reached", app=self.key, coins=coins)
                if claim is not None and self._cz_tap(claim, "cz_reader_claim"):
                    time.sleep(2.0)
                    self._cz_claim_panel_tiers("cz_read_tier", track="reading")
                break
            if claim is not None:
                last_progress = time.monotonic()
                if self._cz_tap(claim, "cz_reader_claim"):
                    time.sleep(2.0)
                    self._cz_claim_panel_tiers("cz_read_tier", track="reading")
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
        if self._cz_open_offer("cz_shorts") is None:
            return
        found = self._cz_scroll_find("cz_shorts_find", 6, rules.shorts_entry)
        if found is None:
            return
        if not self._cz_tap(found[1], "cz_shorts_entry"):
            return
        time.sleep(3.0)
        if not self._cz_shorts_play("cz_shorts_open"):
            return
        start = time.monotonic()
        paused_mark = self.control.paused_seconds
        paused_total = 0.0
        videos = panel_opens = lost = 0
        while True:
            paused_now = self.control.paused_seconds
            if paused_now > paused_mark:
                paused_total += paused_now - paused_mark
                paused_mark = paused_now
            if self._limit_reached() or state.shorts_today() >= rules.SHORTS_DAILY_CAP or state.done_today("shorts"):
                break
            if time.monotonic() - start - paused_total >= self.SHORTS_MAX:
                self.logger.event("cz_shorts_time_cap", app=self.key)
                break
            self._cz_pause(*self.SHORTS_WATCH)
            screen = self.capture(f"cz_shorts_{videos}")
            if rules.awarded(screen):
                self._cz_count_award(screen, "shorts", "cz_shorts")
                self._cz_after_award(f"cz_shorts_award_{videos}")
                continue
            if self._cz_close_no_video(screen, "cz_shorts"):
                continue
            claim = rules.shorts_claim(screen)
            if claim is not None:
                self._cz_tap(claim, "cz_shorts_claim")
                time.sleep(2.0)
                after = self.capture(f"cz_shorts_claim_{videos}")
                if rules.awarded(after):
                    self._cz_count_award(after, "shorts", "cz_shorts")
                    self._cz_after_award(f"cz_shorts_claim_award_{videos}")
                elif rules.earn_panel(after) or rules.tier_claim(after) is not None:
                    self._cz_claim_panel_tiers("cz_shorts_tier", track="shorts")
                else:
                    self.logger.event("cz_shorts_claim_no_award", app=self.key)
                    self.adb.keyevent("BACK")
                continue
            if rules.earn_panel(screen):
                panel_opens += 1
                self.logger.event("cz_shorts_panel_open", app=self.key, count=panel_opens)
                if panel_opens > self.SHORTS_PANEL_OPENS:
                    break
                self._cz_claim_panel_tiers("cz_shorts_tier", track="shorts")
                continue
            if self._cz_real_ad(screen):
                self.handle_ad(assume_ad=True)
                continue
            on_offer = rules.on_offer_page(screen)
            if on_offer or rules.on_shorts_list(screen):
                lost += 1
                self.logger.event("cz_shorts_lost", app=self.key, count=lost, offer=on_offer)
                if lost > self.SHORTS_REPLAYS or on_offer:
                    break
                if not self._cz_shorts_play(f"cz_shorts_replay{lost}"):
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
                    continue
                if button is None:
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
            snapshot = self.capture(f"{label}_award_close{attempt}")
            if not rules.awarded(snapshot):
                return True
            if attempt == 0:
                time.sleep(1.5)  # the dialog's 1 s countdown
            ok = rules.ok_button(snapshot)
            if ok is not None:
                self._cz_tap(ok, "cz_award_ok")
            else:
                self.adb.keyevent("BACK")
            time.sleep(1.5)
        return not rules.awarded(self.capture(f"{label}_award_closed"))

    def _cz_after_award(self, label: str) -> None:
        dialog = self.capture(f"{label}_award")
        offer = rules.extra_ad_offer(dialog)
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

    def _cz_open_invite(self, label: str) -> Snapshot | None:
        if not self._cz_home(f"{label}_home"):
            return None
        snapshot = self.capture(f"{label}_bar")
        invite = rules.bottom_tab(snapshot, "Invite")
        if invite is None or not self._cz_tap(invite, "cz_invite_tap"):
            self.logger.event("cz_invite_not_open", app=self.key)
            return None
        time.sleep(2.0)
        snapshot = self.capture(f"{label}_invite")
        if not rules.on_invite_page(snapshot):
            self.logger.event("cz_invite_not_open", app=self.key)
            return None
        return snapshot

    def _cz_open_offer(self, label: str) -> Snapshot | None:
        snapshot = self._cz_open_invite(label)
        if snapshot is None:
            return None
        offer = rules.top_tab(snapshot, "Offer")
        if offer is None or not self._cz_tap(offer, "cz_offer_tap"):
            self.logger.event("cz_offer_not_open", app=self.key)
            return None
        time.sleep(2.0)
        self._scroll_to_top()
        snapshot = self.capture(f"{label}_offer")
        if not rules.on_offer_page(snapshot):
            self.logger.event("cz_offer_not_open", app=self.key)
            return None
        return snapshot

    def _cz_scroll_find(self, label: str, pages: int, finder):
        for page in range(pages + 1):
            snapshot = self.capture(f"{label}_p{page}")
            found = finder(snapshot)
            if found:
                return snapshot, found
            if page == pages:
                break
            w, h = self._dims(snapshot)
            x = int(w * random.uniform(0.55, 0.75))
            self.adb.swipe(x, int(h * 0.70), x, int(h * 0.40), 450)
            self._cz_pause(1.2, 1.8)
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
            after = self.capture(f"{label}_after")
            success = rules.awarded(after) or outcome in ("awarded_at_once", "confirmed", "ad_closed", "ad_ended")
            if success:
                amount = rules.awarded_amount(after)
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
            return success
        finally:
            self._ad_cap = previous_cap

    def _cz_wait_dialog_gone(self, label: str, dialog: Snapshot) -> str | None:
        """After tapping the offer on an Awarded dialog: wait until the ad replaces it."""
        retapped = False
        for second in range(20):
            time.sleep(1.0)
            snapshot = self.capture(f"{label}_wait{second}")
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
