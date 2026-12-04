# 第 3 階段：各 App 設定（頁籤、上限、avoid 詞）

先讀共同規則：`git show origin/main:docs/kilo-local-pc-diff/00_共同規則.md`

## 開始
```
git fetch origin
git fetch https://github.com/wahaha232/reward-ad-guard.git fix/cz-stuck-panel:refs/remotes/guard/cz
git checkout -B kilo-diff-d3 origin/analysis/pc-diff
```

## 要看的地方
手機（每個 App 一段，key 為 bitwalk / ahealth / walkearn / hahago / linewalk / linelottery / cashzine）：
```
git show guard/cz:app/src/main/java/com/rewardadguard/app/collector/AppProfile.kt | grep -n 'key = "\|collectionTabs\|maxRewards\|avoidTerms'
```
每個 App 用 sed 讀它那一段（從 `key = "..."` 往下到下一個 `key =` 之前，分次讀，每次 ≤60 行）。

PC（`reward_collector/apps/` 下 bitwalk、ahealth、walkearn、hahago、linewalk）：
```
grep -n "collection_tabs\|max_rewards\|avoid_terms\|reward_terms" reward_collector/apps/*.py
```
avoid 詞用 sed 讀 `avoid_terms = (` 到 `)`。

## 要回答（每個 App 一列）
1. 收取頁籤：PC vs 手機。
2. 每輪上限 `max_rewards` vs `maxRewards`。
3. avoid 詞：只有手機有的、只有 PC 有的（逐字列出）。
4. 手機有、PC 完全沒有的 App（CASHZINE、自訂 App 等）。
5. 注意：手機多出的 avoid 詞有些是給 PC 沒做的頁籤用的（例：AHEALTH 步行／睡眠、HAHAGO 365／任務）；PC 只收首頁時直接加進去可能擋到首頁獎勵 → 這類標「待確認」。

## 結束
在報告檔尾加「## D3 各 App 設定」一節，提交（`(D3)`）推送。回報「第 3 階段完成」，停止。
