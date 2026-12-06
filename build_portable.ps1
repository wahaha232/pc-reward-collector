param(
    [string]$Python = "python",
    [string]$PlatformTools = ""
)

$ErrorActionPreference = "Stop"
Set-Location -LiteralPath $PSScriptRoot

if (-not $PlatformTools) {
    if ($env:ANDROID_HOME) {
        $PlatformTools = Join-Path $env:ANDROID_HOME "platform-tools"
    }
    elseif (Test-Path "D:\AndroidSDK\platform-tools") {
        $PlatformTools = "D:\AndroidSDK\platform-tools"
    }
}
if (-not $PlatformTools -or -not (Test-Path (Join-Path $PlatformTools "adb.exe"))) {
    throw "platform-tools not found. Set ANDROID_HOME or pass -PlatformTools."
}

$adbBin = Join-Path $PSScriptRoot "build\platform-tools"
New-Item -ItemType Directory -Force -Path $adbBin | Out-Null
$adbFiles = @("adb.exe", "AdbWinApi.dll")
if (Test-Path (Join-Path $PlatformTools "AdbWinUsbApi.dll")) {
    $adbFiles += "AdbWinUsbApi.dll"
}
foreach ($name in $adbFiles) {
    Copy-Item -LiteralPath (Join-Path $PlatformTools $name) -Destination (Join-Path $adbBin $name) -Force
}

& $Python -m PyInstaller `
    --noconfirm `
    --clean `
    --onedir `
    --windowed `
    --name RewardCollector `
    --icon "$PSScriptRoot\reward_collector\assets\icon\app.ico" `
    --paths $PSScriptRoot `
    --collect-submodules reward_collector `
    --hidden-import PIL.Image `
    --hidden-import PIL.ImageOps `
    --hidden-import PIL.ImageTk `
    --hidden-import cv2 `
    --hidden-import numpy `
    --hidden-import tkinter `
    --hidden-import sv_ttk `
    --collect-data sv_ttk `
    --add-data "$PSScriptRoot\scripts;scripts" `
    --add-data "$PSScriptRoot\reward_collector\assets;reward_collector\assets" `
    --add-data "$adbBin;platform-tools" `
    (Join-Path $PSScriptRoot "portable_entry.py")

if ($LASTEXITCODE -ne 0) {
    throw "PyInstaller failed with exit code $LASTEXITCODE"
}

$dist = Join-Path $PSScriptRoot "dist\RewardCollector"
Copy-Item -LiteralPath (Join-Path $PSScriptRoot "run_portable.bat") -Destination (Join-Path $dist "run.bat") -Force
Copy-Item -LiteralPath (Join-Path $PSScriptRoot "UI_portable.bat") -Destination (Join-Path $dist "UI.bat") -Force
Copy-Item -LiteralPath (Join-Path $PSScriptRoot "README.md") -Destination (Join-Path $dist "README.md") -Force
Copy-Item -LiteralPath (Join-Path $PSScriptRoot "THIRD_PARTY_NOTICES.md") -Destination (Join-Path $dist "THIRD_PARTY_NOTICES.md") -Force

$zip = Join-Path $PSScriptRoot "dist\RewardCollector-portable.zip"
if (Test-Path $zip) {
    Remove-Item -LiteralPath $zip -Force
}
Compress-Archive -Path (Join-Path $dist "*") -DestinationPath $zip

Write-Output "Portable build: $dist"
Write-Output "Zip: $zip"
