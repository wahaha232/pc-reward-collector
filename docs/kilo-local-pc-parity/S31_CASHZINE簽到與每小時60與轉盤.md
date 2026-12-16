# 第 31 階段：CASHZINE 每日簽到、每小時 +60、轉盤（Lucky Draw）

先讀共同規則：`git show origin/main:docs/kilo-local-pc-parity/00_共同規則.md`

## 背景
把 S30 的三個空殼 `_step_checkin`、`_step_watch60`、`_step_lucky` 換成真正流程（手機 1.2.64 的做法）。

## 範圍
- 修改 `reward_collector/apps/cashzine.py`
- 新增 `tests/test_cashzine_steps1.py`

## 規格

### 1. `_step_checkin()`（簽到要看一支廣告）
- `_cz_open_offer("cz_checkin")` 失敗 → return。
- `_cz_scroll_find("cz_checkin_find", 2, finder)`：finder 回傳 `check_in()` 結果中狀態不是 `not_found` 的。
- 狀態 `ready` → console `CASHZINE：每日簽到（看廣告）`，點按鈕（事件 `cz_checkin_tap`），成功就 `_cz_ad_reward("cz_checkin", page)`。
- 狀態 `done` → 記 `cz_checkin_done_today`。

### 2. `_step_watch60()`（每小時一支，+60）
- `_videos_out()` → 記 `cz_skip_no_video`（step=watch60），return。
- `state.watch_due_at > time.time()` → 記 `cz_watch_cooldown`（due_in_seconds），return。
- `_cz_open_invite("cz_watch")` 失敗 → return。
- `watch_state(page)`：
  - cooldown → `state.watch_due_at = time.time() + 秒數`，記 `cz_watch_cooldown`。
  - unknown → 記 `cz_watch_pill_missing`。
  - ready → 點 pill（`cz_watch_pill`）→ 等 1.8 秒 → 截圖 sheet → `_cz_close_no_video` 有就 return → 找 `watch_videos_button`，沒有就記 `cz_watch_button_missing`、按返回、return → 點它（`cz_watch_tap`）→ `_cz_ad_reward("cz_watch60", sheet)` 成功就 `state.watch_due_at = time.time() + WATCH_COOLDOWN`。
- `watch60_again`（最後一步）會因為冷卻時間自動略過或再看一次，不用另外處理。

### 3. `_step_lucky()`（轉盤，不看廣告）
常數：`LUCKY_MAX_DRAWS = 12`、`LUCKY_RESULT_WAIT = 15.0`、`LUCKY_REOPENS = 2`。
- 現在小時不在 `lucky_session_open` → 記 `cz_lucky_closed`（hour），return。
- `_cz_open_offer("cz_lucky")` → 開轉盤：`_cz_scroll_find(..., 8, lucky_entry)` 找按鈕 → 點（`cz_lucky_entry`）→ 最多 6 次每 1.5 秒截圖直到 `on_wheel`（失敗 return）。把「開轉盤」寫成 `_cz_open_wheel(label)` 方便重開。
- 迴圈（`draws < LUCKY_MAX_DRAWS`，達到收取數量上限也停）：
  1. 若上一次不是用「Try Again」開始：讀 `remaining_chances`（有值就記住；為 0 就結束）；找 `go_button`，找不到就再等 1.5 秒重拍最多 2 次，仍找不到用 `go_button_fallback`（記 `cz_lucky_go_fallback`），還是沒有就記 `cz_lucky_no_go` 結束；隨機等 1.5～4 秒後點 GO（`cz_lucky_go`）。
  2. `draws += 1`、剩餘次數減 1。
  3. 最多 15 秒每 1.5 秒截圖：不在轉盤且 `_cz_real_ad` → `handle_ad(assume_ad=True)` 後繼續等；`draw_result` 有結果就跳出。
  4. 沒結果：`misses += 1`，記 `cz_lucky_no_result`，連續 2 次就結束，否則重拍後繼續。
  5. 有結果：記 `cz_lucky_result`（won、text、close）。won → `_reward_done(result, "cz_lucky")`。
     - won 且沒有 close（Awarded 對話框）→ `_cz_after_award(f"cz_lucky_award_{draws}")`（它的「Win double rewards」會用加碼廣告規則）。
     - close 是「Try Again」：還有次數（未知也算有）且未達上限 → 隨機等 1.5～3.5 秒點它（`cz_lucky_try_again`），標記「用 Try Again 開始了下一次」，直接回到迴圈開頭（不用再點 GO）；沒次數 → 按返回並結束（**沒中獎時按返回會離開整個轉盤頁**，所以只有最後才按返回）。
     - 其他 close → 點它（`cz_lucky_close`）；沒有 close → 按返回。
  6. 等 1.5 秒重拍：不在轉盤 → 記 `cz_lucky_left`；重開次數 < `LUCKY_REOPENS` 且還有次數 → 重新 `_cz_open_offer` + `_cz_open_wheel`，否則結束。

## 測試案例（tests/test_cashzine_steps1.py）
替換 `_cz_open_offer`、`_cz_open_invite`、`_cz_screen`、`_cz_ad_reward`、`_cz_after_award` 為替身，用假截圖序列驅動。
1. 簽到 ready → 點了按鈕並呼叫 `_cz_ad_reward("cz_checkin", ...)`；done → 事件 `cz_checkin_done_today`、沒有點擊。
2. +60：`watch_due_at` 在未來 → 不開 Invite；pill 顯示「59:00」→ `watch_due_at` 約為現在 +3540；ready 且廣告成功 → `watch_due_at` 約為現在 +3600。
3. +60：`_videos_out()` → 事件 `cz_skip_no_video`。
4. 轉盤時段外（用 patch 讓目前小時為 4）→ 事件 `cz_lucky_closed`、沒有任何點擊。
5. 轉盤：Remaining Chances 2、第一次結果「gift package is empty」＋「Try Again」、第二次「Congratulations +25 coins」＋「Collect」→ rewards +1、Try Again 被點一次、GO 只點一次。
6. 轉盤：Remaining Chances 0 → 不點 GO。
（測試裡把 `time.sleep` 和 `_cz_pause` patch 掉，避免真的等待。）

## 完成條件
- 雲端測試全部通過。
- 提交訊息：`feat(cashzine): check-in, hourly +60 and lucky draw (S31)`
