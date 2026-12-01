param(
    [Parameter(Mandatory)][ValidatePattern('^bh-547-[a-z0-9-]+$')][string]$Tag,
    [string]$PreviousLog
)

$ErrorActionPreference = 'Stop'
$run = Join-Path $PSScriptRoot "boot-full-image4-$Tag"
$raw = "F:/UniXNU/work-bh491/xylog-$Tag.bin"
$decoded = "F:/UniXNU/work-bh491/xylog-$Tag.txt"
$readLog = 'C:/Users/chiron/Documents/Codex/2026-11-21/15-ultra-xuanyuan-unixnu-24a446-c/work/bh227/read-log.ps1'
if (Test-Path -LiteralPath $raw) { throw 'This run already has a raw log' }
& pwsh -NoProfile -ExecutionPolicy Bypass -File $readLog -Out $raw
if ($LASTEXITCODE -ne 0) { throw 'Could not pull the current XYLOG' }

function Hash-Block([byte[]]$Data, [int]$Block) {
    $at = $Block * 4096
    [Convert]::ToHexString([Security.Cryptography.SHA256]::HashData([byte[]]$Data[$at..($at+4095)])).ToLowerInvariant()
}

$bytes = [IO.File]::ReadAllBytes($raw)
if ($bytes.Length -ne 33554432) { throw 'Unexpected XYLOG length' }
$panicBefore = Join-Path $run 'panic-before.sha256'
if (Test-Path -LiteralPath $panicBefore) {
    $oldPanic = (Get-Content -Raw -LiteralPath $panicBefore).Trim()
    $newPanic = Hash-Block $bytes 5132
    $newPanic | Set-Content -LiteralPath (Join-Path $run 'panic-after.sha256')
    $offset = 5132 * 4096
    if ($newPanic -ne $oldPanic -and [Text.Encoding]::ASCII.GetString($bytes, $offset, 8) -eq 'XYPAN001') {
        [Text.Encoding]::ASCII.GetString($bytes, $offset, 4096).Split([char]0)[0] |
            Set-Content -LiteralPath (Join-Path $run 'panic-record.txt')
    }
}
$checkpointBefore = Join-Path $run 'ufs-reset-before.sha256'
if (Test-Path -LiteralPath $checkpointBefore) {
    $previous = (Get-Content -Raw -LiteralPath $checkpointBefore).Trim()
    $offset = 8190 * 4096
    $checkpoint = [ordered]@{
        before = $previous
        after = Hash-Block $bytes 8190
        fresh = $false
    }
    if ($checkpoint.before -ne $checkpoint.after -and
        [Text.Encoding]::ASCII.GetString($bytes, $offset, 8) -eq 'XURST001') {
        $tick = [BitConverter]::ToUInt64($bytes, $offset + 8)
        $phase = [BitConverter]::ToUInt32($bytes, $offset + 16)
        if ($tick -gt 0 -and $phase -in 1, 2, 3, 4, 5, 6, 7, 8) {
            $checkpoint.fresh = $true
            $checkpoint.tick = $tick
            $checkpoint.phase = $phase
            $checkpoint.stage = [Text.Encoding]::ASCII.GetString($bytes, $offset + 20, 64).Split([char]0)[0]
        }
    }
    $checkpoint | ConvertTo-Json | Set-Content -LiteralPath (Join-Path $run 'ufs-reset-checkpoint.json')
}

$previousHeader = (Get-Content -Raw -LiteralPath (Join-Path $run 'xylog-before-header.sha256')).Trim()
$currentHeader = Hash-Block $bytes 0
$currentHeader | Set-Content -LiteralPath (Join-Path $run 'xylog-after-header.sha256')
if ($currentHeader -eq $previousHeader) { throw 'XYLOG header matches the preceding boot' }

$decoder = '/mnt/f/UniXNU/work-bh472/decode_xylog.py'
& wsl -d UniXNU-F -u root -- python3 -B $decoder --current "/mnt/f/UniXNU/work-bh491/xylog-$Tag.bin" "/mnt/f/UniXNU/work-bh491/xylog-$Tag.txt"
if ($LASTEXITCODE -ne 0) { throw "Could not decode the current round slots in $decoded" }
(Get-FileHash -Algorithm SHA256 -LiteralPath $decoded).Hash.ToLowerInvariant() |
    Set-Content -LiteralPath (Join-Path $run 'xylog-decoded.sha256')

$shotRecord = Join-Path $run 'shot-before-header.sha256'
$oldShot = if (Test-Path -LiteralPath $shotRecord) {
    (Get-Content -Raw -LiteralPath $shotRecord).Trim()
} else {
    $previous = [IO.File]::ReadAllBytes($PreviousLog)
    if ((Hash-Block $previous 0) -ne $previousHeader) { throw 'Provided previous log does not match the preboot header' }
    Hash-Block $previous 6548
}
$shotOffset = 6548 * 4096
if ([Text.Encoding]::ASCII.GetString($bytes, $shotOffset, 8) -ne 'XSHOT001' -or (Hash-Block $bytes 6548) -eq $oldShot) {
    Write-Output 'No fresh half-resolution screenshot was written'
    return
}
$shotTick = [BitConverter]::ToUInt64($bytes, $shotOffset + 8)
$bootTick = [BitConverter]::ToUInt64($bytes, 16)
if ($shotTick -eq 0 -or $shotTick -gt $bootTick) { throw 'Screenshot timestamp is outside the current boot' }
& pwsh -NoProfile -File 'F:/UniXNU/work-bh472/extract-shot.ps1' -Bin $raw -Out (Join-Path $run 'scanout.png') -Slot half
if ($LASTEXITCODE -ne 0) { throw 'Could not extract the screenshot' }

