param(
    [Parameter(Position = 0)]
    [string]$Command = "",
    [string]$e = "dev",
    [string]$env = "",
    [switch]$v = $false,
    [switch]$volumes = $false
)

$ErrorActionPreference = "Stop"

function info($msg) { Write-Host "[INFO]  $msg" -ForegroundColor Green }
function warn($msg) { Write-Host "[WARN]  $msg" -ForegroundColor Yellow }
function err($msg)  { Write-Host "[ERROR] $msg" -ForegroundColor Red }
function step($msg) { Write-Host "[STEP]  $msg" -ForegroundColor Blue }

function compose-files($target) {
    if ($target -eq "dev" -or $target -eq "development") {
        return "-f docker/compose.yml -f docker/compose.dev.yml --env-file docker/.env.dev"
    }
    return "-f docker/compose.yml"
}

function run($cmd) {
    Invoke-Expression "docker compose $cmd"
    if ($LASTEXITCODE -ne 0) { throw "docker compose failed (exit $LASTEXITCODE)" }
}

function start-svc {
    step "Starting services (env: $e)..."

    $docker = compose-files $e
    try { run "$docker up -d" }
    catch { err "$_"; exit 1 }

    info "PostgreSQL: localhost:5432  |  Redis: localhost:6379  |  MinIO: 9000 (console 9001)"
    info "Use '.\docker\ctl.ps1 logs' to view logs"
    info "Use '.\docker\ctl.ps1 stop' to stop"
}

function stop-svc {
    step "Stopping services (env: $e)..."

    $docker = compose-files $e
    if ($v) {
        warn "Will also remove volumes!"
        $yes = Read-Host "Confirm? (y/N)"
        if ($yes -eq "y" -or $yes -eq "Y") {
            run "$docker down -v"
            info "Stopped, volumes removed"
            return
        }
        info "Cancelled"
        return
    }
    run "$docker down"
    info "Services stopped"
}

function restart-svc {
    step "Restarting services (env: $e)..."
    run "$(compose-files $e) restart"
    info "Services restarted"
}

function show-logs {
    step "Showing logs (env: $e)..."
    Invoke-Expression "docker compose $(compose-files $e) logs -f"
}

function show-status {
    step "Service status (env: $e)..."
    Invoke-Expression "docker compose $(compose-files $e) ps"
}

function show-help {
    Write-Host "Service Admin Backend - Docker Control Script" -ForegroundColor Cyan
    Write-Host ""
    Write-Host "Usage: .\docker\ctl.ps1 COMMAND [options]"
    Write-Host ""
    Write-Host "Commands:"
    Write-Host "  start      Start PostgreSQL + Redis + MinIO"
    Write-Host "  stop       Stop services"
    Write-Host "  restart    Restart services"
    Write-Host "  logs       View logs"
    Write-Host "  status     Show service status"
    Write-Host "  help       Show this help"
    Write-Host ""
    Write-Host "Options:"
    Write-Host "  -e ENV     Environment: dev | prod [default: dev]"
    Write-Host "  -v         Also remove volumes (stop only)"
}

# main
if ($env -ne "") { $e = $env }
if ($volumes) { $v = $true }

$projectRoot = Split-Path -Parent $PSScriptRoot
Set-Location $projectRoot

switch ($Command) {
    "start"   { start-svc }
    "stop"    { stop-svc }
    "restart" { restart-svc }
    "logs"    { show-logs }
    "status"  { show-status }
    "help"    { show-help }
    ""        { show-help }
    default   { err "Unknown command: $Command"; show-help }
}
