$ErrorActionPreference = "Stop"
$ProjectRoot = Split-Path -Parent $MyInvocation.MyCommand.Path
Set-Location $ProjectRoot

$VenvPy = Join-Path $ProjectRoot ".venv\Scripts\python.exe"
$AltVenvPy = Join-Path (Split-Path -Parent $ProjectRoot) "yt-search-downloader\.venv\Scripts\python.exe"

if (Test-Path $VenvPy) {
    & $VenvPy main.py
} elseif (Test-Path $AltVenvPy) {
    & $AltVenvPy main.py
} else {
    python main.py
}
