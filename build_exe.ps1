$ErrorActionPreference = "Stop"

$ProjectRoot = Split-Path -Parent $MyInvocation.MyCommand.Path
Set-Location $ProjectRoot

$VenvPython = Join-Path $ProjectRoot ".venv\Scripts\python.exe"
$SharedVenvPython = "C:\Users\SingedBeet\.gemini\antigravity\scratch\yt-search-downloader\.venv\Scripts\python.exe"

if (Test-Path $VenvPython) {
    $BuildPython = $VenvPython
} elseif (Test-Path $SharedVenvPython) {
    $BuildPython = $SharedVenvPython
} else {
    Write-Host "Creating virtual environment (.venv)..."
    python -m venv .venv
    $BuildPython = $VenvPython
    & $BuildPython -m pip install --upgrade pip
    & (Join-Path $ProjectRoot ".venv\Scripts\pip.exe") install -r requirements.txt
}

Write-Host "Using Python: $BuildPython"

$IconPath = Join-Path $ProjectRoot "app.ico"
if (-not (Test-Path $IconPath)) {
    & $BuildPython generate_icon.py
}

$BinDir = Join-Path $ProjectRoot "bin"
New-Item -ItemType Directory -Force -Path $BinDir | Out-Null
foreach ($tool in @("ffmpeg", "ffprobe", "ffplay")) {
    $LocalPath = Join-Path $BinDir "$tool.exe"
    if (-not (Test-Path $LocalPath)) {
        $SysCmd = Get-Command $tool -ErrorAction SilentlyContinue
        if ($SysCmd) {
            Copy-Item $SysCmd.Source $LocalPath -Force
            Write-Host "Bundled $tool.exe into bin\"
        }
    }
}

$NuitkaOut = Join-Path $env:TEMP "FrameForge_nuitka_build"
New-Item -ItemType Directory -Force -Path $NuitkaOut | Out-Null
$DistDir = Join-Path $ProjectRoot "dist"
New-Item -ItemType Directory -Force -Path $DistDir | Out-Null

$NuitkaArgs = @(
    "-m", "nuitka",
    "--onefile",
    "--onefile-cache-mode=cached",
    "--onefile-tempdir-spec={CACHE_DIR}/FrameForge/1.0.0",
    "--mingw64",
    "--assume-yes-for-downloads",
    "--jobs=4",
    "--enable-plugin=pyside6",
    "--include-package=pages",
    "--nofollow-import-to=PySide6.QtWebEngineCore,PySide6.QtWebEngineWidgets,PySide6.QtWebEngineQuick,PySide6.QtQml,PySide6.QtQuick",
    "--windows-console-mode=disable",
    "--product-name=FrameForge",
    "--company-name=Oajdeept || SingedBeet",
    "--copyright=© Oajdeept || SingedBeet",
    "--file-description=FrameForge Beta - FFmpeg Studio by Oajdeept || SingedBeet",
    "--file-version=1.0.0.0",
    "--product-version=1.0.0.0",
    "--output-dir=$NuitkaOut",
    "--output-filename=FrameForge.exe"
)

if (Test-Path $IconPath) {
    $NuitkaArgs += "--windows-icon-from-ico=$IconPath"
    $NuitkaArgs += "--include-data-files=$IconPath=app.ico"
}

$NuitkaArgs += "main.py"

Write-Host "Building standalone FrameForge.exe with Nuitka..."
& $BuildPython @NuitkaArgs
if ($LASTEXITCODE -ne 0) {
    throw "Nuitka build failed with exit code $LASTEXITCODE"
}

$BuiltExe = Join-Path $NuitkaOut "FrameForge.exe"
Copy-Item $BuiltExe (Join-Path $ProjectRoot "FrameForge.exe") -Force
Copy-Item $BuiltExe (Join-Path $DistDir "FrameForge.exe") -Force
Write-Host "Done! Built FrameForge.exe (root + dist\)"
