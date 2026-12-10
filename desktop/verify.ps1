[CmdletBinding()]
param(
    [string]$AppDir = "",
    [string]$ModelsDir = ""
)

$ErrorActionPreference = "Stop"
$Root = Split-Path -Parent $PSScriptRoot
$script:Passed = 0

function Pass([string]$Message) {
    $script:Passed++
    Write-Host "PASS $Message"
}

if (-not $AppDir) {
    $AppDir = Join-Path $Root "desktop\release\win-unpacked"
}
if (-not $ModelsDir) {
    $ModelsDir = Join-Path $Root "models"
}

$Exe = Join-Path $AppDir "protokol.exe"
$Sidecar = Join-Path $AppDir "resources\sidecar\protokol-api\protokol-api.exe"
$Web = Join-Path $AppDir "resources\web\index.html"
Pass "Windows x64 app directory: $AppDir"
foreach ($path in @($Exe, $Sidecar, $Web)) {
    if (-not (Test-Path $path)) { throw "Missing bundled file: $path" }
}
Pass "Electron executable, Python sidecar and web UI are bundled"

foreach ($relative in @(
    "gigaam\v3_e2e_rnnt_encoder.int8.onnx",
    "gigaam\v3_e2e_rnnt_decoder.int8.onnx",
    "gigaam\v3_e2e_rnnt_joint.int8.onnx",
    "rubert-pii\model.optimized.fp16.onnx",
    "diarization\segmentation\model.onnx",
    "diarization\embedding.onnx"
)) {
    if (-not (Test-Path (Join-Path $ModelsDir $relative))) { throw "Missing model: $relative" }
}
Pass "Required ONNX models are present"

$listener = [System.Net.Sockets.TcpListener]::new([System.Net.IPAddress]::Loopback, 0)
$listener.Start()
$Port = $listener.LocalEndpoint.Port
$listener.Stop()

$temp = Join-Path ([System.IO.Path]::GetTempPath()) ("protokol-verify-" + [guid]::NewGuid().ToString("N"))
New-Item -ItemType Directory -Path $temp | Out-Null
$info = New-Object System.Diagnostics.ProcessStartInfo
$info.FileName = $Sidecar
$info.WorkingDirectory = Split-Path $Sidecar
$info.UseShellExecute = $false
$info.EnvironmentVariables["HOST"] = "127.0.0.1"
$info.EnvironmentVariables["PORT"] = "$Port"
$info.EnvironmentVariables["PROTOKOL_API_TOKEN"] = "verify-token"
$info.EnvironmentVariables["PROTOKOL_ENV_FILE"] = Join-Path $temp "settings.env"
$info.EnvironmentVariables["MODELS_DIR"] = $ModelsDir
$info.EnvironmentVariables["WEB_DIST_DIR"] = Join-Path $AppDir "resources\web"
$info.EnvironmentVariables["PROTOKOL_LICENSING"] = "0"
$process = [System.Diagnostics.Process]::Start($info)

try {
    $deadline = [DateTime]::UtcNow.AddSeconds(120)
    $health = $null
    while ([DateTime]::UtcNow -lt $deadline) {
        if ($process.HasExited) { throw "Sidecar exited with code $($process.ExitCode)" }
        try {
            $health = Invoke-RestMethod -Uri "http://127.0.0.1:$Port/api/health" -TimeoutSec 2
            if ($health) { break }
        } catch {
            Start-Sleep -Milliseconds 500
        }
    }
    if (-not $health) { throw "Sidecar did not become healthy" }
    Pass "Sidecar health endpoint responds"
    if (-not $health.stt -or -not $health.ner -or -not $health.diarization) {
        throw "One or more models did not load: $($health | ConvertTo-Json -Compress)"
    }
    Pass "STT, NER and diarization models load"

    $headers = @{ "X-Protokol-Token" = "verify-token" }
    $body = [System.Text.Encoding]::UTF8.GetBytes('{"text":"Иван Петров, +7 916 123-45-67"}')
    $masked = Invoke-RestMethod -Method Post -Uri "http://127.0.0.1:$Port/api/mask" -Headers $headers -ContentType "application/json; charset=utf-8" -Body $body
    if ($masked.masked_text -notmatch "\[PERSON_1\]" -or $masked.masked_text -notmatch "\[PHONE_1\]") {
        throw "Masking failed: $($masked | ConvertTo-Json -Compress)"
    }
    Pass "PII masking works"

    $openapi = Invoke-RestMethod -Uri "http://127.0.0.1:$Port/openapi.json" -TimeoutSec 5
    Pass "OpenAPI version: $($openapi.info.version)"
    Write-Host "`n$script:Passed checks passed, 0 errors."
} finally {
    if ($process -and -not $process.HasExited) {
        $process.Kill()
        $process.WaitForExit()
    }
    Remove-Item -Recurse -Force $temp -ErrorAction SilentlyContinue
}
