# Service Backend — Generic Django 6 + DRF Admin Platform Template

一个开箱即用的**中后台后端模板**：把一个真实上线项目的通用底座（认证 / RBAC / 菜单 / 文件 /
作用域 / 后台任务 / 分层配置）剥离业务后沉淀下来，用来起手新的管理端 API 服务。

**Stack**: Python 3.14+ · Django 6.0 · DRF 3.17 · SimpleJWT（双 token + 黑名单）· Celery 5 ·
Redis（可选）· PostgreSQL / SQLite · MinIO/S3（可选）· drf-spectacular · uv

同族模板：`../frontend`（Vue 3 + Vite + Ant Design Vue 中后台前端）、
`../mcp-service-template`（通用 FastMCP + SQLAlchemy CRUD 服务）。三者是**互相独立的进程/服务**，
后端只通过 HTTP JSON-RPC 消费外部服务（`utils/mcp_client.py` + `settings.MCP_SERVICES` 注册表，
模板默认不登记任何服务）。

---

## Features

零配置即可启动：默认 SQLite + 内存缓存 + DB 会话 + 本地账号，不需要 Postgres/Redis/MinIO/LDAP。
下面这些是"写第一个业务模块之前就已经存在"的能力。

- **统一响应信封** — `packages/platform-core/platform_core/core/response.py` 的 `resp(data, code, msg)` → `{code, message, data}`
  （可选 `error/prev/next/pages`）；`Errcode` 枚举三元组 `(值, 中文标签, HTTP 状态)` 统一错误码；
  `custom_exception_handler` 把业务异常/DRF 异常/未捕获异常全部收口成同一信封（不吐 500 裸栈）。
- **权限码自动扫描** — 视图声明 `module_code` / `submodule_code` 即可，
  `init_permissions` 遍历所有 `BaseViewMixin` 子类生成 `AC_{module}{submodule}{action}` 权限码；
  运行时 `ActionPermission` + `PermCode.get()` 按 HTTP 方法推导当前码并比对用户权限集。
- **前端菜单自动生成** — 视图声明 `route_name` / `sub_route_name`，`init_route_menu` 生成
  `RouteMenu` 树；`/api/menu/all` 按前端路由结构下发，管理端另有菜单 CRUD 接口。
- **角色权限自动分级** — `init_role_permissions` 按权限的 `category` + 动作后缀（读档 `00/01/02`、
  写档 `03/04/06`）算出各默认角色的权限集，**零硬编码权限码**（`05` 部分更新不在自动写档内）；
  外部服务的权限码同样按码结构分级。
- **JWT 双 token + 轮换黑名单** — access 15 分钟走响应体（前端 sessionStorage），refresh 7 天写
  HttpOnly Cookie（`refresh_token`，`path=/api/auth/refresh`，SameSite=Strict），刷新即轮换并拉黑
  旧 token，登出同时拉黑 refresh 与当前 access 的 JTI；`/api/auth/validate` 为**只读**校验端点
  （强验签 + 黑名单，绝不签发/续签），供外部服务转发校验；`/api/auth/codes` 下发权限码列表。
- **设备指纹与会话数限制** — `Device` 按 UA+IP 哈希记录会话，PC/移动端各自限量（默认 5），
  超限时先清过期、仍超限则淘汰最旧设备；同一设备重复登录自动注销旧令牌。
- **RBAC 权限缓存** — 权限集按用户主键缓存在 `user_permissions` 缓存别名（1h），
  `UserRole` / `RolePermission` / 角色继承变更由信号在事务提交后失效（失效失败不回滚业务）。
- **三级数据作用域** — `utils/models.ScopedModel`（`scope` = platform/team/personal + `owner_id`）
  与 `utils/scoped_query.get_scoped_queryset`：读收敛与写归属共用一份口径，团队档取部门树
  （`user_team_ids`），归属只由后端按当前用户推导、不接受前端回传；现成例子是 `DataDict`
  （`/api/resource/dict`）。
- **文件服务（MinIO/S3）** — `utils/file_service.py`（临时上传 / 移动 / 删除 / 预签名 URL /
  过期清理），`packages/platform-core/platform_core/resource_module` 提供**按 URL 锁定类型**的受限上传（扩展名白名单 + 角色门，
  类型不由请求体决定），`clean_temp_files` 清理 `temp/` 下超过 24 小时的对象。
- **Celery 已接线** — `config/celery.py`（`autodiscover_tasks` + `CELERY` 命名空间）、结果落
  `django-celery-results`、队列路由与 beat 周期表集中在 `config/settings/base.py`；
  `packages/platform-core/platform_core/core/task_utils.py` 给出租约锁（`task_lock` / `renew_lock`）、后台执行身份
  （`get_system_user`）、预热视角用户（`get_cache_surrogate_user`）、内部 token 签发；
  `packages/platform-core/platform_core/core/tasks.py` 提供缓存预热任务，示例 `demo_module` 留了一条心跳任务证明链路可跑。
- **通用缓存引擎** — `utils/cache_service.py`：SWR 读路径装饰器 / 即调即用版、按
  platform/team/personal 三级失效、按数据账户定向失效、注册表 + beat 后台预热、单飞锁。
- **外部服务接入层（可选）** — `settings.MCP_SERVICES` 注册表（默认空）+
  `utils/mcp_client.py` 以 HTTP JSON-RPC 调用 `<url>/mcp` 的 `tools/call`：读写分类重试
  （写工具与确定性失败绝不重试）、SSE 与纯 JSON 双解析、会话按 `URL + 身份` 隔离、
  `mcp_health()` 探活；`init_mcp_permissions` 从 `GET {url}/permissions` 发现权限码灌进同一张表。
- **分层配置** — `DJANGO_ENV` 选设置模块（development / production / testing）；密钥与基础设施
  只走环境变量；`config/.config.json5`（gitignored）承载 Permission / Device / Storage /
  SpecialUser / LDAP，**每段都可选**，缺段即用代码默认。
- **其它底座** — 请求日志中间件（`service.request`）与审计日志（`service.audit`）、
  降低 PBKDF2 迭代次数并自动重哈希的 hasher、`APIViewRouter`（非 ViewSet 的 APIView 注册）、
  `SnakeModel`（蛇形表名）/ `BaseEnum`（一份枚举同时给 Django choices 与前端下拉）、
  drf-spectacular OpenAPI（`/api/schema/`）。
- **迁移文件随仓库发布** — clone 之后直接 `migrate` / `test` 建得出表，不依赖本地现生成。

## Quick start

```bash
uv venv && uv sync                                  # Python 3.14+，依赖走 uv.lock

cp config/.config.example.json5 config/.config.json5
# 只填 SpecialUser.LOCAL_FOUNDER_ADMIN（{username, password}）——首次登录用的本地创世管理员

uv run python manage.py init_system                 # 迁移 + 角色/权限/菜单/本地管理员
uv run python manage.py init_demo_data              # 播种示例商品
uv run python manage.py runserver                   # http://127.0.0.1:8000/api/
```

`init_system` 依次跑 `makemigrations` → `migrate` → `init_roles` → `init_permissions` →
`init_role_permissions` → `init_mcp_permissions`（注册表为空时整步跳过）→ `init_route_menu` →
MinIO Bucket（配了 Storage 段才做）→ `init_local_admin`，最后写 `.init_done` 哨兵文件；
重跑需先删除该文件。全程零外部服务。

Windows 默认 GBK 终端下，命令末尾的完成提示可能抛 `UnicodeEncodeError`（初始化本身已全部执行、
`.init_done` 已写入）。设 `PYTHONIOENCODING=utf-8` 即可避免。

登录后跑通示例链路：

```bash
curl -s -X POST http://127.0.0.1:8000/api/auth/login \
  -H 'Content-Type: application/json' \
  -d '{"username":"<LOCAL_FOUNDER_ADMIN.username>","password":"<password>"}'
# → {"code":0,"message":"成功","data":{"accessToken":"eyJ...","deviceIdentifier":"..."}}

curl -s http://127.0.0.1:8000/api/demo/products -H 'Authorization: Bearer <accessToken>'
```

对应权限码：示例商品模块 `module_code=20`、子模块 `20`（列表）/`21`（详情），
GET 列表 = `AC_202001`、POST 创建 = `AC_202003`、PUT 更新 = `AC_202104`……
前端菜单为 `/demo/product`（由 `route_name="Demo"` + `sub_route_name="Product"` 生成）。

## Example domain: `apps/demo_module`

模板自带一个最小业务域（商品 CRUD），把"一个新模块要接的全部线"演示了一遍：

| 文件 | 演示内容 |
|---|---|
| `models.py` | `SnakeModel` 蛇形表名、`BaseEnum` 枚举同时喂 Django choices 与前端下拉、对外唯一业务码 `code`（主键不外露） |
| `serializers.py` | 读 / 建 / 改三个序列化器拆开（`code` 创建必填、之后不可改） |
| `views/product_views.py` | `AdminBaseViewMixin`（JWT + is_staff）+ `ActionPermission`、`module_code`/`submodule_code`/`category`/`route_name` 元数据、一律 `resp()` 返回 |
| `urls.py` | `APIViewRouter` 注册 `/api/demo/products` 与 `/api/demo/products/<code>` |
| `management/commands/init_demo_data.py` | 幂等播种中文演示数据 |
| `tasks.py` | 心跳任务 + `CELERY_BEAT_SCHEDULE` 登记方式 |
| `tests/test_product.py` | `ApiTestCase` 直签 JWT 跑完整 HTTP 栈；含"授权后才放行"的权限闭环用例 |

## Project structure

```
config/
├── settings/           # base.py（共用）+ development / production / testing，DJANGO_ENV 选择
├── urls.py             # /api/ 下 include 各 app 路由 + /api/schema
├── celery.py           # Celery 应用（autodiscover + CELERY 命名空间），config/__init__ 导入即注册
├── wsgi.py / asgi.py   # 部署入口（默认 settings.production，并预加载 URLConf）
└── .config.example.json5   # 外部分层配置模板（复制成 .config.json5，每段可选）
apps/
├── demo_module/        # 示例商品域（module_code 20）：复制它开始写自己的业务
└── tests/              # 共享测试基类 ApiTestCase + factory_boy 工厂（非 app，不入 INSTALLED_APPS）
packages/platform-core/ # 公共能力包（发行名 platform-core，uv workspace 路径依赖，可发布到私有 PyPI）
└── platform_core/
    ├── core/           # resp/Errcode/异常处理/BaseViewMixin/ActionPermission/中间件/hashers
    │   └── management/commands/   # init_system / init_roles / init_permissions /
    │                               # init_role_permissions / init_route_menu / init_mcp_permissions
    ├── auth_module/    # 登录/登出/刷新/只读校验/权限码接口、Device、可选 LDAP 后端与角色对齐
    ├── user_module/    # User/UserInfo/Department/UserPreference、建号信号、本地账号管理接口
    ├── rbac_module/    # Role/Permission/RolePermission(+Scope)/UserRole/RouteMenu + RBACService 缓存
    ├── resource_module/ # 类型受限上传、DataDict（三级作用域）、clean_temp_files
    └── tenant_module/  # 租户、登录租户隔离、用户/角色/部门/审计的租户归属
utils/                  # cache_service / file_service / scoped_query / view_scanner /
                        # get_perm_code / get_device / mcp_client / routers / models / string
docker/                 # compose.yml（PG+Redis+MinIO）+ compose.dev.yml + compose.app.yml（应用）
                        # + ctl.ps1 + .env.example
scripts/                # dev.ps1 / dev-stop.ps1 / install_python_ldap.ps1 / ldap_check.py /
                        # sync-reqs.ps1 / deploy/{entrypoint.sh,deploy.sh}
docs/                   # INDEX / LOCAL_DEPLOYMENT / SERVER_DEPLOYMENT
manage.py · pyproject.toml · Dockerfile · .env.example
```

## Add a new business module

照着 `apps/demo_module` 复制改名即可，六步：

1. **建 app**：`apps/<name>_module/`（`__init__.py` + `apps.py`），加进
   `config/settings/base.py` 的 `INSTALLED_APPS`。模型用 `utils/models.py` 的
   `SnakeModel`（表名）/ `BaseEnum`（枚举）/ `ScopedModel`（需要平台-团队-个人分档时），
   然后 `uv run python manage.py makemigrations <name>_module`。
2. **序列化器**：`serializers.py` 按"读 / 建 / 改"拆开；对外定位用业务 `code`，不用自增主键。
3. **视图**：放在 `apps/<name>_module/views/` 下的子模块文件里，并在 `views/__init__.py`
   导出（扫描器 import `<app>.views`，只认从该模块可见的类）。继承 `AdminBaseViewMixin`
   （JWT + is_staff）或 `BaseViewMixin`，覆写 `permission_classes = [ActionPermission]`，
   声明元数据：`module_code`（全项目唯一、两位数字）、`module_name`、`submodule_code`、
   `submodule_name`、`category`（取 `PermCategoryChoices` 的名字，如 `BUSINESS_OPS`）、
   `route_name`（+ 可选 `sub_route_name`）。返回一律 `resp(data=..., code=Errcode.SUCCESS)`。
4. **路由**：`urls.py` 用 `utils/routers.APIViewRouter` 注册 `<name>/...` 前缀，并在
   `config/urls.py` 里 `include`。
5. **种权限与菜单**：`uv run python manage.py init_permissions`（首次出现的码）+
   `init_role_permissions`（按分级补默认分配）+ `init_route_menu`。注意 `init_system` 只在
   **完全没有菜单数据**时才跑菜单初始化，给已上线实例加菜单要单独执行该命令。
6. **测试**：`apps/<name>_module/tests/test_*.py`，继承 `apps.tests.base.ApiTestCase`
   （自动播种角色、按用例清权限缓存），用 `auth_client(user)` 直签 JWT 打完整 HTTP 栈；
   参考 `demo_module` 的正向链路 + 权限闭环两组用例。跑 `uv run python manage.py test apps.<name>_module`。

可选扩展：定时/异步任务写自己的 `tasks.py`，并在 `config/settings/base.py` 的
`CELERY_TASK_ROUTES` / `CELERY_BEAT_SCHEDULE` 登记；读接口要缓存就用
`utils.cache_service.get_cached` / `@cached`，写路径记得 `invalidate(prefix, scope=...)`
（`invalidate_cache` 是装饰器工厂，当普通函数调用不产生任何失效动作）。

## Rename the project

模板用中性占位命名：发行包名 `service-backend`、缓存/会话前缀 `service_admin`、Celery 应用名
`service_admin`、库名 `dev_service_admin` / `service_admin`、API 标题 `Service Backend API`、
日志名 `service.request` / `service.audit`、compose 项目名 `service-platform`。

改名由内置脚本一次完成（默认只预览，确认后加 `--write`）：

```bash
uv run python scripts/rename_project.py my_app \
    --project my-platform --display "My Platform" --write
uv sync                                  # 重建锁文件与元数据
uv run python manage.py test apps        # 确认没改坏
```

脚本只替换字符串、不改目录名（`apps` / `config` / `utils` 保持稳定）；`uv.lock` 不参与替换，
改完由 `uv sync` 重新生成。替换范围覆盖 `pyproject.toml` 的 `name`、`config/settings/base.py`
的 `KEY_PREFIX` 与 `utils/mcp_client.py` 的版本查询名、`config/celery.py`、`config/{wsgi,asgi}.py`
注释、`config/settings/{development,production}.py` 的默认库名、`docker/compose*.yml` 的
`container_name` 与 `scripts/deploy/deploy.sh` 标题；仍建议改完用全局搜索复查残留占位名。

## Commands

| Command | Notes |
|---|---|
| `uv venv && uv sync` | 建环境装依赖（dev 组默认激活）；`uv sync --extra ldap` 才装域账号支持 |
| `uv run python manage.py init_system` | 全量初始化（幂等，`.init_done` 哨兵防重复） |
| `uv run python manage.py init_demo_data` | 播种示例商品 |
| `uv run python manage.py runserver` | 开发服务器（默认 `:8000`，API 前缀 `/api/`） |
| `uv run python manage.py migrate` / `makemigrations` | 迁移文件已入库，日常只在新建模型后 makemigrations |
| `uv run python manage.py init_permissions` | 扫描视图 → `AC_*` 权限码（增量补种） |
| `uv run python manage.py init_role_permissions` | 按 category + 动作后缀给默认角色补权限 |
| `uv run python manage.py init_route_menu` | 扫描 `route_name` → 前端菜单（`init_system` 只在无菜单时跑它） |
| `uv run python manage.py init_mcp_permissions` | 遍历 `MCP_SERVICES`：`GET {url}/permissions` → 灌权限码并分级 |
| `uv run python manage.py init_roles` | 幂等补种 8 个默认角色 |
| `uv run python manage.py init_local_admin` | 按 `SpecialUser.LOCAL_FOUNDER_ADMIN` 建/修本地创世管理员（`--reset-password` 强制重置） |
| `uv run python manage.py clean_temp_files` | 清理 MinIO `temp/` 下超 24h 的对象 |
| `uv run python manage.py test` | 全量测试（SQLite，零外部服务） |
| `uv run python manage.py test apps.demo_module` | 单 app 测试 |
| `uv run ruff check .` / `uv run ruff format .` | Lint / 格式化（line-length 100、双引号） |
| `uv run python manage.py check` | Django 系统检查 |
| `uv run python -m celery -A config worker -l INFO -P threads -c 6 -Q default` | Celery worker（Windows 走 `-m celery`，`.venv` 里的 `celery.exe` trampoline 不可用） |
| `uv run python -m celery -A config beat -l INFO` | 定时调度（全局只起一个 beat） |
| `.\scripts\dev.ps1` / `.\scripts\dev-stop.ps1` | Windows 一键起/停 runserver + worker + beat |
| `.\docker\ctl.ps1 start` | 起 Postgres + Redis + MinIO 基础设施（`-e dev` 或 `-e prod`，另有 stop / restart / logs / status） |

环境变量默认**不会**被自动读取：本仓库不依赖 python-dotenv，`uv run` 也不默认加载 `.env`，
需要文件注入时显式写 `uv run --env-file .env python manage.py ...`，或在部署侧由
docker `env_file` / systemd `EnvironmentFile` 提供。

## Configuration reference

只列代码里真正读取的变量（`grep os.environ` 口径）。

| Env var | Meaning | Default | Read in |
|---|---|---|---|
| `DJANGO_ENV` | 选设置模块：`development` / `production` / `testing` | `development` | `config/settings/__init__.py`, `base.py` |
| `JWT_SECRET_KEY` | Django `SECRET_KEY`；生产缺失即拒绝启动，非生产用内置 dev 密钥并告警 | — | `base.py` |
| `JWT_SIGNING_KEY` | SIMPLE_JWT 独立签名密钥（与 SECRET_KEY 分离）；生产缺失拒绝启动，非生产沿用 `SECRET_KEY` | — | `base.py` |
| `REFRESH_COOKIE_SECURE` | refresh cookie 的 `Secure` 标记（`1/true/yes`）；production 强制 True | `false` | `base.py` |
| `DJANGO_ALLOWED_HOSTS` | 逗号分隔主机列表；**生产必填**（禁止 `*`） | — | `production.py` |
| `CORS_ALLOWED_ORIGINS` | 逗号分隔前端来源（生产） | 空 | `production.py` |
| `DB_ENGINE` | 开发库：`sqlite`（零外部服务）/ `postgres` | `sqlite` | `development.py` |
| `DB_NAME` / `DB_USER` / `DB_PASSWORD` / `DB_HOST` / `DB_PORT` | 数据库连接；开发仅 `DB_ENGINE=postgres` 时生效，生产必填 | `dev_service_admin` / `postgres` / `postgres` / `127.0.0.1` / `5432`（生产 DB_NAME 默认 `service_admin`，其余为空） | `development.py`, `production.py` |
| `DJANGO_TEST_DB_NAME` | 并发跑测试时指定独立测试库名（仅 postgres 开发分支需要） | — | `development.py` |
| `REDIS_URL` | 配了才启用 Redis：db 0 缓存 / 1 会话 / 2 权限；不配走 locmem + DB 会话 | — | `base.py` |
| `CELERY_BROKER_URL` | broker 地址 | `{REDIS_URL 或 redis://127.0.0.1:6379}/3` | `base.py` |
| `CONFIG_JSON5_PATH` | 外部分层配置文件路径 | `config/.config.json5` | `base.py` |
| `MCP_SERVICES` | 逗号分隔的外部服务名列表（每个名字再配下面两个变量） | 空（不登记任何服务） | `base.py` |
| `MCP_<NAME>_URL` / `MCP_<NAME>_PREFIX` | 该服务的基址与权限码前缀，拼进 `settings.MCP_SERVICES` | — | `base.py` |
| `MEDIA_URL` / `MEDIA_ROOT` | 生产媒体路径 | 空 | `production.py` |
| `PBKDF2_ITERATIONS` | 降低登录哈希开销的迭代次数（慢 CPU 环境） | `100000` | `packages/platform-core/platform_core/core/hashers.py` |
| `PERM_SYNC` | 置 `1` 时启动后台线程自动补种权限（默认关，权限由 `init_system` 写） | — | `packages/platform-core/platform_core/core/apps.py` |
| `ORG_UNIT_TERM` | 界面组织单元默认称谓：`department`（部门）/ `team`（团队）；只影响前端显示文案，个人偏好可覆盖 | `department` | `config/settings/base.py` |
| `DJANGO_SETTINGS_MODULE` | 由 `manage.py` / `config/*` 设默认值，一般无需覆盖 | `config.settings`（wsgi/asgi 为 `config.settings.production`） | `manage.py`, `config/` |

`config/.config.json5` 各段（全部可选，模板见 `config/.config.example.json5`）：
`SpecialUser`（`LOCAL_FOUNDER_ADMIN` 本地创世管理员、`LDAP_*` 名单）、
`Permission`（前缀与动作码，缺省 `AC_` + menu/list/retrieve/create/update/partial_update/destroy）、
`Device`（两端设备数上限，缺省各 5）、`Storage`（给了 ENDPOINT/ACCESS_KEY/SECRET_KEY/BUCKET
就切到 S3/MinIO，否则回落本地存储）、`Base` + `AD`（仅在使用 LDAP 且已装可选 extra 时读取）、
`ADManager`（AD 账号写联动，默认关闭；`enabled=true` 且 `url`/`login_name`/`password`/`domain` 齐全时
平台账号与部门写操作同步 ADManager Plus，失败经响应信封 `ad_sync` 如实提示，未启用时不联网）。

## Permission codes

| 来源 | 格式 | 生成方式 | 例 |
|---|---|---|---|
| 本仓库视图 | `AC_{module}{submodule}{action}`（前缀 3 + 6 位数字） | `init_permissions` 扫描 `BaseViewMixin` 子类 | `AC_202001` |
| 外部服务 | `{PREFIX}_01{resource}{action}`（同样 3 + 6 位） | `init_mcp_permissions` 走 `GET {url}/permissions` 发现 | `PD_010103` |

- 动作码取自 `settings.PERMISSION_CONFIG["actions"]`：`menu=00` / `list=01` / `retrieve=02` /
  `create=03` / `update=04` / `partial_update=05` / `destroy=06`（GET 一次生成 list + retrieve；
  视图 `scope_type="PERSONAL"` 时只生成 retrieve）。
- 本仓库已占用模块码：`01` 认证、`02` 资源上传、`03` RBAC、`09` 数据字典、`10` 用户、
  `20` 示例商品。新模块挑一个未用的两位数字。
- `AC_000000` 是超级权限，只发给 `SUPER_ADMIN`。
- 两类码写进**同一张表** `rbac_module_permission`（`is_system=True`，靠前缀区分），
  运行时走同一条 `ActionPermission` 检查路径——外部服务的权限不需要单独的权限类。
- 角色分级由码的结构算出：本仓库看动作后缀与 `category`，外部服务看末两位动作码
  （读档 `01/02/08`，除 `06/07` 外给 ADMIN）。

## Testing & quality

```bash
uv run python manage.py test                 # 全量；内存/文件 SQLite，无需 Postgres/Redis/LDAP
uv run python manage.py test platform_core.auth_module
uv run ruff check .                          # 行宽 100、双引号、isort；RUF001-003 刻意 ignore（中文注释）
uv run ruff format .
uv run python manage.py check                # 仅剩 SQLite 的 W047（nulls_distinct）告警
```

- 测试基类 `apps/tests/base.ApiTestCase`：自动 `init_roles`、每个用例前清 `user_permissions`
  缓存（权限集按用户主键缓存，主键会被复用）、`auth_client()` / `auth_headers()` 直签 JWT。
- 工厂在 `apps/tests/factories.py`（User/Staff/SuperUser/Department/Role/Permission/
  RolePermission/UserRole/RouteMenu/Device）。
- 未安装 LDAP 可选 extra 时，`test_ldap_reconcile` 那批用例自动 skip（不算失败）。
- 不要擅自打开 pyproject 里被 ignore 的规则；`[tool.mypy]` 已配 django/drf 插件，但 mypy
  不在 dev 组里，需要时 `uv add --dev mypy`。

## Docker deployment

基础设施（应用本地跑）：

```bash
cp docker/.env.example docker/.env      # 改数据库/MinIO 口令
docker compose -f docker/compose.yml --env-file docker/.env up -d
# Windows 等价： .\docker\ctl.ps1 start（-e dev 会叠加 compose.dev.yml + docker/.env.dev）
```

服务与端口：PostgreSQL 18（5432）、Redis 8（6379）、MinIO 9000（控制台 9001）。

全量应用编排（web + Celery worker + beat + 前端）走 `docker/compose.app.yml`，
它按 `../.env.production` 注入环境变量、只读挂载 `config/.config.production.json5`
（两者都被 `.dockerignore` / `.gitignore` 排除在镜像与仓库之外），容器入口
`scripts/deploy/entrypoint.sh` 会等库、迁移、跑 `init_system`（worker/beat 用 `INIT_SKIP=1`
跳过）再以 gunicorn 起服务：

```bash
./scripts/deploy/deploy.sh up          # 基础设施 + 应用
./scripts/deploy/deploy.sh up-app      # 只起应用（已有现成 PG/Redis/MinIO）
```

详见 `docs/SERVER_DEPLOYMENT.md`。

## Docs

- `docs/INDEX.md` — 文档目录
- `docs/LOCAL_DEPLOYMENT.md` — 本地起服务（带 / 不带 Docker 依赖）
- `docs/SERVER_DEPLOYMENT.md` — 生产部署检查清单
- `AGENTS.md` — 给 AI / 新成员的仓库速查（约定与踩坑）

## License

MIT（发布前请在仓库根补一份 `LICENSE` 文件）。
