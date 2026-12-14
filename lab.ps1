param([ValidateSet('up','down','status','test','reset')][string]$Action='up')
$ErrorActionPreference='Stop'
Set-Location $PSScriptRoot
switch($Action) {
 'up' {
   if (!(Test-Path '.env')) {
     docker run --rm -v "${PSScriptRoot}:/app" -w /app python:3.11-slim@sha256:9a7765b36773a37061455b332f18e265e7f58f6fea9c419a550d2a8b0e9db834 python scripts/configure.py
     if ($LASTEXITCODE -ne 0) { throw 'Configuration failed' }
   }
   docker compose config --quiet
   if ($LASTEXITCODE -ne 0) { throw 'Compose configuration invalid' }
   docker compose build world
   if ($LASTEXITCODE -ne 0) { throw 'Image build failed' }
   docker compose up -d --no-build
   if ($LASTEXITCODE -ne 0) { throw 'Laboratory start failed' }
   Write-Output 'Arena: http://127.0.0.1:18990'
 }
 'down' { docker compose down }
 'status' { docker compose ps }
 'test' { docker compose run --rm --no-deps -v "${PSScriptRoot}/tests:/app/tests:ro" world python -m unittest discover -s tests -v }
 'reset' {
   $session=New-Object Microsoft.PowerShell.Commands.WebRequestSession
   $csrf=(Invoke-RestMethod -Uri 'http://127.0.0.1:18990/api/session' -WebSession $session).csrf
   Invoke-RestMethod -Method Post -Uri 'http://127.0.0.1:18990/api/reset' -WebSession $session -Headers @{'X-Arena-CSRF'=$csrf} -ContentType 'application/json' -Body '{"confirm":true}'
 }
}
