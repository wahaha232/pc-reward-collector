# 第 30 階段：CASHZINE App 骨架 — 步驟執行、回首頁、看廣告領獎（含加碼廣告 90 秒、Google Play 小卡 ✕）

先讀共同規則：`git show origin/main:docs/kilo-local-pc-parity/00_共同規則.md`

## 背景
有了 S28／S29 的判斷函式，這一階段建立 `CashzineApp` 和所有步驟共用的動作。各步驟本身在 S31～S34 實作，這一階段先放「尚未實作」的空殼。
12-04 手機紀錄分析的改善要在這裡做：
- 階梯後的「Watch videos + N coins」加碼廣告每次卡滿 3 分鐘（約 12 分鐘浪費）→ **加碼廣告上限 90 秒**；
- 廣告上疊了 Google Play 小卡，✕ 沒被點 → **每一輪廣告畫面先檢查小卡，有就點它的 ✕**。

## 範圍
- 新增 `reward_collector/apps/cashzine.py`
- 新增 `reward_collector/cashzine_state.py`
- 修改 `reward_collector/apps/__init__.py`（註冊，放在 APP_CLASSES 第一個；別名 `cashzine`、`cz`）
- 修改 `reward_collector/apps/base.py`（只加一個廣告迴圈掛勾，見第 4 點）
- 新增 `tests/test_cashzine_app.py`

## 規格

### 1. `cashzine_state.py`（每天的進度，存檔）
```
class CzState:
    def __init__(self, path: Path | None = None)      # 預設 paths.app_root() / "cashzine_state.json"
    def reading_today(self) -> int
    def add_reading(self, amount: int) -> None
    def shorts_today(self) -> int
    def add_shorts(self, amount: int) -> None
    def done_today(self, kind: str) -> bool             # kind: "reading" / "shorts"
    def mark_done(self, kind: str) -> None
    watch_due_at: float                                 # time.time()，0 表示不知道
```
- 鍵名含日期：`reading_2026-12-04`、`shorts_2026-12-04`、`done_reading_2026-12-04`；`watch_due_at` 單獨一個鍵。
- 每次修改立即寫檔（JSON、UTF-8）；讀檔失敗當空的。超過 7 天前的日期鍵在寫檔時刪掉。
- 建構子可以傳 `today` 函式（預設 `date.today`）方便測試。

### 2. `CashzineApp(BaseApp)` 設定
```
key = "cashzine"; name = "CASHZINE"; package = cashzine_rules.PACKAGE
collection_tabs = (); reward_terms = ("Check-in",); avoid_terms = cashzine_rules.AVOID_TERMS
chrome_terms = cashzine_rules.CHROME_TERMS; dialog_terms = BaseApp.dialog_terms + ("Awarded",)
ad_min_watch = 5.0; ad_timeout = 150.0; max_rewards = 200; max_repeat_per_target = 1; launch_wait = 10.0
AD_TOTAL_CAP = 180.0          # 一般廣告：一則最多 3 分鐘
EXTRA_AD_CAP = 90.0           # 加碼廣告（Awarded 對話框裡的再看一支）：90 秒
NO_VIDEO_LIMIT = 2            # 「Video is not available」出現 2 次後今天不再看廣告
HOME_FRESH_LIMIT = 2; HOME_STUCK_ADS = 2
```

### 3. 主流程：覆寫 `_collect_tabs(self, result, dry_run, max_rewards)`
- `launch()` 失敗 → errors 加訊息後回傳；`ensure_ready()`、`dismiss_popups()`。
- dry_run：截一張圖，印出判斷（在哪個頁面），不點任何東西，回傳。
- 依 `cashzine_rules.STEPS` 順序呼叫 `self._step_<名稱>()`（`watch60_again` 呼叫 `_step_watch60`）：
  - 每步之前：`control.checkpoint()`；`ad_trapped` → 停止；有收取數量上限且已達到 → 記 `cz_limit` 停止。
  - 記事件 `cz_step`（step、rewards）。
  - 一步丟出例外（`RunStopped` 和 `KeyboardInterrupt` 要往外丟）→ `result.errors` 加訊息、記 `cz_step_error`、繼續下一步。
  - 每步之後 `self._cz_home(f"cz_after_{name}")`。
- `_step_checkin`、`_step_watch60`、`_step_lucky`、`_step_coins`、`_step_reading`、`_step_shorts`、`_step_extra` 這一階段都只記 `cz_step_not_ready`（step）並 return（S31～S34 會換掉）。
- 獎勵計數一律用 `self._reward_done(result, kind)`；把 `result` 存在 `self._result` 讓各步驟使用。

### 4. 廣告處理（base.py 加掛勾）
- base.py 的 `handle_ad()` 迴圈中，每次截圖之後、找關閉鈕之前，呼叫 `if self._ad_frame_hook(snapshot): continue`（找到迴圈中拿到新 snapshot 的位置）。BaseApp 預設 `def _ad_frame_hook(self, snapshot) -> bool: return False`。
- CashzineApp 覆寫 `_ad_frame_hook`：`card = play_mini_card(snapshot)`；有就在 `mini_card_close_regions()` 的每個區域用 `vision.find_template()` 找關閉範本（先 `git grep -n "def find_template" -A 15 -- reward_collector/vision.py` 看參數；範本用 `close_circle.png`、`thin_close.png`、`outline_close.png`、`ring_close.png`、`edge_close.png`），找到就點、記 `cz_mini_card_close`（region、point），等 1.5 秒、回傳 True；同一則廣告最多點 3 次（計數在每次 `_cz_ad_reward` 開始時歸零）；找不到記 `cz_mini_card_no_close` 一次並回傳 False。
- CashzineApp 覆寫 `_ad_timeout_for(activity)`：回傳 `self._ad_cap`（預設 `AD_TOTAL_CAP`；加碼廣告期間設為 `EXTRA_AD_CAP`，結束後一定要在 finally 裡設回）。先確認 base 的 `handle_ad` 真的用 `_ad_timeout_for` 當上限：`git grep -n "_ad_timeout_for" -- reward_collector/apps/base.py`；如果只對 InMobi 生效，改成「所有廣告的上限取 `min(原本上限, self._ad_timeout_for(activity))`」，但不能改變其他 App 的結果（其他 App 的 `_ad_timeout_for` 預設回傳原本的值）。

### 5. 共用動作（方法名稱照用）
- `_cz_screen(label) -> Snapshot | None`：capture；前景是 systemui → 等 1.5 秒重拍；前景不是 CASHZINE：`_is_users_app()` → `_yield_to_user()`，否則記 `cz_wrong_package` 並 `recover_to_app()`；重拍仍不是 → None。
- `_cz_tap(target, event) -> bool`：記 event（text、center），`self.adb.tap(...)`，回傳結果；False 時記 `tap_failed`。
- `_cz_real_ad(snapshot) -> bool`：前景 package 不是 CASHZINE（且不是 systemui），或 package 是 CASHZINE 但 activity 不是 `is_own_page`。
- `_cz_pause(a, b)`：`time.sleep(random.uniform(a, b))`（點擊不要像機器一樣等間隔）。
- `_cz_close_no_video(snapshot, label) -> bool`：`video_unavailable` 有就 `self._no_video += 1`、記 `cz_no_video`（count），`[back]` 就按返回，否則點 Confirm；回傳 True。`_videos_out()` = `_no_video >= NO_VIDEO_LIMIT`。
- `_cz_close_awarded(label) -> bool`：最多 4 次：不是 Awarded → True；第一次先等 1.5 秒（對話框的 1 秒倒數）；有 OK 點 OK，否則按返回；每次後等 1.5 秒。
- `_cz_after_award(label)`：Awarded 對話框上有 `extra_ad_offer` 且 `not _videos_out()` → 記 `cz_extra_offer`、點它、**用加碼上限**呼叫 `_cz_ad_reward(f"{label}_extra", dialog, depth=1)`；最後一定 `_cz_close_awarded()`。沒有 offer 就直接 `_cz_close_awarded()`。
- `_cz_home(label) -> bool`：最多 5 次：Awarded → 關掉；沒有底部列且 `_cz_real_ad` → 記 `cz_home_ad`、`handle_ad(assume_ad=True)`，結果是 `ad_stuck`/`ad_timeout` 就累計，累計達 `HOME_STUCK_ADS` 直接跳到冷重開；有底部列 → 點 Home、等 1.5 秒、回傳 True；否則按返回。5 次都不行且冷重開次數 < `HOME_FRESH_LIMIT` → 記 `cz_home_fresh_restart`、`adb.restart_app()`、等 `launch_wait`，再試 3 次找 Home；仍失敗回傳 False。
- `_cz_open_invite(label)`、`_cz_open_offer(label)`：回首頁 → 點底部 Invite → 等 2 秒 → 確認 `on_invite_page`（失敗記 `cz_invite_not_open`）；Offer 再點上方 Offer → 等 2 秒 → `_scroll_to_top()`（S22 有）→ 確認（失敗記 `cz_offer_not_open`）。
- `_cz_scroll_find(label, pages, finder)`：每頁截圖用 finder 找，找到回傳 (snapshot, 結果)；沒找到就在 x = w×亂數(0.55～0.75) 從 `h*0.70` 滑到 `h*0.40`（450 ms），等 1.2～1.8 秒；全部沒找到記 `cz_not_found`，回傳 None。
- `_cz_ad_reward(label, before, depth=0, extra=False) -> bool`：
  1. 每則廣告的小卡點擊次數歸零；`extra` 為 True 時 `self._ad_cap = EXTRA_AD_CAP`（finally 設回）。
  2. 等 `settle_wait`；截圖 `first`；`_cz_close_no_video(first)` → 記 `cz_ad_outcome`（no_video），回傳 False。
  3. `before` 已是 Awarded（對話框上的加碼 offer）：等對話框讓出畫面（最多 20 秒，每秒看一次：`_cz_real_ad` 或不再是 Awarded → 繼續；6 秒時若還是 Awarded 就再點一次 offer、記 `cz_double_retap`；20 秒都沒有 → 記 `cz_double_no_ad`，outcome `ad_not_loaded`）。
  4. `before` 不是 Awarded 但 `first` 已是 Awarded → outcome `awarded_at_once`（不用看廣告）。
  5. 其他 → `outcome = self.handle_ad(assume_ad=True)`。
  6. 記 `cz_ad_outcome`（label、outcome）；截圖 `after`；成功條件：`after` 是 Awarded，或 outcome 是 `awarded_at_once`/`confirmed`/`ad_closed`/`ad_ended` → `_reward_done(result, label)`，記 `reward_collected`（kind、amount=`awarded_amount(after)`）；否則記 `cz_reward_unconfirmed`、`result.unconfirmed += 1`（outcome 屬於廣告類時）。
  7. `after` 是 Awarded：`depth == 0` → `_cz_after_award(label)`，否則 `_cz_close_awarded(label)`。

## 測試案例（tests/test_cashzine_app.py）
用假 adb（記錄 tap/keyevent）和替換 `capture`／`_cz_screen` 的假截圖序列（用 S28 測試同樣的 SimpleNamespace snapshot）。
1. `CzState`：用暫存檔，add_reading 兩次累加；換日（傳入不同 today）後 reading_today 歸零；mark_done 後 done_today True；8 天前的鍵寫檔後被刪除。
2. `resolve_apps("cz")` 回傳 CashzineApp；它在 `all_apps()` 的第一個。
3. 主流程：所有步驟都是空殼時，事件依序出現 8 個 `cz_step`，且每步後呼叫 `_cz_home`（可用替身計數）。
4. 某一步丟 ValueError → 記 `cz_step_error`，後面的步驟仍執行。
5. `_cz_close_no_video`：第二次之後 `_videos_out()` True。
6. `_ad_frame_hook`：snapshot 有 Google Play 小卡、替換 `find_template` 回傳一個點 → 點了那個點、回傳 True；第 4 次（同一則廣告）不再點。
7. `_ad_timeout_for`：一般 180；`extra=True` 的 `_cz_ad_reward` 執行期間是 90（替身 `handle_ad` 裡讀取並記下），結束後回到 180。
8. `_cz_ad_reward`：替身 `handle_ad` 回傳 `ad_closed`、之後畫面 Awarded「+60 coins」→ rewards +1、amount 60。

## 完成條件
- 雲端測試全部通過。
- 提交訊息：`feat(cashzine): app skeleton, home recovery, ad rewards with mini-card close (S30)`
