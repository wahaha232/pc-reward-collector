from __future__ import annotations

from dataclasses import dataclass
from functools import lru_cache
from pathlib import Path
from typing import Sequence, TypeVar

from .ui import Bounds

_T = TypeVar("_T")
VISION_BASE_WIDTH = 1220
VISION_BASE_HEIGHT = 2712


@dataclass(frozen=True)
class XClose:
    bounds: Bounds
    score: float

    @property
    def center(self) -> tuple[int, int]:
        return self.bounds.center


TEMPLATE_DIR = Path(__file__).resolve().parent / "assets" / "templates"
# Real ad-SDK round buttons cropped from runtime screenshots (1220px-wide screen).
# kind -> template file names. "next" is the >> skip arrow, "close" is the X.
CORNER_TEMPLATES = {
    "next": ("next_circle.png", "skip_bar.png", "chevron_circle.png", "thin_chevron.png"),
    "close": ("close_circle.png", "thin_close.png", "outline_close.png", "ring_close.png", "edge_close.png"),
}
# Mintegral's thin > / X sit level with the status bar (y ~ 88), above the
# top-right box: search that box from y = 0 for these (phone 1.2.64).
CORNER_FROM_SCREEN_TOP = frozenset({"next_circle.png", "chevron_circle.png", "thin_chevron.png", "thin_close.png"})
# AppLovin's ▶| can sit top-left (83, 196) (phone 1.2.101).
NEXT_ALSO_LEFT = frozenset({"skip_bar.png"})
CORNER_TEMPLATE_BASE_WIDTH = 1220
CORNER_THRESHOLD = 0.78


@dataclass(frozen=True)
class CornerButton:
    kind: str
    bounds: Bounds
    score: float

    @property
    def center(self) -> tuple[int, int]:
        return self.bounds.center


def _read_image(image_path: Path):
    """Read an image as grayscale with Unicode-safe path handling on Windows."""
    try:
        import cv2
        import numpy as np
    except ImportError:
        return None
    try:
        raw = np.fromfile(str(image_path), dtype=np.uint8)
        if raw.size == 0:
            return None
        return cv2.imdecode(raw, cv2.IMREAD_GRAYSCALE)
    except (OSError, ValueError):
        return None


def _nms(items: Sequence[_T], min_dist: int, limit: int | None = None) -> list[_T]:
    """Keep highest-scoring detections separated by at least ``min_dist`` px."""
    kept: list[_T] = []
    for item in sorted(items, key=lambda entry: entry.score, reverse=True):
        cx, cy = item.center
        if any(abs(cx - other.center[0]) < min_dist and abs(cy - other.center[1]) < min_dist for other in kept):
            continue
        kept.append(item)
        if limit is not None and len(kept) >= limit:
            break
    return kept


def _nms_distance(width: int, height: int) -> int:
    return max(12, round(40 * min(width, height) / CORNER_TEMPLATE_BASE_WIDTH))


@lru_cache(maxsize=16)
def _load_template(name: str):
    path = TEMPLATE_DIR / name
    if not path.exists():
        return None
    image = _read_image(path)
    if image is not None:
        image.flags.writeable = False
    return image


def corner_regions(width: int, height: int) -> list[tuple[int, int, int, int]]:
    """Top-right and top-left boxes (x1, y1, x2, y2) where ad SDKs put skip/close.

    The status bar (top ~3.5% in portrait) is excluded on the right: its icons
    produce false matches there. The left box starts at the very top: full-screen
    ads put their ⓧ at (37, 37), inside the status-bar band (run_20261111_111317).
    Boxes reach 22% down: a card-style interstitial had its ⓧ at (86, 510)
    (run_20261111_123159).
    """
    portrait = height >= width
    top = int(height * (0.035 if portrait else 0.0))
    bottom = int(height * (0.22 if portrait else 0.25))
    side = int(width * 0.40)
    return [(width - side, top, width, bottom), (0, 0, side, bottom)]


def find_template(
    image_path: Path,
    name: str,
    region: tuple[int, int, int, int],
    threshold: float = 0.85,
    scales: tuple[float, ...] = (0.85, 1.0, 1.15),
) -> tuple[tuple[int, int], float] | None:
    """Best match (center, score) of an asset template inside region (x1, y1, x2, y2)."""
    try:
        import cv2
    except ImportError:
        return None
    template = _load_template(name)
    if template is None:
        return None
    image = _read_image(image_path)
    if image is None:
        return None
    x1, y1, x2, y2 = (max(0, int(v)) for v in region)
    roi = image[y1:y2, x1:x2]
    th, tw = template.shape[:2]
    best: tuple[tuple[int, int], float] | None = None
    for factor in scales:
        sw = max(8, round(tw * factor))
        sh = max(8, round(th * factor))
        if roi.shape[0] <= sh or roi.shape[1] <= sw:
            continue
        scaled = cv2.resize(template, (sw, sh), interpolation=cv2.INTER_AREA)
        result = cv2.matchTemplate(roi, scaled, cv2.TM_CCOEFF_NORMED)
        _, score, _, location = cv2.minMaxLoc(result)
        if best is None or score > best[1]:
            best = ((x1 + location[0] + sw // 2, y1 + location[1] + sh // 2), float(score))
    if best is None or best[1] < threshold:
        return None
    return best


def find_corner_buttons(image_path: Path, threshold: float = CORNER_THRESHOLD) -> list[CornerButton]:
    """Find real round >> / X ad buttons in the top corners of the screenshot.

    Uses the screenshot's own size, so landscape ads work too.
    """
    try:
        import cv2
    except ImportError:
        return []
    image = _read_image(image_path)
    if image is None:
        return []
    height, width = image.shape[:2]
    base = min(width, height) / CORNER_TEMPLATE_BASE_WIDTH
    found: list[CornerButton] = []
    for kind, names in CORNER_TEMPLATES.items():
        for name in names:
            template = _load_template(name)
            if template is None:
                continue
            th, tw = template.shape[:2]
            for region_index, (x1, y1, x2, y2) in enumerate(corner_regions(width, height)):
                # X buttons may be top-left; >> skip arrows sit top-right.
                if kind == "next" and region_index == 1 and name not in NEXT_ALSO_LEFT:
                    continue
                y_start = 0 if (region_index == 0 and name in CORNER_FROM_SCREEN_TOP) else y1
                roi = image[y_start:y2, x1:x2]
                for factor in (0.85, 1.0, 1.15):
                    sw = max(12, round(tw * base * factor))
                    sh = max(12, round(th * base * factor))
                    if sh >= roi.shape[0] or sw >= roi.shape[1]:
                        continue
                    scaled = cv2.resize(template, (sw, sh), interpolation=cv2.INTER_AREA)
                    result = cv2.matchTemplate(roi, scaled, cv2.TM_CCOEFF_NORMED)
                    _, score, _, location = cv2.minMaxLoc(result)
                    if score < threshold:
                        continue
                    left, top = x1 + location[0], y_start + location[1]
                    found.append(CornerButton(kind, Bounds(left, top, left + sw, top + sh), float(score)))
    return _nms(found, _nms_distance(width, height))


@lru_cache(maxsize=64)
def _synthetic_x(size: int, thickness: int, invert: bool = False):
    import numpy as np
    import cv2

    background = 255 if invert else 0
    foreground = 0 if invert else 255
    template = np.full((size, size), background, dtype=np.uint8)
    pad = max(2, size // 6)
    cv2.line(template, (pad, pad), (size - pad, size - pad), foreground, thickness)
    cv2.line(template, (size - pad, pad), (pad, size - pad), foreground, thickness)
    template.flags.writeable = False
    return template


@lru_cache(maxsize=64)
def _synthetic_next(size: int, thickness: int, invert: bool = False):
    import numpy as np
    import cv2

    background = 255 if invert else 0
    foreground = 0 if invert else 255
    template = np.full((size, size), background, dtype=np.uint8)
    pad = max(3, size // 7)
    top = size // 4
    bottom = size - size // 4
    middle = size // 2
    # Two chevrons: >>
    for offset in (0, size // 4):
        cv2.line(
            template,
            (pad + offset, top),
            (pad + offset + size // 5, middle),
            foreground,
            thickness,
        )
        cv2.line(
            template,
            (pad + offset + size // 5, middle),
            (pad + offset, bottom),
            foreground,
            thickness,
        )
    template.flags.writeable = False
    return template


def next_arrow_regions(width: int, height: int) -> list[tuple[int, int, int, int]]:
    """Where icon-only next-ad controls sit: a top band and a bottom band, full width.

    The middle of the screen is ad content; searching the whole screenshot took
    ~2.8 s per call and matched decorative chevrons there.
    """
    portrait = height >= width
    top1 = int(height * (0.035 if portrait else 0.0))
    top2 = int(height * (0.18 if portrait else 0.28))
    bottom1 = int(height * (0.72 if portrait else 0.65))
    bottom2 = int(height * 0.97)
    return [(0, top1, width, top2), (0, bottom1, width, bottom2)]


def find_next_arrows(
    image_path: Path,
    width: int,
    height: int,
    threshold: float = 0.72,
    regions: list[tuple[int, int, int, int]] | None = None,
) -> list[XClose]:
    """Find icon-based >> / next-ad controls when OCR cannot read the glyphs."""
    try:
        import cv2
    except ImportError:
        return []
    image = _read_image(image_path)
    if image is None:
        return []
    img_h, img_w = image.shape[:2]
    if regions is None:
        regions = next_arrow_regions(img_w, img_h)

    candidates: list[XClose] = []
    for rx1, ry1, rx2, ry2 in regions:
        roi = image[max(0, ry1):max(0, ry2), max(0, rx1):max(0, rx2)]
        if roi.size == 0:
            continue
        for size in (36, 44, 52, 60, 68, 76, 84):
            if size >= roi.shape[0] or size >= roi.shape[1]:
                continue
            thickness = max(3, size // 9)
            for invert in (False, True):
                template = _synthetic_next(size, thickness, invert=invert)
                result = cv2.matchTemplate(roi, template, cv2.TM_CCOEFF_NORMED)
                for _ in range(10):
                    _, score, _, location = cv2.minMaxLoc(result)
                    if score < threshold:
                        break
                    x, y = location
                    left, top = max(0, rx1) + x, max(0, ry1) + y
                    candidates.append(XClose(bounds=Bounds(left, top, left + size, top + size), score=float(score)))
                    cv2.rectangle(
                        result,
                        (max(0, x - size // 2), max(0, y - size // 2)),
                        (min(result.shape[1] - 1, x + size // 2), min(result.shape[0] - 1, y + size // 2)),
                        -1.0,
                        -1,
                    )

    margin_top = round(img_h * (100 / VISION_BASE_HEIGHT))
    margin_bottom = round(img_h * (80 / VISION_BASE_HEIGHT))
    margin_left = round(img_w * (30 / VISION_BASE_WIDTH))
    margin_right = round(img_w * (20 / VISION_BASE_WIDTH))
    in_bounds = [
        candidate for candidate in candidates
        if margin_top <= candidate.center[1] <= img_h - margin_bottom
        and margin_left <= candidate.center[0] <= img_w - margin_right
    ]
    return _nms(in_bounds, _nms_distance(img_w, img_h), limit=4)


def find_x_close(
    image_path: Path,
    width: int,
    height: int,
    threshold: float = 0.66,
    regions: list[tuple[int, int, int, int]] | None = None,
) -> list[XClose]:
    """Find small X close icons in the top corners of the screenshot.

    OCR usually cannot see the X glyph in an ad. Template matching is performed
    against synthetic X shapes, in both white-on-dark and dark-on-light forms,
    but only inside corner regions: matching the whole margin tapped ad content
    (a highlight-box corner over text at (150,1707), run_20261109_100600), and a
    tap on ad content is a click-through to the store.
    """
    try:
        import cv2
    except ImportError:
        return []
    image = _read_image(image_path)
    if image is None:
        return []
    img_h, img_w = image.shape[:2]
    if regions is None:
        regions = corner_regions(img_w, img_h)

    candidates: list[XClose] = []
    for rx1, ry1, rx2, ry2 in regions:
        roi = image[max(0, ry1):max(0, ry2), max(0, rx1):max(0, rx2)]
        if roi.size == 0:
            continue
        for size in (32, 40, 48, 56, 64, 72, 80):
            if size >= roi.shape[0] or size >= roi.shape[1]:
                continue
            thickness = max(3, size // 7)
            for invert in (False, True):
                template = _synthetic_x(size, thickness, invert=invert)
                result = cv2.matchTemplate(roi, template, cv2.TM_CCOEFF_NORMED)
                for _ in range(10):
                    _, score, _, location = cv2.minMaxLoc(result)
                    if score < threshold:
                        break
                    x, y = location
                    left, top = max(0, rx1) + x, max(0, ry1) + y
                    candidates.append(XClose(bounds=Bounds(left, top, left + size, top + size), score=float(score)))
                    # Suppress this peak so the next best location can be considered.
                    cv2.rectangle(
                        result,
                        (max(0, x - size // 2), max(0, y - size // 2)),
                        (min(result.shape[1] - 1, x + size // 2), min(result.shape[0] - 1, y + size // 2)),
                        -1.0,
                        -1,
                    )

    return _nms(candidates, _nms_distance(img_w, img_h), limit=5)
