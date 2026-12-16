# PC 版補齊手機版（S18～S37）總回報 — 2026-12-16

S18、S19 由家裡的本地模型完成（12-07～12-08）。S20～S37 在 2026-12-16 依使用者指示改由 Claude Code 直接撰寫（規格不變，仍照 `docs/kilo-local-pc-parity/` 的 S20～S37）。版號 0.3.0。

## 各階段

| 階段 | 提交 | 雲端測試 | 備註 |
|---|---|---|---|
| S18 真人觸控偵測 | fe0cd50 | 通過（run #22） | 本地模型 |
| S19 導流判斷＋使用者 App | ba075e3 | 通過（347 個） | 本地模型 |
| S20 觸控暫停、讓位、自動繼續 | b9f0d4f | 修正 1 次 | CI 主控台是 cp1252，Control 的中文 print 讓測試失敗；測試改成 patch print（S23 提交一起修） |
| S21 頁籤導流、備用座標、前景檢查 | 82068ec | 通過 | |
| S22 多層頁籤、子頁面、捲動 | 4e5bf08 | 修正 1 次 | S23 的禁碰截圖多拍一張，讓 S22 捲動測試錯位；改成只有設定禁碰畫面的 App 才拍（S27 提交一起修） |
| S23 直接領取、已領取單、禁碰、晚到確認 | ebb307d | 通過 | |
| S24 AHEALTH 補齊 | a617de4 | 通過 | |
| S25 灰色按鈕、沒獎勵不重點 | b4008ec | 通過 | |
| S26 HAHAGO 補齊 | b0fd5ed | 通過 | |
| S27 自訂 App | e36a86a | 通過 | |
| S28 CASHZINE 規則一 | 4a6b726 | 通過 | |
| S29 CASHZINE 規則二 | 64f0544 | 通過 | |
| S30 CASHZINE 骨架、廣告領獎 | 22e248c | 通過 | |
| S31 簽到、每小時 +60、轉盤 | 2f52553 | 通過 | |
| S32 首頁金幣 | ab49ff6 | 通過 | |
| S33 看小說（節點樹）、階梯面板 | b4eed0e | 通過 | |
| S34 短劇、+600×2 | 9112e42 | 通過 | |
| S35 OCR 修正表、100 MB、連續執行規則 | e583611 | 通過 | |
| S36 調暗、共存檢查、排程補強 | a440cb5 | 通過 | |
| S37 版號 0.3.0、README、本報告 | 見 git log | 見下方 | |

## 和規格不同的地方

- **S25**：`_pick_reward` 加了選用參數 `tab`，但 `_collect_tabs` 不傳，改把目前頁籤存在 `self._collect_tab`。原因：既有測試（test_no_fill）用兩個參數的替身取代 `_pick_reward`，傳 `tab` 會壞。
- **S25**：「changed 但沒有多拿獎勵」記入不重點清單後，不直接 `continue`，仍跑原本的「晚到廣告」複查（避免漏掉晚開始的廣告）；`no_change` 才改成「找下一個按鈕」而不是結束頁籤。
- **S27**：`apps add` 沒有做選用的「手機是否已安裝」檢查（不連手機也能加）。
- **S30**：CASHZINE 放在 App 清單第一個，所以 CMD 選單編號全部往後移一號（1=CASHZINE、6=LINE、7=抽抽樂、8=全部）。`tests/test_cli.py`、`tests/test_profiles.py` 的選單編號與 App 數量斷言跟著改（新增 App 一定會改到）。
- **S30**：`base.handle_ad` 每一張廣告截圖都用 `min(原期限, 片段開始 + _ad_timeout_for())` 當上限（原本只對 InMobi）。預設 `_ad_timeout_for` 回傳 `ad_timeout`，其他 App 的期限不變。
- **S30**：獎勵金額記在 `cz_reward` 事件（`reward_collected` 由 `_reward_done` 記，沒有 amount 欄位）。
- **S35**：「手機鎖著不開下一個 App」只在第 2 個以後的 App 檢查，第一個 App 仍沿用「等使用者解鎖」。
- **S36**：排程命令把 `--scheduled` 放在最後（`... --no-notify --telegram --scheduled`），既有 `test_schedule` 的字串斷言不用改。
- **合併**：一併合併了 `feat/pc-sync-phone` 上使用者 12-06 的兩個提交（GUI 裝置下拉選單、EXE 預設開 GUI、`--windowed` 打包），以及 `main` 的資安檢查與 Pillow 13.0。

## 範圍以外改到的檔案

- `tests/test_cli.py`、`tests/test_profiles.py`：S30 新增 CASHZINE 造成的選單編號與數量斷言。
- `.github/workflows/release.yml`（新增）：在 GitHub Actions 編譯免安裝 EXE（PyInstaller＋Google 官方 platform-tools）與發版，發版前要資安檢查通過。

## 實機測試清單（要使用者親自確認）

1. `touch-test`：手指點螢幕會印出「偵測到觸控」。
2. 收取中碰螢幕會暫停、放開 5 秒自動繼續；切到其他 App 會讓位，回來或停在桌面 3 分鐘會繼續。
3. AHEALTH 步行／睡眠卡片進得去、橫向列捲得到（at_y 高度 0.75／0.36／0.77）。
4. HAHAGO「個人」座標 (1078,2480)、「任務」入口 OCR 讀得到、每月任務頁捲動、灰色按鈕被略過。
5. CASHZINE 每一步（特別是看小說的節點讀取、Google Play 小卡 ✕、金幣顏色門檻）。看小說若 uiautomator 在閱讀頁也讀不到，會記 `cz_reading_unavailable` 並放棄這一步，閱讀仍交給手機守衛。
6. `--dim` 結束後亮度有還原。
7. 手機守衛收取中，PC 版會拒絕開始。

下次實機測試要看的事件：`touch_monitor_started`、`touch_monitor_unavailable`、`user_touch_pause`、`auto_resumed`、`user_switched_app`、`user_app_check`、`tab_left_app`、`tab_redirect_closed`、`tab_fallback_on_ad`、`tab_fallback_disabled`、`wrong_package`、`tap_failed`、`scroll_more`、`sub_page_lost`、`done_sheet`、`blocker_screen`、`reward_claimed_direct`、`reward_refused`、`grey_button_skipped`、`dead_target_skipped`、`cz_step`、`cz_mini_card_close`、`cz_reading_unavailable`、`cz_done_today`、`sequence_stopped`、`guard_busy`、`screen_dimmed`。

## 其他提醒

- 既有的 Windows 排程要重新 `schedule add` 一次，才會帶 `--scheduled`。
- 使用者 12-06 的提交把 EXE 改成 `--windowed`（沒有主控台）。免安裝版的 `run.bat` 會叫同一個 EXE，CMD 視窗可能看不到即時輸出；`runtime\run_*\console.log` 仍會記錄。要保留 CMD 即時輸出就要改回 `--console`。
