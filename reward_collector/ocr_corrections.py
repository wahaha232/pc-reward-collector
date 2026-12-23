"""OCR misreading fixes (phone ocr_corrections.tsv, 2026-11-16, S35).

OCR read "禮物卡" as "搜物卡" / "澧物卡", so the avoid word stopped working.
Pairs are phrases, not single characters; longer phrases are replaced first.
Only OCR text is corrected (node text is exact).
"""
from __future__ import annotations

import re
from functools import lru_cache

from .paths import resource_root

_CACHE: list[tuple[str, str]] | None = None

# English words the Chinese Windows OCR reads with a zero: "t0", "T0day", "C0de", "0f".
# A token with any other digit (amounts, "10p", "100x") is left alone.
_ZERO_WORD = re.compile(r"(?<![A-Za-z0-9])(?:[A-Za-z]+0+[A-Za-z]*|0f)(?![A-Za-z0-9])")


def zero_to_o(text: str) -> str:
    """"Spin t0 win lucky draw" -> "Spin to win lucky draw" (run_20261223_152125: draw never found)."""
    return _ZERO_WORD.sub(lambda match: match.group(0).replace("0", "o"), text or "")


def parse(text: str) -> list[tuple[str, str]]:
    pairs: list[tuple[str, str]] = []
    for raw in (text or "").splitlines():
        line = raw.strip("\r\n")
        if not line.strip() or line.lstrip().startswith("#"):
            continue
        parts = line.split("\t")
        if len(parts) < 2:
            continue
        wrong, right = parts[0].strip(), parts[1].strip()
        if not wrong or not right or wrong == right:
            continue
        pairs.append((wrong, right))
    return sorted(pairs, key=lambda pair: len(pair[0]), reverse=True)


@lru_cache(maxsize=32)
def _compile_pairs(pairs: tuple[tuple[str, str], ...]) -> tuple[re.Pattern[str], dict[str, str]] | None:
    mapping: dict[str, str] = {}
    for wrong, right in pairs:
        if wrong and wrong not in mapping:
            mapping[wrong] = right
    if not mapping:
        return None
    ordered = sorted(mapping, key=len, reverse=True)
    pattern = re.compile("|".join(re.escape(key) for key in ordered))
    return pattern, mapping


def apply(text: str, pairs: list[tuple[str, str]]) -> str:
    if not text or not pairs:
        return text
    compiled = _compile_pairs(tuple(pairs))
    if compiled is None:
        return text
    pattern, mapping = compiled
    return pattern.sub(lambda match: mapping[match.group(0)], text)


def load() -> list[tuple[str, str]]:
    global _CACHE
    if _CACHE is None:
        path = resource_root() / "reward_collector" / "assets" / "ocr_corrections.tsv"
        if not path.exists():
            path = resource_root() / "assets" / "ocr_corrections.tsv"
        try:
            _CACHE = parse(path.read_text(encoding="utf-8-sig"))
        except OSError:
            _CACHE = []
    return _CACHE
