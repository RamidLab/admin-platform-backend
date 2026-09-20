#!/bin/bash
# Service Admin 一键部署脚本（服务器 Linux）
# 用法:
#   ./scripts/deploy/deploy.sh up          # 全量：基础设施 + 应用（适合无现成 PG/Redis/MinIO）
#   ./scripts/deploy/deploy.sh up-app      # 仅应用（适合已有现成 PG/Redis/MinIO，env 指向外部服务）
#   ./scripts/deploy/deploy.sh stop        # 停止全部
#   ./scripts/deploy/deploy.sh logs        # 查看日志
#   ./scripts/deploy/deploy.sh ps          # 查看状态
set -e

cd "$(dirname "$0")/../.."

ENV_FILE="--env-file docker/.env.prod"
FULL="docker compose -f docker/compose.yml -f docker/compose.app.yml $ENV_FILE"
APP="docker compose -f docker/compose.app.yml $ENV_FILE"

case "${1:-up}" in
  up)
    echo "==> 全量部署：基础设施（postgres/redis/minio）+ 应用（web/worker/beat/前端）..."
    $FULL up -d --build
    $FULL ps
    ;;
  up-app)
    echo "==> 仅部署应用（连接现成 PG/Redis/MinIO，按 .env.production 配置）..."
    $APP up -d --build
    $APP ps
    ;;
  stop)
    $FULL down
    ;;
  logs)
    $FULL logs -f --tail=200
    ;;
  ps)
    $FULL ps
    ;;
  *)
    echo "用法: $0 {up|up-app|stop|logs|ps}"
    exit 1
    ;;
esac
