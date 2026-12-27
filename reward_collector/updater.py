"""Cloud update for the portable EXE: GitHub latest release → verified zip →
files swapped in after this process exits → restarted.

User data in the portable folder (runtime\\, known_devices.json,
cashzine_state.json, control\\ ...) is never in the release zip, so the swap
leaves it alone.
"""
from __future__ import annotations

import hashlib
import json
import os
import re
import shutil
import subprocess
import sys
import urllib.request
import zipfile
from dataclasses import dataclass
from pathlib import Path
from typing import Callable

from . import __version__

REPO = "wahaha232/pc-reward-collector"
API_LATEST = f"https://api.github.com/repos/{REPO}/releases/latest"
EXE_NAME = "RewardCollector.exe"
ASSET_RE = re.compile(r"^RewardCollector-portable-v[\d.]+\.zip$")
USER_AGENT = f"RewardCollector/{__version__}"


class UpdateError(Exception):
    pass


@dataclass(frozen=True)
class Release:
    version: str
    url: str
    size: int
    sha256: str
    notes: str


def parse_version(text: str) -> tuple[int, ...]:
    numbers = re.findall(r"\d+", text.split("-", 1)[0])
    return tuple(int(n) for n in numbers)


def is_newer(remote: str, local: str = __version__) -> bool:
    return parse_version(remote) > parse_version(local)


def parse_release(data: dict) -> Release:
    if data.get("draft") or data.get("prerelease"):
        raise UpdateError("最新版不是正式版")
    asset = next((a for a in data.get("assets", []) if ASSET_RE.match(a.get("name", ""))), None)
    if asset is None:
        raise UpdateError("最新版沒有攜帶版 zip")
    digest = str(asset.get("digest") or "")
    if not digest.startswith("sha256:"):
        raise UpdateError("最新版沒有 SHA-256，無法驗證")
    return Release(
        version=str(data.get("tag_name", "")).lstrip("v"),
        url=str(asset["browser_download_url"]),
        size=int(asset.get("size", 0)),
        sha256=digest.split(":", 1)[1].lower(),
        notes=str(data.get("body") or ""),
    )


def _open(url: str, timeout: float):
    request = urllib.request.Request(url, headers={"User-Agent": USER_AGENT, "Accept": "application/vnd.github+json"})
    return urllib.request.urlopen(request, timeout=timeout)  # noqa: S310 - fixed https URLs


def check_latest(timeout: float = 15) -> Release:
    try:
        with _open(API_LATEST, timeout) as response:
            return parse_release(json.load(response))
    except UpdateError:
        raise
    except Exception as exc:  # noqa: BLE001 - network / JSON errors all mean "cannot check"
        raise UpdateError(f"無法檢查更新：{exc}") from exc


def download(release: Release, dest: Path, progress: Callable[[int, int], None] | None = None,
             timeout: float = 60) -> Path:
    """Download the zip and verify its size and SHA-256; a bad file is deleted."""
    if not release.url.startswith(f"https://github.com/{REPO}/releases/download/"):
        raise UpdateError(f"下載網址不是本專案的 Release：{release.url}")
    dest.mkdir(parents=True, exist_ok=True)
    path = dest / f"RewardCollector-portable-v{release.version}.zip"
    digest = hashlib.sha256()
    done = 0
    try:
        with _open(release.url, timeout) as response, path.open("wb") as out:
            while chunk := response.read(1 << 20):
                out.write(chunk)
                digest.update(chunk)
                done += len(chunk)
                if progress:
                    progress(done, release.size)
    except Exception as exc:  # noqa: BLE001
        path.unlink(missing_ok=True)
        raise UpdateError(f"下載失敗：{exc}") from exc
    if done != release.size or digest.hexdigest() != release.sha256:
        path.unlink(missing_ok=True)
        raise UpdateError("下載的檔案驗證失敗（大小或 SHA-256 不符），已刪除")
    return path


def extract(zip_path: Path, staging: Path) -> Path:
    """Unzip into a fresh staging folder; it must hold the EXE and _internal."""
    shutil.rmtree(staging, ignore_errors=True)
    staging.mkdir(parents=True)
    with zipfile.ZipFile(zip_path) as archive:
        for name in archive.namelist():
            target = (staging / name).resolve()
            if not target.is_relative_to(staging.resolve()):
                raise UpdateError(f"zip 內有不安全的路徑：{name}")
        archive.extractall(staging)
    if not (staging / EXE_NAME).is_file() or not (staging / "_internal").is_dir():
        raise UpdateError("zip 內容不是攜帶版（缺 RewardCollector.exe 或 _internal）")
    return staging


SWAP_PS1 = r"""param([int]$WaitPid, [string]$Staging, [string]$Install, [int]$Restart = 1)
$ErrorActionPreference = 'Stop'
$log = Join-Path $Install 'update.log'
function Log($m) { Add-Content -LiteralPath $log -Value ("{0:yyyy-MM-dd HH:mm:ss} {1}" -f (Get-Date), $m) -Encoding UTF8 }
$internal = Join-Path $Install '_internal'
$old = Join-Path (Split-Path -Parent $Staging) 'old'
$moved = $false
try {
    try { Wait-Process -Id $WaitPid -Timeout 120 -ErrorAction Stop } catch [Microsoft.PowerShell.Commands.ProcessCommandException] { }
    Start-Sleep -Milliseconds 500
    if (Test-Path -LiteralPath $old) { Remove-Item -LiteralPath $old -Recurse -Force }
    # Moved aside whole, not deleted: a locked file leaves the old version complete.
    for ($i = 0; -not $moved; $i++) {
        # The adb server started from our own folder outlives the app and locks
        # adb.exe: every update failed and was downloaded again (2026-12-27).
        Get-Process -Name adb -ErrorAction SilentlyContinue |
            Where-Object { $_.Path -and $_.Path.StartsWith("$internal\", 'OrdinalIgnoreCase') } |
            Stop-Process -Force -ErrorAction SilentlyContinue
        try { [IO.Directory]::Move($internal, $old); $moved = $true }  # Move-Item would move half
        catch { if ($i -ge 9) { throw }; Start-Sleep -Seconds 1 }
    }
    Get-ChildItem -LiteralPath $Staging -Force | ForEach-Object {
        Copy-Item -LiteralPath $_.FullName -Destination $Install -Recurse -Force
    }
    # Files older versions shipped but the new one no longer has.
    foreach ($name in @('UI.bat')) {
        if (-not (Test-Path -LiteralPath (Join-Path $Staging $name))) {
            Remove-Item -LiteralPath (Join-Path $Install $name) -Force -ErrorAction SilentlyContinue
        }
    }
    Log "updated from $Staging"
    Remove-Item -LiteralPath $old -Recurse -Force -ErrorAction SilentlyContinue
    Remove-Item -LiteralPath $Staging -Recurse -Force -ErrorAction SilentlyContinue
    $work = Split-Path -Parent $PSCommandPath
    Remove-Item -LiteralPath $PSCommandPath -Force -ErrorAction SilentlyContinue
    if (-not (Get-ChildItem -LiteralPath $work -Force)) { Remove-Item -LiteralPath $work -Force -ErrorAction SilentlyContinue }
} catch {
    $reason = "$_"
    Log ("update failed: " + $reason)
    if ($moved) {
        try {
            if (Test-Path -LiteralPath $internal) { Remove-Item -LiteralPath $internal -Recurse -Force }
            [IO.Directory]::Move($old, $internal)
        } catch { Log ("restore failed: " + $_) }
    }
    if ($Restart) {
        [void](New-Object -ComObject WScript.Shell).Popup("更新沒有完成，仍是原本的版本。`n`n$reason", 0, 'RewardCollector', 48)
    }
}
if ($Restart) { Start-Process -FilePath (Join-Path $Install 'RewardCollector.exe') -WorkingDirectory $Install }
"""


def install_dir() -> Path:
    return Path(sys.executable).resolve().parent


def can_self_update() -> bool:
    """Only the portable EXE in a writable folder can replace itself."""
    if not getattr(sys, "frozen", False):
        return False
    folder = install_dir()
    return (folder / "_internal").is_dir() and os.access(folder, os.W_OK)


def launch_swap(staging: Path, install: Path, wait_pid: int, restart: bool = True) -> subprocess.Popen:
    """Start a hidden PowerShell that swaps the files once wait_pid has exited."""
    script = staging.parent / "swap_update.ps1"
    script.write_text(SWAP_PS1, encoding="utf-8-sig")
    # DETACHED_PROCESS made powershell exit at once (no console); a hidden console works.
    flags = getattr(subprocess, "CREATE_NO_WINDOW", 0) | getattr(subprocess, "CREATE_NEW_PROCESS_GROUP", 0)
    return subprocess.Popen(
        [
            "powershell", "-NoProfile", "-ExecutionPolicy", "Bypass", "-WindowStyle", "Hidden",
            "-File", str(script), "-WaitPid", str(wait_pid), "-Staging", str(staging),
            "-Install", str(install), "-Restart", "1" if restart else "0",
        ],
        creationflags=flags,
        close_fds=True,
    )


def prepare_update(release: Release, progress: Callable[[int, int], None] | None = None) -> Path:
    """Download + verify + extract next to the install folder; returns staging."""
    work = install_dir() / "_update"
    zip_path = download(release, work, progress)
    try:
        return extract(zip_path, work / "new")
    finally:
        zip_path.unlink(missing_ok=True)
