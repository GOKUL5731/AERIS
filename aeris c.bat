```bat
@echo off
title AERIS Cognitive OS
color 0A
cls

echo.
echo  =============================================
echo       AERIS COGNITIVE OS - Starting Up...
echo  =============================================
echo.

REM Open AERIS in the default browser
start "" "https://aeris-cloud.aeris-cloud.workers.dev/dialog"

REM Go to NEXORA OS directory
cd /d "C:\Users\gokul\Downloads\projects\jarvis_v3_complete\nexora_os"

REM Start Edge Agent
powershell -ExecutionPolicy Bypass -File ".\scripts\start-edge-agent.ps1"

pause
```
