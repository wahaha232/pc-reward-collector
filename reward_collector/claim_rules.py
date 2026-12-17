"""Direct claims, refusals and "Np 已領取" sheets (phone guard rules, S23)."""
from __future__ import annotations

import re
from typing import Iterable

from .ui import normalize_loose

REFUSAL_TERMS = (
    "已上傳過", "已上传过", "今日已簽到", "今天已簽到", "已經簽到", "您已簽到",
    "已經領取過", "已領取過", "已领取过", "今日已領取", "已達成過", "已經達成",
    "重複領取", "無法重複", "无法重复", "已經領過", "已領過", "今日已達", "已達上限",
    "明天再來", "明日再來",
    # HAHAGO 365 (phone 1.2.73): "上傳成功 … 您已達每日可獲得積分上限 3 分 所以無法
    # 獲得積分喔" - uploaded, but no points: not a reward.
    "無法獲得積分", "无法获得积分", "積分上限", "积分上限",
    "already claimed", "come back tomorrow",
)
# The app saying the tap worked, when the screen before did not (phone 1.2.71:
# HAHAGO's "簽到成功 / 確認" sheet faded in half-transparent and was missed).
SUCCESS_TERMS = ("簽到成功", "签到成功", "領取成功", "领取成功", "上傳成功", "上传成功", "補簽成功")
# A question asking to confirm the claim before it happens ("是否確認上傳？" with
# 稍候再試 / 上傳步數): opening it earned nothing; its own button claims.
CLAIM_QUESTION_TERMS = ("是否確認上傳", "是否确认上传", "是否確認領取", "是否確認簽到")
REFUSAL_CLOSE_TERMS = ("確認", "確定", "知道了", "關閉", "好的", "OK")
RECEIVED_SHEET = re.compile(r"\d+\s*[pP]\s*已領取")


def refusal_text(page_text: str) -> str | None:
    """The refusal term shown on the page ("今日已上傳過相同的步數"), or None."""
    loose = normalize_loose(page_text or "")
    for term in REFUSAL_TERMS:
        if normalize_loose(term) in loose:
            return term
    return None


def success_text(page_text: str, before_text: str | None = None) -> str | None:
    """A success word on the page that was not on the page before, or None."""
    loose = normalize_loose(page_text or "")
    earlier = normalize_loose(before_text or "")
    for term in SUCCESS_TERMS:
        value = normalize_loose(term)
        if value in loose and value not in earlier:
            return term
    return None


def is_claim_question(page_text: str) -> bool:
    loose = normalize_loose(page_text or "")
    return any(normalize_loose(term) in loose for term in CLAIM_QUESTION_TERMS)


def is_received_sheet(lines_text: Iterable[str]) -> bool:
    """AHEALTH's "2p 已領取！" sheet."""
    return any(RECEIVED_SHEET.search(normalize_loose(text or "")) for text in lines_text)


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
