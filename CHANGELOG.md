# 更新日志

本文件记录项目中所有重要变更。

格式基于 [Keep a Changelog](https://keepachangelog.com/zh-CN/1.1.0/)，并遵循
[语义化版本控制](https://semver.org/lang/zh-CN/)。

## [Unreleased]

### Changed

- **AI 协作资产迁移至模板总仓**：移除本仓内置的 `.ai/`、`CLAUDE.md`、`.cursor/`、`.claude/`、`.workbuddy/skills/` 与适配生成的 `.github` 协作模板；通用基线与模板族项目层统一在模板总仓 `admin-platform-template` 根 `.ai/` 维护，`AGENTS.md` 的 AI 协作入口改为指向总仓读取协议与基线路径。
- **文档修正**：`README.md` 的「Rename the project」改为使用内置 `scripts/rename_project.py`（默认预览，确认后 `--write`；改完 `uv sync` 并跑测试），移除过时的「尚未内置改名脚本」说明。

## [0.3.1] - 2026-12-29

### Added

- **个人资料接口补充租户字段（通用能力）**：`UserService.build_user_profile` 返回 `tenantName`、`tenantCode`（与 `tenantId`/`isPlatformTenant` 同源）；`UserBaseViewMixin.queryset` 增加 `select_related("info__tenant")`；`test_profile.py` 新增租户字段单测 2 条（共 6 条）。

## [0.3.0] - 2026-12-28

### Added

- **偏好注册表严格对象校验（通用能力）**：`preference_registry.py` 新增 `PreferenceProperty(kind: bool|int, min, max)` 与 `strict_object` 类型（只允许 `v` 与声明字段，逐字段校验布尔/整数类型与数值区间），供业务项目注册受约束的对象偏好；`test_preferences.py` 增至 37 条。
- **Vben 界面外壳偏好上云**：偏好注册表新增内置键 `ui.vben.preferences`（类型 `preferences_snapshot`，group 界面，16KB，version 1），校验仅存相对默认值的差异快照：顶层仅 `v/values/custom`、values 仅允许 Vben 13 个偏好组、字段仅基础类型/基础类型数组、禁止 `__proto__` 等非法键、深度 ≤ 4、字符串 ≤ 200；`test_preferences.py` 增至 37 条（含全量选项快照体积/非法组/超限/版本/越权隔离）。
- **用户偏好基础设施**：`platform_core/user_module/preference_registry.py` 偏好键注册表（白名单、默认值、结构版本 `version`、大小上限、`sensitive`/`storage` 标记；内置 `table.page_size`、`table.density`、`org_unit_term`；业务项目经 `USER_PREFERENCE_EXTRA_MODULE` 追加，模板示例键 `table.demo_product.columns`）；`UserPreferenceView` 增加注册表校验、`updated_at` 与无 `key` 时清空全部；新增 `PUT /api/user/preferences/batch`（整批校验、按 key upsert、`base_updated_at` 乐观锁冲突返回最新值）与 `GET /api/user/preferences/registry`；错误码 `USER_PREFERENCE_KEY_INVALID` / `USER_PREFERENCE_VALUE_INVALID`；`test_preferences.py` 扩到 26 条。
- 新增界面组织称谓默认配置 `settings.ORG_UNIT_TERM`（`team`=团队 / `department`=部门，模板默认 `department`，可用同名环境变量覆盖）与公共配置接口 `GET /api/config/public`（登录即可读取，返回 `org_unit_term`）；前端据此在菜单/页面/数据范围文案统一显示「部门」或「团队」，个人偏好存在时优先。补充公共配置接口测试。

## [0.2.1] - 2026-12-28

### Changed

- **文档**：`AGENTS.md` 补充模板同步与回馈规范入口（根 `docs/template-sync.md`），说明公共层归属、模板到业务项目的同步步骤与业务项目回馈通用修复的流程。

- **公共能力包化**：`core`、`auth_module`、`user_module`、`rbac_module`、`resource_module`、`tenant_module` 迁入 `packages/platform-core`（发行名 `platform-core`，导入路径 `platform_core.*`），根项目改用 uv workspace 路径依赖；迁移文件与 app label 保持不变，模板仍可零外部服务直接运行，并为后续发布私有 PyPI 做准备。

### Added

- **AD 账号联动（可选公共能力，默认关闭）**：新增 `user_module/admp.py`（ADManager Plus REST 客户端）、`admp_sync.py`（用户/部门字段到 AD 属性的映射与编排）、`ldap_cache.py`（改名后 DN 缓存失效），以及 `GET /user/admin/ad/connection`、`GET /user/admin/ad/users` 诊断端点；用户创建/编辑/停用/重置密码与部门创建/改名/删除在 `ADManager` 配置启用时同步 AD，失败通过响应信封 `ad_sync` 如实告知操作员，未启用时不联网、行为与之前一致；外部租户账号与部门不写 AD。默认关闭，配置写法见 `config/.config.example.json5`；开发/测试 settings 强制禁用。同步修正 LDAP 属性映射不再覆写 `username`，并在登录凭据被拒时清除缓存的 DN。

- **系统管理公共能力对齐**：用户资料补充 `tenantId` / `isPlatformTenant`；新增 `GET /user/admin/tenant-stats` 按租户分组计数；用户角色读取按当前租户收窄；RBAC 权限计算过滤已禁用权限、补齐 `DEPT_TREE` 范围权重、范围明细对任意档位生效；数据范围模板校验租户可授予权限码；补充租户分组回归用例。
- **多租户后端能力**：新增租户模块与平台租户种子，提供租户管理、停用与影响面接口；登录支持租户编码并按租户签发/校验 JWT；用户、部门、角色、数据范围模板与操作审计按租户归属隔离；租户管理员与平台专用端点权限分离；补充租户与系统管理端接口回归用例。

## [0.2.0] - 2026-12-22

### Added

- **通用系统管理后端能力**：RBAC 新增数据范围模板（`DataScopeTemplate` /
  `DataScopeTemplateItem`）与操作审计（`AuditLog`）模型与迁移，权限码管理端完整序列化字段；
  新增权限码详情/编辑/删除、角色-权限整单分配、数据范围模板 CRUD、审计日志分页查询端点；
  角色/权限/模板写操作与用户管理写操作统一落审计。
- **用户管理增强**：用户列表支持关键字/状态/来源/角色/部门筛选与分页（不带分页参数时保持
  原数组返回兼容旧调用），新增批量启用/停用/分配角色端点与停用账号端点；本地账号创建支持
  邮箱、手机、电话、部门与角色参数。
- **通用分页工具** [`packages/platform-core/platform_core/core/pagination.py`](packages/platform-core/platform_core/core/pagination.py)：管理端列表统一
  `{items, pagination}` 信封。

### Changed

- **文档规范**：在 `AGENTS.md` 关联根目录 `docs/git-workflow.md`，明确模板族提交信息、逐提交 CHANGELOG、版本收口、tag 与 Release 规范。

### Fixed

- **本地账号创建校验提示**：`POST /user/admin/local` 校验失败时按字段返回可读原因（初始密码长度、账号缺失/过长、邮箱格式、账号已存在），不再只返回笼统的“校验失败”；补充对应回归用例。

## [0.1.2] - 2026-11-05

### Added

- **运行期要的码与播种器登记的码之间有了覆盖守卫**（[`packages/platform-core/platform_core/core/tests/test_permission_code_coverage.py`](packages/platform-core/platform_core/core/tests/test_permission_code_coverage.py)）：
  两边都用生产代码自己算（运行期 `PermCode.get`、播种侧 `init_permissions` 真实入库的结果），
  测试里重实现一遍"GET→list / OWN→retrieve"只会跟着写它的人一起错。
  本仓实测范围是四个视图八个动作（示例域的两个商品视图在装 `ActionPermission` 的名单里；
  管理端视图停在 `IsStaffPermission`，码只决定前端显隐），下限刻意取 3——那是派生项目删掉示例域后剩下的数量。
  两轮变异各只咬预期的红并**点名到码**：撤 `view_type="OWN"` ⇒ 报 `AC_031001`；
  把播种器的 PERSONAL 分支改成登记 list ⇒ 主判据与负控同红并报 `AC_101002`/`AC_031002`。

### Fixed

- **`/api/rbac/codes` 对非超管是永久 403**：播种器对 `scope_type="PERSONAL"` 的视图只登记 retrieve 码
  （`AC_031002`），而 `PermCode.get` 在视图没声明 `view_type="OWN"` 时按 GET→list 要 `AC_031001`——
  那枚码在权限表里根本不存在，也就无法授予任何角色；超管走 `is_superuser` 旁路，所以这处不一致一直没露头。
  [`permission_views.py`](packages/platform-core/platform_core/rbac_module/views/permission_views.py) 补上 `view_type = "OWN"`。
  这条是在把它当底座的新项目上做活体验收时撞出来的，修法与守卫一起回传。
- **校验失败说不出是哪几格**：`custom_exception_handler` 把 DRF 已经算好的字段级错误整条丢掉，
  任何表单失败到屏上都只剩一句"校验失败"（`data` 恒为 `null`）。现在 `data` 原样带出字段错误、
  `message` 点出格名（`校验失败：code、name`）。
  连带一条：原文既然原样上屏，它的语言就成了界面的一部分——`LANGUAGE_CODE` 停在 `en-us` 时屏上印
  `This field is required.`，改 `zh-hans` 后是「这个字段是必填项。」。
  连带面量过：simplejwt 的 zh 目录没收录 `Token is blacklisted`，`auth_module/services.py` 里那句按
  英文原文的比对仍然成立（全仓只有那一处这样比），整仓无回归。
  用例见 [`packages/platform-core/platform_core/core/tests/test_validation_envelope.py`](packages/platform-core/platform_core/core/tests/test_validation_envelope.py)。
- **角色写入逼调用方交出一个读侧永远不会回给的键**：`parent_ids` 声明为 `write_only` 却没关 `required`，
  于是"读一次详情、改一格、写回去"这条最自然的往返**必然** 422，而 422 又说不出原因（上一条）。
  改为可选即可——`update()` 本来就把"没给 parents"当作不动层级。
- **cookie 还在、人已不在时，续签回的是 404**：`TokenRefreshSerializer` 验签时取 `token.user`，
  账号被删就抛 `User.DoesNotExist`，视图只包了 `TokenError` 那一臂，异常于是落到全局
  `ObjectDoesNotExist → 404 数据不存在` 的映射上，DEBUG 下还把 ORM 原文念进 `detail`。
  现在按"这枚凭证不再有效"答复（`401 / -401004 / 会话已失效，请重新登录`）并顺手把那枚 cookie 作废
  （照身份不一致那臂的做法），免得每个冷页签都拿同一枚死 cookie 再撞一次。
  用例见 [`packages/platform-core/platform_core/auth_module/tests/test_refresh_deleted_user.py`](packages/platform-core/platform_core/auth_module/tests/test_refresh_deleted_user.py)。

## [0.1.1] - 2026-11-04

### Security

- **续签身份一致性护栏**（`auth_module/views/auth_views.py`、`core/errors/codes.py` 新增 `-401007`）：
  续签端点是匿名的，"这次续签属于谁"过去完全由 cookie 里那枚 refresh token 决定，而请求头携带的
  access token（按设计就是过期的一枚）没人比对。两者属主不一致时，这次续签会把标签页的执行身份
  静默换成另一个人——界面仍显示原来的名字，数据却全按另一个人的可见范围出。现在不一致就拒发令牌、
  作废那枚旧 cookie 并告警：把一次静默换人变成一次看得见的重登。护栏只读载荷不验签，也不拿它授权
  或签发；任一侧解不出来时**跳过比对**而不是拒绝，避免把正常会话锁死。配套：前端续签请求带上当前
  access token 供比对。
- **refresh cookie 改会话级**（不写 `Max-Age`/`Expires`）：访问令牌只存 `sessionStorage`（每页签一份、
  重启即没），新标签页要靠这枚 cookie 静默续一次会话；写成 7 天持久会连带把"重启浏览器必须重新登录"
  这条既有语义静默废掉——两个要求只有"会话级 cookie + 每页签一份的 access token"能同时满足。
  `HttpOnly`/`SameSite=Strict`/`path` 全部保留，新增用例把这三项与"作废时 path 必须一致"一起钉住。

### Fixed

- **容器健康检查打在没有路由的根路径**：每 15s 只在访问日志里留一条 404。改打 `/api/auth/validate`
  （不带凭证回 401 即证明进程与认证链都活着），并删掉日志跳过名单里全仓不存在的 `/api/auth/health`
  幽灵路径；编排文件里同时记下"validate 刻意不进请求日志，要数它的到达量得看容器 TCP 计数"。
- **异常原文不再登上用户可见消息**（`rbac_module/services.py` 两处、`auth_module/services.py` 一处）：
  `except ... as e` 兜住的是任何东西（`KeyError` 的 repr、驱动连同一整段 SQL 抛出的串、内部 URL），
  拼进 `msg=` 就是把它上屏。统一改为原文进日志（`logger.exception` 带栈）+ 本模块自撰的可操作句。
  新增 `packages/platform-core/platform_core/core/tests/test_message_hygiene.py` 两臂：AST 结构守卫（**位置参数形态也算**，只查 `msg=`
  关键字会整类漏掉；`ValidationError` 豁免；豁免名单必须为空）+ 行为证明（真跑一次注销失败臂，断言标记
  没进 `message` 而进了日志——正是这条臂揪出了"该模块没有 logger"的新问题）。
- **Python2 风格 `except A, B:` 共 6 处**：`core/hashers.py`、`auth_module/services.py`、`core/management/commands/init_system.py`、`resource_module/views/dict_views.py`、`utils/cache_service.py`、`utils/mcp_client.py` 改为 `except (A, B):`，修复模块导入即 SyntaxError、模板后端无法启动的问题。
- **登录响应参数名**：`resp(..., message=)` 改为约定关键字 `msg=`。
- **文档与实现对齐**：AGENTS 补 `init_local_admin --username/--password` 参数、外部服务权限示例 `PD_` 改为族内前缀 `SM_`、澄清 `AC_000000` 只是权限表种子与前端通配码（后端接口侧仅 `is_superuser` 绕过）；settings 注释示例 `PRODUCT_MCP_URL` 更正为 `MCP_PRODUCT_URL`；demo 测试注释与 `permission_classes` 实际行为对齐。
- **刷新接口把设备记录更新到正确的令牌上**：`/api/auth/refresh` 是匿名视图，此前用 `request.user` 过滤 `Device`，恒定命中 0 行且静默无异常，`token_jti` 自首次登录后就停在旧值——登出与同设备重复登录注销拉黑的是早已作废的那一枚，真正在用的刷新令牌反而活着。改为从新令牌自带的 `user_id` 声明定位归属，命中 0 行时告警而非静默；顺带去掉对本进程刚签出的令牌再做 `verify=False` 解码（正常验签必然通过）。
- **代理客户端未知工具名前缀不再当作读**：两个前缀名单都没登记的工具名（如 `resolve_`/`approve_`/`merge_`）此前默认视为读、可重试，一次网络抖动会把同一笔写重放多遍。改为默认按写处理（单次尝试），确需重试的新读工具在服务条目显式声明 `read_tool_prefixes`。

## [0.1.0] - 2026-09-18

### Added

- **通用底座 `packages/platform-core/platform_core/core`**：统一响应信封 `resp()` 与 `Errcode`（值/中文标签/HTTP 状态三元组）、
  `BusinessException` + 全局异常处理器、`BaseViewMixin` / `AdminBaseViewMixin`、
  动作级权限 `ActionPermission` + `PermCode`、请求日志中间件、低迭代 PBKDF2 hasher、
  默认角色表与 `init_roles` / `init_permissions` / `init_role_permissions` / `init_route_menu` /
  `init_system` 管理命令。
- **认证域 `packages/platform-core/platform_core/auth_module`**：JWT 双 token（access 响应体 + refresh HttpOnly Cookie）、刷新即
  轮换并拉黑旧值、登出同时拉黑 refresh 与当前 access 的 JTI、只读校验端点
  `/api/auth/validate`（供外部服务转发校验，绝不签发/续签）、权限码下发 `/api/auth/codes`、
  设备指纹与两端分别限量（`Device` + `utils/get_device.py`）。
- **用户与权限域 `packages/platform-core/platform_core/user_module` / `packages/platform-core/platform_core/rbac_module`**：`UserInfo` / `Department` /
  `UserPreference`、建号信号自动挂 `UserInfo` 与默认档位角色；`Role` / `Permission` /
  `RolePermission` / `RolePermissionScope` / `UserRole` / `RouteMenu` 与按用户主键缓存的
  `RBACService`（信号在事务提交后失效）。
- **资源域 `packages/platform-core/platform_core/resource_module`**：按 URL 锁定类型的受限上传（扩展名白名单 + 角色门，
  `FILE_TYPES` 注册表）、`utils/file_service.py` 的临时目录/永久目录/预签名 URL/过期清理、
  `clean_temp_files` 命令、三级作用域数据字典 `DataDict`（`/api/resource/dict`）。
- **三级数据作用域通用件**：`utils/models.ScopedModel` + `utils/scoped_query.get_scoped_queryset`
  （平台 / 团队（部门树）/ 个人，读写共用同一归属口径，无身份 fail-closed 收敛）。
- **缓存与后台任务件**：`utils/cache_service.py`（SWR 读路径、三级失效、按数据账户定向失效、
  注册表 + beat 预热）、`packages/platform-core/platform_core/core/task_utils.py`（租约锁与续期、后台服务账号
  `platform-service`、预热视角用户、内部 token 签发）、`packages/platform-core/platform_core/core/tasks.py` 通用预热任务。
- **外部服务接入层（默认关闭）**：`settings.MCP_SERVICES` 空注册表 +
  `utils/mcp_client.py` 的 HTTP JSON-RPC proxy 客户端（读写分类重试、SSE/JSON 双解析、
  会话按 `URL + 身份` 隔离、`mcp_health()` 探活）、`init_mcp_permissions` 经
  `GET {url}/permissions` 发现权限码并按码结构自动分级。
- **示例业务域 `apps/demo_module`**：商品 CRUD 全链接线（`module_code=20`，
  权限码 `AC_2020xx` / `AC_2021xx`，菜单 `/demo/product`）、`init_demo_data` 幂等播种中文演示
  数据、Celery 心跳任务、`tests/test_product.py` 正向链路与权限闭环样板。
- **可选依赖与可选服务分层**：LDAP 降为 `uv sync --extra ldap` 可选增强（`settings.LDAP_ENABLED`
  由"依赖已装 + 配了 `Base.AUTH_LDAP_SERVER_URI`"共同决定）；未配 `REDIS_URL` 时回落
  locmem 缓存 + DB 会话；未配 `Storage` 段时使用本地存储；开发库默认 SQLite，
  `DB_ENGINE=postgres` 切换。
- **迁移文件随仓库发布**：各 app 的 `0001_initial` 入库，clone 后 `migrate` / `test` 直接可用。
- **部署栈**：`docker/compose.yml`（PostgreSQL + Redis + MinIO）+ `compose.dev.yml` +
  `compose.app.yml`（web / Celery worker / beat / 前端）、`docker/ctl.ps1`、
  `Dockerfile`（uv 装依赖、可选 LDAP extra、密钥文件不入镜像）、
  `scripts/deploy/{entrypoint.sh,deploy.sh}`（等库 → 迁移 → 初始化 → gunicorn，
  worker/beat 以 `INIT_SKIP=1` 跳过初始化）、`scripts/dev.ps1` 与 `dev-stop.ps1`。
- **文档集**：`README.md`、`AGENTS.md`、`docs/INDEX.md`、`docs/LOCAL_DEPLOYMENT.md`、
  `docs/SERVER_DEPLOYMENT.md`、`.env.example`、`config/.config.example.json5`。

### Changed

- **剥离业务**：原项目的全部业务 app（领域模型、视图、序列化器、导入导出与采集类管理命令）
  整体移除，只保留通用底座与一个示例域；`config/urls.py` 的 include 列表随之收敛为
  auth / user / resource / rbac / demo。
- **命名中性化**：发行包名 `service-backend`、API 标题 `Service Backend API`、
  缓存与会话前缀 `service_admin`、Celery 应用名 `service_admin`、默认库名
  `dev_service_admin` / `service_admin`、compose 项目名 `service-platform`、
  日志名 `service.request` / `service.audit`、权限前缀 `AC_`；示例外部服务前缀用 `PD_`。
- **配置文件从"必填"改为"每段可选"**：`Permission` / `Device` 由代码提供默认值再被
  `.config.json5` 覆盖，`Base` / `AD` / `Storage` 缺段即对应能力不启用，
  `SpecialUser` 缺省为空名单；`CONFIG_JSON5_PATH` 可指向别处的配置文件。
- **LDAP 从硬依赖改为可选增强**：`AUTHENTICATION_BACKENDS` 在未启用 LDAP 时只含
  `ModelBackend`，`init_system` 与登录链路在无 LDAP、无网络的环境下可完整跑通；
  LDAP 域账号的角色对齐（按 `is_superuser`/`is_staff` 收敛层级档、本地账户跳过）保留在可选后端内。
- **外部服务注册表清空**：模板不再预置任何服务地址、权限前缀与权限码种子；接入方式改为
  `MCP_SERVICES` / `MCP_<NAME>_URL` / `MCP_<NAME>_PREFIX` 环境变量注入，未登记时
  `init_system` 的对应步骤整体跳过。
- **示例域替代真实业务成为"照抄对象"**：新增模块的推荐路径改文档化为
  复制 `apps/demo_module` → 换模型与视图 → 跑 `init_permissions` / `init_route_menu`。
- **文档与示例配置与代码口径对齐**：`.config.example.json5` 逐段标注"可选"、按实际读取键补齐
  说明（`Storage` 段以注释形式给出，避免被复制出去后留下空段误启用凭据为空的 S3 后端），
  移除代码从未读取的占位项；`README.md` 的环境变量表按 `os.environ` 实读清单重写
  （包括"环境变量不会被自动加载，需 `uv run --env-file` 或部署侧 env 注入"这一事实）。

[unreleased]: https://github.com/RamidLab/admin-platform-backend/compare/v0.3.1...HEAD
[0.3.1]: https://github.com/RamidLab/admin-platform-backend/compare/v0.3.0...v0.3.1
[0.3.0]: https://github.com/RamidLab/admin-platform-backend/compare/v0.2.1...v0.3.0
[0.2.1]: https://github.com/RamidLab/admin-platform-backend/compare/v0.2.0...v0.2.1
[0.2.0]: https://github.com/RamidLab/admin-platform-backend/compare/v0.1.2...v0.2.0
[0.1.2]: https://github.com/RamidLab/admin-platform-backend/compare/v0.1.1...v0.1.2
[0.1.1]: https://github.com/RamidLab/admin-platform-backend/compare/v0.1.0...v0.1.1
[0.1.0]: https://github.com/RamidLab/admin-platform-backend/releases/tag/v0.1.0
