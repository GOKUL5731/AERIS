$ErrorActionPreference = 'Stop'
Push-Location (Split-Path $PSScriptRoot -Parent)
try {
    & (Join-Path $PSScriptRoot 'build-movie-audio.ps1')
    & .\venv\Scripts\python.exe -c "from PIL import Image; Image.open('frontend/public/aeris-512.png').save('aeris.ico', sizes=[(s,s) for s in (16,20,24,32,40,48,64,96,128,256)])"
    if ($LASTEXITCODE) { throw 'Icon generation failed' }
    & "$env:WINDIR\Microsoft.NET\Framework64\v4.0.30319\csc.exe" /nologo /target:winexe /win32icon:aeris.ico /out:..\Aeris.exe /reference:System.Windows.Forms.dll scripts\Aeris.cs
    if ($LASTEXITCODE) { throw 'Aeris build failed' }
} finally {
    Pop-Location
}
