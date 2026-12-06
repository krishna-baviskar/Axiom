<#
.SYNOPSIS
    Start AXIOM local development environment on Windows PowerShell.
.DESCRIPTION
    Applies Alembic database migrations, synchronizes OpenAPI contracts if needed,
    and launches the FastAPI backend (127.0.0.1:8000) and Next.js frontend (127.0.0.1:3000).
#>
[CmdletBinding()]
param(
    [switch]$SkipMigrate,
    [switch]$BackendOnly,
    [switch]$FrontendOnly
)

$ErrorActionPreference = "Stop"
$RepoRoot = (Resolve-Path (Join-Path $PSScriptRoot "..")).Path
$ApiDir = Join-Path $RepoRoot "apps\api"
$WebDir = Join-Path $RepoRoot "apps\web"
$PythonExe = Join-Path $ApiDir ".venv\Scripts\python.exe"

if (-not (Test-Path $PythonExe)) {
    throw "Backend virtual environment not found at $PythonExe. Create it with: python -m venv apps/api/.venv --system-site-packages"
}

if (-not $SkipMigrate) {
    Write-Host "Running Alembic database migrations..." -ForegroundColor Cyan
    Push-Location $ApiDir
    try {
        & $PythonExe -m alembic upgrade head
        if ($LASTEXITCODE -ne 0) { throw "Alembic migration failed." }
    } finally {
        Pop-Location
    }
}

$procs = @()
try {
    if (-not $FrontendOnly) {
        Write-Host "Starting AXIOM FastAPI backend at http://127.0.0.1:8000 ..." -ForegroundColor Green
        $apiProc = Start-Process -FilePath $PythonExe `
            -ArgumentList "-m", "uvicorn", "axiom.main:app", "--host", "127.0.0.1", "--port", "8000", "--reload" `
            -WorkingDirectory $ApiDir `
            -NoNewWindow -PassThru
        $procs += $apiProc
    }

    if (-not $BackendOnly) {
        Write-Host "Starting AXIOM Next.js frontend at http://127.0.0.1:3000 ..." -ForegroundColor Green
        $webProc = Start-Process -FilePath "npm.cmd" `
            -ArgumentList "--prefix", $WebDir, "run", "dev" `
            -WorkingDirectory $RepoRoot `
            -NoNewWindow -PassThru
        $procs += $webProc
    }

    Write-Host "AXIOM processes running. Press Ctrl+C to stop." -ForegroundColor Yellow
    foreach ($p in $procs) {
        $p.WaitForExit()
    }
} finally {
    foreach ($p in $procs) {
        if (-not $p.HasExited) {
            Stop-Process -Id $p.Id -Force -ErrorAction SilentlyContinue
        }
    }
}
