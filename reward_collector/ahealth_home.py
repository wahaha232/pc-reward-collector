"""AHEALTH's layout since 2027-01-01 (same rules as the phone guard's AhealthHomeRules).

A floating tab bar (首頁 / 我的健康 / 獎勵 / 禮物商店) lies over the page, the 步行
page is gone (its coins are the 隨機點數 strip on 首頁), and 福利 became 獎勵.
"""
from __future__ import annotations

import re

from .ocr import OcrLine, OcrResult
from .ui import normalize_loose

STEP_TAB = "隨機點數"
REWARD_TAB = "獎勵"
BAR_TABS = ("首頁", "我的健康", "健康年齡", "福利", "獎勵", "禮物商店")
STEP_TITLE = "每走500步可得"
STRIP_TITLE = "分鐘可賺點數"
STEP_CARD_BOTTOM = 0.13  # from STEP_TITLE to the lower edge of the cards
TEAM_WALK = re.compile(r"領取\d+項獎勵")


def _bar_lines(ocr: OcrResult) -> list[OcrLine]:
    lines = [l for l in ocr.lines if l.center[1] > ocr.height * 0.82 and normalize_loose(l.text) in BAR_TABS]
    if not lines:
        return []
    lowest = max(l.center[1] for l in lines)
    row = [l for l in lines if lowest - l.center[1] < ocr.height * 0.04]
    return row if len({normalize_loose(l.text) for l in row}) >= 2 else []


def bar_top(ocr: OcrResult) -> int | None:
    """Top edge of the tab bar: about 0.05 h above its labels."""
    row = _bar_lines(ocr)
    return min(l.center[1] for l in row) - int(ocr.height * 0.05) if row else None


def bar_tab(ocr: OcrResult, label: str) -> OcrLine | None:
    """``label``'s own button in the tab bar; the page repeats words like 獎勵."""
    return next((l for l in _bar_lines(ocr) if normalize_loose(l.text) == label), None)


def find(ocr: OcrResult, term: str) -> OcrLine | None:
    return next((l for l in ocr.lines if term in normalize_loose(l.text)), None)


def found_sheet(ocr: OcrResult) -> bool:
    """「已找到第一個隱藏點！」: its 領取 pays and lies over the tab bar."""
    text = normalize_loose(ocr.text)
    return "已找到" in text and "隱藏點" in text


def clue_sheet(ocr: OcrResult) -> bool:
    """「下一個隱藏點的線索」: pays nothing, its buttons lead to logging a meal."""
    text = normalize_loose(ocr.text)
    return "隱藏點的線索" in text and "前往下一個地點" in text


def allowed(text: str, center: tuple[int, int], ocr: OcrResult, tab: str) -> bool:
    """Whether the collector may tap this candidate while it works on ``tab``."""
    x, y = center
    if clue_sheet(ocr):
        return False
    if found_sheet(ocr):
        return abs(x - ocr.width / 2) < ocr.width / 10 and y > ocr.height * 0.6
    top = bar_top(ocr)
    if top is not None and y >= top:
        return False
    if tab == STEP_TAB:
        title = find(ocr, STEP_TITLE)
        return title is not None and 0 <= y - title.center[1] <= ocr.height * STEP_CARD_BOTTOM
    if tab == REWARD_TAB:
        # The other 領取 on this page open games, invitations and the plant.
        return TEAM_WALK.search(normalize_loose(text)) is not None
    return True
