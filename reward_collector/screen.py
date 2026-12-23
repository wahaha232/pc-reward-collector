from __future__ import annotations

import threading
from dataclasses import dataclass
from pathlib import Path
from typing import Sequence

from .adb import Adb, Foreground
from . import ocr_corrections
from .ocr import OcrLine, OcrResult, OcrWord, run_windows_ocr
from .runlog import RunLog
from .ui import Bounds, UiNode, UiTree


@dataclass
class Target:
    text: str
    bounds: Bounds
    score: int
    source: str
    node: UiNode | None = None

    @property
    def center(self) -> tuple[int, int]:
        return self.bounds.center


@dataclass
class Snapshot:
    image: Path
    foreground: Foreground
    ocr: OcrResult
    tree: UiTree | None = None

    @property
    def text(self) -> str:
        return self.ocr.text

    def size(self, fallback: tuple[int, int]) -> tuple[int, int]:
        """(width, height) of this screenshot; rotates with landscape ads."""
        if self.ocr.width > 0 and self.ocr.height > 0:
            return self.ocr.width, self.ocr.height
        return fallback

    def find(
        self,
        terms: Sequence[str],
        avoid: Sequence[str] = (),
        prefer_nodes: bool = True,
        exact_terms: Sequence[str] = (),
    ) -> Target | None:
        if prefer_nodes and self.tree is not None:
            match = self.tree.find(terms, avoid=avoid, exact_terms=exact_terms)
            if match is not None:
                node = match.node
                return Target(
                    text=node.label,
                    bounds=match.bounds,
                    score=match.score,
                    source="node",
                    node=node,
                )
        match = self.ocr.find(terms, avoid=avoid, exact_terms=exact_terms)
        if match is None:
            return None
        return Target(text=match.text, bounds=match.bounds, score=match.score, source="ocr")

    def candidates(
        self,
        terms: Sequence[str],
        avoid: Sequence[str] = (),
        prefer_nodes: bool = True,
        exact_terms: Sequence[str] = (),
    ) -> list[Target]:
        results: list[Target] = []
        if prefer_nodes and self.tree is not None:
            for match in self.tree.matches(terms, avoid=avoid, exact_terms=exact_terms):
                cx, cy = match.bounds.center
                if any(abs(cx - target.center[0]) < 30 and abs(cy - target.center[1]) < 30 for target in results):
                    continue
                results.append(
                    Target(
                        text=match.node.label,
                        bounds=match.bounds,
                        score=match.score,
                        source="node",
                        node=match.node,
                    )
                )
        for match in self.ocr.matches(terms, avoid=avoid, exact_terms=exact_terms):
            results.append(Target(text=match.text, bounds=match.bounds, score=match.score, source="ocr"))
        results.sort(key=lambda item: item.score, reverse=True)
        return results

    def has_text(self, terms: Sequence[str]) -> bool:
        if self.tree is not None and self.tree.find(terms) is not None:
            return True
        return self.ocr.find(terms) is not None

    def line_for(self, term: str) -> str:
        match = self.ocr.find([term])
        return match.text if match else ""


_latest_lock = threading.Lock()
_latest: Path | None = None


def _set_latest(path: Path) -> None:
    global _latest
    with _latest_lock:
        _latest = path


def latest_screenshot() -> Path | None:
    """Path of the most recent phone screenshot taken by capture() (any thread)."""
    with _latest_lock:
        return _latest


def correct_ocr(ocr: OcrResult, pairs: list[tuple[str, str]]) -> OcrResult:
    """OCR result with the correction table applied to every line and word."""
    changed = False
    lines = []
    for line in ocr.lines:
        text = ocr_corrections.apply(ocr_corrections.zero_to_o(line.text), pairs)
        words = tuple(
            OcrWord(text=ocr_corrections.apply(ocr_corrections.zero_to_o(word.text), pairs), bounds=word.bounds) for word in line.words
        )
        if text != line.text or any(a.text != b.text for a, b in zip(words, line.words)):
            changed = True
        lines.append(OcrLine(text=text, bounds=line.bounds, words=words))
    if not changed:
        return ocr
    return OcrResult(width=ocr.width, height=ocr.height, lines=lines, engine=ocr.engine)


def capture(
    adb: Adb,
    out_dir: Path,
    label: str,
    logger: RunLog,
    use_ui_tree: bool = False,
    ocr_scale: float = 2.0,
) -> Snapshot:
    out_dir.mkdir(parents=True, exist_ok=True)
    safe_label = "".join(ch if ch.isalnum() or ch in "-_" else "_" for ch in label)
    # Read the foreground right before the screenshot: reading it after OCR (several
    # seconds later) paired the image with whatever app was on top by then.
    foreground = adb.foreground()
    image = adb.screenshot(out_dir / f"{safe_label}.png")
    _set_latest(image)
    ocr = run_windows_ocr(image, scale=ocr_scale)
    raw_ocr = ocr
    ocr = correct_ocr(raw_ocr, ocr_corrections.load())
    payload = {
        "engine": ocr.engine,
        "width": ocr.width,
        "height": ocr.height,
        "lines": [
            {
                "text": line.text,
                "x": line.bounds.x1,
                "y": line.bounds.y1,
                "w": line.bounds.width,
                "h": line.bounds.height,
                "words": [
                    {
                        "text": word.text,
                        "x": word.bounds.x1,
                        "y": word.bounds.y1,
                        "w": word.bounds.width,
                        "h": word.bounds.height,
                    }
                    for word in line.words
                ],
            }
            for line in raw_ocr.lines
        ],
    }
    if ocr is not raw_ocr:
        # The file keeps what OCR read; "corrected" shows what the run used.
        for entry, fixed in zip(payload["lines"], ocr.lines):
            if fixed.text != entry["text"]:
                entry["corrected"] = fixed.text
    logger.write_json(out_dir / f"{safe_label}.ocr.json", payload)

    tree: UiTree | None = None
    if use_ui_tree:
        xml = adb.ui_dump_xml()
        if xml:
            try:
                tree = UiTree.parse(xml)
                (out_dir / f"{safe_label}.ui.xml").write_text(xml, encoding="utf-8")
            except Exception as exc:  # noqa: BLE001 - a bad dump must not stop OCR collection
                logger.event("ui_dump_parse_error", label=label, error=str(exc))
                tree = None
    return Snapshot(image=image, foreground=foreground, ocr=ocr, tree=tree)
