# AGENTS.md

## AI 协作入口

**读取协议**：任务开始时按以下读取顺序加载——本文件（入口与约定）→ `.ai/project/`（模板项目层）→ `.ai/baseline/`（通用基线，按任务路由取规则与技能）→ `.ai/local/preferences.md`（个人本地偏好，若存在）。优先级：安全红线与硬门禁 > 项目层 > 通用基线 > 个人偏好；个人偏好只能改变个人习惯，不得放宽硬约束与验证门禁。首次接触（`.ai/local/preferences.md` 不存在或为空）时，先按 `.ai/baseline/skills/ai-init/SKILL.md` 的轻量流程初始化。对话变长、出现上下文压缩摘要或接手未完成任务时，先读 `.ai/local/current-task.md`，并可运行 `python .ai/baseline/scripts/context_brief.py` 重建约束与偏好锚点。规则详见 `.ai/baseline/rules/ai-collaboration.md`。

- 规则：`.ai/baseline/rules/`（14 篇，索引 `.ai/baseline/rules/README.md`）；技能：`.ai/baseline/skills/`（方案设计、编码、提交发布、PR、Issue、前后端验收、评审、文档、初始化）。
- 模板：`.ai/baseline/templates/`（方案/验收/PR/Issue/本地偏好与任务检查点）；复用工具：`.ai/baseline/tools/playwright/session.mjs`。
- 研发只读 MCP：`.ai/baseline/mcp/`（`docs-search`、`db-readonly`，按需注册）。
- 个人配置、偏好与任务检查点只写 `.ai/local/`（不入库）；提交前运行 `python .ai/baseline/scripts/check_assets.py`，自测运行 `python .ai/baseline/scripts/selftest.py`。


通用中后台后端模板（Django 6 + DRF），从真实项目剥离业务后沉淀的底座 + 一个示例业务域。
同族仓库：`../frontend`（Vue 3 中后台）、`../mcp-service-template`（通用 FastMCP 服务）——
三者独立进程，后端只以 HTTP JSON-RPC 消费外部服务。

## Stack

代码分层：**公共能力**在 `packages/platform-core`（发行名 `platform-core`，导入路径 `platform_core.*`，uv workspace 路径依赖，后续发布私有 PyPI）；**项目侧**示例业务与共享测试留在 `apps/`。业务项目只依赖版本化 `platform-core`，不直接改包内源码；业务字段扩展用独立 profile 模型。

Python 3.14 · Django 6.0 · DRF 3.17 · SimpleJWT（双 token + blacklist）· Celery 5（Redis broker，
结果落 django-celery-results）· Redis（可选）· PostgreSQL / SQLite · MinIO/S3（可选）·
drf-spectacular。包管理：**uv**（`uv.lock` 入库）。可选增强：`uv sync --extra ldap`。

默认零外部服务可跑：SQLite + locmem 缓存 + DB 会话 + 本地账号。

## 提交与发布

跨仓通用规范见 [`../docs/git-workflow.md`](../docs/git-workflow.md)（复制单套模板时请一并保留根 `docs/git-workflow.md`）。
模板同步与回馈规范见 [`../docs/template-sync.md`](../docs/template-sync.md)：公共层（`packages/platform-core`）由模板维护，业务项目同步模板后只覆盖公共包并按 Release 说明补齐接线；项目发现的通用修复按该文档拆分、中性化并回馈模板，不直接修改公共源码后长期分叉。
要点：提交信息 `type(scope): 正式中文描述`，不写版本号/阶段标识；主分支保持线性；非 chore 提交同步更新
`CHANGELOG.md` 的 `## [Unreleased]`（英文分类、扁平中文条目）；发布批次最后一笔收口版本，把 `Unreleased`
升为 `## [x.y.z] - YYYY-MM-DD` 并同步 `pyproject.toml` / `uv.lock` 与 `vX.Y.Z` tag；版本递增规则、tag/Release
同步与验收清单以规范为准。

## Setup

1. `uv venv && uv sync`
2. `cp config/.config.example.json5 config/.config.json5`，填 `SpecialUser.LOCAL_FOUNDER_ADMIN`
   （首次登录用的本地创世管理员；其余段全部可选）
3. 需要外部服务时用 `uv run --env-file .env ...`（本仓库不装 python-dotenv，`uv run` 也不默认
   读 `.env`），或部署侧由 docker `env_file` 注入
4. `uv run python manage.py init_system`
5. 走示例域：`uv run python manage.py init_demo_data`

需要域账号登录才装 LDAP：`.\scripts\install_python_ldap.ps1`（Windows 预编译轮子）→
`uv sync --extra ldap` → 在 `.config.json5` 补 `Base` + `AD` 两段。`settings.LDAP_ENABLED`
由"依赖已装且配了 `Base.AUTH_LDAP_SERVER_URI`"共同决定，缺任一条就只走 `ModelBackend`。

AD 账号写联动是另一项可选能力（默认关闭）：在 `.config.json5` 加 `ADManager` 段并 `enabled=true`
（`url`/`login_name`/`password`/`domain` 必填，可选 `user_ou_dn`/`ou_root_dn`/`product_name`/`auth_domain`），
建号/改资料/启停/重置密码/建部门即同步 ADManager Plus；缺段或 `enabled=false` 时只写本地库、不联网，
开发/测试 settings 强制禁用。接口字段见 `config/.config.example.json5`，诊断端点 `GET /user/admin/ad/connection`。

要 Postgres/Redis/MinIO：`.\docker\ctl.ps1 start`（`-e dev|prod`），并设 `DB_ENGINE=postgres`、
`REDIS_URL=redis://127.0.0.1:6379`。

## First run / init

`uv run python manage.py init_system` = `makemigrations` → `migrate` → `init_roles` →
`init_permissions` → `init_role_permissions` → `init_mcp_permissions`（`MCP_SERVICES` 为空则整步
跳过）→ `init_route_menu`（**仅当库里一条菜单都没有**）→ MinIO bucket（仅当配了 Storage 段）→
`init_local_admin`。写 `.init_done` 哨兵，重跑先删该文件。

## Commands

| Command | Notes |
|---|---|
| `uv run python manage.py runserver` | `:8000`，API 前缀 `/api/` |
| `uv run python manage.py test` | SQLite；`platform_core.auth_module` 之类可单跑 |
| `uv run python manage.py check` | 唯一预期告警：SQLite 的 `models.W047`（nulls_distinct） |
| `uv run python manage.py init_system` | 全量初始化（幂等） |
| `uv run python manage.py init_permissions` | 扫视图 → `AC_*`（增量补种，可反复跑） |
| `uv run python manage.py init_role_permissions` | 按 category + 动作后缀给默认角色补权限 |
| `uv run python manage.py init_route_menu` | 扫 `route_name` → 菜单；加新模块后要单独跑 |
| `uv run python manage.py init_mcp_permissions` | 每个注册服务 `GET {url}/permissions` → 灌码 + 分级 |
| `uv run python manage.py init_local_admin [--username U --password P] [--reset-password]` | 建/修本地创世管理员（不传账号密码时读 `SpecialUser.LOCAL_FOUNDER_ADMIN`） |
| `uv run python manage.py init_demo_data` | 播种示例商品 |
| `uv run python manage.py clean_temp_files` | 清 MinIO `temp/` 超 24h 对象 |
| `uv run ruff check .` / `uv run ruff format .` | 行宽 100、双引号、isort |
| `uv run python -m celery -A config worker -l INFO -P threads -c 6 -Q default` | worker（Windows 必须 `-m celery`） |
| `uv run python -m celery -A config beat -l INFO` | 全局只起一个 beat |
| `.\scripts\dev.ps1` / `.\scripts\dev-stop.ps1` | Windows 一键起停 runserver + worker + beat |
| `.\docker\ctl.ps1 start\|stop\|restart\|logs\|status` | 基础设施容器（无 ctl.sh） |
| `./scripts/deploy/deploy.sh up\|up-app` | 服务器侧全量 / 仅应用编排 |

## Architecture

### Permission codes

| Source | Format | Produced by | Example |
|---|---|---|---|
| 本仓库视图 | `AC_{module}{submodule}{action}`（前缀 3 + 6 位数字） | `init_permissions` 扫 `BaseViewMixin` 子类 | `AC_202001` |
| 外部服务 | `{PREFIX}_01{resource}{action}`（同 3 + 6 位） | `init_mcp_permissions` HTTP `GET {url}/permissions` | `SM_010103` |

动作码（`settings.PERMISSION_CONFIG["actions"]`，可在 `.config.json5` 的 `Permission` 段覆盖）：
menu `00` / list `01` / retrieve `02` / create `03` / update `04` / partial_update `05` /
destroy `06`。已占用模块码：`01` 认证、`02` 资源、`03` RBAC、`09` 数据字典、`10` 用户、
`20` 示例商品。两类码同存 `rbac_module_permission`（`is_system=True`，靠前缀区分），运行时都走
`packages/platform-core/platform_core/core/permissions.ActionPermission` + `utils/get_perm_code.PermCode`；视图没声明
`module_code`/`submodule_code` 时 `PermCode.get()` 返回 None = 放行。`AC_000000` 是
`SUPER_ADMIN` 角色在权限表里的种子码，也是前端 `hasAccessByCodes`/路由过滤的全权通配码；
**后端 `ActionPermission` 只对 `is_superuser=True` 绕过，并不会在接口侧展开 `AC_000000`**。

**哪些接口真被 `AC_*` 挡（本仓实测）**：只有显式覆写 `permission_classes = [ActionPermission]` 的视图——
带着示例域是四个视图八个动作（用户资料 GET+PUT、用户权限码 GET、示例商品列表 GET+POST、示例商品详情 GET+PUT+DELETE）；
用户偏好没声明 `module_code`，`PermCode.get` 对它返回 `None` 直接放行；管理端视图继承
`AdminBaseViewMixin` 停在 `IsStaffPermission`，权限码对它们只决定前端菜单/按钮显隐，不挡请求。
`scope_type = "PERSONAL"` 的 GET 视图**必须同时声明 `view_type = "OWN"`**：播种器对这类视图只登记
retrieve 码，没声明 OWN 时运行期按 `GET→list` 要一枚从不存在的码，该接口对非超管就永久 403
（超管走旁路，所以单超管实例看不出问题）。这条一致由
[`packages/platform-core/platform_core/core/tests/test_permission_code_coverage.py`](packages/platform-core/platform_core/core/tests/test_permission_code_coverage.py)
守着，两边都用生产代码自己算，不在测试里重实现规则。

### Response format

`resp(data, code, msg, http_status=None, **extra)` → `{code:int, message:str, data:any}`；
`Errcode` 三元组携带中文标签与 HTTP 状态；`packages/platform-core/platform_core/core/errors/exception_handler.py` 把
`BusinessException` / DRF 异常 / `ObjectDoesNotExist` / 未知异常统一收口成同形状。

### File storage

`utils/file_service.py`：`temp/<user_id>/<uuid>.<ext>` → `move()` 到永久目录
（如 `avatars/<user_id>/`）→ `generate_presigned_url()`（默认 1h）→ `clean_expired_temp()`。
后端由 `.config.json5` 的 `Storage` 段决定：该段存在且非空 ⇒ `STORAGES.default` 切到
S3/MinIO（`utils/file_service.py`、受限上传接口、`init_system` 的建 Bucket 步骤随之可用）；
没有该段则是 Django 默认本地存储，上述对象存储能力不启用。
`platform_core.resource_module` 的上传接口按 **URL 路径**锁定文件类型（扩展名白名单 + 角色门，
注册表在 `packages/platform-core/platform_core/resource_module/config.py` 的 `FILE_TYPES`），请求体改不了类型。

### Role → permission auto-assignment

`init_role_permissions` 零硬编码权限码，按 `category` + 动作后缀算：

| Role | Grant |
|---|---|
| SUPER_ADMIN | `AC_000000`（全权） |
| ADMIN | 全部系统码，读 + 写（写档只取 `03/04/06`；`05` 部分更新不在自动档内），data_scope=ALL |
| DEPT_MANAGER | USER_MGMT + SYSTEM_CFG + ROLE_MGMT/PERM_MGMT/DEPT_MGMT 读，data_scope=DEPT |
| USER / GUEST | USER_MGMT + SYSTEM_CFG 读，data_scope=OWN |
| AUDITOR | 上述读码中仅 action=02（详情），OWN |
| EXTERNAL | 空集，由管理员按需分配 |
| DATA_REVIEWER / PLATFORM_SERVICE | 不在该命令里：前者由界面授予，后者 `packages/platform-core/platform_core/core/task_utils.py` 首次使用时幂等创建并按外部服务前缀授 ALL |

外部服务码的分级在 `init_mcp_permissions` 里按末两位动作码算（读 `01/02/08`）。

### Other wiring

- **认证**：access 在响应体（前端 sessionStorage），refresh 在 HttpOnly Cookie
  `refresh_token`（path `/api/auth/refresh`、SameSite=Strict、**会话级**——不写 Max-Age/Expires，
  Secure 由 `REFRESH_COOKIE_SECURE`，production 强制 True）；`/api/auth/refresh` 只从 Cookie 读，
  轮换并拉黑旧值；登出同时拉黑 refresh 与当前 access 的 JTI；`/api/auth/validate` 只读校验（验签 +
  过期 + 黑名单 → 401，返回 user/roles/permissions/team_ids 给外部服务构造身份），续签只走 refresh。
- **会话级 cookie 与 sessionStorage 是一对，改一个必须看另一个**：新标签页的 access 天生是空的，
  靠这枚 cookie 静默续一次（前端 `router/resume.ts`，每页签只试一次）；若把 cookie 写成 7 天持久，
  "重启浏览器必须重新登录"就被静默废掉。
- **续签身份护栏**：`/api/auth/refresh` 是匿名端点，会比对"cookie 属主"（刚验签轮换出的 access token，
  可信）与"请求头那枚 access token 声称的属主"（不验签、按设计就是过期的一枚）；不一致则拒发令牌、
  作废旧 cookie（`-401007 会话身份不一致`）。前端续签请求必须带上当前 access token 才比得上。
  解出来的载荷只用于比对，**绝不允许**用于授权或签发。
- **设备**：`utils/get_device.py` 用 UA+IP 的 SHA-256 做标识，`DeviceTypeChoices` 分 PC/MOBILE，
  上限取 `DEVICE_CONFIG`（默认各 5），超限先清过期再淘汰最旧。
- **数据作用域**：`utils/scoped_query.get_scoped_queryset(model, user, scope, entity_type)` 与
  写入侧 `owner_id` 口径一致：personal = 用户 pk、team = **部门 id**（部门树来自
  `packages/platform-core/platform_core/core.roles.user_team_ids`）、platform = NULL；`scope` 参数只收敛"看哪一档"，绝不放松归属。
- **缓存**：`utils/cache_service.py`（SWR + 三级失效 + 账户定向失效 + 注册表预热）；预热任务
  `platform_core.core.tasks.refresh_cache_task` 由 beat 跑。
- **MCP 客户端**：`utils/mcp_client.py` 的 `call_mcp(service, tool, token=... | user=...)`；
  默认 30s 超时、读重试 3 次、写重试 0；会话缓存键必须是 `URL + 身份`（`_session_key`）。
- **日志**：`service.request`（请求）/ `service.audit`（业务审计）；`RequestLogMiddleware`
  跳过 `/api/auth/validate`。

## Gotchas

- **迁移文件入库**：`apps/*/migrations/0001_initial.py` 随仓库发布，clone 后 `migrate`/`test`
  直接可用（上游业务仓库曾 gitignore 它们，模板不沿用）。改模型仍需自己 `makemigrations`。
- **时间一律 naive**：`USE_TZ = False`、`TIME_ZONE = Asia/Shanghai`；Celery 同步设
  `CELERY_ENABLE_UTC = False`。别引入 aware datetime，别做跨时区换算。
- **权限缓存按用户主键**：key `user:perms:<pk>`（cache 别名 `user_permissions`，TTL 1h）。
  测试里 `TestCase` 回滚会让下一个工厂用户复用同一主键 → `ApiTestCase.setUp` 每例
  `caches["user_permissions"].clear()`；自己写测试或授权后立即断言时也要清。
- **locmem 下主动失效退化为 no-op**：`cache_service.invalidate` 依赖 Redis 的 ZSET 索引与
  `delete_pattern`，未配 `REDIS_URL` 时异常被吞、只等 TTL 过期 + SWR 后台刷新（功能正确，但
  写后立即读可能看到旧值）。`RBACService` 的权限缓存走 Django cache API，两种后端都生效。
- **`invalidate_cache` 是装饰器工厂**：当普通函数调用只会静默返回 decorator、不产生失效动作；
  写路径要失效请调 `invalidate(prefix, scope=..., scope_id=...)`。
- **`init_system` 不补菜单**：库里已有任意菜单时它跳过 `init_route_menu`；新增模块后单独跑该
  命令（它自身按 `(title, name, path, parent)` 幂等）。权限与角色权限则是增量补种，可反复跑。
- **`resp()` 的关键字是 `msg`**：传 `message=...` 会被并入响应体（覆盖同名字段），不报错但不是
  约定用法。
- **LDAP 只作为可选 extra**：`packages/platform-core/platform_core/auth_module/backends.py` 顶层 import `ldap`，未装 extra 时
  Django 根本不会装载该路径（不入 `AUTHENTICATION_BACKENDS`），不要把它当硬依赖；
  本地账户（`UserInfo.auth_source=LOCAL`）在 LDAP 后端里被显式跳过、回落 `ModelBackend`。
- **`.config.json5` 缺失是合法状态**：`Permission`/`Device` 有代码默认、`Storage`/`Base`/`AD`
  缺段即不启用；不要为了"跑起来"就制造空段。
- **Redis db 划分固定**：0 缓存 / 1 会话 / 2 权限 / 3 Celery broker；共用 Redis 时改
  `KEY_PREFIX`（改名时要一起换）。
- **Windows 控制台编码**：GBK 终端下含 emoji/中文的命令行输出可能 `UnicodeEncodeError`
  （`init_system` 末尾的完成提示就是这种情形：报错前工作已完成、`.init_done` 已写）。
  设 `PYTHONIOENCODING=utf-8` 再跑。**禁止用 PowerShell 批量替换文件**（会毁中文编码），
  批量改动一律用文件工具逐文件处理。
- **Windows Celery**：`.venv\Scripts\celery.exe` 是 uv trampoline，启动会失败，
  用 `python.exe -m celery` 代替（`scripts/dev.ps1` 已这么做）。
- **慢 CPU 上的登录**：`packages/platform-core/platform_core/core/hashers.py` 把 PBKDF2 降到 `PBKDF2_ITERATIONS`（默认 10 万）
  次并在验证通过后自动重哈希；`gunicorn --preload` 下不要开 `PERM_SYNC=1` 让多 worker 并发同步
  权限，权限码由入口命令一次写好。
- **`UserInfo` 与默认角色由信号自动建**：`User` 保存即建 `UserInfo` 并按
  superuser/staff/active 挂 `SUPER_ADMIN`/`ADMIN`/`USER`/`GUEST` 之一。造测试数据时不要手写
  第二份 `UserInfo`。
- **`Permission.name` 全表唯一**：外部服务权限名撞车时 `init_mcp_permissions` 会自动追加服务名
  区分，人工灌码时要沿用同样的处理。

## Testing

- 跑法：`uv run python manage.py test`（或 `DJANGO_ENV=testing` 强制 testing 设置——它会摘掉
  `REDIS_URL`，确保不依赖 Redis）。
- 零外部服务：SQLite + locmem + mock；LDAP 相关用例在未 `uv sync --extra ldap` 时自动 skip。
- 基类与工厂：`apps/tests/base.py`（`ApiTestCase`）、`apps/tests/factories.py`；
  示例样板看 `apps/demo_module/tests/test_product.py`（正向 CRUD + 权限闭环：无码 403 →
  授权并清缓存后 200）。
- 认证类回归在 `packages/platform-core/platform_core/auth_module/tests/`（登录/刷新/黑名单/伪造 token、MCP 客户端单测与集成）。

## Apps

| App | module_code | Purpose |
|---|---|---|
| `platform_core.core` | — | resp/Errcode/异常处理、`BaseViewMixin`、`ActionPermission`、中间件、hasher、管理命令、Celery 通用任务与 `task_utils`、默认角色表 |
| `platform_core.auth_module` | `01` | 登录/登出/刷新/只读校验/权限码接口、`Device`、可选 LDAP 后端与角色对齐 |
| `platform_core.user_module` | `10` | `UserInfo`/`Department`/`UserPreference`、建号信号、本地账号管理、部门树 |
| `platform_core.rbac_module` | `03` | `Role`/`Permission`/`RolePermission(+Scope)`/`UserRole`/`RouteMenu`、`RBACService`、菜单下发接口 |
| `platform_core.resource_module` | `02`（上传）/ `09`（字典） | 类型受限上传、`DataDict` 三级作用域、临时文件清理命令 |
| `apps.demo_module` | `20` | 示例商品域：新模块照抄这里，做完从 `INSTALLED_APPS` 摘掉 |
| `platform_core.tenant_module` | — | 租户管理、登录租户编码、租户隔离与平台/租户管理员边界 |
