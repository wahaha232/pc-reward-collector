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
    rgb = image.convert("RGB")
    pixels = rgb.load()
    samples = 0
    grey = 0
    saturations: list[float] = []
    for y in range(y1, y2, STEP):
        for x in range(x1, x2, STEP):
            if any(box.x1 <= x < box.x2 and box.y1 <= y < box.y2 for box in boxes):
                continue
            r, g, b = pixels[x, y][:3]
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
