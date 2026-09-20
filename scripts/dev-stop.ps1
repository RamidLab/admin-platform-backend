# 停掉 dev.ps1 起的后台进程（Celery worker / beat + Django runserver）
# 用法（仓库根目录 backend\ 下）：.\scripts\dev-stop.ps1

$ErrorActionPreference = 'SilentlyContinue'

$backend = Split-Path -Parent $PSScriptRoot

# 只杀本仓库虚拟环境里的解释器：dev.ps1 用 python.exe -m celery 起进程（Windows 下
# celery.exe 的 uv trampoline 不可用），所以进程名是 python；按 .venv 路径过滤，
# 避免误杀机器上其它 Python 进程
Get-Process python, celery -ErrorAction SilentlyContinue |
  Where-Object { $_.Path -like "$backend\.venv*" } |
  Stop-Process -Force

Start-Sleep -Seconds 1
Write-Host 'Stopped celery worker/beat, runserver' -ForegroundColor Green
