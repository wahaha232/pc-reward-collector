# 手機守衛 → PC 版 同步移植報告（2026-12-17）

- 排程工作：pc-collector-phone-sync（使用者 12-17 11:16 安排「12:00 開始修正全部問題」），自動執行，**沒有操作手機**（不收取、不點擊、不安裝）。
- 手機守衛：`wahaha232/reward-ad-guard` origin/main（1.2.90，最新 5b085cc 只有文件），只讀，未修改。
- PC 版：`wahaha232/pc-reward-collector`，分支 `feat/phone-sync-0.4`（從 main 51032ad 開），完成後快轉合併到 main。
- 版號：0.3.1 → **0.4.0**（**未發行 Release**，發版需使用者另外同意）。
- 測試：本機單元測試 513 → **588 個，全部通過**；每批的 CI「test」都通過。資安檢查第 4～6 批因 gitleaks 誤報未通過（我當時用 `gh run watch … | tail` 看結果，管道吃掉了失敗狀態，沒有即時發現），已在合併後修正，main 最後的 CI（test＋資安）全部通過，見「收尾」。

## 結果總表

| 批次 | PC commit | 內容 | 本機測試 | CI run |
|---|---|---|---|---|
| 1 | 2e90b4e | AHEALTH 問卷視窗誤判 | 520 通過 | 49973108688 ✅（test＋資安） |
| 2 | e6c9b4d | App 設定差異（AHEALTH／HAHAGO／WALK EARN／LINE／BITWALK） | 541 通過 | 49976991249 ✅（test＋資安） |
| 3 | 685e458 | 共用引擎修正 | 560 通過 | 49978103846 ✅（test＋資安） |
| 4 | 52e8398 | CASHZINE | 580 通過 | 49979425827 test ✅／資安 ❌（gitleaks 誤報） |
| 5 | d9e0964 | LINE 抽抽樂 1.21.0 | 588 通過 | 49980273008 test ✅／資安 ❌（同一筆誤報） |
| 6 | 44302ee | 版號 0.4.0、README「0.4.0 更新」 | 588 通過 | 49981151682 test ✅／資安 ❌（同一筆誤報） |

## 第 1 批：AHEALTH 誤判（run_20261217_105911）

原因（看 001_ready_0.png／.ocr.json 確認）：
- 首頁跳出「聽聽好話，已經成為你的習慣了嗎？」問卷視窗，蓋住頁籤列（OCR 只讀到「首頁」），`_has_app_chrome` 失敗。
- `_ad_evidence` 的「AD 字＋倒數」條件被誤觸：**AD** 來自底部小橫幅「AD 中化裕民健康生活+」，**倒數**其實是狀態列電量「98」（右上角 1～2 位數字）。於是判成 `ad_marker_with_geometry`，白等 3 分鐘後放棄。

修正：
- `base.py`：前景是 App 自己的 package 時，畫面最底部（y ≥ 90%）、高度 ≤ 3% 的小行不算廣告證據（AD／廣告字）。其他 package 或畫面上方的 AD 照舊算。
- `base.py` 新增 `x_dialog_terms`：符合字樣的 App 視窗，在視窗文字上方用圖像比對找圓形 ✕（OCR 讀不到 ✕），`dismiss_popups` 會點它。
- AHEALTH：`x_dialog_terms = 本次問卷沒有點數／參與問卷調查／問卷沒有點數`；避開詞加「問卷」→ 絕不按「參與問卷調查」。
- 測試 `tests/test_ahealth_survey.py`（7 個）：用該 run 的真實截圖（`tests/fixtures/app_ahealth_survey_popup.*`）驗證「不是廣告」「✕ 在 (183,1062) 附近」「dismiss_popups 只點 ✕」「參與問卷調查不是獎勵」，另有底部橫幅／其他 package／上方 AD 的對照。

## 第 2 批：App 設定差異

| App | 手機 | PC 做法 |
|---|---|---|
| AHEALTH | balancePattern＋balanceTopRatio 0.16／LeftRatio 0.55（fb1975b） | 照搬；`_balance` 加上區域限制、OCR「85 , 306」分隔符空格容錯、去逗號；有區域限制時跳過狀態列（電量「98」不是餘額） |
| AHEALTH | 步行 TabScroll pages=30＋「滑了畫面沒變就停」（af82952） | pages=30；`_collect_tabs` 加上滑動後 OCR 文字不變就停止捲動（所有 App 通用，同手機） |
| HAHAGO | 補領頁 tabPoints/tabPaths/tabScrolls、點數紀錄 altChrome、unavailablePairs（8ce1378） | 照搬 |
| HAHAGO | joinTerms 365「參加」（3c9f42b，1.2.68） | 新增 `join_terms` 機制：進頁籤後找完全符合的「參加／立即參加」（避開已參加等），按下、遇確認框按確定，最多 3 次，不算獎勵；dry-run 不按 |
| HAHAGO | splitPattern 里程碑拆行（8ce1378） | 新增 `split_pattern`＋`split_line()`（照手機 splitBox：按字元比例切框、標籤去空白小寫）；`_pick_reward`／`_still_offered` 使用 |
| HAHAGO | avoid「待領取」 | 照搬 |
| WALK EARN | avoid 即可領取／睡眠／昨晚／錄咋晚／點數 | 照搬 |
| LINE 散步趣 | infoDialog 無法載入廣告／請稍後再試 | 照搬（抽抽樂設定比照手機為空） |
| BITWALK | repeatableRewards（1.2.85） | 新增機制：本輪有廣告沒載入（no_fill／說明視窗／ad_not_loaded）時，所有頁籤跑完後等 60 秒再跑一輪，最多 3 次；期間有新獎勵就重置次數；等待時仍可暫停／停止 |

測試 `tests/test_phone_sync_settings.py`（21 個）；既有兩個 BITWALK 單輪流程測試改成關掉 repeatable（等待機制另有測試）。

## 第 3 批：共用引擎修正

| 手機 commit | 內容 | PC |
|---|---|---|
| fb1975b | 拒絕字（已領取過、已達上限…）擴充；拒絕提示不當獎勵視窗；late confirm 先檢查拒絕 | ✅ `claim_rules.REFUSAL_TERMS`、`_dialog_anchor`、`_await_late_confirm` |
| fb1975b | Moloco 廣告 150 秒 | ✅ `_ad_timeout_for`＋首次看到 moloco 時延長 deadline |
| fb1975b | InMobi「Skip to Google Play」8 秒沒 ✕ 就點一次 | ✅（配合 52ae709 改為最多 2 次） |
| fb1975b | 灰色按鈕：小框樣本不足時外擴 20px | ✅ `_is_grey_candidate` |
| fb1975b | 卡住／未就緒時存截圖 | 不需要：PC 每張截圖都保存 |
| af82952 | com.miui.misound 視為系統浮窗 | ✅ `redirect.SYSTEM_SURFACES` |
| af82952 | 「簽到成功」等新出現 → 算領取並按確認；「是否確認上傳」問題不算獎勵 | ✅ `success_text`、`is_claim_question`，`after_reward` 回傳 confirmed／claim_question |
| af82952 | 懸浮面板改橫式、ScrollPlanner 避開面板 | 手機專屬：PC 沒有懸浮面板 |
| 47cc0a1 | 「無法獲得積分／積分上限」為拒絕；回答問題那一下要等後續結果 | ✅ |
| fc2054e | Google 問卷廣告：按略過/Skip（最多 2 次），否則每 6 張畫面按返回（最多 2 次），絕不作答 | ✅ `ad_rules.is_ad_survey/find_survey_skip`＋廣告迴圈 |
| cb36c5f | Facebook 內 Meta 廣告：✕／>>／角落跳過只在最上方 10% | ✅ `in_remote_control_band` |
| 52ae709 | Play 安裝小視窗疊在 end card 上：先點 Skip 關小視窗（不算 Skip 次數，最多 2 次）；Skip 最多 2 次 | ✅ |
| 52ae709 | recover_to_app 遇到 Play／瀏覽器：返回最多 2 次，不行就 Home＋重開 App | ✅ `_leave_store_over_app`（PC 用 `restart_app` 當「全新啟動」，會強制停止 App） |
| 3e349ae | 廣告禁止開瀏覽器 | **不做**：手機專屬（PC 的導流本來就由 ActionGate／redirect 處理） |

測試 `tests/test_phone_sync_engine.py`（19 個）。

## 第 4 批：CASHZINE

逐條比對手機 `CashzineRules.kt`（origin/main）與 PC `cashzine_rules.py`：

| 手機 commit | 內容 | PC |
|---|---|---|
| d2562c9 | 步驟順序：+60 再收一次移到閱讀前（閱讀／短劇／+600 最後） | ✅ `STEPS` |
| 9bcbe0d、8c9c5cc | 最後回頭檢查一輪（recheck） | ✅ `_recheck()` |
| d5f6422 | recheck：閱讀／短劇各 5 分鐘，主流程沒進去過的給完整時間；總上限 15 分鐘後只跳過可跳過的步驟（extra 一定跑） | ✅ `recheck_cap`／`recheck_time_cap_skips` |
| d5f6422 | Offer 打不開再試一次；閱讀時廣告時間不算進閱讀上限 | ✅ |
| a4ba2c4 | 短劇停用 | 已被 d5f6422 恢復，PC 不停用 |
| fb1975b | +60 視窗擋住邀請頁：先關；+60 步驟直接用已開的視窗；My balance 上升算入帳 | ✅ |
| 3984ced | 「Watch another video」：算入帳；按 Claim rewards（最多 3 層），否則 Insist on exiting；首頁／短劇／階梯面板／廣告迴圈都處理 | ✅（廣告迴圈用新 hook `_ad_frame_outcome`） |
| af82952 | 自家畫面改用內容判斷（AdActivity 殘留時不點 >>，回到自家頁＝廣告結束）；轉盤「Doubling」為 0 不看加倍廣告 | ✅ `is_own_screen`、`_skip_ad_controls`、`doubling_chances` |
| 3ea122e | Invitation 被擋住也認得邀請頁 | ✅ |
| 9a8ca5c | Tapjoy 彈窗：點下方圓形 ✕，最後一次按返回，絕不按綠色按鈕；啟動時與每次讀畫面都檢查 | ✅ |
| 9df7495 | Offer 頁直接領短劇／閱讀階梯；+600 卡總數不一定 600（≥100）；短劇從 extra 卡的 Watch Now 進入；「Today's tasks are complete」標記完成 | ✅ |

逐條比對時其餘函式（AVOID_TERMS、CHROME_TERMS、watchState、checkIn、awarded、extraAdOffer、luckyEntry、goButton、drawResult、reader*、tierClaim、panelAllClaimed、findCoins…）與 PC 一致。手機專屬未移植：`luckySessionLabel`／`nextLuckySessionMillis`（手機通知用）。

測試 `tests/test_cashzine_sync.py`（20 個）；既有 CASHZINE 測試配合新參數與 recheck 調整。

## 第 5 批：LINE 抽抽樂 1.21.0

| 手機 commit | 內容 | PC |
|---|---|---|
| f058df3 | 打開抽獎單最多等 60 秒、不取消「載入中」、入口廣告最多看 2 支 | ✅ |
| aebd056 | 首頁不是入口廣告；點了 15 秒還在首頁就再點（最多 2 次） | ✅ |
| 19a413f | 標題可含多餘字（上方 25%）；抽獎單上印的「抽抽樂」不是入口；未辨識畫面記錄文字 | ✅ `lottery_sheet_unrecognised`／`lottery_open_failed_screen` 事件 |
| 8e2e44a | 標題讀錯時，兩種以上抽獎單專屬標籤即可判定 | ✅ |

測試 `tests/test_line_lottery_1210.py`（8 個）。

## 第 6 批：版號、README、設定差異重跑

- `reward_collector/__init__.py` → 0.4.0；README 新增「0.4.0 更新」與「0.4.0 需要實機確認的項目」。
- 重跑 `sync_cmp.py`（AppProfile.kt 取自 origin/main）：剩下的差異都不是遺漏——
  - AHEALTH 避開詞多「問卷」：PC 專屬修正（第 1 批）。
  - HAHAGO joinTerms 顯示 phone-only：比對腳本把 dict 只比對 key 的誤報，實際值 `{"365": ("參加","立即參加")}` 一致。
  - LINE 抽抽樂 collectionTabs／avoidTerms／maxRewards 不同：PC 的抽抽樂自己的流程不用這些欄位（沿用 0.3.x，不影響行為）。
  - 腳本不比對的欄位（repeatableRewards、balanceTopRatio/LeftRatio、splitPattern、blockerScreens）已人工確認一致。

## 沒做的與原因

- 3e349ae（廣告禁止開瀏覽器）、懸浮面板／ScrollPlanner：手機專屬。
- 手機的「卡住時存截圖」：PC 本來每張都存。
- **沒有發行 Release**：依指示，發版要使用者同意。
- 沒有實機測試：依指示不操作手機，以下需要使用者實跑確認。

## 需實機確認

1. AHEALTH 首頁問卷視窗會點左上 ✕ 關掉（✕ 位置是圖像比對找的），之後正常收；步行橫條會滑到底才停。
2. BITWALK 廣告沒載入時會等 60 秒再找（最多 3 次），不會提早結束。
3. HAHAGO「補領」座標（1072,270）、點數紀錄頁每列「領取」、365「參加」、4k～10k 與 20 H。
4. LINE 抽抽樂 1.21.0 能打開抽獎單並抽。
5. CASHZINE：Offer 頁階梯 Claim、Watch another video、Tapjoy ✕ 位置、+60 視窗關閉、回頭檢查一輪的時間。
6. 只剩「Skip to Google Play」的廣告：點了能回到廣告出現 ✕；卡在 Play 時能返回或重開 App（重開會強制停止 App）。

## 收尾

- `feat/phone-sync-0.4`（44302ee）已**快轉合併到 main** 並推送；main 第一次 CI（49981527386）test 通過、資安失敗。
- 資安失敗原因：gitleaks `generic-api-key` 把 `cashzine.py:153`（commit 52e8398）的 `self.logger.event("cz_recheck_end", app=self.key, gained=…)` 當成金鑰，是**誤報**（沒有任何金鑰）。依規則用 `.gitleaksignore` 加 fingerprint 並寫明原因（aa8b8d6）；第一版註解引用了那行程式碼又被誤判一次（run 49982012960 失敗），改寫註解並把那一筆也列入忽略（802eef7）。沒有停用或放寬資安檢查。
- **main 最後 CI：run 49982401292，test ✅、資安 ✅**。
- 報告提交（f6cf4ef）只改文件，不會自動觸發 CI；手動觸發 run 49982908613 確認含報告的 main 也是 test ✅、資安 ✅。分支 `feat/phone-sync-0.4` 停在 aa8b8d6（main 之後的兩個資安忽略 commit 只在 main）。
- 未發行 Release。
