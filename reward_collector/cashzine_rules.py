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
# Phone 1.2.65: reading, Shorts and +600 run last, after +60 again; then one
# look-back pass over every step ("recheck", phone 1.2.66 / 1.2.80).
STEPS = ("checkin", "watch60", "lucky", "coins", "watch60_again", "reading", "shorts", "extra")
EXTRA_CARD_KINDS = ("reading", "shorts")
LONG_STEPS = frozenset({"reading", "shorts"})
RECHECK_STEP_SECONDS = 5 * 60.0
RECHECK_MAX_SECONDS = 15 * 60.0
CLOSE_GLYPHS = frozenset({"x", "×", "✕", "✖", "╳", "⨯", "✗", "✘"})


def recheck_cap(step: str, entered_in_main_run: bool, step_cap: float = RECHECK_STEP_SECONDS) -> float | None:
    """Look-back time cap for a step: a long step that never reached its reader /
    player in the main run gets its full time (None), else ``step_cap``."""
    return None if step in LONG_STEPS and not entered_in_main_run else step_cap


def recheck_time_cap_skips(step: str, entered_in_main_run: bool) -> bool:
    """Whether the look-back's overall cap may skip ``step``: a long step's first
    real try and the +600 claim still run."""
    return not (step in LONG_STEPS and not entered_in_main_run) and step != "extra"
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


# Windows OCR reads a capital I as l / 1 / | ("lnvite", 12-18: every Invite-page
# step - check-in, +60, reading, Shorts - was skipped). Folded on both sides,
# so words that matched before still match.
_I_FOLD = str.maketrans({"l": "i", "1": "i", "|": "i"})


def _fold(text: str) -> str:
    return loose(text).translate(_I_FOLD)


def exact(snapshot, word: str, area: Callable[[Bounds], bool] | None = None):
    """First line whose loose text equals ``word`` (and lies in ``area``)."""
    wanted = _fold(word)
    for line in _lines(snapshot):
        if _fold(line.text) == wanted and (area is None or area(line.bounds)):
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


def money_bag(snapshot) -> Target | None:
    """The money bag left of the "Cashzine" title on Home / Shorts: it opens
    Invite > Offer too (checked on the phone 12-18), a second way in when the
    Invite tab is not read. Needs the title and the bottom bar on screen."""
    w, h = _dims(snapshot)
    title = exact(snapshot, "Cashzine", lambda b: b.y2 <= h * 0.10)
    if title is None or not has_bottom_bar(snapshot):
        return None
    cx, cy = round(w * 0.08), title.center[1]
    half = round(w * 0.05)
    return Target(text="[money bag]", bounds=Bounds(cx - half, cy - half, cx + half, cy + half), score=80,
                  source="money_bag")


def top_tab(snapshot, name: str) -> Target | None:
    _, h = _dims(snapshot)
    line = exact(snapshot, name, lambda b: b.y2 <= h * 0.10)
    return _target(line, "top_tab") if line else None


_INVITE_PAGE_MARKERS = (
    "My Invitation Code", "Click to Invite", "Invitation Quality", "How to invite and earn",
    "Today's benefits", "Checked in for", "Earned by Reading", "Spin to win",
)


def on_invite_page(snapshot) -> bool:
    if is_watch_videos_dialog(snapshot):
        return True
    if top_tab(snapshot, "Offer") is None:
        return False
    if top_tab(snapshot, "Invitation") is not None:
        return True
    # Phone 1.2.75: something over the top left hid "Invitation"; Offer plus a
    # line only the Invite / Offer pages show is enough.
    text = _full(snapshot)
    return any(loose(marker) in text for marker in _INVITE_PAGE_MARKERS)


def is_own_screen(snapshot) -> bool:
    """is_own_page, or Cashzine's own page recognised by what it shows: after an
    ad closes the activity can still read AdActivity over the wheel (phone
    1.2.71: the wheel banner's download icon was taken for >> eleven times)."""
    foreground = snapshot.foreground
    if foreground is None or foreground.package != PACKAGE:
        return False
    if is_own_page(foreground.package, foreground.activity):
        return True
    return on_wheel(snapshot) or has_bottom_bar(snapshot) or on_invite_page(snapshot) or earn_panel(snapshot)


# Tapjoy promo popup over Invite / Offer, also at launch (phone 1.2.76).
_TAPJOY_PROMO_MARKERS = (
    "CLICK TO COMPLETE TASK", "COMPLETE TASK NOW", "By Complete Tapjoy",
    "Complete Tapjoy Game Tasks", "Cash-Out in just 1 step",
)


_TAPJOY_PROMO_PARTS = ("bycomplete", "gametasks", "cashout", "in1step", "clickto")


def tapjoy_promo(snapshot) -> bool:
    foreground = snapshot.foreground
    if foreground is not None and foreground.package and foreground.package != PACKAGE:
        return False
    text = _full(snapshot)
    if any(loose(marker) in text for marker in _TAPJOY_PROMO_MARKERS):
        return True
    # Windows OCR never read a whole marker (run_20261229_081939: 0 of 141 frames).
    return sum(part in text for part in _TAPJOY_PROMO_PARTS) >= 3


def tapjoy_promo_close(snapshot) -> Target | None:
    """The round X under the promo card (never the green button): a readable
    glyph, else 7.8% of the height below the green button, else 50% / 68.8%."""
    w, h = _dims(snapshot)
    if not tapjoy_promo(snapshot) or w <= 0 or h <= 0:
        return None
    for line in _lines(snapshot):
        cx, cy = line.center
        if line.text.strip().lower() in CLOSE_GLYPHS and w * 0.40 <= cx <= w * 0.60 and h * 0.60 <= cy <= h * 0.80:
            return _target(line, "tapjoy_close")
    cta = next(
        (line for line in _lines(snapshot) if "completetask" in loose(line.text) or "clicktocomplete" in loose(line.text)),
        None,
    )
    if cta is not None:
        cx = min(max(cta.center[0], int(w * 0.40)), int(w * 0.60))
        cy = int(cta.center[1] + h * 0.078)
    else:
        cx, cy = w // 2, int(h * 0.688)
    if cy >= h * 0.85:
        return None
    return Target(text="[X]", bounds=Bounds(cx - 40, cy - 40, cx + 40, cy + 40), score=60, source="tapjoy_close_fallback")


# The "+60" sheet over the Invite page (phone 1.2.69): after a +60 ad it stays
# up and hid the Invitation / Offer tabs, so later steps failed.
_WATCH_DIALOG_BALANCE = re.compile(r"My\s*balance\s*[:：]\s*([\d,]+)\s*coins?", re.IGNORECASE)


def is_watch_videos_dialog(snapshot) -> bool:
    text = _full(snapshot)
    if "watchvideostogetrewards" in text:
        return True
    return watch_videos_button(snapshot) is not None and "mybalance" in text


def watch_dialog_balance(snapshot) -> int | None:
    if not is_watch_videos_dialog(snapshot) and not more_video_dialog(snapshot):
        return None
    for line in _lines(snapshot):
        match = _WATCH_DIALOG_BALANCE.search(line.text)
        if match:
            return int(match.group(1).replace(",", ""))
    match = _WATCH_DIALOG_BALANCE.search(_raw(snapshot))
    return int(match.group(1).replace(",", "")) if match else None


def watch_dialog_close_button(snapshot) -> Target | None:
    if not is_watch_videos_dialog(snapshot):
        return None
    w, h = _dims(snapshot)
    for line in _lines(snapshot):
        raw = line.text.strip().lower()
        value = loose(line.text)
        cx, cy = line.center
        if (raw in CLOSE_GLYPHS or value in ("x", "close")) and cx >= w * 0.72 and h * 0.18 <= cy <= h * 0.42:
            return _target(line, "watch_dialog_close")
    if w <= 0 or h <= 0:
        return None
    cx, cy = int(w * 0.852), int(h * 0.273)
    return Target(text="[X]", bounds=Bounds(cx - 36, cy - 36, cx + 36, cy + 36), score=60, source="watch_dialog_close_fallback")


# "Watch another video to earn extra N coins / AD Claim rewards / Insist on
# exiting": shown after a tier's extra ad has paid (phone 1.2.70).
def more_video_dialog(snapshot) -> bool:
    text = _full(snapshot)
    if "watchanothervideo" in text:
        return True
    return "insistonexiting" in text and "claimrewards" in text


def more_video_claim(snapshot) -> Target | None:
    if not more_video_dialog(snapshot):
        return None
    _, h = _dims(snapshot)
    for line in _lines(snapshot):
        if loose(line.text).endswith("claimrewards") and h * 0.2 <= line.center[1] <= h * 0.85:
            return _target(line, "more_video_claim")
    return None


def more_video_exit(snapshot) -> Target | None:
    if not more_video_dialog(snapshot):
        return None
    line = exact(snapshot, "Insist on exiting")
    return _target(line, "more_video_exit") if line else None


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
        # The button's AD icon can be read as letters: "OaWatch videos + 60 coins".
        if re.match(r".{0,3}watchvideos\d", value) and h * 0.2 <= line.center[1] <= h * 0.85:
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
        # Not always 600: reading's became N/1200 (phone 1.2.82).
        if not match or int(match.group(2)) < EXTRA_MIN_TOTAL:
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
                "total": int(match.group(2)),
                "button": _target(button, "extra_card") if button else None,
                "row": [other.text for other in row],
            }
        )
    return cards


EXTRA_MIN_TOTAL = 100
OFFER_TIER_WINDOW = 450
OFFER_SECTION_WINDOW = 700


def _section_anchor(snapshot, kind: str):
    key = "extrarewardsbywatchingshorts" if kind == "shorts" else "extrarewardsbyreading"
    return next((line for line in _lines(snapshot) if key in loose(line.text)), None)


def offer_tier_claim(snapshot, kind: str) -> Target | None:
    """A ready "Claim" in the kind's tier row on the Offer page, leftmost first
    (phone 1.2.82: the shorts tiers sat there unclaimed all day)."""
    anchor = _section_anchor(snapshot, kind)
    if anchor is None:
        return None
    _, h = _dims(snapshot)
    found = [
        line for line in _lines(snapshot)
        if _fold(line.text) == _fold("claim")
        and line.bounds.y2 <= anchor.bounds.y1
        and anchor.bounds.y1 - line.bounds.y2 < OFFER_TIER_WINDOW
        and line.bounds.y1 > h * 0.10
        and line.bounds.y2 < h * 0.88
    ]
    return _target(min(found, key=lambda line: line.bounds.x1), f"offer_tier_{kind}") if found else None


def offer_tasks_complete(snapshot, kind: str) -> bool:
    anchor = _section_anchor(snapshot, kind)
    if anchor is None:
        return False
    return any(
        "todaystasksarecomplete" in loose(line.text)
        and line.bounds.y2 <= anchor.bounds.y1
        and anchor.bounds.y1 - line.bounds.y2 < OFFER_SECTION_WINDOW
        for line in _lines(snapshot)
    )


def shorts_extra_watch_now(snapshot) -> Target | None:
    """The shorts extra card's "Watch Now": the way into Shorts now that the
    section title has none (phone 1.2.82)."""
    anchor = _section_anchor(snapshot, "shorts")
    if anchor is None:
        return None
    _, h = _dims(snapshot)
    found = [
        line for line in _lines(snapshot)
        if _fold(line.text) == _fold("watchnow")
        and line.bounds.y1 >= anchor.bounds.y1
        and line.bounds.y1 - anchor.bounds.y2 < OFFER_TIER_WINDOW
        and line.bounds.y2 < h * 0.88
    ]
    return _target(min(found, key=lambda line: line.bounds.y1), "shorts_extra_watch") if found else None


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


# --------------------------------------------------------------- part 2 (S29)

LUCKY_SESSIONS = ((5, 10), (11, 15), (16, 19), (20, 24))  # [start, end) hours
RESULT_CLOSE = ("Try Again", "OK", "Collect", "Claim", "Got it", "Confirm", "Continue")


def lucky_session_open(hour: int) -> bool:
    return any(start <= hour < end for start, end in LUCKY_SESSIONS)


def lucky_entry(snapshot) -> Target | None:
    """The "Go get it now" button under "Spin to win Lucky Draw" (the title does nothing)."""
    _, h = _dims(snapshot)
    title = next(
        (
            line for line in _lines(snapshot)
            if "spintowinluckydraw" in loose(line.text) and line.bounds.y1 > h * 0.12 and line.bounds.y2 < h * 0.85
        ),
        None,
    )
    if title is None:
        return None
    buttons = [
        line for line in _lines(snapshot)
        if _fold(line.text) == _fold("gogetitnow")
        and title.bounds.y1 - 60 <= line.center[1] <= title.bounds.y2 + 320
        and line.bounds.y2 < h * 0.88
    ]
    if not buttons:
        return None
    best = min(buttons, key=lambda line: abs(line.center[1] - title.center[1]))
    return _target(best, "lucky_entry")


def on_wheel(snapshot) -> bool:
    text = _full(snapshot)
    return "spinningwheel" in text or "remainingchances" in text


_CHANCES = re.compile(r"Remaining\s*Chances\s*[:：]?\s*(\d{1,2})(?!\d)", re.IGNORECASE)


def remaining_chances(snapshot) -> int | None:
    lines = _lines(snapshot)
    for line in lines:
        text = line.text.replace("\n", " ")
        if "doubling" in text.casefold():
            continue
        match = _CHANCES.search(text)
        if match:
            return int(match.group(1))
    for label in lines:
        value = loose(label.text)
        if not value.startswith("remainingchances") or "doubling" in value:
            continue
        height = max(1, label.bounds.height)
        numbers = [
            line for line in lines
            if line is not label
            and abs(line.center[1] - label.center[1]) < height
            and line.bounds.x1 >= label.bounds.x2 - 5
            and line.text.strip().isdigit()
        ]
        if numbers:
            return int(min(numbers, key=lambda line: line.bounds.x1).text.strip())
    return None


_DOUBLING = re.compile(r"Doubling\s*[:：]?\s*(\d{1,2})(?!\d)", re.IGNORECASE)


def doubling_chances(snapshot) -> int | None:
    """"Remaining Chances for Doubling: N" on the wheel, None when not read
    (phone 1.2.71: six double ads watched for nothing at 0)."""
    lines = _lines(snapshot)
    for label in lines:
        raw = label.text.replace("\n", " ")
        if "doubling" not in raw.casefold():
            continue
        match = _DOUBLING.search(raw)
        if match:
            return int(match.group(1))
        height = max(1, label.bounds.height)
        numbers = [
            line for line in lines
            if line is not label and line.text.strip().isdigit()
            and abs(line.center[1] - label.center[1]) < height
            and line.bounds.x1 >= label.bounds.x1
        ]
        return int(min(numbers, key=lambda line: line.bounds.x1).text.strip()) if numbers else None
    return None


def go_button(snapshot) -> Target | None:
    w, h = _dims(snapshot)
    line = exact(snapshot, "GO", _cy_between(h, 0.25, 0.85))
    if line is not None:
        return _target(line, "go")
    for line in _lines(snapshot):
        cx, cy = line.center
        if loose(line.text) in ("g0", "6o", "go0") and w * 0.35 <= cx <= w * 0.65 and h * 0.35 <= cy <= h * 0.80:
            return _target(line, "go")
    return None


def go_button_fallback(snapshot) -> Target | None:
    if not on_wheel(snapshot):
        return None
    w, h = _dims(snapshot)
    chances = [
        line for line in _lines(snapshot)
        if loose(line.text).startswith("remainingchances") and line.bounds.y2 < h * 0.48
    ]
    events = [
        line for line in _lines(snapshot)
        if loose(line.text).startswith("eventdescription") and line.bounds.y1 > h * 0.70
    ]
    if chances and events:
        top = max(chances, key=lambda line: line.bounds.y2).bounds.y2
        bottom = min(events, key=lambda line: line.bounds.y1).bounds.y1
        y = (top + bottom) // 2
    else:
        y = int(h * 0.605)
    x = w // 2
    return Target(text="GO", bounds=Bounds(x - 40, y - 40, x + 40, y + 40), score=100, source="go_fallback")


def double_chance_close(snapshot) -> Target | None:
    """The X of "you have 1 chances to double the prize wheel reward / Double Now":
    a doubling chance was drawn, no coins (phone 2026-12-28: never closed, counted
    as nine wins). The next prize's own "Win double rewards" uses the chance."""
    text = _full(snapshot)
    if "doublenow" not in text and "chancestodouble" not in text:
        return None
    w, h = _dims(snapshot)
    cx, cy = int(w * 0.87), int(h * 0.328)
    return Target(text="[X]", bounds=Bounds(cx - 30, cy - 30, cx + 30, cy + 30), score=60, source="double_chance")


def wheel_between_sessions(snapshot) -> bool:
    return "fornextsession" in _full(snapshot)


def draw_result(snapshot) -> tuple[bool, bool, str, Target | None] | None:
    """(shown, won, text, close) of a lucky-draw result, None when none is shown."""
    chance = double_chance_close(snapshot)
    if chance is not None:
        return True, False, "double chance", chance
    if awarded(snapshot):
        amount = awarded_amount(snapshot)
        return True, True, f"+{amount} coins" if amount is not None else "Awarded", None
    text = _full(snapshot)
    raw = _raw(snapshot)
    empty = "giftpackageisempty" in text or "keeptrying" in text
    won = not empty and (
        any(word in text for word in ("congratulations", "youwon", "youhavewon"))
        or (_COINS.search(raw) is not None and "tryagain" not in text)
    )
    if not empty and not won and "tryagain" not in text:
        return None
    _, h = _dims(snapshot)
    close = None
    for word in RESULT_CLOSE:
        line = exact(snapshot, word, _cy_between(h, 0.2, 0.9))
        if line is not None:
            close = _target(line, "draw_close")
            break
    label = next(
        (
            line.text for line in _lines(snapshot)
            if any(word in loose(line.text) for word in ("giftpackage", "congratulations", "coins"))
        ),
        "",
    )
    return True, won, label, close


# reading


def read_now_button(snapshot) -> Target | None:
    _, h = _dims(snapshot)
    found = [
        line for line in _lines(snapshot)
        if _fold(line.text) == _fold("readnow") and line.bounds.y1 > h * 0.12 and line.bounds.y2 < h * 0.88
    ]
    return _target(min(found, key=lambda line: line.bounds.y1), "read_now") if found else None


def _three_columns(snapshot, title_line, min_len: int, source: str) -> list[Target]:
    w, h = _dims(snapshot)
    columns = ((w * 0.34, w * 0.68), (w * 0.68, w), (0, w * 0.34))  # middle, right, left
    result: list[Target] = []
    for left, right in columns:
        names = [
            line for line in _lines(snapshot)
            if left <= line.center[0] < right
            and line.bounds.y1 > title_line.bounds.y2 + h * 0.08
            and line.bounds.y2 < h * 0.86
            and len(loose(line.text)) >= min_len
            and not is_avoided(line.text)
        ]
        if not names:
            continue
        name = min(names, key=lambda line: line.bounds.y1)
        y = int(name.bounds.y1 - h * 0.05)
        if y <= title_line.bounds.y2:
            continue
        result.append(
            Target(text=name.text, bounds=Bounds(name.bounds.x1, y - 20, name.bounds.x2, y + 20), score=100, source=source)
        )
    return result


def book_cover_candidates(snapshot) -> list[Target]:
    title = next((line for line in _lines(snapshot) if _fold(line.text) == _fold("editorschoice")), None)
    if title is None:
        return []
    return _three_columns(snapshot, title, 4, "book_cover")


def start_reading_button(snapshot) -> Target | None:
    _, h = _dims(snapshot)
    for line in _lines(snapshot):
        if loose(line.text) in ("startreading", "continuereading", "readnow") and line.bounds.y1 > h * 0.5:
            return _target(line, "start_reading")
    return None


def is_reading_activity(activity: str | None) -> bool:
    value = activity or ""
    return "page.read." in value.casefold() or value.endswith("ReadActivity")


def _top_right(snapshot, line) -> bool:
    w, h = _dims(snapshot)
    return line.bounds.y2 <= h * 0.08 and line.center[0] >= w * 0.6


def reader_claim(snapshot) -> Target | None:
    for line in _lines(snapshot):
        if _fold(line.text) == _fold("claim") and _top_right(snapshot, line):
            return _target(line, "reader_claim")
    return None


def reader_counter(snapshot) -> str | None:
    for line in _lines(snapshot):
        text = line.text.strip()
        if text and _top_right(snapshot, line) and re.fullmatch(r"[0-9:s+]+", text):
            return text
    return None


def reader_coins(snapshot) -> int | None:
    w, h = _dims(snapshot)
    values = [
        int(line.text.strip().replace(",", ""))
        for line in _lines(snapshot)
        if line.bounds.y1 >= h * 0.035
        and line.bounds.y2 <= h * 0.12
        and line.center[0] >= w * 0.55
        and ":" not in line.text
        and "：" not in line.text
        and re.fullmatch(r"[0-9][0-9,]{0,6}", line.text.strip())
    ]
    return max(values) if values else None


def reader_plus(snapshot) -> int | None:
    w, h = _dims(snapshot)
    values = []
    for line in _lines(snapshot):
        match = re.match(r"^\+\s*(\d{1,4})$", line.text.strip())
        if match and line.bounds.y2 <= h * 0.25 and line.center[0] >= w * 0.45:
            values.append(int(match.group(1)))
    return max(values) if values else None


# shorts


def shorts_entry(snapshot) -> Target | None:
    _, h = _dims(snapshot)
    title = next(
        (
            line for line in _lines(snapshot)
            if _fold(line.text) == _fold("earnedbywatchingshorts") and line.bounds.y1 > h * 0.10 and line.bounds.y2 < h * 0.85
        ),
        None,
    )
    if title is None:
        return None
    buttons = [
        line for line in _lines(snapshot)
        if _fold(line.text) == _fold("watchnow")
        and title.bounds.y1 - 40 <= line.center[1] <= title.bounds.y2 + 260
        and line.bounds.y2 < h * 0.88
    ]
    if not buttons:
        return None
    return _target(min(buttons, key=lambda line: abs(line.center[1] - title.center[1])), "shorts_entry")


def shorts_play_candidates(snapshot) -> list[Target]:
    _, h = _dims(snapshot)
    result: list[Target] = []
    cont = exact(snapshot, "Continue", lambda b: b.y2 < h * 0.90)
    if cont is not None:
        result.append(_target(cont, "shorts_continue"))
    title = next((line for line in _lines(snapshot) if "hotdramarecommendations" in loose(line.text)), None)
    if title is not None:
        result.extend(_three_columns(snapshot, title, 3, "shorts_poster"))
    return result


def on_shorts_list(snapshot) -> bool:
    return has_bottom_bar(snapshot) and (
        "hotdramarecommendations" in _full(snapshot) or exact(snapshot, "Continue") is not None
    )


def shorts_claim(snapshot) -> Target | None:
    if on_shorts_list(snapshot):
        return None
    _, h = _dims(snapshot)
    for line in _lines(snapshot):
        if loose(line.text) in ("claim", "claimnow", "claimreward", "collect", "receive") and (
            line.bounds.y1 > h * 0.05 and line.bounds.y2 < h * 0.95
        ):
            return _target(line, "shorts_claim")
    return None


# tiered claim panel (reading and shorts)


def earn_panel(snapshot) -> bool:
    text = _full(snapshot)
    return "earncoinsdaily" in text or "earnedbywatchingshorts" in text


def tier_claim(snapshot) -> Target | None:
    _, h = _dims(snapshot)
    for line in _lines(snapshot):
        if _fold(line.text) == _fold("claim") and not _top_right(snapshot, line) and line.bounds.y1 > h * 0.3:
            return _target(line, "tier_claim")
    for line in _lines(snapshot):
        if _fold(line.text) == _fold("claimnow") and line.bounds.y1 > h * 0.3:
            return _target(line, "tier_claim")
    return None


def panel_all_claimed(snapshot) -> bool:
    if not earn_panel(snapshot) or tier_claim(snapshot) is not None:
        return False
    if re.search(r"toclaim(?!all)", _full(snapshot)):
        return False
    return len(_lines(snapshot)) >= 8


# --------------------------------------------------- home coins (S32)

COIN_MIN = 88
COIN_MAX = 204
COIN_BASE_WIDTH = 1220
COIN_MERGED_MAX = 2.5  # a merged blob is at most this many coins wide / tall
COIN_MERGED_DEPTH = 28.0  # px from the blob edge at the coin's centre (coins 31-33)
COIN_MERGED_DEPTH_MAX = 45.0  # thicker is a big solid shape, not a coin
COIN_TAP_RADIUS = 50


def find_coins(image_bgr) -> list[Bounds]:
    """Floating gold coins on the home page (phone rule, 2026-11-18: 8 coins, 0 false hits).

    Full-resolution image with a 9x9 closing (the phone samples every 4 px and
    uses 3x3, about the same 9 px). Scaled relative to 1220px width.
    """
    try:
        import cv2
        import numpy as np
    except ImportError:
        return []
    if image_bgr is None or getattr(image_bgr, "ndim", 0) != 3:
        return []
    h, w = image_bgr.shape[:2]
    scale = min(w, h) / COIN_BASE_WIDTH
    coin_min = max(16, round(COIN_MIN * scale))
    coin_max = max(coin_min + 1, round(COIN_MAX * scale))
    if h < coin_min or w < coin_min:
        return []
    hsv = cv2.cvtColor(image_bgr, cv2.COLOR_BGR2HSV)
    mask = cv2.inRange(hsv, (18, 120, 200), (35, 255, 255))
    kernel_size = max(3, round(9 * scale)) | 1
    mask = cv2.morphologyEx(mask, cv2.MORPH_CLOSE, np.ones((kernel_size, kernel_size), np.uint8))
    count, labels, stats, _ = cv2.connectedComponentsWithStats(mask, connectivity=4)
    coins: list[Bounds] = []
    merged: list[int] = []
    for index in range(1, count):
        x, y, bw, bh, area = (int(v) for v in stats[index])
        if not h * 0.08 <= y + bh / 2 <= h * 0.87:
            continue
        if not (coin_min <= bw <= coin_max and coin_min <= bh <= coin_max):
            if coin_min <= max(bw, bh) <= coin_max * COIN_MERGED_MAX:
                merged.append(index)
            continue
        if not 0.8 <= bw / bh <= 1.25 or area / float(bw * bh) <= 0.6:
            merged.append(index)
            continue
        # Solid coin: the middle third must be gold too (the hollow "0" of "$500" is a ring).
        cx1, cy1 = x + bw // 3, y + bh // 3
        middle = labels[cy1:y + 2 * bh // 3, cx1:x + 2 * bw // 3] == index
        if middle.size == 0 or middle.mean() < 0.5:
            continue
        coins.append(Bounds(x, y, x + bw, y + bh))
    if merged:
        # A coin over yellow cover lettering joins it into one odd-shaped blob
        # (12-18 "The lost Heiress": 155x188, fill 0.48, never tapped). The
        # coin is the thickest part: thin strokes reach 5-15 px from the edge,
        # a coin 31-33 px, the money-bag promo 14 (at 1220 px wide).
        dist = cv2.distanceTransform(mask, cv2.DIST_L2, 5)
        radius = round(COIN_TAP_RADIUS * scale)
        for index in merged:
            depth = np.where(labels == index, dist, 0)
            py, px = np.unravel_index(int(depth.argmax()), depth.shape)
            peak = depth[py, px]
            if not COIN_MERGED_DEPTH * scale <= peak <= COIN_MERGED_DEPTH_MAX * scale:
                continue
            if not h * 0.08 <= py <= h * 0.87:
                continue
            if any(b.x1 <= px <= b.x2 and b.y1 <= py <= b.y2 for b in coins):
                continue
            coins.append(Bounds(int(px) - radius, int(py) - radius, int(px) + radius, int(py) + radius))
    return sorted(coins, key=lambda b: b.center[1])


# ------------------------------------------- node tree as OCR lines (S33)


def lines_from_tree(tree, width: int, height: int):
    """A uiautomator tree as a snapshot-like object for the rules above.

    The reading page is FLAG_SECURE (black screenshot); node text still works.
    ``foreground`` / ``image`` are filled in by the caller.
    """
    from types import SimpleNamespace

    from .ocr import OcrLine

    lines = []
    for node in getattr(tree, "nodes", []) or []:
        label = (node.label or "").strip()
        if not label or node.bounds.area == 0:
            continue
        lines.append(OcrLine(text=label, bounds=node.bounds))
    text = "\n".join(line.text for line in lines)
    return SimpleNamespace(
        ocr=SimpleNamespace(lines=lines, width=width, height=height, text=text),
        foreground=None,
        image=None,
        text=text,
    )
