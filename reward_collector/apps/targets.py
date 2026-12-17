"""Target finding, popup/dialog detection, and ad evidence mixin for BaseApp."""
from __future__ import annotations

import re
import sys
import time

from ..ad_actions import is_next_ad_label
from ..claim_rules import refusal_text
from ..close_detection import close_token, is_edge_position, is_store_cta, score_close
from ..redirect import classify_destination, is_unsafe_reward_text
from ..screen import Snapshot, Target
from ..ui import Bounds, normalize_loose
from ..vision import find_corner_buttons, find_next_arrows, find_template, find_x_close


def _base_attr(name: str, default):
    mod = sys.modules.get("reward_collector.apps.base")
    return getattr(mod, name, default) if mod is not None else default


class TargetFinderMixin:
    """Popup closing, dialog confirmation, close/next target scoring, and ad evidence."""

    info_dialog_terms: tuple[str, ...] = ()
    info_dialog_retries = 1
    info_retry_wait = 8.0
    info_close_terms: tuple[str, ...] = ("關閉", "知道了", "確定", "OK", "Close")
    x_dialog_terms: tuple[str, ...] = ()

    chrome_band = 0.82
    chrome_min_terms = 2
    dialog_strong_terms: tuple[str, ...] = ("恭喜", "已獲得", "獲得獎勵", "您獲得了")
    confirm_max_len = 8
    corner_safe_band = 0.15
    own_banner_band = 0.9
    max_install_card_backs = 3

    def _has_dialog_context(self, snapshot: Snapshot) -> bool:
        if snapshot.tree is None:
            return False
        for node in snapshot.tree.nodes:
            cls = node.cls.casefold()
            if "dialog" in cls or "popupwindow" in cls or "alertdialog" in cls:
                return True
        return False

    def _find_info_dialog_close(self, snapshot: Snapshot) -> Target | None:
        if not self.info_dialog_terms:
            return None
        width, height = self._dims(snapshot)
        wanted = [normalize_loose(term) for term in self.info_dialog_terms if term]
        anchor = next(
            (line for line in snapshot.ocr.lines if any(term in normalize_loose(line.text) for term in wanted)),
            None,
        )
        if anchor is None:
            return None
        closers = {normalize_loose(term) for term in self.info_close_terms}
        for line in snapshot.ocr.lines:
            cx, cy = line.center
            if normalize_loose(line.text) not in closers:
                continue
            if not (width * 0.2 <= cx <= width * 0.8):
                continue
            if not (anchor.bounds.y1 < cy <= anchor.bounds.y2 + height * 0.6):
                continue
            return Target(text=line.text, bounds=line.bounds, score=100, source="info_dialog_close")
        return None

    def _find_x_dialog_close(self, snapshot: Snapshot) -> Target | None:
        if not self.x_dialog_terms:
            return None
        width, height = self._dims(snapshot)
        wanted = [normalize_loose(term) for term in self.x_dialog_terms if term]
        lines = sorted(snapshot.ocr.lines, key=lambda line: line.bounds.y1)
        anchor = next(
            (
                line for line in lines
                if height * 0.15 <= line.center[1] <= height * 0.85
                and any(term in normalize_loose(line.text) for term in wanted)
            ),
            None,
        )
        if anchor is None:
            return None
        top = anchor.bounds.y1
        for line in reversed([item for item in lines if item.bounds.y1 < anchor.bounds.y1]):
            if top - line.bounds.y2 > 160 or not (width * 0.05 <= line.center[0] <= width * 0.95):
                break
            top = line.bounds.y1
        region = (int(width * 0.04), max(0, top - 330), int(width * 0.96), max(0, top - 10))
        if region[3] - region[1] < 60:
            return None
        find_x = _base_attr("find_x_close", find_x_close)
        found = find_x(snapshot.image, width, height, regions=[region])
        if not found:
            self.logger.event("x_dialog_no_close", app=self.key, text=anchor.text)
            return None
        best = found[0]
        return Target(text="[X]", bounds=best.bounds, score=round(best.score * 100), source="x_dialog_close")

    def _find_popup_target(self, snapshot: Snapshot) -> Target | None:
        info_close = self._find_info_dialog_close(snapshot)
        if info_close is not None:
            return info_close
        x_close = self._find_x_dialog_close(snapshot)
        if x_close is not None:
            return x_close
        target = snapshot.find(self.popup_safe_terms, avoid=(), prefer_nodes=self.use_nodes)
        if target is None and self._has_dialog_context(snapshot):
            target = snapshot.find(
                self.popup_context_terms + self.popup_generic_terms,
                avoid=(),
                prefer_nodes=self.use_nodes,
            )
        if target is None and not self._looks_like_ad(snapshot):
            target = self._find_dialog_confirm(snapshot)
        if target is not None and not self._valid_tap_bounds(
            target.bounds, max_area_ratio=0.25, size=self._dims(snapshot)
        ):
            self.logger.event("popup_invalid_bounds", app=self.key, text=target.text)
            return None
        return target

    def dismiss_popups(self) -> None:
        for index in range(3):
            snapshot = self.capture(f"popup_{index}")
            target = self._find_popup_target(snapshot)
            if target is None:
                return
            self.logger.console(f"[{self.name}] 關閉彈窗：{target.text!r}")
            self.logger.event("dismiss_popup", app=self.key, text=target.text, center=target.center)
            self.adb.tap(*target.center)
            time.sleep(1.5)

    def _install_card_back(self, snapshot: Snapshot) -> Target | None:
        """The "←" of an in-ad app-install card, if this screen is one.

        Recognised by OCR "Skip to Goog(le) Play" plus the "←" template between
        that line and "Install" in the left 40% (portrait and landscape cards).
        """
        skip = next((l for l in snapshot.ocr.lines if "skipto" in normalize_loose(l.text)), None)
        if skip is None:
            return None
        width, height = self._dims(snapshot)
        install = next(
            (l for l in snapshot.ocr.lines if normalize_loose(l.text) in ("install", "lnstall", "安裝", "立即安裝")),
            None,
        )
        bottom = install.bounds.y1 if install is not None and install.bounds.y1 > skip.bounds.y2 else int(height * 0.6)
        finder = _base_attr("find_template", find_template)
        found = finder(snapshot.image, "back_arrow.png", (0, skip.bounds.y2, int(width * 0.4), bottom))
        if found is None:
            return None
        (cx, cy), score = found
        return Target(
            text="←",
            bounds=Bounds(cx - 30, cy - 30, cx + 30, cy + 30),
            score=round(score * 100),
            source="install_card_back",
        )

    def _has_app_chrome(self, snapshot: Snapshot, include_alt: bool = True) -> bool:
        if include_alt and self.alt_chrome_terms:
            loose = normalize_loose(snapshot.ocr.text)
            if any(normalize_loose(term) in loose for term in self.alt_chrome_terms if term):
                return True
        if not self.chrome_terms:
            return True
        _, height = self._dims(snapshot)
        band_top = int(height * self.chrome_band)
        band_text = [
            normalize_loose(line.text) for line in snapshot.ocr.lines if line.bounds.y1 >= band_top
        ]
        terms = {normalize_loose(term) for term in self.chrome_terms if term}
        hits = {term for term in terms if term and any(term in text for text in band_text)}
        return len(hits) >= min(self.chrome_min_terms, len(terms))

    def _dialog_anchor(self, snapshot: Snapshot):
        """OCR line with a dialog word in the central area, or None."""
        if refusal_text(snapshot.ocr.text) is not None:
            return None
        width, height = self._dims(snapshot)
        terms = set(self.dialog_terms)
        if self._has_app_chrome(snapshot):
            terms = set(self.dialog_strong_terms) & terms or set(self.dialog_strong_terms)
        wanted = [normalize_loose(term) for term in terms if term]
        for line in snapshot.ocr.lines:
            cx, cy = line.center
            if not (width * 0.1 <= cx <= width * 0.9 and height * 0.15 <= cy <= height * 0.8):
                continue
            value = normalize_loose(line.text)
            if any(term and term in value for term in wanted):
                return line
        return None

    def _looks_like_dialog(self, snapshot: Snapshot) -> bool:
        return self._dialog_anchor(snapshot) is not None or self._has_dialog_context(snapshot)

    def _find_dialog_confirm(self, snapshot: Snapshot) -> Target | None:
        """Short confirm button below the dialog text, inside the central area."""
        if self.use_nodes and snapshot.tree is not None and self._has_dialog_context(snapshot):
            return snapshot.find(self.confirm_terms, avoid=("取消", "Cancel"), prefer_nodes=True)
        anchor = self._dialog_anchor(snapshot)
        if anchor is None:
            return None
        width, height = self._dims(snapshot)
        confirm = {normalize_loose(term) for term in self.confirm_terms if term}
        best: Target | None = None
        for line in snapshot.ocr.lines:
            value = normalize_loose(line.text)
            if not value or len(value) > self.confirm_max_len:
                continue
            if "取消" in value or "cancel" in value or is_unsafe_reward_text(line.text):
                continue
            if not any(value == term or value.startswith(term) for term in confirm):
                continue
            cx, cy = line.center
            if not (width * 0.1 <= cx <= width * 0.9):
                continue
            if not (anchor.bounds.y1 <= cy <= anchor.bounds.y2 + height * 0.45):
                continue
            if not self._valid_tap_bounds(line.bounds, max_area_ratio=0.1, size=(width, height)):
                continue
            target = Target(text=line.text, bounds=line.bounds, score=100, source="dialog_confirm")
            if best is None or cy < best.center[1]:
                best = target
        return best

    def _find_close_targets(self, snapshot: Snapshot) -> list[Target]:
        width, height = self._dims(snapshot)
        size = (width, height)
        targets: list[Target] = []
        for line in snapshot.ocr.lines:
            score = score_close(
                line.text,
                bounds=line.bounds,
                screen_width=width,
                screen_height=height,
            )
            if close_token(line.text) and is_edge_position(line.bounds, width, height):
                score = type(score)(True, 100, "AD_CLOSE_TOKEN")
            if score.matched:
                targets.append(
                    Target(
                        text=line.text,
                        bounds=line.bounds,
                        score=score.score,
                        source=f"close_ocr:{score.method}",
                    )
                )
        if snapshot.tree is not None:
            for node in snapshot.tree.nodes:
                if not node.enabled or node.bounds.area == 0:
                    continue
                score = score_close(
                    node.text,
                    node.content_desc,
                    node.resource_id,
                    node.cls,
                    node.bounds,
                    width,
                    height,
                )
                if score.matched:
                    tap_bounds = node.click_target.bounds
                    if not self._valid_tap_bounds(tap_bounds, max_area_ratio=0.2, size=size):
                        tap_bounds = node.bounds
                    if not self._valid_tap_bounds(tap_bounds, max_area_ratio=0.2, size=size):
                        self.logger.event("skip_invalid_close_bounds", app=self.key, text=node.label)
                        continue
                    targets.append(
                        Target(
                            text=node.label or "[X]",
                            bounds=tap_bounds,
                            score=score.score,
                            source=f"close_node:{score.method}",
                            node=node,
                        )
                    )
        for button in self._corner_buttons(snapshot):
            if button.kind != "close":
                continue
            targets.append(
                Target(
                    text="[X]",
                    bounds=button.bounds,
                    score=100 + round(button.score * 10),
                    source="corner_close",
                )
            )
        find_x = _base_attr("find_x_close", find_x_close)
        for item in find_x(snapshot.image, width, height):
            box = Bounds(
                max(0, item.center[0] - 20),
                max(0, item.center[1] - 20),
                min(width, item.center[0] + 20),
                min(height, item.center[1] + 20),
            )
            targets.append(
                Target(
                    text="[X]",
                    bounds=box,
                    score=round(item.score * 100),
                    source="image_x",
                )
            )
        if self._has_app_chrome(snapshot):
            targets = [
                t for t in targets
                if t.source not in ("corner_close", "image_x") or t.center[1] <= height * self.corner_safe_band
            ]
        result: list[Target] = []
        for target in sorted(targets, key=lambda item: item.score, reverse=True):
            if is_store_cta(target.text):
                continue
            if not self._valid_tap_bounds(target.bounds, max_area_ratio=0.2, size=size):
                self.logger.event("skip_invalid_close_bounds", app=self.key, text=target.text)
                continue
            if any(
                abs(target.center[0] - other.center[0]) < 40
                and abs(target.center[1] - other.center[1]) < 40
                for other in result
            ):
                continue
            result.append(target)
        return result

    @staticmethod
    def _near_store(box: Bounds, store_box: Bounds, pad_x: int = 260, pad_y: int = 120) -> bool:
        return not (
            box.x2 < store_box.x1 - pad_x
            or box.x1 > store_box.x2 + pad_x
            or box.y2 < store_box.y1 - pad_y
            or box.y1 > store_box.y2 + pad_y
        )

    def _find_next_targets(self, snapshot: Snapshot) -> list[Target]:
        width, height = self._dims(snapshot)
        size = (width, height)
        targets: list[Target] = []
        for line in snapshot.ocr.lines:
            if is_next_ad_label(line.text):
                targets.append(
                    Target(text=line.text, bounds=line.bounds, score=100, source="next_ocr")
                )
        if snapshot.tree is not None:
            for node in snapshot.tree.nodes:
                if not node.enabled or node.bounds.area == 0:
                    continue
                if is_next_ad_label(node.text, node.content_desc, node.resource_id):
                    tap_bounds = node.click_target.bounds
                    if not self._valid_tap_bounds(tap_bounds, max_area_ratio=0.2, size=size):
                        tap_bounds = node.bounds
                    if not self._valid_tap_bounds(tap_bounds, max_area_ratio=0.2, size=size):
                        self.logger.event("skip_invalid_next_bounds", app=self.key, text=node.label)
                        continue
                    targets.append(
                        Target(
                            text=node.label or "NEXT AD",
                            bounds=tap_bounds,
                            score=100,
                            source="next_node",
                            node=node,
                        )
                    )
        store_boxes = [line.bounds for line in snapshot.ocr.lines if is_store_cta(line.text)]
        find_arrows = _base_attr("find_next_arrows", find_next_arrows)
        arrows = [] if self._has_app_chrome(snapshot) else find_arrows(snapshot.image, width, height)
        arrows = [a for a in arrows if a.center[0] >= width * 0.75 and a.center[1] <= height * 0.2]
        for item in arrows:
            box = Bounds(
                max(0, item.center[0] - 20),
                max(0, item.center[1] - 20),
                min(width, item.center[0] + 20),
                min(height, item.center[1] + 20),
            )
            if any(self._near_store(box, store_box) for store_box in store_boxes):
                self.logger.event("skip_store_next", app=self.key, center=item.center)
                continue
            targets.append(
                Target(
                    text="[>>]",
                    bounds=box,
                    score=round(item.score * 100),
                    source="image_next",
                )
            )
        result: list[Target] = []
        for target in targets:
            if not self._valid_tap_bounds(target.bounds, max_area_ratio=0.2, size=size):
                self.logger.event("skip_invalid_next_bounds", app=self.key, text=target.text)
                continue
            if any(
                abs(target.center[0] - other.center[0]) < 40
                and abs(target.center[1] - other.center[1]) < 40
                for other in result
            ):
                continue
            result.append(target)
        return result

    def _has_ad_countdown(self, snapshot: Snapshot) -> bool:
        width, height = self._dims(snapshot)
        for line in snapshot.ocr.lines:
            value = normalize_loose(line.text)
            if not re.fullmatch(r"\d{1,2}(?:s|sec|秒)?", value):
                continue
            if line.bounds.x1 >= width * 0.6 and line.bounds.y1 <= height * 0.35:
                return True
        return False

    def _corner_buttons(self, snapshot: Snapshot):
        """Round >> / X ad buttons in the top corners (cached per screenshot)."""
        cache = getattr(self, "_corner_cache", None)
        if cache is not None and cache[0] == snapshot.image and cache[1] is snapshot:
            return cache[2]
        finder = _base_attr("find_corner_buttons", find_corner_buttons)
        buttons = finder(snapshot.image)
        self._corner_cache = (snapshot.image, snapshot, buttons)
        return buttons

    @staticmethod
    def _ad_sequence(snapshot: Snapshot) -> tuple[int | None, int | None]:
        """Parse '第 N 則廣告，共 M 則' -> (N, M); either part may be unreadable."""
        for line in snapshot.ocr.lines:
            value = normalize_loose(line.text)
            match = re.search(r"(?:第(\d+))?則廣告共(\d+)則", value)
            if match:
                current = int(match.group(1)) if match.group(1) else None
                return current, int(match.group(2))
        return None, None

    def _has_close_glyph(self, snapshot: Snapshot) -> bool:
        for line in snapshot.ocr.lines:
            if normalize_loose(line.text) in {"x", "×", "✕", "✖", "✗", "╳"}:
                return True
        return False

    def _ad_evidence(self, snapshot: Snapshot) -> tuple[bool, str]:
        """Return (is_ad, reason). Evidence must be positive; close words alone are not enough."""
        activity = snapshot.foreground.activity.casefold()
        package = snapshot.foreground.package.casefold()
        if any(
            marker in activity
            for marker in (
                "adactivity",
                "interstitial",
                "rewarded",
                "ads.",
                "applovin",
                "adview",
                "openadsdk",
                "ttreward",
                "pangle",
                "bytedance",
                "unityads",
                "vungle",
                "ironsource",
                "admob",
                "chartboost",
                "mintegral",
                "inmobi",
                "adcolony",
                "mbridge",
                "moloco",
                "rewardvideo",
            )
        ):
            return True, "ad_activity"
        if (
            package
            and package != self.package.casefold()
            and classify_destination(snapshot.foreground.package, self.package) != "SYSTEM"
        ):
            return True, "external_package"

        text = snapshot.ocr.text.casefold()
        loose = normalize_loose(snapshot.ocr.text)
        if any(normalize_loose(marker) in loose for marker in self.ad_hard_markers if marker):
            return True, "hard_ad_marker"
        if self._has_app_chrome(snapshot):
            return False, "app_chrome"

        countdown = self._has_ad_countdown(snapshot)
        close_glyph = self._has_close_glyph(snapshot)
        if package == self.package.casefold():
            _, height = self._dims(snapshot)
            kept = [
                line for line in snapshot.ocr.lines
                if not (line.bounds.y1 >= height * self.own_banner_band and line.bounds.height <= height * 0.03)
            ]
            text = " ".join(line.text for line in kept).casefold()
            loose = normalize_loose(" ".join(line.text for line in kept))
        has_ad_word = re.search(r"\bAD\b", text, re.IGNORECASE) is not None
        if (has_ad_word or any(normalize_loose(marker) in loose for marker in self.ad_markers if marker)) and (
            countdown or close_glyph
        ):
            return True, "ad_marker_with_geometry"
        if countdown and close_glyph:
            return True, "ad_timer_with_close"
        return False, "insufficient_evidence"

    def _looks_like_ad(self, snapshot: Snapshot) -> bool:
        return self._ad_evidence(snapshot)[0]
