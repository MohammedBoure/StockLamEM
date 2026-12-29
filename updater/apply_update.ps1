<#
.SYNOPSIS
  StockLam External Atomic Updater (Windows PowerShell 5.1+)
  Replaces <ExeName> and _internal\ atomically with automatic rollback and protects .env/user data.
#>
param(
    [Parameter(Mandatory=$true)][string]$InstallDir,
    [Parameter(Mandatory=$true)][string]$StageDir,
    [string]$ExeName = "StockLam.exe",
    [int]$WaitPid = 0,
    [string]$TargetVersion = "0.0.0",
    [int]$TargetBuild = 0,
    [string]$ExpectedExeSha256 = "",
    [string]$OkFlagPath = "",
    [string]$FailedFlagPath = "",
    [string]$LogPath = "",
    [int]$HealthTimeoutSec = 60,
    [switch]$NoGui,
    [switch]$NoLaunch
)

$ErrorActionPreference = "Stop"

$InstallDir = $InstallDir.TrimEnd('\', '/')
$StageDir = $StageDir.TrimEnd('\', '/')
if (-not $LogPath) {
    $LogPath = Join-Path (Join-Path $env:LOCALAPPDATA "StockLam") "update.log"
}
if (-not $OkFlagPath) {
    $OkFlagPath = Join-Path (Join-Path $env:LOCALAPPDATA "StockLam") "update_ok.flag"
}
if (-not $FailedFlagPath) {
    $FailedFlagPath = Join-Path (Join-Path $env:LOCALAPPDATA "StockLam") "update_failed.flag"
}

$logParent = Split-Path -Parent $LogPath
if ($logParent -and -not (Test-Path $logParent)) {
    New-Item -ItemType Directory -Path $logParent -Force | Out-Null
}

function Write-UpdateLog {
    param([string]$Message, [string]$Level = "INFO")
    $ts = (Get-Date).ToString("yyyy-MM-dd HH:mm:ss")
    $line = "[$ts] [$Level] $Message"
    try {
        Add-Content -Path $LogPath -Value $line -Encoding UTF8
    } catch {}
    if ($NoGui) {
        Write-Host $line
    }
}

$script:form = $null
$script:statusLabel = $null
$script:progressBar = $null

function Show-UpdaterUI {
    if ($NoGui) { return }
    try {
        Add-Type -AssemblyName System.Windows.Forms
        Add-Type -AssemblyName System.Drawing
        [System.Windows.Forms.Application]::EnableVisualStyles()

        $f = New-Object System.Windows.Forms.Form
        $f.Text = "تحديث StockLam"
        $f.Width = 460
        $f.Height = 165
        $f.StartPosition = "CenterScreen"
        $f.FormBorderStyle = "FixedDialog"
        $f.MaximizeBox = $false
        $f.MinimizeBox = $false
        $f.TopMost = $true
        $f.RightToLeft = "Yes"
        $f.RightToLeftLayout = $true
        $f.BackColor = [System.Drawing.Color]::FromArgb(248, 250, 252)

        $lbl = New-Object System.Windows.Forms.Label
        $lbl.Text = "جاري تحديث البرنامج إلى الإصدار $TargetVersion... لا تغلق الجهاز"
        $lbl.Font = New-Object System.Drawing.Font("Segoe UI", 10, [System.Drawing.FontStyle]::Bold)
        $lbl.ForeColor = [System.Drawing.Color]::FromArgb(15, 23, 42)
        $lbl.SetBounds(20, 22, 410, 42)
        $f.Controls.Add($lbl)

        $pb = New-Object System.Windows.Forms.ProgressBar
        $pb.Style = "Marquee"
        $pb.MarqueeAnimationSpeed = 25
        $pb.SetBounds(20, 74, 410, 26)
        $f.Controls.Add($pb)

        $script:form = $f
        $script:statusLabel = $lbl
        $script:progressBar = $pb
        $f.Show()
        [System.Windows.Forms.Application]::DoEvents()
    } catch {
        $script:form = $null
    }
}

function Set-UpdaterStatus {
    param([string]$Text)
    Write-UpdateLog $Text
    if ($script:statusLabel -and $script:form) {
        try {
            $script:statusLabel.Text = $Text
            [System.Windows.Forms.Application]::DoEvents()
        } catch {}
    }
}

function Close-UpdaterUI {
    if ($script:form) {
        try {
            $script:form.Close()
            $script:form.Dispose()
        } catch {}
        $script:form = $null
    }
}

function Write-FailedFlag {
    param([string]$Reason)
    try {
        $parent = Split-Path -Parent $FailedFlagPath
        if ($parent -and -not (Test-Path $parent)) {
            New-Item -ItemType Directory -Path $parent -Force | Out-Null
        }
        $payload = "{0}|{1}|{2}" -f $TargetVersion, $TargetBuild, $Reason
        Set-Content -Path $FailedFlagPath -Value $payload -Encoding UTF8
    } catch {}
}

function Get-FileSha256 {
    param([string]$Path)
    $sha = [System.Security.Cryptography.SHA256]::Create()
    $stream = $null
    try {
        $stream = [System.IO.File]::OpenRead($Path)
        $hashBytes = $sha.ComputeHash($stream)
        return ([System.BitConverter]::ToString($hashBytes).Replace("-", "").ToLowerInvariant())
    } finally {
        if ($stream) { $stream.Dispose() }
        if ($sha) { $sha.Dispose() }
    }
}

function Wait-ForTargetProcessesToExit {
    param([int]$TargetPid, [string]$TargetExePath, [int]$MaxWaitSec = 30)
    $deadline = (Get-Date).AddSeconds($MaxWaitSec)
    $normExe = [System.IO.Path]::GetFullPath($TargetExePath).ToLower()
    while ((Get-Date) -lt $deadline) {
        $stillRunning = $false
        if ($TargetPid -gt 0) {
            $p = Get-Process -Id $TargetPid -ErrorAction SilentlyContinue
            if ($p) { $stillRunning = $true }
        }
        if (-not $stillRunning) {
            try {
                $procs = Get-CimInstance Win32_Process -Filter ("Name='" + [System.IO.Path]::GetFileName($TargetExePath) + "'") -ErrorAction SilentlyContinue
                foreach ($pr in $procs) {
                    if ($pr.ExecutablePath -and ([System.IO.Path]::GetFullPath($pr.ExecutablePath).ToLower() -eq $normExe)) {
                        $stillRunning = $true
                        break
                    }
                }
            } catch {}
        }
        if (-not $stillRunning) {
            return $true
        }
        if ($script:form) { [System.Windows.Forms.Application]::DoEvents() }
        Start-Sleep -Milliseconds 500
    }
    return $false
}

function Restore-Rollback {
    param(
        [string]$LiveExe,
        [string]$LiveInternal,
        [string]$OldExe,
        [string]$OldInternal,
        [string]$Reason
    )
    Set-UpdaterStatus "فشل تشغيل النسخة الجديدة — جاري الرجوع التلقائي للنسخة السابقة..."
    Write-UpdateLog "ROLLBACK triggered: $Reason" "ERROR"
    $failedExe = "$LiveExe.failed"
    $failedInternal = "$LiveInternal.failed"
    try {
        if (Test-Path $failedExe) { Remove-Item -Path $failedExe -Force -ErrorAction SilentlyContinue }
        if (Test-Path $failedInternal) { Remove-Item -Path $failedInternal -Recurse -Force -ErrorAction SilentlyContinue }
    } catch {}

    # Move broken new files aside (with retry for AV/handle release)
    for ($i = 0; $i -lt 15; $i++) {
        try {
            if ((Test-Path $OldExe) -and (Test-Path $LiveExe)) {
                Move-Item -Path $LiveExe -Destination $failedExe -Force
            }
            if ((Test-Path $OldInternal) -and (Test-Path $LiveInternal)) {
                Move-Item -Path $LiveInternal -Destination $failedInternal -Force
            }
            break
        } catch {
            Start-Sleep -Milliseconds 600
        }
    }

    # Restore previous working backup
    $restoredOk = $true
    try {
        if (Test-Path $OldExe) { Move-Item -Path $OldExe -Destination $LiveExe -Force }
        if (Test-Path $OldInternal) { Move-Item -Path $OldInternal -Destination $LiveInternal -Force }
    } catch {
        $restoredOk = $false
        Write-UpdateLog "Rollback move failed: $_" "CRITICAL"
    }

    try {
        if (Test-Path $failedExe) { Remove-Item -Path $failedExe -Force -ErrorAction SilentlyContinue }
        if (Test-Path $failedInternal) { Remove-Item -Path $failedInternal -Recurse -Force -ErrorAction SilentlyContinue }
    } catch {}

    Write-FailedFlag $Reason
    Write-UpdateLog "ROLLBACK finished (restored=$restoredOk)" "WARN"

    if ($restoredOk -and (Test-Path $LiveExe) -and (-not $NoLaunch)) {
        try {
            Start-Process -FilePath $LiveExe -WorkingDirectory $InstallDir | Out-Null
            Write-UpdateLog "Previous version relaunched successfully."
        } catch {
            Write-UpdateLog "Failed to relaunch previous version: $_" "CRITICAL"
        }
    }
}

# =========================================================================
# MAIN FLOW
# =========================================================================
Show-UpdaterUI
Write-UpdateLog "=== Starting StockLam update to v$TargetVersion (build $TargetBuild) ==="
Write-UpdateLog "InstallDir=$InstallDir | StageDir=$StageDir | ExeName=$ExeName | WaitPid=$WaitPid"

$liveExe = Join-Path $InstallDir $ExeName
$liveInternal = Join-Path $InstallDir "_internal"
$oldExe = "$liveExe.old"
$oldInternal = "$liveInternal.old"
$sameVolNew = Join-Path $InstallDir "._update_new"
$stagedExe = Join-Path $StageDir $ExeName
$stagedInternal = Join-Path $StageDir "_internal"

try {
    # 1. Validate staged bundle
    if (-not (Test-Path $InstallDir)) {
        throw "InstallDir does not exist: $InstallDir"
    }
    if (-not (Test-Path $stagedExe)) {
        throw "Staged executable missing: $stagedExe"
    }
    if (-not (Test-Path $stagedInternal)) {
        throw "Staged _internal missing: $stagedInternal"
    }
    if ($ExpectedExeSha256) {
        $actualHash = Get-FileSha256 $stagedExe
        if ($actualHash -ne $ExpectedExeSha256.ToLower()) {
            throw "Staged exe SHA-256 mismatch ($actualHash != $($ExpectedExeSha256.ToLower()))"
        }
        Write-UpdateLog "Staged exe SHA-256 verified OK: $actualHash"
    }

    # 2. Copy staged bundle onto the SAME NTFS volume as InstallDir BEFORE touching live files
    #    (Guarantees millisecond atomic renames even when LOCALAPPDATA is on C: and app is on E:)
    Set-UpdaterStatus "جاري تجهيز ملفات الإصدار $TargetVersion (build $TargetBuild)..."
    if (Test-Path $sameVolNew) {
        Remove-Item -Path $sameVolNew -Recurse -Force
    }
    New-Item -ItemType Directory -Path $sameVolNew -Force | Out-Null
    Copy-Item -Path $stagedExe -Destination (Join-Path $sameVolNew $ExeName) -Force
    $sameVolInt = Join-Path $sameVolNew "_internal"
    $robocopyExe = Get-Command robocopy.exe -ErrorAction SilentlyContinue
    if ($robocopyExe) {
        & robocopy.exe $stagedInternal $sameVolInt /E /MT:8 /R:2 /W:1 /NFL /NDL /NJH /NJS /NC /NS /NP | Out-Null
        if ($LASTEXITCODE -ge 8) {
            Write-UpdateLog "robocopy returned $LASTEXITCODE, falling back to Copy-Item" "WARN"
            Copy-Item -Path $stagedInternal -Destination $sameVolInt -Recurse -Force
        }
    } else {
        Copy-Item -Path $stagedInternal -Destination $sameVolInt -Recurse -Force
    }

    if ($ExpectedExeSha256) {
        $copiedHash = Get-FileSha256 (Join-Path $sameVolNew $ExeName)
        if ($copiedHash -ne $ExpectedExeSha256.ToLower()) {
            throw "Copied exe SHA-256 mismatch after same-volume staging!"
        }
    }

    # 3. Wait for running app to exit cleanly
    Set-UpdaterStatus "في انتظار إغلاق البرنامج..."
    $exited = Wait-ForTargetProcessesToExit -TargetPid $WaitPid -TargetExePath $liveExe -MaxWaitSec 30
    if (-not $exited) {
        throw "Timed out waiting for $ExeName (PID $WaitPid) to exit."
    }

    # 4. Clean any stale .old backups
    if (Test-Path $oldExe) { Remove-Item -Path $oldExe -Force -ErrorAction Stop }
    if (Test-Path $oldInternal) { Remove-Item -Path $oldInternal -Recurse -Force -ErrorAction Stop }

    # 5. Atomic same-volume swap (with retry loop for AV/Windows file-handle release)
    Set-UpdaterStatus "جاري استبدال الملفات ($ExeName + _internal)..."
    $swapped = $false
    $movedOldExe = $false
    $movedOldInt = $false
    $movedNewExe = $false
    $movedNewInt = $false
    $lastSwapErr = ""

    for ($attempt = 1; $attempt -le 30; $attempt++) {
        $movedOldExe = $false; $movedOldInt = $false; $movedNewExe = $false; $movedNewInt = $false
        try {
            if (Test-Path $liveExe) {
                Move-Item -Path $liveExe -Destination $oldExe -Force
                $movedOldExe = $true
            }
            if (Test-Path $liveInternal) {
                Move-Item -Path $liveInternal -Destination $oldInternal -Force
                $movedOldInt = $true
            }
            Move-Item -Path (Join-Path $sameVolNew $ExeName) -Destination $liveExe -Force
            $movedNewExe = $true
            Move-Item -Path (Join-Path $sameVolNew "_internal") -Destination $liveInternal -Force
            $movedNewInt = $true
            $swapped = $true
            break
        } catch {
            $lastSwapErr = $_.Exception.Message
            Write-UpdateLog "Swap attempt $attempt failed: $lastSwapErr" "WARN"
            # Undo partial moves cleanly before retry
            try { if ($movedNewInt -and (Test-Path $liveInternal)) { Move-Item $liveInternal (Join-Path $sameVolNew "_internal") -Force } } catch {}
            try { if ($movedNewExe -and (Test-Path $liveExe)) { Move-Item $liveExe (Join-Path $sameVolNew $ExeName) -Force } } catch {}
            try { if ($movedOldInt -and (Test-Path $oldInternal)) { Move-Item $oldInternal $liveInternal -Force } } catch {}
            try { if ($movedOldExe -and (Test-Path $oldExe)) { Move-Item $oldExe $liveExe -Force } } catch {}
            if ($script:form) { [System.Windows.Forms.Application]::DoEvents() }
            Start-Sleep -Milliseconds 1000
        }
    }

    if (-not $swapped) {
        throw "Failed to swap files after 30 attempts: $lastSwapErr"
    }
    Write-UpdateLog "Atomic swap completed successfully (.env and user folders untouched)."

    # 6. If -NoLaunch (headless test mode), verify & finish cleanly
    if ($NoLaunch) {
        if (Test-Path $sameVolNew) { Remove-Item -Path $sameVolNew -Recurse -Force -ErrorAction SilentlyContinue }
        Write-UpdateLog "NoLaunch mode: swap succeeded without launching."
        Close-UpdaterUI
        exit 0
    }

    # 7. Launch new version with health-check flag and verify startup
    Set-UpdaterStatus "جاري تشغيل الإصدار الجديد والتحقق من سلامته..."
    if (Test-Path $OkFlagPath) { Remove-Item -Path $OkFlagPath -Force -ErrorAction SilentlyContinue }
    if (Test-Path $FailedFlagPath) { Remove-Item -Path $FailedFlagPath -Force -ErrorAction SilentlyContinue }
    $flagTarget = if ($TargetBuild -gt 0) { "${TargetVersion}_b${TargetBuild}" } else { $TargetVersion }
    $proc = Start-Process -FilePath $liveExe -ArgumentList @("--post-update-check", $flagTarget) -WorkingDirectory $InstallDir -PassThru
    $healthDeadline = (Get-Date).AddSeconds($HealthTimeoutSec)
    $healthy = $false
    $failReason = ""

    while ((Get-Date) -lt $healthDeadline) {
        if (Test-Path $OkFlagPath) {
            $flagTxt = (Get-Content -Path $OkFlagPath -Raw -ErrorAction SilentlyContinue)
            if ($flagTxt -and ($flagTxt.Contains($flagTarget) -or $flagTxt.Contains($TargetVersion))) {
                $healthy = $true
                break
            }
        }
        if ($proc -and $proc.HasExited) {
            $failReason = "New process exited prematurely with code $($proc.ExitCode)"
            break
        }
        if ($script:form) { [System.Windows.Forms.Application]::DoEvents() }
        Start-Sleep -Milliseconds 500
    }

    if (-not $healthy) {
        if (-not $failReason) {
            $failReason = "Health check flag not written within ${HealthTimeoutSec}s"
        }
        if ($proc -and -not $proc.HasExited) {
            try { Stop-Process -Id $proc.Id -Force -ErrorAction SilentlyContinue } catch {}
            Start-Sleep -Milliseconds 800
        }
        Restore-Rollback -LiveExe $liveExe -LiveInternal $liveInternal -OldExe $oldExe -OldInternal $oldInternal -Reason $failReason
        Close-UpdaterUI
        exit 2
    }

    # 8. Success! Clean up backup .old folders and staging temp files
    Write-UpdateLog "Health check passed! Cleaning up backup files..."
    if (Test-Path $oldExe) { Remove-Item -Path $oldExe -Force -ErrorAction SilentlyContinue }
    if (Test-Path $oldInternal) { Remove-Item -Path $oldInternal -Recurse -Force -ErrorAction SilentlyContinue }
    if (Test-Path $sameVolNew) { Remove-Item -Path $sameVolNew -Recurse -Force -ErrorAction SilentlyContinue }
    if (Test-Path $StageDir) { Remove-Item -Path $StageDir -Recurse -Force -ErrorAction SilentlyContinue }
    Write-UpdateLog "=== Update to v$TargetVersion (build $TargetBuild) COMPLETED SUCCESSFULLY ==="
    Close-UpdaterUI
    exit 0
}
catch {
    $errMsg = $_.Exception.Message
    Write-UpdateLog "Update error: $errMsg" "ERROR"
    if (Test-Path $sameVolNew) {
        Remove-Item -Path $sameVolNew -Recurse -Force -ErrorAction SilentlyContinue
    }
    Write-FailedFlag $errMsg
    # If live files were already swapped, try restoring
    if ((Test-Path $oldExe) -and -not (Test-Path $liveExe)) {
        try { Move-Item -Path $oldExe -Destination $liveExe -Force } catch {}
    }
    if ((Test-Path $oldInternal) -and -not (Test-Path $liveInternal)) {
        try { Move-Item -Path $oldInternal -Destination $liveInternal -Force } catch {}
    }
    Close-UpdaterUI
    exit 1
}
