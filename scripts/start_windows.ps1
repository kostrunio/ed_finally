# Start FinAlly in Docker. Usage: scripts\start_windows.ps1 [-Build] [-NoBrowser] [-- extra docker run args]
param(
    [switch]$Build,
    [switch]$NoBrowser,
    [Parameter(ValueFromRemainingArguments = $true)][string[]]$ExtraArgs
)
$ErrorActionPreference = "Stop"

Set-Location (Join-Path $PSScriptRoot "..")

$Image = "finally"
$Container = "finally"
$Url = "http://localhost:8000"

if (-not (Test-Path ".env")) {
    Write-Host "Missing .env - copy .env.example to .env and set OPENROUTER_API_KEY"
    exit 1
}

docker image inspect $Image *> $null
if ($Build -or $LASTEXITCODE -ne 0) {
    docker build -t $Image .
    if ($LASTEXITCODE -ne 0) { exit $LASTEXITCODE }
}

docker rm -f $Container *> $null
docker run -d --name $Container -v finally-data:/app/db -p 8000:8000 --env-file .env @ExtraArgs $Image | Out-Null
if ($LASTEXITCODE -ne 0) { exit $LASTEXITCODE }

Write-Host "FinAlly is running at $Url"
if (-not $NoBrowser) { Start-Process $Url }
