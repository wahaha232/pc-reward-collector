from __future__ import annotations

import unicodedata

from .close_detection import is_store_cta
from .ui import normalize_loose

# Labels that advance a multi-ad sequence. The Android guard handles the literal
# [>>] / [->] tokens; real ad SDKs also render "NEXT AD ->" in plain text.
NEXT_EXACT = {
    "next",
    "[>>]",
    "[->]",
    "[→]",
    ">>",
    ">>>",
    "->",
    "→",
    "➜",
    "➔",
    "▶",
    "»",
    "»»",
    "下一則",
    "下一個",
}
NEXT_SUBSTRINGS = (
    "nextad",
    "next ad",
    "watchnext",
    "watch next",
    "下一則廣告",
    "下一個廣告",
    "下一部廣告",
    "觀看下一則",
    "觀看下一個",
    "繼續觀看",
    "看下一則",
    "看下一個",
    "看下一則廣告",
    "看下一個廣告",
    "下一則",
    "下一個",
)


def _compact(value: str) -> str:
    return (
        unicodedata.normalize("NFKC", value or "")
        .replace(" ", "")
        .replace("\u3000", "")
        .replace("\n", "")
        .casefold()
    )


NEXT_MAX_LABEL_LEN = 14


def is_next_ad_label(text: str, content_desc: str = "", view_id: str = "") -> bool:
    raw_values = (_compact(text), _compact(content_desc))
    if any(raw in NEXT_EXACT for raw in raw_values):
        return True
    if is_store_cta(text, content_desc, view_id):
        return False
    terms = [term.replace(" ", "") for term in NEXT_SUBSTRINGS]
    # A button label is short. Each value is judged on its own: the old check
    # (`len(label) > 24 and len(desc) > 24`) never fired when desc was empty, so
    # a long sentence such as "距離下一個獎勵還有…" counted as NEXT.
    for value in (normalize_loose(text), normalize_loose(content_desc)):
        if value and len(value) <= NEXT_MAX_LABEL_LEN and any(term in value for term in terms):
            return True
    return False
