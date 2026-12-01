param(
    [ValidatePattern('^bh-547-[a-z0-9-]+$')][string]$Source = 'bh-547-ipad11-settings-wifinet4',
    [ValidatePattern('^bh-547-[a-z0-9-]+$')][string]$Tag = 'bh-547-ipad11-settings-wifinet4-r2'
)
# 原样重跑一个已打包镜像：复制打包产物 -> 上机 -> 拉取并解码 XYLOG -> 输出摘要。
# 必须在 PowerShell 7 (pwsh) 中运行。
$ErrorActionPreference = 'Stop'
if ($PSVersionTable.PSVersion.Major -lt 7) { throw 'Run this script with pwsh (PowerShell 7), not powershell.exe' }

$src = Join-Path $PSScriptRoot "boot-full-image4-$Source"
$dst = Join-Path $PSScriptRoot "boot-full-image4-$Tag"
$summary = Join-Path $PSScriptRoot "auto-rerun-$Tag.txt"
if (!(Test-Path -LiteralPath $src)) { throw "Source image not found: $src" }
if (Test-Path -LiteralPath (Join-Path $dst 'device-result.json')) { throw "$Tag already has a result" }

# 只复制打包产物，不复制上一次上机留下的结果和日志
New-Item -ItemType Directory -Force -Path $dst | Out-Null
$packFiles = 'boot.img','boot.json','data-volatile.json','esp.img','kernel-checksum.txt',
             'kernel.macho.adt.orig','kernel.macho.adt.patched','prelink.json','sha256.txt','unixnu.toml'
foreach ($f in $packFiles) {
    $p = Join-Path $src $f
    if (Test-Path -LiteralPath $p) { Copy-Item -LiteralPath $p -Destination $dst -Force }
}
Push-Location $dst
try {
    foreach ($line in Get-Content -LiteralPath 'sha256.txt') {
        $want, $name = $line -split '\s+', 2
        $got = (Get-FileHash -Algorithm SHA256 -LiteralPath $name).Hash.ToLowerInvariant()
        if ($got -ne $want) { throw "SHA mismatch for $name after copy" }
    }
} finally { Pop-Location }
"[$(Get-Date -Format s)] copied $Source -> $Tag, sha256 verified" | Set-Content -LiteralPath $summary

# 上机（run-unattended.ps1 自身会校验 rescue 恢复到基线，不一致会直接报错）
& (Join-Path $PSScriptRoot 'run-unattended.ps1') -Tag $Tag
"[$(Get-Date -Format s)] run-unattended finished" | Add-Content -LiteralPath $summary

# 拉取并解码 XYLOG
& (Join-Path $PSScriptRoot 'collect-display.ps1') -Tag $Tag
"[$(Get-Date -Format s)] collect-display finished" | Add-Content -LiteralPath $summary

# 摘要：头部、Wi-Fi 关键行、wifi-net 请求的去重结果
$log = "F:/UniXNU/work-bh491/xylog-$Tag.txt"
$lines = Get-Content -LiteralPath $log
'--- header ---' | Add-Content -LiteralPath $summary
$lines | Select-Object -First 1 | Add-Content -LiteralPath $summary
'--- wifi ---' | Add-Content -LiteralPath $summary
$lines | Where-Object { $_ -match 'XWIFI (S1 START|FAIL|START|START_FAIL|SCAN_DONE|BSS #0 |CTRL_SCAN_REP)|driver start failed' } |
    Add-Content -LiteralPath $summary
'--- wifi-net (unique) ---' | Add-Content -LiteralPath $summary
$lines | Where-Object { $_ -match 'wifi-net:' } |
    ForEach-Object { ($_ -replace '.*wifi-net: ', '') -replace 'request \d+: ', '' } |
    Sort-Object -Unique | Add-Content -LiteralPath $summary
Get-Content -LiteralPath (Join-Path $dst 'device-result.json') | Add-Content -LiteralPath $summary
"[$(Get-Date -Format s)] DONE" | Add-Content -LiteralPath $summary
Write-Output "Summary: $summary"
