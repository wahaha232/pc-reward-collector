# 第 19 階段：導流判斷（8 秒）＋自己動作計時＋「是不是使用者的 App」

先讀共同規則：`git show origin/main:docs/kilo-local-pc-parity/00_共同規則.md`

## 背景
手機守衛的 RedirectJudge（使用者 2026-11-13：「其他 APP 不能誤判為導流」）：
- 商店或瀏覽器 → 一定是廣告導流；
- 其他 App 只有在**守衛自己點擊／返回後 8 秒內**出現才算導流；
- 自己上次動作之後有真人手指碰過螢幕 → 一律算使用者的 App。

2026-12-04 手機紀錄分析發現兩個誤判，這一階段要一起改善：
1. 守衛自己的 App（`com.rewardadguard.app`）出現在前景時，手機版「一律當成使用者在看」，結果 Facebook 關掉後退回守衛主畫面就暫停了 13 分鐘。**PC 版改成：沒有真人觸控就不是使用者**，直接回到目標 App。
2. 判斷時間點太晚（超過 8 秒）→ S21 處理；這一階段先提供判斷函式。

PC 版現在只有 `redirect.py` 的 `should_block_redirect()`（看 App 種類），沒有時間窗與觸控條件。

## 範圍
- 新增 `reward_collector/redirect_judge.py`
- 修改 `reward_collector/action_gate.py`（`GatedAdb` 記錄自己動作的時間）
- 修改 `reward_collector/apps/base.py`（新增屬性與判斷方法，**這一階段不改主流程**）
- 修改 `reward_collector/cli.py`（`_cmd_run` 啟動／停止 TouchMonitor，交給每個 App）
- 新增 `tests/test_redirect_judge.py`

## 規格

### 1. `redirect_judge.py`
```
OWN_ACTION_WINDOW = 8.0          # 秒
AD_REDIRECT_GRACE = 10.0         # 廣告畫面消失後這段時間內換掉它的 App 算導流
OWN_HOME_GRACE = 5.0             # 自己按 HOME 後這段時間內的桌面不算使用者離開
GUARD_PACKAGE = "com.rewardadguard.app"
SHADE_PACKAGE = "com.android.systemui"
STORE_OR_BROWSER = {
    "com.android.vending", "com.xiaomi.market", "com.xiaomi.mipicks",
    "com.android.chrome", "com.chrome.beta", "com.mi.globalbrowser", "com.android.browser",
    "org.mozilla.firefox", "com.microsoft.emmx", "com.opera.browser",
    "com.sec.android.app.sbrowser", "com.brave.browser", "com.duckduckgo.mobile.android",
}

def is_ad_redirect(foreground: str | None, since_own_action: float, user_touched: bool = False) -> bool
```
- 空字串／None → True（無法判斷時不當成使用者；安全閘本來就拒絕對未知 App 按返回）。
- `user_touched` → False。
- 在 `STORE_OR_BROWSER` → True。
- 其他：`0 <= since_own_action <= OWN_ACTION_WINDOW` → True，否則 False（`since_own_action` 為 -1 表示還沒有任何動作）。

```
def is_users_app(
    package: str | None, target: str, *,
    since_own_action: float, user_touched: bool,
    is_launcher: bool, is_settings: bool,
    since_own_home: float, remote_ad: bool, since_ad_frame: float,
) -> bool
```
依序判斷（照順序，第一個成立的就回傳）：
1. package 空、等於 target、或等於 `SHADE_PACKAGE` → False
2. `user_touched` → True
3. package 等於 `GUARD_PACKAGE` → False（**改善 1**：沒有真人觸控，守衛主畫面只是被 Android 退回到前面）
4. `is_launcher` 或 `is_settings` → `not (0 <= since_own_home <= OWN_HOME_GRACE)`
5. `remote_ad`（Facebook 裡的 Meta 廣告）→ False
6. `0 <= since_ad_frame < AD_REDIRECT_GRACE` → False
7. 其餘：`not is_ad_redirect(package, since_own_action, user_touched)`

### 2. `GatedAdb` 記錄自己的動作
- 新增屬性 `last_action_at = 0.0`、`last_home_at = 0.0`（`time.monotonic()`）。
- `tap`、`swipe`、`keyevent` **真的送出時**更新 `last_action_at`；`keyevent("HOME")` 同時更新 `last_home_at`。
- 新增覆寫 `launch(package)`、`restart_app(package)`、`start_activity(component)`：呼叫原本的 adb，並更新 `last_action_at`（這三個不經過安全閘，照原樣放行）。
- 新增 `since_last_action() -> float`、`since_home() -> float`：還沒有動作時回傳 -1.0，否則回傳距今秒數。
- `tap` 改成回傳 bool：送出 True、被拒絕 False（`swipe` 也一樣）。原本沒有使用回傳值的呼叫端不用改。

### 3. `base.py` 新增（不改主流程）
- 類別屬性 `touch = None`（S18 的 TouchMonitor，由 cli 設定）、實例屬性 `_last_ad_frame_at = 0.0`。
- `def _since_own_action(self) -> float`：`getattr(self.adb, "since_last_action", None)`，沒有就回傳 -1.0。
- `def _user_touched_since_action(self) -> bool`：touch 存在且 `available` 時，回傳 `self.touch.touched_since(self.adb.last_action_at)`（用 getattr 保護）；否則 False。
- `def _is_launcher(self, package: str) -> bool`：package 在 `redirect.KNOWN_LAUNCHERS`，或 `classify_destination(package, self.package)` 的結果是桌面類（先用 `git grep -n "KNOWN_LAUNCHERS\|def classify_destination" -- reward_collector/redirect.py` 看回傳值，桌面與系統介面是什麼字串，照實際的寫）。S20 也會用這個方法判斷「停在桌面」。
- `def _is_users_app(self, package: str, activity: str = "") -> bool`：組好參數呼叫 `redirect_judge.is_users_app()`：
  - `is_launcher`：`self._is_launcher(package)`。
  - `is_settings`：package 為 `com.android.settings`。
  - `remote_ad`：`ad_rules.is_remote_ad_surface(package, activity)`。
  - `since_ad_frame`：`_last_ad_frame_at` 為 0 時給 -1.0。
- 在 `handle_ad()` 的迴圈裡，每次判斷畫面還是廣告時更新 `self._last_ad_frame_at = time.monotonic()`（找到迴圈內確認廣告仍在的位置，只加這一行）。
- 每次 `_is_users_app` 判斷結果記事件 `user_app_check`（package、result、since_action 取到小數 1 位、touched）。

### 4. `cli.py`
- `_cmd_run` 在建立 App 之前：建立 `TouchMonitor(adb, logger)` 並 `start()`（失敗也繼續收取，只是沒有觸控偵測，console 印 `觸控偵測無法使用，使用者操作手機時不會自動暫停`）。
- 每個 `app = app_cls(...)` 建立後設定 `app.touch = monitor`。
- 收取結束（含例外、停止）時在 finally 裡 `monitor.stop()`。

## 測試案例（tests/test_redirect_judge.py）
1. `is_ad_redirect`：Play 商店 since=30 → True；`com.whatsapp` since=3 → True；since=9 → False；since=-1 → False；`com.android.vending` 但 `user_touched=True` → False；空字串 → True。
2. `is_users_app`：
   - target 本身 → False；systemui → False
   - 有觸控的 `com.whatsapp` → True
   - `com.rewardadguard.app` 沒觸控 → False；有觸控 → True
   - 桌面 since_own_home=2 → False；since_own_home=-1 → True
   - Facebook remote_ad=True → False
   - since_ad_frame=3 的 `com.shopback` → False
   - `com.twitter.android` since_action=20、沒觸控、沒廣告 → True
3. `GatedAdb`：tap 被允許後 `since_last_action()` 介於 0 和 1 之間；被拒絕時 `last_action_at` 不變且回傳 False；`keyevent("HOME")` 後 `since_home()` >= 0；`launch()` 會更新 `last_action_at`。

## 完成條件
- 雲端測試全部通過（既有 316 個以上全部仍通過）。
- 提交訊息：`feat: redirect judge with own-action window and user-app check (S19)`
