[CmdletBinding()]
param([ValidateSet("win")][string]$Target = "win")

$ErrorActionPreference = "Stop"
$Root = Split-Path -Parent $PSScriptRoot

function Find-Python {
    $candidates = @()
    if ($env:PROTOKOL_PYTHON) { $candidates += $env:PROTOKOL_PYTHON }
    $candidates += @("python3.12", "python3.11", "python")
    foreach ($candidate in $candidates) {
        if (-not (Get-Command $candidate -ErrorAction SilentlyContinue)) { continue }
        & $candidate -c "import sys; raise SystemExit(0 if sys.version_info >= (3, 11) else 1)" 2>$null
        if ($LASTEXITCODE -eq 0) { return $candidate }
    }
    throw "Python 3.11+ was not found. Set PROTOKOL_PYTHON to its executable path."
}

$Python = Find-Python
$VenvDir = Join-Path $Root "api\.venv"
$VenvPython = Join-Path $VenvDir "Scripts\python.exe"
if (-not (Test-Path $VenvPython)) {
    Write-Host "Creating venv: $VenvDir"
    & $Python -m venv $VenvDir
    if ($LASTEXITCODE -ne 0) { throw "Could not create the Python venv" }
}
& $VenvPython -c "import sys; raise SystemExit(0 if sys.version_info >= (3, 11) else 1)" 2>$null
if ($LASTEXITCODE -ne 0) { throw "api\.venv uses Python older than 3.11" }

Write-Host "node:   $(node -v)"
Write-Host "python: $(& $VenvPython -V)"

Push-Location (Join-Path $Root "web")
try {
    if (-not (Test-Path "node_modules")) { npm ci }
    if ($LASTEXITCODE -ne 0) { throw "npm ci failed in web" }
    npm run build
    if ($LASTEXITCODE -ne 0) { throw "Web build failed" }
} finally {
    Pop-Location
}

Push-Location (Join-Path $Root "api")
try {
    & $VenvPython -m pip install -q -r requirements.txt
    if ($LASTEXITCODE -ne 0) { throw "Python dependency install failed" }
    $prevPreference = $ErrorActionPreference
    $ErrorActionPreference = "Continue"
    & $VenvPython -c "import PyInstaller" 2>$null
    $ErrorActionPreference = $prevPreference
    if ($LASTEXITCODE -ne 0) {
        & $VenvPython -m pip install -q pyinstaller
        if ($LASTEXITCODE -ne 0) { throw "PyInstaller install failed" }
    }
    Remove-Item -Recurse -Force dist, build -ErrorAction SilentlyContinue
    & $VenvPython -m PyInstaller --noconfirm --clean protokol-api.spec
    if ($LASTEXITCODE -ne 0) { throw "PyInstaller failed" }
    if (-not (Test-Path "dist\protokol-api\protokol-api.exe")) {
        throw "PyInstaller did not produce dist\protokol-api\protokol-api.exe"
    }
    node "$Root\desktop\smoke-sidecar.mjs" "$Root\api\dist\protokol-api\protokol-api.exe" "$Root\web\dist"
    if ($LASTEXITCODE -ne 0) { throw "The built sidecar failed its startup smoke check" }
} finally {
    Pop-Location
}

Push-Location (Join-Path $Root "desktop")
try {
    if (-not (Test-Path "node_modules")) { npm ci }
    if ($LASTEXITCODE -ne 0) { throw "npm ci failed in desktop" }
    $env:CSC_IDENTITY_AUTO_DISCOVERY = "false"
    npx electron-builder --win dir --x64 --publish never
    if ($LASTEXITCODE -ne 0) { throw "electron-builder could not unpack the Windows app" }
    $AppDir = Join-Path (Get-Location) "release\win-unpacked"
    if (-not (Test-Path $AppDir)) { throw "Missing $AppDir" }
    npx electron-builder --win nsis --x64 --prepackaged $AppDir --publish never
    if ($LASTEXITCODE -ne 0) { throw "electron-builder could not create the NSIS installer" }
    $Installer = Get-ChildItem "release\protokol-*-x64.exe" | Sort-Object LastWriteTime -Descending | Select-Object -First 1
    if (-not $Installer) { throw "No Windows installer was produced" }
    Write-Host "Installer: $($Installer.FullName)"
} finally {
    Pop-Location
}
