# 第 9 階段：關不掉的廣告：重開 App，最後交給使用者

先讀共同規則：`git show origin/main:docs/kilo-local-pc-sync/00_共同規則.md`

## 背景

殘留廣告按返回也離不開時，強制停止並重開獎勵 App（每輪最多 5 次）；還是不行就記 `ad_trapped`、停止這個 App，請使用者手動關。

## 開始

```
git fetch origin
git checkout -B kilo-pc-s9 origin/feat/pc-sync-phone
git log --oneline -3
```

最新提交訊息應該含 `(S8)`（或 `(S8-fix)`）。沒有就停下來回報，不要自己補做前一階段。

## 步驟 1：修改 `reward_collector/apps/base.py`（3 處）

每一處：先執行「定位」那行的 `git grep` 找行號，再用 `sed -n` 讀附近 ±25 行，把「原本」整段換成「改成」（縮排要完全一樣）。

### 1-1

定位：`git grep -n -F 'no_candidate_retries = 2' -- reward_collector/apps/base.py`

原本：

```python

    no_candidate_retries = 2

    def _recover_main_screen(self, snapshot: Snapshot) -> bool:
        """Try to get back to the app's main screen. Returns False when the main
        screen is already showing (so looking again would not change anything)."""
        if self._looks_like_ad(snapshot):
            self.logger.event("leftover_ad", app=self.key, foreground=snapshot.foreground.component)
            self.handle_ad()
            self._after_ad_cleanup()
            return True
        if self._looks_like_dialog(snapshot) or not self._has_app_chrome(snapshot):
```

改成：

```python

    no_candidate_retries = 2

    # A leftover ad Back cannot leave: force-stop and reopen the app this many
    # times per run, then leave the app to the user (phone restartAppClean /
    # ad_trapped, 2026-11-13: a playable held BITWALK nine minutes).
    max_clean_restarts = 5
    clean_restarts = 0
    ad_trapped = False

    def _recover_main_screen(self, snapshot: Snapshot) -> bool:
        """Try to get back to the app's main screen. Returns False when the main
        screen is already showing (so looking again would not change anything)."""
        if self._looks_like_ad(snapshot):
            self.logger.event("leftover_ad", app=self.key, foreground=snapshot.foreground.component)
            outcome = self.handle_ad()
            if outcome == "ad_timeout":
                if self.clean_restarts < self.max_clean_restarts:
                    self.clean_restarts += 1
                    self.logger.console(f"[{self.name}] 廣告關不掉，重新開啟 App（{self.clean_restarts}/{self.max_clean_restarts}）")
                    self.logger.event("clean_restart", app=self.key, count=self.clean_restarts)
                    try:
                        self.adb.restart_app(self.package)
                        self.adb.wait_for_package(self.package, timeout=self.launch_wait + 6)
                        time.sleep(self.launch_wait)
                    except AdbError as exc:
                        self.logger.event("clean_restart_error", app=self.key, error=str(exc))
                    return True
                self.ad_trapped = True
                self.logger.console(f"[{self.name}] 廣告無法關閉，請手動關閉後再收")
                self.logger.event("ad_trapped", app=self.key)
                return False
            self._after_ad_cleanup()
            return True
        if self._looks_like_dialog(snapshot) or not self._has_app_chrome(snapshot):
```

### 1-2

定位：`git grep -n -F 'attempts: dict[str, int] = {}' -- reward_collector/apps/base.py`

原本：

```python
        attempts: dict[str, int] = {}
        info_hits: dict[str, int] = {}  # "no ad available" help dialogs per button
        consecutive_no_fill = 0
        for tab in self.collection_tabs or ("",):
            if tab:
                self.open_tab(tab)
```

改成：

```python
        attempts: dict[str, int] = {}
        info_hits: dict[str, int] = {}  # "no ad available" help dialogs per button
        consecutive_no_fill = 0
        self.clean_restarts = 0
        self.ad_trapped = False
        for tab in self.collection_tabs or ("",):
            if tab:
                self.open_tab(tab)
```

### 1-3

定位：`git grep -n -F 'if candidate is None:' -- reward_collector/apps/base.py`

原本：

```python
                        break
                    snapshot = self.capture(f"collect_{tab or 'home'}_{index}_retry{retries}")
                    candidate = self._pick_reward(snapshot, attempts)
                if candidate is None:
                    result.skipped_reason = result.skipped_reason or "no reward candidate on screen"
                    self.logger.event(
```

改成：

```python
                        break
                    snapshot = self.capture(f"collect_{tab or 'home'}_{index}_retry{retries}")
                    candidate = self._pick_reward(snapshot, attempts)
                if self.ad_trapped:
                    result.skipped_reason = "ad could not be closed (left to the user)"
                    return
                if candidate is None:
                    result.skipped_reason = result.skipped_reason or "no reward candidate on screen"
                    self.logger.event(
```

## 步驟 2：新增檔案 `tests/test_clean_restart.py`

建立這個檔案，內容完全照抄：

```python
"""A leftover ad Back cannot leave: restart the app up to 5 times, then leave it to the user."""
from __future__ import annotations

import unittest
from types import SimpleNamespace
from unittest.mock import patch

from tests.test_p0_fixes import FakeAdb, make_bitwalk, snap

AD = snap([("廣 告", 30, 2600, 90, 2640)], activity="com.mbridge.msdk.MBRewardVideoActivity")


class RestartAdb(FakeAdb):
    def __init__(self):
        super().__init__()
        self.restarts = 0

    def restart_app(self, package):
        self.restarts += 1


def make_app(outcome):
    app = make_bitwalk()
    events: list[str] = []
    app.logger = SimpleNamespace(event=lambda name, **k: events.append(name), console=lambda *a, **k: None)
    app.adb = RestartAdb()
    app.launch_wait = 0.0
    app.handle_ad = lambda assume_ad=False: outcome
    app._looks_like_ad = lambda snapshot: True
    app.dismiss_popups = lambda: None
    return app, events


class CleanRestartTest(unittest.TestCase):
    def test_restarts_then_traps(self):
        app, events = make_app("ad_timeout")
        with patch("reward_collector.apps.base.time.sleep", lambda *_: None):
            results = [app._recover_main_screen(AD) for _ in range(6)]
        self.assertEqual(results, [True] * 5 + [False])
        self.assertEqual(app.adb.restarts, 5)
        self.assertTrue(app.ad_trapped)
        self.assertIn("ad_trapped", events)

    def test_closed_ad_does_not_restart(self):
        app, events = make_app("ad_closed")
        with patch("reward_collector.apps.base.time.sleep", lambda *_: None):
            self.assertTrue(app._recover_main_screen(AD))
        self.assertEqual(app.adb.restarts, 0)
        self.assertFalse(app.ad_trapped)


if __name__ == "__main__":
    unittest.main()
```

## 自我檢查

```
git status --short
git diff --stat
```

只應該改到／新增這些檔案：`reward_collector/apps/base.py`、`tests/test_clean_restart.py`。多了別的檔案就還原（`git checkout -- <檔案>`）。

## 結束：提交、推送、等雲端測試

```
git add "reward_collector/apps/base.py" "tests/test_clean_restart.py"
git commit -m "feat(ads): restart the app when a leftover ad cannot be left; then hand it to the user (S9)"
git push origin HEAD:feat/pc-sync-phone
gh run list --branch feat/pc-sync-phone -L 1
gh run watch <上一行的 run-id> --exit-status
```

確認 `gh run list` 那一筆的標題是剛剛的提交（不是就等 1 分鐘再 list 一次）。`gh run watch` 只執行一次。

### 測試失敗時

```
gh run view <run-id> --log-failed | grep -n "FAIL\|ERROR\|Error\|assert" | head -40
```

只看失敗測試的檔名、行號與訊息，用 `sed -n` 讀那附近 ±15 行，對照本階段的「改成」找出抄錯的地方修正。修正提交訊息用 `fix: <原因> (S9-fix)`，再推送、再 watch。**最多修 3 次**；還失敗就在回報寫出錯誤訊息後停止。

雲端測試通過後回報「第 9 階段完成」，停止。
