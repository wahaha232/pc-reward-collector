# PC Reward Collector

在 **Windows 電腦**上執行的獎勵收取腳本，可透過 **USB 傳輸線**或**無線偵錯**
操作手機。它不是 Android APK，也不會安裝任何東西到手機；流程是
「截圖 → OCR/UI 節點辨識 → ADB 點擊 → 關閉廣告」。

目前支援 6 個內建 App，另有 1 個獨立選項：（LINE 散步趣［抽抽樂］），也可以自己加 App（見「0.3.0 新功能」）。

| App | Package | 目前定位方式 |
| --- | --- | --- |
| CASHZINE | `com.sky.sea.cashzine` | Windows OCR；看小說頁用 UI 節點 |
| HAHAGO | `com.gimmatek.hahago.aha` | Windows OCR（可切換 UI 節點） |
| BITWALK | `jp.paddleinc.walk` | Windows OCR |
| AHEALTH | `com.tracerofficial` | Windows OCR |
| WALK EARN | `com.walkearn.stepscash` | Windows OCR |
| LINE 散步趣 | `com.linecorp.LGWKTW` | Windows OCR |
| LINE 散步趣［抽抽樂］（獨立選項，不含在「全部」） | `com.linecorp.LGWKTW` | Windows OCR |

CMD 選單：`1` 是 CASHZINE、`6` 是 LINE 散步趣、`7` 是 LINE 散步趣［抽抽樂］，「全部」是 `8`（不含抽抽樂）。
命令列用 `--apps linelottery`（或 `抽抽樂`）單獨抽獎；`--apps all` 不含抽抽樂。

> AHEALTH 與 BITWALK 的 package 名稱是從手機的套件/網域驗證資料確認的：
> `ahealth.app → com.tracerofficial`、`jp.bitwalk → jp.paddleinc.walk`。

## 0.4.8 更新（2026-12-22）

- 雲端更新換版後自動刪除舊版殘留：`_update` 暫存資料夾、換檔腳本、新版已不附的舊檔（如舊版 `UI.bat`）。舊版 `_internal` 原本就會整個換掉；`runtime`、裝置紀錄等使用者資料不動。

## 0.4.7 更新（2026-12-22）

- 修正：`--no-controls` 執行時碰手機會自動暫停，但 `control\STOP` 檔沒有作用、只能等 10 分鐘逾時；現在 STOP 檔一定能停止（PAUSE 檔在此模式仍關閉）。

## 0.4.6 更新（2026-12-22）

- **攜帶版直接雙擊 `RewardCollector.exe` 開視窗**，攜帶版不再附 `UI.bat`（`run.bat` 仍保留給 CMD 版）。
- **雲端更新**：視窗版自動檢查 GitHub 最新正式版，一鍵下載、驗證、替換並重新開啟（見下方「視窗版」）。
- **HAHAGO 首頁 2k～10k／20 與 365「上傳步數」**：Windows OCR 讀不到橘底白字，改用顏色找出還沒領的橘色按鈕（已領的灰色不會按）。

## 0.4.5 更新（2026-12-22）

- **UI 連得上換了埠的手機**：手機無線偵錯重新開啟會換連接埠；UI 的「裝置」欄以前只試記住的舊位址就顯示「未連線」，現在和 run.bat 一樣會在區網上搜尋手機（mDNS），連上後記住新埠。
- **抽抽樂入口**（0.4.4 後追加）：Windows OCR 漏讀「抽抽樂」小字時，用同一排「賓果」「糖果」的中間位置當入口。

## 0.4.4 更新（程式碼審查安全修正，2026-12-19）

- **重新連線不會接錯手機**：斷線後換了連線位址（無線偵錯新埠、改插 USB）時，會先讀手機的硬體序號（`ro.serialno`），和開始時記下的一致才接手。只是同型號的另一台手機不會被接管；序號讀不到或對不上就繼續等，不會猜。
- **排程更保守**：排程執行時，如果觸控偵測無法啟動、等待期間中斷，或開始前檢查發現已經停了，這次排程直接取消，不再當成「沒人在用手機」。手動執行照舊只顯示警告。
- **你碰手機時不會點到舊位置**：程式讀完畫面後，如果你在辨識期間碰了手機，這次的點擊／滑動／返回會取消，等你放手後重新截圖再判斷。
- **安全閘門收緊**：不認得的動作一律拒絕；廣告導流頁的「返回」授權用一次就失效，要再按需要重新判斷畫面。

### 0.4.4 需要實機確認的項目

1. 無線偵錯斷線後重新開啟（埠號改變），log 有 `device_hardware_id`（known=true）並自動接回。
2. 收取中手指碰手機，log 有 `action_denied`（decision=user_touch），放開 5 秒後繼續。
3. 排程執行在觸控偵測無法使用時會取消（log 有 `scheduled_no_touch_check`，action=cancelled）。

## 0.4.3 更新（AHEALTH 首頁版面變動，2026-12-18）

- **AHEALTH 首頁**：首頁頂端多了「完整記錄飲食，獲得神秘寶箱」卡片，整頁往下推，「健康年齡獎勵」那排領取鈕被底部頁籤列擋住，「步行」「睡眠」卡片也跑出畫面，12-18 只收到 1 個。現在進首頁後會慢慢往下捲，把「健康年齡獎勵」標題捲到畫面上半部，左右滑動改在標題下方的卡片上；進步行、睡眠前，也會先把卡片捲進畫面再點。
- **AHEALTH 安全**：只要看到「更多健康習慣」（運動追蹤清單），就只往上捲，不會往下靠近；啟動時首頁停在那個清單的位置也會先捲回去。

### 0.4.3 需要實機確認的項目

1. AHEALTH 首頁「健康年齡獎勵」那排的每一格都有收到（log 有 `home_revealed`）。
2. 步行、睡眠頁都有進去收（不再出現 `tab_path_failed`）。
3. 整輪都沒有點到「更多健康習慣」清單裡的領取。

## 0.4.2 更新（CASHZINE 多項獎勵沒收，2026-12-18）

- **CASHZINE Offer 頁**：Windows OCR 把底部「Invite」讀成「lnvite」，進不了 Invite → Offer 頁，簽到、+60、閱讀、短劇全被跳過（12-18 兩輪都這樣）。現在比對文字時，l／1／| 都當成 I（Claim、Watch now 等按鈕也一樣）。
- **CASHZINE Offer 頁**：底部 Invite 還是認不出來時，改點首頁左上角錢袋進 Offer 頁（實測錢袋會開同一頁；Offer 頁左上的人形頭像是「My Friends」邀請頁，沒有獎勵）。
- **CASHZINE 首頁懸浮金幣**：金幣浮在封面黃色字上時會和字黏成一塊，以前因為形狀不像圓形而被略過（12-18「The lost Heiress」封面上那顆一直沒點）。現在改找這塊黃色區域裡最厚的地方：金幣厚度約 31～33，文字筆畫只有 5～15，右下角錢袋推廣圖示 14，不會被誤點。今天兩輪共 200 張截圖都沒有誤判。
- **CASHZINE 幸運輪盤**：程式寫的是舊的 4 個時段（5–10、11–15、16–19、20–24 點），CASHZINE 現在改成每天 3 個時段，19:27 被誤判「已關閉」而跳過。現在不再依時間決定，每次都打開輪盤頁看；不能轉（剩餘次數 0、沒有 GO 按鈕）就離開。

### 0.4.2 需要實機確認的項目

1. CASHZINE 一輪下來，簽到、+60、閱讀、短劇都有進到 Offer 頁並執行（log 有 `cz_invite_tap` 或 `cz_money_bag_tap`，不再出現 `cz_invite_not_open`）。
2. 首頁浮在封面字上的金幣會被點到（`cz_coin_tap`）。
3. 幸運輪盤在開放時段會轉；不開放的時段打開後會自己離開，不會卡住。

## 0.4.1 更新（12-18 實跑問題修正，2026-12-18）

- **HAHAGO**：「是否確認上傳？」確認框現在會直接按確認；OCR 讀不到綠底白字的「上傳步數」時，改點「稍候再試」左右對稱的位置。按完確認框還在就按「稍候再試」關掉（12-18 確認框一直開著，整輪收 0 個）。
- **切換頁籤**：有確認框擋住時先關掉再切；關不掉就記錄無法切換，不再點被遮住的頁籤。
- **廣告卡住**：判定卡住、按返回又關不掉的同一則廣告，60 秒內再碰到就直接重開 App，不會再從頭等一次（12-18 BITWALK Fyber 廣告多等了約 2 分鐘）。
- **BITWALK 沒廣告時**：等 60 秒那幾輪裡，App 說沒廣告一次就略過按鈕，不再多等 8 秒重試。
- **結束通知**：有收到獎勵就不會再跳「目前選取的 App 都沒有可收取獎勵」（12-18 CASHZINE 收 4 個卻出現這個通知）。

### 0.4.1 需要實機確認的項目

1. HAHAGO 365 按「上傳步數」後確認框會自動按掉，之後「個人 → 任務」和「補領」能正常進去收。

## 0.4.0 更新（和手機守衛 1.2.90 對齊，2026-12-17）

把手機守衛 1.2.65～1.2.90 的修正移植到 PC 版（細節見 `docs/reports/phone-pc-sync_20261217.md`）。

- **AHEALTH**：首頁「聽聽好話」問卷視窗用左上 ✕ 關掉，絕不按「參與問卷調查」；底部「AD …」小橫幅不再被當成全螢幕廣告（12-17 收 0 個的原因）。右上點數餘額用來確認「獲得更多積分」廣告有入帳；步行點數橫條最多滑 30 頁，滑了畫面沒變就停。
- **BITWALK**：1.0.182 新按鈕「250步兌換BTCp【廣告5倍】」；廣告暫時沒有時，結束前再等 60 秒、最多 3 次。
- **HAHAGO**：新增「補領」頁（首頁右上 → 點數紀錄）；365 每週「參加」先按（不算獎勵）；里程碑「4k 6k 8k 10k」「20 H」黏在一起時拆開點；「是否確認上傳？」只是問題不算獎勵；「上傳成功…無法獲得積分」算沒拿到；「簽到成功」算拿到。
- **WALK EARN**：避開「即可領取／睡眠／昨晚／點數」等說明文字。
- **LINE 散步趣**：「無法載入廣告／請稍後再試」視窗關掉、不重複點；Facebook 內的 Meta 廣告只點最上方控制列（下面是廣告商網頁）。
- **LINE 抽抽樂**：配合 1.21.0，等抽獎單最多 60 秒、看完入口廣告、點了沒反應再點一次、標題讀錯也認得出抽獎單。
- **CASHZINE**：+60 再收一次後才看小說／短劇／+600；最後回頭檢查一輪漏收；Offer 頁直接領短劇／閱讀階梯；「Watch another video」按 Claim rewards（最多 3 層）；Tapjoy 彈窗按 ✕；+60 視窗擋住邀請頁會先關；轉盤加倍次數 0 就不看加倍廣告；看小說時廣告時間不算進閱讀上限；Offer 打不開會再試一次。
- **共用廣告處理**：Google 問卷廣告按「略過」不作答；Moloco 廣告給 150 秒；只剩「Skip to Google Play」時點一次讓 ✕ 出現（最多 2 次），Play 安裝小視窗先關掉；被 Play 商店卡住時先按返回、不行再回桌面重開；小米「音效」浮窗不算切換 App；已領過的提示不當獎勵視窗；灰色小圓里程碑判斷更準。
- **穩定性與安全閘全面修復**：修正廣告結束後 10 秒導流保護期、`GatedAdb.ad_host` 離開廣告自動清除、外部前景優先讓位使用者 App、真人觸控多行 `getevent` 解析與斷線重連自動重啟、OCR 跨詞點擊偏左、CASHZINE 閱讀迴圈暫停／停止響應與中文路徑讀圖、多執行緒鎖與 GUI 執行緒洩漏、跨裝置共存檢查時鐘偏移、排程中文路徑與免安裝版相容性，並將 `BaseApp` 拆分為 4 個 Mixin 模組。
- 手機專屬（PC 不做）：廣告禁止開瀏覽器（手機 3e349ae）、懸浮面板避讓（PC 沒有懸浮面板）。

### 0.4.0 需要實機確認的項目

1. AHEALTH 首頁出現「聽聽好話」問卷時會點左上 ✕ 關掉，之後正常收首頁／步行／睡眠；步行橫條會一路滑到底。
2. BITWALK 廣告沒載入時，log 出現「廣告暫時沒有，等 60 秒再找」並在之後繼續收。
3. HAHAGO 補領頁（首頁右上「補領」座標 1072,270）進得去、每列「領取」會點；365「參加」按鈕；4k～10k、20 H 里程碑會點。
4. LINE 抽抽樂 1.21.0 能打開抽獎單並開始抽。
5. CASHZINE：Offer 頁短劇／閱讀階梯 Claim、Watch another video 視窗、Tapjoy 彈窗 ✕ 位置、回頭檢查那一輪。
6. 只剩「Skip to Google Play」的廣告：點了之後能回到廣告並出現 ✕，不會卡在 Play 商店。

## 0.3.0 新功能（和手機守衛 1.2.64 對齊）

- **新增 App：CASHZINE**：每日簽到、每小時 +60、轉盤、首頁漂浮金幣（含翻倍廣告）、看小說（閱讀頁截圖是全黑的，改讀 UI 節點，**需實機確認**）、短劇、+600×2。加碼廣告最多 90 秒；廣告上疊的 Google Play 小卡會先點 ✕。
- **AHEALTH**：首頁橫條＋步行＋睡眠（每輪最多 60 個）；「Np 已領取」單只按「完成」；睡眠模式畫面不碰。
- **HAHAGO**：首頁＋365＋個人→任務（每月任務會往下捲）；灰色（已完成）按鈕與點了沒獎勵的按鈕同一輪不再點。
- **自訂 App**：`apps list`、`apps add --name 名稱 --package 套件 [--reward "領取,看廣告"] [--avoid ...]`、`apps remove --id N`、`apps hide --key walkearn`、`apps show --key walkearn`（設定存在程式資料夾的 `custom_apps.json`）。
- **真人觸控**：收取中你碰手機會暫停，放開 5 秒自動繼續；切到其他 App 會讓位，回到原 App 或停在桌面 3 分鐘後自動繼續；自動暫停超過 10 分鐘會停止這次收取。`touch-test` 可以測觸控偵測。
- **導流判斷**：只有 8 秒內自己點擊後跳出的 App 才算廣告導流；切頁籤後立刻判斷並按返回；備用座標落在廣告字上就不點，導流過一次就停用。
- `run --dim`：收取期間把手機亮度調到最低，結束（含錯誤、停止）一定還原。
- `run --scheduled`（排程會自動加上）：等手機解鎖、等手機守衛收完、等 3 分鐘沒人操作才開始，10 分鐘內收過的 App 略過。**舊的排程要重新 `schedule add` 一次才會帶這個參數。**
- OCR 修正表（`reward_collector/assets/ocr_corrections.tsv`）、紀錄保留 7 天且總量 100 MB、有設定收取數量時單一 App 最多 60 分鐘、「全部」裡前一個 App 要求結束（停止、逾時、抽抽樂票券不足）就不再開下一個。

### 需要實機確認的項目

1. `touch-test`：手指點螢幕會印出「偵測到觸控」。
2. 收取中碰螢幕會暫停、放開 5 秒自動繼續；切到其他 App 會讓位，回來或停在桌面 3 分鐘會繼續。
3. AHEALTH 步行／睡眠卡片進得去、橫向列捲得到。
4. HAHAGO「個人」座標、每月任務頁捲動、灰色按鈕被略過。
5. CASHZINE 每一步（特別是看小說的節點讀取、Google Play 小卡 ✕、金幣顏色）。
6. `--dim` 結束後亮度有還原。
7. 手機守衛收取中，PC 版會拒絕開始。

## 需求

- Windows 10/11。
- Android SDK platform-tools（`adb`）；免安裝版已內附，不需要另外安裝。
- 手機已開啟 USB 偵錯或無線偵錯，且電腦已授權。
- Windows OCR 語言：**中文（繁體，台灣）`zh-Hant-TW`**。
  `doctor` 會實際跑一次 OCR 並顯示語言；沒有安裝時請到
  「設定 → 時間與語言 → 語言與地區」加入繁體中文（台灣）的 OCR 語言功能。

只有直接執行原始碼時需要 Python 3.10+、Pillow 與 OpenCV：

```powershell
python -m pip install -r requirements.txt
```

若使用下方「免安裝版」，目標電腦不需要安裝 Python。

`adb` 會依序找 `ADB` 環境變數、`ANDROID_HOME`、`ANDROID_SDK_ROOT`、
`D:\AndroidSDK\platform-tools\adb.exe`、`PATH`。也可以自行設定：

```powershell
$env:ADB = "D:\AndroidSDK\platform-tools\adb.exe"
```

## 連線方式

腳本同時支援 USB 傳輸線與無線偵錯，預設 `--connection auto`：

1. 有 USB 連線時優先使用 USB（最穩定）。
2. 沒有 USB 時使用已連線的無線偵錯裝置。
3. 也可以強制指定：

```powershell
.\run.bat run --apps all --connection usb
.\run.bat run --apps all --connection wireless
```

`devices` 會顯示每一台裝置是 `usb` 或 `wireless`。

USB 模式第一次連接時，手機要開啟「USB 偵錯」並在跳出的 RSA 視窗按允許。

## 無線偵錯

### 記住無線地址（自動重新連線）

每次用無線偵錯連線成功，腳本會把地址（例如 `192.168.137.219:5555`）記在程式資料夾的
`known_devices.json`。下次找不到裝置時，會**先對記住的地址 `adb connect`**，再用 mDNS 搜尋。
筆電熱點（192.168.137.x）之類的網路常常搜不到 mDNS，靠這個就能直接連上。

第一次手動連線也會被記住：

```powershell
.\run.ps1 connect --target 192.168.137.219:5555
```

注意：手機**重新開機後**，`adb tcpip 5555` 開的 5555 埠會關閉，需要再用 USB 執行一次
`.\run.ps1 wireless`（或用手機「無線偵錯」的配對連接埠重新 `connect`）。

### 已經開啟無線偵錯

手機和電腦在同一個 Wi-Fi 時，執行：

```powershell
.\run.ps1 devices
.\run.ps1 doctor
```

`devices` 會列出已連線裝置；若沒有，會嘗試用 `adb mdns services` 找
`_adb-tls-connect._tcp` 並自動 `adb connect`。

第一次配對（Android 11+）：

1. 手機：開發人員選項 → 無線偵錯 → 使用配對碼配對。
2. 電腦：`adb pair <手機顯示的IP:PORT>`，輸入配對碼。
3. `.\run.ps1 doctor`。

### 先用 USB，再轉無線

手機接 USB、允許 USB 偵錯後：

```powershell
.\run.ps1 wireless
```

它會執行 `adb tcpip 5555`、讀取 Wi-Fi IP、再 `adb connect <IP>:5555`。
這個指令只在你明確執行時才動作；腳本本身不會改手機設定。

## 使用

### 視窗版：攜帶版雙擊 `RewardCollector.exe`（原始碼雙擊 `UI.bat`）

開啟「獎勵守衛 - PC 自動收取」視窗。攜帶版（解壓 `RewardCollector-portable-v*.zip` 即可用）直接雙擊資料夾裡的 `RewardCollector.exe`，不需要 bat：

- 上方顯示目前連線的手機（USB／無線），可按「重新檢查」、選擇連線方式。
- **收取設定**：勾選 App；收取數量選「收到 App 沒得收為止（或手動停止）」
  或「收滿 N 個就停」（N 可自訂，1～999）；右側可切換「深色模式」。
- **開始／暫停／繼續／結束** 按鈕（結束會再確認一次）。
- 狀態列：收取中／已暫停、目前動作、已收取幾個、耗時（暫停時間不計）。
- 「目前畫面」顯示腳本最新的手機截圖；「執行紀錄」顯示完整執行過程（同時寫入 `runtime\run_…\console.log`）。
- 「檢查環境」執行 doctor；「開啟紀錄資料夾」開啟本次的 `runtime\run_…`。
- **雲端更新（攜帶版）**：開啟 3 秒後自動檢查 GitHub 最新正式版，也可按「檢查更新」。有新版時詢問是否更新 → 下載並驗證 SHA-256 → 程式關閉、替換檔案 → 自動重新開啟。`runtime\`、`known_devices.json` 等紀錄與設定會保留；結果寫在資料夾內的 `update.log`。收取中不會更新。

`UI.bat` **只開視窗，不留 CMD 視窗**（用 `pythonw` 啟動，雙擊後 CMD 只會閃一下就關）。
要看 CMD 執行過程或用 `P`／`R`／`S` 按鍵，改用 `run.bat`。正在收取時關閉視窗會先詢問是否結束。

介面使用開源的 Sun Valley 主題（sv-ttk）與 Fluent UI Emoji 禮物圖示，
授權見 `THIRD_PARTY_NOTICES.md`。直接執行原始碼時需要 `pip install -r requirements.txt`
（沒有 sv-ttk 時會自動改用 Windows 原生樣式）。

### CMD 版：雙擊 `run.bat`

維持原本的命令視窗流程（免安裝版也是雙擊裡面的 `run.bat`），
會出現 4 個 App 的選單：

```
1. HAHAGO
2. BITWALK
3. AHEALTH
4. WALK EARN
5. 全部
q. 離開
```

選擇 `1`、`1,3` 或 `5` 後，會再問「收取數量」：直接按 Enter 表示收到 App
沒得收為止，或輸入數字（例如 `10`）表示收滿 10 個就停。接著**立即開始全自動收取**
（實際點擊獎勵、觀看並關閉廣告）。

也可以直接用參數執行（適合排程）：

```bat
run.bat run --apps all
run.bat run --apps hahago,ahealth
run.bat run --apps bitwalk --dry-run
```

PowerShell 用法相同：

```powershell
.\run.ps1 doctor
.\run.ps1 scan --apps all
```

`scan` 會啟動每個 App、截圖、OCR，列出「可能可以領取」的文字，但**不會點擊**。

確認無誤後再實際執行：

```powershell
.\run.ps1 run --apps all
```

只跑單一 App：

```powershell
.\run.ps1 run --apps hahago
.\run.ps1 run --apps bitwalk,ahealth,walkearn
```

先看實際流程但不點擊：

```powershell
.\run.ps1 run --apps all --dry-run
```

**預設不會自己停在固定次數**：BITWALK 每天最多 50 個廣告獎勵，腳本會一直收，
直到「收看廣告影片」按鈕消失或點了沒反應（App 今天收完了），或你手動停止。
上限設定：BITWALK 同一按鈕最多 50 次、每個頁籤最多 60 輪；
WALK EARN 每頁籤 8 輪、HAHAGO/AHEALTH 3 輪（其他 App 同一按鈕最多 2～3 次）。

想手動限制時（選用）：

```powershell
.\run.ps1 run --apps ahealth --max-rewards 2      # 每個頁籤最多點 2 次
.\run.ps1 run --apps bitwalk --stop-after 10      # 總共收滿 10 個獎勵就停
```

「獎勵」的計算：看完一則廣告（關閉或結束）或確認一次獎勵對話框算 1 個；
點了沒反應、廣告逾時沒關掉都不算。點了沒反應的按鈕會略過、改找下一個，
找不到按鈕時會先嘗試回到主畫面再找 2 次，才判定這個頁籤收完了。

## 暫停 / 繼續 / 停止

執行時畫面右上角會出現一個總在最上層的小視窗「**獎勵收取控制**」：

| 按鈕 | 動作 |
| --- | --- |
| 暫停 | 目前的截圖／點擊結束後暫停（手機上的廣告會繼續播） |
| 繼續 | 從暫停處繼續；暫停的時間不算進廣告計時，不會一繼續就判定逾時 |
| 停止 | 會再確認一次；目前動作結束後停止並寫入 summary |

關閉這個視窗只會把它縮小，不會停止收取。另外兩種控制方式：

- 命令視窗按鍵（視窗需保持焦點）：`P` 暫停、`R` 繼續、`S` 停止、`Ctrl+C` 強制中斷。
- 控制檔（適合從其他程式／排程控制）：在 `pc-collector\control\` 建立 `PAUSE`
  檔就暫停、刪除就繼續；建立 `STOP` 檔就停止。上次留下的檔案會在開始時清掉。

停止後會結束本次執行；不會繼續跑下一個 App。不想顯示控制視窗加上
`--no-window`；完全不要暫停／停止功能（例如排程）加上 `--no-controls`。

### 斷線、螢幕關閉、鎖定時

腳本**不會因為這些情況自己結束**，只有按「停止」才會結束：

- **手機斷線**（關掉無線偵錯、Wi-Fi 斷掉、拔掉 USB）：會顯示「手機連線中斷，等待重新連線」，
  每 3 秒重試一次（含 `adb connect` 與搜尋無線偵錯的新連接埠）；重新開啟無線偵錯或接回 USB
  後自動從中斷處繼續。無線偵錯換了新連接埠、或改用 USB 接同一支手機也認得。
- **暫停後繼續**、或剛重新連上：會先檢查螢幕，關閉就喚醒；在鎖定畫面就顯示
  「請手動解鎖」並等你解鎖（有 PIN／圖形鎖時腳本無法代為解鎖）。
- 已收取的獎勵數量一定會寫進 `summary.json`，即使中途停止或發生錯誤。

若執行後發現選取的 App 都沒有可收取獎勵，會跳出 Windows 通知。
不需要通知時加上 `--no-notify`：

```powershell
.\run.ps1 run --apps all --no-notify
```

指定裝置（多台手機時）：

```powershell
.\run.ps1 doctor --serial <adb serial>
```

## 各 App 的流程

### HAHAGO

- 會先關閉「下次再說」等彈窗，再找一般「領取」按鈕。
- 首頁「補領」在實測會開啟內容頁（不是直接領取），因此預設排除；
  `HAHAGO Premium`／「一鍵領取當日哈幣獎勵」也排除，避免誤觸訂閱頁。
- 如果目前帳號沒有其他可領取項目，腳本會以「沒有可收取獎勵」通知結束。
- HAHAGO 的字型用 2 倍放大 OCR 才穩定；預設不使用 `uiautomator`。
  `hahago.py` 的 `use_nodes` 改成 `True` 時會優先嘗試 UI 節點。

### BITWALK

- 「步行」頁的「收看廣告影片，獲得 5 倍的 BTC」。
- **不點擊抽獎／轉盤**（`抽獎`、`幸運轉盤`、`轉盤`、`SPIN` 已移除），
  只收廣告影片與一般領取。
- 會避免「獲得多量 BTCp」、「每日可獲得!」、「抽獎準備中」、
  「今天還可以抽獎…」、「距離下次抽獎還有…」這類標題／狀態文字。
- BITWALK 的廣告 / 新手 Tips 可能再開啟 Play 商店；腳本會嘗試按返回並回到
  BITWALK。若手機停在商店頁，下一次啟動會重新開啟 BITWALK。

### AHEALTH

- 只處理「首頁」的「領取」。
- 「福利」頁的「賺錢遊戲 / 好友邀請接力 / 培育植物」目前**不自動點**：
  實測點「領取」會進入遊戲、邀請或植物詳細頁，容易誤點評論/下載按鈕。
- 若畫面顯示「今日點數已領完」，點擊後通常不會有變化，腳本會停止。
- 若沒有可領取項目，會跳出「沒有可收取獎勵」通知。

### WALK EARN

- 啟動較慢（首次可能 30 秒以上），腳本會等待。
- 「Home」頁：`Lucky box`、`Claim day 7 reward`、步數 `Claim`。
- 「Mine」頁：`Get Gift`。
- `GO` 採精確單字比對，不會誤點 `Your Goal`。

### LINE 散步趣

- 依序收「首頁」的「獲得金幣」、「步數」與「時間」的「獲得票券」（按鈕上的紅點是剩餘次數）。
- 按下後會跳出選項：**先選「紅利」（看廣告，例如 60 金幣）**；紅利不能用時改選普通獎勵
  （例如 15 金幣）；連續 2 次紅利失敗就改成直接收普通獎勵。灰色的「跳過廣告」不會點。
- 「時間」頁的選項只有一個「▶ 8 獲得」：點完會檢查是否開始播廣告，有就照廣告流程處理。
- 「LINE 散步趣」只收三個頁籤，**不抽抽樂**。
- **抽抽樂是獨立選項「LINE 散步趣［抽抽樂］」**（比較特殊，不算一般獎勵，也不在「全部」裡）：
  視窗版勾選它、CMD 選單選 `6`，或 `run.bat run --apps linelottery`。開啟後直接進**抽抽樂**，
  每次都依這個優先順序挑「目前能抽的」：
  1. BIG 抽抽樂「▶ 50張 抽1次」（看廣告＋50 張票；抽完要倒數才能再抽，
     倒數中按鈕會變成「回復還需 00:15:06」，**腳本不等待，直接抽下一種**）
  2. 「▶ 免費抽1次」（看廣告，約每小時恢復一次）
  3. 一般「5張 抽1次」（只花 5 張票）

  BIG 與免費抽都不能抽了（用完、時間限制、冷卻中），就一直一般抽，
  **直到抽獎券低於 5 張**（一般抽按鈕上的剩餘次數變成 0）才停止。
  例如 2,395 張券約可一般抽 479 次；BIG 每抽一次會用掉 50 張。
  某一種連續 2 次抽不出結果也會換下一種。開獎動畫會按 SKIP；開獎畫面只按「關閉」，不按「▶ x1 獲得」
  與「分享給好友」。每抽一次算 1 個獎勵。
- 不點「遊戲」頁、賓果、糖果，也不點紫色「輕鬆賺 獲得金幣!! 開始遊玩」廣告橫幅、
  「完成任務 即可獲得」與「LINE POINTS GAME」橫幅；抽獎廣告裡的「邀請好友」也不會點。

## 廣告處理與禁止跳轉

這部分參考 `reward-ad-guard` 的 `CloseButtonDetector`、`PackageClassifier`
與 `RedirectDetector`：

1. **禁止引導到其他 App / 網頁**：前景一旦切到瀏覽器、Play 商店、其他 App，
   立即按返回並重新開啟目標獎勵 App。系統介面（權限視窗、桌面、輸入法）不當成跳轉。
2. **不點商店 CTA**：`立即下載／安裝／Google Play／Learn more／前往商店`
   以及廣告中的 `[Google Play>>]` 都不會被當成獎勵、NEXT 或關閉按鈕。
3. **X 關閉鈕評分**：移植 `CloseButtonDetector` 的評分（文字、content-desc、
   view id、角落位置、大小、CTA 排除），門檻 45 分。
4. **影像 X 偵測**：OCR 看不到圖示 X 時，用 OpenCV 比對合成 X 模板，
   找出畫面邊緣的 `[X]` 並點擊。
5. **多則廣告**：出現 `NEXT AD ->`、`Next Ad`、`[>>]`、`[->]`、
   `[看下一個]`、`看下一則`、`下一則廣告` 時會自動點擊，最多連續 8 次，
   直到最後一則再找 X 關閉。
   `[>>]` 若是圖示，OCR 看不到時也會用 OpenCV 比對 `>>` 箭頭。
6. **等待廣告完成**：至少等待各 App 的 `ad_min_watch` 秒，才按 X 或
   「關閉／略過／跳過／Skip／Close」。
7. **找不到可信關閉鈕**：不盲點固定座標；停止該次操作、按返回鍵並寫入日誌。
8. **Popup**：只有明確彈窗文字或實際 Dialog 節點才關閉；一般畫面的
   `Close／Skip／關閉` 不會直接點擊。
9. **OCR**：使用常駐 PowerShell OCR daemon；逾時、程序結束或解析失敗會
   自動重啟並重試一次。預處理暫存檔在成功或失敗後都會刪除。

廣告若是 Canvas/SurfaceView 或完全遮蔽文字，仍可能無法辨識；日誌與截圖會保留。

## 輸出與日誌

每次執行會建立：

```
runtime/run_<日期時間>/
  console.log      ← 畫面上顯示的執行過程（每行附時間），出錯時含完整錯誤訊息
  events.jsonl
  summary.json
  linewalk/*.png
  linewalk/*.ocr.json
  ...
```

免安裝版的 `runtime\` 在解壓資料夾裡（和 `RewardCollector.exe` 同一層）。
**回報測試結果時，把整個 `runtime\run_<日期時間>` 資料夾壓縮後傳回即可**；
想保留每一張截圖，執行時勾選「保留所有截圖（不自動清理）」或加 `--keep-screenshots`。

`console.log` 是 CMD／視窗看到的同一份文字。
`events.jsonl` 記錄每一次啟動、切頁、點擊、偵測廣告與關閉結果。
`*.png` 是當下截圖，方便回報或調整 OCR 關鍵字。OCR 前處理暫存檔為
`*.ocr*.bmp`，會自動刪除。

### 截圖自動清理

一整天的 BITWALK 截圖約 700 MB，所以預設會自動清理：

- **成功的廣告**（關閉或播完）：只保留第一張和最後一張，刪除中間的輪詢截圖
  （連同對應的 `.ocr.json`）。逾時、被攔截跳轉或出錯的廣告**全部保留**，方便分析。
- 每次開始時，刪除 `runtime\` 裡**超過 7 天**的 `run_`／`scan_`／`doctor_`／`probe_` 資料夾
  （其他資料夾不動）。

想保留全部截圖時，命令列加上 `--keep-screenshots`，或在視窗版勾選「保留所有截圖（不自動清理）」。

## 安全與限制

- 只使用 ADB 的啟動、點擊、滑動、按鍵、截圖；沒有 root、沒有改系統設定。
- 不使用 `am force-stop`，避免把其他 App/無障礙服務強制停止。
- 無線偵錯的開關本身由 Android 控制；腳本只能連線已經開啟的無線偵錯，
  或在你執行 `wireless` 時用 USB 轉 tcpip。第一次配對仍需人工完成。
- 手機需解鎖、螢幕亮著；否則截圖會是鎖定畫面。
- OCR 會受字型、廣告樣式、解析度影響。換手機或 App 改版後，先跑
  `probe` / `scan`，再調整 `reward_collector/apps/*.py` 的關鍵字與頁籤。
- 自動觀看廣告可能違反個別 App 的服務條款；請只用在自己有權限的帳號，
  並自行承擔風險。腳本不會繞過驗證碼、地區限制或任何付費/風控機制。
- 若出現驗證碼、身分驗證或異常提示，請停止自動流程並人工處理。

## 免安裝版（其他電腦直接執行）

建置可攜版：

```powershell
.\build_portable.ps1
```

輸出：

```
pc-collector/dist/RewardCollector/
pc-collector/dist/RewardCollector-portable.zip
```

`dist/RewardCollector/run.bat` 可直接雙擊執行；這一包已包含：

- Python runtime 與 Pillow
- `scripts/ocr.ps1`（常駐 OCR daemon）、`scripts/toast.ps1`
- `platform-tools/adb.exe` 與必要 DLL

所以其他 Windows 電腦**不需要安裝 Python**。仍然需要：

- Windows 的繁體中文 OCR 語言（`zh-Hant-TW`）
- USB 偵錯驅動，或已配對的無線偵錯
- 手機端 App 與帳號權限

建置時需要 Python 與 PyInstaller（只有建置機需要）。

## 開發

單元測試：

```powershell
python -m unittest discover -s tests -v
```

新增 App：在 `reward_collector/apps/` 建一個 `BaseApp` 子類，設定
`package`、`reward_terms`、`avoid_terms`、`collection_tabs`、`chrome_terms`，
再到 `reward_collector/apps/__init__.py` 註冊。先用：

```powershell
.\run.ps1 probe <app>
```

看 OCR 行、座標與候選，再調整關鍵字。
