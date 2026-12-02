#!/usr/bin/env pwsh
<#
.SYNOPSIS
    One-command cloud startup for Windows PowerShell / PowerShell 7+.
.DESCRIPTION
    Loads backend/.env.cloud into the current process's environment (so
    docker compose's ${VAR} interpolation in docker-compose.cloud.yml can see
    it -- that interpolation reads the calling shell's environment, not a
    service's env_file:), then starts the cloud stack.
.EXAMPLE
    Copy-Item .env.cloud.example backend/.env.cloud   # fill in every value first
    ./start-cloud.ps1
#>

$ErrorActionPreference = "Stop"
Set-Location -Path $PSScriptRoot

$EnvFile = Join-Path "backend" ".env.cloud"

if (-not (Test-Path $EnvFile)) {
    Write-Error "error: $EnvFile not found.`n       Run:  Copy-Item .env.cloud.example $EnvFile`n       then fill in the values marked REQUIRED before retrying."
    exit 1
}

Get-Content $EnvFile | ForEach-Object {
    $line = $_.Trim()
    if ($line -and -not $line.StartsWith("#") -and $line.Contains("=")) {
        $key, $value = $line -split "=", 2
        [System.Environment]::SetEnvironmentVariable($key.Trim(), $value.Trim(), "Process")
    }
}

if ([string]::IsNullOrWhiteSpace($env:SECRET_KEY)) {
    Write-Error "error: SECRET_KEY is not set in $EnvFile. Edit the file, then retry."
    exit 1
}
if ([string]::IsNullOrWhiteSpace($env:BACKEND_BASE_URL) -or $env:BACKEND_BASE_URL -like "*your-domain.com*") {
    Write-Error "error: BACKEND_BASE_URL in $EnvFile is missing or still the placeholder value. Edit the file, then retry."
    exit 1
}

Write-Host "Starting AutoHeal Gate (cloud stack)..."
docker compose -f docker-compose.cloud.yml up --build -d
if ($LASTEXITCODE -ne 0) { exit $LASTEXITCODE }

Write-Host ""
Write-Host "Backend:  $($env:BACKEND_BASE_URL)"
Write-Host "Frontend: $($env:FRONTEND_BASE_URL)"
Write-Host ""
Write-Host "Logs:    docker compose -f docker-compose.cloud.yml logs -f"
Write-Host "Stop:    docker compose -f docker-compose.cloud.yml down"
