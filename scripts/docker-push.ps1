param(
    [Parameter(Mandatory = $false, HelpMessage = "Docker Hub login, e.g. bvslab")]
    [string]$User = "",

    [string]$Tag = "latest"
)

$ErrorActionPreference = "Stop"
$Root = Split-Path -Parent (Split-Path -Parent $MyInvocation.MyCommand.Path)
Set-Location $Root

if (-not $User) {
    $envFile = Join-Path $Root ".env"
    if (Test-Path $envFile) {
        foreach ($line in [System.IO.File]::ReadAllLines($envFile)) {
            if ($line -match '^\s*DOCKERHUB_USER\s*=\s*(.+)\s*$') {
                $User = $Matches[1].Trim().Trim("'`"")
                break
            }
        }
    }
}

if (-not $User) {
    Write-Error "Set DOCKERHUB_USER in .env or pass -User parameter"
}

$env:DOCKERHUB_USER = $User
$env:IMAGE_TAG = $Tag

Write-Host "Building image ($User, tag: $Tag)..."
docker compose build user-questions

Write-Host "Pushing to Docker Hub..."
docker compose push user-questions

Write-Host ""
Write-Host "Done:"
Write-Host "  docker.io/$User/user-questions-agent:$Tag"
Write-Host ""
Write-Host "Run from Hub on VPS:"
Write-Host "  docker compose -f docker-compose.hub.yml pull"
Write-Host "  docker compose -f docker-compose.hub.yml up -d"
