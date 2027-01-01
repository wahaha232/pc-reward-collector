from __future__ import annotations

import re
import time

from .. import ahealth_home as home
from .. import plant_rules as plant
from ..adb import AdbError
from ..claim_rules import RECEIVED_SHEET
from ..ocr import OcrLine, OcrResult
from ..screen import Snapshot
from ..ui import Bounds, normalize_loose
from .base import BaseApp, TabScroll

# 「領取」 pills whose white text Windows OCR often misses (run_20261222_115832):
# (anchor line above them, HSV low, HSV high). Pills sit within 0.16 h under it.
PILLS = (
    ("每走500步", (0, 0, 0), (180, 80, 70)),  # step page: black pills on a white card
    ("每睡滿2小時", (105, 60, 150), (125, 150, 235)),  # sleep page: periwinkle on navy
)


def is_dark_pill(snapshot: Snapshot, bounds: Bounds) -> bool:
    """A claimable 「領取」 is white on black; True as well when the picture cannot be read."""
    try:
        import cv2
        import numpy as np

        image = cv2.imdecode(np.fromfile(str(snapshot.image), np.uint8), cv2.IMREAD_GRAYSCALE)
        part = image[bounds.y1 : bounds.y2, bounds.x1 : bounds.x2]
        return part.size == 0 or float((part < 90).mean()) > 0.3
    except Exception:  # noqa: BLE001
        return True


def pill_lines(snapshot: Snapshot) -> list[OcrLine]:
    """Unread 「領取」 pills found by colour, as OCR lines to tap."""
    lines = snapshot.ocr.lines
    height = snapshot.ocr.height
    image = None
    found: list[OcrLine] = []
    for term, low, high in PILLS:
        top = next((l for l in lines if normalize_loose(term) in normalize_loose(l.text)), None)
        if top is None:
            continue
        if image is None:
            try:
                import cv2
                import numpy as np

                image = cv2.imdecode(np.fromfile(str(snapshot.image), np.uint8), cv2.IMREAD_COLOR)
            except Exception:  # noqa: BLE001 - no image: nothing to add
                return []
            if image is None:
                return []
        y1, y2 = top.bounds.y2 + 20, min(image.shape[0], top.bounds.y2 + int(height * 0.16))
        mask = cv2.inRange(cv2.cvtColor(image[y1:y2], cv2.COLOR_BGR2HSV), low, high)
        count, _, stats, _ = cv2.connectedComponentsWithStats(mask)
        for i in range(1, count):
            x, y, w, h, area = (int(v) for v in stats[i])
            # A whole pill: about 170-240 x 80-100 px; glyphs, bars and cut-off pills are not.
            if not (140 <= w <= 400 and 60 <= h <= 160 and w >= 1.5 * h and area >= 5000):
                continue
            box = Bounds(x, y + y1, x + w, y + y1 + h)
            cx, cy = box.center
            if any("領取" in normalize_loose(l.text) and l.bounds.x1 <= cx <= l.bounds.x2
                   and l.bounds.y1 - 40 <= cy <= l.bounds.y2 + 40 for l in lines):
                continue  # OCR read this one
            found.append(OcrLine("領取", box))
    return found


class AHealthApp(BaseApp):
    key = "ahealth"
    name = "AHEALTH"
    package = "com.tracerofficial"
    use_nodes = False
    # Home strip + walk + sleep like the phone guard 1.2.64 (user 2026-11-14 / 11-25).
    collection_tabs = ("首頁", home.STEP_TAB, "睡眠", home.REWARD_TAB)
    tab_points = {
        "首頁": (197, 2366),  # y=2550 is an ad banner since 2027-01-01
    }
    tab_paths = {"睡眠": ("首頁", "睡眠")}
    # Never scroll the home page far down: "更多健康習慣" starts exercise
    # tracking. Since 12-18 a 「完整記錄飲食」 card at the top pushes the
    # 健康年齡獎勵 strip behind the tab bar and the 步行/睡眠 cards off screen,
    # so the home page is stepped slowly until the wanted title is in the upper
    # half (see _reveal_home_text), and stops at 「更多健康習慣」.
    tab_scrolls = {
        "首頁": TabScroll(pages=6, horizontal=True, at_y=0.75),
        # One coin per 500 steps, about 2 per screen: 20,000 steps are 40 coins.
        # Scrolling stops early once a swipe changes nothing (phone 1.2.71).
        home.STEP_TAB: TabScroll(pages=30, horizontal=True, at_y=0.36),
        "睡眠": TabScroll(pages=3, horizontal=True, at_y=0.77),
    }
    fresh_after_swipe = (home.STEP_TAB,)
    alt_chrome_terms = ("領取步數點數", "每500步數獲得隨機點數", "每睡滿2小時可獲得隨機點數", "每週睡眠報告", "新增睡眠", *plant.MARKERS)
    # 「聽聽好話」 survey dialog on the home page (run_20261217_105911): close it
    # with its round ✕, never tap 「參與問卷調查」 (no points, opens a survey).
    x_dialog_terms = ("本次問卷沒有點數", "參與問卷調查", "問卷沒有點數")
    done_terms = ("完成",)
    double_terms = ("2倍點數",)  # user 12-22: take the doubling ad on every received sheet
    blocker_screens = {"睡眠模式已開啟": "AHEALTH 睡眠模式中，請手動按「我醒了」"}
    reward_terms = (
        "領取",
        "簽到",
        "每日簽到",
        "獲得更多積分",
        "獲得更多點數",  # renamed 12-21 (phone guard 1.2.94); home/walk/sleep have one
    )
    ad_button_words = ("廣告", "影片", "watch", "video", "獲得更多積分", "獲得更多點數")
    avoid_terms = (
        "已領取",
        "已完成",
        "健康年齡",
        "禮物商店",
        "福利",
        "首頁",
        "庫存",
        "Stock: 0",
        "剩餘",
        "取消",
        "返回",
        "兌換",
        "購買",
        "更多健康習慣",
        "設定",
        "分享",
        "邀請",
        "成就",
        "遊戲",
        "瀏覽遊戲",
        "付款記錄",
        "廣告也不長",
        "所以我會",
        "評論",
        "賺錢遊戲",
        "好友邀請",
        "培育植物",
        "立即下載",
        "安裝",
        "領取步數點數",
        "步數點數",
        "2倍點數",
        "倍點數",
        "觀看廣告",
        "短片",
        "短影音",
        "影音",
        "觀看",
        "看影片",
        "問卷",
        "飲食",  # "記錄 1 餐並領取點數" opens the meal log (2027-01-01)
        "記錄",
        "錄1餐",
    )
    chrome_terms = ("首頁", "我的健康", "健康年齡", "福利", "禮物商店")
    page_markers = ("付款記錄", "瀏覽遊戲", "玩遊戲賺取點數")
    # Top-right points pill ("P 80,983" / "85 , 306") confirms 獲得更多積分 ad
    # rewards when the received sheet does not appear (phone 12-07).
    # Reject lines containing ":" / "：" so clock strings like "14:35" never match;
    # BaseApp._balance also skips the status bar (y1 < height * 0.035).
    balance_pattern = re.compile(
        r"^(?!.*[:：])(?:\s*|.*?\bP\s*)(\d{1,3}(?:,\d{3})+|\d{2,7})(?![\d,])\b",
        re.IGNORECASE,
    )
    balance_top_ratio = 0.16
    balance_left_ratio = 0.55
    ad_min_watch = 5.0
    ad_timeout = 60.0
    max_rewards = 60
    max_repeat_per_target = 2

    # Home-page titles to bring into the upper half before the step runs.
    HOME_REVEAL = {"首頁": home.STRIP_TITLE, "睡眠": "睡眠"}
    HOME_STOP_TITLE = "更多健康習慣"
    REVEAL_TOP = 0.15
    REVEAL_BOTTOM = 0.55  # strip title: its cards must clear the tab bar
    REVEAL_CARD_BOTTOM = 0.7  # 步行/睡眠 card titles are tapped directly
    REVEAL_STEPS = 8
    # Windows OCR misses the bold 「睡眠」 card title next to the moon icon
    # (run_20261222_112508); the card's 「睡眠時間」 line is read and tappable.
    CARD_HINTS = {"睡眠": "睡眠時間"}
    # Title over each sideways strip, and how far under it the strip is slid.
    STRIPS = {"首頁": (home.STRIP_TITLE, 0.05), home.STEP_TAB: (home.STEP_TITLE, 0.075)}

    # 獎勵 (福利 before 2027-01-01) > 培育植物 (phone guard 1.2.98-1.2.101), after the normal tabs.
    PLANT_SHEETS = ("明天的獎勵", "簽到", "營養補充品", "收集水", "隨機獎勵")
    # An ad can end on the plant page, so these are opened again until they say they are done.
    PLANT_AD_SHEETS = frozenset({"營養補充品", "收集水", "隨機獎勵"})
    PLANT_SHEET_OPENS = 14
    PLANT_DRY_ROUNDS = 2
    PLANT_NO_AD_LIMIT = 2
    PLANT_WATERING_NO_AD_LIMIT = 4
    PLANT_REOPENS = 5
    PLANT_ENTRY_TRIES = 3
    PLANT_SAME_STEP_LIMIT = 4
    PLANT_UNKNOWN_FRAMES = 3
    PLANT_AD_WAIT = 20.0
    PLANT_WATERING_MAX = 30 * 60.0
    PLANT_WATER_PER_TAP = 50

    def _collect_tabs(self, result, dry_run, max_rewards) -> None:
        super()._collect_tabs(result, dry_run, max_rewards)
        if not result.launched or dry_run or self.ad_trapped:
            return
        if result.skipped_reason in self.blocker_screens.values():
            return
        self._collect_plant(result)

    def _collect_plant(self, result) -> None:
        self.logger.console(f"[{self.name}] 培育植物")
        self.logger.event("plant_start", app=self.key, rewards=result.rewards)
        if not self._open_plant():
            self.logger.console(f"[{self.name}] 培育植物打不開，略過")
            self.logger.event("plant_not_opened", app=self.key)
            return
        why = self._run_plant(result)
        self.logger.console(f"[{self.name}] 培育植物結束（{why}），累計 {result.rewards} 個獎勵")
        self.logger.event("plant_end", app=self.key, why=why, rewards=result.rewards)
        for index in range(self.PLANT_REOPENS + 1):
            if not self._leave_plant_step(self.capture(f"plant_leave_{index}")):
                break

    def _leave_plant_step(self, snapshot: Snapshot) -> bool:
        """One Back out of the plant page; False when it is already left."""
        if plant.exit_dialog(snapshot.ocr):
            self._plant_restart("exit_dialog")
            return False
        if not plant.on_plant(snapshot.ocr):
            return False
        self.adb.keyevent("BACK")
        time.sleep(1.5)
        return True

    def _plant_restart(self, why: str) -> None:
        """Start the app afresh: Back does not get out of here."""
        self.logger.event("plant_restart", app=self.key, why=why)
        try:
            self.adb.restart_app(self.package)
            self.adb.wait_for_package(self.package, timeout=self.launch_wait + 6)
            time.sleep(self.launch_wait)
        except AdbError as exc:
            self.logger.event("clean_restart_error", app=self.key, error=str(exc))

    def _open_plant(self) -> bool:
        for attempt in range(self.PLANT_ENTRY_TRIES):
            if attempt:
                time.sleep(2.0)  # a fresh start is still loading, or shows a dialog
                self.dismiss_popups()
            if not self.open_tab(home.REWARD_TAB) and not self.open_tab("福利"):
                continue
            entry = self._find_plant_entry()
            if entry is None or not self._plant_tap(entry, "plant_open"):
                continue
            for index in range(6):
                time.sleep(1.5)
                if plant.on_plant(self.capture(f"plant_opening_{index}").ocr):
                    return True
        self.logger.event("plant_entry_missing", app=self.key)
        return False

    def _find_plant_entry(self) -> OcrLine | None:
        """培育植物's 領取, scrolled clear of the tab bar."""
        for page in range(5):
            snapshot = self.capture(f"plant_entry_{page}")
            entry = plant.entry(snapshot.ocr)
            top = home.bar_top(snapshot.ocr)
            if entry is not None and (top is None or entry.center[1] < top):
                return entry
            self._scroll_page(TabScroll(pages=1), snapshot)
            time.sleep(1.0)
        return None

    def _plant_tap(self, line: OcrLine, event: str) -> bool:
        self.logger.event(event, app=self.key, text=line.text, center=line.center)
        return self._tap_checked(line.center, line.text, event)

    def _run_plant(self, result) -> str:
        """培育植物 to the end: yesterday's water, check-in, supplements (they speed
        growth, so before watering), all water tasks, the wheel, then watering
        until the water is out. Every sheet that pops up is answered on the way.
        Returns why it ended."""
        sheets = list(self.PLANT_SHEETS)
        opened: dict[str, int] = {}
        dry: dict[str, int] = {}
        surprises: set[str] = set()
        open_sheet: str | None = None
        base_taken = False
        watering_since: float | None = None
        last_water: int | None = None
        reopens = no_ad = watering_no_ad = same = unknown = 0
        last_key = ""
        while True:
            snapshot = self.capture("plant")
            ocr = snapshot.ocr
            if plant.exit_dialog(ocr):
                # The page is gone from under its sheet, so Back asks to leave the app.
                self._plant_restart("exit_dialog")
                unknown = self.PLANT_UNKNOWN_FRAMES
                continue
            if not plant.on_plant(ocr):
                if self._looks_like_ad(snapshot):
                    if self.handle_ad(assume_ad=True) == "ad_timeout":
                        self._plant_restart("leftover_ad")
                    unknown = 0
                    continue
                # The turning wheel and page changes show no known word for a moment.
                unknown += 1
                if unknown < self.PLANT_UNKNOWN_FRAMES:
                    time.sleep(1.5)
                    continue
                unknown = 0
                reopens += 1
                open_sheet, last_key = None, ""
                if reopens > self.PLANT_REOPENS or not self._open_plant():
                    return "lost"
                continue
            unknown = 0
            step = plant.next_step(ocr, base_taken)
            if step is not None and step.target is None and step.kind not in (plant.LEAVE, plant.HOME):
                step = None  # a known sheet whose button was not read
            water = plant.water(ocr)
            text = step.target.text if step is not None and step.target is not None else ""
            key = f"{step and step.kind} {text} {water} {len(sheets)} {no_ad} {plant.progress(ocr)}"
            same = same + 1 if key == last_key else 0
            last_key = key
            if same >= self.PLANT_SAME_STEP_LIMIT:
                self.logger.event("plant_stuck", app=self.key, step=key)
                at_home = step is not None and step.kind == plant.HOME
                if at_home and reopens < self.PLANT_REOPENS:
                    # 喝水 stopped answering (phone 2026-12-25): open the page again.
                    reopens += 1
                    last_key = ""
                    self._leave_plant_step(snapshot)
                    if not self._open_plant():
                        return "lost"
                    continue
                if at_home or same > self.PLANT_SAME_STEP_LIMIT:
                    return "stuck"
                if open_sheet in sheets:
                    sheets.remove(open_sheet)
                self.adb.keyevent("BACK")
                time.sleep(1.5)
                continue
            if step is None:
                # Still drawing, or a sheet the rules do not know: the count above leaves it.
                time.sleep(1.5)
            elif step.kind == plant.LEAVE:
                if open_sheet in sheets:
                    sheets.remove(open_sheet)
                self.adb.keyevent("BACK")
                time.sleep(1.2)
            elif step.kind == plant.PRESS:
                self._plant_tap(step.target, "plant_press")
                # The wheel turns for a few seconds before its result.
                time.sleep(4.0 if "轉動轉盤" in normalize_loose(text) else 1.2)
            elif step.kind in (plant.CLAIM, plant.CLAIM_BASE):
                pressed = self._plant_tap(step.target, "plant_claim")
                base_taken = base_taken or step.kind == plant.CLAIM_BASE
                time.sleep(1.5)
                # A press that changed nothing is seen again, not counted twice.
                if pressed and same == 0:
                    self._reward_done(result, "plant")
            elif step.kind in (plant.AD_UNLOCKS, plant.AD_PAYS):
                watering = watering_since is not None
                if watering and watering_no_ad >= self.PLANT_WATERING_NO_AD_LIMIT:
                    # Ads have run out; the watering itself needs none.
                    self.adb.keyevent("BACK")
                    time.sleep(1.5)
                elif self._plant_ad(step.target, step.kind == plant.AD_PAYS, result):
                    no_ad = watering_no_ad = reopens = 0
                else:
                    no_ad += 1
                    if no_ad < self.PLANT_NO_AD_LIMIT:
                        continue
                    # No ads for this sheet now: the next one, or on with the watering.
                    no_ad = 0
                    self.logger.event("plant_no_ad", app=self.key, text=text)
                    watering_no_ad += watering
                    if open_sheet in sheets:
                        sheets.remove(open_sheet)
                        # Ads come and go: once more after the other sheets.
                        dry[open_sheet] = dry.get(open_sheet, 0) + 1
                        if dry[open_sheet] < self.PLANT_DRY_ROUNDS:
                            sheets.append(open_sheet)
                    self.adb.keyevent("BACK")
                    time.sleep(1.5)
            else:  # HOME
                amount = plant.surprise_amount(ocr)
                if amount is not None and amount not in surprises:
                    surprises.add(amount)
                    open_sheet = None
                    self._plant_tap(plant.icon(ocr, "驚喜獎勵"), "plant_sheet")
                    time.sleep(1.8)
                elif sheets:
                    open_sheet = sheets[0]
                    opened[open_sheet] = opened.get(open_sheet, 0) + 1
                    label = plant.icon(ocr, open_sheet)
                    if (label is None or open_sheet not in self.PLANT_AD_SHEETS
                            or opened[open_sheet] >= self.PLANT_SHEET_OPENS):
                        sheets.remove(open_sheet)
                    if label is not None:
                        self._plant_tap(label, "plant_sheet")
                        time.sleep(1.8)
                elif water is None:
                    time.sleep(1.0)  # not read this time: the count above gives up
                else:
                    if watering_since is None:
                        watering_since = time.monotonic()
                    if water < self.PLANT_WATER_PER_TAP:
                        return "water_out"
                    if time.monotonic() - watering_since >= self.PLANT_WATERING_MAX:
                        return "watering_time"
                    if water != last_water:
                        reopens = 0
                    last_water = water
                    self.control.set_status(f"{self.name}：植物喝水，剩 {water}g")
                    drink = plant.icon(ocr, "喝水5次")
                    if drink is None:
                        return "no_button"
                    self._plant_tap(drink, "plant_water")
                    time.sleep(0.9)

    def _plant_ad(self, target: OcrLine, pays: bool, result) -> bool:
        """One ad of the plant page. ``pays``: its water comes in by itself. False when no ad came."""
        if not self._plant_tap(target, "plant_ad"):
            return False
        end = time.monotonic() + self.PLANT_AD_WAIT
        gone = 0
        while time.monotonic() < end:
            time.sleep(1.0)
            snapshot = self.capture("plant_ad_wait")
            gone = 0 if self._has_app_chrome(snapshot) else gone + 1
            # The page gone twice in a row is an ad whose activity is not known.
            if not self._looks_like_ad(snapshot) and gone < 2:
                continue
            outcome = self.handle_ad(assume_ad=True)
            self.logger.event("plant_ad_outcome", app=self.key, outcome=outcome, pays=pays)
            if outcome == "ad_timeout":
                # Still on screen: waiting for it again took 2 minutes a round (phone 2026-12-26).
                self._plant_restart("ad_timeout")
                return True
            if outcome in ("ad_closed", "ad_ended"):
                result.ads_closed += 1
                if pays:
                    self._reward_done(result, "plant_ad")
            return outcome not in ("no_ad", "ad_no_fill")
        return False

    def _pick_reward(self, snapshot: Snapshot, attempts, tab=""):
        extra = pill_lines(snapshot)
        if extra:
            self.logger.event("pills_by_color", app=self.key, centers=[line.bounds.center for line in extra])
            ocr = OcrResult(
                width=snapshot.ocr.width,
                height=snapshot.ocr.height,
                lines=[*snapshot.ocr.lines, *extra],
                engine=snapshot.ocr.engine,
            )
            snapshot = Snapshot(snapshot.image, snapshot.foreground, ocr, snapshot.tree)
        return super()._pick_reward(snapshot, attempts, tab)

    def _done_fallback(self, snapshot: Snapshot):
        """「完成」 is often unread: ~0.064 h under 「2倍點數」, else ~0.066 h under 「5p 已領取!」."""
        width, height = self._dims(snapshot)
        lines = snapshot.ocr.lines
        received = next((l for l in lines if RECEIVED_SHEET.search(normalize_loose(l.text))), None)
        if received is None:
            return None
        # With a 「2倍點數」 button, 0.066 h under the text lands on its top edge.
        double = next((l for l in lines if "2倍點數" in normalize_loose(l.text)), None)
        y = double.center[1] + int(height * 0.064) if double else received.center[1] + int(height * 0.066)
        return OcrLine("完成", Bounds(width // 2 - 150, y - 40, width // 2 + 150, y + 40))

    def _candidate_allowed(self, candidate, snapshot: Snapshot) -> bool:
        ocr = snapshot.ocr
        if not home.allowed(candidate.text, candidate.center, ocr, getattr(self, "_collect_tab", "")):
            return False
        # The new layout's strips grey out what is not earned yet; OCR reads it all the same.
        new_layout = home.find(ocr, home.STRIP_TITLE) or home.find(ocr, home.STEP_TITLE)
        pill = normalize_loose(candidate.text).lstrip("0○oq") == "領取"
        return not (new_layout and pill and not home.found_sheet(ocr)) or is_dark_pill(snapshot, candidate.bounds)

    def _recover_main_screen(self, snapshot: Snapshot) -> bool:
        return self._close_clue_sheet(snapshot) or super()._recover_main_screen(snapshot)

    def _close_clue_sheet(self, snapshot: Snapshot) -> bool:
        """Drag 「下一個隱藏點的線索」 down; Back over 首頁 opens the leave dialog."""
        if not home.clue_sheet(snapshot.ocr):
            return False
        self.logger.event("clue_sheet_close", app=self.key)
        width, height = self._dims(snapshot)
        self.adb.swipe(width // 2, int(height * 0.42), width // 2, int(height * 0.92), 300)
        time.sleep(1.2)
        if home.clue_sheet(self.capture("clue_sheet_check").ocr):
            self._plant_restart("clue_sheet")
        return True

    def open_tab(self, tab: str) -> bool:
        self._close_clue_sheet(self.capture(f"tab_{tab}_clue"))
        if tab != home.STEP_TAB:
            return super().open_tab(tab)
        return super().open_tab("首頁") and self._reveal_home_text(home.STEP_TITLE, exact=False)

    def _open_tab_step(self, tab: str) -> bool:
        if tab != "首頁" and tab in home.BAR_TABS:
            line = home.bar_tab(self.capture(f"tab_{tab}_bar").ocr, tab)
            if line is None:
                self.logger.event("tab_not_found", app=self.key, tab=tab)
                return False
            self.logger.event("open_tab", app=self.key, tab=tab, source="ocr", center=line.center)
            return self._tap_checked(line.center, tab, "tab") and self._watch_after_tab_tap(tab, False)
        if tab != "首頁" and tab in self.HOME_REVEAL:
            self._reveal_home_text(self.HOME_REVEAL[tab], exact=True)
        opened = super()._open_tab_step(tab)
        if opened and tab == "首頁":
            self._reveal_home_text(self.HOME_REVEAL[tab], exact=False)
        return opened

    def _home_line(self, snapshot: Snapshot, term: str, exact: bool):
        wanted = normalize_loose(term)
        height = self._dims(snapshot)[1]
        for line in snapshot.ocr.lines:
            # Skip the status bar and the bottom tab bar (its 「健康年齡」 tab).
            if not (height * 0.04 < line.bounds.y1 and line.bounds.y2 < height * 0.86):
                continue
            value = normalize_loose(line.text)
            if (value == wanted) if exact else (wanted in value):
                return line
        return None

    def _reveal_home_text(self, term: str, exact: bool) -> bool:
        """Step the home page slowly until ``term`` sits in the upper half."""
        passed = False  # saw 「更多健康習慣」: keep going up, never back down
        for step in range(self.REVEAL_STEPS):
            snapshot = self.capture(f"reveal_{term}_{step}")
            if snapshot.foreground.package and snapshot.foreground.package != self.package:
                return False
            if self._on_sub_page(snapshot):
                return False
            width, height = self._dims(snapshot)
            line = self._home_line(snapshot, term, exact)
            if line is None and term in self.CARD_HINTS:
                line = self._home_line(snapshot, self.CARD_HINTS[term], exact=True)
            stop = self._home_line(snapshot, self.HOME_STOP_TITLE, exact=False)
            if stop is not None:
                passed = True
            bottom = self.REVEAL_CARD_BOTTOM if exact else self.REVEAL_BOTTOM
            target_y = height * (self.REVEAL_TOP + bottom) / 2
            if line is not None:
                cy = line.center[1]
                if height * self.REVEAL_TOP <= cy <= height * bottom:
                    self.logger.event("home_revealed", app=self.key, term=term, y=cy, steps=step)
                    return True
                delta = cy - target_y
            elif passed:
                # Past the wanted title: go back up.
                delta = -height * 0.35
            else:
                delta = height * 0.35
            if delta > 0 and stop is not None and (line is None or stop.center[1] < line.center[1]):
                # Never scroll further toward the exercise list.
                break
            delta = max(-height * 0.35, min(height * 0.35, delta))
            x = int(width * 0.5)
            start = int(height * 0.6)
            self.logger.event("home_reveal_scroll", app=self.key, term=term, delta=int(delta))
            # Slow swipe: no fling, so the page moves about the finger distance.
            self.adb.swipe(x, start, x, int(start - delta), 900)
            time.sleep(1.0)
        self.logger.console(f"[{self.name}] 首頁找不到「{term}」")
        self.logger.event("home_reveal_failed", app=self.key, term=term)
        return False

    def _scroll_page(self, spec: TabScroll, snapshot: Snapshot | None) -> None:
        strip = self.STRIPS.get(getattr(self, "_collect_tab", None))
        if spec.horizontal and strip and snapshot is not None:
            line = self._home_line(snapshot, strip[0], exact=False)
            if line is not None:
                width, height = self._dims(snapshot)
                y = int(line.center[1] + height * strip[1])
                if y < height * 0.8:
                    self.adb.swipe(int(width * 0.85), y, int(width * 0.15), y, 400)
                    return
        super()._scroll_page(spec, snapshot)
