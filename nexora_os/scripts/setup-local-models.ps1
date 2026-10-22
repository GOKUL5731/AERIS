param(
  [switch]$SkipPull,
  [switch]$Json
)

$ErrorActionPreference = "Stop"
$Models = @("qwen3.5:4b", "qwen3-embedding:0.6b")

if (-not (Get-Command ollama -ErrorAction SilentlyContinue)) {
  throw "Ollama is not installed or is not available on PATH. Install it from https://ollama.com/download"
}

try {
  Invoke-RestMethod -Uri "http://127.0.0.1:11434/api/version" -TimeoutSec 3 | Out-Null
} catch {
  throw "Ollama is installed but its local server is not running. Start Ollama, then run this script again."
}

if (-not $SkipPull) {
  foreach ($Model in $Models) {
    Write-Host "Installing $Model..."
    & ollama pull $Model
    if ($LASTEXITCODE -ne 0) { throw "ollama pull failed for $Model" }
  }
}

$Tags = (Invoke-RestMethod -Uri "http://127.0.0.1:11434/api/tags" -TimeoutSec 10).models
$Installed = @($Tags | ForEach-Object { $_.name })
$Checks = foreach ($Model in $Models) {
  [pscustomobject]@{
    model = $Model
    ready = $Installed -contains $Model
  }
}

$Result = [pscustomobject]@{
  ok = -not ($Checks.ready -contains $false)
  main_model = "qwen3.5:4b"
  vision_model = "qwen3.5:4b"
  embedding_model = "qwen3-embedding:0.6b"
  checks = $Checks
}

if ($Json) { $Result | ConvertTo-Json -Depth 4 } else { $Result | Format-List }
if (-not $Result.ok) { exit 1 }
