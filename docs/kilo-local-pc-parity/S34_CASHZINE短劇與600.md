# 第 34 階段：CASHZINE 短劇＋「+600」加碼×2

先讀共同規則：`git show origin/main:docs/kilo-local-pc-parity/00_共同規則.md`

## 背景（手機 1.2.64）
- **短劇**：Offer 上「Earned by Watching Shorts」的「Watch Now」→ Shorts 分頁的劇單 → 按「Continue」（上次看的劇）或熱門推薦的第一部（中→右→左，避開左邊浮動控制）→ 播放器。每部看 12～25 秒後上滑換下一部。播放中出現「Claim」等 → 領；跳出階梯面板 → 用 S33 的 `_cz_claim_panel_tiers(track="shorts")`。每天短劇階梯最多 900；最多 30 分鐘；面板開太多次（> 5）或回到劇單超過 3 次就停。
- **+600×2**：Offer 上兩張「+600」卡（閱讀、短劇）把階梯外的加碼金幣存起來，要看廣告領。卡片顯示「N/600」，N > 0 且同列有按鈕才按，按了就是一支加碼廣告。

## 範圍
- 修改 `reward_collector/apps/cashzine.py`（`_step_shorts`、`_step_extra`、`_cz_shorts_play`）
- 新增 `tests/test_cashzine_shorts.py`

## 規格

### 1. `_step_shorts()`
常數：`SHORTS_MAX = 30*60`、`SHORTS_PANEL_OPENS = 5`、`SHORTS_REPLAYS = 3`、`SHORTS_WATCH = (12.0, 25.0)`。
- `state.shorts_today() >= SHORTS_DAILY_CAP` → 記 `cz_shorts_cap_reached`，return；`done_today("shorts")` → 記 `cz_shorts_all_claimed_skip`，return。
- `_cz_open_offer("cz_shorts")` → `_cz_scroll_find("cz_shorts_find", 6, shorts_entry)` → 點（`cz_shorts_entry`）→ 等 3 秒 → `_cz_shorts_play("cz_shorts_open")` 失敗 return。
- 迴圈（`videos` 計數；暫停時間扣掉）：
  1. 達收取上限、短劇今日達上限、超過 `SHORTS_MAX`（記 `cz_shorts_time_cap`）、今天已做完 → 結束。
  2. 隨機等 12～25 秒（看這一部）。
  3. 截圖 `s`：
     - Awarded → `_reward_done`、`add_shorts(amount)`、`_cz_after_award()`、continue。
     - `_cz_close_no_video(s)` → continue。
     - `shorts_claim(s)` → 點（`cz_shorts_claim`）→ 等 2 秒 → Awarded 同上；是面板或有 `tier_claim` → `_cz_claim_panel_tiers("cz_shorts_tier", track="shorts")`；都不是 → 記 `cz_shorts_claim_no_award`、按返回。continue。
     - `earn_panel(s)` → `panel_opens += 1`、記 `cz_shorts_panel_open`；> `SHORTS_PANEL_OPENS` 結束；否則 `_cz_claim_panel_tiers(...)`、continue。
     - `_cz_real_ad(s)` → `handle_ad(assume_ad=True)`、continue。
     - 在劇單或 Offer（一集結束、廣告的返回）→ `lost += 1`、記 `cz_shorts_lost`；> `SHORTS_REPLAYS` 結束；在 Offer 就結束；否則 `_cz_shorts_play(...)` 失敗也結束。continue。
  4. 上滑換下一部：x = w×亂數(0.40～0.60)，從 h×亂數(0.70～0.78) 到 h×亂數(0.22～0.30)，250～450 ms；`videos += 1`。每 10 部記一次 `cz_shorts_screen`（畫面文字前 1500 字）。
- 結束記 `cz_shorts_done`（videos、minutes）。

### 2. `_cz_shorts_play(label) -> bool`
- 截圖劇單；`shorts_play_candidates` 空 → 記 `cz_shorts_list_screen`（畫面文字），return False。
- 依序點候選，第一個點擊成功的就停（`cz_shorts_play`）；都失敗 → 記 `cz_shorts_not_playing`，False。
- 等 4 秒截圖；仍在劇單 → 記 `cz_shorts_not_playing`，False；否則記 `cz_shorts_player_screen`（第一次，畫面文字），True。

### 3. `_step_extra()`
- `_videos_out()` → 記 `cz_skip_no_video`（step=extra），return。
- `_cz_open_offer("cz_extra")`；`seen = set()`。
- 最多 7 頁：截圖 → `extra_cards(s)` 的每張卡：kind 已看過就略過；記 `cz_extra_card`（kind、saved、total、button、row）；`saved <= 0` 略過；沒有按鈕 → 記 `cz_extra_no_button`（保留截圖），略過；有按鈕 → 點（`cz_extra_claim`）→ `_cz_ad_reward(f"cz_extra_{kind}", s, depth=1, extra=True)` → 兩種都看過就結束，否則重新 `_cz_open_offer()`（失敗結束）並 break 到下一頁迴圈。
- 兩種都看過就結束；否則往下捲一頁（同 `_cz_scroll_find` 的捲法）。
- 結束記 `cz_extra_done`（cards）。

## 測試案例（tests/test_cashzine_shorts.py）
1. 短劇今日已達 900 → 不開 Offer。
2. 短劇迴圈：第一張是播放器（沒有特別東西）→ 上滑一次；第二張 Awarded「+30 coins」→ rewards +1、`shorts_today` +30；第三張回到劇單且 replay 失敗 → 結束。
3. 播放中 `shorts_claim` 點擊後出現面板 → 呼叫 `_cz_claim_panel_tiers(track="shorts")`。
4. 面板連續出現 6 次 → 第 6 次結束迴圈。
5. `_cz_shorts_play`：候選第一個點擊失敗（tap 回傳 False）、第二個成功 → 回傳 True。
6. `_step_extra`：卡片 reading 210/600 有按鈕 → `_cz_ad_reward(..., extra=True)` 被呼叫；shorts 0/600 → 不點。
（patch 掉等待與亂數。）

## 完成條件
- 雲端測試全部通過。
- 提交訊息：`feat(cashzine): shorts and +600 extra rewards (S34)`
