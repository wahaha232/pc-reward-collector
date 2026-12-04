# 第 15 階段：run --telegram

先讀共同規則：`git show origin/main:docs/kilo-local-pc-sync/00_共同規則.md`

## 背景

`run` 加 `--telegram`：結束後寫 report.md 並傳 Telegram（找不到腳本只寫檔）。

## 開始

```
git fetch origin
git checkout -B kilo-pc-s15 origin/feat/pc-sync-phone
git log --oneline -3
```

最新提交訊息應該含 `(S14)`（或 `(S14-fix)`）。沒有就停下來回報，不要自己補做前一階段。

## 步驟 1：修改 `reward_collector/cli.py`（5 處）

每一處：先執行「定位」那行的 `git grep` 找行號，再用 `sed -n` 讀附近 ±25 行，把「原本」整段換成「改成」（縮排要完全一樣）。

### 1-1

定位：`git grep -n -F 'import argparse' -- reward_collector/cli.py`

原本：

```python

import argparse
import re
import sys
import time
import traceback
```

改成：

```python

import argparse
import re
import subprocess
import sys
import time
import traceback
```

### 1-2

定位：`git grep -n -F 'from .paths import app_root, known_devices_path, runtime_root' -- reward_collector/cli.py`

原本：

```python
from .paths import app_root, known_devices_path, runtime_root
from .reconnect import make_reconnect_handler
from .redirect import register_device_system_packages
from .runlog import RunLog, prune_old_runs
```

改成：

```python
from .paths import app_root, known_devices_path, runtime_root
from .reconnect import make_reconnect_handler
from .redirect import register_device_system_packages
from .report import send_telegram, write_report
from .runlog import RunLog, prune_old_runs
```

### 1-3

定位：`git grep -n -F 'control.close()' -- reward_collector/cli.py`

原本：

```python
    finally:
        control.close()
        # Written even on Ctrl+C or an unexpected error, so the run is never lost.
        logger.summary(
            {
                "mode": "dry-run" if args.dry_run else "run",
                "device": device.serial,
                "apps": results,
                "stopped": stopped,
                "interrupted": interrupted,
                "stop_after": stop_after,
                "total_rewards": total_rewards,
            }
        )
    if not stopped:
        notify_no_rewards(results, bool(args.dry_run), bool(getattr(args, "no_notify", False)))
    failed = [item for item in results if item.get("errors")]
```

改成：

```python
    finally:
        control.close()
        # Written even on Ctrl+C or an unexpected error, so the run is never lost.
        summary_payload = {
            "mode": "dry-run" if args.dry_run else "run",
            "device": device.serial,
            "apps": results,
            "stopped": stopped,
            "interrupted": interrupted,
            "stop_after": stop_after,
            "total_rewards": total_rewards,
        }
        logger.summary(summary_payload)
        if getattr(args, "telegram", False):
            send_run_report(logger, summary_payload)
    if not stopped:
        notify_no_rewards(results, bool(args.dry_run), bool(getattr(args, "no_notify", False)))
    failed = [item for item in results if item.get("errors")]
```

### 1-4

定位：`git grep -n -F 'return count' -- reward_collector/cli.py`

原本：

```python
    return count


def notify_no_rewards(results: list[dict], dry_run: bool, no_notify: bool) -> None:
    if dry_run or no_notify or not results:
        return
```

改成：

```python
    return count


def send_run_report(logger, summary: dict) -> int:
    """Write <run>/report.md (this run + today's totals) and send it to Telegram."""
    root = getattr(logger, "root", None)
    if root is None:
        return 127
    try:
        report = write_report(summary, Path(root))
        code = send_telegram(report)
    except (OSError, subprocess.SubprocessError) as exc:
        print(f"[Telegram] 傳送失敗：{exc!r}", flush=True)
        logger.event("telegram_error", error=repr(exc))
        return 1
    if code == 0:
        print(f"[Telegram] 已傳送執行結果：{report}", flush=True)
    elif code == 127:
        print("[Telegram] 找不到 send_report.ps1（可用環境變數 RC_TELEGRAM_SCRIPT 指定），只寫入 report.md", flush=True)
    else:
        print(f"[Telegram] 傳送失敗，結束碼 {code}；報告在 {report}", flush=True)
    logger.event("telegram", exit_code=code, report=str(report))
    return code


def notify_no_rewards(results: list[dict], dry_run: bool, no_notify: bool) -> None:
    if dry_run or no_notify or not results:
        return
```

### 1-5

定位：`git grep -n -F 'run.add_argument("--dry-run", action="store_true", help="只顯示第一個可點擊目標，不真的點擊")' -- reward_collector/cli.py`

原本：

```python
    )
    run.add_argument("--dry-run", action="store_true", help="只顯示第一個可點擊目標，不真的點擊")
    run.add_argument("--no-notify", action="store_true", help="沒有獎勵時不要跳出 Windows 通知")
    run.add_argument(
        "--no-controls",
        action="store_true",
```

改成：

```python
    )
    run.add_argument("--dry-run", action="store_true", help="只顯示第一個可點擊目標，不真的點擊")
    run.add_argument("--no-notify", action="store_true", help="沒有獎勵時不要跳出 Windows 通知")
    run.add_argument("--telegram", action="store_true", help="結束後把執行結果（含今天累計）傳到 Telegram")
    run.add_argument(
        "--no-controls",
        action="store_true",
```

## 步驟 2：新增檔案 `tests/test_cli_telegram.py`

建立這個檔案，內容完全照抄：

```python
"""run --telegram: write report.md and hand it to send_report.ps1."""
from __future__ import annotations

import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch

from reward_collector import cli


class CliTelegramTest(unittest.TestCase):
    def test_flag_is_parsed(self):
        parser_args = ["run", "--apps", "bitwalk", "--telegram"]
        with patch.object(cli, "cmd_run", return_value=0) as run:
            cli.main(parser_args)
        self.assertTrue(run.call_args[0][0].telegram)

    def test_send_run_report(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp) / "run_20261204_080000"
            root.mkdir()
            events = []
            logger = SimpleNamespace(root=root, event=lambda name, **k: events.append((name, k)))
            summary = {"device": "x", "apps": [], "total_rewards": 0, "mode": "run"}
            with patch.object(cli, "send_telegram", return_value=0) as send:
                code = cli.send_run_report(logger, summary)
            self.assertEqual(code, 0)
            self.assertTrue((root / "report.md").is_file())
            self.assertEqual(send.call_args[0][0], root / "report.md")
            self.assertEqual(events[0][0], "telegram")

    def test_logger_without_root(self):
        self.assertEqual(cli.send_run_report(SimpleNamespace(event=lambda *a, **k: None), {}), 127)


if __name__ == "__main__":
    unittest.main()
```

## 自我檢查

```
git status --short
git diff --stat
```

只應該改到／新增這些檔案：`reward_collector/cli.py`、`tests/test_cli_telegram.py`。多了別的檔案就還原（`git checkout -- <檔案>`）。

## 結束：提交、推送、等雲端測試

```
git add "reward_collector/cli.py" "tests/test_cli_telegram.py"
git commit -m "feat(cli): run --telegram (S15)"
git push origin HEAD:feat/pc-sync-phone
gh run list --branch feat/pc-sync-phone -L 1
gh run watch <上一行的 run-id> --exit-status
```

確認 `gh run list` 那一筆的標題是剛剛的提交（不是就等 1 分鐘再 list 一次）。`gh run watch` 只執行一次。

### 測試失敗時

```
gh run view <run-id> --log-failed | grep -n "FAIL\|ERROR\|Error\|assert" | head -40
```

只看失敗測試的檔名、行號與訊息，用 `sed -n` 讀那附近 ±15 行，對照本階段的「改成」找出抄錯的地方修正。修正提交訊息用 `fix: <原因> (S15-fix)`，再推送、再 watch。**最多修 3 次**；還失敗就在回報寫出錯誤訊息後停止。

雲端測試通過後回報「第 15 階段完成」，停止。
