# PC 版補齊手機版：進度

## 目前階段
S19（狀態：進行中）

## 本階段範圍
- [x] 分析現有用程式碼架構
- [ ] 實作 S19 補齊功能
- [ ] 寫測試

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
- tests/test_redirect_judge.py（新增）：
  - IsAdRedirectTest 7 個、IsUsersAppTest 8 個、GatedAdbTimestampTest 6 個
  - 修正 test_remote_ad_is_not_users_app：移除 user_touched=True，與 spec 規則順序一致（user_touched 規則先於 remote_ad 規則）

## 驗證
- 本地不可執行 python/pytest；待 GitHub Actions 驗證

## 下一步
- base.py：
  - class attr touch = None；_handle_ad 中 ad 確認時更新 self._last_ad_frame_at = time.monotonic()
  - 新增 _is_launcher / _is_users_app 方法（user_app_check 事件）
- cli.py _cmd_run：啟動/停止 TouchMonitor 並傳給各 App
- CI 通過後完成 (S19) 最終 commit

## 已改／新增檔案
- reward_collector/redirect_judge.py — 新增
- reward_collector/action_gate.py — GatedAdb 計時
- tests/test_redirect_judge.py — 新增
- docs/reports/kilo-local-pc-parity_progress.md — 進度檔

## 最後推送
（待 push）

## 雲端測試
（待 push 後驗證）