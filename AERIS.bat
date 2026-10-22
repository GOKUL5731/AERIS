@echo off
title AERIS Cognitive OS
color 0A
cls

echo.
echo  =============================================
echo     AERIS COGNITIVE OS - Starting Up...
echo  =============================================
echo.

set "ROOT=%~dp0nexora_os"
set "AERIS_PYTHON=%ROOT%\venv\Scripts\python.exe"

:: Check Python
if not exist "%AERIS_PYTHON%" (
    echo  [ERROR] Existing project Python environment is missing. No dependencies were installed.
    pause
    exit /b 1
)

:: Check Node
node --version >nul 2>&1
if errorlevel 1 (
    echo  [ERROR] Node.js not found. Install Node.js 18+ and add to PATH first.
    pause
    exit /b 1
)

echo  [1/5] Checking Python Environment...
:: Startup uses installed dependencies only.
"%AERIS_PYTHON%" -c "import fastapi, uvicorn" >nul 2>&1
if errorlevel 1 (
    echo  [ERROR] FastAPI or Uvicorn is missing from the existing environment.
    pause
    exit /b 1
)

echo  [2/5] Checking Node dependencies...
if not exist "%ROOT%\frontend\node_modules" (
    echo  [ERROR] Existing frontend dependencies are missing. No packages were installed.
    pause
    exit /b 1
)

:: Build the active frontend so local launches never serve stale assets.
echo  [3/5] Building frontend UI...
cd /d "%ROOT%\frontend"
call npm run check
if errorlevel 1 (
    echo  [ERROR] Frontend typecheck failed.
    pause
    exit /b 1
)
call npm run build
if errorlevel 1 (
    echo  [ERROR] Frontend build failed.
    pause
    exit /b 1
)

echo  [4/5] Using configured local and cloud providers. No model downloads.
set "AERIS_LOCAL_ONLY=1"
set "AERIS_PRIVACY_MODE=LOCAL_ONLY"
set "AERIS_CLOUD_PROVIDER_ORDER=LOCAL_HF_VISION,LOCAL_COMPATIBLE,LOCAL_OLLAMA,CUSTOM"
echo  Local hosting enabled. Cloudflare is disabled; only verified opt-in providers are allowed.

echo  [5/5] Launching System...
cd /d "%ROOT%"
"%AERIS_PYTHON%" launcher.py
set "AERIS_EXIT_CODE=%ERRORLEVEL%"

pause
exit /b %AERIS_EXIT_CODE%
