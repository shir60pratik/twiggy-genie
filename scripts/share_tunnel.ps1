#requires -Version 5.1
<#
.SYNOPSIS
  Expose the Twiggy Genie Docker Compose stack on public HTTPS URLs with Cloudflare Quick Tunnels.

.DESCRIPTION
  Starts one account-less cloudflared quick tunnel per service (web, API, MCP), recreates the
  api and mcp containers with CORS_ORIGINS including the web tunnel origin, rebuilds the web
  image with NEXT_PUBLIC_API_URL / NEXT_PUBLIC_MCP_URL pointing at the tunnels, and prints the
  public URLs.

  Quick-tunnel hostnames are random and ephemeral: they stop working if the cloudflared
  processes stop, or if the machine sleeps / loses network for an extended period. Re-run this
  script to get fresh URLs. Use -Stop to stop the tunnel processes started by the last run.

  The Compose stack (db, api, mcp, web) must already be running (`docker compose up -d`).

.EXAMPLE
  ./scripts/share_tunnel.ps1

.EXAMPLE
  ./scripts/share_tunnel.ps1 -Stop
#>
[CmdletBinding()]
param(
    [string]$CloudflaredPath = (Join-Path $env:TEMP "opencode\cloudflared.exe"),
    [string]$LogDir = (Join-Path $env:TEMP "twiggy-genie-tunnels"),
    [int]$ApiPort = 8000,
    [int]$McpPort = 8001,
    [int]$WebPort = 3000,
    [string]$CloudflaredVersion = "2026.12.2",
    [switch]$Stop
)

$ErrorActionPreference = "Stop"
$projectDir = Split-Path -Parent $PSScriptRoot
$stateFile = Join-Path $LogDir "tunnels.json"

function Get-SavedTunnels {
    if (Test-Path $stateFile) {
        try { return Get-Content $stateFile -Raw | ConvertFrom-Json } catch { return $null }
    }
    return $null
}

function Stop-SavedTunnels {
    $saved = Get-SavedTunnels
    if (-not $saved) {
        Write-Host "No saved tunnel state at $stateFile"
        return
    }
    foreach ($p in @($saved.processes)) {
        if ($p.pid) {
            $proc = Get-Process -Id $p.pid -ErrorAction SilentlyContinue
            if ($proc -and $proc.ProcessName -eq "cloudflared") {
                Stop-Process -Id $p.pid -Force -ErrorAction SilentlyContinue
                Write-Host "Stopped cloudflared pid $($p.pid) ($($p.service))"
            }
        }
    }
    Remove-Item $stateFile -Force -ErrorAction SilentlyContinue
}

if ($Stop) {
    Stop-SavedTunnels
    exit 0
}

if (-not (Test-Path $CloudflaredPath)) {
    Write-Host "Downloading cloudflared $CloudflaredVersion to $CloudflaredPath ..."
    New-Item -ItemType Directory -Force -Path (Split-Path -Parent $CloudflaredPath) | Out-Null
    $url = "https://github.com/cloudflare/cloudflared/releases/download/$CloudflaredVersion/cloudflared-windows-amd64.exe"
    & curl.exe -sSL --retry 3 -o $CloudflaredPath $url
    if ($LASTEXITCODE -ne 0 -or -not (Test-Path $CloudflaredPath)) {
        throw "Failed to download cloudflared from $url"
    }
}
& $CloudflaredPath --version 2>&1 | Select-Object -First 1

# Replace tunnels from a previous run of this script.
Stop-SavedTunnels
New-Item -ItemType Directory -Force -Path $LogDir | Out-Null

$services = @(
    @{ Service = "api"; Port = $ApiPort },
    @{ Service = "mcp"; Port = $McpPort },
    @{ Service = "web"; Port = $WebPort }
)

$processes = @()
foreach ($svc in $services) {
    $outLog = Join-Path $LogDir ("tunnel-{0}.log" -f $svc.Service)
    $errLog = Join-Path $LogDir ("tunnel-{0}.err.log" -f $svc.Service)
    Remove-Item $outLog, $errLog -Force -ErrorAction SilentlyContinue
    $cfArgs = @("tunnel", "--url", "http://localhost:$($svc.Port)", "--no-autoupdate", "--protocol", "http2")
    $proc = Start-Process -FilePath $CloudflaredPath -ArgumentList $cfArgs -WindowStyle Hidden -PassThru `
        -RedirectStandardOutput $outLog -RedirectStandardError $errLog
    $processes += [pscustomobject]@{ service = $svc.Service; pid = $proc.Id; out = $outLog; err = $errLog }
    Write-Host "Started cloudflared for $($svc.Service) on localhost:$($svc.Port) (pid $($proc.Id))"
}

function Get-TunnelUrl {
    param([string]$Service, [string]$OutLog, [string]$ErrLog, [int]$TimeoutSeconds = 90)
    $deadline = (Get-Date).AddSeconds($TimeoutSeconds)
    while ((Get-Date) -lt $deadline) {
        foreach ($f in @($OutLog, $ErrLog)) {
            if (Test-Path $f) {
                $found = Select-String -Path $f -Pattern "https://[a-z0-9-]+\.trycloudflare\.com" -AllMatches -ErrorAction SilentlyContinue |
                    ForEach-Object { $_.Matches.Value } | Select-Object -Unique -First 1
                if ($found) { return $found }
            }
        }
        Start-Sleep -Milliseconds 700
    }
    throw "Timed out waiting for the $Service tunnel URL. See $ErrLog"
}

$urls = @{}
foreach ($p in $processes) {
    $urls[$p.service] = Get-TunnelUrl -Service $p.service -OutLog $p.out -ErrLog $p.err
    Write-Host "$($p.service): $($urls[$p.service])"
}
$state = [pscustomobject]@{
    created_at = (Get-Date).ToUniversalTime().ToString("o")
    web        = $urls.web
    api        = $urls.api
    mcp        = "$($urls.mcp)/mcp"
    project    = $projectDir
    processes  = $processes
}
$state | ConvertTo-Json -Depth 5 | Set-Content -Path $stateFile -Encoding UTF8

function Wait-Healthy {
    param([string]$Service, [int]$TimeoutSeconds = 180)
    $deadline = (Get-Date).AddSeconds($TimeoutSeconds)
    while ((Get-Date) -lt $deadline) {
        $id = (& docker compose ps -q $Service 2>$null | Select-Object -First 1)
        if ($id) {
            $status = (& docker inspect --format "{{if .State.Health}}{{.State.Health.Status}}{{else}}{{.State.Status}}{{end}}" $id 2>$null)
            if ($status -eq "healthy") { return }
        }
        Start-Sleep -Seconds 2
    }
    throw "Timed out waiting for the $Service container to become healthy"
}

function Invoke-Compose {
    param([string[]]$ComposeArgs)
    & docker compose @ComposeArgs
    if ($LASTEXITCODE -ne 0) { throw "docker compose $($ComposeArgs -join ' ') failed with exit code $LASTEXITCODE" }
}

Push-Location $projectDir
try {
    Write-Host "Recreating api and mcp with CORS_ORIGINS including $($urls.web) ..."
    $env:CORS_ORIGINS = "http://localhost:3000,http://127.0.0.1:3000,$($urls.web)"
    Invoke-Compose -ComposeArgs @("up", "-d", "--force-recreate", "api", "mcp")
    Wait-Healthy -Service "api"
    Wait-Healthy -Service "mcp"

    Write-Host "Rebuilding web with NEXT_PUBLIC_API_URL=$($urls.api) and NEXT_PUBLIC_MCP_URL=$($urls.mcp)/mcp ..."
    $env:NEXT_PUBLIC_API_URL = $urls.api
    $env:NEXT_PUBLIC_MCP_URL = "$($urls.mcp)/mcp"
    Invoke-Compose -ComposeArgs @("build", "web")
    Invoke-Compose -ComposeArgs @("up", "-d", "web")
    Wait-Healthy -Service "web"
} finally {
    Pop-Location
}

function Test-PublicUrl {
    param([string]$Url, [int]$Attempts = 8)
    for ($i = 1; $i -le $Attempts; $i++) {
        try {
            $r = Invoke-WebRequest -UseBasicParsing -Uri $Url -TimeoutSec 20 -MaximumRedirection 0 -ErrorAction Stop
            if ($r.StatusCode -ge 200 -and $r.StatusCode -lt 400) { return $true }
        } catch {
            $resp = $_.Exception.Response
            if ($resp -and [int]$resp.StatusCode -lt 500) { return $true }
        }
        Start-Sleep -Seconds 3
    }
    return $false
}

$apiOk = Test-PublicUrl -Url "$($urls.api)/health"
$webOk = Test-PublicUrl -Url "$($urls.web)/"
Write-Host ""
Write-Host "Twiggy Genie public demo URLs (ephemeral Cloudflare Quick Tunnels):"
Write-Host "  Web : $($urls.web)  [$(if ($webOk) { 'reachable' } else { 'not reachable yet - retry shortly' })]"
Write-Host "  API : $($urls.api)  [$(if ($apiOk) { 'reachable' } else { 'not reachable yet - retry shortly' })]"
Write-Host "  MCP : $($urls.mcp)/mcp"
Write-Host ""
Write-Host "Saved to $stateFile. Stop tunnels with: ./scripts/share_tunnel.ps1 -Stop"
