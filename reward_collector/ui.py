from __future__ import annotations

import re
import unicodedata
import xml.etree.ElementTree as ET
from dataclasses import dataclass, field
from typing import Iterable, Sequence

BOUNDS_RE = re.compile(r"\[(-?\d+),(-?\d+)\]\[(-?\d+),(-?\d+)\]")
PUNCTUATION = "，。！？、,.!?:;()[]{}<>《》「」『』\"'“”‘’·|/\\-_+"


@dataclass(frozen=True)
class Bounds:
    x1: int
    y1: int
    x2: int
    y2: int

    @property
    def width(self) -> int:
        return max(0, self.x2 - self.x1)

    @property
    def height(self) -> int:
        return max(0, self.y2 - self.y1)

    @property
    def center(self) -> tuple[int, int]:
        return (self.x1 + self.x2) // 2, (self.y1 + self.y2) // 2

    @property
    def area(self) -> int:
        return self.width * self.height

    def union(self, other: "Bounds") -> "Bounds":
        return Bounds(
            min(self.x1, other.x1),
            min(self.y1, other.y1),
            max(self.x2, other.x2),
            max(self.y2, other.y2),
        )

    def contains_point(self, x: int, y: int) -> bool:
        return self.x1 <= x <= self.x2 and self.y1 <= y <= self.y2


def parse_bounds(value: str | None) -> Bounds | None:
    if not value:
        return None
    match = BOUNDS_RE.search(value)
    if not match:
        return None
    return Bounds(*(int(part) for part in match.groups()))


def normalize(text: str) -> str:
    value = unicodedata.normalize("NFKC", text or "").casefold()
    value = re.sub(r"\s+", "", value)
    return value


def normalize_loose(text: str) -> str:
    value = normalize(text)
    return "".join(ch for ch in value if ch not in PUNCTUATION)


@dataclass
class UiNode:
    text: str
    content_desc: str
    resource_id: str
    cls: str
    clickable: bool
    enabled: bool
    bounds: Bounds
    package: str
    parent: "UiNode | None" = None

    @property
    def label(self) -> str:
        return self.text or self.content_desc

    @property
    def click_target(self) -> "UiNode":
        node: UiNode | None = self
        while node is not None and not node.clickable:
            node = node.parent
        return node or self


@dataclass
class UiMatch:
    node: UiNode
    score: int
    source: str = "node"

    @property
    def bounds(self) -> Bounds:
        return self.node.click_target.bounds

    @property
    def center(self) -> tuple[int, int]:
        return self.bounds.center


@dataclass
class UiTree:
    nodes: list[UiNode] = field(default_factory=list)

    @classmethod
    def parse(cls, xml: str) -> "UiTree":
        if not xml or not xml.strip():
            return cls()
        root = ET.fromstring(xml.encode("utf-8"))
        nodes: list[UiNode] = []

        def walk(element: ET.Element, parent: UiNode | None) -> None:
            bounds = parse_bounds(element.get("bounds"))
            if bounds is not None:
                node = UiNode(
                    text=element.get("text", ""),
                    content_desc=element.get("content-desc", ""),
                    resource_id=element.get("resource-id", ""),
                    cls=element.get("class", ""),
                    clickable=element.get("clickable") == "true",
                    enabled=element.get("enabled") != "false",
                    bounds=bounds,
                    package=element.get("package", ""),
                    parent=parent,
                )
                nodes.append(node)
                parent = node
            for child in element:
                walk(child, parent)

        walk(root, None)
        return cls(nodes)

    def matches(
        self,
        terms: Sequence[str],
        exact: bool = False,
        clickable_only: bool = False,
        avoid: Sequence[str] = (),
        exact_terms: Sequence[str] = (),
    ) -> list[UiMatch]:
        wanted = [normalize_loose(term) for term in terms if term]
        avoided = [norm for term in avoid if (norm := normalize_loose(term))]
        exact_set = {norm for term in exact_terms if (norm := normalize_loose(term))}
        results: list[UiMatch] = []
        for node in self.nodes:
            if not node.enabled or node.bounds.area == 0:
                continue
            target = node.click_target
            if clickable_only and not target.clickable:
                continue
            label = normalize_loose(node.label)
            if not label:
                continue
            text_norm = normalize_loose(node.text)
            desc_norm = normalize_loose(node.content_desc)
            if any(term in text_norm or term in desc_norm for term in avoided):
                continue
            score = 0
            for term in wanted:
                if not term:
                    continue
                if label == term:
                    score = max(score, 100)
                elif exact or term in exact_set:
                    continue
                elif label.startswith(term):
                    score = max(score, 70)
                elif term in label:
                    score = max(score, 50)
            if score:
                if target.clickable:
                    score += 5
                results.append(UiMatch(node=node, score=score))
        results.sort(key=lambda item: (item.score, -item.bounds.area), reverse=True)
        return results

    def find(
        self,
        terms: Sequence[str],
        exact: bool = False,
        avoid: Sequence[str] = (),
        exact_terms: Sequence[str] = (),
    ) -> UiMatch | None:
        matches = self.matches(terms, exact=exact, clickable_only=True, avoid=avoid, exact_terms=exact_terms)
        if matches:
            return matches[0]
        matches = self.matches(terms, exact=exact, clickable_only=False, avoid=avoid, exact_terms=exact_terms)
        return matches[0] if matches else None

    def texts(self) -> list[str]:
        return [node.label for node in self.nodes if node.label]


def best_terms_match(
    label: str,
    terms: Iterable[str],
    avoid: Iterable[str] = (),
    exact_terms: Iterable[str] = (),
) -> int:
    value = normalize_loose(label)
    if any((norm := normalize_loose(term)) and norm in value for term in avoid if term):
        return 0
    exact = {normalize_loose(term) for term in exact_terms if term}
    score = 0
    for term in terms:
        normalized = normalize_loose(term)
        if not normalized:
            continue
        if value == normalized:
            score = max(score, 100)
        elif normalized in exact:
            continue
        elif value.startswith(normalized):
            score = max(score, 70)
        elif normalized in value:
            score = max(score, 50)
    return score
