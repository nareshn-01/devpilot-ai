$ErrorActionPreference = "Stop"

$root = $PSScriptRoot
$envFile = Join-Path $root "infrastructure\.env"
$composeFile = Join-Path $root "infrastructure\docker-compose.yml"

Write-Host "`n=== Starting DevPilot AI ===" -ForegroundColor Cyan

if (!(Test-Path $envFile)) {
    throw "infrastructure\.env not found."
}

# Load environment variables without displaying secrets
Get-Content $envFile | ForEach-Object {
    if ($_ -match '^\s*([A-Za-z_][A-Za-z0-9_]*)=(.*)$') {
        $key = $matches[1]
        $value = $matches[2].Trim()
        [Environment]::SetEnvironmentVariable($key, $value, "Process")
    }
}

if (!$env:POSTGRES_PASSWORD -or !$env:DB_PASSWORD) {
    throw "Required database credentials are missing."
}

$env:SPRING_DATASOURCE_PASSWORD = $env:DB_PASSWORD
$env:JAVA_TOOL_OPTIONS = "-Duser.timezone=Asia/Kolkata"

Write-Host "Starting PostgreSQL and Redis..." -ForegroundColor Yellow
docker compose --env-file $envFile -f $composeFile up -d

if ($LASTEXITCODE -ne 0) {
    throw "Docker Compose failed."
}

# Wait for PostgreSQL
Write-Host "Waiting for PostgreSQL..." -ForegroundColor Yellow
$pgReady = $false

for ($i = 0; $i -lt 60; $i++) {
    docker exec devpilot-postgres pg_isready -U postgres -d devpilot_db *> $null
    if ($LASTEXITCODE -eq 0) {
        $pgReady = $true
        break
    }
    Start-Sleep -Seconds 2
}

if (!$pgReady) {
    throw "PostgreSQL did not become ready within 120 seconds."
}

# Wait for Redis
Write-Host "Waiting for Redis..." -ForegroundColor Yellow
$redisReady = $false

for ($i = 0; $i -lt 30; $i++) {
    docker exec devpilot-redis redis-cli ping 2>$null | Out-Null
    if ($LASTEXITCODE -eq 0) {
        $redisReady = $true
        break
    }
    Start-Sleep -Seconds 2
}

if (!$redisReady) {
    throw "Redis did not become ready within 60 seconds."
}

Write-Host "PostgreSQL and Redis are ready." -ForegroundColor Green

# Avoid starting duplicate services
$backendPort = Get-NetTCPConnection -LocalPort 8080 -State Listen -ErrorAction SilentlyContinue
$aiPort = Get-NetTCPConnection -LocalPort 8000 -State Listen -ErrorAction SilentlyContinue

if (!$backendPort) {
    $backendDir = Join-Path $root "backend\devpilot-api"
    $backendCommand = "Set-Location -LiteralPath '$backendDir'; `$env:SPRING_DATASOURCE_PASSWORD = `$env:DB_PASSWORD; `$env:JAVA_TOOL_OPTIONS = '-Duser.timezone=Asia/Kolkata'; .\mvnw.cmd spring-boot:run"
    $encodedBackend = [Convert]::ToBase64String([Text.Encoding]::Unicode.GetBytes($backendCommand))
    Start-Process powershell.exe -WorkingDirectory $backendDir -ArgumentList @("-NoExit", "-EncodedCommand", $encodedBackend)
    Write-Host "Spring Boot startup window opened." -ForegroundColor Green
}
else {
    Write-Host "Port 8080 is already in use; backend launch skipped." -ForegroundColor Yellow
}

if (!$aiPort) {
    $aiDir = Join-Path $root "ai-service"
    $python = Join-Path $aiDir "venv\Scripts\python.exe"
    $aiCommand = "Set-Location -LiteralPath '$aiDir'; & '$python' -m uvicorn app.main:app --host 0.0.0.0 --port 8000"
    $encodedAI = [Convert]::ToBase64String([Text.Encoding]::Unicode.GetBytes($aiCommand))
    Start-Process powershell.exe -WorkingDirectory $aiDir -ArgumentList @("-NoExit", "-EncodedCommand", $encodedAI)
    Write-Host "FastAPI startup window opened." -ForegroundColor Green
}
else {
    Write-Host "Port 8000 is already in use; AI service launch skipped." -ForegroundColor Yellow
}

Write-Host "`nDevPilot startup sequence completed." -ForegroundColor Green
Write-Host "Backend: http://localhost:8080/actuator/health"
Write-Host "AI service: http://localhost:8000/health"
