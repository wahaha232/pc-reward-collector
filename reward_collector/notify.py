from __future__ import annotations

import platform
import shutil
import subprocess
from pathlib import Path

from .adb import CREATE_NO_WINDOW
from .paths import resource_root

TOAST_SCRIPT = resource_root() / "scripts" / "toast.ps1"


def notify(title: str, message: str, timeout: float = 10) -> bool:
    """Show a Windows toast. The console line is the fallback on non-Windows hosts."""
    print(f"[通知] {title}: {message}", flush=True)
    if platform.system() != "Windows" or not TOAST_SCRIPT.exists():
        return False
    powershell = shutil.which("powershell") or shutil.which("powershell.exe")
    if not powershell:
        return False
    try:
        proc = subprocess.run(
            [
                powershell,
                "-NoLogo",
                "-NoProfile",
                "-NonInteractive",
                "-ExecutionPolicy",
                "Bypass",
                "-File",
                str(TOAST_SCRIPT),
                "-Title",
                title,
                "-Message",
                message,
            ],
            capture_output=True,
            timeout=timeout,
            creationflags=CREATE_NO_WINDOW,
        )
    except (OSError, subprocess.TimeoutExpired) as exc:
        print(f"[通知] Windows 通知失敗：{exc}", flush=True)
        return False
    if proc.returncode != 0:
        stderr = proc.stderr.decode("utf-8", errors="replace").strip()
        print(f"[通知] Windows 通知失敗：{stderr or proc.returncode}", flush=True)
        return False
    return True
