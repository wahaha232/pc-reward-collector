# 第 24 階段：AHEALTH 補齊（首頁＋步行＋睡眠）

先讀共同規則：`git show origin/main:docs/kilo-local-pc-parity/00_共同規則.md`

## 背景
PC 版 AHEALTH 只收首頁、每輪最多 3 個。手機版 1.2.64（使用者 2026-11-14／11-25 確認的獎勵位置）：
- **首頁**：「健康年齡獎勵」橫條（0/20/40… 分鐘的領取），在畫面約 75% 高度，**橫向捲動**最多 6 頁。首頁往下的「更多健康習慣」（深蹲、喝水…）會啟動運動追蹤，**不要往下捲、不要點**。
- **步行**（首頁 → 步行卡片）：每 500 步一枚金幣的「領取」，在約 36% 高度的橫向金幣列，最多 6 頁。頁面沒有底部列，認得出的字：「領取步數點數」「每500步數獲得隨機點數」。
- **睡眠**（首頁 → 睡眠卡片）：「獎勵點數」每睡滿 2 小時一個「領取」（2/4/6/8 小時），約 77% 高度的橫向列，最多 3 頁；還有「獲得更多積分」（看廣告，每睡 12 分鐘 1 點、每天最多 40，使用者算它是獎勵）。認得出的字：「每睡滿2小時可獲得隨機點數」「每週睡眠報告」。
- 領取後跳出「Np 已領取！」單，只按「完成」，不按「2倍點數」。
- 睡眠模式畫面（「睡眠模式已開啟」）不能碰。
- 每輪上限 60、同一按鈕最多 2 次、廣告最短看 5 秒、逾時 60 秒。

這一階段依賴 S22（tab_paths、tab_scrolls、alt_chrome_terms）和 S23（done_terms、blocker_screens）。

## 範圍
- 修改 `reward_collector/apps/ahealth.py`
- 新增 `tests/test_ahealth.py`
- 既有 `tests/test_profiles.py` 若有斷言 AHEALTH 舊設定（例如 `max_rewards == 3`、只有首頁）而失敗：只改那幾個斷言成新設定，回報時列出改了哪幾行

## 規格（ahealth.py 改成以下設定；先 `git show HEAD:reward_collector/apps/ahealth.py` 看現況）
- `collection_tabs = ("首頁", "步行", "睡眠")`
- `tab_points` 不變（`首頁 (150, 2550)`、`福利 (720, 2550)`）
- `tab_paths = {"步行": ("首頁", "步行"), "睡眠": ("首頁", "睡眠")}`
- `tab_scrolls = {"首頁": TabScroll(pages=6, horizontal=True, at_y=0.75), "步行": TabScroll(pages=6, horizontal=True, at_y=0.36), "睡眠": TabScroll(pages=3, horizontal=True, at_y=0.77)}`（`from .base import BaseApp, TabScroll`）
- `alt_chrome_terms = ("領取步數點數", "每500步數獲得隨機點數", "每睡滿2小時可獲得隨機點數", "每週睡眠報告")`
- `done_terms = ("完成",)`
- `blocker_screens = {"睡眠模式已開啟": "AHEALTH 睡眠模式中，請手動按「我醒了」"}`
- `reward_terms = ("領取", "簽到", "每日簽到", "獲得更多積分")`
- `ad_button_words = ("廣告", "影片", "watch", "video", "獲得更多積分")`
- `avoid_terms`：保留現有全部，**刪掉「更多」**（會擋到「獲得更多積分」），改加「更多健康習慣」；再加入：
  `"領取步數點數", "步數點數", "2倍點數", "倍點數", "觀看廣告", "短片", "短影音", "影音", "觀看", "看影片"`
  （「健康短片：觀看 1 部健康短影音並領取點數」會打開影片串流，2026-11-14 誤點過。）
- `max_rewards = 60`、`max_repeat_per_target = 2`、`ad_min_watch = 5.0`、`ad_timeout = 60.0`（後兩個原本就是）
- 注意：avoid 詞「觀看」會擋到「獲得更多積分」嗎？不會（字不同），但請在測試裡確認 `獲得更多積分` 是候選、`觀看 1 部健康短影音並領取點數` 不是。
- 「步行」「睡眠」這兩步是首頁上的卡片標題，沒有 `tab_points`，靠 OCR 找字；找不到就跳過那個頁籤（S22 的行為）。

## 測試案例（tests/test_ahealth.py）
1. 設定值：`collection_tabs`、`tab_paths`、三個 `tab_scrolls` 都是水平、`done_terms`、`blocker_screens` 的鍵、`max_rewards == 60`。
2. avoid 詞：`"更多"` 不在 avoid、`"更多健康習慣"` 在。
3. 候選判斷（用既有 `_pick_reward` 加假 Snapshot，參考 `tests/test_flows.py` 怎麼造 Snapshot）：
   - OCR 行「獲得更多積分」→ 是候選；
   - 「觀看 1 部健康短影音並領取點數」→ 不是候選；
   - 「2倍點數」→ 不是候選；
   - 「領取」→ 是候選。
4. `_on_sub_page`：OCR 有「每500步數獲得隨機點數」且沒有底部列 → True。

## 完成條件
- 雲端測試全部通過。
- 提交訊息：`feat(ahealth): home strip, walk and sleep tabs like the phone (S24)`
- 回報時列出：實機要確認「步行」「睡眠」卡片 OCR 讀得到、橫向列的 at_y 高度對不對（本地模型無法實機確認）。
