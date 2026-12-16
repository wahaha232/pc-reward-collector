# 第 13 階段：avoid 詞同步

先讀共同規則：`git show origin/main:docs/kilo-local-pc-sync/00_共同規則.md`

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
