"""Grey (already done) buttons and buttons that gave nothing (HAHAGO, S25).

HAHAGO's finished "簽到" / "2k" / "4k" buttons only turn grey with the same
text, and a round tapped them 15-20 times (phone 2026-11-26 / 12-02).
"""
from __future__ import annotations

import colorsys
import statistics
from dataclasses import dataclass

from .ui import Bounds, normalize_loose

MAX_SATURATION = 0.15
MIN_GREY_FRACTION = 0.5
MIN_SAMPLES = 20
WHITE_SATURATION = 0.08
WHITE_VALUE = 0.94
DARK_VALUE = 0.35
STEP = 4


@dataclass(frozen=True)
class GreyVerdict:
    samples: int
    grey_fraction: float
    median_saturation: float

    @property
    def is_grey(self) -> bool:
        return (
            self.samples >= MIN_SAMPLES
            and self.grey_fraction >= MIN_GREY_FRACTION
            and self.median_saturation <= MAX_SATURATION
        )


def grey_verdict(image, bounds: Bounds, text_boxes=()) -> GreyVerdict | None:
    """Sample the button background; None when the button is outside the image."""
    width, height = image.size
    x1, y1 = max(0, bounds.x1), max(0, bounds.y1)
    x2, y2 = min(width, bounds.x2), min(height, bounds.y2)
    if x1 >= x2 or y1 >= y2:
        return None
    limit = bounds.area * 0.6
    boxes = [box for box in text_boxes if box.area <= limit]
    cropped = image.crop((x1, y1, x2, y2)).convert("RGB")
    try:
        import numpy as np  # here, not at the top: 1.3 s and 240 MB when the window opens
    except ImportError:  # pragma: no cover - fallback when numpy is absent
        np = None
    if np is not None:
        arr = np.asarray(cropped, dtype=np.float32)
        sub = arr[0::STEP, 0::STEP, :] / 255.0
        ys = np.arange(y1, y2, STEP)
        xs = np.arange(x1, x2, STEP)
        mask = np.ones((len(ys), len(xs)), dtype=bool)
        for box in boxes:
            y_hit = (ys >= box.y1) & (ys < box.y2)
            if not np.any(y_hit):
                continue
            x_hit = (xs >= box.x1) & (xs < box.x2)
            if not np.any(x_hit):
                continue
            mask[np.ix_(y_hit, x_hit)] = False
        v = sub.max(axis=2)
        mn = sub.min(axis=2)
        delta = v - mn
        s = np.where(v > 0.0, delta / np.where(v > 0.0, v, 1.0), 0.0)
        valid = mask & ~((s < WHITE_SATURATION) & (v >= WHITE_VALUE))
        s_valid = s[valid]
        v_valid = v[valid]
        samples = int(s_valid.size)
        if samples == 0:
            return GreyVerdict(0, 0.0, 1.0)
        grey = int(np.count_nonzero((s_valid <= MAX_SATURATION) & (v_valid >= DARK_VALUE)))
        return GreyVerdict(samples, grey / samples, float(np.median(s_valid)))

    pixels = cropped.load()
    samples = 0
    grey = 0
    saturations: list[float] = []
    for dy in range(0, y2 - y1, STEP):
        y = y1 + dy
        for dx in range(0, x2 - x1, STEP):
            x = x1 + dx
            if any(box.x1 <= x < box.x2 and box.y1 <= y < box.y2 for box in boxes):
                continue
            r, g, b = pixels[dx, dy][:3]
            _, s, v = colorsys.rgb_to_hsv(r / 255, g / 255, b / 255)
            if s < WHITE_SATURATION and v >= WHITE_VALUE:
                continue
            samples += 1
            saturations.append(s)
            if s <= MAX_SATURATION and v >= DARK_VALUE:
                grey += 1
    if samples == 0:
        return GreyVerdict(0, 0.0, 1.0)
    return GreyVerdict(samples, grey / samples, statistics.median(saturations))


class NoRewardTracker:
    """Buttons that gave nothing this round (tab + text + centre within ±tolerance)."""

    def __init__(self, tolerance: int = 40):
        self.tolerance = tolerance
        self._items: list[tuple[str, str, tuple[int, int]]] = []

    def record(self, tab: str, text: str, center: tuple[int, int]) -> None:
        label = normalize_loose(text)
        if not label or self.is_skipped(tab, text, center):
            return
        self._items.append((tab, label, center))

    def is_skipped(self, tab: str, text: str, center: tuple[int, int]) -> bool:
        label = normalize_loose(text)
        if not label:
            return False
        return any(
            item_tab == tab
            and item_label == label
            and abs(item_center[0] - center[0]) <= self.tolerance
            and abs(item_center[1] - center[1]) <= self.tolerance
            for item_tab, item_label, item_center in self._items
        )
