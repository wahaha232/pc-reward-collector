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

    def _step_checkin(self) -> None:
        self._not_ready("checkin")

    def _step_watch60(self) -> None:
        self._not_ready("watch60")

    def _step_lucky(self) -> None:
        self._not_ready("lucky")

    def _step_coins(self) -> None:
        self._not_ready("coins")

    def _step_reading(self) -> None:
        self._not_ready("reading")

    def _step_shorts(self) -> None:
        self._not_ready("shorts")

    def _step_extra(self) -> None:
        self._not_ready("extra")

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
