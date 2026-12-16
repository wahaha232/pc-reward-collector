# 第 33 階段：CASHZINE 看小說（用節點樹讀畫面）＋階梯領取面板

先讀共同規則：`git show origin/main:docs/kilo-local-pc-parity/00_共同規則.md`

## 背景
看小說的閱讀頁是 FLAG_SECURE：**PC 截圖是全黑的**，OCR 讀不到。手機版在閱讀頁只讀無障礙節點樹。PC 版可以用 `adb.ui_dump_xml()`（uiautomator dump）讀節點文字——FLAG_SECURE 只擋截圖、不擋節點，但**要實機確認**。所以這一階段做成：先用節點樹，連續讀不到就放棄這一步（記事件），不影響其他步驟。

閱讀規則（手機 1.2.64）：
- 每天閱讀最多 1000 金幣（另外 800 是 +600 等加碼）；App 只認「有在捲動」。
- 上下交替滑動（看起來像在讀、又不會一直跑到章節末），每次間隔 3～5 秒。
- 右上角計數變成「Claim」→ 點它打開「Earn coins daily」階梯面板 → 依序領每個可領的階梯（每領一格會有 Awarded，可以再看一支加碼廣告，用 S30 的 90 秒上限）。
- 右上角金幣數增加或跳出「+N」都算有進度；**15 分鐘**沒進度 → 停（今天的都領完或暫時不算）；最多 45 分鐘。
- 面板上沒有可領、也沒有「Earn N more coins to claim」→ 今天閱讀全部領完，記「今天做完」旗標，下次不再進來。

## 範圍
- 修改 `reward_collector/cashzine_rules.py`（新增 `lines_from_tree`）
- 修改 `reward_collector/apps/cashzine.py`（`_step_reading`、`_cz_claim_panel_tiers` 等）
- 新增 `tests/test_cashzine_reading.py`

## 規格

### 1. 節點樹轉成 OCR 行
`lines_from_tree(tree, width, height) -> SimpleNamespace`：回傳和 snapshot 一樣能給 S28/S29 函式用的物件：`ocr.lines`（每個有文字的節點一行：text 用 `node.label`、bounds 用 `node.bounds`，略過空字串和面積 0 的節點）、`ocr.width/height`、`foreground` 由呼叫端補。先看 `UiTree` 怎麼走訪節點：`git grep -n "class UiTree" -A 30 -- reward_collector/ui.py`。

### 2. `_cz_read_nodes(label) -> SimpleNamespace | None`
- `xml = self.adb.ui_dump_xml()`；None → 回傳 None。
- `UiTree.parse(xml)` 失敗 → 記 `ui_dump_parse_error`，回傳 None。
- 尺寸用 `self.adb.screen_size()`（只在第一次讀，之後快取）；前景用 `self.adb.foreground()`。
- 把 xml 存到本輪資料夾 `<label>.ui.xml`（每 20 次存一次就好，避免太多檔案；第一次一定存）。
- 記事件 `cz_nodes`（label、lines=行數）。

### 3. `_step_reading()`
常數：`READING_MAX = 45*60`、`READING_STALL = 15*60`、`READING_REOPENS = 2`、`NODE_FAIL_LIMIT = 3`。
- `state.reading_today() >= READING_DAILY_CAP` → 記 `cz_reading_cap_reached`，return；`state.done_today("reading")` → 記 `cz_reading_all_claimed_skip`，return。
- `_cz_open_offer("cz_read")` → `_cz_scroll_find("cz_read_find", 6, read_now_button)` → 點（`cz_read_now`）→ 等 3 秒 → `_cz_enter_reader("cz_read")`（第 4 點），失敗 return。
- 迴圈（用單調時間；暫停時間要扣掉：用 `self.control.paused_seconds` 的差）：
  1. 達收取上限、超過 `READING_MAX`（記 `cz_reading_time_cap`）、或距上次進度超過 `READING_STALL`（記 `cz_reading_stalled`）→ 結束。
  2. 滑動：x = w×亂數(0.35～0.65)；低點 h×亂數(0.58～0.66)、高點 h×亂數(0.34～0.42)；時間亂數 280～520 ms；上下交替（第一次往上滑）。`swipes += 1`。
  3. 等 3～5 秒（`_cz_pause`）。
  4. `s = _cz_read_nodes(f"cz_read_{swipes}")`：None → `node_fails += 1`，達 `NODE_FAIL_LIMIT` → 記 `cz_reading_unavailable`（reason=ui_dump_failed）並結束整個閱讀步驟；否則 continue。成功就 `node_fails = 0`。
  5. 不在閱讀頁（`_cz_on_reader(s)` = `is_reading_activity(前景 activity)` 或有 `reader_counter` 或有 `reader_claim`）：`lost += 1`、記 `cz_reading_lost`；Awarded → `_cz_close_awarded()`；面板 → 返回；`_cz_real_ad` → `handle_ad(assume_ad=True)`；其他 → 重開次數 < `READING_REOPENS` 就 `_cz_enter_reader()` 重進（成功 lost 歸零）；`lost >= 3` 結束。
  6. 在閱讀頁：`reader_coins` 與上次不同、或有 `reader_plus` → 記 `cz_read_corner`（coins、plus、swipes），更新進度時間。
  7. `reader_coins >= READING_DAILY_CAP` → 記 `cz_reading_cap_reached`，有 `reader_claim` 就先領，然後結束。
  8. 有 `reader_claim` → 更新進度時間 → 點它（`cz_reader_claim`）→ 等 2 秒 → `_cz_claim_panel_tiers("cz_read_tier", track="reading")`；之後今天已做完或 `reading_today >= 1000` → 結束。
- 結束記 `cz_reading_done`（swipes、minutes）。

### 4. `_cz_enter_reader(label)`
- 用節點讀畫面；已在閱讀頁 → 回傳它。
- 沒有 `start_reading_button`：表示落在首頁 → **改用截圖**（首頁不是 FLAG_SECURE）找 `book_cover_candidates`，依序點直到有一個點擊成功（`cz_read_book`），等 3 秒；都沒有 → 記 `cz_read_no_book`，回傳 None。
- 有 `start_reading_button`（用截圖或節點找都可以）→ 點（`cz_start_reading`）→ 等 3 秒 → 節點確認在閱讀頁，否則記 `cz_reading_not_open`，回傳 None。

### 5. `_cz_claim_panel_tiers(kind, track)`（短劇 S34 也會用；track 是 `"reading"` 或 `"shorts"`）
最多 6 次：
- 面板用截圖讀（面板不是 FLAG_SECURE；若截圖全黑或沒有任何 OCR 行，改用節點讀）。
- Awarded → `_reward_done`、`awarded_amount` 有值就加到 `state.add_reading`/`add_shorts`、`_cz_after_award()`、continue。
- 不是面板也沒有 `tier_claim` → 第一次時記 `cz_panel_missing`，return。
- 沒有 `tier_claim` → 記 `cz_panel_no_tier`；`panel_all_claimed` → `state.mark_done(track)`，記 `cz_done_today`（kind=track）；break。
- 隨機等 0.8～1.8 秒，點階梯（`cz_tier_claim`），等 2 秒；Awarded → 同上計數＋`_cz_after_award(f"cz_tier_award_{i}")`；不是 → 記 `cz_tier_no_award`，break。
- 最後畫面仍是面板 → 按返回、等 1.5 秒。

## 測試案例（tests/test_cashzine_reading.py）
1. `lines_from_tree`：用一小段 uiautomator XML（自己寫 3 個 node，其中一個 text 空）parse 後轉換 → 2 行，bounds 正確。
2. `_step_reading`：替換 `_cz_read_nodes` 連續回傳 None 3 次 → 事件 `cz_reading_unavailable`，沒有丟例外，步驟結束。
3. `state.done_today("reading")` 為 True → 不開 Offer。
4. 閱讀迴圈：第 1 次節點有右上「Claim」→ 呼叫 `_cz_claim_panel_tiers`（替身）；替身裡 `mark_done("reading")` → 迴圈結束。
5. `_cz_claim_panel_tiers`：面板有「Claim」→ 點擊後 Awarded「+30 coins」→ rewards +1、`reading_today` +30；下一次面板沒有 Claim、沒有「to claim」、行數夠 → `done_today("reading")` True。
6. 滑動方向交替：連續兩次 swipe 的起點 y 一個大一個小。
（patch 掉 `time.sleep`、`_cz_pause`，並讓單調時間可控。）

## 完成條件
- 雲端測試全部通過。
- 提交訊息：`feat(cashzine): reading via ui dump and tier panel (S33)`
- 回報時特別說明：閱讀頁節點讀取**必須實機確認**；若 uiautomator dump 在閱讀頁也讀不到，這一步會自動放棄並記 `cz_reading_unavailable`，閱讀仍要交給手機守衛。
