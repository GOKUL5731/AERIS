@echo off
setlocal
title Aeris
set "ROOT=%~dp0nexora_os"
set "AERIS_PYTHON=%ROOT%\venv\Scripts\python.exe"
set "AERIS_LOCAL_ONLY=1"
set "AERIS_PRIVACY_MODE=LOCAL_ONLY"
set "AERIS_CLOUD_PROVIDER_ORDER=LOCAL_HF_VISION,LOCAL_COMPATIBLE,LOCAL_OLLAMA,CUSTOM"
cd /d "%ROOT%" || exit /b 1
if not exist "%AERIS_PYTHON%" (
 echo Aeris could not find its Python environment.
 pause
 exit /b 1
)
if /i "%~1"=="cloud" goto cloud
if /i "%~1"=="check" goto check
"%AERIS_PYTHON%" -B backend\dashboard_build.py
if errorlevel 1 goto failed
:launch
if /i "%~1"=="dashboard" goto dashboard
if /i "%~1"=="panel" (
 start "" "venv\Scripts\pythonw.exe" "aeris_desktop.py"
) else (
 start "" "venv\Scripts\pythonw.exe" "aeris_desktop.py" --float
)
exit /b %ERRORLEVEL%
:check
"%AERIS_PYTHON%" -B backend\dashboard_build.py
if errorlevel 1 goto failed
"%AERIS_PYTHON%" -c "from pathlib import Path; import aeris_desktop, aeris_cloud, launcher; assert Path('frontend/dist/companion.html').is_file(); print('Aeris launch files ready.')"
if errorlevel 1 exit /b 1
"%AERIS_PYTHON%" aeris_desktop.py --float --check-motion
exit /b %ERRORLEVEL%
:dashboard
"%AERIS_PYTHON%" launcher.py
goto finish
:cloud
"%AERIS_PYTHON%" aeris_cloud.py
:finish
set "AERIS_EXIT_CODE=%ERRORLEVEL%"
pause
exit /b %AERIS_EXIT_CODE%
:failed
echo Aeris could not build the desktop interface.
pause
exit /b 1
