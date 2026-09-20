#!/bin/sh
# 后端容器入口：等待数据库就绪 → 迁移 + 首次初始化（幂等）→ 启动服务
set -e

# worker/beat 容器（INIT_SKIP=1）：跳过 migrate 与初始化，只连库跑任务（原因见下方初始化分支）
if [ "$INIT_SKIP" = "1" ]; then
  echo "[entrypoint] INIT_SKIP=1，跳过 migrate 与初始化（worker/beat 容器）"
  DB_READY=1
else
  echo "[entrypoint] 等待数据库就绪（最多 10 次，间隔 5s）..."
  DB_READY=0
  for i in 1 2 3 4 5 6 7 8 9 10; do
    if python manage.py migrate --noinput 2>/dev/null; then
      DB_READY=1
      break
    fi
    echo "[entrypoint] 数据库未就绪（${i}/10），5s 后重试..."
    sleep 5
  done
fi
if [ "$DB_READY" -ne 1 ]; then
  echo "[entrypoint] 数据库长时间不可用，退出（由 restart 策略拉起重试）" >&2
  exit 1
fi

# 只有 web 容器负责迁移与权限种子：worker/beat 容器置 INIT_SKIP=1 跳过——它们各自容器内
# 没有 .init_done，不跳过的话每次重启都要重复跑一遍初始化（慢 CPU 下分钟级），
# 既拖慢启动又和 web 容器抢 CPU。
if [ "$INIT_SKIP" = "1" ]; then
  echo "[entrypoint] INIT_SKIP=1，跳过初始化命令（worker/beat 容器）"
elif [ -f .init_done ]; then
  echo "[entrypoint] .init_done 已存在，跳过初始化命令"
else
  echo "[entrypoint] 执行系统初始化（幂等，.init_done 防重复）..."
  python manage.py init_system || echo "[entrypoint] init_system 告警（可重试，不影响启动）"

  echo "[entrypoint] 补种角色与本地创世管理员（幂等，覆盖已初始化实例）..."
  python manage.py init_roles || echo "[entrypoint] init_roles 告警（不影响启动）"
  python manage.py init_local_admin || echo "[entrypoint] init_local_admin 告警（不影响启动）"
fi

if [ "$#" -eq 0 ]; then
  echo "[entrypoint] 启动 gunicorn (workers=${GUNICORN_WORKERS:-4}, threads=${GUNICORN_THREADS:-1})"
  # --preload：master 一次性完成 Django/DRF 应用加载（慢 CPU 下 30s+），fork 后 worker 秒级 ready
  exec gunicorn config.wsgi:application \
    --bind 0.0.0.0:8000 \
    --workers "${GUNICORN_WORKERS:-4}" \
    --threads "${GUNICORN_THREADS:-1}" \
    --timeout 300 \
    --preload
fi

exec "$@"
