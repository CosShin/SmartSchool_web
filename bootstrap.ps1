param(
    [ValidateSet('client','demo','real','stop','account','check','repair')]
    [string]$Action = 'client',
    [switch]$NoBrowser,
    [ValidateRange(0,65535)]
    [int]$Port = 0
)
$ErrorActionPreference = 'Stop'
$ProgressPreference = 'SilentlyContinue'
$root = $PSScriptRoot
$python = Join-Path $root 'runtime/python/python.exe'
$launcher = Join-Path $root 'launcher.py'
$env:PYTHONNOUSERSITE = '1'
$env:PYTHONUTF8 = '1'
$env:PYTHONIOENCODING = 'utf-8'
[Net.ServicePointManager]::SecurityProtocol = [Net.SecurityProtocolType]::Tls12

function Stop-OwnedServices {
    if ((Test-Path -LiteralPath $python) -and (Test-Path -LiteralPath (Join-Path $root 'data/processes.json'))) {
        & $python $launcher stop
        if ($LASTEXITCODE -ne 0) { throw 'Cannot stop this copy. Close its services before installing a runtime.' }
    }
}

try {
    if ($Action -eq 'client') {
        $connection = Get-Content -LiteralPath (Join-Path $root 'client-config.json') -Raw | ConvertFrom-Json
        $server = [Uri]$connection.server_url
        if (-not $server.IsAbsoluteUri -or $server.UserInfo -or $server.Query -or $server.Fragment -or
            ($server.Scheme -ne 'https' -and -not ($server.Scheme -eq 'http' -and $server.IsLoopback))) {
            throw 'Dia chi may chu khong hop le. May chu Internet phai dung HTTPS, khong kem mat khau trong URL.'
        }
        $base = $server.AbsoluteUri.TrimEnd('/')
        try {
            $info = Invoke-RestMethod -Uri "$base/api/client-info" -Method Get -TimeoutSec 10
        } catch {
            throw "May chu trung tam hien chua truy cap duoc: $base. Can bat may chu va ket noi Internet; chuong trinh se khong chuyen sang du lieu demo."
        }
        if ($info.application -ne 'smart-classroom' -or $info.version -ne 1) {
            throw 'Dia chi nay khong phai may chu Smart Classroom duoc ho tro.'
        }
        if ($info.mode -ne 'live') {
            throw 'May chu dang chay DEMO. Nguoi quan ly can bat che do thiet bi that; khong hien so lieu mo phong cho khach.'
        }
        if ($info.auth_required -ne $true) {
            throw 'May chu chua bat dang nhap. Nguoi quan ly can bat AUTH_ENABLED truoc khi cho khach truy cap.'
        }
        # Retire a previous local demo. Opening the dashboard on a server PC must not stop that server.
        $oldState = Join-Path $root 'data/processes.json'
        if (Test-Path -LiteralPath $oldState) {
            $old = Get-Content -LiteralPath $oldState -Raw | ConvertFrom-Json
            if ($old.mode -eq 'demo') { Stop-OwnedServices }
        }
        $dashboard = "$base/#dashboard"
        Write-Host "Dashboard that: $dashboard" -ForegroundColor Green
        Write-Host 'Khong can dien IP/MQTT/camera. Dang nhap tai khoan web da duoc cap.'
        if (-not $NoBrowser) { Start-Process -FilePath $dashboard | Out-Null }
        exit 0
    }
    if ($Action -eq 'stop') {
        Stop-OwnedServices
        exit 0
    }
    $manifest = Get-Content -LiteralPath (Join-Path $root 'runtime-manifest.json') -Raw | ConvertFrom-Json
    $full = $Action -in @('real','check','repair')
    $installed = $null
    $marker = Join-Path $root 'runtime/install-state.json'
    if (Test-Path -LiteralPath $marker) {
        try { $installed = Get-Content -LiteralPath $marker -Raw | ConvertFrom-Json } catch { $installed = $null }
    }
    $ready = (Test-Path -LiteralPath $python) -and $installed.version -eq $manifest.version -and (-not $full -or $installed.full_ai)
    if (-not $ready) {
        Stop-OwnedServices
        $asset = if ($full) { $manifest.full } else { $manifest.web }
        $cache = Join-Path $root '.cache'
        New-Item -ItemType Directory -Path $cache -Force | Out-Null
        $archive = Join-Path $cache $asset.filename
        $valid = $false
        if (Test-Path -LiteralPath $archive) {
            $valid = (Get-FileHash -LiteralPath $archive -Algorithm SHA256).Hash -eq $asset.sha256
        }
        if (-not $valid) {
            Write-Host "Downloading $($asset.filename) ($($asset.size_mb) MB). First run only." -ForegroundColor Cyan
            $temporary = "$archive.part"
            Invoke-WebRequest -UseBasicParsing -Uri $asset.url -OutFile $temporary -TimeoutSec 1800
            if ((Get-FileHash -LiteralPath $temporary -Algorithm SHA256).Hash -ne $asset.sha256) {
                throw 'Download checksum mismatch. Runtime was not installed; run START.cmd again.'
            }
            Move-Item -LiteralPath $temporary -Destination $archive -Force
        }
        Write-Host 'Installing bundled Python and libraries. Please wait...' -ForegroundColor Cyan
        Add-Type -AssemblyName System.IO.Compression.FileSystem
        $zip = [IO.Compression.ZipFile]::OpenRead($archive)
        $count = 0
        try {
            foreach ($entry in $zip.Entries) {
                if (-not $entry.FullName.StartsWith($asset.prefix, [StringComparison]::Ordinal)) { throw 'Unexpected archive root.' }
                $relative = $entry.FullName.Substring($asset.prefix.Length)
                # Source and local configuration stay from Git. Never overwrite receiver accounts or history.
                if (-not ($relative.StartsWith('runtime/') -or $relative.StartsWith('data/ai/models/') -or $relative.StartsWith('data/ai/addons/'))) { continue }
                if ($entry.FullName.EndsWith('/')) { continue }
                $target = [IO.Path]::GetFullPath((Join-Path $root $relative))
                if (-not $target.StartsWith($root.TrimEnd('\') + '\', [StringComparison]::OrdinalIgnoreCase)) { throw 'Unsafe path in archive.' }
                [IO.Directory]::CreateDirectory([IO.Path]::GetDirectoryName($target)) | Out-Null
                [IO.Compression.ZipFileExtensions]::ExtractToFile($entry, $target, $true)
                $count++
                if ($count % 2000 -eq 0) { Write-Host "Installed $count files..." }
            }
        } finally { $zip.Dispose() }
        @{version=$manifest.version; full_ai=$full; sha256=$asset.sha256} | ConvertTo-Json | Set-Content -LiteralPath $marker -Encoding UTF8
    }
    foreach ($name in @('live','ai')) {
        $config = Join-Path $root "config/$name.env"
        if (-not (Test-Path -LiteralPath $config)) {
            Copy-Item -LiteralPath (Join-Path $root "config/$name.env.example") -Destination $config
        }
    }
    $statePath = Join-Path $root 'data/processes.json'
    if ($Action -in @('demo','real') -and (Test-Path -LiteralPath $statePath)) {
        $state = Get-Content -LiteralPath $statePath -Raw | ConvertFrom-Json
        if ($state.mode -ne $Action) { Stop-OwnedServices }
    }
    $arguments = @($launcher, $Action)
    if ($NoBrowser) { $arguments += '--no-browser' }
    if ($Port -gt 0) { $arguments += @('--port', "$Port") }
    & $python @arguments
    exit $LASTEXITCODE
} catch {
    Write-Host $_.Exception.Message -ForegroundColor Red
    exit 1
}
