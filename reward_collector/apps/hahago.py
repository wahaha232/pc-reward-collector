from __future__ import annotations

import re

from ..ocr import OcrLine, OcrResult
from ..screen import Snapshot
from ..ui import Bounds, normalize_loose
from .base import BaseApp, TabScroll

# 首頁 milestone row: x-centre (fraction of width) of each orange button
# (run_20261222_081445: 0.135 / 0.255 / 0.374 / 0.493 / 0.613 / pill 0.806).
MILESTONE_X = (("2k", 0.135), ("4k", 0.255), ("6k", 0.374), ("8k", 0.493), ("10k", 0.613), ("20", 0.806))


def _orange_blobs(snapshot: Snapshot, top_term: str, bottom_term: str) -> tuple[int, list[Bounds]]:
    """Orange (unclaimed) buttons between two OCR anchor lines: (screen width, boxes)."""
    lines = snapshot.ocr.lines
    top = next((l for l in lines if top_term in normalize_loose(l.text)), None)
    bottom = next((l for l in lines if bottom_term in normalize_loose(l.text)), None)
    if top is None or bottom is None or bottom.bounds.y1 - top.bounds.y2 < 60:
        return 0, []
    try:
        import cv2
        import numpy as np

        image = cv2.imdecode(np.fromfile(str(snapshot.image), np.uint8), cv2.IMREAD_COLOR)
    except Exception:  # noqa: BLE001 - no image: nothing to add
        return 0, []
    if image is None:
        return 0, []
    y1, y2 = top.bounds.y2 + 20, bottom.bounds.y1 - 20
    mask = cv2.inRange(cv2.cvtColor(image[y1:y2], cv2.COLOR_BGR2HSV), (8, 120, 170), (28, 255, 255))
    count, _, stats, _ = cv2.connectedComponentsWithStats(mask)
    boxes = []
    for i in range(1, count):
        x, y, w, h, area = (int(v) for v in stats[i])
        if area >= 1500 and h >= 40:
            boxes.append(Bounds(x, y + y1, x + w, y + y1 + h))
    return image.shape[1], boxes


def orange_milestones(snapshot: Snapshot) -> list[OcrLine]:
    """Windows OCR reads nothing of the white-on-orange 2k..10k / 20 buttons
    (2026-12-22, all six skipped). Find the orange blobs in the row between
    「今日運動量…」 and 「線上運動會」 and name them by position."""
    width, boxes = _orange_blobs(snapshot, "今日運動量", "線上運動會")
    found: list[OcrLine] = []
    for box in boxes:
        cx = box.center[0] / width
        label, at = min(MILESTONE_X, key=lambda item: abs(item[1] - cx))
        if abs(at - cx) <= 0.05:
            found.append(OcrLine(label, box))
    return found


def orange_upload(snapshot: Snapshot) -> list[OcrLine]:
    """365's orange 「上傳步數」 button is not read either (2026-12-22): the wide
    orange box on the right between 「目前符合…」 and 「…剩餘時間」 (the round
    orange star on the left is not a button)."""
    width, boxes = _orange_blobs(snapshot, "目前符合", "剩餘時間")
    return [
        OcrLine("上傳步數", box) for box in boxes
        if box.center[0] > width * 0.55 and (box.x2 - box.x1) > 2 * (box.y2 - box.y1)
    ]


class HahagoApp(BaseApp):
    key = "hahago"
    name = "HAHAGO"
    package = "com.gimmatek.hahago.aha"
    use_nodes = False
    # Home + 365 + 個人→任務 like the phone guard 1.2.64 (user 2026-11-14 / 11-24).
    # 補領 (phone 1.2.72, user 12-09): 首頁's top-right 補領 opens 點數紀錄, one
    # row per missed milestone of earlier days with a green 領取 each (20 coins,
    # 恭喜獲得哈幣 / 確認, no ad). 一鍵領取 needs Premium.
    collection_tabs = ("首頁", "365", "任務", "補領")
    tab_points = {
        "365": (328, 2480),
        "首頁": (140, 2480),
        "個人": (1078, 2480),
        "補領": (1072, 270),
    }
    tab_paths = {"任務": ("個人", "任務"), "補領": ("首頁", "補領")}
    tab_scrolls = {"任務": TabScroll(pages=3), "補領": TabScroll(pages=4)}
    alt_chrome_terms = ("每月任務", "任務說明", "點數紀錄")
    # The 2K / 4K icons beside each 點數紀錄 row are not buttons.
    unavailable_pairs = tuple((term, "點數紀錄") for term in ("2k", "4k", "6k", "8k", "10k", "20"))
    # 4k..10k joined by the bar read as one line "4k 6k 8k 10k" and the "20 H"
    # bubble missed the exact terms (phone 12-09): cut such lines per milestone.
    # "2K步數任務" (a 點數紀錄 row title) is not split.
    split_pattern = re.compile(r"(?<![\d.,])(\d{1,2}\s*[kK])(?=\s|\d|$)|^\s*(20)\s*[HhⒽ]?\s*$")
    # 365 > 全民365 (phone 1.2.68, user 12-07): until this week's activity is
    # joined there is a green 「參加」, and 個人 > 任務 rewards cannot be claimed.
    join_terms = {"365": ("參加", "立即參加")}
    reward_terms = (
        "上傳步數",
        "簽到",
        "領取",
        "領取獎勵",
        "補簽",
        "觀看廣告",
        "觀看影片",
        "2k",
        "4k",
        "6k",
        "8k",
        "10k",
        "20",
    )
    # "今日上傳步數：9,977 步" (tapped 6 times on 11-14), "每日7500步簽到" and
    # "12 / 7分" must not match: these labels count only when the whole line equals them.
    exact_terms = ("上傳步數", "簽到", "2k", "4k", "6k", "8k", "10k", "20")
    avoid_terms = (
        "已完成",
        "已領取",
        "已補領",
        "已簽到",
        "補領",
        "Premium",
        "一鍵領取",
        "待領取",
        "當日哈幣",
        "HAHAGO Premium",
        "去除廣告",
        "不影響挖礦",
        "挖礦",
        "兌換",
        "取消",
        "返回",
        "首頁",
        "365",
        "訓練",
        "揪團",
        "個人",
        "更多",
        "規則",
        "說明",
        "分享",
        "邀請",
        "設定",
        "登出",
        "商店",
        "購買",
        "儲值",
        "活動辦法",
        "上傳紀錄",
        "還沒上傳",
        "前往",
        "得獎名單",
        "總次數",
        "今日上傳步數",
        "今日獲得積分",
        "更新時間",
        "總步數",
        "總積分",
    )
    chrome_terms = ("首頁", "365", "兌換", "訓練", "揪團", "個人")
    page_markers = ("熱門主打", "我想了解更多", "了解更多", "分享")
    ad_min_watch = 15.0
    ad_timeout = 100.0
    max_rewards = 12
    max_repeat_per_target = 2
    # Finished buttons only turn grey (phone 2026-11-26 / 12-02).
    skip_no_reward_repeat = True
    skip_grey_buttons = True

    def _pick_reward(self, snapshot, attempts, tab=""):
        read = {normalize_loose(line.text) for line in snapshot.ocr.lines}
        extra = [line for line in (*orange_milestones(snapshot), *orange_upload(snapshot))
                 if normalize_loose(line.text) not in read]
        if extra:
            self.logger.event("milestones_by_color", app=self.key, labels=[line.text for line in extra])
            ocr = OcrResult(width=snapshot.ocr.width, height=snapshot.ocr.height,
                            lines=[*snapshot.ocr.lines, *extra], engine=snapshot.ocr.engine)
            snapshot = Snapshot(snapshot.image, snapshot.foreground, ocr, snapshot.tree)
        return super()._pick_reward(snapshot, attempts, tab)
