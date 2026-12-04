# PC 版守衛同步手機 1.2.64：全部提示詞（S1～S17 合併版，2026-12-04）

> **本地模型注意：這個檔案很大，不要整檔讀。** 一次只讀「共同規則」＋自己那一個階段：
> ```
> git show "origin/main:docs/kilo-local-pc-sync/ALL_全部階段.md" | sed -n '/^# 共同規則/,/^# 第 1 階段/p'
> git show "origin/main:docs/kilo-local-pc-sync/ALL_全部階段.md" | sed -n '/^# 第 N 階段/,/^# 第 N+1 階段/p'
> ```
> （N 換成階段號；第 17 階段用 `sed -n '/^# 第 17 階段/,$p'`。）各階段內容與同資料夾的 `SN_*.md` 完全相同。

## 目錄

- 第 1 階段：補 7 張廣告角落範本
- 第 2 階段：繼續觀看確認框
- 第 3 階段：InMobi 廣告 60 秒上限
- 第 4 階段：導流按返回後先確認
- 第 5 階段：只剩 Skip to Google Play 時 8 秒離開
- 第 6 階段：Mintegral 空白廣告提早放棄
- 第 7 階段：畫面 60 秒不動＝卡住
- 第 8 階段：晚到的廣告等到 20 秒
- 第 9 階段：關不掉的廣告：重開 App，最後交給使用者
- 第 10 階段：Facebook 裡的 Meta 廣告當廣告處理
- 第 11 階段：動作安全閘：只在目標 App 上點擊
- 第 12 階段：BITWALK 用 mBTC 餘額確認獎勵
- 第 13 階段：avoid 詞同步
- 第 14 階段：執行報告與今天累計
- 第 15 階段：run --telegram
- 第 16 階段：每天定時收取（工作排程器）
- 第 17 階段：版號 0.2.6 → 雲端測試 → 回報

# 共同規則

## 目標
把手機守衛 1.2.64 的 16 項改進移植到 PC 版守衛（本 repo，Python）。每個階段的程式碼都已經寫好、在本機測試通過過：**照抄提示詞裡的「新增檔案」與「原本 → 改成」，不要自己改寫或「優化」。**

## 絕對規則
- 禁止使用雲端 AI 寫程式；只用本地模型。
- 只改提示詞列出的檔案。不改提示詞沒提到的程式。
- 本機**不執行** python、pytest、pip、gradlew；測試一律靠推送後的 GitHub Actions（約 4 分鐘）。
- 上下文只有 48K：不要整檔讀取。用 `git grep -n "<定位字串>" -- <檔案>` 找行號，再 `sed -n '起,迄p' <檔案>` 讀 ±25 行。
- 「原本」區塊必須在檔案裡**剛好出現一次**；找不到或出現多次就停下來回報，不要猜。
- 縮排一律 4 個空白，不用 Tab；中文、標點、引號照抄。
- 每個階段開新對話；做完、雲端測試通過、回報後就停止。

## 分支
所有階段都在 `feat/pc-sync-phone`：
```
git fetch origin
git checkout -B kilo-pc-sN origin/feat/pc-sync-phone
...修改...
git push origin HEAD:feat/pc-sync-phone
```
不要推到 main、不要合併、不要發版、不要打標籤。

## 提交訊息
- 完成提交必須含 `(Sn)`（n 為階段號），一個階段只有一個 `(Sn)` 提交。
- 修正提交用 `(Sn-fix)`，不能含 `(Sn)`。

## 雲端測試
推送任何分支都會自動跑 `.github/workflows/tests.yml`（Windows、Python 3.12、全部單元測試）。
```
gh run list --branch feat/pc-sync-phone -L 1
gh run watch <run-id> --exit-status
```
`gh run watch` 只執行一次，不要反覆查詢。失敗時：`gh run view <run-id> --log-failed`，只修本階段抄錯的地方，最多 3 次。

# 第 1 階段：補 7 張廣告角落範本

先讀本檔開頭的「共同規則」。

## 背景

手機 1.2.64 用 10 張角落範本找廣告的 X／>>，PC 只有 3 張。7 張 PNG 已經放進分支（`reward_collector/assets/templates/`），這階段只改 `vision.py` 的清單與「細箭頭／細 X 從畫面頂端開始找」，並加測試。

## 開始

```
git fetch origin
git checkout -B kilo-pc-s1 origin/feat/pc-sync-phone
git log --oneline -3
```

## 步驟 1：修改 `reward_collector/vision.py`（3 處）

每一處：先執行「定位」那行的 `git grep` 找行號，再用 `sed -n` 讀附近 ±25 行，把「原本」整段換成「改成」（縮排要完全一樣）。

### 1-1

定位：`git grep -n -F '# Real ad-SDK round buttons cropped from runtime screenshots (1220px-wide screen).' -- reward_collector/vision.py`

原本：

```python
# Real ad-SDK round buttons cropped from runtime screenshots (1220px-wide screen).
# kind -> template file names. "next" is the >> skip arrow, "close" is the X.
CORNER_TEMPLATES = {
    "next": ("next_circle.png",),
    "close": ("close_circle.png",),
}
CORNER_TEMPLATE_BASE_WIDTH = 1220
CORNER_THRESHOLD = 0.78
```

改成：

```python
# Real ad-SDK round buttons cropped from runtime screenshots (1220px-wide screen).
# kind -> template file names. "next" is the >> skip arrow, "close" is the X.
CORNER_TEMPLATES = {
    "next": ("next_circle.png", "skip_bar.png", "chevron_circle.png", "thin_chevron.png"),
    "close": ("close_circle.png", "thin_close.png", "outline_close.png", "ring_close.png", "edge_close.png"),
}
# Mintegral's thin > / X sit level with the status bar (y ~ 88), above the
# top-right box: search that box from y = 0 for these (phone 1.2.64).
CORNER_FROM_SCREEN_TOP = frozenset({"chevron_circle.png", "thin_chevron.png", "thin_close.png"})
CORNER_TEMPLATE_BASE_WIDTH = 1220
CORNER_THRESHOLD = 0.78
```

### 1-2

定位：`git grep -n -F '# X buttons may be top-left; >> skip arrows sit top-right.' -- reward_collector/vision.py`

原本：

```python
                # X buttons may be top-left; >> skip arrows sit top-right.
                if kind == "next" and region_index == 1:
                    continue
                roi = image[y1:y2, x1:x2]
                for factor in (0.85, 1.0, 1.15):
                    size = max(12, round(template.shape[1] * base * factor))
                    if size >= roi.shape[0] or size >= roi.shape[1]:
```

改成：

```python
                # X buttons may be top-left; >> skip arrows sit top-right.
                if kind == "next" and region_index == 1:
                    continue
                y_start = 0 if (region_index == 0 and name in CORNER_FROM_SCREEN_TOP) else y1
                roi = image[y_start:y2, x1:x2]
                for factor in (0.85, 1.0, 1.15):
                    size = max(12, round(template.shape[1] * base * factor))
                    if size >= roi.shape[0] or size >= roi.shape[1]:
```

### 1-3

定位：`git grep -n -F 'left, top = x1 + location[0], y1 + location[1]' -- reward_collector/vision.py`

原本：

```python
                    _, score, _, location = cv2.minMaxLoc(result)
                    if score < threshold:
                        continue
                    left, top = x1 + location[0], y1 + location[1]
                    found.append(CornerButton(kind, Bounds(left, top, left + size, top + size), float(score)))
    buttons: list[CornerButton] = []
    for button in sorted(found, key=lambda item: item.score, reverse=True):
```

改成：

```python
                    _, score, _, location = cv2.minMaxLoc(result)
                    if score < threshold:
                        continue
                    left, top = x1 + location[0], y_start + location[1]
                    found.append(CornerButton(kind, Bounds(left, top, left + size, top + size), float(score)))
    buttons: list[CornerButton] = []
    for button in sorted(found, key=lambda item: item.score, reverse=True):
```

## 步驟 2：新增檔案 `tests/test_corner_templates.py`

建立這個檔案，內容完全照抄：

```python
"""Corner templates copied from the phone guard 1.2.64 (assets/templates).

Each glyph is pasted on a plain grey 1220x2712 screen; find_corner_buttons must
report it with the right kind. Thin Mintegral glyphs sit level with the status
bar, so they are searched from y = 0 in the top-right box.
"""
from __future__ import annotations

import tempfile
import unittest
from pathlib import Path

from PIL import Image

from reward_collector.vision import (
    CORNER_FROM_SCREEN_TOP,
    CORNER_TEMPLATES,
    TEMPLATE_DIR,
    find_corner_buttons,
)

W, H = 1220, 2712


class CornerTemplateTest(unittest.TestCase):
    def _screen_with(self, name: str, x: int, y: int) -> Path:
        screen = Image.new("L", (W, H), 128)
        glyph = Image.open(TEMPLATE_DIR / name).convert("L")
        screen.paste(glyph, (x, y))
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        path = Path(tmp.name) / "screen.png"
        screen.save(path)
        return path

    def test_all_template_files_exist(self):
        for names in CORNER_TEMPLATES.values():
            for name in names:
                self.assertTrue((TEMPLATE_DIR / name).exists(), name)

    def test_each_template_is_found_top_right(self):
        for kind, names in CORNER_TEMPLATES.items():
            for name in names:
                with self.subTest(name=name):
                    buttons = find_corner_buttons(self._screen_with(name, 1050, 300))
                    self.assertTrue(buttons, name)
                    self.assertEqual(buttons[0].kind, kind)

    def test_thin_glyph_level_with_status_bar_is_found(self):
        self.assertIn("thin_close.png", CORNER_FROM_SCREEN_TOP)
        buttons = find_corner_buttons(self._screen_with("thin_close.png", 1100, 30))
        self.assertTrue(buttons)
        self.assertEqual(buttons[0].kind, "close")
        self.assertLess(buttons[0].center[1], 95)


if __name__ == "__main__":
    unittest.main()
```

## 自我檢查

```
git status --short
git diff --stat
```

只應該改到／新增這些檔案：`reward_collector/vision.py`、`tests/test_corner_templates.py`。多了別的檔案就還原（`git checkout -- <檔案>`）。

## 結束：提交、推送、等雲端測試

```
git add "reward_collector/vision.py" "tests/test_corner_templates.py"
git commit -m "feat(vision): seven corner templates from the phone guard + from-top search (S1)"
git push origin HEAD:feat/pc-sync-phone
gh run list --branch feat/pc-sync-phone -L 1
gh run watch <上一行的 run-id> --exit-status
```

確認 `gh run list` 那一筆的標題是剛剛的提交（不是就等 1 分鐘再 list 一次）。`gh run watch` 只執行一次。

### 測試失敗時

```
gh run view <run-id> --log-failed | grep -n "FAIL\|ERROR\|Error\|assert" | head -40
```

只看失敗測試的檔名、行號與訊息，用 `sed -n` 讀那附近 ±15 行，對照本階段的「改成」找出抄錯的地方修正。修正提交訊息用 `fix: <原因> (S1-fix)`，再推送、再 watch。**最多修 3 次**；還失敗就在回報寫出錯誤訊息後停止。

雲端測試通過後回報「第 1 階段完成」，停止。

# 第 2 階段：繼續觀看確認框

先讀本檔開頭的「共同規則」。

## 背景

廣告的 X 太早按會跳出「确认关闭？…不会获得任何奖励」，有 确认关闭／继续观看 兩個鈕；不按就永遠卡住（手機 12-03 卡 27 分）。新增 `reward_collector/ad_rules.py`（之後各階段都往裡面加），並在 `_handle_ad` 先按继续观看。

## 開始

```
git fetch origin
git checkout -B kilo-pc-s2 origin/feat/pc-sync-phone
git log --oneline -3
```

最新提交訊息應該含 `(S1)`（或 `(S1-fix)`）。沒有就停下來回報，不要自己補做前一階段。

## 步驟 1：新增檔案 `reward_collector/ad_rules.py`

建立這個檔案，內容完全照抄：

```python
"""Ad rules ported from the phone guard (CollectorRules / AdStuck, 1.2.64).

Pure functions on a Snapshot so they can be unit tested without a phone.
"""
from __future__ import annotations

from .screen import Snapshot, Target
from .ui import normalize_loose

# "确认关闭？…不会获得任何奖励" with 确认关闭 / 继续观看: an X tapped too early.
# Nothing moves until one is pressed (phone 2026-12-03: held 27 minutes).
KEEP_WATCHING_PROMPTS = (
    "确认关闭", "確認關閉", "不会获得任何奖励", "不會獲得任何獎勵", "将不会获得", "將不會獲得",
    "放弃奖励", "放棄獎勵", "lose the reward", "lose your reward",
)
KEEP_WATCHING_BUTTONS = frozenset(
    normalize_loose(term)
    for term in (
        "继续观看", "繼續觀看", "继续观看视频", "繼續觀看影片", "继续", "繼續",
        "resume video", "keep watching", "continue watching",
    )
)
MAX_KEEP_WATCH_TAPS = 3


def find_keep_watching(snapshot: Snapshot) -> Target | None:
    """The 继续观看 button of a "close and lose the reward?" prompt, else None."""
    text = normalize_loose(snapshot.text)
    if not any(normalize_loose(prompt) in text for prompt in KEEP_WATCHING_PROMPTS):
        return None
    for line in snapshot.ocr.lines:
        if normalize_loose(line.text) in KEEP_WATCHING_BUTTONS:
            return Target(text=line.text, bounds=line.bounds, score=100, source="keep_watching")
    return None
```

## 步驟 2：修改 `reward_collector/apps/base.py`（4 處）

每一處：先執行「定位」那行的 `git grep` 找行號，再用 `sed -n` 讀附近 ±25 行，把「原本」整段換成「改成」（縮排要完全一樣）。

### 2-1

定位：`git grep -n -F 'from ..ad_actions import is_next_ad_label' -- reward_collector/apps/base.py`

原本：

```python
from ..ad_actions import is_next_ad_label
from ..close_detection import close_token, is_edge_position, is_store_cta, score_close
from ..control import Control
from ..redirect import classify_destination, is_unsafe_reward_text, should_block_redirect
from ..runlog import RunLog
from ..screen import Snapshot, Target, capture
```

改成：

```python
from ..ad_actions import is_next_ad_label
from ..close_detection import close_token, is_edge_position, is_store_cta, score_close
from ..control import Control
from ..ad_rules import MAX_KEEP_WATCH_TAPS, find_keep_watching
from ..redirect import classify_destination, is_unsafe_reward_text, should_block_redirect
from ..runlog import RunLog
from ..screen import Snapshot, Target, capture
```

### 2-2

定位：`git grep -n -F 'seq_total: int | None = None' -- reward_collector/apps/base.py`

原本：

```python
        seq_total: int | None = None
        back_presses = 0
        install_backs = 0
        paused_mark = self.control.paused_seconds
        while True:
            self.control.checkpoint()
```

改成：

```python
        seq_total: int | None = None
        back_presses = 0
        install_backs = 0
        keep_watch_taps = 0
        paused_mark = self.control.paused_seconds
        while True:
            self.control.checkpoint()
```

### 2-3

定位：`git grep -n -F 'and elapsed >= 4' -- reward_collector/apps/base.py`

原本：

```python
            if self._looks_like_ad(snapshot):
                ad_seen = True

            if (
                ad_seen
                and elapsed >= 4
```

改成：

```python
            if self._looks_like_ad(snapshot):
                ad_seen = True

            keep = find_keep_watching(snapshot)
            if keep is not None and keep_watch_taps < MAX_KEEP_WATCH_TAPS:
                # "确认关闭？…不会获得任何奖励": the X came too early. Keep watching
                # and give the video its full time again (phone 1.2.64).
                keep_watch_taps += 1
                ad_seen = True
                self.logger.console(f"[{self.name}] 廣告問是否放棄獎勵，按「{keep.text}」繼續觀看")
                self.logger.event("ad_keep_watching", app=self.key, center=keep.center, count=keep_watch_taps)
                self.adb.tap(*keep.center)
                time.sleep(1.5)
                now = time.monotonic()
                segment_start = now
                deadline = max(deadline, now + self.ad_timeout)
                continue

            if (
                ad_seen
                and elapsed >= 4
```

### 2-4

定位：`git grep -n -F 'and not self._find_close_targets(check)' -- reward_collector/apps/base.py`

原本：

```python
                        check.foreground.package == self.package
                        and not self._looks_like_ad(check)
                        and not self._find_close_targets(check)
                    ):
                        closed = True
                        break
```

改成：

```python
                        check.foreground.package == self.package
                        and not self._looks_like_ad(check)
                        and not self._find_close_targets(check)
                        and find_keep_watching(check) is None
                    ):
                        closed = True
                        break
```

## 步驟 3：新增檔案 `tests/test_keep_watching.py`

建立這個檔案，內容完全照抄：

```python
"""继续观看 prompt: an ad X tapped too early asks to close and lose the reward."""
from __future__ import annotations

import unittest
from unittest.mock import patch

from reward_collector.ad_rules import find_keep_watching
from tests.test_p0_fixes import BITWALK_TABS, FakeAdb, make_bitwalk, snap

MBRIDGE = "com.mbridge.msdk.reward.player.MBRewardVideoActivity"
PROMPT_CN = [
    ("确认关闭？", 400, 1100, 820, 1160),
    ("关闭后将不会获得任何奖励", 300, 1200, 920, 1250),
    ("确认关闭", 250, 1400, 550, 1460),
    ("继续观看", 670, 1400, 970, 1460),
]


class FindKeepWatchingTest(unittest.TestCase):
    def test_simplified_prompt(self):
        target = find_keep_watching(snap(PROMPT_CN, activity=MBRIDGE))
        self.assertIsNotNone(target)
        self.assertEqual(target.center, (820, 1430))

    def test_traditional_prompt(self):
        lines = [("確認關閉？", 400, 1100, 820, 1160), ("繼 續 觀 看", 670, 1400, 970, 1460)]
        self.assertIsNotNone(find_keep_watching(snap(lines, activity=MBRIDGE)))

    def test_button_without_prompt_is_ignored(self):
        lines = [("繼續觀看", 670, 1400, 970, 1460)]
        self.assertIsNone(find_keep_watching(snap(lines, activity=MBRIDGE)))

    def test_prompt_without_keep_button(self):
        lines = [("确认关闭？", 400, 1100, 820, 1160), ("确认关闭", 250, 1400, 550, 1460)]
        self.assertIsNone(find_keep_watching(snap(lines, activity=MBRIDGE)))


class HandleAdKeepWatchingTest(unittest.TestCase):
    def test_keep_watching_is_tapped_first(self):
        app = make_bitwalk()
        app.adb = FakeAdb()
        app.ad_timeout = 0.05
        app.end_card_timeout = 0.05
        app.max_back_presses = 0
        frames = [snap(PROMPT_CN, activity=MBRIDGE), snap(BITWALK_TABS)]
        app.capture = lambda label: frames.pop(0) if len(frames) > 1 else frames[0]
        with patch("reward_collector.apps.base.time.sleep", lambda *_: None):
            app.handle_ad()
        self.assertTrue(app.adb.taps)
        self.assertEqual(app.adb.taps[0], (820, 1430))


if __name__ == "__main__":
    unittest.main()
```

## 自我檢查

```
git status --short
git diff --stat
```

只應該改到／新增這些檔案：`reward_collector/ad_rules.py`、`reward_collector/apps/base.py`、`tests/test_keep_watching.py`。多了別的檔案就還原（`git checkout -- <檔案>`）。

## 結束：提交、推送、等雲端測試

```
git add "reward_collector/ad_rules.py" "reward_collector/apps/base.py" "tests/test_keep_watching.py"
git commit -m "feat(ads): tap 继续观看 on the close-and-lose-reward prompt (S2)"
git push origin HEAD:feat/pc-sync-phone
gh run list --branch feat/pc-sync-phone -L 1
gh run watch <上一行的 run-id> --exit-status
```

確認 `gh run list` 那一筆的標題是剛剛的提交（不是就等 1 分鐘再 list 一次）。`gh run watch` 只執行一次。

### 測試失敗時

```
gh run view <run-id> --log-failed | grep -n "FAIL\|ERROR\|Error\|assert" | head -40
```

只看失敗測試的檔名、行號與訊息，用 `sed -n` 讀那附近 ±15 行，對照本階段的「改成」找出抄錯的地方修正。修正提交訊息用 `fix: <原因> (S2-fix)`，再推送、再 watch。**最多修 3 次**；還失敗就在回報寫出錯誤訊息後停止。

雲端測試通過後回報「第 2 階段完成」，停止。

# 第 3 階段：InMobi 廣告 60 秒上限

先讀本檔開頭的「共同規則」。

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

# 第 4 階段：導流按返回後先確認

先讀本檔開頭的「共同規則」。

## 背景

廣告開了商店頁時按返回；如果返回後已經回到獎勵 App（商店頁只是蓋在廣告上），就不要再重開 App，否則會把廣告和獎勵一起關掉。

## 開始

```
git fetch origin
git checkout -B kilo-pc-s4 origin/feat/pc-sync-phone
git log --oneline -3
```

最新提交訊息應該含 `(S3)`（或 `(S3-fix)`）。沒有就停下來回報，不要自己補做前一階段。

## 步驟 1：修改 `reward_collector/apps/base.py`（1 處）

每一處：先執行「定位」那行的 `git grep` 找行號，再用 `sed -n` 讀附近 ±25 行，把「原本」整段換成「改成」（縮排要完全一樣）。

### 1-1

定位：`git grep -n -F '# Launcher / system UI is not an ad. Do not poll it until the' -- reward_collector/apps/base.py`

原本：

```python
                        activity=foreground.activity,
                        kind=kind,
                    )
                    self.adb.keyevent("BACK")
                    time.sleep(1.5)
                    self.recover_to_app()
                    ad_seen = True
                    continue
                if kind == "SYSTEM":
                    # Launcher / system UI is not an ad. Do not poll it until the
                    # timeout: bring the reward app back, and stop if no ad was seen.
```

改成：

```python
                        activity=foreground.activity,
                        kind=kind,
                    )
                    self.adb.keyevent("BACK")
                    time.sleep(1.5)
                    if self.adb.foreground().package == self.package:
                        # Back closed only the store page laid over the ad: the ad
                        # and its reward are still there (phone ad_redirect_closed).
                        self.logger.event("ad_redirect_closed", app=self.key, package=foreground.package)
                    else:
                        self.recover_to_app()
                    ad_seen = True
                    continue
                if kind == "SYSTEM":
                    # Launcher / system UI is not an ad. Do not poll it until the
                    # timeout: bring the reward app back, and stop if no ad was seen.
```

## 步驟 2：新增檔案 `tests/test_redirect_closed.py`

建立這個檔案，內容完全照抄：

```python
"""Back on an ad's store redirect: relaunch the app only if Back did not return to it."""
from __future__ import annotations

import unittest
from types import SimpleNamespace
from unittest.mock import patch

from reward_collector.adb import Foreground
from tests.test_p0_fixes import SOURCE, FakeAdb, make_bitwalk, snap


class RedirectClosedTest(unittest.TestCase):
    def _run(self, after_back_package):
        app = make_bitwalk()
        events: list[str] = []
        app.logger = SimpleNamespace(event=lambda name, **k: events.append(name), console=lambda *a, **k: None)
        adb = FakeAdb()
        adb.foreground = lambda: Foreground(after_back_package, "X")
        app.adb = adb
        app.ad_timeout = 0.05
        app.end_card_timeout = 0.05
        app.max_back_presses = 0
        store = snap([], package="com.android.vending", activity="com.google.android.finsky.activities.MainActivity")
        ad = snap([("廣 告", 30, 2600, 90, 2640)], activity="com.mbridge.msdk.MBRewardVideoActivity")
        frames = [store, ad]
        app.capture = lambda label: frames.pop(0) if len(frames) > 1 else frames[0]
        with patch("reward_collector.apps.base.time.sleep", lambda *_: None):
            app.handle_ad()
        return adb, events

    def test_back_returned_to_app_keeps_the_ad(self):
        adb, events = self._run(SOURCE)
        self.assertEqual(adb.keys[0], "BACK")
        self.assertIn("ad_redirect_closed", events)
        # Only the final timeout relaunches the app, not the redirect Back.
        self.assertEqual(adb.launches, 1)

    def test_back_left_elsewhere_relaunches(self):
        adb, events = self._run("com.android.vending")
        self.assertNotIn("ad_redirect_closed", events)
        self.assertEqual(adb.launches, 2)


if __name__ == "__main__":
    unittest.main()
```

## 自我檢查

```
git status --short
git diff --stat
```

只應該改到／新增這些檔案：`reward_collector/apps/base.py`、`tests/test_redirect_closed.py`。多了別的檔案就還原（`git checkout -- <檔案>`）。

## 結束：提交、推送、等雲端測試

```
git add "reward_collector/apps/base.py" "tests/test_redirect_closed.py"
git commit -m "feat(ads): keep the ad when Back already returned to the app (S4)"
git push origin HEAD:feat/pc-sync-phone
gh run list --branch feat/pc-sync-phone -L 1
gh run watch <上一行的 run-id> --exit-status
```

確認 `gh run list` 那一筆的標題是剛剛的提交（不是就等 1 分鐘再 list 一次）。`gh run watch` 只執行一次。

### 測試失敗時

```
gh run view <run-id> --log-failed | grep -n "FAIL\|ERROR\|Error\|assert" | head -40
```

只看失敗測試的檔名、行號與訊息，用 `sed -n` 讀那附近 ±15 行，對照本階段的「改成」找出抄錯的地方修正。修正提交訊息用 `fix: <原因> (S4-fix)`，再推送、再 watch。**最多修 3 次**；還失敗就在回報寫出錯誤訊息後停止。

雲端測試通過後回報「第 4 階段完成」，停止。

# 第 5 階段：只剩 Skip to Google Play 時 8 秒離開

先讀本檔開頭的「共同規則」。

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

# 第 6 階段：Mintegral 空白廣告提早放棄

先讀本檔開頭的「共同規則」。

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

# 第 7 階段：畫面 60 秒不動＝卡住

先讀本檔開頭的「共同規則」。

## 背景

沒有倒數、沒有可按的鈕、畫面 60 秒完全沒變（用 12×12 灰階縮圖比對）就判定卡住、提早離開，不用等滿逾時。

## 開始

```
git fetch origin
git checkout -B kilo-pc-s7 origin/feat/pc-sync-phone
git log --oneline -3
```

最新提交訊息應該含 `(S6)`（或 `(S6-fix)`）。沒有就停下來回報，不要自己補做前一階段。

## 步驟 1：修改 `reward_collector/ad_rules.py`（1 處）

每一處：先執行「定位」那行的 `git grep` 找行號，再用 `sed -n` 讀附近 ±25 行，把「原本」整段換成「改成」（縮排要完全一樣）。

### 1-1

定位：`git grep -n -F 'if not any(marker in loose for marker in _MINTEGRAL_PLACEHOLDER_MARKERS):' -- reward_collector/ad_rules.py`

原本：

```python
    if not any(marker in loose for marker in _MINTEGRAL_PLACEHOLDER_MARKERS):
        return False
    return not has_mintegral_reward_countdown(snapshot)
```

改成：

```python
    if not any(marker in loose for marker in _MINTEGRAL_PLACEHOLDER_MARKERS):
        return False
    return not has_mintegral_reward_countdown(snapshot)


# An ad with no countdown, nothing to tap and no change for this long is stuck
# (phone AdStuck, 2026-11-13: a playable held BITWALK 9 minutes). Video motion
# counts as progress only during the first MOTION_PROGRESS_MAX seconds, so an
# endless animated playable is still left in the end.
NO_PROGRESS_SECONDS = 60.0
MOTION_PROGRESS_MAX = 90.0
_SIG_GRID = 12


def is_stuck(ad_seen: bool, elapsed: float, min_watch: float, since_progress: float) -> bool:
    return ad_seen and elapsed >= min_watch and since_progress >= NO_PROGRESS_SECONDS


def screen_signature(image_path) -> tuple[int, ...] | None:
    """A coarse 12x12 grey thumbnail of the screenshot, or None if unreadable."""
    try:
        from PIL import Image

        with Image.open(image_path) as image:
            gray = image.convert("L")
            width, height = gray.size
            return tuple(
                gray.getpixel(
                    (
                        min(width - 1, int(((i % _SIG_GRID) + 0.5) * width / _SIG_GRID)),
                        min(height - 1, int(((i // _SIG_GRID) + 0.5) * height / _SIG_GRID)),
                    )
                )
                for i in range(_SIG_GRID * _SIG_GRID)
            )
    except (OSError, ValueError, ImportError):
        return None


def image_moved(previous: tuple[int, ...] | None, current: tuple[int, ...] | None) -> bool:
    """A fair part of the screen changed (a playing video); a blinking cursor is not enough."""
    if previous is None or current is None or len(previous) != len(current):
        return False
    changed = sum(1 for a, b in zip(previous, current) if abs(a - b) > 24)
    return changed >= len(previous) // 10
```

## 步驟 2：修改 `reward_collector/apps/base.py`（5 處）

每一處：先執行「定位」那行的 `git grep` 找行號，再用 `sed -n` 讀附近 ±25 行，把「原本」整段換成「改成」（縮排要完全一樣）。

### 2-1

定位：`git grep -n -F 'MAX_CONSECUTIVE_NO_FILL,' -- reward_collector/apps/base.py`

原本：

```python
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
from ..runlog import RunLog
```

改成：

```python
    MAX_CONSECUTIVE_NO_FILL,
    MAX_KEEP_WATCH_TAPS,
    MINTEGRAL_PLACEHOLDER_WAIT,
    MOTION_PROGRESS_MAX,
    NO_PROGRESS_SECONDS,
    PLAY_ENDCARD_GRACE,
    find_keep_watching,
    has_mintegral_reward_countdown,
    image_moved,
    is_mintegral_placeholder,
    is_play_store_endcard,
    is_stuck,
    screen_signature,
)
from ..redirect import classify_destination, is_unsafe_reward_text, should_block_redirect
from ..runlog import RunLog
```

### 2-2

定位：`git grep -n -F 'stuck_reason: str | None = None' -- reward_collector/apps/base.py`

原本：

```python
        stuck_reason: str | None = None
        play_endcard_since: float | None = None
        saw_reward_countdown = False
        paused_mark = self.control.paused_seconds
        while True:
            self.control.checkpoint()
```

改成：

```python
        stuck_reason: str | None = None
        play_endcard_since: float | None = None
        saw_reward_countdown = False
        last_progress = start
        last_screen = ""
        last_signature: tuple[int, ...] | None = None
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
                if play_endcard_since is not None:
                    play_endcard_since += paused_delta
            now = time.monotonic()
```

改成：

```python
                paused_mark += paused_delta
                deadline += paused_delta
                segment_start += paused_delta
                last_progress += paused_delta
                if play_endcard_since is not None:
                    play_endcard_since += paused_delta
            now = time.monotonic()
```

### 2-4

定位：`git grep -n -F 'deadline = max(deadline, now + self.ad_timeout)' -- reward_collector/apps/base.py`

原本：

```python
                time.sleep(1.5)
                now = time.monotonic()
                segment_start = now
                deadline = max(deadline, now + self.ad_timeout)
                continue
```

改成：

```python
                time.sleep(1.5)
                now = time.monotonic()
                segment_start = now
                last_progress = now
                deadline = max(deadline, now + self.ad_timeout)
                continue
```

### 2-5

定位：`git grep -n -F 'play_endcard_since = None' -- reward_collector/apps/base.py`

原本：

```python
            else:
                play_endcard_since = None

            if not ad_seen and elapsed >= 6:
                break
            time.sleep(self.poll_interval)
```

改成：

```python
            else:
                play_endcard_since = None

            # No countdown, nothing changes, nothing to tap for a minute: stuck.
            signature = screen_signature(snapshot.image)
            moving = elapsed < MOTION_PROGRESS_MAX and image_moved(last_signature, signature)
            if signature is not None:
                last_signature = signature
            screen_text = normalize_loose(snapshot.text)
            if screen_text != last_screen or self._has_ad_countdown(snapshot) or moving:
                last_progress = time.monotonic()
                last_screen = screen_text
            if is_stuck(ad_seen, elapsed, self.ad_min_watch, time.monotonic() - last_progress):
                stuck_reason = f"no countdown, no control, no change for {NO_PROGRESS_SECONDS:g} s"
                break

            if not ad_seen and elapsed >= 6:
                break
            time.sleep(self.poll_interval)
```

## 步驟 3：新增檔案 `tests/test_ad_stuck.py`

建立這個檔案，內容完全照抄：

```python
"""An ad that does not change for NO_PROGRESS_SECONDS is left early (phone AdStuck)."""
from __future__ import annotations

import tempfile
import time
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch

from PIL import Image

from reward_collector.ad_rules import image_moved, is_stuck, screen_signature
from tests.test_p0_fixes import FakeAdb, make_bitwalk, snap


class StuckRuleTest(unittest.TestCase):
    def test_is_stuck(self):
        self.assertTrue(is_stuck(True, 70.0, 20.0, 60.0))
        self.assertFalse(is_stuck(False, 70.0, 20.0, 60.0))
        self.assertFalse(is_stuck(True, 10.0, 20.0, 60.0))
        self.assertFalse(is_stuck(True, 70.0, 20.0, 59.0))

    def test_signature_and_motion(self):
        with tempfile.TemporaryDirectory() as tmp:
            black = Path(tmp) / "black.png"
            white = Path(tmp) / "white.png"
            dot = Path(tmp) / "dot.png"
            Image.new("RGB", (240, 480), (0, 0, 0)).save(black)
            Image.new("RGB", (240, 480), (255, 255, 255)).save(white)
            image = Image.new("RGB", (240, 480), (0, 0, 0))
            image.putpixel((10, 20), (255, 255, 255))
            image.save(dot)
            a, b, c = screen_signature(black), screen_signature(white), screen_signature(dot)
            self.assertEqual(len(a), 144)
            self.assertTrue(image_moved(a, b))
            self.assertFalse(image_moved(a, c))
            self.assertFalse(image_moved(None, b))
            self.assertIsNone(screen_signature(Path(tmp) / "missing.png"))


class StuckFlowTest(unittest.TestCase):
    def test_frozen_ad_is_left_early(self):
        app = make_bitwalk()
        events: list[str] = []
        app.logger = SimpleNamespace(event=lambda name, **k: events.append(name), console=lambda *a, **k: None)
        app.adb = FakeAdb()
        app.ad_timeout = 30.0
        app.end_card_timeout = 30.0
        app.max_back_presses = 0
        app.ad_min_watch = 0.0
        ad = snap([("開始演奏", 400, 1200, 820, 1260)], activity="com.mbridge.msdk.MBRewardVideoActivity")
        app.capture = lambda label: ad
        started = time.monotonic()
        with patch("reward_collector.apps.base.time.sleep", lambda *_: None), patch(
            "reward_collector.apps.base.NO_PROGRESS_SECONDS", 0.05
        ), patch("reward_collector.ad_rules.NO_PROGRESS_SECONDS", 0.05):
            outcome = app.handle_ad(assume_ad=True)
        self.assertEqual(outcome, "ad_timeout")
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

只應該改到／新增這些檔案：`reward_collector/ad_rules.py`、`reward_collector/apps/base.py`、`tests/test_ad_stuck.py`。多了別的檔案就還原（`git checkout -- <檔案>`）。

## 結束：提交、推送、等雲端測試

```
git add "reward_collector/ad_rules.py" "reward_collector/apps/base.py" "tests/test_ad_stuck.py"
git commit -m "feat(ads): leave an ad that has not changed for 60 s (S7)"
git push origin HEAD:feat/pc-sync-phone
gh run list --branch feat/pc-sync-phone -L 1
gh run watch <上一行的 run-id> --exit-status
```

確認 `gh run list` 那一筆的標題是剛剛的提交（不是就等 1 分鐘再 list 一次）。`gh run watch` 只執行一次。

### 測試失敗時

```
gh run view <run-id> --log-failed | grep -n "FAIL\|ERROR\|Error\|assert" | head -40
```

只看失敗測試的檔名、行號與訊息，用 `sed -n` 讀那附近 ±15 行，對照本階段的「改成」找出抄錯的地方修正。修正提交訊息用 `fix: <原因> (S7-fix)`，再推送、再 watch。**最多修 3 次**；還失敗就在回報寫出錯誤訊息後停止。

雲端測試通過後回報「第 7 階段完成」，停止。

# 第 8 階段：晚到的廣告等到 20 秒

先讀本檔開頭的「共同規則」。

## 背景

按了看廣告的按鈕後，PC 原本總共只等約 6 秒就判定沒反應；手機等 20 秒，並區分「晚到」與「沒載入」。

## 開始

```
git fetch origin
git checkout -B kilo-pc-s8 origin/feat/pc-sync-phone
git log --oneline -3
```

最新提交訊息應該含 `(S7)`（或 `(S7-fix)`）。沒有就停下來回報，不要自己補做前一階段。

## 步驟 1：修改 `reward_collector/apps/base.py`（2 處）

每一處：先執行「定位」那行的 `git grep` 找行號，再用 `sed -n` 讀附近 ±25 行，把「原本」整段換成「改成」（縮排要完全一樣）。

### 1-1

定位：`git grep -n -F 'return f"{prefix}@{round(cx / grid)},{round(cy / grid)}"' -- reward_collector/apps/base.py`

原本：

```python
        return f"{prefix}@{round(cx / grid)},{round(cy / grid)}"

    no_effect_recheck_wait = 3.0

    def _term_priority(self, candidate: Target) -> int:
        """Index of the first reward term the label matches (lower = tap first)."""
```

改成：

```python
        return f"{prefix}@{round(cx / grid)},{round(cy / grid)}"

    no_effect_recheck_wait = 3.0
    # A watch-ad button's ad may take this long to load (phone awaitAdStart:
    # 20 s, telling "started late" from "not loaded"). Counted from the tap.
    ad_start_wait = 20.0
    ad_start_poll = 2.0

    def _wait_for_late_ad(self, label: str, expect_ad: bool) -> tuple[Snapshot, bool]:
        """Look again for an ad after a tap that seemed to do nothing."""
        time.sleep(self.no_effect_recheck_wait)
        recheck = self.capture(label)
        late_ad = self._looks_like_ad(recheck)
        if late_ad or not expect_ad or not self._has_app_chrome(recheck):
            return recheck, late_ad
        waited = self.settle_wait + 1.2 + self.no_effect_recheck_wait
        tries = 0
        while waited < self.ad_start_wait:
            time.sleep(self.ad_start_poll)
            waited += self.ad_start_poll
            tries += 1
            recheck = self.capture(f"{label}_wait{tries}")
            if self._looks_like_ad(recheck) or not self._has_app_chrome(recheck):
                self.logger.event("ad_started_late", app=self.key, waited=round(waited, 1))
                return recheck, self._looks_like_ad(recheck)
        self.logger.event("ad_not_loaded", app=self.key, waited=round(waited, 1))
        return recheck, False

    def _term_priority(self, candidate: Target) -> int:
        """Index of the first reward term the label matches (lower = tap first)."""
```

### 1-2

定位：`git grep -n -F 'if outcome in ("no_change", "changed") and after is not None and self._still_offered(candidate, after):' -- reward_collector/apps/base.py`

原本：

```python
                if outcome in ("no_change", "changed") and after is not None and self._still_offered(candidate, after):
                    # Ads can take a few seconds to load: look once more before
                    # deciding the tap did nothing.
                    time.sleep(self.no_effect_recheck_wait)
                    recheck = self.capture(f"recheck_{tab or 'home'}_{index}")
                    late_ad = self._looks_like_ad(recheck)
                    if late_ad or (expect_ad and not self._has_app_chrome(recheck)):
                        self.logger.event("ad_detected_late", app=self.key, foreground=recheck.foreground.component)
                        late_outcome = self.handle_ad(assume_ad=not late_ad)
```

改成：

```python
                if outcome in ("no_change", "changed") and after is not None and self._still_offered(candidate, after):
                    # Ads can take a few seconds to load: look once more before
                    # deciding the tap did nothing.
                    recheck, late_ad = self._wait_for_late_ad(f"recheck_{tab or 'home'}_{index}", expect_ad)
                    if late_ad or (expect_ad and not self._has_app_chrome(recheck)):
                        self.logger.event("ad_detected_late", app=self.key, foreground=recheck.foreground.component)
                        late_outcome = self.handle_ad(assume_ad=not late_ad)
```

## 步驟 2：新增檔案 `tests/test_ad_start_wait.py`

建立這個檔案，內容完全照抄：

```python
"""A watch-ad button's ad may start late: wait up to ad_start_wait (phone awaitAdStart)."""
from __future__ import annotations

import unittest
from types import SimpleNamespace
from unittest.mock import patch

from tests.test_p0_fixes import BITWALK_TABS, FakeAdb, make_bitwalk, snap

AD = [("廣 告", 30, 2600, 90, 2640), ("5", 1100, 200, 1140, 240)]


def recording_app(frames):
    app = make_bitwalk()
    events: list[str] = []
    app.logger = SimpleNamespace(event=lambda name, **k: events.append(name), console=lambda *a, **k: None)
    app.adb = FakeAdb()
    queue = list(frames)
    labels: list[str] = []

    def capture(label):
        labels.append(label)
        return queue.pop(0) if len(queue) > 1 else queue[0]

    app.capture = capture
    return app, events, labels


class AdStartWaitTest(unittest.TestCase):
    def test_late_ad_is_found(self):
        home = snap(BITWALK_TABS)
        ad = snap(AD, activity="com.mbridge.msdk.MBRewardVideoActivity")
        app, events, labels = recording_app([home, home, home, ad])
        with patch("reward_collector.apps.base.time.sleep", lambda *_: None):
            shot, late = app._wait_for_late_ad("recheck", expect_ad=True)
        self.assertTrue(late)
        self.assertIn("ad_started_late", events)
        self.assertEqual(len(labels), 4)

    def test_no_ad_stops_at_the_limit(self):
        home = snap(BITWALK_TABS)
        app, events, labels = recording_app([home])
        app.ad_start_wait = 12.0  # 2 + 1.2 + 3 already waited, then 2 s polls
        with patch("reward_collector.apps.base.time.sleep", lambda *_: None):
            shot, late = app._wait_for_late_ad("recheck", expect_ad=True)
        self.assertFalse(late)
        self.assertIn("ad_not_loaded", events)
        self.assertEqual(len(labels), 4)

    def test_not_an_ad_button_looks_once(self):
        home = snap(BITWALK_TABS)
        app, events, labels = recording_app([home])
        with patch("reward_collector.apps.base.time.sleep", lambda *_: None):
            app._wait_for_late_ad("recheck", expect_ad=False)
        self.assertEqual(len(labels), 1)


if __name__ == "__main__":
    unittest.main()
```

## 自我檢查

```
git status --short
git diff --stat
```

只應該改到／新增這些檔案：`reward_collector/apps/base.py`、`tests/test_ad_start_wait.py`。多了別的檔案就還原（`git checkout -- <檔案>`）。

## 結束：提交、推送、等雲端測試

```
git add "reward_collector/apps/base.py" "tests/test_ad_start_wait.py"
git commit -m "feat(ads): wait up to 20 s for a watch-ad button's ad to start (S8)"
git push origin HEAD:feat/pc-sync-phone
gh run list --branch feat/pc-sync-phone -L 1
gh run watch <上一行的 run-id> --exit-status
```

確認 `gh run list` 那一筆的標題是剛剛的提交（不是就等 1 分鐘再 list 一次）。`gh run watch` 只執行一次。

### 測試失敗時

```
gh run view <run-id> --log-failed | grep -n "FAIL\|ERROR\|Error\|assert" | head -40
```

只看失敗測試的檔名、行號與訊息，用 `sed -n` 讀那附近 ±15 行，對照本階段的「改成」找出抄錯的地方修正。修正提交訊息用 `fix: <原因> (S8-fix)`，再推送、再 watch。**最多修 3 次**；還失敗就在回報寫出錯誤訊息後停止。

雲端測試通過後回報「第 8 階段完成」，停止。

# 第 9 階段：關不掉的廣告：重開 App，最後交給使用者

先讀本檔開頭的「共同規則」。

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

# 第 10 階段：Facebook 裡的 Meta 廣告當廣告處理

先讀本檔開頭的「共同規則」。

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

# 第 11 階段：動作安全閘：只在目標 App 上點擊

先讀本檔開頭的「共同規則」。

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

# 第 12 階段：BITWALK 用 mBTC 餘額確認獎勵

先讀本檔開頭的「共同規則」。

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

# 第 13 階段：avoid 詞同步

先讀本檔開頭的「共同規則」。

## 背景

手機 11-13 之後加的 avoid 詞：BITWALK 禮物卡橫幅（OCR 也讀成 搜物卡）、LINE 散步趣 邀請好友與說明文字。

## 開始

```
git fetch origin
git checkout -B kilo-pc-s13 origin/feat/pc-sync-phone
git log --oneline -3
```

最新提交訊息應該含 `(S12)`（或 `(S12-fix)`）。沒有就停下來回報，不要自己補做前一階段。

## 步驟 1：修改 `reward_collector/apps/bitwalk.py`（1 處）

每一處：先執行「定位」那行的 `git grep` 找行號，再用 `sed -n` 讀附近 ±25 行，把「原本」整段換成「改成」（縮排要完全一樣）。

### 1-1

定位：`git grep -n -F 'exact_terms = ("GET", "CLAIM")' -- reward_collector/apps/bitwalk.py`

原本：

```python
        "遊戲",
        "立即遊玩",
        "贏取大獎",
    )
    exact_terms = ("GET", "CLAIM")
    chrome_terms = ("步行", "賺取", "內容", "步驟歷史紀錄", "步驟歷史記錄")
```

改成：

```python
        "遊戲",
        "立即遊玩",
        "贏取大獎",
        # Gift-card banner on the page; OCR also reads it 搜物卡 / 澧物卡
        # (phone 2026-11-15/16), so the fragment 物卡 is avoided too.
        "禮物卡",
        "物卡",
    )
    exact_terms = ("GET", "CLAIM")
    chrome_terms = ("步行", "賺取", "內容", "步驟歷史紀錄", "步驟歷史記錄")
```

## 步驟 2：修改 `reward_collector/apps/linewalk.py`（1 處）

每一處：先執行「定位」那行的 `git grep` 找行號，再用 `sed -n` 讀附近 ±25 行，把「原本」整段換成「改成」（縮排要完全一樣）。

### 2-1

定位：`git grep -n -F '"Sponsored",' -- reward_collector/apps/linewalk.py`

原本：

```python
        "完成任務",
        "挑戰",
        "Sponsored",
    )
    chrome_terms = ("集點", "好友", "使用", "精選")  # bottom navigation bar
    # "載入中…" is the ad loading overlay; the bottom bar stays visible behind it,
```

改成：

```python
        "完成任務",
        "挑戰",
        "Sponsored",
        # The 邀請好友 promotion ("雙方都可獲得金幣!") is never a reward (phone
        # 2026-11-13 15:02, tapped three times).
        "可獲得",
        "雙方都",
        "邀請",
        "最高可獲",
        "快來領取",
        # Help text, not a button: "獲得金幣的流程" (phone 2026-11-13 20:09).
        "的流程",
        "說明",
        "如何",
    )
    chrome_terms = ("集點", "好友", "使用", "精選")  # bottom navigation bar
    # "載入中…" is the ad loading overlay; the bottom bar stays visible behind it,
```

## 步驟 3：新增檔案 `tests/test_avoid_terms_sync.py`

建立這個檔案，內容完全照抄：

```python
"""Avoid words the phone guard added after 11-13 (BITWALK gift card, LINE invite/help text)."""
from __future__ import annotations

import unittest

from reward_collector.apps.bitwalk import BitWalkApp
from reward_collector.apps.linewalk import LineWalkApp


class AvoidTermsSyncTest(unittest.TestCase):
    def test_bitwalk(self):
        for term in ("禮物卡", "物卡"):
            self.assertIn(term, BitWalkApp.avoid_terms)

    def test_linewalk(self):
        for term in ("可獲得", "雙方都", "邀請", "最高可獲", "快來領取", "的流程", "說明", "如何"):
            self.assertIn(term, LineWalkApp.avoid_terms)

    def test_reward_words_are_not_avoided(self):
        from reward_collector.ui import normalize_loose

        for label in ("獲得金幣", "獲得票券"):
            hits = [t for t in LineWalkApp.avoid_terms if normalize_loose(t) in normalize_loose(label)]
            self.assertEqual(hits, [], label)


if __name__ == "__main__":
    unittest.main()
```

## 自我檢查

```
git status --short
git diff --stat
```

只應該改到／新增這些檔案：`reward_collector/apps/bitwalk.py`、`reward_collector/apps/linewalk.py`、`tests/test_avoid_terms_sync.py`。多了別的檔案就還原（`git checkout -- <檔案>`）。

## 結束：提交、推送、等雲端測試

```
git add "reward_collector/apps/bitwalk.py" "reward_collector/apps/linewalk.py" "tests/test_avoid_terms_sync.py"
git commit -m "feat(apps): avoid words added on the phone after 11-13 (S13)"
git push origin HEAD:feat/pc-sync-phone
gh run list --branch feat/pc-sync-phone -L 1
gh run watch <上一行的 run-id> --exit-status
```

確認 `gh run list` 那一筆的標題是剛剛的提交（不是就等 1 分鐘再 list 一次）。`gh run watch` 只執行一次。

### 測試失敗時

```
gh run view <run-id> --log-failed | grep -n "FAIL\|ERROR\|Error\|assert" | head -40
```

只看失敗測試的檔名、行號與訊息，用 `sed -n` 讀那附近 ±15 行，對照本階段的「改成」找出抄錯的地方修正。修正提交訊息用 `fix: <原因> (S13-fix)`，再推送、再 watch。**最多修 3 次**；還失敗就在回報寫出錯誤訊息後停止。

雲端測試通過後回報「第 13 階段完成」，停止。

# 第 14 階段：執行報告與今天累計

先讀本檔開頭的「共同規則」。

## 背景

新增 `report.py`：每輪寫 `report.md`（本次各 App＋今天所有輪次累計），以及呼叫共用的 `send_report.ps1` 傳 Telegram。

## 開始

```
git fetch origin
git checkout -B kilo-pc-s14 origin/feat/pc-sync-phone
git log --oneline -3
```

最新提交訊息應該含 `(S13)`（或 `(S13-fix)`）。沒有就停下來回報，不要自己補做前一階段。

## 步驟 1：新增檔案 `reward_collector/report.py`

建立這個檔案，內容完全照抄：

```python
"""Run report and today's totals (phone DailyRewardSummary / TelegramReporter, PC side).

report.md is written into the run folder; Telegram sending reuses the shared
send_report.ps1 so no bot token is kept in this repo.
"""
from __future__ import annotations

import json
import os
import subprocess
from datetime import date, datetime
from pathlib import Path

DEFAULT_TELEGRAM_SCRIPT = r"D:\Claude\TELGRAM REPORT\send_report.ps1"


def _run_day(folder: Path) -> date | None:
    # run_YYYYMMDD_HHMMSS
    parts = folder.name.split("_")
    if len(parts) < 2 or parts[0] != "run":
        return None
    try:
        return datetime.strptime(parts[1], "%Y%m%d").date()
    except ValueError:
        return None


def daily_totals(runtime: Path, day: date) -> dict[str, dict[str, int]]:
    """Rewards and tapped buttons per app over all real runs of `day`."""
    totals: dict[str, dict[str, int]] = {}
    if not runtime.is_dir():
        return totals
    for folder in sorted(runtime.iterdir()):
        if not folder.is_dir() or _run_day(folder) != day:
            continue
        try:
            summary = json.loads((folder / "summary.json").read_text(encoding="utf-8"))
        except (OSError, ValueError):
            continue
        if summary.get("mode") != "run":
            continue
        for app in summary.get("apps", []):
            entry = totals.setdefault(app.get("app", "?"), {"runs": 0, "rewards": 0, "tapped": 0})
            entry["runs"] += 1
            entry["rewards"] += int(app.get("rewards") or 0)
            entry["tapped"] += len(app.get("tapped") or [])
    return totals


def build_report(summary: dict, run_dir: Path, daily: dict[str, dict[str, int]], day: date) -> str:
    lines = [
        f"# PC 獎勵守衛執行結果（{run_dir.name}）",
        "",
        f"- 裝置：{summary.get('device', '?')}",
        f"- 本次獎勵：{summary.get('total_rewards', 0)}",
    ]
    if summary.get("stopped"):
        lines.append("- 使用者停止")
    if summary.get("interrupted"):
        lines.append("- 中斷（Ctrl+C 或錯誤）")
    lines += ["", "## 本次各 App", "", "| App | 獎勵 | 點擊 | 廣告關閉 | 備註 |", "|---|---|---|---|---|"]
    for app in summary.get("apps", []):
        note = "；".join(filter(None, [app.get("skipped_reason") or "", *[str(e) for e in app.get("errors") or []]]))
        lines.append(
            f"| {app.get('app')} | {app.get('rewards', 0)} | {len(app.get('tapped') or [])} "
            f"| {app.get('ads_closed', 0)} | {note or '-'} |"
        )
    lines += ["", f"## 今天累計（{day.isoformat()}）", "", "| App | 輪數 | 獎勵 | 點擊 |", "|---|---|---|---|"]
    for name, entry in sorted(daily.items()):
        lines.append(f"| {name} | {entry['runs']} | {entry['rewards']} | {entry['tapped']} |")
    if not daily:
        lines.append("| - | 0 | 0 | 0 |")
    lines += ["", f"紀錄資料夾：{run_dir}", ""]
    return "\n".join(lines)


def write_report(summary: dict, run_dir: Path, day: date | None = None) -> Path:
    day = day or date.today()
    text = build_report(summary, run_dir, daily_totals(run_dir.parent, day), day)
    path = run_dir / "report.md"
    path.write_text(text, encoding="utf-8")
    return path


def send_telegram(report: Path, script: str | None = None) -> int:
    """Send report with the shared send_report.ps1. Returns its exit code (127 = script missing)."""
    script = script or os.environ.get("RC_TELEGRAM_SCRIPT") or DEFAULT_TELEGRAM_SCRIPT
    if not Path(script).is_file():
        return 127
    proc = subprocess.run(
        ["powershell", "-NoProfile", "-ExecutionPolicy", "Bypass", "-File", script, str(report)],
        capture_output=True,
        timeout=600,
    )
    return proc.returncode
```

## 步驟 2：新增檔案 `tests/test_report.py`

建立這個檔案，內容完全照抄：

```python
"""report.md and today's totals across run folders."""
from __future__ import annotations

import json
import tempfile
import unittest
from datetime import date
from pathlib import Path
from unittest.mock import patch

from reward_collector.report import build_report, daily_totals, send_telegram, write_report

DAY = date(2026, 12, 4)


def make_run(root: Path, name: str, mode: str, apps: list[dict]) -> Path:
    folder = root / name
    folder.mkdir(parents=True)
    (folder / "summary.json").write_text(json.dumps({"mode": mode, "apps": apps, "total_rewards": 0}), "utf-8")
    return folder


class ReportTest(unittest.TestCase):
    def test_daily_totals_counts_only_todays_real_runs(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            make_run(root, "run_20261204_080000", "run", [{"app": "bitwalk", "rewards": 3, "tapped": ["a", "b", "c"]}])
            make_run(root, "run_20261204_120000", "run", [{"app": "bitwalk", "rewards": 2, "tapped": ["a"]}])
            make_run(root, "run_20261204_130000", "dry-run", [{"app": "bitwalk", "rewards": 9, "tapped": []}])
            make_run(root, "run_20261203_230000", "run", [{"app": "bitwalk", "rewards": 7, "tapped": []}])
            make_run(root, "scan_20261204_090000", "run", [{"app": "bitwalk", "rewards": 7, "tapped": []}])
            totals = daily_totals(root, DAY)
        self.assertEqual(totals, {"bitwalk": {"runs": 2, "rewards": 5, "tapped": 4}})

    def test_report_text(self):
        summary = {
            "device": "abc",
            "total_rewards": 4,
            "apps": [{"app": "bitwalk", "rewards": 4, "tapped": ["x"], "ads_closed": 4, "errors": [], "skipped_reason": None}],
        }
        text = build_report(summary, Path("run_20261204_080000"), {"bitwalk": {"runs": 1, "rewards": 4, "tapped": 1}}, DAY)
        self.assertIn("本次獎勵：4", text)
        self.assertIn("| bitwalk | 4 | 1 | 4 | - |", text)
        self.assertIn("| bitwalk | 1 | 4 | 1 |", text)

    def test_write_report_includes_this_run(self):
        with tempfile.TemporaryDirectory() as tmp:
            run = make_run(Path(tmp), "run_20261204_080000", "run", [{"app": "hahago", "rewards": 1, "tapped": ["a"]}])
            summary = json.loads((run / "summary.json").read_text("utf-8"))
            path = write_report(summary, run, DAY)
            self.assertIn("| hahago | 1 | 1 | 1 |", path.read_text("utf-8"))

    def test_send_telegram_missing_script(self):
        self.assertEqual(send_telegram(Path("r.md"), script=r"Z:\no\such\send_report.ps1"), 127)

    def test_send_telegram_calls_powershell(self):
        with tempfile.TemporaryDirectory() as tmp:
            script = Path(tmp) / "send_report.ps1"
            script.write_text("exit 0", "utf-8")
            with patch("reward_collector.report.subprocess.run") as run:
                run.return_value.returncode = 0
                self.assertEqual(send_telegram(Path("r.md"), script=str(script)), 0)
            args = run.call_args[0][0]
            self.assertEqual(args[0], "powershell")
            self.assertEqual(args[-2:], [str(script), "r.md"])


if __name__ == "__main__":
    unittest.main()
```

## 自我檢查

```
git status --short
git diff --stat
```

只應該改到／新增這些檔案：`reward_collector/report.py`、`tests/test_report.py`。多了別的檔案就還原（`git checkout -- <檔案>`）。

## 結束：提交、推送、等雲端測試

```
git add "reward_collector/report.py" "tests/test_report.py"
git commit -m "feat(report): report.md with today's totals; Telegram via send_report.ps1 (S14)"
git push origin HEAD:feat/pc-sync-phone
gh run list --branch feat/pc-sync-phone -L 1
gh run watch <上一行的 run-id> --exit-status
```

確認 `gh run list` 那一筆的標題是剛剛的提交（不是就等 1 分鐘再 list 一次）。`gh run watch` 只執行一次。

### 測試失敗時

```
gh run view <run-id> --log-failed | grep -n "FAIL\|ERROR\|Error\|assert" | head -40
```

只看失敗測試的檔名、行號與訊息，用 `sed -n` 讀那附近 ±15 行，對照本階段的「改成」找出抄錯的地方修正。修正提交訊息用 `fix: <原因> (S14-fix)`，再推送、再 watch。**最多修 3 次**；還失敗就在回報寫出錯誤訊息後停止。

雲端測試通過後回報「第 14 階段完成」，停止。

# 第 15 階段：run --telegram

先讀本檔開頭的「共同規則」。

## 背景

`run` 加 `--telegram`：結束後寫 report.md 並傳 Telegram（找不到腳本只寫檔）。

## 開始

```
git fetch origin
git checkout -B kilo-pc-s15 origin/feat/pc-sync-phone
git log --oneline -3
```

最新提交訊息應該含 `(S14)`（或 `(S14-fix)`）。沒有就停下來回報，不要自己補做前一階段。

## 步驟 1：修改 `reward_collector/cli.py`（5 處）

每一處：先執行「定位」那行的 `git grep` 找行號，再用 `sed -n` 讀附近 ±25 行，把「原本」整段換成「改成」（縮排要完全一樣）。

### 1-1

定位：`git grep -n -F 'import argparse' -- reward_collector/cli.py`

原本：

```python

import argparse
import re
import sys
import time
import traceback
```

改成：

```python

import argparse
import re
import subprocess
import sys
import time
import traceback
```

### 1-2

定位：`git grep -n -F 'from .paths import app_root, known_devices_path, runtime_root' -- reward_collector/cli.py`

原本：

```python
from .paths import app_root, known_devices_path, runtime_root
from .reconnect import make_reconnect_handler
from .redirect import register_device_system_packages
from .runlog import RunLog, prune_old_runs
```

改成：

```python
from .paths import app_root, known_devices_path, runtime_root
from .reconnect import make_reconnect_handler
from .redirect import register_device_system_packages
from .report import send_telegram, write_report
from .runlog import RunLog, prune_old_runs
```

### 1-3

定位：`git grep -n -F 'control.close()' -- reward_collector/cli.py`

原本：

```python
    finally:
        control.close()
        # Written even on Ctrl+C or an unexpected error, so the run is never lost.
        logger.summary(
            {
                "mode": "dry-run" if args.dry_run else "run",
                "device": device.serial,
                "apps": results,
                "stopped": stopped,
                "interrupted": interrupted,
                "stop_after": stop_after,
                "total_rewards": total_rewards,
            }
        )
    if not stopped:
        notify_no_rewards(results, bool(args.dry_run), bool(getattr(args, "no_notify", False)))
    failed = [item for item in results if item.get("errors")]
```

改成：

```python
    finally:
        control.close()
        # Written even on Ctrl+C or an unexpected error, so the run is never lost.
        summary_payload = {
            "mode": "dry-run" if args.dry_run else "run",
            "device": device.serial,
            "apps": results,
            "stopped": stopped,
            "interrupted": interrupted,
            "stop_after": stop_after,
            "total_rewards": total_rewards,
        }
        logger.summary(summary_payload)
        if getattr(args, "telegram", False):
            send_run_report(logger, summary_payload)
    if not stopped:
        notify_no_rewards(results, bool(args.dry_run), bool(getattr(args, "no_notify", False)))
    failed = [item for item in results if item.get("errors")]
```

### 1-4

定位：`git grep -n -F 'return count' -- reward_collector/cli.py`

原本：

```python
    return count


def notify_no_rewards(results: list[dict], dry_run: bool, no_notify: bool) -> None:
    if dry_run or no_notify or not results:
        return
```

改成：

```python
    return count


def send_run_report(logger, summary: dict) -> int:
    """Write <run>/report.md (this run + today's totals) and send it to Telegram."""
    root = getattr(logger, "root", None)
    if root is None:
        return 127
    try:
        report = write_report(summary, Path(root))
        code = send_telegram(report)
    except (OSError, subprocess.SubprocessError) as exc:
        print(f"[Telegram] 傳送失敗：{exc!r}", flush=True)
        logger.event("telegram_error", error=repr(exc))
        return 1
    if code == 0:
        print(f"[Telegram] 已傳送執行結果：{report}", flush=True)
    elif code == 127:
        print("[Telegram] 找不到 send_report.ps1（可用環境變數 RC_TELEGRAM_SCRIPT 指定），只寫入 report.md", flush=True)
    else:
        print(f"[Telegram] 傳送失敗，結束碼 {code}；報告在 {report}", flush=True)
    logger.event("telegram", exit_code=code, report=str(report))
    return code


def notify_no_rewards(results: list[dict], dry_run: bool, no_notify: bool) -> None:
    if dry_run or no_notify or not results:
        return
```

### 1-5

定位：`git grep -n -F 'run.add_argument("--dry-run", action="store_true", help="只顯示第一個可點擊目標，不真的點擊")' -- reward_collector/cli.py`

原本：

```python
    )
    run.add_argument("--dry-run", action="store_true", help="只顯示第一個可點擊目標，不真的點擊")
    run.add_argument("--no-notify", action="store_true", help="沒有獎勵時不要跳出 Windows 通知")
    run.add_argument(
        "--no-controls",
        action="store_true",
```

改成：

```python
    )
    run.add_argument("--dry-run", action="store_true", help="只顯示第一個可點擊目標，不真的點擊")
    run.add_argument("--no-notify", action="store_true", help="沒有獎勵時不要跳出 Windows 通知")
    run.add_argument("--telegram", action="store_true", help="結束後把執行結果（含今天累計）傳到 Telegram")
    run.add_argument(
        "--no-controls",
        action="store_true",
```

## 步驟 2：新增檔案 `tests/test_cli_telegram.py`

建立這個檔案，內容完全照抄：

```python
"""run --telegram: write report.md and hand it to send_report.ps1."""
from __future__ import annotations

import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch

from reward_collector import cli


class CliTelegramTest(unittest.TestCase):
    def test_flag_is_parsed(self):
        parser_args = ["run", "--apps", "bitwalk", "--telegram"]
        with patch.object(cli, "cmd_run", return_value=0) as run:
            cli.main(parser_args)
        self.assertTrue(run.call_args[0][0].telegram)

    def test_send_run_report(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp) / "run_20261204_080000"
            root.mkdir()
            events = []
            logger = SimpleNamespace(root=root, event=lambda name, **k: events.append((name, k)))
            summary = {"device": "x", "apps": [], "total_rewards": 0, "mode": "run"}
            with patch.object(cli, "send_telegram", return_value=0) as send:
                code = cli.send_run_report(logger, summary)
            self.assertEqual(code, 0)
            self.assertTrue((root / "report.md").is_file())
            self.assertEqual(send.call_args[0][0], root / "report.md")
            self.assertEqual(events[0][0], "telegram")

    def test_logger_without_root(self):
        self.assertEqual(cli.send_run_report(SimpleNamespace(event=lambda *a, **k: None), {}), 127)


if __name__ == "__main__":
    unittest.main()
```

## 自我檢查

```
git status --short
git diff --stat
```

只應該改到／新增這些檔案：`reward_collector/cli.py`、`tests/test_cli_telegram.py`。多了別的檔案就還原（`git checkout -- <檔案>`）。

## 結束：提交、推送、等雲端測試

```
git add "reward_collector/cli.py" "tests/test_cli_telegram.py"
git commit -m "feat(cli): run --telegram (S15)"
git push origin HEAD:feat/pc-sync-phone
gh run list --branch feat/pc-sync-phone -L 1
gh run watch <上一行的 run-id> --exit-status
```

確認 `gh run list` 那一筆的標題是剛剛的提交（不是就等 1 分鐘再 list 一次）。`gh run watch` 只執行一次。

### 測試失敗時

```
gh run view <run-id> --log-failed | grep -n "FAIL\|ERROR\|Error\|assert" | head -40
```

只看失敗測試的檔名、行號與訊息，用 `sed -n` 讀那附近 ±15 行，對照本階段的「改成」找出抄錯的地方修正。修正提交訊息用 `fix: <原因> (S15-fix)`，再推送、再 watch。**最多修 3 次**；還失敗就在回報寫出錯誤訊息後停止。

雲端測試通過後回報「第 15 階段完成」，停止。

# 第 16 階段：每天定時收取（工作排程器）

先讀本檔開頭的「共同規則」。

## 背景

新增 `schedule add/remove/list` 子命令：每個時段一個 Windows 工作排程 `PcRewardCollector_HHMM`，呼叫 `schedules/` 裡的小 .cmd 執行 run.bat。

## 開始

```
git fetch origin
git checkout -B kilo-pc-s16 origin/feat/pc-sync-phone
git log --oneline -3
```

最新提交訊息應該含 `(S15)`（或 `(S15-fix)`）。沒有就停下來回報，不要自己補做前一階段。

## 步驟 1：修改 `reward_collector/cli.py`（2 處）

每一處：先執行「定位」那行的 `git grep` 找行號，再用 `sed -n` 讀附近 ±25 行，把「原本」整段換成「改成」（縮排要完全一樣）。

### 1-1

定位：`git grep -n -F 'return count' -- reward_collector/cli.py`

原本：

```python
    return count


def send_run_report(logger, summary: dict) -> int:
    """Write <run>/report.md (this run + today's totals) and send it to Telegram."""
    root = getattr(logger, "root", None)
```

改成：

```python
    return count


def cmd_schedule(args: argparse.Namespace) -> int:
    from . import schedule

    try:
        if args.schedule_command == "add":
            name = schedule.add(args.time, args.apps, bool(args.telegram))
            print(f"[排程] 已新增 {name}：每天 {args.time} 收取 {args.apps}")
        elif args.schedule_command == "remove":
            name = schedule.remove(args.time)
            print(f"[排程] 已刪除 {name}")
        else:
            entries = schedule.list_entries()
            if not entries:
                print("[排程] 目前沒有排程")
            for name, command in entries:
                print(f"{name}  {command}")
    except ValueError as exc:
        print(f"[排程] {exc}")
        return 2
    except (OSError, subprocess.CalledProcessError) as exc:
        print(f"[排程] schtasks 失敗：{exc}")
        return 1
    return 0


def send_run_report(logger, summary: dict) -> int:
    """Write <run>/report.md (this run + today's totals) and send it to Telegram."""
    root = getattr(logger, "root", None)
```

### 1-2

定位：`git grep -n -F 'run.set_defaults(func=cmd_run)' -- reward_collector/cli.py`

原本：

```python
    )
    run.set_defaults(func=cmd_run)

    menu = sub.add_parser("menu", help="互動選單：選擇要收取的 App")
    menu.set_defaults(func=lambda args: interactive_menu())
```

改成：

```python
    )
    run.set_defaults(func=cmd_run)

    schedule_parser = sub.add_parser("schedule", help="每天定時收取（Windows 工作排程器）")
    schedule_sub = schedule_parser.add_subparsers(dest="schedule_command", required=True)
    schedule_add = schedule_sub.add_parser("add", help="新增：每天 HH:MM 收取")
    schedule_add.add_argument("--time", required=True, help="例如 08:30")
    schedule_add.add_argument("--apps", default="all", help="例如 bitwalk,linewalk 或 all")
    schedule_add.add_argument("--telegram", action="store_true", help="每次結束後傳 Telegram")
    schedule_remove = schedule_sub.add_parser("remove", help="刪除 HH:MM 的排程")
    schedule_remove.add_argument("--time", required=True)
    schedule_sub.add_parser("list", help="列出排程")
    schedule_parser.set_defaults(func=cmd_schedule)

    menu = sub.add_parser("menu", help="互動選單：選擇要收取的 App")
    menu.set_defaults(func=lambda args: interactive_menu())
```

## 步驟 2：新增檔案 `reward_collector/schedule.py`

建立這個檔案，內容完全照抄：

```python
"""Daily runs with Windows Task Scheduler (phone CollectorSchedule, PC side).

Each entry is one task "PcRewardCollector_HHMM" that calls a small .cmd kept in
<app root>/schedules/, which runs run.bat without pausing. The PC must be on
and the phone connected at that time; nothing runs inside Python between runs.
"""
from __future__ import annotations

import re
import subprocess
from pathlib import Path

from .paths import app_root

TASK_PREFIX = "PcRewardCollector_"
_TIME = re.compile(r"^([01]?\d|2[0-3]):([0-5]\d)$")
_APPS = re.compile(r"^[a-z0-9,]+$")


def parse_time(value: str) -> tuple[int, int]:
    match = _TIME.match(value.strip())
    if not match:
        raise ValueError(f"時間格式要是 HH:MM（例如 08:30）：{value!r}")
    return int(match.group(1)), int(match.group(2))


def task_name(hour: int, minute: int) -> str:
    return f"{TASK_PREFIX}{hour:02d}{minute:02d}"


def script_text(root: Path, apps: str, telegram: bool) -> str:
    if not _APPS.match(apps):
        raise ValueError(f"App 名稱只能是小寫英數與逗號（例如 bitwalk,linewalk）：{apps!r}")
    extra = " --telegram" if telegram else ""
    return (
        "@echo off\r\n"
        "set RC_NO_PAUSE=1\r\n"
        f'call "{root / "run.bat"}" run --apps {apps} --no-window --no-notify{extra}\r\n'
    )


def add(time_text: str, apps: str, telegram: bool = False, root: Path | None = None, runner=subprocess.run) -> str:
    hour, minute = parse_time(time_text)
    root = root or app_root()
    folder = root / "schedules"
    folder.mkdir(parents=True, exist_ok=True)
    name = task_name(hour, minute)
    script = folder / f"{name}.cmd"
    script.write_text(script_text(root, apps, telegram), encoding="utf-8")
    runner(
        ["schtasks", "/create", "/tn", name, "/sc", "daily", "/st", f"{hour:02d}:{minute:02d}", "/tr", f'"{script}"', "/f"],
        check=True,
        capture_output=True,
    )
    return name


def remove(time_text: str, root: Path | None = None, runner=subprocess.run) -> str:
    hour, minute = parse_time(time_text)
    name = task_name(hour, minute)
    runner(["schtasks", "/delete", "/tn", name, "/f"], check=True, capture_output=True)
    script = (root or app_root()) / "schedules" / f"{name}.cmd"
    if script.is_file():
        script.unlink()
    return name


def list_entries(root: Path | None = None) -> list[tuple[str, str]]:
    """(task name, command line) for every scheduled entry kept in schedules/."""
    folder = (root or app_root()) / "schedules"
    if not folder.is_dir():
        return []
    entries = []
    for script in sorted(folder.glob(f"{TASK_PREFIX}*.cmd")):
        lines = script.read_text(encoding="utf-8").splitlines()
        entries.append((script.stem, lines[-1] if lines else ""))
    return entries
```

## 步驟 3：新增檔案 `tests/test_schedule.py`

建立這個檔案，內容完全照抄：

```python
"""schedule add/remove/list build schtasks calls and per-task .cmd files."""
from __future__ import annotations

import tempfile
import unittest
from pathlib import Path

from reward_collector import schedule


class ScheduleTest(unittest.TestCase):
    def test_parse_time(self):
        self.assertEqual(schedule.parse_time("8:05"), (8, 5))
        self.assertEqual(schedule.parse_time("23:59"), (23, 59))
        for bad in ("24:00", "8", "08:60", "a:b"):
            with self.assertRaises(ValueError):
                schedule.parse_time(bad)

    def test_add_list_remove(self):
        calls = []
        runner = lambda args, **kwargs: calls.append(args)
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            name = schedule.add("08:30", "bitwalk,linewalk", telegram=True, root=root, runner=runner)
            self.assertEqual(name, "PcRewardCollector_0830")
            script = root / "schedules" / "PcRewardCollector_0830.cmd"
            text = script.read_text("utf-8")
            self.assertIn("run --apps bitwalk,linewalk --no-window --no-notify --telegram", text)
            self.assertIn("RC_NO_PAUSE=1", text)
            self.assertEqual(calls[0][:6], ["schtasks", "/create", "/tn", name, "/sc", "daily"])
            self.assertIn("08:30", calls[0])
            entries = schedule.list_entries(root)
            self.assertEqual(entries[0][0], name)
            schedule.remove("8:30", root=root, runner=runner)
            self.assertEqual(calls[1], ["schtasks", "/delete", "/tn", name, "/f"])
            self.assertFalse(script.exists())

    def test_apps_are_validated(self):
        with tempfile.TemporaryDirectory() as tmp:
            with self.assertRaises(ValueError):
                schedule.add("08:30", "bitwalk & del *", root=Path(tmp), runner=lambda *a, **k: None)


if __name__ == "__main__":
    unittest.main()
```

## 自我檢查

```
git status --short
git diff --stat
```

只應該改到／新增這些檔案：`reward_collector/cli.py`、`reward_collector/schedule.py`、`tests/test_schedule.py`。多了別的檔案就還原（`git checkout -- <檔案>`）。

## 結束：提交、推送、等雲端測試

```
git add "reward_collector/cli.py" "reward_collector/schedule.py" "tests/test_schedule.py"
git commit -m "feat(cli): schedule add/remove/list with Windows Task Scheduler (S16)"
git push origin HEAD:feat/pc-sync-phone
gh run list --branch feat/pc-sync-phone -L 1
gh run watch <上一行的 run-id> --exit-status
```

確認 `gh run list` 那一筆的標題是剛剛的提交（不是就等 1 分鐘再 list 一次）。`gh run watch` 只執行一次。

### 測試失敗時

```
gh run view <run-id> --log-failed | grep -n "FAIL\|ERROR\|Error\|assert" | head -40
```

只看失敗測試的檔名、行號與訊息，用 `sed -n` 讀那附近 ±15 行，對照本階段的「改成」找出抄錯的地方修正。修正提交訊息用 `fix: <原因> (S16-fix)`，再推送、再 watch。**最多修 3 次**；還失敗就在回報寫出錯誤訊息後停止。

雲端測試通過後回報「第 16 階段完成」，停止。

# 第 17 階段：版號 0.2.6 → 雲端測試 → 回報

先讀本檔開頭的「共同規則」。

## 開始

```
git fetch origin
git checkout -B kilo-pc-s17 origin/feat/pc-sync-phone
git log --oneline -20
```

應該看到 S1～S16 的完成提交（各含 `(S1)`～`(S16)`）。少了哪一個就在回報寫出來，但仍然繼續做完這個階段。

## 步驟 1：版號

```
git grep -n "__version__ = " -- reward_collector/__init__.py
```

把 `__version__ = "0.2.5"` 改成 `__version__ = "0.2.6"`（如果不是 0.2.5，就把最後一位 +1，回報寫實際版號）。

```
git add reward_collector/__init__.py
git commit -m "chore: bump to 0.2.6 for the phone-guard sync (S17-bump)"
git push origin HEAD:feat/pc-sync-phone
gh run list --branch feat/pc-sync-phone -L 1
gh run watch <上一行的 run-id> --exit-status
```

失敗時照共同規則看 `--log-failed`，只修抄錯的地方（提交用 `(S17-fix)`），最多 3 次。

## 步驟 2：回報（成功或失敗都要寫）

建立 `docs/reports/kilo-local-pc-sync_20261204.md`（資料夾不存在就一起建立），條列：
- 17 個階段各自：有沒有一次通過雲端測試、修了幾次、原因；有沒有出現上下文不足／壓縮（Compaction）；哪個階段最卡、有沒有找不到「原本」區塊。
- 最後一次雲端 run 的網址、結果、測試數量（log 裡 `Ran N tests`）：
  `gh run view <run-id> --log | grep -n "Ran [0-9]* tests\|^.*OK$\|FAILED" | tail -5`
- 有沒有改到提示詞以外的地方、不確定的地方。
- 下次實機測試要看的事件（在每輪的 `events.jsonl`）：`ad_keep_watching`、`ad_stuck`、`ad_play_endcard`、`ad_no_fill`、`ad_no_fill_stop`、`ad_started_late`、`ad_not_loaded`、`clean_restart`、`ad_trapped`、`ad_remote_host`、`ad_redirect_closed`、`action_denied`、`reward_unconfirmed`、`telegram`。

```
git add docs/reports/kilo-local-pc-sync_20261204.md
git commit -m "docs: Kilo local-model report for the phone-guard sync (S17)"
git push origin HEAD:feat/pc-sync-phone
```

## 不可以做

不要發版、不要打標籤、不要合併 main、不要連手機執行收取。

回報「第 17 階段完成」＋一句話結果（版號、最後雲端測試通過或失敗），停止。
