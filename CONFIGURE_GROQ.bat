@echo off
cd /d "%~dp0"
echo AERIS Groq setup - enter the key privately in this window.
echo Use a key from your Groq Free plan organization.
"%~dp0nexora_os\venv\Scripts\python.exe" "%~dp0nexora_os\scripts\configure-provider.py" groq --free-plan-confirmed
pause
