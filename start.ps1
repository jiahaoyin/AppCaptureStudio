param([int]$Port = 8765, [switch]$NoBrowser)
$ErrorActionPreference = "Stop"
Set-Location -LiteralPath $PSScriptRoot
$studioUrl = "http://127.0.0.1:$Port"
try {
    $existing = Invoke-RestMethod "$studioUrl/api/status" -TimeoutSec 1
    if ($existing.service -eq 'appcapture-studio') {
        Write-Host "AppCapture Studio  $studioUrl"
        if (!$NoBrowser) { Start-Process $studioUrl }
        exit 0
    }
} catch { }
if (!(Test-Path -LiteralPath '.venv/Scripts/python.exe')) {
    python -m venv .venv --system-site-packages
    if ($LASTEXITCODE -ne 0) { exit $LASTEXITCODE }
}
& .venv/Scripts/python.exe -m pip install --disable-pip-version-check -q -r requirements.txt
if ($LASTEXITCODE -ne 0) { exit $LASTEXITCODE }
Write-Host "AppCapture Studio  http://127.0.0.1:$Port"
if (!$NoBrowser) {
    Start-Job -ArgumentList $studioUrl -ScriptBlock {
        param($url)
        for ($attempt = 0; $attempt -lt 30; $attempt++) {
            try {
                if ((Invoke-RestMethod "$url/api/status" -TimeoutSec 1).service -eq 'appcapture-studio') {
                    Start-Process $url
                    break
                }
            } catch { }
            Start-Sleep -Milliseconds 400
        }
    } | Out-Null
}
& .venv/Scripts/python.exe -m uvicorn studio.server:app --host 127.0.0.1 --port $Port
