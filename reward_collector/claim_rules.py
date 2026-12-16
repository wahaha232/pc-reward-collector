"""Direct claims, refusals and "Np 已領取" sheets (phone guard rules, S23)."""
from __future__ import annotations

import re
from typing import Iterable

from .ui import normalize_loose

REFUSAL_TERMS = (
    "已上傳過", "已上传过", "今日已簽到", "今天已簽到", "已經簽到", "您已簽到",
    "已經領取過", "已领取过", "今日已領取", "明天再來", "明日再來",
    "already claimed", "come back tomorrow",
)
REFUSAL_CLOSE_TERMS = ("確認", "確定", "知道了", "關閉", "好的", "OK")
RECEIVED_SHEET = re.compile(r"\d+\s*[pP]\s*已領取")


def refusal_text(page_text: str) -> str | None:
    """The refusal term shown on the page ("今日已上傳過相同的步數"), or None."""
    loose = normalize_loose(page_text or "")
    for term in REFUSAL_TERMS:
        if normalize_loose(term) in loose:
            return term
    return None


def is_received_sheet(lines_text: Iterable[str]) -> bool:
    """AHEALTH's "2p 已領取！" sheet."""
    return any(RECEIVED_SHEET.search(text or "") for text in lines_text)


def received_sheet_recount(outcome: str) -> str | None:
    """How to count a received sheet seen after a tap with this outcome."""
    if outcome == "changed":
        return "claimed"
    if outcome == "ad_unconfirmed":
        return "ad_confirmed_late"
    return None


def find_exact(lines, terms):
    """First OCR line whose loose text equals one of the terms exactly."""
    wanted = {normalize_loose(term) for term in terms if term}
    for line in lines:
        if normalize_loose(line.text) in wanted:
            return line
    return None
