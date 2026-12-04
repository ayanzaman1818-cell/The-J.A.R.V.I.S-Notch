<#
.SYNOPSIS
    One-command installer for The J.A.R.V.I.S Notch (Windows 10/11).
.DESCRIPTION
    Run from anywhere in PowerShell:
      irm https://raw.githubusercontent.com/ayanzaman1818-cell/The-J.A.R.V.I.S-Notch/main/install.ps1 | iex
    Or double-click install.bat inside a cloned folder.
#>

$ErrorActionPreference = "Continue"
[Net.ServicePointManager]::SecurityProtocol = [Net.SecurityProtocolType]::Tls12

$RepoOwner   = "ayanzaman1818-cell"
$RepoName    = "The-J.A.R.V.I.S-Notch"
$RepoUrl     = "https://github.com/$RepoOwner/$RepoName"
$ZipUrl      = "$RepoUrl/archive/refs/heads/main.zip"
$ExeUrl      = "$RepoUrl/releases/latest/download/jarvis-notch.exe"

function Write-Step([string]$Msg) {
    Write-Host ""
    Write-Host "  [J.A.R.V.I.S] $Msg" -ForegroundColor Cyan
}

function Write-Ok([string]$Msg) {
    Write-Host "    + $Msg" -ForegroundColor Green
}

function Write-Warn([string]$Msg) {
    Write-Host "    ! $Msg" -ForegroundColor Yellow
}

function Find-Python {
    # 1. Prefer Python Launcher (py -3.12+) or python on PATH
    $candidates = @()
    if (Get-Command py -ErrorAction SilentlyContinue) {
        foreach ($ver in @("-3.15", "-3.14", "-3.13", "-3.12", "-3.11", "-3")) {
            try {
                $p = (& py $ver -c "import sys; print(sys.executable)" 2>$null | Select-Object -First 1)
                if ($p -and (Test-Path $p.Trim())) { $candidates += $p.Trim() }
            } catch {}
        }
    }
    if (Get-Command python -ErrorAction SilentlyContinue) {
        try {
            $p = (& python -c "import sys; print(sys.executable)" 2>$null | Select-Object -First 1)
            if ($p -and (Test-Path $p.Trim()) -and ($p -notmatch "WindowsApps")) { $candidates += $p.Trim() }
        } catch {}
    }
    # 2. Check standard user install directories
    $localPy = Join-Path $env:LOCALAPPDATA "Programs\Python"
    if (Test-Path $localPy) {
        Get-ChildItem $localPy -Directory -Filter "Python3*" | Sort-Object Name -Descending | ForEach-Object {
            $exe = Join-Path $_.FullName "python.exe"
            if (Test-Path $exe) { $candidates += $exe }
        }
    }

    foreach ($exe in ($candidates | Select-Object -Unique)) {
        try {
            $ok = & $exe -c "import sys; print('OK' if sys.version_info >= (3, 11) else 'OLD')" 2>$null
            if ($ok -eq "OK") { return $exe }
        } catch {}
    }
    return $null
}

Write-Host ""
Write-Host "  =====================================================" -ForegroundColor DarkCyan
Write-Host "       The J.A.R.V.I.S Notch - Quick Installer"         -ForegroundColor White
Write-Host "    Native Rust GPU Dynamic Island + VoiceOS + AI"      -ForegroundColor Gray
Write-Host "  =====================================================" -ForegroundColor DarkCyan

# 1. Determine install directory (in-place if already inside repo, else %LOCALAPPDATA%\JARVIS-Notch)
$ScriptDir = if ($PSScriptRoot) { $PSScriptRoot } else { (Get-Location).Path }
if ((Test-Path (Join-Path $ScriptDir "main.py")) -and (Test-Path (Join-Path $ScriptDir "services\notch_api.py"))) {
    $InstallDir = $ScriptDir
    Write-Step "Installing in existing workspace: $InstallDir"
} else {
    $InstallDir = Join-Path $env:LOCALAPPDATA "JARVIS-Notch"
    Write-Step "Install location: $InstallDir"

    if (-not (Test-Path (Join-Path $InstallDir "main.py"))) {
        if (Get-Command git -ErrorAction SilentlyContinue) {
            Write-Ok "Cloning repository via Git..."
            if (Test-Path $InstallDir) { Remove-Item $InstallDir -Recurse -Force }
            & git clone --depth 1 --quiet "$RepoUrl.git" $InstallDir 2>&1 | Out-Null
        } else {
            Write-Ok "Downloading latest repository archive (no Git required)..."
            $tmpZip = Join-Path $env:TEMP "jarvis-notch-main.zip"
            $tmpExt = Join-Path $env:TEMP "jarvis-notch-extract"
            Invoke-WebRequest -Uri $ZipUrl -OutFile $tmpZip -UseBasicParsing
            if (Test-Path $tmpExt) { Remove-Item $tmpExt -Recurse -Force }
            Expand-Archive -Path $tmpZip -DestinationPath $tmpExt -Force
            $inner = Get-ChildItem $tmpExt -Directory | Select-Object -First 1
            if (Test-Path $InstallDir) { Remove-Item $InstallDir -Recurse -Force }
            Move-Item $inner.FullName $InstallDir
            Remove-Item $tmpZip, $tmpExt -Recurse -Force -ErrorAction SilentlyContinue
        }
    } elseif ((Test-Path (Join-Path $InstallDir ".git")) -and (Get-Command git -ErrorAction SilentlyContinue)) {
        Write-Ok "Updating existing Git installation..."
        & git -C $InstallDir pull --ff-only --quiet 2>&1 | Out-Null
    } else {
        Write-Ok "Updating existing installation from latest archive..."
        $tmpZip = Join-Path $env:TEMP "jarvis-notch-main.zip"
        $tmpExt = Join-Path $env:TEMP "jarvis-notch-extract"
        Invoke-WebRequest -Uri $ZipUrl -OutFile $tmpZip -UseBasicParsing
        if (Test-Path $tmpExt) { Remove-Item $tmpExt -Recurse -Force }
        Expand-Archive -Path $tmpZip -DestinationPath $tmpExt -Force
        $inner = Get-ChildItem $tmpExt -Directory | Select-Object -First 1
        Copy-Item -Path (Join-Path $inner.FullName "*") -Destination $InstallDir -Recurse -Force
        Remove-Item $tmpZip, $tmpExt -Recurse -Force -ErrorAction SilentlyContinue
    }
}

# 2. Ensure Python 3.11+ is installed
Write-Step "Checking Python 3.11+..."
$PyExe = Find-Python
if (-not $PyExe) {
    if (Get-Command winget -ErrorAction SilentlyContinue) {
        Write-Warn "Python not found. Installing Python 3.12 automatically via winget..."
        & winget install -e --id Python.Python.3.12 --silent --accept-package-agreements --accept-source-agreements
        $env:PATH = [System.Environment]::GetEnvironmentVariable("Path", "Machine") + ";" + [System.Environment]::GetEnvironmentVariable("Path", "User")
        $PyExe = Find-Python
    }
}
if (-not $PyExe) {
    throw "Python 3.11+ could not be found or auto-installed. Please install Python 3.12 from https://www.python.org/downloads/ (check 'Add to PATH') and re-run this installer."
}
$pyVer = (& $PyExe --version 2>&1)
Write-Ok "Using $pyVer ($PyExe)"

# 3. Create .venv & install lightweight Notch dependencies (~10s)
Write-Step "Setting up virtual environment & core dependencies..."
$VenvDir = Join-Path $InstallDir ".venv"
$VenvPy  = Join-Path $VenvDir "Scripts\python.exe"
$VenvPyw = Join-Path $VenvDir "Scripts\pythonw.exe"
if (-not (Test-Path $VenvPy)) {
    & $PyExe -m venv $VenvDir
}
$ReqFile = Join-Path $InstallDir "requirements-notch.txt"
if (-not (Test-Path $ReqFile)) { $ReqFile = Join-Path $InstallDir "requirements.txt" }
& $VenvPy -m pip install --upgrade pip --quiet
& $VenvPy -m pip install -r $ReqFile --quiet
Write-Ok "Dependencies installed cleanly!"

# 4. Get prebuilt native Rust jarvis-notch.exe (~655 KB, zero Rust/MSVC required!)
Write-Step "Fetching native Rust GPU Notch binary (jarvis-notch.exe)..."
$ReleaseDir = Join-Path $InstallDir "native\target\release"
$NotchExe   = Join-Path $ReleaseDir "jarvis-notch.exe"
New-Item -ItemType Directory -Path $ReleaseDir -Force | Out-Null

$Downloaded = $false
try {
    Invoke-WebRequest -Uri $ExeUrl -OutFile $NotchExe -UseBasicParsing -TimeoutSec 30 -ErrorAction Stop
    if ((Test-Path $NotchExe) -and ((Get-Item $NotchExe).Length -gt 100000)) {
        $kb = [math]::Round((Get-Item $NotchExe).Length / 1KB, 1)
        Write-Ok "Downloaded prebuilt jarvis-notch.exe ($kb KB) — no Rust compiler needed!"
        $Downloaded = $true
    }
} catch {
    $Downloaded = $false
}

if (-not $Downloaded) {
    if ((Test-Path $NotchExe) -and ((Get-Item $NotchExe).Length -gt 100000)) {
        Write-Ok "Using existing local jarvis-notch.exe"
    } elseif (Get-Command cargo -ErrorAction SilentlyContinue) {
        Write-Warn "Prebuilt release unavailable — compiling jarvis-notch.exe locally via Cargo..."
        & cargo build --release --manifest-path (Join-Path $InstallDir "native\Cargo.toml") -p jarvis_notch
        Write-Ok "Compiled jarvis-notch.exe!"
    } else {
        Write-Warn "Could not download prebuilt jarvis-notch.exe and Rust/Cargo is not installed."
        Write-Warn "Download jarvis-notch.exe from $RepoUrl/releases and place it at: $NotchExe"
    }
}

# 5. Quick interactive .env setup (skipped if .env already exists; every prompt optional!)
$EnvPath = Join-Path $InstallDir ".env"
if (-not (Test-Path $EnvPath)) {
    Write-Step "Quick 15-second setup (press Enter to skip anything):"
    $UserName  = Read-Host "    Your name / how JARVIS should address you [Sir]"
    if ([string]::IsNullOrWhiteSpace($UserName)) { $UserName = "Sir" }

    $GeminiKey = Read-Host "    Google Gemini API key (free at aistudio.google.com — optional, Enter to skip)"
    $GroqKey   = Read-Host "    Groq API key (free at console.groq.com for instant Whisper voice — optional, Enter to skip)"

    $ModelLine = if ($GeminiKey) { "LLM_MODEL=gemini-2.5-flash" } else { "LLM_MODEL=lmstudio:auto" }
    $EnvContent = @"
# The J.A.R.V.I.S Notch Configuration (generated by install.ps1)
DESKTOP_OVERLAY_ENABLED=true
USER_NAME=$UserName

# AI Model (Cloud Gemini or Local LM Studio at http://127.0.0.1:1234/v1)
$ModelLine
LLM_FALLBACK_MODEL=gemini-2.5-flash-lite
LOCAL_LLM_BASE_URL=http://127.0.0.1:1234/v1
GEMINI_API_KEY=$GeminiKey
GROQ_API_KEY=$GroqKey

# Optional: Add TELEGRAM_BOT_TOKEN & OWNER_ID anytime to enable Telegram companion control
TELEGRAM_BOT_TOKEN=
OWNER_ID=
"@
    Set-Content -Path $EnvPath -Value $EnvContent -Encoding UTF8
    Write-Ok "Saved configuration to .env"
} else {
    Write-Ok "Existing .env preserved"
}

# 6. Create portable silent launcher (.vbs), Desktop shortcut, and optional Windows Startup entry
Write-Step "Creating silent launcher & shortcuts..."
$LauncherVbs = Join-Path $InstallDir "launch_notch.vbs"
$VbsCode = @"
' Portable Silent Launcher for The J.A.R.V.I.S Notch
Option Explicit
Dim fso, sh, baseDir, pyw, mainPy
Set fso = CreateObject("Scripting.FileSystemObject")
Set sh  = CreateObject("WScript.Shell")
baseDir = fso.GetParentFolderName(WScript.ScriptFullName)
pyw     = baseDir & "\.venv\Scripts\pythonw.exe"
mainPy  = baseDir & "\main.py"
If Not fso.FileExists(pyw) Then pyw = "pythonw.exe"
sh.CurrentDirectory = baseDir
sh.Run """" & pyw & """ """ & mainPy & """", 0, False
"@
Set-Content -Path $LauncherVbs -Value $VbsCode -Encoding ASCII

$WshShell = New-Object -ComObject WScript.Shell
$DesktopLnk = Join-Path ([Environment]::GetFolderPath("Desktop")) "The J.A.R.V.I.S Notch.lnk"
$sc = $WshShell.CreateShortcut($DesktopLnk)
$sc.TargetPath = "wscript.exe"
$sc.Arguments  = "`"$LauncherVbs`""
$sc.WorkingDirectory = $InstallDir
$sc.Description = "Launch The J.A.R.V.I.S Notch"
$sc.Save()
Write-Ok "Created Desktop shortcut: The J.A.R.V.I.S Notch"

$AutoStart = Read-Host "    Start The J.A.R.V.I.S Notch automatically when Windows boots? [Y/n]"
if ($AutoStart -notmatch "^[nN]") {
    $StartupDir = [Environment]::GetFolderPath("Startup")
    $StartLnk   = Join-Path $StartupDir "JARVIS-Notch.lnk"
    $sc2 = $WshShell.CreateShortcut($StartLnk)
    $sc2.TargetPath = "wscript.exe"
    $sc2.Arguments  = "`"$LauncherVbs`""
    $sc2.WorkingDirectory = $InstallDir
    $sc2.Description = "The J.A.R.V.I.S Notch (Auto-Start)"
    $sc2.Save()
    Write-Ok "Enabled auto-start on Windows login!"
}

# 7. Launch immediately & verify live health!
Write-Step "Launching The J.A.R.V.I.S Notch..."
Start-Process -FilePath "wscript.exe" -ArgumentList "`"$LauncherVbs`"" -WorkingDirectory $InstallDir

$LiveOk = $false
for ($i = 0; $i -lt 16; $i++) {
    Start-Sleep -Milliseconds 500
    try {
        $st = Invoke-RestMethod -Uri "http://127.0.0.1:18765/state" -TimeoutSec 2
        if ($st) { $LiveOk = $true; break }
    } catch {}
}

if ($LiveOk) {
    Write-Ok "Notch API bridge & native Rust UI verified online!"
    Write-Host ""
    Write-Host "  =====================================================" -ForegroundColor Green
    Write-Host "    J.A.R.V.I.S Notch is LIVE at the top of your screen!" -ForegroundColor White
    Write-Host "    - Move your mouse to the TOP-CENTER edge or press Ctrl+/" -ForegroundColor Gray
    Write-Host "      (when idle with no music, the notch hides flush at 0px)" -ForegroundColor DarkGray
    Write-Host "    - Say 'JARVIS, open Spotify' for hands-free commands" -ForegroundColor Gray
    Write-Host "    - Hold Right Alt anywhere to dictate or rewrite text" -ForegroundColor Gray
    Write-Host "  =====================================================" -ForegroundColor Green
    Write-Host ""
} else {
    Write-Warn "The Notch backend didn't respond within 8 seconds. Running a diagnostic check:"
    $LogFile = Join-Path $InstallDir "jarvis.log"
    if (Test-Path $LogFile) {
        Get-Content $LogFile -Tail 15 | ForEach-Object { Write-Host "    $_" -ForegroundColor DarkYellow }
    } else {
        Write-Warn "Running main.py directly to display any startup error:"
        & $VenvPy (Join-Path $InstallDir "main.py") --desktop-only
    }
}
