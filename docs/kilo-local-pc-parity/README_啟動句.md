# Kilo 本地模型啟動句：PC 版守衛補齊手機版全部功能（2026-12-04）

模型：Ternary-Bonsai-2.5-27B（local-lite，48K 上下文、約 6K 輸出）。**這一批沒有預先寫好的程式碼**，每個階段只有規格，程式和測試由本地模型自己寫。因為輸出有限，一個階段可能要分多次對話完成；每次都靠 `docs/reports/kilo-local-pc-parity_progress.md` 與 `wip-Sn` 提交續接。
分支：`feat/pc-parity`（從 `feat/pc-sync-phone` 0.2.6 建立）。不合併 main、不發版。
階段編號接續上一批（S1～S17 已用過），從 **S18** 開始，自動執行器才不會把舊的 `(S1)` 提交當成已完成。

## 方法一：自動執行器（建議，一次跑完 S18～S37）
家裡電腦的 PowerShell（把資料夾換成你的 pc-reward-collector clone）：
```
powershell -ExecutionPolicy Bypass -File "D:\Claude\ai-global-rules\kilo_stage_runner.ps1" -RepoPath "<pc-reward-collector 的資料夾>" -PromptDir "docs/kilo-local-pc-parity" -Branch "feat/pc-parity" -StageTimeoutMin 150 -MaxRetry 2
```
先看會做什麼可以加 `-DryRun`。中斷後再執行同一行會從沒完成的階段接著做；本地模型會先讀 `docs/reports/kilo-local-pc-parity_progress.md` 與 `wip-Sn` 提交，從上次做到的地方繼續。

## 方法二：手動一段一段貼
用 **local-lite agent**，每個階段開一個**新對話**，貼這一句（把 N 換成 18～37）：

> 在 pc-collector repo 先執行 `git fetch origin`，再執行 `git ls-tree --name-only origin/main docs/kilo-local-pc-parity/` 找到 `SN_` 開頭的檔名，用 `git show "origin/main:docs/kilo-local-pc-parity/<那個檔名>"` 讀提示詞。**先讀共同規則的「跨對話續接」，再看 `git log --oneline origin/feat/pc-parity`（找 `wip-SN` 與 `SN-1` 完成提交）和 `git show origin/feat/pc-parity:docs/reports/kilo-local-pc-parity_progress.md`，從進度檔的「下一步」接著做第 N 階段。** 禁止使用雲端 AI 寫程式。
>
> **輸出中斷也不會丟進度**：每完成一個小塊就把 `docs/reports/kilo-local-pc-parity_progress.md` 更新並推送 `wip-SN`；新對話會先讀它再接著做。

## 階段
| 階段 | 內容 | 來源 |
|---|---|---|
| S18 | 真人觸控偵測（getevent）＋ touch-test | 手機：觸控即暫停 |
| S19 | 導流 8 秒判斷＋自己動作計時＋使用者 App 判斷（守衛主畫面不再當成使用者） | 手機 RedirectJudge＋**12-04 分析改善** |
| S20 | 觸控暫停、讓位給使用者、自動繼續、暫停逾時 | 手機 1.2.63～1.2.64 |
| S21 | 切頁籤後立即判斷導流、備用座標避開廣告、找獎勵前確認前景、點擊被擋要記錄 | **12-04 分析改善** |
| S22 | 多層頁籤路徑、子頁面、橫向／垂直捲動 | 手機通用 |
| S23 | 直接領取計數、已領取單補計數、完成鈕、禁碰畫面、晚到確認、拒絕文字 | 手機通用 |
| S24 | AHEALTH 首頁橫條＋步行＋睡眠 | 手機 AHEALTH |
| S25 | 灰色按鈕略過、沒獎勵按鈕同輪不重點 | 手機 HAHAGO 修正 |
| S26 | HAHAGO 首頁＋365＋任務 | 手機 HAHAGO |
| S27 | 自訂 App、隱藏內建 App | 手機 CustomApps |
| S28 | CASHZINE 規則一（導覽、+60、簽到、Awarded、加碼、+600、Google Play 小卡） | 手機 CashzineRules＋**12-04 分析改善** |
| S29 | CASHZINE 規則二（轉盤、看小說、短劇、階梯面板） | 手機 CashzineRules |
| S30 | CASHZINE 骨架、回首頁、看廣告領獎（加碼廣告 90 秒、小卡 ✕） | 手機引擎＋**12-04 分析改善** |
| S31 | CASHZINE 簽到、每小時 +60、轉盤 | 手機引擎 |
| S32 | CASHZINE 首頁金幣＋翻倍 | 手機引擎 |
| S33 | CASHZINE 看小說（節點樹）＋階梯面板 | 手機引擎（PC 截圖全黑，改用節點） |
| S34 | CASHZINE 短劇＋+600×2 | 手機引擎 |
| S35 | OCR 修正表、紀錄 100 MB、連續執行停止規則、LINE 集點、抽抽樂票券不足 | 手機通用 |
| S36 | 收取時調暗螢幕、手機守衛共存檢查、排程補強 | 手機 ScreenDimmer／排程 |
| S37 | 版號 0.3.0、README、總回報 | — |

## 12-04 手機紀錄分析的改善建議放在哪裡
| 改善建議 | 階段 |
|---|---|
| 自己點擊後只要前景不是目標 App，立刻判斷導流並回到目標 App，不要等 8 秒過期 | S21（`_watch_after_tab_tap`） |
| 守衛主畫面在前景、沒有真人觸控時不當成使用者，直接回目標 App；有觸控才暫停，並可自動繼續 | S19（判斷）、S20（自動繼續） |
| CASHZINE 加碼廣告：點 Google Play 小卡 ✕、加碼廣告上限縮短（90 秒） | S28（判斷）、S30（處理） |
| 找獎勵前先確認截圖的前景是目標 App | S21 |
| 安全閘拒絕要寫進紀錄 | PC 已有 `action_denied`；S21 再加 `tap_failed` |
| LINE 頁籤備用座標可能是廣告橫幅 | S21（備用座標避開廣告、導流一次就停用）、S35（停在其他頁籤先點「集點」） |
| 頁籤失敗保留截圖 | S21 |

## 不做（先說清楚）
| 手機功能 | 不做的原因 |
|---|---|
| 浮動控制面板 | PC 已有控制視窗／鍵盤／控制檔／GUI |
| 手機通知、每日提醒 | 手機系統功能；PC 用 Telegram 回報（0.2.6 已有） |
| 無障礙節點為主的辨識 | PC 以截圖＋OCR 為主；只有 CASHZINE 閱讀頁改用 uiautomator 節點 |
| 守衛 App 裡的設定畫面 | PC 用指令與 GUI |
| 黑色浮層調暗 | PC 改成調低亮度（S36），效果是省電，不是全黑 |

## 一定要實機確認（本地模型無法確認）
觸控偵測、AHEALTH／HAHAGO 新頁籤的座標與捲動高度、灰色判斷門檻、CASHZINE 每一步（特別是看小說的節點讀取、小卡 ✕、金幣顏色）、調暗後亮度還原、手機守衛共存檢查。清單會寫在 S37 的總回報裡。
