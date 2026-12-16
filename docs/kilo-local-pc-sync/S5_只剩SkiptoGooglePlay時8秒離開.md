# 第 5 階段：只剩 Skip to Google Play 時 8 秒離開

先讀共同規則：`git show origin/main:docs/kilo-local-pc-sync/00_共同規則.md`

## 背景

廣告結尾只剩「Skip to Google Play」沒有 X 時，原本要等滿 1～2 分鐘；手機等 8 秒就離開。這階段也加入「卡住（stuck）」的共用結尾：記 `ad_stuck` 事件後照原本逾時流程按返回。

## 開始

```
git fetch origin
git checkout -B kilo-pc-s5 origin/feat/pc-sync-phone
git log --oneline -3
```

最新提交訊息應該含 `(S4)`（或 `(S4-fix)`）。沒有就停下來回報，不要自己補做前一階段。

## 步驟 1：修改 `reward_collector/ad_rules.py`（1 處）

每一處：先執行「定位」那行的 `git grep` 找行號，再用 `sed -n` 讀附近 ±25 行，把「原本」整段換成「改成」（縮排要完全一樣）。

### 1-1

定位：`git grep -n -F 'if normalize_loose(line.text) in KEEP_WATCHING_BUTTONS:' -- reward_collector/ad_rules.py`

原本：

```python
        if normalize_loose(line.text) in KEEP_WATCHING_BUTTONS:
            return Target(text=line.text, bounds=line.bounds, score=100, source="keep_watching")
    return None
```

改成：

```python
        if normalize_loose(line.text) in KEEP_WATCHING_BUTTONS:
            return Target(text=line.text, bounds=line.bounds, score=100, source="keep_watching")
    return None


# Only "Skip to Google Play" is left: give an X this long, then leave instead
# of waiting two minutes for nothing (phone 2026-11-14 10:41).
PLAY_ENDCARD_GRACE = 8.0


def is_play_store_endcard(snapshot: Snapshot) -> bool:
    return "skiptogoog" in normalize_loose(snapshot.text)
```

## 步驟 2：修改 `reward_collector/apps/base.py`（5 處）

每一處：先執行「定位」那行的 `git grep` 找行號，再用 `sed -n` 讀附近 ±25 行，把「原本」整段換成「改成」（縮排要完全一樣）。

### 2-1

定位：`git grep -n -F 'from ..ad_actions import is_next_ad_label' -- reward_collector/apps/base.py`

原本：

```python
from ..ad_actions import is_next_ad_label
from ..close_detection import close_token, is_edge_position, is_store_cta, score_close
from ..control import Control
from ..ad_rules import MAX_KEEP_WATCH_TAPS, find_keep_watching
from ..redirect import classify_destination, is_unsafe_reward_text, should_block_redirect
from ..runlog import RunLog
from ..screen import Snapshot, Target, capture
```

改成：

```python
from ..ad_actions import is_next_ad_label
from ..close_detection import close_token, is_edge_position, is_store_cta, score_close
from ..control import Control
from ..ad_rules import (
    MAX_KEEP_WATCH_TAPS,
    PLAY_ENDCARD_GRACE,
    find_keep_watching,
    is_play_store_endcard,
)
from ..redirect import classify_destination, is_unsafe_reward_text, should_block_redirect
from ..runlog import RunLog
from ..screen import Snapshot, Target, capture
```

### 2-2

定位：`git grep -n -F 'back_presses = 0' -- reward_collector/apps/base.py`

原本：

```python
        back_presses = 0
        install_backs = 0
        keep_watch_taps = 0
        paused_mark = self.control.paused_seconds
        while True:
            self.control.checkpoint()
```

改成：

```python
        back_presses = 0
        install_backs = 0
        keep_watch_taps = 0
        stuck_reason: str | None = None
        play_endcard_since: float | None = None
        paused_mark = self.control.paused_seconds
        while True:
            self.control.checkpoint()
```

### 2-3

定位：`git grep -n -F 'paused_mark += paused_delta' -- reward_collector/apps/base.py`

原本：

```python
                paused_mark += paused_delta
                deadline += paused_delta
                segment_start += paused_delta
            now = time.monotonic()
            if now >= deadline:
                if not ad_seen or back_presses >= self.max_back_presses:
```

改成：

```python
                paused_mark += paused_delta
                deadline += paused_delta
                segment_start += paused_delta
                if play_endcard_since is not None:
                    play_endcard_since += paused_delta
            now = time.monotonic()
            if now >= deadline:
                if not ad_seen or back_presses >= self.max_back_presses:
```

### 2-4

定位：`git grep -n -F 'if not ad_seen and elapsed >= 6:' -- reward_collector/apps/base.py`

原本：

```python
                        break
                    continue

            if not ad_seen and elapsed >= 6:
                break
            time.sleep(self.poll_interval)
```

改成：

```python
                        break
                    continue

            if ad_seen and is_play_store_endcard(snapshot):
                if play_endcard_since is None:
                    play_endcard_since = time.monotonic()
                    self.logger.event("ad_play_endcard", app=self.key)
                elif time.monotonic() - play_endcard_since >= PLAY_ENDCARD_GRACE:
                    stuck_reason = "only Skip to Google Play left"
                    break
            else:
                play_endcard_since = None

            if not ad_seen and elapsed >= 6:
                break
            time.sleep(self.poll_interval)
```

### 2-5

定位：`git grep -n -F 'return "ad_closed"' -- reward_collector/apps/base.py`

原本：

```python
            self.recover_if_needed()
            return "ad_closed"

        if ad_seen:
            self.logger.console(f"[{self.name}] 廣告未見關閉鈕，返回 App")
            self.logger.event("ad_timeout", app=self.key, back_presses=back_presses)
```

改成：

```python
            self.recover_if_needed()
            return "ad_closed"

        if stuck_reason is not None:
            self.logger.console(f"[{self.name}] 廣告卡住（{stuck_reason}），提早離開")
            self.logger.event("ad_stuck", app=self.key, reason=stuck_reason)
        if ad_seen:
            self.logger.console(f"[{self.name}] 廣告未見關閉鈕，返回 App")
            self.logger.event("ad_timeout", app=self.key, back_presses=back_presses)
```

## 步驟 3：新增檔案 `tests/test_play_endcard.py`

建立這個檔案，內容完全照抄：

```python
"""Only "Skip to Google Play" left: leave after PLAY_ENDCARD_GRACE, not the full timeout."""
from __future__ import annotations

import time
import unittest
from types import SimpleNamespace
from unittest.mock import patch

from reward_collector.ad_rules import is_play_store_endcard
from tests.test_p0_fixes import FakeAdb, make_bitwalk, snap

ENDCARD = [("» Skip to Google Play", 300, 2300, 920, 2360)]


class PlayEndcardTest(unittest.TestCase):
    def test_rule(self):
        self.assertTrue(is_play_store_endcard(snap(ENDCARD)))
        self.assertTrue(is_play_store_endcard(snap([("Skip to Goog", 300, 2300, 700, 2360)])))
        self.assertFalse(is_play_store_endcard(snap([("Install", 300, 2300, 700, 2360)])))

    def test_endcard_ends_the_ad_early(self):
        app = make_bitwalk()
        events: list[str] = []
        app.logger = SimpleNamespace(event=lambda name, **k: events.append(name), console=lambda *a, **k: None)
        app.adb = FakeAdb()
        app.ad_timeout = 30.0
        app.end_card_timeout = 30.0
        app.max_back_presses = 0
        ad = snap(ENDCARD, activity="com.google.android.gms.ads.AdActivity")
        app.capture = lambda label: ad
        started = time.monotonic()
        with patch("reward_collector.apps.base.time.sleep", lambda *_: None), patch(
            "reward_collector.apps.base.PLAY_ENDCARD_GRACE", 0.05
        ):
            outcome = app.handle_ad(assume_ad=True)
        self.assertEqual(outcome, "ad_timeout")
        self.assertIn("ad_play_endcard", events)
        self.assertIn("ad_stuck", events)
        self.assertLess(time.monotonic() - started, 5.0)


if __name__ == "__main__":
    unittest.main()
```

## 自我檢查

```
git status --short
git diff --stat
```

只應該改到／新增這些檔案：`reward_collector/ad_rules.py`、`reward_collector/apps/base.py`、`tests/test_play_endcard.py`。多了別的檔案就還原（`git checkout -- <檔案>`）。

## 結束：提交、推送、等雲端測試

```
git add "reward_collector/ad_rules.py" "reward_collector/apps/base.py" "tests/test_play_endcard.py"
git commit -m "feat(ads): leave a Play-store-only end card after 8 s (S5)"
git push origin HEAD:feat/pc-sync-phone
gh run list --branch feat/pc-sync-phone -L 1
gh run watch <上一行的 run-id> --exit-status
```

確認 `gh run list` 那一筆的標題是剛剛的提交（不是就等 1 分鐘再 list 一次）。`gh run watch` 只執行一次。

### 測試失敗時

```
gh run view <run-id> --log-failed | grep -n "FAIL\|ERROR\|Error\|assert" | head -40
```

只看失敗測試的檔名、行號與訊息，用 `sed -n` 讀那附近 ±15 行，對照本階段的「改成」找出抄錯的地方修正。修正提交訊息用 `fix: <原因> (S5-fix)`，再推送、再 watch。**最多修 3 次**；還失敗就在回報寫出錯誤訊息後停止。

雲端測試通過後回報「第 5 階段完成」，停止。
