# Service Admin 一键开发环境：Django runserver(8000) + Celery worker + Celery beat
# 用法（仓库根目录 backend\ 下）：
#   .\scripts\dev.ps1
#   .\scripts\dev.ps1 -WorkerConcurrency 8
# 停止后台进程：.\scripts\dev-stop.ps1
#
# 依赖说明：
#   - 数据库默认 SQLite、缓存默认内存（零外部服务即可起 web）；要换 Postgres 设
#     $env:DB_ENGINE='postgres' 并按 docker\ctl.ps1 起库。
#   - Celery 的 broker 是 Redis：不起 Redis 时 worker/beat 只会反复重连，web 侧照常同步跑。
#   - LDAP 属可选增强：需要域账号登录时 `uv sync --extra ldap`（Windows 预编译轮子见
#     scripts\install_python_ldap.ps1），不装也能用本地账号跑。

param(
    [int]$WorkerConcurrency = 6
)

$ErrorActionPreference = 'Stop'

$backend = Split-Path -Parent $PSScriptRoot
$logDir = Join-Path $backend 'logs'
New-Item -ItemType Directory -Force -Path $logDir | Out-Null

# Windows 上 .venv\Scripts\celery.exe 是 uv trampoline（"uv trampoline failed to
# canonicalize script path"），必须走 python.exe -m celery 才能启动

# worker：消费 default 队列（CELERY_TASK_DEFAULT_QUEUE）。业务 app 若给自己的任务声明
# 专用队列（长耗时 IO / CPU 密集），复制本段按队列再起一个进程并调 -c 并发。
Write-Host "==> Starting celery worker (threads $WorkerConcurrency, -Q default)" -ForegroundColor Cyan
Start-Process -FilePath "$backend\.venv\Scripts\python.exe" `
  -ArgumentList '-m', 'celery', '-A', 'config', 'worker', '-l', 'INFO', '-P', 'threads', '-c', "$WorkerConcurrency", '-Q', 'default', '-n', 'worker@%h' `
  -WorkingDirectory $backend `
  -RedirectStandardOutput "$logDir\celery-worker.log" `
  -RedirectStandardError "$logDir\celery-worker.err.log" `
  -WindowStyle Hidden

# Windows 上 celery worker 不支持 -B 内嵌 beat，需单独起调度进程（全局只起一个）
Write-Host '==> Starting celery beat (scheduler)' -ForegroundColor Cyan
Start-Process -FilePath "$backend\.venv\Scripts\python.exe" `
  -ArgumentList '-m', 'celery', '-A', 'config', 'beat', '-l', 'INFO' `
  -WorkingDirectory $backend `
  -RedirectStandardOutput "$logDir\celery-beat.log" `
  -RedirectStandardError "$logDir\celery-beat.err.log" `
  -WindowStyle Hidden

Write-Host '==> Starting Django runserver (8000)' -ForegroundColor Cyan
Write-Host '    Ctrl+C stops runserver; use .\scripts\dev-stop.ps1 for background processes' -ForegroundColor DarkGray
Set-Location $backend
& "$backend\.venv\Scripts\python.exe" manage.py runserver 0.0.0.0:8000
