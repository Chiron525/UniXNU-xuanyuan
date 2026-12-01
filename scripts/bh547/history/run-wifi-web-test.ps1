param(
    [Parameter(Mandatory)][ValidatePattern('^/dev/shm/bh547-wifi-test-[a-z0-9_]+$')][string]$Stage,
    [Parameter(Mandatory)][ValidatePattern('^bh-547-ipad11-bing[1-9][0-9]*$')][string]$Tag
)

$ErrorActionPreference = 'Stop'
$work = Split-Path -Parent $PSScriptRoot
$ramRoot = '\\wsl.localhost\UniXNU-F' + $Stage.Replace('/', '\')
$ramRun = Join-Path $ramRoot "boot-full-image4-$Tag"
$result = Join-Path $work "boot-full-image4-$Tag"
$expected = 'd0293243c9b2b56b802208b6ff545e7effd5f874cff42f8ff33094e6de165a6c'
$adb = 'F:/UniXNU/xuanyuan/tools/platform-tools/adb.exe'

if ((& $adb -s d4b6c0e7 get-state) -ne 'device' -or $LASTEXITCODE -ne 0) { throw 'ADB did not find the test device' }
foreach ($script in 'run-unattended.ps1','Test-TemporaryBoot.ps1') {
    $local = (Get-FileHash -LiteralPath (Join-Path $work $script)).Hash
    $staged = (Get-FileHash -LiteralPath (Join-Path $ramRoot $script)).Hash
    if ($local -ne $staged) { throw 'The RAM-backed runner differs from the local copy' }
}
if (Test-Path -LiteralPath $result) { throw "This run tag already exists: $Tag" }
New-Item -ItemType Directory -Path $result | Out-Null

try {
    # RemoteSigned treats the WSL RAM share as remote even for these verified copies.
    & pwsh -NoProfile -ExecutionPolicy Bypass -File (Join-Path $ramRoot 'run-unattended.ps1') -Tag $Tag -HashOnlyReadback
    if ($LASTEXITCODE -ne 0) { throw 'The standard temporary-boot runner failed' }
    $proof = Join-Path $ramRun 'rescue-restore.txt'
    if (!(Test-Path -LiteralPath $proof -PathType Leaf) -or (Get-Content -Raw -LiteralPath $proof).Trim() -ne "restored_sha256=$expected") {
        throw 'The standard runner did not confirm the original rescue image'
    }
    foreach ($name in 'device-result.json','boot.json','device.log','host-test.log','rescue-restore.txt','esp-readback.sha256',
        'xylog-before-header.sha256','shot-before-header.sha256','quarter-before-header.sha256') {
        Copy-Item -LiteralPath (Join-Path $ramRun $name) -Destination $result
    }
    & (Join-Path $work 'collect-display.ps1') -Tag $Tag
    wsl -d UniXNU-F -u root --exec python3 -B /mnt/f/UniXNU/work-bh547/extract-ui-shots.py `
        "/mnt/f/UniXNU/work-bh491/xylog-$Tag.bin" "/mnt/f/UniXNU/work-bh491/xylog-$Tag.txt" `
        "/mnt/f/UniXNU/work-bh547/boot-full-image4-$Tag"
    if ($LASTEXITCODE -ne 0) { throw 'Could not extract the current test screenshots' }
    $log = Join-Path (Split-Path -Parent $work) "work-bh491/xylog-$Tag.txt"
    $brightness = [ordered]@{}
    $pattern = 'XUI BRIGHTNESS (before|high|low) req=(\d+) applied=(\d+) err=(\d+) read=(\d+) dbv=(\d+)'
    foreach ($line in (Select-String -LiteralPath $log -Pattern $pattern)) {
        $m = $line.Matches[0].Groups
        $brightness[$m[1].Value] = [pscustomobject]@{
            Requests = [int]$m[2].Value
            Applied = [int]$m[3].Value
            Errors = [int]$m[4].Value
            Read = [int]$m[5].Value
            Panel = [int]$m[6].Value
        }
        Write-Output $line.Line
    }
    $passed = $brightness.Count -eq 3 -and
        @($brightness.Values | Where-Object { $_.Read -ne 1 -or $_.Applied -ne $_.Panel }).Count -eq 0 -and
        $brightness.before.Requests -lt $brightness.high.Requests -and
        $brightness.high.Requests -lt $brightness.low.Requests -and
        $brightness.high.Panel -gt $brightness.low.Panel -and
        $brightness.high.Errors -eq $brightness.before.Errors -and
        $brightness.low.Errors -eq $brightness.high.Errors
    Write-Output "Control Center late brightness verified=$passed"
} finally {
    # Keep a recovery checkpoint in RAM if a temporary boot could not restore rescue.
    $proof = Join-Path $ramRun 'rescue-restore.txt'
    if ((Test-Path -LiteralPath $proof -PathType Leaf) -and
        (Get-Content -Raw -LiteralPath $proof).Trim() -eq "restored_sha256=$expected") {
        $cleanup = @'
import re, shutil, sys
from pathlib import Path
path = Path(sys.argv[1])
assert path.parent == Path('/dev/shm') and path.resolve(strict=True) == path
assert re.fullmatch(r'bh547-wifi-test-[a-z0-9_]+', path.name)
shutil.rmtree(path)
'@
        $cleanup | wsl -d UniXNU-F -u root --exec python3 -B - $Stage
        if ($LASTEXITCODE -ne 0) { throw 'RAM-backed test staging cleanup failed' }
    }
}
