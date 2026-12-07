# PC 版補齊手機版：進度

## 目前階段
S19（狀態：完成，CI 通過 347/347）

## 本階段範圍
- [x] 分析現有用程式碼架構
- [x] 實作 S19 補齊功能
- [x] 寫測試

## 做到一半
- 已讀取 S19 規格（docs/kilo-local-pc-parity/S19_導流判斷與使用者App判斷.md）與 00_共同規則.md
- redirect_judge.py（新增）：
  - OWN_ACTION_WINDOW=8.0 / AD_REDIRECT_GRACE=10.0 / OWN_HOME_GRACE=5.0
  - GUARD_PACKAGE / SHADE_PACKAGE / STORE_OR_BROWSER
  - is_ad_redirect(package, since_own_action, user_touched)
  - is_users_app(...) 依 spec 順序判斷（target/systemui → False；user_touched → True；guard → False；launcher/settings → not (0<=since_own_home<=OWN_HOME_GRACE)；remote_ad → False；0<=since_ad_frame<AD_REDIRECT_GRACE → False；其餘 not is_ad_redirect）
- action_gate.py：
  - GatedAdb 新增 last_action_at / last_home_at（init 0.0）
  - tap / swipe 回傳 bool，只在真正送出時更新 last_action_at
  - keyevent 送出時更新 last_action_at（HOME 也更新 last_home_at）
  - launch / restart_app / start_activity 覆寫並記錄 last_action_at
  - since_last_action() / since_home()
- base.py：
  - class attr touch = None；__init__ 中 self._last_ad_frame_at = 0.0
  - handle_ad 迴圈中 _looks_like_ad 時更新 self._last_ad_frame_at = time.monotonic()
  - _since_own_action()（getattr 保護，沒有回傳 -1.0）
  - _user_touched_since_action()（touch 存在且 available 時 touched_since(adb.last_action_at)）
  - _is_launcher()（KNOWN_LAUNCHERS 或 classify_destination == "SYSTEM"）
  - _is_users_app()（組參數呼叫 is_users_app；is_settings=com.android.settings；remote_ad=is_remote_ad_surface；since_ad_frame 為 0 時 -1.0；記 user_app_check 事件）
- cli.py _cmd_run：
  - 建立 TouchMonitor(adb, logger) 並 start()（失敗也繼續，印「觸控偵測無法使用，使用者操作手機時不會自動暫停」）
  - 每個 app 建立後 app.touch = monitor
  - finally 中 monitor.stop()
- tests/test_redirect_judge.py（新增）：
  - IsAdRedirectTest 7 個、IsUsersAppTest 8 個、GatedAdbTimestampTest 6 個
  - 修正 test_remote_ad_is_not_users_app：移除 user_touched=True，與 spec 規則順序一致（user_touched 規則先於 remote_ad 規則）

## 驗證
- 本地不可執行 python/pytest；已於 GitHub Actions 驗證
- 已逐行對照 S19 規格驗證：is_users_app 簽ature、GatedAdb 計時、base.py 接線、cli.py TouchMonitor 啟停（TouchMonitor.__init__(adb, logger) 簽ature 相符）

## 下一步
- (完成) 最終 commit c0246e0 已 push；進度檔已標「完成」

## 已改／新增檔案
- reward_collector/redirect_judge.py — 新增
- reward_collector/action_gate.py — GatedAdb 計時
- reward_collector/apps/base.py — touch / _last_ad_frame_at / _is_users_app 等方法
- reward_collector/cli.py — TouchMonitor 啟停
- tests/test_redirect_judge.py — 新增
- docs/reports/kilo-local-pc-parity_progress.md — 進度檔

## 最後推送
- c0246e0 wip-S19: fix FakeRawAdb.restarts init (CI failure) → feat/pc-parity

## 雲端測試
- CI run 47860913839 (commit c0246e0)：Ran 347 tests in 88.922s → OK（全通過）
