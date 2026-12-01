param(
    [ValidatePattern('^bh-547-[a-z0-9-]+$')]
    [string]$Tag = 'bh-547-boot-speed',
    [switch]$Recover,
    [switch]$HashOnlyReadback
)

$ErrorActionPreference = 'Stop'
$base = 'F:\UniXNU\xuanyuan'
$adb = Join-Path $base 'tools\platform-tools\adb.exe'
$serial = 'd4b6c0e7'
$rescueProbe = Join-Path $base 'work\ipados-27.0.1-24A446\Test-RescueProbe.ps1'
$run = Join-Path $PSScriptRoot "boot-full-image4-$Tag"
$expectedRescue = 'd0293243c9b2b56b802208b6ff545e7effd5f874cff42f8ff33094e6de165a6c'

function Confirm-RescueRestored {
    $expectedLine = "restored_sha256=$expectedRescue"
    if ((Get-Content -LiteralPath (Join-Path $run 'rescue-restore.txt') -Raw).Trim() -ne $expectedLine) {
        throw 'Rescue restore confirmation differs from baseline'
    }
    $current = (& $adb -s $serial shell '/debug_ramdisk/su -c "sha256sum /dev/block/by-name/rescue"') -split '\s+'
    if ($LASTEXITCODE -ne 0 -or $current[0] -ne $expectedRescue) { throw 'Rescue readback differs from baseline' }
}

function Invoke-RescueRun {
    if ($Recover) {
        # The rescue helper checks the live ESP even when the boot ended before
        # a device result could be written.
        & $rescueProbe -Run $run -RestoreOnly
        Confirm-RescueRestored
        return
    }

    $testDeadline = '$deadline = $start.AddSeconds(420)'
    $localBoot = Join-Path $PSScriptRoot 'Test-TemporaryBoot.ps1'
    if (!(Select-String -LiteralPath $localBoot -SimpleMatch $testDeadline -Quiet)) { throw 'Unexpected diagnostic host timeout' }
    if (Test-Path -LiteralPath (Join-Path $run 'device-result.json')) { throw 'This run already has a result' }
    $partitionSize = & $adb -s $serial shell '/debug_ramdisk/su -c "blockdev --getsize64 /dev/block/by-name/linux"'
    if ($LASTEXITCODE -ne 0 -or $partitionSize -ne '12884901888') { throw 'Unexpected linux partition size' }
    $header = (& $adb -s $serial shell '/debug_ramdisk/su -c "dd if=/dev/block/by-name/linux bs=4096 skip=3137536 count=1 2>/dev/null | sha256sum"') -split '\s+'
    if ($LASTEXITCODE -ne 0 -or $header[0] -notmatch '^[0-9a-f]{64}$') { throw 'Cannot fingerprint the preceding XYLOG header' }
    $header[0] | Set-Content -LiteralPath (Join-Path $run 'xylog-before-header.sha256')
    $shotHeader = (& $adb -s $serial shell '/debug_ramdisk/su -c "dd if=/dev/block/by-name/linux bs=4096 skip=3144084 count=1 2>/dev/null | sha256sum"') -split '\s+'
    if ($LASTEXITCODE -ne 0 -or $shotHeader[0] -notmatch '^[0-9a-f]{64}$') { throw 'Cannot fingerprint the preceding screenshot header' }
    $shotHeader[0] | Set-Content -LiteralPath (Join-Path $run 'shot-before-header.sha256')

    $quarterHeader = (& $adb -s $serial shell '/debug_ramdisk/su -c "dd if=/dev/block/by-name/linux bs=4096 skip=3145215 count=1 2>/dev/null | sha256sum"') -split '\s+'
    if ($LASTEXITCODE -ne 0 -or $quarterHeader[0] -notmatch '^[0-9a-f]{64}$') { throw 'Cannot fingerprint the preceding post-swipe screenshot' }
    $quarterHeader[0] | Set-Content -LiteralPath (Join-Path $run 'quarter-before-header.sha256')

    $panicHeader = (& $adb -s $serial shell '/debug_ramdisk/su -c "dd if=/dev/block/by-name/linux bs=4096 skip=3142668 count=1 2>/dev/null | sha256sum"') -split '\s+'
    if ($LASTEXITCODE -ne 0 -or $panicHeader[0] -notmatch '^[0-9a-f]{64}$') { throw 'Cannot fingerprint the preceding XNU panic record' }
    $panicHeader[0] | Set-Content -LiteralPath (Join-Path $run 'panic-before.sha256')

    $manifest = Join-Path $run 'platform-build.json'
    if (Test-Path -LiteralPath $manifest) {
        $build = Get-Content -Raw -LiteralPath $manifest | ConvertFrom-Json
        if ($build.ufs_reset_checkpoint_block -eq 8190) {
            $checkpoint = (& $adb -s $serial shell '/debug_ramdisk/su -c "dd if=/dev/block/by-name/linux bs=4096 skip=3145726 count=1 2>/dev/null | sha256sum"') -split '\s+'
            if ($LASTEXITCODE -ne 0 -or $checkpoint[0] -notmatch '^[0-9a-f]{64}$') { throw 'Cannot fingerprint the preceding UFS reset checkpoint' }
            $checkpoint[0] | Set-Content -LiteralPath (Join-Path $run 'ufs-reset-before.sha256')
        }
    }

    & $rescueProbe -Run $run -HashOnlyReadback:$HashOnlyReadback 2>&1 | Tee-Object -FilePath (Join-Path $run 'host-test.log')
    Confirm-RescueRestored
}

$mutex = [System.Threading.Mutex]::new($false, "Local\UniXNU-Rescue-$serial")
$ownsMutex = $false
try {
    try { $ownsMutex = $mutex.WaitOne(0) }
    catch [System.Threading.AbandonedMutexException] { $ownsMutex = $true }
    if (!$ownsMutex) { throw "A temporary boot or rescue recovery is already running for $serial" }
    Invoke-RescueRun
} finally {
    if ($ownsMutex) { $mutex.ReleaseMutex() }
    $mutex.Dispose()
}

