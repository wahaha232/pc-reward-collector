# 第 35 階段：OCR 修正表、紀錄 100 MB 上限、多 App 連續執行的停止規則、LINE／抽抽樂補齊

先讀共同規則：`git show origin/main:docs/kilo-local-pc-parity/00_共同規則.md`

## 背景（手機版規則）
1. **OCR 修正表**：OCR 會把「禮物卡」讀成「搜物卡」「澧物卡」，造成 avoid 詞失效（2026-11-16）。手機版用 `ocr_corrections.tsv`（錯字<TAB>正字，用片語不用單字），只套用在 OCR 文字（節點文字是準的）。長的片語先換。
2. **紀錄保留**：手機版保留 7 天且總量不超過 100 MB（先刪最舊的）。PC 版只有 7 天。
3. **連續執行（全部）**：前一個 App 因為「使用者停止、暫停太久、單一 App 超過 60 分鐘、錯誤、抽抽樂票券不足」結束時，**不能再打開下一個 App**（手機 2026-11-21 修過：按了結束卻又開了下一個 App）。手機鎖著也不開下一個。
4. **單一 App 60 分鐘上限**：有設定收取數量時，單一 App 最多跑 60 分鐘（暫停時間不算）；「不限數量」不受限。
5. **LINE**：停在其他底部頁籤（例如「精選」的問卷頁）時，首頁／步數／時間都找不到 → 先點底部「集點」再切。
6. **抽抽樂**：一般抽券不足 5 張 → 結束原因 `lottery_tickets_low`，回到桌面，且不再開下一個 App。

## 範圍
- 新增 `reward_collector/ocr_corrections.py`、`reward_collector/assets/ocr_corrections.tsv`
- 修改 `reward_collector/screen.py`（套用修正）
- 修改 `reward_collector/runlog.py`（`prune_old_runs` 加容量上限）
- 修改 `reward_collector/cli.py`（連續執行停止規則）
- 修改 `reward_collector/apps/base.py`（60 分鐘上限、`CollectResult.stop_all`）
- 修改 `reward_collector/apps/linewalk.py`（集點、票券不足）
- 新增 `tests/test_parity_misc.py`

## 規格

### 1. OCR 修正
- `assets/ocr_corrections.tsv`（UTF-8）內容：
  ```
  # OCR 誤讀修正：錯字<TAB>正字，一行一組，用片語不要用單字
  搜物卡	禮物卡
  澧物卡	禮物卡
  ```
- `ocr_corrections.py`：`parse(text) -> list[tuple[str, str]]`（略過空行、`#` 開頭、缺欄、錯字等於正字；依錯字長度由長到短排序）、`apply(text, pairs) -> str`、`load() -> list[tuple[str,str]]`（用 `paths.resource_root()` 找 assets，讀一次後快取；檔案不在回傳空）。
- `screen.capture()`：OCR 完成後，每一行（含 words）的 text 套用 `apply()`；**寫出的 `.ocr.json` 保留原文**（加一個欄位 `corrected` 放修正後文字，方便除錯），Snapshot 用修正後的。
- 確認 assets 會被打包：`git grep -n "assets" -- build_portable.ps1 reward_collector/paths.py`；打包腳本若是逐一列檔案，回報給使用者，不要改打包腳本。

### 2. 紀錄 100 MB
- `prune_old_runs(runtime, days=7, now=None, max_bytes=100*1024*1024)`：先照原本刪超過天數的；剩下的若總大小 > max_bytes，從最舊的資料夾開始刪，直到 <= max_bytes（**不刪最新的一個**，可能是正在跑的這一輪）。回傳值維持原本的格式（刪除數量、釋放大小，兩部分都要算進去）。

### 3. 單一 App 60 分鐘
- base：`MAX_RUN_SECONDS = 3600`；`collect()` 記住開始時間；`capture()` 時若 `self._reward_target`（使用者設定的數量）有值且「經過時間 − 暫停秒數」超過上限 → 記 `run_timeout`，`result.stop_all = True`，丟出 `RewardTargetReached` 以外的專用例外 `RunTimeout`（新類別），在 `collect()` 接住並設定 `result.skipped_reason = "run_timeout"`。
- `CollectResult` 新增 `stop_all: bool = False`（`as_dict()` 輸出）。

### 4. 連續執行停止規則（cli `_cmd_run` 的 App 迴圈）
- 新增純函式（cli.py 或新檔皆可）`should_start_next(stop_requested: bool, previous: dict | None, keyguard_locked: bool) -> bool`：停止、鎖著 → False；`previous` 有 `stop_all` True 或 `skipped_reason` 在 `{"run_timeout", "paused_too_long", "lottery_tickets_low"}` → False；其他 True。
- 每個 App 開始前呼叫；False → 記 `sequence_stopped`（reason、next_app），不再開後面的 App。`keyguard_locked` 用 `adb.is_keyguard_locked()`（例外當 False）。

### 5. LINE：集點
- `linewalk.py` 的 `open_tab()`：原本流程找不到頁籤（回傳 False 之前），若畫面底部有「集點」（OCR 行文字等於「集點」且在畫面底部 15%）→ 記 `line_points_tab`、點它、等 2 秒、再試一次原本流程（只試一次）。

### 6. 抽抽樂票券不足
- 找到抽抽樂判斷「一般抽券不足」的地方（`git grep -n "fewer than 5\|badge 0\|normal" -- reward_collector/apps/linewalk.py`）：那個結束點設定 `result.skipped_reason = "lottery_tickets_low"`、`result.stop_all = True`，記 `lottery_tickets_low`，然後 `adb.keyevent("HOME")`。若現有程式已有類似結束原因，就沿用它的位置，只補 `stop_all` 和這個 skipped_reason。

## 測試案例（tests/test_parity_misc.py）
1. `parse`：註解、空行、缺欄被略過；長的片語排在前面；`apply("立即領取搜物卡", pairs)` → 「立即領取禮物卡」。
2. `prune_old_runs`：暫存資料夾裡建 5 個 run 資料夾（各寫 1 MB 檔、修改時間由舊到新），`max_bytes=2.5MB` → 剩最新的 2 個；最新的一個即使單獨超過上限也保留。
3. `should_start_next`：stop → False；previous `stop_all` → False；`lottery_tickets_low` → False；鎖著 → False；一般結束 → True；previous None → True。
4. 60 分鐘：讓時間函式可控（patch `time.monotonic`），設定數量後超過 3600 秒 → `skipped_reason == "run_timeout"`、`stop_all` True；不限數量 → 不停。
5. LINE 集點：找不到「步數」、底部有「集點」→ 點了集點，再試一次。

## 完成條件
- 雲端測試全部通過。
- 提交訊息：`feat: OCR corrections, 100 MB log cap, sequence stop rules, LINE points tab (S35)`
