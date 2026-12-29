"""Ad rules ported from the phone guard (CollectorRules / AdStuck, 1.2.64).

Pure functions on a Snapshot so they can be unit tested without a phone.
"""
from __future__ import annotations

import re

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

# Pangle's "換個新廣告 / ...要看看新推薦嗎？ 保持當前 / 看看新的" over its own ad:
# the countdown stands still under it (phone 2026-12-29: 6 of 11 stuck ads).
SWITCH_AD_PROMPTS = ("換個新廣告", "换个新广告", "要看看新推薦", "要看看新推荐")
SWITCH_AD_BUTTON = "看看新的"


def find_keep_watching(snapshot: Snapshot) -> Target | None:
    """The 继续观看 button of a "close and lose the reward?" prompt, else None."""
    text = normalize_loose(snapshot.text)
    if any(prompt in text for prompt in SWITCH_AD_PROMPTS):
        for line in snapshot.ocr.lines:
            if normalize_loose(line.text) == SWITCH_AD_BUTTON:
                return Target(text=line.text, bounds=line.bounds, score=100, source="switch_ad")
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


# With no X after the grace, "» Skip to Google Play" is tapped (at most twice
# per ad): the store opens, Back returns to the ad and its X shows (phone
# 1.2.69 / 1.2.90). Google Play's own install sheet laid over the end card is
# dismissed by a tap outside it first; that is not a Skip tap.
MAX_PLAY_ENDCARD_TAPS = 2
MAX_PLAY_SHEET_DISMISSALS = 2
_PLAY_SHEET_INSTALL = ("Install", "安裝", "安装")
_PLAY_SHEET_STATS = ("reviews", "Downloads", "則評論", "条评价", "次下載", "次下载")


def find_play_endcard_button(snapshot: Snapshot, width: int, height: int):
    """The "Skip to Google Play" line of an InMobi end card, or None."""
    for line in snapshot.ocr.lines:
        if "skiptogoog" not in normalize_loose(line.text):
            continue
        box = line.bounds
        if box.width > 0 and box.height > 0 and box.x2 <= width and box.y2 <= height and box.area <= width * height * 0.15:
            return line
    return None


def has_play_install_sheet(snapshot: Snapshot) -> bool:
    loose = normalize_loose(snapshot.text)
    return any(normalize_loose(w) in loose for w in _PLAY_SHEET_INSTALL) and any(
        normalize_loose(w) in loose for w in _PLAY_SHEET_STATS
    )


# Google's "回答問題以獲得獎勵" survey in place of a rewarded video (phone 1.2.74):
# never answered; its own 略過 / Skip is tapped, else Back after a few frames.
_SURVEY_PROMPTS = (
    "回答問題以獲得獎勵", "回答问题以获得奖励", "回答問題即可獲得獎勵", "問卷調查", "问卷调查",
    "answer a question to get", "answer questions to get", "answer a question to earn", "survey",
)
_SURVEY_SKIP_BUTTONS = frozenset(
    normalize_loose(w)
    for w in ("略過", "略过", "跳過", "跳过", "略過問卷", "跳過問卷", "略過問卷調查", "skip", "skip survey")
)
MAX_SURVEY_SKIPS = 2
MAX_SURVEY_BACKS = 2
SURVEY_BACK_EVERY = 6


def is_ad_survey(snapshot: Snapshot) -> bool:
    loose = normalize_loose(snapshot.text)
    return any(normalize_loose(p) in loose for p in _SURVEY_PROMPTS)


def find_survey_skip(snapshot: Snapshot, width: int, height: int):
    if not is_ad_survey(snapshot):
        return None
    for line in snapshot.ocr.lines:
        box = line.bounds
        if normalize_loose(line.text) in _SURVEY_SKIP_BUTTONS and 0 < box.area <= width * height * 0.02:
            return line
    return None


# Moloco ads average 107 s and reach 138 s (phone 1.2.69): give them 150 s.
MOLOCO_AD_TIMEOUT = 150.0
# Meta's own controls (▶| next, X) sit in a thin bar at the top of the remote
# ad; below it, after ~13 s, is the advertiser's web page whose translate
# banner ⊗ / 「是」 were taken for the X (phone 1.2.78, LINE 散步趣 12-10).
REMOTE_CONTROL_BAND = 0.10


def in_remote_control_band(center_y: int, height: int) -> bool:
    return height > 0 and center_y <= height * REMOTE_CONTROL_BAND


# Mintegral's grey no-fill placeholder: "In-Stream Video" / "Click now for
# details" and no reward countdown, paying nothing (phone BITWALK 2026-11-25:
# 16 of 22 Mintegral ads). Leave after this long; stop the app after
# MAX_CONSECUTIVE_NO_FILL in a row.
MINTEGRAL_PLACEHOLDER_WAIT = 5.0
MAX_CONSECUTIVE_NO_FILL = 3
_MINTEGRAL_PLACEHOLDER_MARKERS = ("instreamvideo", "clicknowfordetails")
_MINTEGRAL_SECONDS_LEFT = re.compile(r"\d{1,2}\s*(?:s|sec|秒)\s*(?:left|後)", re.IGNORECASE)


def has_mintegral_reward_countdown(snapshot: Snapshot) -> bool:
    """ "12s left to be rewarded": a real video, so a later end card is not a placeholder."""
    return "lefttoberewarded" in normalize_loose(snapshot.text) or bool(
        _MINTEGRAL_SECONDS_LEFT.search(snapshot.text)
    )


def is_mintegral_placeholder(snapshot: Snapshot, saw_reward_countdown: bool, has_countdown: bool) -> bool:
    if saw_reward_countdown or has_countdown:
        return False
    if "com.mbridge.msdk" not in (snapshot.foreground.activity or "").lower():
        return False
    loose = normalize_loose(snapshot.text)
    if not any(marker in loose for marker in _MINTEGRAL_PLACEHOLDER_MARKERS):
        return False
    return not has_mintegral_reward_countdown(snapshot)


# An ad with no countdown, nothing to tap and no change for this long is stuck
# (phone AdStuck, 2026-11-13: a playable held BITWALK 9 minutes). Video motion
# counts as progress only during the first MOTION_PROGRESS_MAX seconds, so an
# endless animated playable is still left in the end.
NO_PROGRESS_SECONDS = 60.0
MOTION_PROGRESS_MAX = 90.0
_SIG_GRID = 12


def is_stuck(ad_seen: bool, elapsed: float, min_watch: float, since_progress: float) -> bool:
    return ad_seen and elapsed >= min_watch and since_progress >= NO_PROGRESS_SECONDS


def screen_signature(image_path) -> tuple[int, ...] | None:
    """A coarse 12x12 grey thumbnail of the screenshot, or None if unreadable."""
    try:
        from PIL import Image

        with Image.open(image_path) as image:
            gray = image.convert("L")
            width, height = gray.size
            if width <= 0 or height <= 0:
                return None
            return tuple(
                gray.getpixel(
                    (
                        min(width - 1, int(((i % _SIG_GRID) + 0.5) * width / _SIG_GRID)),
                        min(height - 1, int(((i // _SIG_GRID) + 0.5) * height / _SIG_GRID)),
                    )
                )
                for i in range(_SIG_GRID * _SIG_GRID)
            )
    except (OSError, ValueError, ImportError):
        return None


# A black ad with nothing to press (Fyber, or Moloco with only its download bar):
# 8 of the 9 stuck ads of 2026-12-26 were like this, 60-150 s lost each. A
# loading video goes black for a few seconds only (phone AdStuck.isBlank).
BLANK_AD_SECONDS = 25.0
BLANK_MAX_LINES = 6


def is_blank(signature: tuple[int, ...] | None) -> bool:
    """At least 90% of the screen is black."""
    return bool(signature) and sum(1 for v in signature if v < 24) * 10 >= len(signature) * 9


def image_moved(previous: tuple[int, ...] | None, current: tuple[int, ...] | None) -> bool:
    """A fair part of the screen changed (a playing video); a blinking cursor is not enough."""
    if previous is None or current is None or len(previous) != len(current):
        return False
    changed = sum(1 for a, b in zip(previous, current) if abs(a - b) > 24)
    return changed >= len(previous) // 10


# Meta Audience Network can draw its ad inside the Facebook app: the window in
# front is com.facebook.katana / com.facebook.ads.*RemoteActivity. It is this
# run's ad, not a redirect (phone RemoteAdHost, BITWALK 2026-11-25). Only the
# ad activity counts; Facebook's own screens stay the user's app.
_REMOTE_AD_HOSTS = frozenset({"com.facebook.katana", "com.facebook.lite", "com.facebook.orca"})
REMOTE_AD_HOSTS = _REMOTE_AD_HOSTS
_REMOTE_AD_ACTIVITY_PREFIX = "com.facebook.ads."


def is_remote_ad_surface(package: str | None, activity: str | None) -> bool:
    return (package or "").strip() in _REMOTE_AD_HOSTS and (activity or "").strip().startswith(
        _REMOTE_AD_ACTIVITY_PREFIX
    )
