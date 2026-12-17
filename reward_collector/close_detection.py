from __future__ import annotations

import re
import unicodedata
from dataclasses import dataclass

from .ui import Bounds, normalize_loose

# Ported from app/src/main/java/com/rewardadguard/app/detector/CloseButtonDetector.kt.
STRONG_TEXT = {
    "close",
    "close ad",
    "closead",
    "dismiss",
    "skip",
    "skip ad",
    "skipad",
    "關閉",
    "关闭",
    "跳過",
    "跳过",
    "略過",
    "略过",
    "取消",
    "不感兴趣",
    "關閉廣告",
    "关闭广告",
}

SYMBOL_TEXT = {"x", "×", "✕", "✖", "╳", "⨯", "✗", "✘"}
WEAK_TEXT_TOKENS = ("close", "dismiss", "skip", "cancel", "exit")
VIEW_ID_HINTS = (
    "close",
    "dismiss",
    "skip",
    "ad_close",
    "adclose",
    "btn_close",
    "iv_close",
    "image_close",
    "close_btn",
    "closebutton",
    "ad_skip",
    "skip_view",
)
STORE_CTA_TEXT = {
    "install",
    "install now",
    "download",
    "download now",
    "get it on",
    "get it on google play",
    "google play",
    "goog play",
    "skip to goog",
    "skip to google",
    "googleplay",
    "play store",
    "playstore",
    "app store",
    "appstore",
    "learn more",
    "shop now",
    "buy now",
    "visit site",
    "visit website",
    "open in app",
    "下載",
    "下载",
    "立即下載",
    "立即下载",
    "安裝",
    "安装",
    "立即安裝",
    "立即安装",
    "前往",
    "立即前往",
    "前往商店",
    "購買",
    "购买",
    "了解更多",
    "取得",
    "領取",
    "獲取",
    "获取",
    "免費取得",
}
STORE_CTA_ID_HINTS = (
    "cta",
    "install",
    "download",
    "google_play",
    "playstore",
    "play_store",
    "get_it_on",
    "learn_more",
    "shop_now",
    "buy_now",
    "visit_site",
)
CLOSE_CLASSES = {
    "android.widget.ImageButton",
    "android.widget.ImageView",
    "android.widget.Button",
    "android.widget.TextView",
    "androidx.appcompat.widget.AppCompatImageButton",
    "androidx.appcompat.widget.AppCompatImageView",
}
MATCH_THRESHOLD = 45


@dataclass(frozen=True)
class CloseScore:
    matched: bool
    score: int
    method: str


_CJK = "　-〿㐀-鿿豈-﫿＀-￯"
_CJK_GAP = re.compile(rf"(?<=[{_CJK}])\s+(?=[{_CJK}])")


def _normalized(value: str) -> str:
    # Windows OCR separates every CJK character with a space ("關 閉"); join those
    # so the keyword tables match, but keep spaces between Latin words ("skip ad").
    value = re.sub(r"\s+", " ", (value or "").strip())
    return _CJK_GAP.sub("", value).casefold()


def _is_store_cta(text: str, desc: str, view_id: str) -> bool:
    for value in (text, desc):
        if value and any(term in value for term in STORE_CTA_TEXT):
            return True
    return any(term in view_id for term in STORE_CTA_ID_HINTS)


def score_close(
    text: str,
    content_desc: str = "",
    view_id: str = "",
    class_name: str = "",
    bounds: Bounds | None = None,
    screen_width: int = 1080,
    screen_height: int = 2400,
) -> CloseScore:
    if bounds is None or bounds.width <= 0 or bounds.height <= 0:
        return CloseScore(False, 0, "ZERO_BOUNDS")

    text_value = (text or "").strip()
    desc_value = (content_desc or "").strip()
    normalized_text = _normalized(text_value)
    normalized_desc = _normalized(desc_value)
    normalized_id = (view_id or "").casefold()

    if _is_store_cta(normalized_text, normalized_desc, normalized_id):
        return CloseScore(False, 0, "REJECTED_CTA")

    score = 0
    method = "NONE"

    sym_text = unicodedata.normalize("NFKC", text_value).casefold()
    sym_desc = unicodedata.normalize("NFKC", desc_value).casefold()
    if sym_text in SYMBOL_TEXT or sym_desc in SYMBOL_TEXT:
        score += 60
        method = "SYMBOL_TEXT"

    if normalized_text in STRONG_TEXT:
        score += 55
        if method == "NONE":
            method = "TEXT_KEYWORD"
    if normalized_desc in STRONG_TEXT:
        score += 55
        if method == "NONE":
            method = "DESCRIPTION_KEYWORD"

    weak_hit = any(token in normalized_text or token in normalized_desc for token in WEAK_TEXT_TOKENS)
    if weak_hit and method == "NONE":
        score += 25
        method = "TEXT_HINT"

    if any(hint in normalized_id for hint in VIEW_ID_HINTS):
        score += 40
        if method == "NONE":
            method = "VIEW_ID"

    corner = _corner_score(bounds, screen_width, screen_height)
    if corner > 0:
        score += corner
        if method == "NONE":
            method = "CORNER_GEOMETRY"

    # An "x" read in the middle of an ad is usually a letter or logo (e.g. OKX), not
    # a close control; symbols must sit at the edge like close words do.
    if method in ("SYMBOL_TEXT", "TEXT_KEYWORD", "DESCRIPTION_KEYWORD", "TEXT_HINT", "VIEW_ID") and not _edge_zone(
        bounds, screen_width, screen_height
    ):
        return CloseScore(False, score, "REJECTED_NOT_EDGE")

    if class_name in CLOSE_CLASSES:
        score += 5

    if bounds.area > (screen_width * screen_height) // 6:
        score -= 25

    matched = score >= MATCH_THRESHOLD
    return CloseScore(matched, score, method if matched else f"REJECTED_SCORE_{score}")


def close_token(text: str, desc: str = "") -> bool:
    """The ad-specific literal [close] token, exact only."""
    for value in (text, desc):
        normalized = _normalized(value)
        if normalized in ("[close]", "［close］"):
            return True
    return False


def is_store_cta(text: str, desc: str = "", view_id: str = "") -> bool:
    return _is_store_cta(_normalized(text), _normalized(desc), (view_id or "").casefold())


def is_edge_position(bounds: Bounds, screen_width: int, screen_height: int) -> bool:
    return _edge_zone(bounds, screen_width, screen_height)


def _edge_zone(bounds: Bounds, screen_width: int, screen_height: int) -> bool:
    cx, cy = bounds.center
    return (
        cx < screen_width // 4
        or cx > screen_width * 3 // 4
        or cy < screen_height // 3
        or cy > screen_height * 2 // 3
    )


def _corner_score(bounds: Bounds, screen_width: int, screen_height: int) -> int:
    cx, cy = bounds.center
    horizontal_edge = cx < screen_width // 4 or cx > screen_width * 3 // 4
    vertical_edge = cy < screen_height // 3 or cy > screen_height * 2 // 3
    small = bounds.width <= screen_width // 6 and bounds.height <= screen_height // 12
    score = 0
    if horizontal_edge:
        score += 12
    if vertical_edge:
        score += 8
    if small:
        score += 10
    return score
