# Obsidian Visualizer for Windows: a tray icon around the same local server and page.
#
#   Visualizer.ps1                 start the server if needed, open the window, sit in the tray
#   Visualizer.ps1 -NoWindow       tray only (used by Start at Login)
#   Visualizer.ps1 -SelfTest       start, check the page and a refresh, stop; exit code 0 = fine
#
# Works with Windows PowerShell 5.1 (on every Windows 10 and 11) and PowerShell 7.
# Keep this file plain ASCII: PowerShell 5.1 misreads other characters in scripts.
param(
    [switch]$NoWindow,
    [switch]$SelfTest,
    [string]$Config = "",
    [int]$Port = 0
)
$ErrorActionPreference = "Stop"
$Here = Split-Path -Parent $MyInvocation.MyCommand.Path
$Root = (Resolve-Path (Join-Path $Here "..\..")).Path
$Serve = Join-Path $Root "tools\serve.py"
if (-not $Config) { $Config = Join-Path $Root "config.json" }
$IconFile = Join-Path $Here "build\visualizer.ico"
$AppName = "Obsidian Visualizer"
$Utf8 = New-Object System.Text.UTF8Encoding($false)      # no byte-order mark: Python's json refuses one

# ---------- Python ----------
function Find-Python {
    # Returns @{ exe = python.exe; exew = pythonw.exe or python.exe } for a Python 3.8+, or $null.
    $tries = @(@("py", "-3"), @("python"), @("python3"))
    foreach ($t in $tries) {
        $cmd = Get-Command $t[0] -ErrorAction SilentlyContinue
        if (-not $cmd) { continue }
        $rest = @(); if ($t.Count -gt 1) { $rest = $t[1..($t.Count - 1)] }
        try {
            $out = & $t[0] @rest -c "import sys; print(sys.executable); print('%d.%d' % sys.version_info[:2])" 2>$null
        } catch { continue }
        if ($LASTEXITCODE -ne 0 -or -not $out -or $out.Count -lt 2) { continue }     # the Microsoft Store stub lands here
        $exe = "$($out[0])".Trim()
        $ver = [version]("$($out[1])".Trim())
        if ($ver -lt [version]"3.8" -or -not (Test-Path $exe)) { continue }
        $exew = Join-Path (Split-Path -Parent $exe) "pythonw.exe"
        if (-not (Test-Path $exew)) { $exew = $exe }
        return @{ exe = $exe; exew = $exew; version = "$ver" }
    }
    return $null
}

# ---------- settings ----------
function Read-Settings {
    if (Test-Path $Config) {
        try { return (Get-Content -Raw -Encoding UTF8 $Config | ConvertFrom-Json) } catch { return $null }
    }
    return $null
}
function Get-Port {
    if ($Port -gt 0) { return $Port }
    $s = Read-Settings
    if ($s -and $s.port) { return [int]$s.port }
    return 8765
}
function Get-DataDir {
    $s = Read-Settings
    if ($s -and $s.data_dir) {
        $d = "$($s.data_dir)"
        if ($d.StartsWith("~")) { $d = $env:USERPROFILE + $d.Substring(1) }
        return [System.IO.Path]::GetFullPath($d)
    }
    return (Join-Path $Root "data")
}
function Get-Url { return "http://127.0.0.1:$(Get-Port)/" }

function Initialize-Settings {
    # First run: ask which folder is the vault and write a minimal config.json. Everything else is edited in that file.
    if (Test-Path $Config) { return $true }
    Add-Type -AssemblyName System.Windows.Forms
    $dlg = New-Object System.Windows.Forms.FolderBrowserDialog
    $dlg.Description = "Choose your Obsidian vault folder (the one that contains .obsidian)."
    $dlg.ShowNewFolderButton = $false
    $docs = [Environment]::GetFolderPath("MyDocuments")
    if (Test-Path $docs) { $dlg.SelectedPath = $docs }
    if ($dlg.ShowDialog() -ne [System.Windows.Forms.DialogResult]::OK) { return $false }
    $json = (@{ vault = $dlg.SelectedPath } | ConvertTo-Json)
    [System.IO.File]::WriteAllText($Config, $json + "`r`n", $Utf8)
    return $true
}

# ---------- the server ----------
function Test-Server {
    try {
        $r = Invoke-WebRequest -Uri (Get-Url) -UseBasicParsing -TimeoutSec 3
        return ($r.StatusCode -eq 200 -and $r.Content -match "<title")
    } catch { return $false }
}
function Get-ServerProcesses {
    # Every python process running this folder's serve.py (after an in-page update the server restarts itself under a new id).
    $needle = $Serve.ToLower()
    return @(Get-CimInstance Win32_Process -Filter "Name like 'python%'" -ErrorAction SilentlyContinue |
        Where-Object { $_.CommandLine -and $_.CommandLine.ToLower().Contains($needle) })
}
function Start-Server($py, [bool]$visible) {
    if (Test-Server) { return $true }
    $argList = @("`"$Serve`"", "--config", "`"$Config`"", "--port", "$(Get-Port)")
    $exe = $py.exew; if ($visible) { $exe = $py.exe }
    Start-Process -FilePath $exe -ArgumentList $argList -WorkingDirectory $Root -WindowStyle Hidden | Out-Null
    for ($i = 0; $i -lt 240; $i++) {          # the first index of a big vault can take a while
        Start-Sleep -Milliseconds 500
        if (Test-Server) { return $true }
        if ($i -gt 10 -and @(Get-ServerProcesses).Count -eq 0) { return $false }     # it gave up (bad vault path, port taken)
    }
    return $false
}
function Stop-Server {
    foreach ($p in Get-ServerProcesses) {
        try { Stop-Process -Id $p.ProcessId -Force -ErrorAction SilentlyContinue } catch { }
    }
}
function Invoke-Refresh {
    # The server only answers its own page, so send the page's session cookie (kept next to the index).
    $tokFile = Join-Path (Get-DataDir) ".session"
    $tok = (Get-Content -Raw $tokFile).Trim()
    $session = New-Object Microsoft.PowerShell.Commands.WebRequestSession
    $session.Cookies.Add((New-Object System.Net.Cookie("lov", $tok, "/", "127.0.0.1")))
    $r = Invoke-WebRequest -Uri ((Get-Url) + "api/refresh") -Method Post -Headers @{ "X-LOV" = "1" } `
        -WebSession $session -UseBasicParsing -TimeoutSec 600
    return ($r.Content | ConvertFrom-Json)
}
function Get-LastSyncError {
    $log = Join-Path (Get-DataDir) "last_sync.log"
    if (Test-Path $log) { return (Get-Content -Raw $log).Trim() }
    return "The server did not start. Run this in a terminal to see why:`r`n  python tools\serve.py"
}

# ---------- the window ----------
function Open-Window {
    # A browser window without tabs or address bar when Edge or Chrome is there; the default browser otherwise.
    $url = Get-Url
    $candidates = @(
        (Join-Path ${env:ProgramFiles(x86)} "Microsoft\Edge\Application\msedge.exe"),
        (Join-Path $env:ProgramFiles "Microsoft\Edge\Application\msedge.exe"),
        (Join-Path $env:ProgramFiles "Google\Chrome\Application\chrome.exe"),
        (Join-Path ${env:ProgramFiles(x86)} "Google\Chrome\Application\chrome.exe"),
        (Join-Path $env:LOCALAPPDATA "Google\Chrome\Application\chrome.exe")
    )
    foreach ($c in $candidates) {
        if ($c -and (Test-Path $c)) { Start-Process -FilePath $c -ArgumentList "--app=$url"; return }
    }
    Start-Process $url
}

# ---------- shortcuts ----------
function Get-StartupLink { return (Join-Path ([Environment]::GetFolderPath("Startup")) "$AppName.lnk") }
function New-Link([string]$path, [string]$extraArgs) {
    $ps = Join-Path $env:SystemRoot "System32\WindowsPowerShell\v1.0\powershell.exe"
    $sh = New-Object -ComObject WScript.Shell
    $lnk = $sh.CreateShortcut($path)
    $lnk.TargetPath = $ps
    $lnk.Arguments = "-NoProfile -ExecutionPolicy Bypass -WindowStyle Hidden -File `"$(Join-Path $Here 'Visualizer.ps1')`" $extraArgs".Trim()
    $lnk.WorkingDirectory = $Root
    $lnk.WindowStyle = 7                       # start minimised, so the console only flickers
    $lnk.Description = "${AppName}: your notes as a map"
    if (Test-Path $IconFile) { $lnk.IconLocation = "$IconFile,0" }
    $lnk.Save()
}
function Set-StartAtLogin([bool]$on) {
    $p = Get-StartupLink
    if ($on) { New-Link $p "-NoWindow" } elseif (Test-Path $p) { Remove-Item $p -Force }
}

# ---------- self test (used by the automated tests; shows nothing) ----------
if ($SelfTest) {
    $fail = { param($m) Write-Host "FAIL  $m"; Stop-Server; exit 1 }
    $py = Find-Python
    if (-not $py) { & $fail "no Python 3.8+ found" }
    Write-Host "ok    found Python $($py.version) at $($py.exe)"
    if (-not (Test-Path $Config)) { & $fail "no settings file at $Config" }
    if (-not (Start-Server $py $true)) { & $fail ("server did not start: " + (Get-LastSyncError)) }
    Write-Host "ok    server answers at $(Get-Url)"
    if (@(Get-ServerProcesses).Count -lt 1) { & $fail "could not find the server process" }
    Write-Host "ok    server process found"
    $r = Invoke-Refresh
    if (-not $r.ok) { & $fail "refresh failed: $($r.msg)" }
    Write-Host "ok    refresh through the tray route"
    $tmpLink = Join-Path ([System.IO.Path]::GetTempPath()) "lov-selftest.lnk"
    New-Link $tmpLink "-NoWindow"
    if (-not (Test-Path $tmpLink)) { & $fail "shortcut was not written" }
    Remove-Item $tmpLink -Force
    Write-Host "ok    shortcut written"
    Stop-Server
    Start-Sleep -Milliseconds 800
    if (Test-Server) { & $fail "server still answers after Quit" }
    Write-Host "ok    server stopped"
    Write-Host "All Windows checks passed."
    exit 0
}

# ---------- the tray app ----------
Add-Type -AssemblyName System.Windows.Forms
Add-Type -AssemblyName System.Drawing
[System.Windows.Forms.Application]::EnableVisualStyles()

function Show-Message([string]$text, [string]$kind = "Information") {
    [System.Windows.Forms.MessageBox]::Show($text, $AppName, "OK", $kind) | Out-Null
}

# One tray icon per login: a second start only opens the window.
$created = $false
$mutex = New-Object System.Threading.Mutex($true, "Local\LakaoObsidianVisualizerTray", [ref]$created)
if (-not $created) {
    if (-not $NoWindow -and (Test-Server)) { Open-Window }
    exit 0
}

$py = Find-Python
if (-not $py) {
    Show-Message "Python 3.8 or newer is needed and was not found.`r`n`r`nInstall it from python.org (tick 'Add python.exe to PATH'), then start $AppName again." "Warning"
    exit 1
}
if (-not (Initialize-Settings)) { exit 0 }

$tray = New-Object System.Windows.Forms.NotifyIcon
if (Test-Path $IconFile) { $tray.Icon = New-Object System.Drawing.Icon($IconFile) } else { $tray.Icon = [System.Drawing.SystemIcons]::Application }
$tray.Text = "$AppName (starting)"
$tray.Visible = $true

$menu = New-Object System.Windows.Forms.ContextMenuStrip
$miOpen = $menu.Items.Add("Open")
$miRefresh = $menu.Items.Add("Refresh Now")
[void]$menu.Items.Add("-")
$miLogin = $menu.Items.Add("Start at Login")
$miSettings = $menu.Items.Add("Edit Settings (config.json)")
[void]$menu.Items.Add("-")
$miQuit = $menu.Items.Add("Quit")
$miLogin.Checked = (Test-Path (Get-StartupLink))
$tray.ContextMenuStrip = $menu

$openNow = {
    if (Test-Server) { Open-Window }
    elseif (Start-Server $py $false) { $tray.Text = $AppName; Open-Window }
    else { Show-Message ("The visualizer could not start.`r`n`r`n" + (Get-LastSyncError)) "Warning" }
}
$miOpen.add_Click($openNow)
$tray.add_MouseClick({ param($s, $e) if ($e.Button -eq [System.Windows.Forms.MouseButtons]::Left) { & $openNow } })
$miRefresh.add_Click({
    try {
        $r = Invoke-Refresh
        if ($r.ok) { $tray.ShowBalloonTip(3000, $AppName, "Notes read again at $($r.at).", "Info") }
        else { Show-Message ("Reading the notes failed.`r`n`r`n" + $r.msg) "Warning" }
    } catch { Show-Message ("Refresh did not work: " + $_.Exception.Message) "Warning" }
})
$miLogin.add_Click({
    try { Set-StartAtLogin (-not $miLogin.Checked); $miLogin.Checked = (Test-Path (Get-StartupLink)) }
    catch { Show-Message ("Could not change Start at Login: " + $_.Exception.Message) "Warning" }
})
$miSettings.add_Click({ Start-Process notepad.exe -ArgumentList "`"$Config`"" })
$miQuit.add_Click({
    $tray.Visible = $false
    Stop-Server
    [System.Windows.Forms.Application]::Exit()
})

# Keep the server alive: if it stops (crash, sleep, an update that did not come back), start it again.
$watch = New-Object System.Windows.Forms.Timer
$watch.Interval = 60000
$watch.add_Tick({
    if (-not (Test-Server)) {
        $tray.Text = "$AppName (restarting)"
        if (Start-Server $py $false) { $tray.Text = $AppName }
    }
})

if (Start-Server $py $false) {
    $tray.Text = $AppName
    if (-not $NoWindow) { Open-Window }
} else {
    $tray.Text = "$AppName (not running)"
    Show-Message ("The visualizer could not start.`r`n`r`n" + (Get-LastSyncError) + "`r`n`r`nFix the settings (tray icon > Edit Settings), then choose Open.") "Warning"
}
$watch.Start()
[System.Windows.Forms.Application]::Run()
$tray.Dispose()
$mutex.ReleaseMutex()
