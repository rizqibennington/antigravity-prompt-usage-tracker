#Requires -Version 5.1
<#
.SYNOPSIS
    Installer for Antigravity Prompt Usage Tracker (Windows).
    Works both from a cloned repository or directly via:
      irm https://raw.githubusercontent.com/rizqibennington/antigravity-prompt-usage-tracker/main/install.ps1 | iex
#>

$ErrorActionPreference = "Stop"

$RepoRawBase = "https://raw.githubusercontent.com/rizqibennington/antigravity-prompt-usage-tracker/main"
$GeminiConfig = Join-Path $env:USERPROFILE ".gemini\config"
$TargetDir    = Join-Path $GeminiConfig "prompt-usage-tracker"
$HooksPath    = Join-Path $GeminiConfig "hooks.json"
$BinDir       = Join-Path $env:USERPROFILE ".local\bin"
$CmdPath      = Join-Path $BinDir "agy-usage.cmd"

$Files = @(
    "tracker.py",
    "guard.py",
    "ai_analyzer.py",
    "view_history.py",
    "server.py",
    "dashboard.html",
    "settings.json"
)

Write-Host ""
Write-Host "=== Antigravity Prompt Usage Tracker Installer (Windows) ===" -ForegroundColor Cyan

# 1. Verify Python 3
$pyCmd = Get-Command python -ErrorAction SilentlyContinue
if (-not $pyCmd) {
    Write-Host "[ERROR] Python 3 tidak ditemukan di PATH. Install Python 3 terlebih dahulu." -ForegroundColor Red
    exit 1
}
$pyVer = & python --version 2>&1
Write-Host "[OK] Menggunakan $pyVer" -ForegroundColor Green

# 2. Prepare directories
New-Item -ItemType Directory -Force -Path $TargetDir | Out-Null
New-Item -ItemType Directory -Force -Path $BinDir | Out-Null

# 3. Copy or download source files
$LocalSrc = if ($PSScriptRoot) { Join-Path $PSScriptRoot "src" } else { "" }
$UseLocal = $LocalSrc -and (Test-Path (Join-Path $LocalSrc "tracker.py"))

foreach ($f in $Files) {
    $dest = Join-Path $TargetDir $f
    if ($f -eq "settings.json" -and (Test-Path $dest)) {
        Write-Host "[SKIP] settings.json sudah ada (mempertahankan konfigurasi lama)" -ForegroundColor DarkGray
        continue
    }
    if ($UseLocal) {
        Copy-Item (Join-Path $LocalSrc $f) $dest -Force
    } else {
        $url = "$RepoRawBase/src/$f"
        Invoke-WebRequest -Uri $url -OutFile $dest -UseBasicParsing
    }
}

# Copy .env.example if .env doesn't exist
$envExampleDest = Join-Path $TargetDir ".env.example"
if ($UseLocal -and (Test-Path (Join-Path $PSScriptRoot ".env.example"))) {
    Copy-Item (Join-Path $PSScriptRoot ".env.example") $envExampleDest -Force
} else {
    try { Invoke-WebRequest -Uri "$RepoRawBase/.env.example" -OutFile $envExampleDest -UseBasicParsing } catch {}
}
Write-Host "[OK] File tracker terpasang di $TargetDir" -ForegroundColor Green

# 4. Safely merge PreInvocation & Stop hooks into ~/.gemini/config/hooks.json
$hookObj = @{
    enabled = $true
    PreInvocation = @(
        @{
            type    = "command"
            command = 'python "prompt-usage-tracker/guard.py"'
            timeout = 5
        }
    )
    Stop = @(
        @{
            type    = "command"
            command = 'python "prompt-usage-tracker/tracker.py"'
            timeout = 10
        }
    )
}

if (Test-Path $HooksPath) {
    try {
        $existing = Get-Content $HooksPath -Raw -Encoding UTF8 | ConvertFrom-Json
        $hooksHash = @{}
        foreach ($prop in $existing.PSObject.Properties) {
            $hooksHash[$prop.Name] = $prop.Value
        }
        $hooksHash["prompt-usage-tracker"] = $hookObj
        $hooksHash | ConvertTo-Json -Depth 10 | Set-Content -Path $HooksPath -Encoding UTF8
    } catch {
        Write-Host "[WARN] Gagal parse hooks.json lama, membuat backup ke hooks.json.bak" -ForegroundColor Yellow
        Copy-Item $HooksPath "$HooksPath.bak" -Force
        @{ "prompt-usage-tracker" = $hookObj } | ConvertTo-Json -Depth 10 | Set-Content -Path $HooksPath -Encoding UTF8
    }
} else {
    @{ "prompt-usage-tracker" = $hookObj } | ConvertTo-Json -Depth 10 | Set-Content -Path $HooksPath -Encoding UTF8
}
Write-Host "[OK] Global hook terdaftar di $HooksPath" -ForegroundColor Green

# 5. Install agy-usage.cmd into ~/.local/bin
$cmdContent = @'
@echo off
setlocal
set "DIR=%USERPROFILE%\.gemini\config\prompt-usage-tracker"

if "%~1"=="" (
    python "%DIR%\server.py"
    exit /b %ERRORLEVEL%
)

if /I "%~1"=="--analyze" (
    python "%DIR%\view_history.py" --analyze
    python "%DIR%\server.py"
    exit /b %ERRORLEVEL%
)

python "%DIR%\view_history.py" %*
exit /b %ERRORLEVEL%
'@
Set-Content -Path $CmdPath -Value $cmdContent -Encoding ASCII

# Ensure ~/.local/bin is in User PATH
$userPath = [Environment]::GetEnvironmentVariable("Path", "User")
if (-not $userPath) { $userPath = "" }
$parts = $userPath -split ";" | Where-Object { $_ }
if ($parts -notcontains $BinDir) {
    $newPath = ($parts + $BinDir) -join ";"
    [Environment]::SetEnvironmentVariable("Path", $newPath, "User")
    $env:Path = "$env:Path;$BinDir"
    Write-Host "[OK] Menambahkan $BinDir ke User PATH" -ForegroundColor Green
}
Write-Host "[OK] Command 'agy-usage' terpasang di $CmdPath" -ForegroundColor Green

# 6. Import existing local Antigravity transcripts
Write-Host "[INFO] Mengimpor riwayat prompt lokal yang sudah ada..." -ForegroundColor Cyan
& python (Join-Path $TargetDir "view_history.py") --scan-existing --limit 5

Write-Host ""
Write-Host "Instalasi selesai!" -ForegroundColor Green
Write-Host "Ketik 'agy-usage' di PowerShell atau CMD untuk membuka dashboard." -ForegroundColor Cyan
Write-Host "(Opsional) Isi API key di $TargetDir\.env untuk mengaktifkan analisa AI." -ForegroundColor DarkGray
Write-Host ""
