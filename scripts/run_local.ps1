param(
    [switch]$RebuildOnly,
    [switch]$FullBackfill,
    [switch]$Push,
    [switch]$UseSystemProxy,
    [switch]$SkipShsDividend,
    [switch]$SkipMicrocap,
    [string]$Only = "",
    [string]$Proxy = "",
    [double]$DelayMin = 0.35,
    [double]$DelayMax = 0.75
)

$ErrorActionPreference = "Stop"
[Console]::OutputEncoding = [System.Text.Encoding]::UTF8
$env:PYTHONUTF8 = "1"

$RepoRoot = Split-Path -Parent $PSScriptRoot
Set-Location $RepoRoot

$pyArgs = @("scripts/fetch_and_build.py", "--delay-min", "$DelayMin", "--delay-max", "$DelayMax")
if ($RebuildOnly) { $pyArgs += "--rebuild-only" }
if ($FullBackfill) { $pyArgs += "--full-backfill" }
if ($UseSystemProxy) { $pyArgs += "--use-system-proxy" }
if ($Only -ne "") { $pyArgs += @("--only", $Only) }
if ($Proxy -ne "") { $pyArgs += @("--proxy", $Proxy) }

Write-Host "Running: python $($pyArgs -join ' ')" -ForegroundColor Cyan
& python @pyArgs
$exitCode = $LASTEXITCODE
if ($exitCode -ne 0) {
    Write-Error "fetch_and_build.py exited with code $exitCode"
    exit $exitCode
}

if ((-not $SkipShsDividend) -and ($Only -eq "")) {
    $shsArgs = @("scripts/fetch_shs_dividend.py")
    if ($RebuildOnly) { $shsArgs += "--rebuild-only" }
    if ($UseSystemProxy) { $shsArgs += "--use-system-proxy" }
    if ($Proxy -ne "") { $shsArgs += @("--proxy", $Proxy) }
    Write-Host "Running: python $($shsArgs -join ' ')" -ForegroundColor Cyan
    & python @shsArgs
    $shsExit = $LASTEXITCODE
    if ($shsExit -ne 0) {
        Write-Error "fetch_shs_dividend.py exited with code $shsExit"
        exit $shsExit
    }
}

if ((-not $SkipMicrocap) -and ($Only -eq "")) {
    $mcArgs = @("scripts/fetch_microcap.py")
    if ($RebuildOnly) { $mcArgs += "--rebuild-only" }
    if ($UseSystemProxy) { $mcArgs += "--use-system-proxy" }
    if ($Proxy -ne "") { $mcArgs += @("--proxy", $Proxy) }
    Write-Host "Running: python $($mcArgs -join ' ')" -ForegroundColor Cyan
    & python @mcArgs
    $mcExit = $LASTEXITCODE
    if ($mcExit -ne 0) {
        Write-Error "fetch_microcap.py exited with code $mcExit"
        exit $mcExit
    }
}

if ($Push) {
    $changes = git status --porcelain data/ docs/
    if (-not $changes) {
        Write-Host "No changes in data/ or docs/, nothing to commit." -ForegroundColor Yellow
        exit 0
    }
    $meta = Get-Content -Path "data/fetch_meta.json" -Encoding UTF8 | ConvertFrom-Json
    $latest = if ($meta.latest_trade_date) { $meta.latest_trade_date } else { "unknown" }
    $status = if ($meta.last_fetch.status) { $meta.last_fetch.status } else { "ok" }
    git add data/ docs/
    git commit -m "data: update crowding for $latest ($status)"
    git push
    if ($LASTEXITCODE -ne 0) {
        Write-Error "git push failed."
        exit $LASTEXITCODE
    }
    Write-Host "Pushed updated crowding dashboard ($latest)." -ForegroundColor Green
}
