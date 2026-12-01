#Requires -Version 5.1
<#
.SYNOPSIS
    Uninstaller for Antigravity Prompt Usage Tracker (Windows).
    Cleanly removes hook registration, agy-usage CLI command, and tracker folder
    while preserving any other Antigravity hooks.
#>

$ErrorActionPreference = "Stop"

$GeminiConfig = Join-Path $env:USERPROFILE ".gemini\config"
$TargetDir    = Join-Path $GeminiConfig "prompt-usage-tracker"
$HooksPath    = Join-Path $GeminiConfig "hooks.json"
$CmdPath      = Join-Path $env:USERPROFILE ".local\bin\agy-usage.cmd"

Write-Host ""
Write-Host "=== Antigravity Prompt Usage Tracker Uninstaller (Windows) ===" -ForegroundColor Yellow

# 1. Stop running local dashboard server (port 8765)
$conn = Get-NetTCPConnection -LocalPort 8765 -State Listen -ErrorAction SilentlyContinue
if ($conn) {
    $conn | Select-Object -ExpandProperty OwningProcess -Unique | ForEach-Object {
        Stop-Process -Id $_ -Force -ErrorAction SilentlyContinue
        Write-Host "[OK] Server lokal dihentikan (PID $_)" -ForegroundColor Green
    }
}

# 2. Remove only "prompt-usage-tracker" from ~/.gemini/config/hooks.json
if (Test-Path $HooksPath) {
    try {
        $existing = Get-Content $HooksPath -Raw -Encoding UTF8 | ConvertFrom-Json
        $hooksHash = @{}
        foreach ($prop in $existing.PSObject.Properties) {
            if ($prop.Name -ne "prompt-usage-tracker") {
                $hooksHash[$prop.Name] = $prop.Value
            }
        }
        if ($hooksHash.Count -gt 0) {
            $hooksHash | ConvertTo-Json -Depth 10 | Set-Content -Path $HooksPath -Encoding UTF8
            Write-Host "[OK] Hook 'prompt-usage-tracker' dihapus (hook lain tetap utuh)" -ForegroundColor Green
        } else {
            Remove-Item $HooksPath -Force
            Write-Host "[OK] File hooks.json kosong dihapus" -ForegroundColor Green
        }
    } catch {
        Write-Host "[WARN] Gagal memproses hooks.json secara otomatis; silakan cek manual di $HooksPath" -ForegroundColor Yellow
    }
}

# 3. Remove agy-usage.cmd
if (Test-Path $CmdPath) {
    Remove-Item $CmdPath -Force
    Write-Host "[OK] Command agy-usage dihapus ($CmdPath)" -ForegroundColor Green
}

# 4. Remove installed tracker folder (if present in ~/.gemini/config/)
if (Test-Path $TargetDir) {
    Remove-Item -Recurse -Force $TargetDir
    Write-Host "[OK] Folder tracker dihapus ($TargetDir)" -ForegroundColor Green
}

Write-Host ""
Write-Host "Uninstall selesai! Semua komponen Antigravity Prompt Usage Tracker telah dibersihkan." -ForegroundColor Green
Write-Host ""
