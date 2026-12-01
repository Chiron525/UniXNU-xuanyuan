param([string]$Image)
$ErrorActionPreference = 'Stop'
$base = 'F:\UniXNU\xuanyuan'
$adb = "$base\tools\platform-tools\adb.exe"
$fb = "$base\tools\platform-tools\fastboot.exe"
$serial = 'd4b6c0e7'
$folder = Split-Path -Parent $Image
$log = Join-Path $folder 'device.log'
$report = Get-Content -LiteralPath (Join-Path $folder 'boot.json') -Raw | ConvertFrom-Json
$hash = (Get-FileHash -LiteralPath $Image -Algorithm SHA256).Hash.ToLowerInvariant()
if ($hash -ne $report.image_sha256 -or (Get-Item -LiteralPath $Image).Length -ne $report.image_bytes) { throw 'Packed image identity mismatch' }
function Record([string]$Message) {
    "$(Get-Date -Format 'o') $Message" | Tee-Object -FilePath $log -Append
}
function Invoke-Fastboot([string[]]$Arguments, [int]$TimeoutSeconds) {
    $info = [System.Diagnostics.ProcessStartInfo]::new()
    $info.FileName = $fb
    $info.UseShellExecute = $false
    $info.CreateNoWindow = $true
    $info.RedirectStandardOutput = $true
    $info.RedirectStandardError = $true
    foreach ($argument in $Arguments) { $info.ArgumentList.Add($argument) }

    $process = [System.Diagnostics.Process]::Start($info)
    try {
        $stdout = $process.StandardOutput.ReadToEndAsync()
        $stderr = $process.StandardError.ReadToEndAsync()
        $timedOut = !$process.WaitForExit($TimeoutSeconds * 1000)
        if ($timedOut -and !$process.HasExited) {
            $process.Kill()
            $process.WaitForExit()
        }
        [pscustomobject]@{
            ExitCode = if ($timedOut) { 124 } else { $process.ExitCode }
            TimedOut = $timedOut
            Output = ($stdout.GetAwaiter().GetResult() + $stderr.GetAwaiter().GetResult()) -split '\r?\n' | Where-Object { $_ }
        }
    } finally {
        $process.Dispose()
    }
}
function State([switch]$AllowDisconnect) {
    $values = & $adb -s $serial shell 'cat /proc/sys/kernel/random/boot_id; getprop ro.product.device; getprop sys.boot_completed; getprop sys.boot.reason; getprop ro.boot.bootreason'
    if ($LASTEXITCODE -eq 0) { return $values }
    if (!$AllowDisconnect) { throw 'Android state query failed' }
}
$before = @(State)
if ($before[1] -ne 'xuanyuan' -or $before[2] -ne '1') { throw 'Expected running xuanyuan Android' }
$writeAccess = & $adb -s $serial shell '/debug_ramdisk/su -c id -u'
if ($writeAccess -ne '0') { throw 'Magisk root was not available for rescue readback' }
$rescue = (& $adb -s $serial shell '/debug_ramdisk/su -c "sha256sum /dev/block/by-name/rescue"') -split '\s+'
if ($rescue[0] -notmatch '^[0-9a-f]{64}$') { throw 'Rescue hash missing' }
Record "before boot_id=$($before[0]) rescue_sha256=$($rescue[0]) image_sha256=$hash"
& $adb -s $serial reboot bootloader
if ($LASTEXITCODE -ne 0) { throw 'Could not enter bootloader' }
$deadline = [DateTime]::UtcNow.AddSeconds(30)
do {
    $mode = & $fb devices
    if ($mode -match "^$serial\s+fastboot") { break }
    Start-Sleep -Milliseconds 500
} while ([DateTime]::UtcNow -lt $deadline)
if ($mode -notmatch "^$serial\s+fastboot") { throw 'Target did not enter fastboot' }
Record 'fastboot reached'
$launch = Invoke-Fastboot -Arguments @('-s', $serial, 'boot', $Image) -TimeoutSeconds 45
$launchExit = $launch.ExitCode
$launch.Output | ForEach-Object { Record "$_" }
if ($launch.TimedOut) { Record 'Temporary boot did not respond within 45 seconds.' }
$recoveryAttempted = $false
if ($launchExit -ne 0) {
    Record 'Temporary boot failed. Attempting a fastboot reboot.'
    $reboot = Invoke-Fastboot -Arguments @('-s', $serial, 'reboot') -TimeoutSeconds 15
    $reboot.Output | ForEach-Object { Record "$_" }
    Record "Fastboot reboot exit code $($reboot.ExitCode)"
    $recoveryAttempted = $true
}
$start = [DateTime]::UtcNow
$deadline = $start.AddSeconds(420)
$after = @()
$firstAdb = $null
do {
    if ((& $adb devices) -match "^$serial\s+device$") {
        if ($null -eq $firstAdb) { $firstAdb = [math]::Round(([DateTime]::UtcNow - $start).TotalSeconds, 2); Record "ADB resumed after $firstAdb seconds" }
        $sample = @(State -AllowDisconnect)
        if ($sample.Count -ge 3) { $after = $sample }
        if ($after[0] -ne $before[0] -and $after[2] -eq '1') { break }
    }
    if (!$recoveryAttempted -and ((& $fb devices) -match "^$serial\s+fastboot")) {
        Record 'Fastboot reappeared. Returning to Android.'
        $reboot = Invoke-Fastboot -Arguments @('-s', $serial, 'reboot') -TimeoutSeconds 15
        $reboot.Output | ForEach-Object { Record "$_" }
        Record "Fastboot reboot exit code $($reboot.ExitCode)"
        $recoveryAttempted = $true
    }
    Start-Sleep -Milliseconds 800
} while ([DateTime]::UtcNow -lt $deadline)
$result = [ordered]@{image_sha256=$hash; boot_exit_code=$launchExit; android_adb_seconds=$firstAdb; android_complete=$false; before_boot_id=$before[0]; rescue_before=$rescue[0]}
if ($after.Count -ge 3 -and $after[0] -ne $before[0] -and $after[2] -eq '1') {
    $postRescue = (& $adb -s $serial shell '/debug_ramdisk/su -c "sha256sum /dev/block/by-name/rescue"') -split '\s+'
    $result.android_complete = $true
    $result.after_boot_id = $after[0]
    $result.android_boot_reason = $after[3]
    $result.rescue_after = $postRescue[0]
    $result.rescue_equal = $rescue[0] -eq $postRescue[0]
    Record "Android ready, reason=$($after[3]), rescue_equal=$($result.rescue_equal)"
} else {
    Record 'Android completion timeout'
}
$result | ConvertTo-Json | Set-Content -LiteralPath (Join-Path $folder 'device-result.json')
$result | ConvertTo-Json

