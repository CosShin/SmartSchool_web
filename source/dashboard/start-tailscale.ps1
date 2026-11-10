param(
    [ValidateRange(1024, 65535)]
    [int]$Port = 8080,
    [switch]$Stop
)

$ErrorActionPreference = 'Stop'
$target = 'http://127.0.0.1:8000'
if (-not (Get-Command tailscale -ErrorAction SilentlyContinue)) {
    throw 'Install and sign in to Tailscale first.'
}
$statusText = tailscale status --json
if ($LASTEXITCODE -ne 0) { throw 'Cannot read Tailscale status.' }
$status = $statusText | ConvertFrom-Json
if ($status.BackendState -ne 'Running') { throw 'Connect Tailscale first.' }
$dnsName = $status.Self.DNSName.TrimEnd('.')
$endpoint = "${dnsName}:$Port"
$beforeText = tailscale serve status --json
if ($LASTEXITCODE -ne 0) { throw 'Cannot read Tailscale Serve configuration.' }
$before = $beforeText | ConvertFrom-Json
$portRule = $before.TCP."$Port"
$handlers = $before.Web.$endpoint.Handlers
if ($portRule -and (-not $portRule.HTTP -or $handlers.'/'.Proxy -ne $target -or
        @($handlers.PSObject.Properties).Count -ne 1)) {
    throw "Tailscale port $Port is already used by another service. Choose another -Port."
}
if ($Stop -and -not $portRule) {
    Write-Host 'Dashboard sharing is already off.'
    return
}
if (-not $Stop) {
    # A new, unauthenticated request must be rejected before sharing the real dashboard.
    $authStatus = 0
    try {
        $authStatus = [int](Invoke-WebRequest "$target/api/auth/me" -UseBasicParsing -TimeoutSec 5).StatusCode
    } catch {
        if ($_.Exception.Response) { $authStatus = [int]$_.Exception.Response.StatusCode }
        else { throw 'Start the dashboard with .\start.ps1 before enabling sharing.' }
    }
    if ($authStatus -ne 401) { throw 'Dashboard must require login (AUTH_ENABLED=true) before sharing.' }
}
$backupDirectory = Join-Path $PSScriptRoot '.work\tailscale'
New-Item -ItemType Directory -Path $backupDirectory -Force | Out-Null
$backupFile = Join-Path $backupDirectory ("serve-before-{0}.json" -f (Get-Date -Format 'yyyyMMdd-HHmmss-fff'))
$beforeText | Set-Content -LiteralPath $backupFile -Encoding utf8
if ($Stop) {
    & tailscale serve --bg "--http=$Port" off
} else {
    # HTTP inside the encrypted tailnet also allows the Pi's HTTP WebRTC iframe.
    # Only this port is added; existing Serve ports are preserved. Never enable Funnel here.
    & tailscale serve --bg --yes "--http=$Port" $target
}
if ($LASTEXITCODE -ne 0) { throw 'Tailscale Serve update failed.' }
if (-not $Stop) {
    Write-Host "Dashboard: http://${endpoint}/#dashboard" -ForegroundColor Green
    Write-Host 'Remote viewers must connect to the tailnet and be allowed to reach both this PC and the Pi.'
}
