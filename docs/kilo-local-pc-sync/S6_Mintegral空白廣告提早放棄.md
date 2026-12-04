# 第 6 階段：Mintegral 空白廣告提早放棄

先讀共同規則：`git show origin/main:docs/kilo-local-pc-sync/00_共同規則.md`

## 背景

Mintegral 常出現沒有影片、只有「In-Stream Video／Click now for details」的灰色空白廣告，不會給獎勵。5 秒就離開並回傳 `ad_no_fill`；同一個 App 連續 3 次就先停止這個 App。

## 開始

```
git fetch origin
git checkout -B kilo-pc-s6 origin/feat/pc-sync-phone
git log --oneline -3
```

最新提交訊息應該含 `(S5)`（或 `(S5-fix)`）。沒有就停下來回報，不要自己補做前一階段。

## 步驟 1：修改 `reward_collector/ad_rules.py`（2 處）

每一處：先執行「定位」那行的 `git grep` 找行號，再用 `sed -n` 讀附近 ±25 行，把「原本」整段換成「改成」（縮排要完全一樣）。

### 1-1

定位：`git grep -n -F 'from __future__ import annotations' -- reward_collector/ad_rules.py`

原本：

```python
"""
from __future__ import annotations

from .screen import Snapshot, Target
from .ui import normalize_loose
```

改成：

```python
"""
from __future__ import annotations

import re

from .screen import Snapshot, Target
from .ui import normalize_loose
```

### 1-2

定位：`git grep -n -F 'def is_play_store_endcard(snapshot: Snapshot) -> bool:' -- reward_collector/ad_rules.py`

原本：

```python

def is_play_store_endcard(snapshot: Snapshot) -> bool:
    return "skiptogoog" in normalize_loose(snapshot.text)
```

改成：

```python

def is_play_store_endcard(snapshot: Snapshot) -> bool:
    return "skiptogoog" in normalize_loose(snapshot.text)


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
```

## 步驟 2：修改 `reward_collector/apps/base.py`（5 處）

每一處：先執行「定位」那行的 `git grep` 找行號，再用 `sed -n` 讀附近 ±25 行，把「原本」整段換成「改成」（縮排要完全一樣）。

### 2-1

定位：`git grep -n -F 'from ..close_detection import close_token, is_edge_position, is_store_cta, score_close' -- reward_collector/apps/base.py`

原本：

```python
from ..close_detection import close_token, is_edge_position, is_store_cta, score_close
from ..control import Control
from ..ad_rules import (
    MAX_KEEP_WATCH_TAPS,
    PLAY_ENDCARD_GRACE,
    find_keep_watching,
    is_play_store_endcard,
)
from ..redirect import classify_destination, is_unsafe_reward_text, should_block_redirect
```

改成：

```python
from ..close_detection import close_token, is_edge_position, is_store_cta, score_close
from ..control import Control
from ..ad_rules import (
    MAX_CONSECUTIVE_NO_FILL,
    MAX_KEEP_WATCH_TAPS,
    MINTEGRAL_PLACEHOLDER_WAIT,
    PLAY_ENDCARD_GRACE,
    find_keep_watching,
    has_mintegral_reward_countdown,
    is_mintegral_placeholder,
    is_play_store_endcard,
)
from ..redirect import classify_destination, is_unsafe_reward_text, should_block_redirect
```

### 2-2

定位：`git grep -n -F 'attempts: dict[str, int] = {}' -- reward_collector/apps/base.py`

原本：

```python

        attempts: dict[str, int] = {}
        info_hits: dict[str, int] = {}  # "no ad available" help dialogs per button
        for tab in self.collection_tabs or ("",):
            if tab:
                self.open_tab(tab)
```

改成：

```python

        attempts: dict[str, int] = {}
        info_hits: dict[str, int] = {}  # "no ad available" help dialogs per button
        consecutive_no_fill = 0
        for tab in self.collection_tabs or ("",):
            if tab:
                self.open_tab(tab)
```

### 2-3

定位：`git grep -n -F 'expect_ad = any(normalize_loose(word) in label for word in self.ad_button_words if word)' -- reward_collector/apps/base.py`

原本：

```python
                label = normalize_loose(candidate.text)
                expect_ad = any(normalize_loose(word) in label for word in self.ad_button_words if word)
                outcome = self.after_reward(snapshot, f"after_{tab or 'home'}_{index}", expect_ad=expect_ad)
                if outcome in AD_OUTCOMES:
                    info_hits.pop(key, None)
                    if outcome in ("ad_closed", "ad_ended"):
```

改成：

```python
                label = normalize_loose(candidate.text)
                expect_ad = any(normalize_loose(word) in label for word in self.ad_button_words if word)
                outcome = self.after_reward(snapshot, f"after_{tab or 'home'}_{index}", expect_ad=expect_ad)
                if outcome == "ad_no_fill":
                    consecutive_no_fill += 1
                    self._after_ad_cleanup()
                    if consecutive_no_fill >= MAX_CONSECUTIVE_NO_FILL:
                        self.logger.console(f"[{self.name}] 連續 {consecutive_no_fill} 個空白廣告，先停止這個 App")
                        self.logger.event("ad_no_fill_stop", app=self.key, consecutive=consecutive_no_fill)
                        result.skipped_reason = result.skipped_reason or "ads not loading (no fill)"
                        return
                    continue
                if outcome in ("ad_closed", "ad_ended"):
                    consecutive_no_fill = 0
                if outcome in AD_OUTCOMES:
                    info_hits.pop(key, None)
                    if outcome in ("ad_closed", "ad_ended"):
```

### 2-4

定位：`git grep -n -F 'keep_watch_taps = 0' -- reward_collector/apps/base.py`

原本：

```python
        keep_watch_taps = 0
        stuck_reason: str | None = None
        play_endcard_since: float | None = None
        paused_mark = self.control.paused_seconds
        while True:
            self.control.checkpoint()
```

改成：

```python
        keep_watch_taps = 0
        stuck_reason: str | None = None
        play_endcard_since: float | None = None
        saw_reward_countdown = False
        paused_mark = self.control.paused_seconds
        while True:
            self.control.checkpoint()
```

### 2-5

定位：`git grep -n -F 'deadline = max(deadline, now + self.ad_timeout)' -- reward_collector/apps/base.py`

原本：

```python
                deadline = max(deadline, now + self.ad_timeout)
                continue

            if (
                ad_seen
                and elapsed >= 4
```

改成：

```python
                deadline = max(deadline, now + self.ad_timeout)
                continue

            if has_mintegral_reward_countdown(snapshot):
                saw_reward_countdown = True
            if (
                ad_seen
                and elapsed >= MINTEGRAL_PLACEHOLDER_WAIT
                and is_mintegral_placeholder(snapshot, saw_reward_countdown, self._has_ad_countdown(snapshot))
            ):
                # Grey Mintegral placeholder, no video: leave now instead of waiting
                # out the timeout for a reward that never comes (phone ad_no_fill).
                self.logger.console(f"[{self.name}] 廣告沒有載入影片（空白廣告），提早離開")
                self.logger.event("ad_no_fill", app=self.key, elapsed=round(elapsed, 1), activity=foreground.activity)
                for target in self._find_close_targets(snapshot)[:2]:
                    self.adb.tap(*target.center)
                    time.sleep(1.2)
                    check = self.capture(f"ad_no_fill_check_{index:02d}")
                    if check.foreground.package == self.package and not self._looks_like_ad(check):
                        return "ad_no_fill"
                self.adb.keyevent("BACK")
                time.sleep(1.2)
                self.recover_to_app()
                return "ad_no_fill"

            if (
                ad_seen
                and elapsed >= 4
```

## 步驟 3：新增檔案 `tests/test_no_fill.py`

建立這個檔案，內容完全照抄：

```python
"""Mintegral no-fill placeholder: leave early; three in a row stop the app."""
from __future__ import annotations

import unittest
from types import SimpleNamespace
from unittest.mock import patch

from reward_collector.ad_rules import has_mintegral_reward_countdown, is_mintegral_placeholder
from reward_collector.apps.base import CollectResult
from reward_collector.screen import Target
from reward_collector.ui import Bounds
from tests.test_p0_fixes import BITWALK_TABS, FakeAdb, make_bitwalk, snap

MBRIDGE = "com.mbridge.msdk.reward.player.MBRewardVideoActivity"
PLACEHOLDER = [("In-Stream Video", 400, 1200, 820, 1260), ("Click now for details", 350, 2300, 870, 2360)]


class NoFillRuleTest(unittest.TestCase):
    def test_placeholder(self):
        self.assertTrue(is_mintegral_placeholder(snap(PLACEHOLDER, activity=MBRIDGE), False, False))

    def test_other_sdk_is_not_placeholder(self):
        self.assertFalse(is_mintegral_placeholder(snap(PLACEHOLDER, activity="com.inmobi.ads.X"), False, False))

    def test_reward_countdown_means_real_video(self):
        lines = PLACEHOLDER + [("12s left to be rewarded", 700, 200, 1150, 250)]
        shot = snap(lines, activity=MBRIDGE)
        self.assertTrue(has_mintegral_reward_countdown(shot))
        self.assertFalse(is_mintegral_placeholder(shot, False, False))
        self.assertFalse(is_mintegral_placeholder(snap(PLACEHOLDER, activity=MBRIDGE), True, False))
        self.assertFalse(is_mintegral_placeholder(snap(PLACEHOLDER, activity=MBRIDGE), False, True))


def recording_app():
    app = make_bitwalk()
    events: list[str] = []
    app.logger = SimpleNamespace(event=lambda name, **k: events.append(name), console=lambda *a, **k: None)
    app.adb = FakeAdb()
    return app, events


class NoFillFlowTest(unittest.TestCase):
    def test_handle_ad_returns_no_fill(self):
        app, events = recording_app()
        app.ad_timeout = 30.0
        ad = snap(PLACEHOLDER, activity=MBRIDGE)
        app.capture = lambda label: ad
        with patch("reward_collector.apps.base.time.sleep", lambda *_: None), patch(
            "reward_collector.apps.base.MINTEGRAL_PLACEHOLDER_WAIT", 0.0
        ):
            outcome = app.handle_ad(assume_ad=True)
        self.assertEqual(outcome, "ad_no_fill")
        self.assertIn("ad_no_fill", events)
        self.assertIn("BACK", app.adb.keys)

    def test_three_in_a_row_stop_the_app(self):
        app, events = recording_app()
        app.collection_tabs = ("",)
        app.max_repeat_per_target = 10
        app.launch = lambda: True
        app.ensure_ready = lambda: None
        app.dismiss_popups = lambda: None
        app.capture = lambda label: snap(BITWALK_TABS)
        button = Target(text="觀看廣告", bounds=Bounds(400, 1200, 800, 1300), score=10, source="ocr")
        app._pick_reward = lambda snapshot, attempts: button
        calls: list[str] = []
        app.after_reward = lambda before, label, expect_ad=False: calls.append(label) or "ad_no_fill"
        result = CollectResult(app="bitwalk", package=app.package)
        with patch("reward_collector.apps.base.time.sleep", lambda *_: None):
            app._collect_tabs(result, dry_run=False, max_rewards=10)
        self.assertEqual(len(calls), 3)
        self.assertIn("ad_no_fill_stop", events)
        self.assertEqual(result.skipped_reason, "ads not loading (no fill)")


if __name__ == "__main__":
    unittest.main()
```

## 自我檢查

```
git status --short
git diff --stat
```

只應該改到／新增這些檔案：`reward_collector/ad_rules.py`、`reward_collector/apps/base.py`、`tests/test_no_fill.py`。多了別的檔案就還原（`git checkout -- <檔案>`）。

## 結束：提交、推送、等雲端測試

```
git add "reward_collector/ad_rules.py" "reward_collector/apps/base.py" "tests/test_no_fill.py"
git commit -m "feat(ads): give up Mintegral no-fill placeholders early; stop after 3 in a row (S6)"
git push origin HEAD:feat/pc-sync-phone
gh run list --branch feat/pc-sync-phone -L 1
gh run watch <上一行的 run-id> --exit-status
```

確認 `gh run list` 那一筆的標題是剛剛的提交（不是就等 1 分鐘再 list 一次）。`gh run watch` 只執行一次。

### 測試失敗時

```
gh run view <run-id> --log-failed | grep -n "FAIL\|ERROR\|Error\|assert" | head -40
```

只看失敗測試的檔名、行號與訊息，用 `sed -n` 讀那附近 ±15 行，對照本階段的「改成」找出抄錯的地方修正。修正提交訊息用 `fix: <原因> (S6-fix)`，再推送、再 watch。**最多修 3 次**；還失敗就在回報寫出錯誤訊息後停止。

雲端測試通過後回報「第 6 階段完成」，停止。
