from __future__ import annotations

import re
import time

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
    collection_tabs = ("首頁", "步行", "睡眠")
    tab_points = {
        "首頁": (150, 2550),
        "福利": (720, 2550),
    }
    tab_paths = {"步行": ("首頁", "步行"), "睡眠": ("首頁", "睡眠")}
    # Never scroll the home page far down: "更多健康習慣" starts exercise
    # tracking. Since 12-18 a 「完整記錄飲食」 card at the top pushes the
    # 健康年齡獎勵 strip behind the tab bar and the 步行/睡眠 cards off screen,
    # so the home page is stepped slowly until the wanted title is in the upper
    # half (see _reveal_home_text), and stops at 「更多健康習慣」.
    tab_scrolls = {
        "首頁": TabScroll(pages=6, horizontal=True, at_y=0.75),
        # One coin per 500 steps, about 2 per screen: 20,000 steps are 40 coins.
        # Scrolling stops early once a swipe changes nothing (phone 1.2.71).
        "步行": TabScroll(pages=30, horizontal=True, at_y=0.36),
        "睡眠": TabScroll(pages=3, horizontal=True, at_y=0.77),
    }
    alt_chrome_terms = ("領取步數點數", "每500步數獲得隨機點數", "每睡滿2小時可獲得隨機點數", "每週睡眠報告", "新增睡眠")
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
    )
    chrome_terms = ("首頁", "健康年齡", "福利", "禮物商店")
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
    HOME_REVEAL = {"首頁": "健康年齡獎勵", "步行": "步行", "睡眠": "睡眠"}
    HOME_STRIP_TITLE = "健康年齡獎勵"
    HOME_STOP_TITLE = "更多健康習慣"
    REVEAL_TOP = 0.15
    REVEAL_BOTTOM = 0.55  # strip title: its cards must clear the tab bar
    REVEAL_CARD_BOTTOM = 0.7  # 步行/睡眠 card titles are tapped directly
    REVEAL_STEPS = 8
    # Windows OCR misses the bold 「睡眠」 card title next to the moon icon
    # (run_20261222_112508); the card's 「睡眠時間」 line is read and tappable.
    CARD_HINTS = {"睡眠": "睡眠時間"}
    # The strip's cards sit about 0.05-0.18 h under its title (12-18 screens).
    STRIP_SWIPE_BELOW = 0.10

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

    def _open_tab_step(self, tab: str) -> bool:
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
        if spec.horizontal and getattr(self, "_collect_tab", None) == "首頁" and snapshot is not None:
            line = self._home_line(snapshot, self.HOME_STRIP_TITLE, exact=False)
            if line is not None:
                width, height = self._dims(snapshot)
                y = int(line.center[1] + height * self.STRIP_SWIPE_BELOW)
                if y < height * 0.8:
                    self.adb.swipe(int(width * 0.85), y, int(width * 0.15), y, 400)
                    return
        super()._scroll_page(spec, snapshot)
