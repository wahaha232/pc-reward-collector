# 第 3 階段：InMobi 廣告 60 秒上限

先讀共同規則：`git show origin/main:docs/kilo-local-pc-sync/00_共同規則.md`

## 背景

InMobi 的廣告最常卡住；手機對 InMobi 只等 min(App 設定, 60 秒)。

## 開始

```
git fetch origin
git checkout -B kilo-pc-s3 origin/feat/pc-sync-phone
git log --oneline -3
```

最新提交訊息應該含 `(S2)`（或 `(S2-fix)`）。沒有就停下來回報，不要自己補做前一階段。

## 步驟 1：修改 `reward_collector/apps/base.py`（2 處）

每一處：先執行「定位」那行的 `git grep` 找行號，再用 `sed -n` 讀附近 ±25 行，把「原本」整段換成「改成」（縮排要完全一樣）。

### 1-1

定位：`git grep -n -F '# screen). System BACK never triggers an ad click-through.' -- reward_collector/apps/base.py`

原本：

```python
    # screen). System BACK never triggers an ad click-through.
    max_back_presses = 2
    end_card_timeout = 40.0

    def handle_ad(self, assume_ad: bool = False) -> str:
        outer = getattr(self, "_ad_shots", None)
```

改成：

```python
    # screen). System BACK never triggers an ad click-through.
    max_back_presses = 2
    end_card_timeout = 40.0
    # InMobi ads are the ones that hang: give them 60 s, not the app's 120 s
    # (phone CollectorEngine.adTimeoutNow, 2026-11-17).
    inmobi_ad_timeout = 60.0

    def _ad_timeout_for(self, activity: str | None) -> float:
        if "inmobi" in (activity or "").lower():
            return min(self.ad_timeout, self.inmobi_ad_timeout)
        return self.ad_timeout

    def handle_ad(self, assume_ad: bool = False) -> str:
        outer = getattr(self, "_ad_shots", None)
```

### 1-2

定位：`git grep -n -F 'snapshot = self.capture(f"ad_{index:02d}")' -- reward_collector/apps/base.py`

原本：

```python
            snapshot = self.capture(f"ad_{index:02d}")
            index += 1
            foreground = snapshot.foreground
            if foreground.package and foreground.package != self.package:
                kind = classify_destination(foreground.package, self.package)
                if should_block_redirect(foreground.package, self.package):
```

改成：

```python
            snapshot = self.capture(f"ad_{index:02d}")
            index += 1
            foreground = snapshot.foreground
            if "inmobi" in (foreground.activity or "").lower():
                deadline = min(deadline, segment_start + self._ad_timeout_for(foreground.activity))
            if foreground.package and foreground.package != self.package:
                kind = classify_destination(foreground.package, self.package)
                if should_block_redirect(foreground.package, self.package):
```

## 步驟 2：新增檔案 `tests/test_inmobi_timeout.py`

建立這個檔案，內容完全照抄：

```python
"""InMobi ads get min(ad_timeout, 60 s) (phone adTimeoutNow)."""
from __future__ import annotations

import time
import unittest
from unittest.mock import patch

from tests.test_p0_fixes import FakeAdb, make_bitwalk, snap

INMOBI = "com.inmobi.ads.rendering.InMobiAdActivity"


class InMobiTimeoutTest(unittest.TestCase):
    def test_timeout_for_activity(self):
        app = make_bitwalk()
        app.ad_timeout = 120.0
        self.assertEqual(app._ad_timeout_for(INMOBI), 60.0)
        self.assertEqual(app._ad_timeout_for("com.mbridge.msdk.MBRewardVideoActivity"), 120.0)
        self.assertEqual(app._ad_timeout_for(None), 120.0)
        app.ad_timeout = 45.0
        self.assertEqual(app._ad_timeout_for(INMOBI), 45.0)

    def test_inmobi_ad_gives_up_at_its_own_cap(self):
        app = make_bitwalk()
        app.adb = FakeAdb()
        app.ad_timeout = 5.0
        app.inmobi_ad_timeout = 0.05
        app.end_card_timeout = 0.05
        app.max_back_presses = 0
        ad = snap([("廣 告", 30, 2600, 90, 2640)], activity=INMOBI)
        app.capture = lambda label: ad
        started = time.monotonic()
        with patch("reward_collector.apps.base.time.sleep", lambda *_: None):
            outcome = app.handle_ad(assume_ad=True)
        self.assertEqual(outcome, "ad_timeout")
        self.assertLess(time.monotonic() - started, 3.0)


if __name__ == "__main__":
    unittest.main()
```

## 自我檢查

```
git status --short
git diff --stat
```

只應該改到／新增這些檔案：`reward_collector/apps/base.py`、`tests/test_inmobi_timeout.py`。多了別的檔案就還原（`git checkout -- <檔案>`）。

## 結束：提交、推送、等雲端測試

```
git add "reward_collector/apps/base.py" "tests/test_inmobi_timeout.py"
git commit -m "feat(ads): InMobi ads get at most 60 s (S3)"
git push origin HEAD:feat/pc-sync-phone
gh run list --branch feat/pc-sync-phone -L 1
gh run watch <上一行的 run-id> --exit-status
```

確認 `gh run list` 那一筆的標題是剛剛的提交（不是就等 1 分鐘再 list 一次）。`gh run watch` 只執行一次。

### 測試失敗時

```
gh run view <run-id> --log-failed | grep -n "FAIL\|ERROR\|Error\|assert" | head -40
```

只看失敗測試的檔名、行號與訊息，用 `sed -n` 讀那附近 ±15 行，對照本階段的「改成」找出抄錯的地方修正。修正提交訊息用 `fix: <原因> (S3-fix)`，再推送、再 watch。**最多修 3 次**；還失敗就在回報寫出錯誤訊息後停止。

雲端測試通過後回報「第 3 階段完成」，停止。
