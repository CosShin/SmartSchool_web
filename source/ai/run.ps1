param(
    [switch]$DebugView,
    [switch]$Headless,
    [switch]$Cpu
)

$ErrorActionPreference = 'Stop'
$projectPython = Join-Path $PSScriptRoot '.venv\Scripts\python.exe'
if (-not (Test-Path -LiteralPath $projectPython)) {
    throw 'Create .venv and install requirements first; see README.md'
}

# Set this before Python starts: the OpenCV Windows C runtime can ignore env updates
# made from inside Python. This is process-local, not a Windows system setting.
if (-not $env:OPENCV_FFMPEG_CAPTURE_OPTIONS) {
    $transport = $env:RTSP_TRANSPORT
    $envPath = Join-Path $PSScriptRoot '.env'
    if (-not $transport -and (Test-Path -LiteralPath $envPath)) {
        foreach ($line in (Get-Content -LiteralPath $envPath)) {
            if ($line -match '^\s*RTSP_TRANSPORT\s*=\s*["'']?(tcp|udp)["'']?\s*(#.*)?$') {
                $transport = $Matches[1]
            }
        }
    }
    if (-not $transport) { $transport = 'tcp' }
    if ($transport -notin @('tcp', 'udp')) { throw 'RTSP_TRANSPORT must be tcp or udp' }
    $env:OPENCV_FFMPEG_CAPTURE_OPTIONS = "rtsp_transport;$transport"
}

if ($DebugView -and $Headless) { throw 'Choose DebugView or Headless, not both' }
$arguments = @('-m', 'ai.main', '--serve')
if ($Headless) { $arguments += '--no-debug' }
else { $arguments += '--debug' }
if ($Cpu) { $arguments += @('--device', 'cpu') }

Push-Location -LiteralPath $PSScriptRoot
try {
    & $projectPython @arguments
    $runExitCode = $LASTEXITCODE
}
finally { Pop-Location }
exit $runExitCode
