# 第 12 階段：BITWALK 用 mBTC 餘額確認獎勵

先讀共同規則：`git show origin/main:docs/kilo-local-pc-sync/00_共同規則.md`

## 背景

廣告結束不等於有給獎勵。BITWALK 畫面上讀得到 mBTC 餘額時，餘額有增加（或出現獎勵對話框）才計入獎勵；讀不到就維持原本做法。兩個舊測試用同一張靜態截圖，要關掉這個檢查。

## 開始

```
git fetch origin
git checkout -B kilo-pc-s12 origin/feat/pc-sync-phone
git log --oneline -3
```

最新提交訊息應該含 `(S11)`（或 `(S11-fix)`）。沒有就停下來回報，不要自己補做前一階段。

## 步驟 1：修改 `reward_collector/apps/base.py`（2 處）

每一處：先執行「定位」那行的 `git grep` 找行號，再用 `sed -n` 讀附近 ±25 行，把「原本」整段換成「改成」（縮排要完全一樣）。

### 1-1

定位：`git grep -n -F '"""App-specific last check on a reward candidate (default: allowed)."""' -- reward_collector/apps/base.py`

原本：

```python
        """App-specific last check on a reward candidate (default: allowed)."""
        return True

    def _late_ad_rewarded(self, outcome: str, before: Snapshot, label: str) -> bool:
        """Whether a late-starting ad really paid (default: it ended normally).
        Apps that can verify the reward (LINE 散步趣) override this."""
```

改成：

```python
        """App-specific last check on a reward candidate (default: allowed)."""
        return True

    # The app's balance on screen, group 1 the number (BITWALK "0.123 mBTC").
    # When it can be read before and after an ad, the reward counts only if it
    # rose (phone RewardConfirmation: an ad ending is not a payment).
    balance_pattern: re.Pattern[str] | None = None

    def _balance(self, snapshot: Snapshot) -> float | None:
        if self.balance_pattern is None:
            return None
        for line in snapshot.ocr.lines:
            match = self.balance_pattern.search(line.text)
            if not match:
                continue
            raw = re.sub(r"\s+", "", match.group(1)).replace("·", ".").replace("．", ".")
            try:
                return float(raw)
            except ValueError:
                continue
        return None

    def _ad_reward_confirmed(self, before: Snapshot, label: str) -> bool:
        was = self._balance(before)
        if was is None:
            return True
        after = self.capture(label)
        now = self._balance(after)
        if now is None or now > was or self._looks_like_dialog(after):
            return True
        self.logger.console(f"[{self.name}] 廣告結束但餘額沒有增加（{was:g}），不計入獎勵")
        self.logger.event("reward_unconfirmed", app=self.key, before=was, after=now)
        return False

    def _late_ad_rewarded(self, outcome: str, before: Snapshot, label: str) -> bool:
        """Whether a late-starting ad really paid (default: it ended normally).
        Apps that can verify the reward (LINE 散步趣) override this."""
```

### 1-2

定位：`git grep -n -F 'elif outcome == "confirmed":' -- reward_collector/apps/base.py`

原本：

```python
                    if outcome in ("ad_closed", "ad_ended"):
                        result.ads_closed += 1
                    self._after_ad_cleanup()
                    if outcome in ("ad_closed", "ad_ended"):
                        self._reward_done(result, "ad")
                elif outcome == "confirmed":
                    self._reward_done(result, "confirmed")
```

改成：

```python
                    if outcome in ("ad_closed", "ad_ended"):
                        result.ads_closed += 1
                    self._after_ad_cleanup()
                    if outcome in ("ad_closed", "ad_ended") and self._ad_reward_confirmed(
                        snapshot, f"confirm_{tab or 'home'}_{index}"
                    ):
                        self._reward_done(result, "ad")
                elif outcome == "confirmed":
                    self._reward_done(result, "confirmed")
```

## 步驟 2：修改 `reward_collector/apps/bitwalk.py`（2 處）

每一處：先執行「定位」那行的 `git grep` 找行號，再用 `sed -n` 讀附近 ±25 行，把「原本」整段換成「改成」（縮排要完全一樣）。

### 2-1

定位：`git grep -n -F 'from __future__ import annotations' -- reward_collector/apps/bitwalk.py`

原本：

```python
from __future__ import annotations

from .base import BaseApp
```

改成：

```python
from __future__ import annotations

import re

from .base import BaseApp
```

### 2-2

定位：`git grep -n -F '# from 50). Keep going until the button is gone or stops responding, or the' -- reward_collector/apps/bitwalk.py`

原本：

```python
    # from 50). Keep going until the button is gone or stops responding, or the
    # user stops the run; these are only safety caps above that daily limit.
    max_rewards = 60
    max_repeat_per_target = 50
```

改成：

```python
    # from 50). Keep going until the button is gone or stops responding, or the
    # user stops the run; these are only safety caps above that daily limit.
    max_rewards = 60
    # Balance on the 步行 page; a rewarded ad must raise it (phone AppProfile).
    balance_pattern = re.compile(r"(\d+\s*[.·．]\s*\d+)\s*mBTC", re.IGNORECASE)
    max_repeat_per_target = 50
```

## 步驟 3：新增檔案 `tests/test_balance_confirm.py`

建立這個檔案，內容完全照抄：

```python
"""BITWALK: an ad counts as a reward only if the mBTC balance rose (phone RewardConfirmation)."""
from __future__ import annotations

import unittest
from types import SimpleNamespace

from tests.test_p0_fixes import BITWALK_TABS, make_bitwalk, snap


def screen(balance_text):
    return snap(BITWALK_TABS + [(balance_text, 400, 600, 820, 680)])


class BalanceConfirmTest(unittest.TestCase):
    def setUp(self):
        self.app = make_bitwalk()
        self.events = []
        self.app.logger = SimpleNamespace(
            event=lambda name, **k: self.events.append(name), console=lambda *a, **k: None
        )

    def test_reads_balance(self):
        self.assertEqual(self.app._balance(screen("0.1234 mBTC")), 0.1234)
        self.assertEqual(self.app._balance(screen("0 . 1234 mBTC")), 0.1234)
        self.assertIsNone(self.app._balance(screen("步數 5000")))

    def test_rise_confirms(self):
        self.app.capture = lambda label: screen("0.1300 mBTC")
        self.assertTrue(self.app._ad_reward_confirmed(screen("0.1234 mBTC"), "confirm"))

    def test_same_balance_is_not_a_reward(self):
        self.app.capture = lambda label: screen("0.1234 mBTC")
        self.assertFalse(self.app._ad_reward_confirmed(screen("0.1234 mBTC"), "confirm"))
        self.assertIn("reward_unconfirmed", self.events)

    def test_unreadable_balance_keeps_old_behaviour(self):
        self.app.capture = lambda label: screen("步數 5000")
        self.assertTrue(self.app._ad_reward_confirmed(screen("0.1234 mBTC"), "confirm"))
        self.assertTrue(self.app._ad_reward_confirmed(screen("步數 5000"), "confirm"))


if __name__ == "__main__":
    unittest.main()
```

## 步驟 4：修改 `tests/test_p1_fixes.py`（1 處）

每一處：先執行「定位」那行的 `git grep` 找行號，再用 `sed -n` 讀附近 ±25 行，把「原本」整段換成「改成」（縮排要完全一樣）。

### 4-1

定位：`git grep -n -F 'def make_app(app_cls):' -- tests/test_p1_fixes.py`

原本：

```python

def make_app(app_cls):
    app = app_cls.__new__(app_cls)
    app.width, app.height = W, H
    app.logger = SimpleNamespace(event=lambda *a, **k: None, console=lambda *a, **k: None)
    app.control = Control(enabled=False)
```

改成：

```python

def make_app(app_cls):
    app = app_cls.__new__(app_cls)
    # Static test screens never raise BITWALK's mBTC: the balance check has its
    # own tests (test_balance_confirm).
    app.balance_pattern = None
    app.width, app.height = W, H
    app.logger = SimpleNamespace(event=lambda *a, **k: None, console=lambda *a, **k: None)
    app.control = Control(enabled=False)
```

## 步驟 5：修改 `tests/test_pause_resume.py`（1 處）

每一處：先執行「定位」那行的 `git grep` 找行號，再用 `sed -n` 讀附近 ±25 行，把「原本」整段換成「改成」（縮排要完全一樣）。

### 5-1

定位：`git grep -n -F 'def make_bitwalk(control=None):' -- tests/test_pause_resume.py`

原本：

```python

def make_bitwalk(control=None):
    app = BitWalkApp.__new__(BitWalkApp)
    app.width, app.height = 1220, 2712
    app.logger = SimpleNamespace(event=lambda *a, **k: None, console=lambda *a, **k: None)
    app.control = control or Control(enabled=False)
```

改成：

```python

def make_bitwalk(control=None):
    app = BitWalkApp.__new__(BitWalkApp)
    # Static test screens: the mBTC balance check (test_balance_confirm) is off here.
    app.balance_pattern = None
    app.width, app.height = 1220, 2712
    app.logger = SimpleNamespace(event=lambda *a, **k: None, console=lambda *a, **k: None)
    app.control = control or Control(enabled=False)
```

## 自我檢查

```
git status --short
git diff --stat
```

只應該改到／新增這些檔案：`reward_collector/apps/base.py`、`reward_collector/apps/bitwalk.py`、`tests/test_balance_confirm.py`、`tests/test_p1_fixes.py`、`tests/test_pause_resume.py`。多了別的檔案就還原（`git checkout -- <檔案>`）。

## 結束：提交、推送、等雲端測試

```
git add "reward_collector/apps/base.py" "reward_collector/apps/bitwalk.py" "tests/test_balance_confirm.py" "tests/test_p1_fixes.py" "tests/test_pause_resume.py"
git commit -m "feat(rewards): count a BITWALK ad only when mBTC rose (S12)"
git push origin HEAD:feat/pc-sync-phone
gh run list --branch feat/pc-sync-phone -L 1
gh run watch <上一行的 run-id> --exit-status
```

確認 `gh run list` 那一筆的標題是剛剛的提交（不是就等 1 分鐘再 list 一次）。`gh run watch` 只執行一次。

### 測試失敗時

```
gh run view <run-id> --log-failed | grep -n "FAIL\|ERROR\|Error\|assert" | head -40
```

只看失敗測試的檔名、行號與訊息，用 `sed -n` 讀那附近 ±15 行，對照本階段的「改成」找出抄錯的地方修正。修正提交訊息用 `fix: <原因> (S12-fix)`，再推送、再 watch。**最多修 3 次**；還失敗就在回報寫出錯誤訊息後停止。

雲端測試通過後回報「第 12 階段完成」，停止。
