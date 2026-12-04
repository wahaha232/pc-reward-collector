# 第 10 階段：Facebook 裡的 Meta 廣告當廣告處理

先讀共同規則：`git show origin/main:docs/kilo-local-pc-sync/00_共同規則.md`

## 背景

Meta Audience Network 會在 Facebook App 裡播廣告（前景是 com.facebook.katana、activity 以 com.facebook.ads. 開頭）。這是本輪的廣告，不是導流，不能按返回。

## 開始

```
git fetch origin
git checkout -B kilo-pc-s10 origin/feat/pc-sync-phone
git log --oneline -3
```

最新提交訊息應該含 `(S9)`（或 `(S9-fix)`）。沒有就停下來回報，不要自己補做前一階段。

## 步驟 1：修改 `reward_collector/ad_rules.py`（1 處）

每一處：先執行「定位」那行的 `git grep` 找行號，再用 `sed -n` 讀附近 ±25 行，把「原本」整段換成「改成」（縮排要完全一樣）。

### 1-1

定位：`git grep -n -F 'changed = sum(1 for a, b in zip(previous, current) if abs(a - b) > 24)' -- reward_collector/ad_rules.py`

原本：

```python
        return False
    changed = sum(1 for a, b in zip(previous, current) if abs(a - b) > 24)
    return changed >= len(previous) // 10
```

改成：

```python
        return False
    changed = sum(1 for a, b in zip(previous, current) if abs(a - b) > 24)
    return changed >= len(previous) // 10


# Meta Audience Network can draw its ad inside the Facebook app: the window in
# front is com.facebook.katana / com.facebook.ads.*RemoteActivity. It is this
# run's ad, not a redirect (phone RemoteAdHost, BITWALK 2026-11-25). Only the
# ad activity counts; Facebook's own screens stay the user's app.
_REMOTE_AD_HOSTS = frozenset({"com.facebook.katana", "com.facebook.lite", "com.facebook.orca"})
_REMOTE_AD_ACTIVITY_PREFIX = "com.facebook.ads."


def is_remote_ad_surface(package: str | None, activity: str | None) -> bool:
    return (package or "").strip() in _REMOTE_AD_HOSTS and (activity or "").strip().startswith(
        _REMOTE_AD_ACTIVITY_PREFIX
    )
```

## 步驟 2：修改 `reward_collector/apps/base.py`（4 處）

每一處：先執行「定位」那行的 `git grep` 找行號，再用 `sed -n` 讀附近 ±25 行，把「原本」整段換成「改成」（縮排要完全一樣）。

### 2-1

定位：`git grep -n -F 'image_moved,' -- reward_collector/apps/base.py`

原本：

```python
    image_moved,
    is_mintegral_placeholder,
    is_play_store_endcard,
    is_stuck,
    screen_signature,
)
```

改成：

```python
    image_moved,
    is_mintegral_placeholder,
    is_play_store_endcard,
    is_remote_ad_surface,
    is_stuck,
    screen_signature,
)
```

### 2-2

定位：`git grep -n -F 'chrome=self._has_app_chrome(snapshot),' -- reward_collector/apps/base.py`

原本：

```python
            chrome=self._has_app_chrome(snapshot),
            expect_ad=expect_ad,
        )
        if foreground.package and foreground.package != self.package:
            kind = classify_destination(foreground.package, self.package)
            self.logger.event(
```

改成：

```python
            chrome=self._has_app_chrome(snapshot),
            expect_ad=expect_ad,
        )
        if is_remote_ad_surface(foreground.package, foreground.activity):
            self.logger.console(f"[{self.name}] Facebook 內的 Meta 廣告，等待觀看完畢")
            return self.handle_ad(assume_ad=True)
        if foreground.package and foreground.package != self.package:
            kind = classify_destination(foreground.package, self.package)
            self.logger.event(
```

### 2-3

定位：`git grep -n -F 'last_progress = start' -- reward_collector/apps/base.py`

原本：

```python
        last_progress = start
        last_screen = ""
        last_signature: tuple[int, ...] | None = None
        paused_mark = self.control.paused_seconds
        while True:
            self.control.checkpoint()
```

改成：

```python
        last_progress = start
        last_screen = ""
        last_signature: tuple[int, ...] | None = None
        remote_host_logged = False
        paused_mark = self.control.paused_seconds
        while True:
            self.control.checkpoint()
```

### 2-4

定位：`git grep -n -F 'if "inmobi" in (foreground.activity or "").lower():' -- reward_collector/apps/base.py`

原本：

```python
            foreground = snapshot.foreground
            if "inmobi" in (foreground.activity or "").lower():
                deadline = min(deadline, segment_start + self._ad_timeout_for(foreground.activity))
            if foreground.package and foreground.package != self.package:
                kind = classify_destination(foreground.package, self.package)
                if should_block_redirect(foreground.package, self.package):
                    self.logger.event(
```

改成：

```python
            foreground = snapshot.foreground
            if "inmobi" in (foreground.activity or "").lower():
                deadline = min(deadline, segment_start + self._ad_timeout_for(foreground.activity))
            remote_ad = is_remote_ad_surface(foreground.package, foreground.activity)
            if remote_ad:
                # Meta's ad drawn inside Facebook: handle it like an in-app ad.
                ad_seen = True
                if not remote_host_logged:
                    remote_host_logged = True
                    self.logger.event(
                        "ad_remote_host", app=self.key, package=foreground.package, activity=foreground.activity
                    )
            if not remote_ad and foreground.package and foreground.package != self.package:
                kind = classify_destination(foreground.package, self.package)
                if should_block_redirect(foreground.package, self.package):
                    self.logger.event(
```

## 步驟 3：新增檔案 `tests/test_remote_ad_host.py`

建立這個檔案，內容完全照抄：

```python
"""Meta's ad drawn inside the Facebook app is this run's ad, not a redirect."""
from __future__ import annotations

import unittest
from types import SimpleNamespace
from unittest.mock import patch

from reward_collector.ad_rules import is_remote_ad_surface
from tests.test_p0_fixes import FakeAdb, make_bitwalk, snap

FB = "com.facebook.katana"
FB_AD = "com.facebook.ads.internal.ipc.AudienceNetworkRemoteActivity"


class RemoteAdHostTest(unittest.TestCase):
    def test_rule(self):
        self.assertTrue(is_remote_ad_surface(FB, FB_AD))
        self.assertTrue(is_remote_ad_surface("com.facebook.lite", FB_AD))
        self.assertFalse(is_remote_ad_surface(FB, "com.facebook.katana.LoginActivity"))
        self.assertFalse(is_remote_ad_surface("com.android.vending", FB_AD))
        self.assertFalse(is_remote_ad_surface(None, None))

    def test_handle_ad_does_not_press_back_on_it(self):
        app = make_bitwalk()
        events: list[str] = []
        app.logger = SimpleNamespace(event=lambda name, **k: events.append(name), console=lambda *a, **k: None)
        app.adb = FakeAdb()
        app.ad_timeout = 0.05
        app.end_card_timeout = 0.05
        app.max_back_presses = 0
        ad = snap([("Ads served by Meta", 300, 2500, 900, 2550)], package=FB, activity=FB_AD)
        app.capture = lambda label: ad
        with patch("reward_collector.apps.base.time.sleep", lambda *_: None):
            outcome = app.handle_ad()
        self.assertIn("ad_remote_host", events)
        self.assertNotIn("ad_redirect_blocked", events)
        self.assertEqual(outcome, "ad_timeout")
        # Only the final timeout Back, none for a "redirect".
        self.assertEqual(app.adb.keys, ["BACK"])


if __name__ == "__main__":
    unittest.main()
```

## 自我檢查

```
git status --short
git diff --stat
```

只應該改到／新增這些檔案：`reward_collector/ad_rules.py`、`reward_collector/apps/base.py`、`tests/test_remote_ad_host.py`。多了別的檔案就還原（`git checkout -- <檔案>`）。

## 結束：提交、推送、等雲端測試

```
git add "reward_collector/ad_rules.py" "reward_collector/apps/base.py" "tests/test_remote_ad_host.py"
git commit -m "feat(ads): treat Meta's ad inside Facebook as this run's ad (S10)"
git push origin HEAD:feat/pc-sync-phone
gh run list --branch feat/pc-sync-phone -L 1
gh run watch <上一行的 run-id> --exit-status
```

確認 `gh run list` 那一筆的標題是剛剛的提交（不是就等 1 分鐘再 list 一次）。`gh run watch` 只執行一次。

### 測試失敗時

```
gh run view <run-id> --log-failed | grep -n "FAIL\|ERROR\|Error\|assert" | head -40
```

只看失敗測試的檔名、行號與訊息，用 `sed -n` 讀那附近 ±15 行，對照本階段的「改成」找出抄錯的地方修正。修正提交訊息用 `fix: <原因> (S10-fix)`，再推送、再 watch。**最多修 3 次**；還失敗就在回報寫出錯誤訊息後停止。

雲端測試通過後回報「第 10 階段完成」，停止。
