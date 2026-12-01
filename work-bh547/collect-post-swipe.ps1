param([Parameter(Mandatory)][ValidatePattern('^bh-547-[a-z0-9-]+$')][string]$Tag)

$ErrorActionPreference = 'Stop'
$run = "F:/UniXNU/work-bh547/boot-full-image4-$Tag"
$raw = "F:/UniXNU/work-bh491/xylog-$Tag.bin"
$data = [IO.File]::ReadAllBytes($raw)
$offset = 7679 * 4096
$magic = [Text.Encoding]::ASCII.GetString($data, $offset, 8)
$before = (Get-Content -Raw -LiteralPath "$run/quarter-before-header.sha256").Trim()
$header = [byte[]]$data[$offset..($offset + 4095)]
$current = [Convert]::ToHexString([Security.Cryptography.SHA256]::HashData($header)).ToLowerInvariant()
if ($magic -ne 'XSHOT001' -or $current -eq $before) {
    Write-Output 'No fresh post-swipe screenshot was written'
    return
}
$tick = [BitConverter]::ToUInt64($data, $offset + 8)
$latest = [BitConverter]::ToUInt64($data, 16)
if ($tick -eq 0 -or $tick -gt $latest) { throw 'Post-swipe timestamp is outside the current boot' }
& pwsh -NoProfile -File 'F:/UniXNU/work-bh472/extract-shot.ps1' -Bin $raw -Out "$run/post-swipe.png" -Slot quarter
if ($LASTEXITCODE -ne 0) { throw 'Could not extract the post-swipe screenshot' }

