@echo off
setlocal enabledelayedexpansion
REM One-command cloud startup for Windows (cmd.exe).
REM
REM Usage:
REM   copy .env.cloud.example backend\.env.cloud   & REM fill in every value first
REM   start-cloud.bat

cd /d "%~dp0"

set "ENV_FILE=backend\.env.cloud"

if not exist "%ENV_FILE%" (
    echo error: %ENV_FILE% not found.
    echo        Run:  copy .env.cloud.example %ENV_FILE%
    echo        then fill in the values marked REQUIRED before retrying.
    exit /b 1
)

set "SECRET_KEY="
set "BACKEND_BASE_URL="
set "FRONTEND_BASE_URL="

REM docker compose's %%VAR%% interpolation inside docker-compose.cloud.yml
REM is resolved from this shell's environment, not from the backend
REM container's env_file:. Loading the cloud .env file into this shell here
REM is what makes BACKEND_BASE_URL available when the frontend image builds.
for /f "usebackq eol=# tokens=1,* delims==" %%A in ("%ENV_FILE%") do (
    if not "%%A"=="" set "%%A=%%B"
)

if "%SECRET_KEY%"=="" (
    echo error: SECRET_KEY is not set in %ENV_FILE%. Edit the file, then retry.
    exit /b 1
)
if "%BACKEND_BASE_URL%"=="" (
    echo error: BACKEND_BASE_URL is not set in %ENV_FILE%. Edit the file, then retry.
    exit /b 1
)
echo %BACKEND_BASE_URL% | findstr /c:"your-domain.com" >nul
if not errorlevel 1 (
    echo error: BACKEND_BASE_URL in %ENV_FILE% is still the placeholder value.
    echo        Replace it with your real public backend URL, then retry.
    exit /b 1
)

echo Starting AutoHeal Gate (cloud stack)...
docker compose -f docker-compose.cloud.yml up --build -d
if errorlevel 1 exit /b 1

echo.
echo Backend:  %BACKEND_BASE_URL%
echo Frontend: %FRONTEND_BASE_URL%
echo.
echo Logs:    docker compose -f docker-compose.cloud.yml logs -f
echo Stop:    docker compose -f docker-compose.cloud.yml down
