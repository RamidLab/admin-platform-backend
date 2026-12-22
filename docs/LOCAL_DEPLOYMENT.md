# 本地部署指南

在开发机上把后端跑起来。两条路线：

- **路线 A（推荐起步）**：零外部服务——SQLite + 内存缓存 + DB 会话 + 本地账号，
  不装 Postgres/Redis/MinIO，也不需要 LDAP。
- **路线 B（和生产一致）**：用 `docker/` 起 PostgreSQL + Redis + MinIO，本地进程连这些服务，
  Redis 缺席时主动缓存失效与 Celery 才有真实语义。

## 系统要求

| 项 | 要求 |
|---|---|
| Python | 3.14+（仓库有 `.python-version`，`uv` 会自动挑版本） |
| 包管理 | [uv](https://docs.astral.sh/uv/)（`uv.lock` 入库，禁用 pip 直装） |
| Git | 可选，克隆用 |
| Docker | 仅路线 B 需要（Desktop 或 Engine 均可） |

路线 B 的端口占用：PostgreSQL `5432`、Redis `6379`、MinIO `9000`（控制台 `9001`）。

## 路线 A：零外部服务

```bash
uv venv && uv sync                            # 只装核心依赖，不装 LDAP

cp config/.config.example.json5 config/.config.json5
# 编辑 config/.config.json5：只填 SpecialUser.LOCAL_FOUNDER_ADMIN =
#   { "username": "devadmin", "password": "<够长的口令>" }
# 其余段（Base/AD/Storage/Permission/Device）保持原样或删掉都行

uv run python manage.py init_system           # 迁移 + 角色/权限/菜单 + 本地创世管理员
uv run python manage.py init_demo_data        # 播种 5 条示例商品
uv run python manage.py runserver             # http://127.0.0.1:8000/api/
```

Windows 默认 GBK 终端下，`init_system` 的完成提示可能抛 `UnicodeEncodeError`
（**初始化在那之前已全部完成**，`.init_done` 已写）。先设 `PYTHONIOENCODING=utf-8` 再跑即可。

验证：

```bash
curl -s -X POST http://127.0.0.1:8000/api/auth/login \
  -H 'Content-Type: application/json' \
  -d '{"username":"devadmin","password":"<口令>"}'
# → {"code":0,"message":"成功","data":{"accessToken":"eyJ...","deviceIdentifier":"..."}}

curl -s http://127.0.0.1:8000/api/demo/products \
  -H "Authorization: Bearer <accessToken>"
# → {"code":0,...,"data":{"total":5,"items":[...],"category_options":[...]}}
```

浏览器侧看 OpenAPI：`http://127.0.0.1:8000/api/schema/`。

### 路线 A 的已知退化

| 现象 | 原因 |
|---|---|
| 写完数据立刻读可能看到旧值 | `utils/cache_service.py` 的主动失效依赖 Redis 的 ZSET 索引与 `delete_pattern`，locmem 下异常被吞、只等 TTL 过期 + SWR 后台刷新 |
| 上传类接口不可用 | 未配 `Storage` 段时是 Django 本地存储，`utils/file_service.py` 与 MinIO 相关命令不适用 |
| Celery worker/beat 起了也不干活 | broker 是 Redis；本机没有 Redis 时 worker 只会反复重连（Web 侧照常同步跑，业务不受影响） |
| `manage.py check` 报 `models.W047` | SQLite 不支持 `UniqueConstraint.nulls_distinct`，是告警不是错误 |
| 权限缓存行为与生产不同 | 未配 `REDIS_URL` 时权限缓存走 locmem（`RBACService` 用 Django cache API，两种后端都正确） |

## 路线 B：带 Docker 服务

### 1. 起基础设施

```bash
cp docker/.env.example docker/.env         # 改数据库口令与 MinIO root 口令
docker compose -f docker/compose.yml --env-file docker/.env up -d
```

Windows 等价（同一份 `compose.yml`，`-e dev` 会叠加 `compose.dev.yml` 与
`docker/.env.dev`，改用 bind mount 到 `docker/dev_data/`）：

```powershell
.\docker\ctl.ps1 start            # 或 -e dev
.\docker\ctl.ps1 status
.\docker\ctl.ps1 logs
.\docker\ctl.ps1 stop             # 加 -v 会连数据卷一起删（危险）
```

控制脚本只提供 PowerShell 版（`ctl.ps1`），Linux/macOS 直接用上面的 `docker compose` 命令。

### 2. 让本地进程连这些服务

环境变量仍需显式注入（本仓库不自动读 `.env`）：

```bash
export DB_ENGINE=postgres DB_NAME=dev_service_admin DB_USER=postgres DB_PASSWORD=<口令> \
       DB_HOST=127.0.0.1 DB_PORT=5432 REDIS_URL=redis://127.0.0.1:6379
uv run python manage.py migrate
uv run python manage.py init_system     # 这次会额外建 MinIO Bucket（若配了 Storage 段）
```

Redis 的库分配固定：`0` 缓存、`1` 会话、`2` 用户权限、`3` Celery broker（由
`CELERY_BROKER_URL` 覆盖）。

### 3. 启用 MinIO/S3 文件存储

在 `config/.config.json5` 里把注释掉的 `Storage` 段整段取消注释并填值（`ENDPOINT` 写
`127.0.0.1:9000`、`ACCESS_KEY`/`SECRET_KEY` 对齐 `docker/.env` 的 `STORAGE_MINIO_ROOT_*`、
`BUCKET` 自定义）。**不要保留一个值全空的 `Storage` 段**：settings 只要看到该段存在且非空
就会切到 S3 后端。切完重跑 `init_system`（需先删 `.init_done`）会自动建桶。

### 4. Celery（worker + beat）

```bash
# 一条命令起 runserver + worker + beat（Windows）
.\scripts\dev.ps1
.\scripts\dev-stop.ps1        # 停后台进程

# 或手工分进程
uv run python -m celery -A config worker -l INFO -P threads -c 6 -Q default -n worker@%h
uv run python -m celery -A config beat -l INFO
```

Windows 上 `.venv\Scripts\celery.exe` 是 uv trampoline、起不来，一律走 `python -m celery`。
`celery beat` 全局只能起一个实例（多起会重复投递周期任务）。

验证链路：`beat` 每 30 分钟投递一次示例心跳任务，跑过后 `django_celery_results_taskresult`
表里会多出行：

```bash
uv run python manage.py dbshell
# select task_name, status, date_done from django_celery_results_taskresult
#   order by date_done desc limit 3;
```

### 5. LDAP/AD 域账号（可选增强）

```powershell
.\scripts\install_python_ldap.ps1     # Windows 准备 python-ldap（预编译轮子/源码构建）
uv sync --extra ldap
```

然后在 `config/.config.json5` 填 `Base`（`AUTH_LDAP_SERVER_URI` / `AUTH_LDAP_BIND_DN` /
`AUTH_LDAP_BIND_PASSWORD`）与 `AD`（用户与组搜索基 DN、三个组 DN）两段——
**依赖已装 + `Base.AUTH_LDAP_SERVER_URI` 非空**才置起 `settings.LDAP_ENABLED`，
否则只走本地账号 `ModelBackend`，其余功能不受影响。连通性排查：`uv run python
scripts/ldap_check.py`。

### 6. AD 账号写联动（可选，默认关闭）

平台新建/修改/停用/重置账号、新建部门时可经 **ADManager Plus REST API** 同步写入 AD。
它独立于上面的 LDAP 登录（不需要 `--extra ldap`），在 `config/.config.json5` 加 `ADManager` 段并
`enabled=true` 即启用（`url` / `login_name` / `password` / `domain` 必填，`user_ou_dn` /
`ou_root_dn` / `product_name` / `auth_domain` / `user_template` 可选，样例见
`config/.config.example.json5`）。缺段或 `enabled=false` 时联动层静默禁用，只写本地库、不联网；
`DJANGO_ENV=development` / `testing` 下强制禁用，本地开发不会写真实 AD。管理页可通过
`GET /api/user/admin/ad/connection` 查看启用状态与连通性。

## 常用开发命令

```bash
uv run python manage.py test                        # 全量测试（SQLite，零外部服务）
uv run python manage.py test apps.demo_module       # 单 app
uv run python manage.py init_permissions            # 改视图元数据后补权限码
uv run python manage.py init_role_permissions       # 给默认角色补分级
uv run python manage.py init_route_menu             # 补菜单（init_system 只在无菜单时才跑它）
uv run python manage.py init_local_admin --reset-password   # 忘了本地管理员密码时按配置重置
uv run python manage.py makemigrations              # 改模型后
uv run ruff check . && uv run ruff format .
uv run python manage.py shell
```

## 故障排除

| 症状 | 处理 |
|---|---|
| `ImproperlyConfigured: JWT_SECRET_KEY 缺失` | 只在 `DJANGO_ENV=production` 触发；本地别设成 production，或按 `.env.example` 提供密钥 |
| `Invalid HTTP_HOST header: 'testserver'` / 400 | `ALLOWED_HOSTS` 不含该主机；开发设置只放行 `127.0.0.1`/`localhost`，用 `SERVER_NAME=localhost` 或改走 `DJANGO_ENV=testing` |
| 登录 200 但接口 403 | `ActionPermission` 拦的：给该角色授 `AC_*` 码，然后清 `user_permissions` 缓存（权限集按用户主键缓存 1h）；`is_staff=False` 会在权限检查之前就被 `AdminBaseViewMixin` 拒掉 |
| 刷新 token 拿不到 Cookie | refresh cookie 是 HttpOnly、`path=/api/auth/refresh`、`SameSite=Strict`；Apifox/curl 手工测要自己带 `Cookie: refresh_token=...` |
| 改了 `.config.json5` 不生效 | 确认文件路径（默认 `config/.config.json5`，可用 `CONFIG_JSON5_PATH` 指到别处）；JSON5 允许注释，报错时先查尾逗号/引号 |
| 端口被占 | 改 `docker/.env` 里的 `DB_PG_DEFAULT_PORT` / `CACHE_REDIS_DEFAULT_PORT` / `STORAGE_MINIO_API_PORT` |
| 想彻底重来 | 删 `.init_done` + `db.sqlite3`（或 `docker compose ... down -v`）后重跑 `init_system` |

更多约定与坑见 [../AGENTS.md](../AGENTS.md)；生产环境见 [SERVER_DEPLOYMENT.md](./SERVER_DEPLOYMENT.md)。
