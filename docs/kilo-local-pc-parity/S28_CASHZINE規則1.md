# 第 28 階段：CASHZINE 畫面規則（一）— 導覽、每小時 +60、簽到、Awarded、加碼廣告、+600 卡、Google Play 小卡

先讀共同規則：`git show origin/main:docs/kilo-local-pc-parity/00_共同規則.md`

## 背景
CASHZINE（`com.sky.sea.cashzine`，英文介面）PC 版完全沒有。手機版流程：簽到 → 每小時 +60 → 轉盤 → 首頁金幣 → 看小說 → 短劇 → +600×2 → 再一次 +60。
這一階段只寫**純判斷函式**（看 OCR 行決定畫面是什麼、按鈕在哪），不點任何東西；流程在 S30～S34。

## 範圍
- 新增 `reward_collector/cashzine_rules.py`
- 新增 `tests/test_cashzine_rules.py`

## 共同約定
- 所有函式第一個參數是 `snapshot`（有 `.ocr.lines`、`.ocr.width`、`.ocr.height`、`.foreground`），寬高用 `w = snapshot.ocr.width`、`h = snapshot.ocr.height`。
- `loose(text)` = `normalize_loose(text)`（去空白、小寫等；先 `git grep -n "def normalize_loose" -A 6 -- reward_collector/ui.py` 確認它會轉小寫、去標點的程度；以下比對字串都寫成 loose 後的樣子，若 normalize_loose 不轉小寫，請在 `loose()` 裡自己加 `.casefold()`）。
- 回傳按鈕用 `screen.Target(text, bounds, 100, source)`。
- `exact(snapshot, word, area=None)`：loose 後完全相等、且（有給 area 時）`area(bounds)` 為 True 的第一行。

## 規格（常數與函式名稱照用）
```
PACKAGE = "com.sky.sea.cashzine"
CHROME_TERMS = ("Home", "Shorts", "Invite", "Follow")       # "Me" 不放（me 在 home 裡）
AVOID_TERMS = ("Download", "Install", "foodpanda", "PhilMoney", "OKX", "Tapjoy", "Adjoe",
               "Invite friends", "Click to Invite", "Invite Now", "Copy", "Go get it now",
               "Win Win Wit", "quiz", "Coin Redemption", "Novelah", "Readward", "FunDrama")
STEPS = ("checkin", "watch60", "lucky", "coins", "reading", "shorts", "extra", "watch60_again")
READING_DAILY_CAP = 1000
SHORTS_DAILY_CAP = 900
WATCH_COOLDOWN = 3600.0
```
1. `is_own_page(package, activity) -> bool`：package == PACKAGE 且 activity 以 `com.novelah.` 開頭（CASHZINE 自己的畫面；廣告 SDK 的 Activity 不是）。
2. `is_avoided(text) -> bool`：loose 後含任一 AVOID_TERMS（也 loose）。
3. `bottom_tab(snapshot, name) -> Target | None`：`exact(name)` 且 `bounds.y1 >= h*0.88`。
4. `has_bottom_bar(snapshot) -> bool`：CHROME_TERMS 中至少 2 個 `bottom_tab` 找得到。
5. `top_tab(snapshot, name)`：exact 且 `bounds.y2 <= h*0.10`。
6. `on_invite_page(snapshot)`：`top_tab("Invitation")` 和 `top_tab("Offer")` 都在。
7. `on_offer_page(snapshot)`：在 invite 頁，且全文 loose 含 `todaysbenefits`、`checkedinfor` 或 `earnedbyreading` 之一。
8. `watch_state(snapshot) -> tuple[str, Target | None, float]`：只看 `y2 <= h*0.10` 且中心 x >= `w*0.7` 的行；文字（strip）符合 `^\+\s*(\d{1,3})$` → `("ready", 按鈕, 0)`；符合 `^(\d{1,2})\s*[:：]\s*(\d{2})(?:\s*[:：]\s*(\d{2}))?$` → `("cooldown", None, 秒數)`（三段是時:分:秒，兩段是分:秒）；都沒有 → `("unknown", None, 0)`。
9. `watch_videos_button(snapshot)`：loose 以 `watchvideos` 開頭、含數字、中心 y 在 `h*0.2～h*0.85`。
10. `video_unavailable(snapshot) -> Target | None`：全文含 `videoisnotavailable` 或 `numberofvideosislimited` 才判斷；有 `Confirm` 或 `OK` 回傳它；沒有就回傳 `Target("[back]", Bounds(0,0,0,0), 0, "no_video_back")`（表示要按返回）。
11. `check_in(snapshot) -> tuple[str, Target | None]`：全文含 `receiveanother` 且含 `tomorrow` → `("done", None)`；有一行 loose 等於 `checkin` 或 `adcheckin` 且 `y1 > h*0.08` → `("ready", 按鈕)`；否則 `("not_found", None)`。
12. `awarded(snapshot) -> bool`：有一行 loose 等於 `awarded` 或以它開頭。
13. `awarded_amount(snapshot) -> int | None`：awarded 才找；全文（原文，不 loose）`\+\s*(\d{1,5})\s*coins?`（不分大小寫）。
14. `double_button(snapshot)`：loose 含 `windoublerewards` 或 `doublerewards`。
15. `ok_button(snapshot)`：exact `OK` 且中心 y 在 `h*0.25～h*0.85`。
16. `extra_ad_offer(snapshot)`：awarded 才找；loose 符合（以 `win` 開頭且以 `coins` 結尾）或以 `watchvideos` 開頭或含 `doublerewards`，中心 y 在 `h*0.2～h*0.85`。
17. `extra_cards(snapshot) -> list[dict]`：「+600」卡（`N/600` 進度）：
    - 找原文 strip 後符合 `^(\d{1,4})\s*/\s*(\d{2,4})$` 且分母 600、`y1 >= h*0.10` 且 `y2 <= h*0.88` 的行；
    - 往上 420 px 內（其他行的 `y2 <= 本行 y1 + 10` 且 `本行 y1 - 其 y2 < 420`）的文字含 `reading` → kind `reading`，含 `shorts` → `shorts`，都沒有就略過；
    - 同列（中心 y 差 < 90）、在進度右邊、loose 不是 `readnow`/`watchnow`/`gogetitnow`、含英文字母的行中最右邊的一個當按鈕（可能沒有）；
    - 回傳 `{"kind", "saved", "total", "button", "row"}`（row 是同列文字清單）。
18. **Google Play 小卡（12-04 紀錄分析新增）**：廣告 Activity 上疊了一張 Google Play 安裝小卡（例如 Viking Rise），它的 ✕ 沒被點，加碼廣告每次卡滿 3 分鐘。
    - `play_mini_card(snapshot) -> Bounds | None`：同時有一行 loose 含 `googleplay`、另一行 loose 含 `安裝`／`install`，而且前景**不是** CASHZINE 自己的畫面（`not is_own_page`）且前景 package 是 CASHZINE（廣告在 App 內播放）→ 回傳這些行的聯集框；否則 None。
    - `mini_card_close_regions(card: Bounds, w, h) -> list[tuple[int,int,int,int]]`：回傳要找 ✕ 的區域（x1,y1,x2,y2），依序：小卡右上角 `(card.x2-220, card.y1-180, min(w, card.x2+60), card.y1+60)`、畫面左上角 `(0, 0, int(w*0.15), int(h*0.12))`；座標裁到畫面內。實機截圖參考：1220 寬畫面上兩個 ✕ 在 (1138,696) 與 (72,192)。

## 測試案例（tests/test_cashzine_rules.py）
用簡單的假物件造 snapshot：`SimpleNamespace(ocr=SimpleNamespace(lines=[...], width=1220, height=2712), foreground=Foreground(pkg, activity))`，行用 `OcrLine(text, Bounds(...))`（看 `reward_collector/ocr.py` 的建構子）。
至少涵蓋：
1. `has_bottom_bar`：底部有 Home、Shorts、Invite → True；只有 Home → False；Home 在畫面中間 → 不算。
2. `on_invite_page`／`on_offer_page`：上方有 Invitation、Offer，且有「Today's benefits」→ offer True。
3. `watch_state`：右上「+60」→ ready；「59:52」→ cooldown 3592 秒；「1:02:03」→ 3723 秒；左上的「+60」→ unknown。
4. `video_unavailable`：有「Video is not available currently」＋「Confirm」→ 回傳 Confirm；沒有 Confirm → `[back]`；一般畫面 → None。
5. `check_in`：done、ready、not_found 三種。
6. `awarded_amount`：「Awarded」＋「+36 coins」→ 36；沒有 Awarded → None。
7. `extra_ad_offer`：Awarded 畫面中「Watch videos + 26 coins」→ 回傳；非 Awarded 畫面 → None。
8. `extra_cards`：上方有「Complete reading tasks to earn extra rewards」、下方「210/600」與右邊「Claim」→ kind reading、saved 210、button Claim；只有「Read now」→ button None。
9. `play_mini_card`：前景 `com.sky.sea.cashzine` / `com.google.android.gms.ads.AdActivity`，有「Google Play」和「安裝」→ 回傳框；前景是 `com.novelah.xxx.HomeActivity` → None。
10. `mini_card_close_regions`：回傳兩個區域，且都在畫面內。
11. `is_avoided("Download now")` → True；`"Check-in"` → False。

## 完成條件
- 雲端測試全部通過。
- 提交訊息：`feat(cashzine): screen rules part 1 (S28)`
