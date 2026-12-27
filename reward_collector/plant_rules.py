"""AHEALTH 福利 > 培育植物: read one screen (OCR) and say what to do on it.

Port of the phone guard's AhealthPlantRules (1.2.101): collect the water, water
the plant and take every reward on the way; all of it resets at midnight. The
app class (apps/ahealth.py) only taps and watches ads.

Windows OCR reads these screens well except the short button 「確認」, which is
then found by its distance from the sheet's text (screens of 2026-12-23).
"""
from __future__ import annotations

import re
from dataclasses import dataclass

from .ocr import OcrLine, OcrResult
from .ui import Bounds, normalize, normalize_loose

# Any of these proves the plant page or one of its sheets.
MARKERS = (
    "目前飲水量", "獲取額外水分", "收集營養品", "轉動轉盤", "轉動輪盤", "連續簽到",
    "觀看廣告領水", "領取隨機禮物", "請選擇要收到的禮物", "所有目標已達成",
    "達成今天的澆水目標", "給你的植物澆水", "明天再回來即可獲得",
    "從隨機獎勵獲得", "查看今日目標",
)

PRESS = "press"  # closes or answers a sheet; pays nothing
CLAIM = "claim"  # the press brings the reward in
CLAIM_BASE = "claim_base"  # the base water; it refills all the time, so once per run
AD_PAYS = "ad_pays"  # the reward comes in by itself after the ad
AD_UNLOCKS = "ad_unlocks"  # the ad only unlocks a claim button
LEAVE = "leave"  # nothing left on this sheet: Back
HOME = "home"  # the plant page with no sheet over it

RIGHT_SIDE = 0.6
CLAIM_LABELS = frozenset({"收水", "收集營養品", "領取", "收取", "獲得"})
_PAID_NOTICE = "隨機獎勵獲得"
_YESTERDAY_WATER = re.compile(r"已獲得\d+克水分")
_SPINS_LEFT = re.compile(r"今天還剩(\d+)次機會")
# On normalize(): the loose form drops the decimal point ("獲 得 10 · 97g").
_BASE_WATER = re.compile(r"獲得(\d+(?:\.\d+)?)g")
_PROGRESS = re.compile(r"\d+/\d+|剩下?\d+次")
_LEFT_COUNT = re.compile(r"剩下(\d+)次")
_GRAMS = re.compile(r"\d+g")
_WATER = re.compile(r"目前飲水量(\d+)g")


@dataclass(frozen=True)
class Step:
    kind: str
    target: OcrLine | None = None


def on_plant(ocr: OcrResult) -> bool:
    text = normalize_loose(ocr.text)
    return any(marker in text for marker in MARKERS)


def exit_dialog(ocr: OcrResult) -> bool:
    """AHEALTH's leave dialog (今天還能更年輕 … 離開應用程式): Back only opens and closes it."""
    text = normalize_loose(ocr.text)
    return "今天還能更年輕" in text and "離開應用程式" in text


def next_step(ocr: OcrResult, base_taken: bool) -> Step | None:
    text = normalize_loose(ocr.text)

    # Reward and notice sheets first: they cover everything else.
    if _PAID_NOTICE in text:
        return Step(CLAIM, _exact(ocr, "確認") or _below(ocr, _PAID_NOTICE, 0.0625))
    if "所有目標已達成" in text:
        return Step(PRESS, _exact(ocr, "確認") or _below(ocr, "所有目標已達成", 0.29))
    if "明天再回來即可獲得" in text:
        return Step(PRESS, _exact(ocr, "確認") or _below(ocr, "明天再回來即可獲得", 0.097))
    if _YESTERDAY_WATER.search(text):
        close = _exact(ocr, "關閉") or _below(ocr, "查看今日目標", 0.0635)
        return Step(CLAIM, close) if close else None
    # 30g now or 300g tomorrow: the run comes back every day.
    if "請選擇要收到的禮物" in text:
        later = _exact(ocr, "明天領取")
        return Step(PRESS, later) if later else None
    for kind, label in ((AD_PAYS, "觀看廣告領水"), (PRESS, "領取隨機禮物"), (PRESS, "去給你的植物澆水吧"),
                        (PRESS, "轉動轉盤並查看獎勵")):
        button = _button(ocr, label)
        if button is not None:
            return Step(kind, button)
    spins = _SPINS_LEFT.search(text)
    if spins is not None and spins.group(1) == "0":
        return Step(LEAVE)
    wheel = _button(ocr, "觀看廣告即可轉動輪盤")
    if wheel is not None:
        return Step(AD_UNLOCKS, wheel)

    if "連續簽到" in text:
        if "簽到成功" in text:
            return Step(LEAVE)
        # Icon label, title and button all read 簽到; the button is lowest.
        buttons = [l for l in ocr.lines if _loose(l) == "簽到" and l.center[1] > ocr.height * 0.7]
        return Step(CLAIM, max(buttons, key=lambda l: l.center[1])) if buttons else None

    if "收集營養品" in text:
        fertilizer = _fertilizer(ocr)
        return Step(PRESS, fertilizer) if fertilizer else _ad_row(ocr, "觀看30秒廣告")

    if "獲取額外水分" in text:
        # The sheet's title reads 收水 too, at the left.
        for line in ocr.lines:
            if _loose(line) == "收水" and line.center[0] > ocr.width * RIGHT_SIDE:
                return Step(CLAIM, line)
        if not base_taken:
            for line in ocr.lines:
                match = _BASE_WATER.fullmatch(normalize(line.text).replace("·", "."))
                if match and float(match.group(1)) >= 1.0:
                    return Step(CLAIM_BASE, line)
        return _ad_row(ocr, "觀看廣告領取水")

    # The turning wheel hides its own button: only its segments tell it from the page.
    if "優質補充" in text:
        return None
    return Step(HOME) if "目前飲水量" in text and "喝水5次" in text else None


def water(ocr: OcrResult) -> int | None:
    """Water in grams on the plant page, or None when it cannot be read."""
    match = _WATER.search(normalize_loose(ocr.text))
    return int(match.group(1)) if match else None


def progress(ocr: OcrResult) -> str:
    """The counters on screen ("(3/10)", "剩下 1 次"): they move when a step worked."""
    return ",".join(_PROGRESS.findall(normalize(ocr.text)))


def icon(ocr: OcrResult, label: str) -> OcrLine | None:
    """A label on the plant page itself; the topmost, as sheets repeat some below."""
    return min((l for l in ocr.lines if _loose(l) == label), key=lambda l: l.center[1], default=None)


def surprise_amount(ocr: OcrResult) -> str | None:
    """The amount on the 驚喜獎勵 icon ("30g" = choose a gift, "300g" = chosen)."""
    label = icon(ocr, "驚喜獎勵")
    if label is None:
        return None
    amounts = [
        l for l in ocr.lines
        if _GRAMS.fullmatch(_loose(l)) and l.center[0] < ocr.width * 0.25
        and 0 < label.center[1] - l.center[1] < ocr.height * 0.13
    ]
    return _loose(max(amounts, key=lambda l: l.center[1])) if amounts else None


def entry(ocr: OcrResult) -> OcrLine | None:
    """培育植物's own 領取 on the 福利 page (OCR may read its coin as "0領取").

    The cards above it (邊玩邊賺, 好友邀請接力) have one too, which open games
    and invitations.
    """
    title = _exact(ocr, "培育植物")
    if title is None:
        return None
    return min(
        (l for l in ocr.lines
         if _loose(l).endswith("領取") and len(_loose(l)) <= 4
         and 0 < l.center[1] - title.center[1] < ocr.height * 0.2),
        key=lambda l: l.center[1],
        default=None,
    )


def _ad_row(ocr: OcrResult, title: str) -> Step | None:
    """The ad task's row: 立即前往 starts the ad, 明天可用 means used up, and a
    claim label follows the ad. None for any other label: an unknown one is not
    "finished"."""
    row = next((l for l in ocr.lines if _loose(l).endswith(title)), None)
    if row is None:
        return None
    y = row.center[1]
    buttons = [
        l for l in ocr.lines
        if l.center[0] > ocr.width * RIGHT_SIDE and abs(l.center[1] - y) < ocr.height * 0.04
        and (_loose(l) in CLAIM_LABELS or _loose(l) in ("明天可用", "立即前往"))
    ]
    if not buttons:
        return None
    button = min(buttons, key=lambda l: abs(l.center[1] - y))
    label = _loose(button)
    if label == "明天可用":
        return Step(LEAVE)
    return Step(AD_UNLOCKS if label == "立即前往" else CLAIM, button)


def _fertilizer(ocr: OcrResult) -> OcrLine | None:
    """A fertilizer with some left ("剩下 1 次" under its name)."""
    for name in ("高級肥料", "般肥料"):  # OCR reads 一般 as "-般"
        label = next((l for l in ocr.lines if _loose(l).endswith(name)), None)
        if label is None:
            continue
        for line in ocr.lines:
            match = _LEFT_COUNT.fullmatch(_loose(line))
            if match and int(match.group(1)) > 0 and abs(line.center[0] - label.center[0]) < ocr.width * 0.1:
                return label
    return None


def _exact(ocr: OcrResult, label: str) -> OcrLine | None:
    return next((l for l in ocr.lines if _loose(l) == label), None)


def _button(ocr: OcrResult, label: str) -> OcrLine | None:
    """A button by its label; OCR may put its icon in front ("Q觀看廣告即可轉動輪盤")."""
    return next((l for l in ocr.lines if _loose(l).endswith(label) and len(_loose(l)) <= len(label) + 2), None)


def _below(ocr: OcrResult, anchor: str, ratio: float) -> OcrLine | None:
    """Where the unread button is: ``ratio`` of the height under the anchor text, centred."""
    line = next((l for l in ocr.lines if anchor in _loose(l)), None)
    if line is None:
        return None
    x, y = ocr.width // 2, line.center[1] + round(ocr.height * ratio)
    return OcrLine("(未讀到的按鈕)", Bounds(x - 60, y - 25, x + 60, y + 25))


def _loose(line: OcrLine) -> str:
    return normalize_loose(line.text)
