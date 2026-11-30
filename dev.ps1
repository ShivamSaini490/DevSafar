[CmdletBinding()]
param(
    [switch]$BackendOnly,
    [switch]$SkipDependencies,
    [ValidateRange(1024, 65535)][int]$BackendPort = 8011,
    [ValidateRange(1024, 65535)][int]$FrontendPort = 5173
)

$ErrorActionPreference = 'Stop'
$backendDir = Join-Path $PSScriptRoot 'backend'
$frontendDir = Join-Path $PSScriptRoot 'frontend'
$python = Join-Path $backendDir '.venv\Scripts\python.exe'
$backendUrl = "http://127.0.0.1:$backendPort"

if (-not (Test-Path -LiteralPath $python -PathType Leaf)) {
    throw 'Backend virtual environment missing. Follow the one-time setup in backend/README.md.'
}

# Keep the native argument free of embedded quotes for Windows PowerShell 5.1.
$pythonVersion = & $python -c 'import sys; print(sys.version.split()[0])'
if ($LASTEXITCODE -ne 0 -or -not $pythonVersion) {
    throw 'Could not read the Python version from backend/.venv.'
}
if ($pythonVersion -notmatch '^3\.12\.') {
    throw 'Backend .venv must use Python 3.12. Follow the Python 3.12 setup in backend/README.md.'
}

& $python -c 'import alembic; import langgraph.graph; import uvicorn'
if ($LASTEXITCODE -ne 0) {
    throw 'Backend dependencies are missing or could not load. Install requirements.txt into backend/.venv.'
}

if (-not $BackendOnly) {
    if ($BackendPort -eq $FrontendPort) {
        throw 'Use different ports for the backend and frontend.'
    }
    $node = Get-Command node.exe -CommandType Application -ErrorAction SilentlyContinue |
        Select-Object -First 1
    $viteEntry = Join-Path $frontendDir 'node_modules\vite\bin\vite.js'
    if (-not $node -or -not (Test-Path -LiteralPath $viteEntry -PathType Leaf)) {
        throw 'Frontend dependencies missing. Install Node.js and run npm install in frontend.'
    }
}

$busyPorts = [System.Net.NetworkInformation.IPGlobalProperties]::GetIPGlobalProperties().GetActiveTcpListeners().Port
$requiredPorts = if ($BackendOnly) { @($backendPort) } else { @($backendPort, $frontendPort) }
foreach ($port in $requiredPorts) {
    if ($port -in $busyPorts) {
        throw "Dev port $port is already in use. Stop the server using it before starting DevSafar."
    }
}

if (-not $SkipDependencies) {
    if (-not (Get-Command docker -CommandType Application -ErrorAction SilentlyContinue)) {
        throw 'Docker Compose is required to start PostgreSQL and Redis. Use -SkipDependencies if both services are already configured and running.'
    }
    $composeFile = Join-Path $PSScriptRoot 'docker-compose.yml'
    & docker compose --project-directory $PSScriptRoot -f $composeFile up -d --wait --wait-timeout 60 postgres redis
    if ($LASTEXITCODE -ne 0) {
        throw 'PostgreSQL or Redis failed to start. Check Docker Desktop and the Compose output above.'
    }
}

$vite = $null
Push-Location -LiteralPath $backendDir
try {
    & $python -m alembic upgrade head
    if ($LASTEXITCODE -ne 0) {
        throw 'Database migrations failed. Check the PostgreSQL connection and the Alembic output above.'
    }

    if (-not $BackendOnly) {
        $logBase = Join-Path ([IO.Path]::GetTempPath()) "devsafar-vite-$PID"
        $viteOutput = "$logBase.log"
        $viteErrors = "$logBase.err.log"
        $previousProxy = $env:VITE_DEV_PROXY_TARGET
        try {
            $env:VITE_DEV_PROXY_TARGET = $backendUrl
            $vite = Start-Process -FilePath $node.Source `
                -ArgumentList 'node_modules/vite/bin/vite.js', '--host', 'localhost', '--port', $frontendPort, '--strictPort' `
                -WorkingDirectory $frontendDir -WindowStyle Hidden -PassThru `
                -RedirectStandardOutput $viteOutput -RedirectStandardError $viteErrors
        } finally {
            $env:VITE_DEV_PROXY_TARGET = $previousProxy
        }

        Write-Host "Waiting for Vite on http://localhost:$frontendPort ..."
        $viteDeadline = [DateTime]::UtcNow.AddSeconds(30)
        do {
            if ($vite.HasExited) {
                throw "Vite exited during startup. See $viteOutput and $viteErrors."
            }
            $viteReady = $frontendPort -in [System.Net.NetworkInformation.IPGlobalProperties]::GetIPGlobalProperties().GetActiveTcpListeners().Port
            if (-not $viteReady) { Start-Sleep -Milliseconds 250 }
        } until ($viteReady -or [DateTime]::UtcNow -ge $viteDeadline)
        if (-not $viteReady) {
            throw "Vite did not start within 30 seconds. See $viteOutput and $viteErrors."
        }
        Write-Host "Frontend: http://localhost:$frontendPort (Vite logs: $viteOutput and $viteErrors)"
    }

    Write-Host "Backend: $backendUrl (Python $pythonVersion from backend/.venv, Ctrl+C to stop)"
    & $python -m uvicorn app.main:app --host 127.0.0.1 --port $backendPort --reload --reload-dir app
    if ($LASTEXITCODE -ne 0) {
        throw 'Uvicorn exited with an error. See the backend output above.'
    }
} finally {
    if ($null -ne $vite -and -not $vite.HasExited) {
        Stop-Process -InputObject $vite -ErrorAction SilentlyContinue
    }
    Pop-Location
}
