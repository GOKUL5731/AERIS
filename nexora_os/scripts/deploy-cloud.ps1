param(
  [switch]$DryRun,
  [switch]$SkipFrontendBuild
)

$ErrorActionPreference = "Stop"

$RepoRoot = Resolve-Path (Join-Path $PSScriptRoot "..")
$FrontendRoot = Join-Path $RepoRoot "frontend"
$CloudRoot = Join-Path $RepoRoot "cloud"

Write-Host "AERIS Cloud deployment preflight"
Write-Host "Repo: $RepoRoot"

git -C $RepoRoot status --short

if (-not $SkipFrontendBuild) {
  Push-Location $FrontendRoot
  npm run build
  Pop-Location
}

Push-Location $CloudRoot
npm run check
npx wrangler check

if ($DryRun) {
  npx wrangler deploy --dry-run
} else {
  Write-Host "Apply D1 migrations manually after reviewing them:"
  Write-Host "  npx wrangler d1 migrations apply aeris-prod --remote"
  Write-Host "Then deploy with:"
  Write-Host "  npx wrangler deploy"
}
Pop-Location

