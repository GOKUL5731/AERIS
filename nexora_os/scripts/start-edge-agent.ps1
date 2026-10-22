param(
  [string]$CloudUrl = "https://aeris-cloud.aeris-cloud.workers.dev",
  [switch]$SelfTest,
  [switch]$Background
)

$ErrorActionPreference = "Stop"
$RepoRoot = Resolve-Path (Join-Path $PSScriptRoot "..")
Push-Location $RepoRoot
try {
  $Candidates = @(
    (Join-Path $RepoRoot '..\.venv\Scripts\python.exe'),
    (Join-Path $RepoRoot 'venv\Scripts\python.exe')
  ) + @(Get-Command python -All -ErrorAction SilentlyContinue | Select-Object -ExpandProperty Source)
  $EdgePython = $null
  foreach ($Candidate in ($Candidates | Select-Object -Unique)) {
    if (-not (Test-Path -LiteralPath $Candidate) -or $Candidate -like '*WindowsApps*') { continue }
    & $Candidate -c 'import importlib.util, sys; sys.exit(0 if all(importlib.util.find_spec(name) for name in sys.argv[1:]) else 1)' uiautomation PIL tkinter
    if ($LASTEXITCODE -eq 0) { $EdgePython = $Candidate; break }
  }
  if (-not $EdgePython) {
    throw 'No Python runtime has uiautomation, Pillow, and Tkinter. Install the Edge desktop dependencies first.'
  }
  Write-Host "AERIS Python: $EdgePython"
  if ($SelfTest) {
    & $EdgePython -u edge_agent.py --self-test
  } elseif ($Background) {
    $Existing = Get-CimInstance Win32_Process | Where-Object {
      $_.Name -eq 'python.exe' -and $_.CommandLine -match 'edge_agent.py --cloud'
    } | Select-Object -First 1
    if ($Existing) {
      Write-Host "AERIS Edge is already running (PID $($Existing.ProcessId))."
      return
    }
    $LogDirectory = Join-Path $RepoRoot 'data\edge_runtime'
    New-Item -ItemType Directory -Force -Path $LogDirectory | Out-Null
    $LogPath = Join-Path $LogDirectory 'edge-agent.log'
    $ErrorLogPath = Join-Path $LogDirectory 'edge-agent-error.log'
    $Process = Start-Process -FilePath $EdgePython `
      -ArgumentList @('-u', 'edge_agent.py', '--cloud', $CloudUrl) `
      -WorkingDirectory $RepoRoot `
      -WindowStyle Hidden `
      -RedirectStandardOutput $LogPath `
      -RedirectStandardError $ErrorLogPath `
      -PassThru
    Write-Host "AERIS Edge started in background (PID $($Process.Id))."
    Write-Host "Log: $LogPath"
  } else {
    & $EdgePython -u edge_agent.py --cloud $CloudUrl
  }
} finally {
  Pop-Location
}
