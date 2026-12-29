$ErrorActionPreference = "Stop"
$locator = Join-Path ${env:ProgramFiles(x86)} 'Microsoft Visual Studio\Installer\vswhere.exe'
$install = & $locator -latest -products '*' -requires Microsoft.VisualStudio.Component.VC.Tools.x86.x64 -property installationPath
if (!$install) { throw 'Install Visual C++ desktop build tools for movie audio.' }
Push-Location (Split-Path $PSScriptRoot -Parent)
try {
    & (Join-Path $install 'Common7\Tools\Launch-VsDevShell.ps1') -Arch amd64 -HostArch amd64 -SkipAutomaticLocation
    $obj = Join-Path $env:TEMP 'AerisMovieAudio.obj'
    & cl.exe /nologo /EHsc /O2 /MT /W4 /DUNICODE /D_UNICODE "/Fo$obj" /Fe:backend\movie_audio.exe scripts\movie_audio.cpp mmdevapi.lib ole32.lib user32.lib
    if ($LASTEXITCODE) { throw 'Movie audio build failed' }
    & .\backend\movie_audio.exe --self-test
    if ($LASTEXITCODE) { throw "Windows player audio not available (stage $LASTEXITCODE)" }
} finally {
    Pop-Location
}
