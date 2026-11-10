param(
    [ValidateSet(8443, 10000)]
    [int]$Port = 8443,
    [switch]$Stop
)

$ErrorActionPreference = 'Stop'
$target = 'http://127.0.0.1:8000'
if (-not (Get-Command tailscale -ErrorAction SilentlyContinue)) {
    throw 'Install and sign in to Tailscale on this PC first.'
}
$status = tailscale status --json | ConvertFrom-Json
if ($LASTEXITCODE -ne 0 -or $status.BackendState -ne 'Running') { throw 'Connect Tailscale first.' }
$dnsName = $status.Self.DNSName.TrimEnd('.')
$endpoint = "${dnsName}:$Port"
$beforeText = tailscale serve status --json
if ($LASTEXITCODE -ne 0) { throw 'Cannot read Tailscale configuration.' }
$before = $beforeText | ConvertFrom-Json
$rule = $before.TCP."$Port"
$handlers = $before.Web.$endpoint.Handlers
if ($rule -and (-not $rule.HTTPS -or $handlers.'/'.Proxy -ne $target -or
        @($handlers.PSObject.Properties).Count -ne 1)) {
    throw "Port $Port belongs to another service. No configuration changed."
}
if ($Stop -and -not $rule) { Write-Host 'Public test link is already off.'; return }
if (-not $Stop) {
    $authStatus = 0
    try { $authStatus = [int](Invoke-WebRequest "$target/api/auth/me" -UseBasicParsing -TimeoutSec 5).StatusCode }
    catch {
        if ($_.Exception.Response) { $authStatus = [int]$_.Exception.Response.StatusCode }
        else { throw 'Start the dashboard with .\start.ps1 first.' }
    }
    if ($authStatus -ne 401) { throw 'Public sharing requires dashboard login (AUTH_ENABLED=true).' }
}
$audit = Join-Path $PSScriptRoot '.work\public-test'
New-Item -ItemType Directory -Path $audit -Force | Out-Null
$beforeText | Set-Content -LiteralPath (Join-Path $audit ("serve-before-{0}.json" -f (Get-Date -Format 'yyyyMMdd-HHmmss-fff'))) -Encoding utf8
if ($Stop) {
    & tailscale funnel --bg "--https=$Port" off
} else {
    # Only this port changes. Keep the existing private services on 443 and 8080.
    & tailscale funnel --bg --yes "--https=$Port" $target
}
if ($LASTEXITCODE -ne 0) { throw 'Funnel update failed. Follow the Tailscale enablement link if one was shown.' }
if (-not $Stop) {
    Write-Host "Public test: https://${endpoint}/#dashboard" -ForegroundColor Green
    Write-Host 'Viewers do not need Tailscale. Share a viewer account, not an administrator account.'
    Write-Host 'Stop public access: .\start-public-test.ps1 -Stop'
}
