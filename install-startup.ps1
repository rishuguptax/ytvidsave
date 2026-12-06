# YTVidSave - add to Windows 11 startup
#
# This script creates a shortcut in your Windows "Startup" folder so that
# YTVidSave starts automatically every time you sign in.
#
# HOW TO RUN:
#   1. Right-click this file -> "Run with PowerShell"
#      (if that option is missing, open PowerShell and run:
#       powershell -ExecutionPolicy Bypass -File .\install-startup.ps1)
#
# TO REMOVE the auto-start later:
#   Press Win+R, type "shell:startup", press Enter,
#   and delete the "YTVidSave.lnk" shortcut.

$ErrorActionPreference = 'Stop'

$projectDir = $PSScriptRoot
$startBat = Join-Path $projectDir "start.bat"

if (-not (Test-Path $startBat)) {
    Write-Host "[ERROR] start.bat was not found next to this script." -ForegroundColor Red
    exit 1
}

$startupFolder = [Environment]::GetFolderPath('Startup')
$shortcutPath = Join-Path $startupFolder "YTVidSave.lnk"

$ws = New-Object -ComObject WScript.Shell
$shortcut = $ws.CreateShortcut($shortcutPath)
$shortcut.TargetPath = $startBat
$shortcut.WorkingDirectory = $projectDir
$shortcut.Description = "Start YTVidSave at Windows startup"
$shortcut.WindowStyle = 7  # minimized
$shortcut.Save()

Write-Host ""
Write-Host "Done! YTVidSave will now start automatically when you sign in to Windows." -ForegroundColor Green
Write-Host "Shortcut created at: $shortcutPath"
Write-Host ""
Write-Host "To remove it later: press Win+R, type 'shell:startup' and delete the shortcut."
