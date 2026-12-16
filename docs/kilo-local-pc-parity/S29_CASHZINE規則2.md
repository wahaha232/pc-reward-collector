# 第 29 階段：CASHZINE 畫面規則（二）— 轉盤、看小說、短劇、階梯面板

先讀共同規則：`git show origin/main:docs/kilo-local-pc-parity/00_共同規則.md`

## 背景
延續 S28，在 `cashzine_rules.py` 加入轉盤（Lucky Draw）、看小說、短劇、階梯領取面板的判斷函式。只寫純函式，不點擊。約定（snapshot 結構、`loose`、`exact`、Target）同 S28。

## 範圍
- 修改 `reward_collector/cashzine_rules.py`（只新增）
- 修改 `tests/test_cashzine_rules.py`（只新增測試）

## 規格

### 轉盤（每天 4 個時段，每段 10 次，不用看廣告）
```
LUCKY_SESSIONS = ((5, 10), (11, 15), (16, 19), (20, 24))   # [開始, 結束) 小時
RESULT_CLOSE = ("Try Again", "OK", "Collect", "Claim", "Got it", "Confirm", "Continue")
```
1. `lucky_session_open(hour) -> bool`
2. `lucky_entry(snapshot)`：找 loose 含 `spintowinluckydraw` 的標題（`y1 > h*0.12` 且 `y2 < h*0.85`），再找 loose 等於 `gogetitnow`、中心 y 在 `標題 y1-60 ～ 標題 y2+320`、`y2 < h*0.88` 的按鈕，取離標題最近的。標題本身點了沒反應，**只回傳按鈕**。
3. `on_wheel(snapshot)`：全文含 `spinningwheel` 或 `remainingchances`。
4. `remaining_chances(snapshot) -> int | None`：
   - 每行原文（換行換空白）不含 `doubling`（不分大小寫）時套 `Remaining\s*Chances\s*[:：]?\s*(\d{1,2})(?!\d)`（不分大小寫）；
   - 找不到時：找 loose 以 `remainingchances` 開頭且不含 `doubling` 的標籤行，取同一列（中心 y 差 < 標籤高度）、在它右邊、全是數字的最左邊一行。
5. `go_button(snapshot)`：exact `GO`（中心 y 在 `h*0.25～h*0.85`）；否則 loose 為 `g0`、`6o`、`go0` 且中心 x 在 `w*0.35～0.65`、中心 y 在 `h*0.35～0.80`。
6. `go_button_fallback(snapshot)`：`on_wheel` 才給；x = w/2；y = 「Remaining Chances」行（`y2 < h*0.48`，取最下面的）的 y2 與「Event Description」行（`y1 > h*0.70`，取最上面的）的 y1 的中點，兩者缺一就用 `h*0.605`；回傳中心在 (x,y)、邊長 80 的 Target，source `go_fallback`。
7. `draw_result(snapshot) -> tuple[bool, bool, str, Target | None] | None`，回傳 (shown, won, text, close)：
   - `awarded` → `(True, True, "+N coins" 或 "Awarded", None)`（獎品就是 Awarded 對話框，用返回關）。
   - empty = 全文含 `giftpackageisempty` 或 `keeptrying`；won = 不是 empty 且（含 `congratulations`、`youwon`、`youhavewon`，或原文有 `\+\s*\d+\s*coins` 且不含 `tryagain`）。
   - 不是 empty、不是 won、也不含 `tryagain` → None。
   - close = RESULT_CLOSE 中第一個 exact 找得到（中心 y 在 `h*0.2～0.9`）的；text = 含 `giftpackage`/`congratulations`/`coins` 的第一行。

### 看小說
8. `read_now_button(snapshot)`：loose 等於 `readnow`、`y1 > h*0.12`、`y2 < h*0.88`，取最上面的。
9. `book_cover_candidates(snapshot) -> list[Target]`：找 loose 等於 `editorschoice` 的標題；三欄依「中 → 右 → 左」順序（中 `w*0.34～0.68`、右 `w*0.68～w`、左 `0～w*0.34`，以中心 x 判斷），每欄找 `y1 > 標題 y2 + h*0.08`、`y2 < h*0.86`、loose 長度 >= 4、不是 `is_avoided` 的最上面一行（書名），封面點擊點在書名上方 `h*0.05`（y 必須大於標題 y2，否則略過該欄）。回傳的 Target bounds 是書名左右、點擊 y ±20。
10. `start_reading_button(snapshot)`：loose 是 `startreading`、`continuereading` 或 `readnow`，且 `y1 > h*0.5`。
11. `is_reading_activity(activity)`：含 `page.read.`（不分大小寫）或以 `ReadActivity` 結尾。
12. `reader_claim(snapshot)`：loose 等於 `claim` 且在右上角（`y2 <= h*0.08`、中心 x >= `w*0.6`）。
13. `reader_counter(snapshot) -> str | None`：右上角那一區、原文 strip 後只含數字、`:`、`s`、`+` 的第一行。
14. `reader_coins(snapshot) -> int | None`：`y2 <= h*0.12`、中心 x >= `w*0.55`、原文符合 `[0-9][0-9,]{0,6}` 的行中最大的數字（去逗號）。
15. `reader_plus(snapshot) -> int | None`：`y2 <= h*0.25`、中心 x >= `w*0.45`、原文符合 `^\+\s*(\d{1,4})$` 的最大值。

### 短劇
16. `shorts_entry(snapshot)`：loose 等於 `earnedbywatchingshorts` 的標題（`y1 > h*0.10`、`y2 < h*0.85`）附近（中心 y 在標題 `y1-40 ～ y2+260`、`y2 < h*0.88`）loose 等於 `watchnow` 的按鈕，取最近的。
17. `shorts_play_candidates(snapshot) -> list[Target]`：先 exact `Continue`（`y2 < h*0.90`），再找 loose 含 `hotdramarecommendations` 的標題，用第 9 點同樣的三欄規則（書名最短長度改成 3、source `shorts_poster`）。
18. `on_shorts_list(snapshot)`：`has_bottom_bar` 且（全文含 `hotdramarecommendations` 或有 exact `Continue`）。
19. `shorts_claim(snapshot)`：不在短劇列表時，loose 為 `claim`、`claimnow`、`claimreward`、`collect`、`receive`，且 `y1 > h*0.05`、`y2 < h*0.95`。

### 階梯領取面板（閱讀與短劇共用）
20. `earn_panel(snapshot)`：全文含 `earncoinsdaily` 或 `earnedbywatchingshorts`。
21. `tier_claim(snapshot)`：先找 loose 等於 `claim`、**不在**右上角、`y1 > h*0.3` 的行；沒有就找 loose 等於 `claimnow` 且 `y1 > h*0.3`。
22. `panel_all_claimed(snapshot)`：`earn_panel` 且沒有 `tier_claim`，且全文**不**符合正規式 `toclaim(?!all)`（「Earn 59 more coins to claim 60 coins」表示還有；「…watching videos to claim all」不算），且 OCR 行數 >= 8（還在載入的面板字很少，不能當證據）。

## 測試案例（新增到 tests/test_cashzine_rules.py）
1. `lucky_session_open`：5、14、23 → True；4、15、19 → False。
2. `lucky_entry`：標題＋下方 200 px 的「Go get it now」→ 回傳按鈕；只有標題 → None。
3. `remaining_chances`：「Remaining Chances: 10」→ 10；「Remaining Chances for Doubling: 0」→ None；標籤與數字分兩行 → 讀到數字。
4. `go_button` 與 `go_button_fallback`：有「GO」→ go；沒有 GO 但在轉盤頁 → fallback 在中線。
5. `draw_result`：「the gift package is empty」＋「Try Again」→ (True, False, ..., Try Again)；「Congratulations」＋「+25 coins」＋「Collect」→ won；Awarded → (True, True, "+25 coins", None)；一般畫面 → None。
6. `book_cover_candidates`：三欄各一個書名 → 回傳順序是中、右、左。
7. `reader_claim`、`reader_coins`、`reader_plus`：右上角「Claim」→ 找到；左下「Claim」→ None；右上「640」「+12」→ 640、12。
8. `shorts_play_candidates`：有「Continue」和熱門推薦 → 第一個是 Continue。
9. `panel_all_claimed`：面板 10 行、沒有 Claim、沒有「to claim」→ True；有「Earn 59 more coins to claim 60 coins」→ False；只有 3 行 → False；「…to claim all」不影響 True。

## 完成條件
- 雲端測試全部通過。
- 提交訊息：`feat(cashzine): screen rules part 2 (S29)`
