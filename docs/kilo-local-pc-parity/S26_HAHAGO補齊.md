# 第 26 階段：HAHAGO 補齊（首頁＋365＋個人→任務）

先讀共同規則：`git show origin/main:docs/kilo-local-pc-parity/00_共同規則.md`

## 背景
PC 版 HAHAGO 只收首頁、每輪最多 3 個。手機版 1.2.64（使用者 2026-11-14／11-24 截圖確認）：
- **首頁**：步數里程碑 2k／4k／6k／8k／10k 和大顆的 20 H 泡泡。
- **365**：「上傳步數」。注意「今日上傳步數：9,977 步」是統計文字，2026-11-14 被點了 6 次 → 用**完全相等**比對。
- **任務**：個人 → 任務，進入「← 每月任務」頁（沒有底部列），「簽到」按鈕，頁面往下還有，**垂直捲動 3 頁**、先捲到頂。
- 已完成的按鈕只變灰色 → 開啟 S25 的兩個開關。
- 每輪上限 12、同一按鈕最多 2 次、廣告最短看 15 秒、逾時 100 秒。

依賴 S22（tab_paths、tab_scrolls、alt_chrome_terms）、S23（拒絕文字「今日已上傳過相同的步數」）、S25（skip_no_reward_repeat、skip_grey_buttons）。

## 範圍
- 修改 `reward_collector/apps/hahago.py`
- 新增 `tests/test_hahago.py`
- 既有 `tests/test_profiles.py` 若斷言 HAHAGO 舊設定而失敗：只改那幾個斷言，回報列出

## 規格（hahago.py；先看現況 `git show HEAD:reward_collector/apps/hahago.py`）
- `collection_tabs = ("首頁", "365", "任務")`
- `tab_points = {"365": (328, 2480), "首頁": (140, 2480), "個人": (1078, 2480)}`（手機版座標，1220×2712 參考畫面）
- `tab_paths = {"任務": ("個人", "任務")}`
- `tab_scrolls = {"任務": TabScroll(pages=3)}`（垂直）
- `alt_chrome_terms = ("每月任務", "任務說明")`
- `reward_terms = ("上傳步數", "簽到", "領取", "領取獎勵", "補簽", "觀看廣告", "觀看影片", "2k", "4k", "6k", "8k", "10k", "20")`
- `exact_terms = ("上傳步數", "簽到", "2k", "4k", "6k", "8k", "10k", "20")`（「每日簽到」「每日7500步簽到」是標題；里程碑數字不能命中「12 / 7分」或日期）
- `avoid_terms`：保留現有全部，再加：
  `"上傳紀錄", "還沒上傳", "前往", "得獎名單", "總次數", "今日上傳步數", "今日獲得積分", "更新時間", "總步數", "總積分"`
- 刪掉現有 reward_terms 裡的「每日簽到」「寶箱」「金幣」（手機版沒有，且「金幣」會命中說明文字）。
- `chrome_terms`、`page_markers` 不變。
- `max_rewards = 12`、`max_repeat_per_target = 2`、`ad_min_watch = 15.0`、`ad_timeout = 100.0`
- `skip_no_reward_repeat = True`、`skip_grey_buttons = True`
- 先確認 `exact_terms` 在 base 的比對邏輯：`git grep -n "exact_terms" -- reward_collector/apps/base.py reward_collector/screen.py`，確定「完全相等」的詞只在整行（normalize 後）相等時才命中。如果現有邏輯不是這樣，**不要改 base**，回報給使用者。

## 測試案例（tests/test_hahago.py）
1. 設定值：三個頁籤、`tab_paths["任務"] == ("個人", "任務")`、`tab_scrolls["任務"].horizontal is False`、兩個開關 True、`max_rewards == 12`。
2. 候選判斷（假 Snapshot）：
   - 「上傳步數」→ 候選；「今日上傳步數：9,977 步」→ 不是候選；
   - 「簽到」→ 候選；「每日7500步簽到」→ 不是候選；
   - 「4k」→ 候選；「12 / 7分」→ 不是候選；
   - 「前往」→ 不是候選。
3. `_on_sub_page`：OCR 有「每月任務」、沒有底部列 → True。

## 完成條件
- 雲端測試全部通過。
- 提交訊息：`feat(hahago): 365 and monthly tasks tabs like the phone (S26)`
- 回報時列出要實機確認的項目：「個人」座標 (1078,2480) 是否正確、「任務」入口文字 OCR 讀得到、灰色判斷門檻在 PC 截圖上是否正確。
