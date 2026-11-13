param(
    [string]$Archive = (Join-Path $PSScriptRoot 'server-setup.zip'),
    [switch]$ImportOnly
)

$ErrorActionPreference = 'Stop'
$root = $PSScriptRoot
try {
    if (-not (Test-Path -LiteralPath $Archive -PathType Leaf)) {
        throw 'Dat goi server-setup.zip nguoi quan ly gui rieng vao thu muc nay, roi chay SETUP_SERVER.cmd.'
    }
    Add-Type -AssemblyName System.IO.Compression.FileSystem
    $zip = [IO.Compression.ZipFile]::OpenRead([IO.Path]::GetFullPath($Archive))
    $contents = @{}
    try {
        $allowed = @('server-setup.json', 'config/live.env', 'config/ai.env')
        if ($zip.Entries.Count -ne $allowed.Count) { throw 'Goi cau hinh khong hop le.' }
        foreach ($entry in $zip.Entries) {
            if ($entry.FullName -cnotin $allowed -or $contents.ContainsKey($entry.FullName) -or $entry.Length -gt 65536) {
                throw 'Goi cau hinh co tep khong hop le.'
            }
            $stream = $entry.Open()
            $memory = New-Object IO.MemoryStream
            try {
                $buffer = New-Object byte[] 4096
                while (($read = $stream.Read($buffer, 0, $buffer.Length)) -gt 0) {
                    if ($memory.Length + $read -gt 65536) { throw 'Tep cau hinh qua lon.' }
                    $memory.Write($buffer, 0, $read)
                }
                $contents[$entry.FullName] = $memory.ToArray()
            } finally { $stream.Dispose(); $memory.Dispose() }
        }
    } finally { $zip.Dispose() }
    $manifest = [Text.Encoding]::UTF8.GetString($contents['server-setup.json']) | ConvertFrom-Json
    if ($manifest.application -ne 'smart-classroom-server-setup' -or $manifest.version -ne 1) {
        throw 'Goi cau hinh khong dung phien ban Smart Classroom.'
    }
    foreach ($name in @('config/live.env', 'config/ai.env')) {
        $sha = [Security.Cryptography.SHA256]::Create()
        try { $hash = ([BitConverter]::ToString($sha.ComputeHash($contents[$name]))).Replace('-', '').ToLowerInvariant() }
        finally { $sha.Dispose() }
        if ($hash -cne $manifest.files.$name) { throw 'Goi cau hinh bi hong; hay nhan lai goi tu nguoi quan ly.' }
    }
    # Validate the whole package before touching local settings or stopping this copy.
    if (-not $ImportOnly) {
        & (Join-Path $root 'bootstrap.ps1') -Action stop
        if ($LASTEXITCODE -ne 0) { throw 'Khong dung duoc dich vu cua ban sao nay.' }
    }
    $config = Join-Path $root 'config'
    [IO.Directory]::CreateDirectory($config) | Out-Null
    $backup = Join-Path $root ('data/setup-backups/' + (Get-Date -Format 'yyyyMMdd-HHmmss-fff'))
    foreach ($name in @('config/live.env', 'config/ai.env')) {
        $target = Join-Path $root $name
        if (Test-Path -LiteralPath $target) {
            [IO.Directory]::CreateDirectory($backup) | Out-Null
            Copy-Item -LiteralPath $target -Destination (Join-Path $backup ([IO.Path]::GetFileName($target)))
        }
        [IO.File]::WriteAllBytes($target, $contents[$name])
    }
    Write-Host 'Da nhap cau hinh Pi, MQTT va camera. Khong can dien lai mat khau thiet bi.' -ForegroundColor Green
    Write-Host 'May nay can ket noi Tailscale va duoc phep truy cap Pi. Tai khoan admin web se duoc tao rieng o lan dau.'
    if (-not $ImportOnly) {
        & (Join-Path $root 'bootstrap.ps1') -Action real
        exit $LASTEXITCODE
    }
    exit 0
} catch {
    Write-Host $_.Exception.Message -ForegroundColor Red
    exit 1
}
