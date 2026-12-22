# 服务器部署指南

面向 Ubuntu/CentOS 类 Linux 服务器。两种编排模式（同一份 `docker/compose.app.yml`）：

- **A. 全量**：基础设施（PostgreSQL + Redis + MinIO）与应用（web + Celery worker + beat + 前端）
  一起起，适合干净的服务器。
- **B. 仅应用**：已有现成的 Postgres/Redis/MinIO 实例，只起应用容器。

不用 Docker 的起法见文末"手工部署（gunicorn + systemd）"。

## 前置要求

| 项 | 要求 |
|---|---|
| OS | Ubuntu 22.04/24.04 LTS（其他发行版等价，命令以 apt 为例） |
| Docker | Engine 24+ 与 Compose v2（`docker compose version`） |
| 资源 | 建议 4 核 8 GB 起（gunicorn `--preload` 后 worker 以多进程并行，线程数设 1） |
| 端口 | 应用 `8000`（由 nginx 反代对外），基础设施 `5432`/`6379`/`9000`/`9001` |
| 时区 | 全链路按东八区：容器 `TZ=Asia/Shanghai`，Django `USE_TZ = False`（时间一律 naive） |

```bash
sudo apt update && sudo apt install -y docker.io docker-compose-v2 git
sudo usermod -aG docker "$USER"    # 重新登录生效
docker compose version
```

## 1. 取代码

模板家族目录布局是 `{backend, frontend}` 同级（`compose.app.yml` 里前端构建上下文写死为
`../../frontend`）：

```bash
git clone <backend-repo> admin-platform-template/backend
git clone <frontend-repo> admin-platform-template/frontend
cd admin-platform-template/backend
```

只部后端时，把 `docker/compose.app.yml` 里的 `frontend` 服务删掉，或改用
`docker compose -f docker/compose.yml -f docker/compose.app.yml ... up -d backend-web`
指定服务名。

## 2. 两份配置文件（都必须存在）

| 文件 | 作用 | 谁读它 |
|---|---|---|
| `docker/.env.prod`（由 `docker/.env.example` 复制） | compose 层变量：镜像 tag、基础设施端口与口令、`BACKEND_PORT`/`FRONTEND_PORT` | `scripts/deploy/deploy.sh` 的 `--env-file`、`compose.yml` |
| `.env.production`（仓库根，由 `.env.example` 复制） | 应用进程的环境变量 | `compose.app.yml` 的 `env_file: ../.env.production` |
| `config/.config.production.json5`（由 `config/.config.example.json5` 复制） | 分层配置：`SpecialUser` / `Storage` / `Permission` / `Device` / LDAP | Django settings，路径由 `CONFIG_JSON5_PATH` 指定 |

两份密钥文件与 `.config.json5` 都在 `.gitignore` / `.dockerignore` 里：**只留在宿主机，
运行时以挂载或 `env_file` 注入，绝不进镜像、不进仓库**。

### `docker/.env.prod` 要点

```bash
TZ=Asia/Shanghai
DB_PG_DEFAULT_USER=postgres
DB_PG_DEFAULT_PASSWORD=<强口令>
DB_PG_DEFAULT_DB=service_admin
STORAGE_MINIO_ROOT_USER=<非默认账号>
STORAGE_MINIO_ROOT_PASSWORD=<强口令>
BACKEND_PORT=8000
```

### `.env.production` 必填清单

```bash
# 三个"缺失就会出事"的项
DJANGO_ENV=production            # 见下方告警：不设它，缺失密钥的保护不会生效
JWT_SECRET_KEY=<随机 64+ 字符>
JWT_SIGNING_KEY=<另一个随机 64+ 字符，与 SECRET_KEY 分离>

DJANGO_ALLOWED_HOSTS=api.example.com        # 逗号分隔；缺失时生产直接拒绝启动
CORS_ALLOWED_ORIGINS=https://admin.example.com
REFRESH_COOKIE_SECURE=true                  # production 设置会强制 True

DB_NAME=service_admin DB_USER=<账号> DB_PASSWORD=<口令> DB_HOST=<地址> DB_PORT=5432
REDIS_URL=redis://<地址>:6379                # 不配则退回内存缓存 + DB 会话（生产不建议）
# CELERY_BROKER_URL 缺省为 {REDIS_URL}/3

# 分层配置文件位置：compose.app.yml 把生产配置挂在容器内这个路径上，必须显式指过去
CONFIG_JSON5_PATH=/app/config/.config.production.json5

# 可选：接入外部 MCP 服务（默认不登记任何服务）
# MCP_SERVICES=product
# MCP_PRODUCT_PREFIX=PD_
# MCP_PRODUCT_URL=http://127.0.0.1:8001
```

> **重要**：`JWT_SECRET_KEY` / `JWT_SIGNING_KEY` 的"生产缺失即拒绝启动"保护，判的是
> `DJANGO_ENV` 这个变量（`config/settings/base.py`）。`config/wsgi.py` 默认把设置模块指到
> `config.settings.production`，但那不会让 `DJANGO_ENV` 变成 `production`——只设
> `DJANGO_SETTINGS_MODULE` 而漏设 `DJANGO_ENV` 时，缺失密钥会静默退回仓库内置的 dev 密钥。
> 两个变量都要设（`Dockerfile` 已设 `DJANGO_SETTINGS_MODULE`，`DJANGO_ENV` 由
> `.env.production` 提供）。

### `config/.config.production.json5` 要点

- `SpecialUser.LOCAL_FOUNDER_ADMIN`：至少一个本地超管，作为 LDAP 不可用时的找回入口
  （`entrypoint.sh` 每次全新容器都会跑 `init_local_admin`，但只在配置存在时生效）。
- 用 MinIO/S3 才写 `Storage` 段（`ENDPOINT` 在 compose 网络里可写 `minio:9000`；
  模式 B 用现成实例时写真实地址，不能用 compose 服务名）。
- 用域账号才写 `Base` + `AD`，且镜像要改为装 LDAP extra 构建
  （`Dockerfile` 里把 `uv sync --frozen --no-dev --no-install-project` 加上 `--extra ldap`）。
- 要用 AD 账号写联动（平台建号/改部门同步 AD）才写 `ADManager` 段并 `enabled=true`；它与
  LDAP extra 无关，`url`/`login_name`/`password`/`domain` 必填，`user_ou_dn` 必须落在登录搜索基之内，
  `ou_root_dn` 缺失时建部门只提示未同步。不配置则完全只写平台库。
- **不要留空的 `Storage` 段**：settings 只判断段是否存在且非空，空值段会把默认存储切成
  凭据为空的 S3 后端。

## 3. 构建与启动

```bash
./scripts/deploy/deploy.sh up          # 模式 A：基础设施 + 应用
./scripts/deploy/deploy.sh up-app      # 模式 B：只起应用（连接现成服务）
./scripts/deploy/deploy.sh ps
./scripts/deploy/deploy.sh logs
./scripts/deploy/deploy.sh stop
```

展开后的等价命令：

```bash
docker compose -f docker/compose.yml -f docker/compose.app.yml --env-file docker/.env.prod \
  up -d --build
# 模式 B： docker compose -f docker/compose.app.yml --env-file docker/.env.prod up -d --build
```

容器由 `scripts/deploy/entrypoint.sh` 负责：等库（最多 10 次 × 5s）→ `migrate` →
`init_system`（幂等，`.init_done` 防重复）→ `init_roles` + `init_local_admin`（覆盖已初始化实例）
→ `gunicorn config.wsgi:application --bind 0.0.0.0:8000 --workers ${GUNICORN_WORKERS:-4}
--threads ${GUNICORN_THREADS:-1} --timeout 300 --preload`。

worker / beat 容器带 `INIT_SKIP=1`，不重复跑迁移与初始化（它们各自容器内没有 `.init_done`，
否则每次重启都要整遍初始化、还和 web 抢 CPU）。三个应用的 systemd 之外的编排要点：

- **beat 全局只能一个实例**（多起会重复投递周期任务）。
- worker 只消费 `default` 队列（`CELERY_TASK_DEFAULT_QUEUE`）；业务 app 若给自己的任务声明专用
  队列，按队列再拆 worker 服务并调 `-c` 并发。
- 只有 web 容器负责迁移与权限种子；多副本部署时同样只让一个副本跑初始化。

## 4. nginx 反向代理 `/api`

前端 SPA 与 API 同源时（推荐，refresh cookie 是 `SameSite=Strict`），典型配置：

```nginx
server {
  listen 443 ssl http2;
  server_name admin.example.com;
  # ssl_certificate ...; ssl_certificate_key ...;

  client_max_body_size 50m;            # 上传接口按业务上限放大

  location / {
    root /srv/service-admin-frontend;  # 前端构建产物
    try_files $uri $uri/ /index.html;
  }

  location /api/ {
    proxy_pass http://127.0.0.1:8000;
    proxy_set_header Host              $host;
    proxy_set_header X-Real-IP         $remote_addr;
    proxy_set_header X-Forwarded-For   $proxy_add_x_forwarded_for;
    proxy_set_header X-Forwarded-Proto $scheme;
    proxy_read_timeout 60s;            # 按最慢接口的实际耗时放大
  }
}
```

要点：

- `Host` 必须透传成真实域名，且该域名要在 `DJANGO_ALLOWED_HOSTS` 里，否则 400。
- HTTPS 是 refresh cookie 带 `Secure` 的前提；同域反代 `/api` 时前端不需要额外跨域配置，
  跨域部署才需要把前端来源写进 `CORS_ALLOWED_ORIGINS`（`CORS_ALLOW_CREDENTIALS` 已开）。
- 设备指纹取的是 `request.META["REMOTE_ADDR"]` + UA（`utils/get_device.py`）。经代理后
  `REMOTE_ADDR` 恒等于代理地址，同一 UA 的用户会共享设备计数——需要在 Django 之前按部署环境
  还原真实客户端 IP（Django 侧可选 `SECURE_PROXY_SSL_HEADER`，或按自有代理中间件写回
  `REMOTE_ADDR`）。
- 后端日志全走 stdout（`LOGGING` 只配了 console handler），因此用 `docker logs` / journald
  收集，不必挂 `logs/` 目录。

## 5. 部署后验证

```bash
docker compose -f docker/compose.yml -f docker/compose.app.yml --env-file docker/.env.prod ps
curl -s -o /dev/null -w '%{http_code}\n' https://admin.example.com/api/schema/   # 200
curl -s -X POST https://admin.example.com/api/auth/login \
  -H 'Content-Type: application/json' \
  -d '{"username":"<LOCAL_FOUNDER_ADMIN.username>","password":"<口令>"}' | head -c 200
```

逐项确认：

- [ ] 登录返回 `code:0` 与 `accessToken`，响应带 `Set-Cookie: refresh_token=...`（含
      `HttpOnly`、`Secure`、`Path=/api/auth/refresh`）。
- [ ] `GET /api/auth/codes` 返回权限码；`GET /api/menu/all` 返回菜单树。
- [ ] 权限码与菜单已灌入：数量与代码里声明 `module_code` 的视图量级一致（命令见下）。
- [ ] 用了外部服务：`docker compose logs backend-web | grep -i mcp` 无长期报错；
      `init_mcp_permissions` 已灌入对应前缀的权限码。
- [ ] 起了 MinIO：Bucket 已由 `init_system` 创建（或手工建好）；上传接口可拿到预签名 URL。
- [ ] Celery 心跳任务结果落表：`django_celery_results_taskresult` 有周期新增行。
- [ ] `DJANGO_ENV=production` 已生效（缺失密钥时应当拒绝启动，而不是告警后跑起来）。

计数与结果表检查：

```bash
docker compose -f docker/compose.app.yml exec backend-web python manage.py dbshell
# select count(*) from rbac_module_permission;
# select count(*) from rbac_module_route_menu;
# select task_name, status, date_done from django_celery_results_taskresult
#   order by date_done desc limit 3;
```

## 6. 手工部署（不用 compose）

```bash
uv sync --frozen --no-dev                      # 需要域账号时加 --extra ldap
export DJANGO_ENV=production
set -a; . ./.env.production; set +a            # 或交给 systemd 的 EnvironmentFile=
gunicorn config.wsgi:application --bind 127.0.0.1:8000 --workers 4 --threads 1 \
  --timeout 300 --preload
python -m celery -A config worker -l INFO -P threads -c 4 -Q default -n worker@%h
python -m celery -A config beat   -l INFO
```

静态文件由 nginx 直接伺服 `collectstatic` 目录（`STATIC_ROOT = BASE_DIR/static`），
`/api/` 反代到 gunicorn。Django 侧进程与 beat 进程都由 systemd 托管，
`ExecStart` 走上面三条命令。

## 7. 备份与回滚

- 数据库：`pg_dump`（模式 A 可用
  `docker compose exec postgres pg_dump -U postgres service_admin > backup.sql`），
  恢复用 `psql -U postgres -d service_admin < backup.sql`。
- 对象存储：MinIO 桶（`temp/` 可丢，永久目录如 `avatars/` 必须备）。
- 配置：`.env.production` + `config/.config.production.json5` + `docker/.env.prod`
  三份文件在仓库之外，单独归档（丢了就没法起服务）。
- 回滚：镜像用 `BACKEND_TAG` / `FRONTEND_TAG` 打标签，回滚即改 tag 重新 `up -d`；
  **数据库迁移不自动回滚**，涉及字段变更时先备份再升、必要时用可前向兼容的迁移分两步发。

## 8. 常见故障

| 症状 | 处理 |
|---|---|
| 启动即 `ImproperlyConfigured: DJANGO_ALLOWED_HOSTS 缺失` | 生产必填（禁止 `*`），见 `.env.production` 清单 |
| 起了但用的是弱密钥 | 十有八九是漏设 `DJANGO_ENV=production`（见上文告警框）：内置 dev 密钥会静默生效 |
| 容器起来但读不到生产分层配置 | `CONFIG_JSON5_PATH` 未指向挂载点 `/app/config/.config.production.json5` |
| 所有接口 400 `Invalid HTTP_HOST` | nginx 未透传 `Host`，或该域名不在 `DJANGO_ALLOWED_HOSTS` |
| 前端刷新后仍 401 | cookie 没带上：确认走 HTTPS、前端与 API 同源（`SameSite=Strict`）、`Path` 命中 `/api/auth/refresh` |
| Redis 连不上 | 权限/会话退回内存与 DB 会话，功能不中断但多实例间不共享；`utils/cache_service` 的主动失效会退化为等 TTL |
| 周期任务重复执行 | 起了多个 beat；只保留一个 |
| 长任务被重复投递 | Redis broker 的 `visibility_timeout` 为 6h，超过该时长的任务需自行分片；任务侧用 `platform_core.core.task_utils.task_lock` 做租约锁并 `renew_lock` 续期 |
| 登录在慢 CPU 服务器上超时 | `PBKDF2_ITERATIONS`（默认 10 万）与 `FastPBKDF2PasswordHasher` 已在底座里；仍慢则调低该值，旧哈希会在验证通过后自动重哈希 |
