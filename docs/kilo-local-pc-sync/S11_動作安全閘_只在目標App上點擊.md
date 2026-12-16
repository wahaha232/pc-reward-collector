# 第 11 階段：動作安全閘：只在目標 App 上點擊

先讀共同規則：`git show origin/main:docs/kilo-local-pc-sync/00_共同規則.md`

## 背景

手機曾在別的 App 上連按 4 分鐘返回。新增 `action_gate.py`：點擊／滑動只在前景是目標 App 時執行；返回鍵只用在目標 App、剛判定的導流頁、Meta 廣告宿主，桌面與系統畫面一律不按。用 `GatedAdb` 包住 `BaseApp.adb`。

## 開始

```
git fetch origin
git checkout -B kilo-pc-s11 origin/feat/pc-sync-phone
git log --oneline -3
```

最新提交訊息應該含 `(S10)`（或 `(S10-fix)`）。沒有就停下來回報，不要自己補做前一階段。

## 步驟 1：新增檔案 `reward_collector/action_gate.py`

建立這個檔案，內容完全照抄：

```python
"""Whether the collector may act on what is in front right now (phone ActionGate).

A tap on a screen that does not belong to the target app is how a non-reward
app gets operated by mistake (phone 2026-11-12: HAHAGO received Back presses
for four minutes while the collector believed it was in LINE). The only safe
rule is positive identification: a tap needs the foreground to be the target
package; an unidentified foreground is treated as foreign.

Back on another app is allowed only on the exact package the run judged to be
its ad's redirect a moment ago, never on a launcher or system surface, and
never on an app the run knows nothing about - that is the user's.
"""
from __future__ import annotations

import time
from typing import Callable

ALLOW = "allow"
DENY = "deny"
UNKNOWN = "unknown"

TAP = "tap"
BACK = "back"

# A redirect judged a moment ago may take Back for this long.
BACK_AUTHORIZATION_SECONDS = 10.0


def decide(
    action: str,
    foreground: str | None,
    target: str,
    back_authorized: str | None = None,
    protected_surface: Callable[[str], bool] = lambda package: False,
    ad_host: str | None = None,
) -> str:
    fg = (foreground or "").strip()
    host = (ad_host or "").strip()
    if action == TAP:
        if not fg:
            return UNKNOWN
        if fg == target or (host and fg == host):
            return ALLOW
        return DENY
    if action == BACK:
        if not fg:
            return UNKNOWN
        if fg == target:
            return ALLOW
        if protected_surface(fg):
            return DENY
        if back_authorized and fg == back_authorized.strip():
            return ALLOW
        if host and fg == host:
            return ALLOW
        return DENY
    return ALLOW


class GatedAdb:
    """Wraps Adb: tap / swipe / BACK go through decide(); everything else passes through."""

    def __init__(self, adb, target: str, logger, app_key: str, protected_surface: Callable[[str], bool]):
        self._adb = adb
        self._target = target
        self._logger = logger
        self._app_key = app_key
        self._protected = protected_surface
        self._back_package: str | None = None
        self._back_until = 0.0
        self.ad_host: str | None = None

    def __getattr__(self, name):
        return getattr(self._adb, name)

    def authorize_back(self, package: str) -> None:
        """The run judged `package` to be its ad's redirect: Back may close it shortly."""
        self._back_package = package
        self._back_until = time.monotonic() + BACK_AUTHORIZATION_SECONDS

    def _foreground_package(self) -> str:
        try:
            return self._adb.foreground().package or ""
        except Exception:  # noqa: BLE001 - an unreadable foreground is "unknown"
            return ""

    def _allowed(self, action: str, detail: dict) -> bool:
        fg = self._foreground_package()
        back_ok = self._back_package if time.monotonic() < self._back_until else None
        decision = decide(action, fg, self._target, back_ok, self._protected, self.ad_host)
        if decision == ALLOW:
            return True
        self._logger.event(
            "action_denied", app=self._app_key, action=action, foreground=fg, decision=decision, **detail
        )
        return False

    def tap(self, x: int, y: int) -> None:
        if self._allowed(TAP, {"x": x, "y": y}):
            self._adb.tap(x, y)

    def swipe(self, x1: int, y1: int, x2: int, y2: int, duration_ms: int = 300) -> None:
        if self._allowed(TAP, {"x": x1, "y": y1}):
            self._adb.swipe(x1, y1, x2, y2, duration_ms)

    def keyevent(self, key: str) -> None:
        if key != "BACK" or self._allowed(BACK, {}):
            self._adb.keyevent(key)
```

## 步驟 2：修改 `reward_collector/apps/base.py`（7 處）

每一處：先執行「定位」那行的 `git grep` 找行號，再用 `sed -n` 讀附近 ±25 行，把「原本」整段換成「改成」（縮排要完全一樣）。

### 2-1

定位：`git grep -n -F 'from dataclasses import dataclass, field' -- reward_collector/apps/base.py`

原本：

```python
from dataclasses import dataclass, field
from pathlib import Path

from ..adb import Adb, AdbError
from ..ad_actions import is_next_ad_label
from ..close_detection import close_token, is_edge_position, is_store_cta, score_close
```

改成：

```python
from dataclasses import dataclass, field
from pathlib import Path

from ..action_gate import GatedAdb
from ..adb import Adb, AdbError
from ..ad_actions import is_next_ad_label
from ..close_detection import close_token, is_edge_position, is_store_cta, score_close
```

### 2-2

定位：`git grep -n -F 'ocr_scale = 2.0' -- reward_collector/apps/base.py`

原本：

```python
    ocr_scale = 2.0

    def __init__(self, adb: Adb, logger: RunLog, control: Control | None = None):
        self.adb = adb
        self.logger = logger
        self.control = control or Control(enabled=False)
        self.out_dir = logger.app_dir(self.key)
```

改成：

```python
    ocr_scale = 2.0

    def __init__(self, adb: Adb, logger: RunLog, control: Control | None = None):
        # Every tap / swipe / BACK must be on the target app (phone ActionGate).
        self.adb = GatedAdb(
            adb,
            self.package,
            logger,
            self.key,
            protected_surface=lambda package: classify_destination(package, self.package) == "SYSTEM",
        )
        self.logger = logger
        self.control = control or Control(enabled=False)
        self.out_dir = logger.app_dir(self.key)
```

### 2-3

定位：`git grep -n -F 'def recover_to_app(self) -> None:' -- reward_collector/apps/base.py`

原本：

```python
            self.recover_to_app()
        return True

    def recover_to_app(self) -> None:
        try:
            self.adb.launch(self.package)
```

改成：

```python
            self.recover_to_app()
        return True

    def _authorize_back(self, package: str) -> None:
        """Let the next BACK close `package`, judged to be this run's redirect."""
        authorize = getattr(self.adb, "authorize_back", None)
        if authorize is not None:
            authorize(package)

    def _set_ad_host(self, package: str | None) -> None:
        if hasattr(self.adb, "ad_host"):
            self.adb.ad_host = package

    def recover_to_app(self) -> None:
        try:
            self.adb.launch(self.package)
```

### 2-4

定位：`git grep -n -F 'self.logger.console(f"[{self.name}] 攔截跳轉（{kind}）：{foreground.package}")' -- reward_collector/apps/base.py`

原本：

```python
            if should_block_redirect(foreground.package, self.package):
                self.logger.console(f"[{self.name}] 攔截跳轉（{kind}）：{foreground.package}")
                self.logger.event("blocked_redirect", app=self.key, package=foreground.package, kind=kind)
                self.adb.keyevent("BACK")
                time.sleep(1.5)
                self.recover_to_app()
```

改成：

```python
            if should_block_redirect(foreground.package, self.package):
                self.logger.console(f"[{self.name}] 攔截跳轉（{kind}）：{foreground.package}")
                self.logger.event("blocked_redirect", app=self.key, package=foreground.package, kind=kind)
                self._authorize_back(foreground.package)
                self.adb.keyevent("BACK")
                time.sleep(1.5)
                self.recover_to_app()
```

### 2-5

定位：`git grep -n -F 'self._prune_ad_shots(shots, outcome)' -- reward_collector/apps/base.py`

原本：

```python
                self._prune_ad_shots(shots, outcome)

    def _handle_ad(self, assume_ad: bool = False) -> str:
        start = time.monotonic()
        deadline = start + self.ad_timeout
        segment_start = start
```

改成：

```python
                self._prune_ad_shots(shots, outcome)

    def _handle_ad(self, assume_ad: bool = False) -> str:
        self._set_ad_host(None)
        start = time.monotonic()
        deadline = start + self.ad_timeout
        segment_start = start
```

### 2-6

定位：`git grep -n -F 'if remote_ad:' -- reward_collector/apps/base.py`

原本：

```python
            if remote_ad:
                # Meta's ad drawn inside Facebook: handle it like an in-app ad.
                ad_seen = True
                if not remote_host_logged:
                    remote_host_logged = True
                    self.logger.event(
```

改成：

```python
            if remote_ad:
                # Meta's ad drawn inside Facebook: handle it like an in-app ad.
                ad_seen = True
                self._set_ad_host(foreground.package)
                if not remote_host_logged:
                    remote_host_logged = True
                    self.logger.event(
```

### 2-7

定位：`git grep -n -F 'if self.adb.foreground().package == self.package:' -- reward_collector/apps/base.py`

原本：

```python
                        activity=foreground.activity,
                        kind=kind,
                    )
                    self.adb.keyevent("BACK")
                    time.sleep(1.5)
                    if self.adb.foreground().package == self.package:
```

改成：

```python
                        activity=foreground.activity,
                        kind=kind,
                    )
                    self._authorize_back(foreground.package)
                    self.adb.keyevent("BACK")
                    time.sleep(1.5)
                    if self.adb.foreground().package == self.package:
```

## 步驟 3：新增檔案 `tests/test_action_gate.py`

建立這個檔案，內容完全照抄：

```python
"""Taps / swipes / BACK only on the target app (phone ActionGate)."""
from __future__ import annotations

import unittest
from types import SimpleNamespace

from reward_collector.action_gate import ALLOW, BACK, DENY, TAP, UNKNOWN, GatedAdb, decide
from reward_collector.adb import Foreground

TARGET = "jp.paddleinc.walk"


class DecideTest(unittest.TestCase):
    def test_tap(self):
        self.assertEqual(decide(TAP, TARGET, TARGET), ALLOW)
        self.assertEqual(decide(TAP, "com.whatsapp", TARGET), DENY)
        self.assertEqual(decide(TAP, "", TARGET), UNKNOWN)
        self.assertEqual(decide(TAP, "com.facebook.katana", TARGET, ad_host="com.facebook.katana"), ALLOW)

    def test_back(self):
        self.assertEqual(decide(BACK, TARGET, TARGET), ALLOW)
        self.assertEqual(decide(BACK, "com.android.vending", TARGET, back_authorized="com.android.vending"), ALLOW)
        self.assertEqual(decide(BACK, "com.android.chrome", TARGET, back_authorized="com.android.vending"), DENY)
        self.assertEqual(decide(BACK, "com.whatsapp", TARGET), DENY)
        launcher = lambda package: package == "com.miui.home"
        self.assertEqual(
            decide(BACK, "com.miui.home", TARGET, back_authorized="com.miui.home", protected_surface=launcher), DENY
        )


class FakeRawAdb:
    def __init__(self, package):
        self.package = package
        self.taps, self.keys, self.swipes = [], [], []

    def foreground(self):
        return Foreground(self.package, "Main")

    def tap(self, x, y):
        self.taps.append((x, y))

    def swipe(self, *args):
        self.swipes.append(args)

    def keyevent(self, key):
        self.keys.append(key)

    def screen_size(self):
        return 1220, 2712


def gated(package):
    raw = FakeRawAdb(package)
    events = []
    logger = SimpleNamespace(event=lambda name, **k: events.append((name, k)))
    return raw, GatedAdb(raw, TARGET, logger, "bitwalk", protected_surface=lambda p: p == "com.miui.home"), events


class GatedAdbTest(unittest.TestCase):
    def test_tap_on_target_passes(self):
        raw, adb, events = gated(TARGET)
        adb.tap(10, 20)
        adb.swipe(1, 2, 3, 4)
        self.assertEqual(raw.taps, [(10, 20)])
        self.assertEqual(len(raw.swipes), 1)
        self.assertEqual(events, [])

    def test_tap_on_other_app_is_denied(self):
        raw, adb, events = gated("com.whatsapp")
        adb.tap(10, 20)
        adb.keyevent("BACK")
        self.assertEqual(raw.taps, [])
        self.assertEqual(raw.keys, [])
        self.assertEqual([name for name, _ in events], ["action_denied", "action_denied"])

    def test_authorized_redirect_back(self):
        raw, adb, events = gated("com.android.vending")
        adb.authorize_back("com.android.vending")
        adb.keyevent("BACK")
        self.assertEqual(raw.keys, ["BACK"])

    def test_launcher_never_gets_back(self):
        raw, adb, events = gated("com.miui.home")
        adb.authorize_back("com.miui.home")
        adb.keyevent("BACK")
        self.assertEqual(raw.keys, [])

    def test_other_keys_and_calls_pass_through(self):
        raw, adb, events = gated("com.whatsapp")
        adb.keyevent("WAKEUP")
        self.assertEqual(raw.keys, ["WAKEUP"])
        self.assertEqual(adb.screen_size(), (1220, 2712))


if __name__ == "__main__":
    unittest.main()
```

## 自我檢查

```
git status --short
git diff --stat
```

只應該改到／新增這些檔案：`reward_collector/action_gate.py`、`reward_collector/apps/base.py`、`tests/test_action_gate.py`。多了別的檔案就還原（`git checkout -- <檔案>`）。

## 結束：提交、推送、等雲端測試

```
git add "reward_collector/action_gate.py" "reward_collector/apps/base.py" "tests/test_action_gate.py"
git commit -m "feat(safety): action gate - taps and Back only on the target app (S11)"
git push origin HEAD:feat/pc-sync-phone
gh run list --branch feat/pc-sync-phone -L 1
gh run watch <上一行的 run-id> --exit-status
```

確認 `gh run list` 那一筆的標題是剛剛的提交（不是就等 1 分鐘再 list 一次）。`gh run watch` 只執行一次。

### 測試失敗時

```
gh run view <run-id> --log-failed | grep -n "FAIL\|ERROR\|Error\|assert" | head -40
```

只看失敗測試的檔名、行號與訊息，用 `sed -n` 讀那附近 ±15 行，對照本階段的「改成」找出抄錯的地方修正。修正提交訊息用 `fix: <原因> (S11-fix)`，再推送、再 watch。**最多修 3 次**；還失敗就在回報寫出錯誤訊息後停止。

雲端測試通過後回報「第 11 階段完成」，停止。
