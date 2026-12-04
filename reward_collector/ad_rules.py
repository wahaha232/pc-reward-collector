"""Ad rules ported from the phone guard (CollectorRules / AdStuck, 1.2.64).

Pure functions on a Snapshot so they can be unit tested without a phone.
"""
from __future__ import annotations

from .screen import Snapshot, Target
from .ui import normalize_loose

# "确认关闭？…不会获得任何奖励" with 确认关闭 / 继续观看: an X tapped too early.
# Nothing moves until one is pressed (phone 2026-12-03: held 27 minutes).
KEEP_WATCHING_PROMPTS = (
    "确认关闭", "確認關閉", "不会获得任何奖励", "不會獲得任何獎勵", "将不会获得", "將不會獲得",
    "放弃奖励", "放棄獎勵", "lose the reward", "lose your reward",
)
KEEP_WATCHING_BUTTONS = frozenset(
    normalize_loose(term)
    for term in (
        "继续观看", "繼續觀看", "继续观看视频", "繼續觀看影片", "继续", "繼續",
        "resume video", "keep watching", "continue watching",
    )
)
MAX_KEEP_WATCH_TAPS = 3


def find_keep_watching(snapshot: Snapshot) -> Target | None:
    """The 继续观看 button of a "close and lose the reward?" prompt, else None."""
    text = normalize_loose(snapshot.text)
    if not any(normalize_loose(prompt) in text for prompt in KEEP_WATCHING_PROMPTS):
        return None
    for line in snapshot.ocr.lines:
        if normalize_loose(line.text) in KEEP_WATCHING_BUTTONS:
            return Target(text=line.text, bounds=line.bounds, score=100, source="keep_watching")
    return None


# Only "Skip to Google Play" is left: give an X this long, then leave instead
# of waiting two minutes for nothing (phone 2026-11-14 10:41).
PLAY_ENDCARD_GRACE = 8.0


def is_play_store_endcard(snapshot: Snapshot) -> bool:
    return "skiptogoog" in normalize_loose(snapshot.text)
