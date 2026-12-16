# Kilo 本地模型啟動句：PC 版守衛同步手機 1.2.64（2026-12-04）

用 **local-lite agent**，每個階段開一個**新對話**，貼對應那一句；回報「第 N 階段完成」（雲端測試通過）後再開下一個。
家裡要先有 pc-reward-collector 的 clone：`git clone https://github.com/wahaha232/pc-reward-collector.git`

啟動句（把 N 換成 1～17）：

> 在 pc-collector repo 先執行 `git fetch origin`，再執行 `git ls-tree --name-only origin/main docs/kilo-local-pc-sync/` 找到 `SN_` 開頭的檔名，用 `git show "origin/main:docs/kilo-local-pc-sync/<那個檔名>"` 讀提示詞，照做第 N 階段。禁止使用雲端 AI 寫程式。

| 階段 | 內容 |
|---|---|
| S1 | 7 張廣告角落範本 |
| S2 | 继续观看確認框 |
| S3 | InMobi 60 秒上限 |
| S4 | 導流按返回後先確認 |
| S5 | 只剩 Skip to Google Play 8 秒離開 |
| S6 | Mintegral 空白廣告提早放棄 |
| S7 | 畫面 60 秒不動＝卡住 |
| S8 | 晚到的廣告等到 20 秒 |
| S9 | 關不掉的廣告重開 App／交給使用者 |
| S10 | Facebook 裡的 Meta 廣告 |
| S11 | 動作安全閘 |
| S12 | BITWALK mBTC 餘額確認 |
| S13 | avoid 詞同步 |
| S14 | 執行報告與今天累計 |
| S15 | run --telegram |
| S16 | 每天定時收取（工作排程器） |
| S17 | 版號 0.2.6、雲端測試、回報 |

全部在分支 `feat/pc-sync-phone`，不合併 main、不發版。每階段推送後 GitHub Actions 自動跑全部單元測試。
