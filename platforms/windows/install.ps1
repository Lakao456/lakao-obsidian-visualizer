# Installs the Windows shortcuts for Obsidian Visualizer. Nothing is copied: the shortcuts point at this folder,
# so keep the repository where it is (updates arrive through the page's "Update available" button).
#
#   install.ps1                    Start Menu shortcut, and the icon
#   install.ps1 -Desktop           also a Desktop shortcut
#   install.ps1 -StartAtLogin      also start in the tray when you log in
#   install.ps1 -Uninstall         remove every shortcut this script made (settings and index stay)
#
# Plain ASCII only (Windows PowerShell 5.1).
param([switch]$Desktop, [switch]$StartAtLogin, [switch]$Uninstall, [switch]$Quiet)
$ErrorActionPreference = "Stop"
$Here = Split-Path -Parent $MyInvocation.MyCommand.Path
$Root = (Resolve-Path (Join-Path $Here "..\..")).Path
$AppName = "Obsidian Visualizer"
$IconFile = Join-Path $Here "build\visualizer.ico"
$links = @{
    menu    = Join-Path ([Environment]::GetFolderPath("Programs")) "$AppName.lnk"
    desktop = Join-Path ([Environment]::GetFolderPath("DesktopDirectory")) "$AppName.lnk"
    startup = Join-Path ([Environment]::GetFolderPath("Startup")) "$AppName.lnk"
}
function Say($m) { if (-not $Quiet) { Write-Host $m } }

if ($Uninstall) {
    foreach ($p in $links.Values) { if (Test-Path $p) { Remove-Item $p -Force; Say "Removed $p" } }
    Say "Shortcuts removed. Your settings (config.json) and index (data\) are untouched."
    exit 0
}

# Python 3.8+ (the Microsoft Store placeholder named python.exe does not count)
$py = $null
foreach ($t in @(@("py", "-3"), @("python"), @("python3"))) {
    if (-not (Get-Command $t[0] -ErrorAction SilentlyContinue)) { continue }
    $rest = @(); if ($t.Count -gt 1) { $rest = $t[1..($t.Count - 1)] }
    try { $out = & $t[0] @rest -c "import sys; print(sys.executable); print('%d.%d' % sys.version_info[:2])" 2>$null } catch { continue }
    if ($LASTEXITCODE -eq 0 -and $out -and $out.Count -ge 2 -and ([version]"$($out[1])".Trim() -ge [version]"3.8")) { $py = "$($out[0])".Trim(); break }
}
if (-not $py) {
    Write-Host "Python 3.8 or newer was not found. Install it from https://www.python.org/downloads/ (tick 'Add python.exe to PATH'), then run this again."
    exit 1
}
Say "Python: $py"

# The icon is drawn by a small script, so no binary file has to live in the repository.
New-Item -ItemType Directory -Force -Path (Join-Path $Here "build") | Out-Null
& $py (Join-Path $Here "make_icon.py") $IconFile
if ($LASTEXITCODE -ne 0 -or -not (Test-Path $IconFile)) { Say "Could not draw the icon; the shortcuts will use a standard one." }

function New-Link([string]$path, [string]$extraArgs) {
    $ps = Join-Path $env:SystemRoot "System32\WindowsPowerShell\v1.0\powershell.exe"
    $sh = New-Object -ComObject WScript.Shell
    $lnk = $sh.CreateShortcut($path)
    $lnk.TargetPath = $ps
    $lnk.Arguments = "-NoProfile -ExecutionPolicy Bypass -WindowStyle Hidden -File `"$(Join-Path $Here 'Visualizer.ps1')`" $extraArgs".Trim()
    $lnk.WorkingDirectory = $Root
    $lnk.WindowStyle = 7
    $lnk.Description = "${AppName}: your notes as a map"
    if (Test-Path $IconFile) { $lnk.IconLocation = "$IconFile,0" }
    $lnk.Save()
    Say "Shortcut: $path"
}
New-Link $links.menu ""
if ($Desktop) { New-Link $links.desktop "" }
if ($StartAtLogin) { New-Link $links.startup "-NoWindow" }

Say ""
Say "Done. Open '$AppName' from the Start menu. A tray icon appears near the clock:"
Say "left-click opens the window, right-click has Refresh Now, Start at Login and Quit."
