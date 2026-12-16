"""CASHZINE screen rules (phone CashzineRules; pure functions, no taps).

CASHZINE (com.sky.sea.cashzine, English UI). The phone flow: check-in ->
hourly +60 -> lucky draw -> home coins -> reading -> shorts -> +600 x2 -> +60
again. Every function takes a snapshot with ``.ocr.lines`` / ``.ocr.width`` /
``.ocr.height`` / ``.foreground`` and only reads it.
"""
from __future__ import annotations

import re
from typing import Callable

from .screen import Target
from .ui import Bounds, normalize_loose

PACKAGE = "com.sky.sea.cashzine"
CHROME_TERMS = ("Home", "Shorts", "Invite", "Follow")  # "Me" is inside "home"
AVOID_TERMS = (
    "Download", "Install", "foodpanda", "PhilMoney", "OKX", "Tapjoy", "Adjoe",
    "Invite friends", "Click to Invite", "Invite Now", "Copy", "Go get it now",
    "Win Win Wit", "quiz", "Coin Redemption", "Novelah", "Readward", "FunDrama",
)
STEPS = ("checkin", "watch60", "lucky", "coins", "reading", "shorts", "extra", "watch60_again")
READING_DAILY_CAP = 1000
SHORTS_DAILY_CAP = 900
WATCH_COOLDOWN = 3600.0


def loose(text: str) -> str:
    return normalize_loose(text or "").casefold()


def _dims(snapshot) -> tuple[int, int]:
    return snapshot.ocr.width, snapshot.ocr.height


def _lines(snapshot):
    return list(snapshot.ocr.lines)


def _full(snapshot) -> str:
    return loose(" ".join(line.text for line in _lines(snapshot)))


def _raw(snapshot) -> str:
    return " ".join(line.text for line in _lines(snapshot))


def _target(line, source: str) -> Target:
    return Target(text=line.text, bounds=line.bounds, score=100, source=source)


def exact(snapshot, word: str, area: Callable[[Bounds], bool] | None = None):
    """First line whose loose text equals ``word`` (and lies in ``area``)."""
    wanted = loose(word)
    for line in _lines(snapshot):
        if loose(line.text) == wanted and (area is None or area(line.bounds)):
            return line
    return None


def _cy_between(h: int, low: float, high: float) -> Callable[[Bounds], bool]:
    return lambda b: h * low <= b.center[1] <= h * high


# --------------------------------------------------------------- part 1 (S28)


def is_own_page(package: str | None, activity: str | None) -> bool:
    """CASHZINE's own screens (ad SDK activities are not)."""
    return package == PACKAGE and (activity or "").startswith("com.novelah.")


def is_avoided(text: str) -> bool:
    value = loose(text)
    return any(loose(term) in value for term in AVOID_TERMS)


def bottom_tab(snapshot, name: str) -> Target | None:
    _, h = _dims(snapshot)
    line = exact(snapshot, name, lambda b: b.y1 >= h * 0.88)
    return _target(line, "bottom_tab") if line else None


def has_bottom_bar(snapshot) -> bool:
    return sum(1 for name in CHROME_TERMS if bottom_tab(snapshot, name) is not None) >= 2


def top_tab(snapshot, name: str) -> Target | None:
    _, h = _dims(snapshot)
    line = exact(snapshot, name, lambda b: b.y2 <= h * 0.10)
    return _target(line, "top_tab") if line else None


def on_invite_page(snapshot) -> bool:
    return top_tab(snapshot, "Invitation") is not None and top_tab(snapshot, "Offer") is not None


def on_offer_page(snapshot) -> bool:
    if not on_invite_page(snapshot):
        return False
    text = _full(snapshot)
    return any(word in text for word in ("todaysbenefits", "checkedinfor", "earnedbyreading"))


_PLUS = re.compile(r"^\+\s*(\d{1,3})$")
_CLOCK = re.compile(r"^(\d{1,2})\s*[:：]\s*(\d{2})(?:\s*[:：]\s*(\d{2}))?$")


def watch_state(snapshot) -> tuple[str, Target | None, float]:
    """Hourly "+60" button top right: ready / cooldown (seconds) / unknown."""
    w, h = _dims(snapshot)
    for line in _lines(snapshot):
        if line.bounds.y2 > h * 0.10 or line.center[0] < w * 0.7:
            continue
        text = line.text.strip()
        if _PLUS.match(text):
            return "ready", _target(line, "watch60"), 0.0
        clock = _CLOCK.match(text)
        if clock:
            a, b, c = clock.groups()
            seconds = int(a) * 3600 + int(b) * 60 + int(c) if c is not None else int(a) * 60 + int(b)
            return "cooldown", None, float(seconds)
    return "unknown", None, 0.0


def watch_videos_button(snapshot) -> Target | None:
    _, h = _dims(snapshot)
    for line in _lines(snapshot):
        value = loose(line.text)
        if value.startswith("watchvideos") and re.search(r"\d", value) and h * 0.2 <= line.center[1] <= h * 0.85:
            return _target(line, "watch_videos")
    return None


def video_unavailable(snapshot) -> Target | None:
    text = _full(snapshot)
    if "videoisnotavailable" not in text and "numberofvideosislimited" not in text:
        return None
    for word in ("Confirm", "OK"):
        line = exact(snapshot, word)
        if line is not None:
            return _target(line, "no_video_confirm")
    return Target(text="[back]", bounds=Bounds(0, 0, 0, 0), score=0, source="no_video_back")


def check_in(snapshot) -> tuple[str, Target | None]:
    _, h = _dims(snapshot)
    text = _full(snapshot)
    if "receiveanother" in text and "tomorrow" in text:
        return "done", None
    for line in _lines(snapshot):
        if loose(line.text) in ("checkin", "adcheckin") and line.bounds.y1 > h * 0.08:
            return "ready", _target(line, "checkin")
    return "not_found", None


def awarded(snapshot) -> bool:
    return any(loose(line.text).startswith("awarded") for line in _lines(snapshot))


_COINS = re.compile(r"\+\s*(\d{1,5})\s*coins?", re.IGNORECASE)


def awarded_amount(snapshot) -> int | None:
    if not awarded(snapshot):
        return None
    match = _COINS.search(_raw(snapshot))
    return int(match.group(1)) if match else None


def double_button(snapshot) -> Target | None:
    for line in _lines(snapshot):
        value = loose(line.text)
        if "windoublerewards" in value or "doublerewards" in value:
            return _target(line, "double")
    return None


def ok_button(snapshot) -> Target | None:
    _, h = _dims(snapshot)
    line = exact(snapshot, "OK", _cy_between(h, 0.25, 0.85))
    return _target(line, "ok") if line else None


def extra_ad_offer(snapshot) -> Target | None:
    """The "Win +N coins" / "Watch videos" offer on an Awarded dialog."""
    if not awarded(snapshot):
        return None
    _, h = _dims(snapshot)
    for line in _lines(snapshot):
        value = loose(line.text)
        offer = (value.startswith("win") and value.endswith("coins")) or value.startswith("watchvideos") or (
            "doublerewards" in value
        )
        if offer and h * 0.2 <= line.center[1] <= h * 0.85:
            return _target(line, "extra_ad_offer")
    return None


_PROGRESS = re.compile(r"^(\d{1,4})\s*/\s*(\d{2,4})$")


def extra_cards(snapshot) -> list[dict]:
    """The "+600" cards (``N/600`` progress) of reading and shorts."""
    _, h = _dims(snapshot)
    lines = _lines(snapshot)
    cards: list[dict] = []
    for line in lines:
        match = _PROGRESS.match(line.text.strip())
        if not match or int(match.group(2)) != 600:
            continue
        if line.bounds.y1 < h * 0.10 or line.bounds.y2 > h * 0.88:
            continue
        above = [
            other for other in lines
            if other is not line
            and other.bounds.y2 <= line.bounds.y1 + 10
            and line.bounds.y1 - other.bounds.y2 < 420
        ]
        above_text = loose(" ".join(other.text for other in above))
        if "reading" in above_text:
            kind = "reading"
        elif "shorts" in above_text:
            kind = "shorts"
        else:
            continue
        row = [other for other in lines if abs(other.center[1] - line.center[1]) < 90]
        buttons = [
            other for other in row
            if other is not line
            and other.bounds.x1 >= line.bounds.x2
            and loose(other.text) not in ("readnow", "watchnow", "gogetitnow")
            and re.search(r"[A-Za-z]", other.text)
        ]
        button = max(buttons, key=lambda other: other.center[0]) if buttons else None
        cards.append(
            {
                "kind": kind,
                "saved": int(match.group(1)),
                "total": 600,
                "button": _target(button, "extra_card") if button else None,
                "row": [other.text for other in row],
            }
        )
    return cards


def play_mini_card(snapshot) -> Bounds | None:
    """A Google Play install card laid over an in-app ad (12-04 phone log)."""
    foreground = snapshot.foreground
    if foreground.package != PACKAGE or is_own_page(foreground.package, foreground.activity):
        return None
    play = [line for line in _lines(snapshot) if "googleplay" in loose(line.text)]
    install = [line for line in _lines(snapshot) if "安裝" in loose(line.text) or "install" in loose(line.text)]
    if not play or not install:
        return None
    boxes = [line.bounds for line in play + install]
    return Bounds(
        min(b.x1 for b in boxes), min(b.y1 for b in boxes), max(b.x2 for b in boxes), max(b.y2 for b in boxes)
    )


def mini_card_close_regions(card: Bounds, w: int, h: int) -> list[tuple[int, int, int, int]]:
    """Where to look for the card's ✕: its top right, then the screen's top left."""

    def clip(x1, y1, x2, y2):
        return (max(0, x1), max(0, y1), min(w, x2), min(h, y2))

    return [
        clip(card.x2 - 220, card.y1 - 180, min(w, card.x2 + 60), card.y1 + 60),
        clip(0, 0, int(w * 0.15), int(h * 0.12)),
    ]
