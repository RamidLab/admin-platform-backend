import importlib.metadata
import os
from datetime import timedelta
from pathlib import Path

import json5

# LDAP / AD 是可选增强：未安装 django-auth-ldap（或未配置 Base 段）时，
# 系统以本地账号 + ModelBackend 运行，模板开箱即可启动。
try:
    # noinspection PyPackageRequirements
    import ldap  # noqa: I001  # 由 optional extra `ldap` 提供
    from django_auth_ldap.config import LDAPSearch, NestedActiveDirectoryGroupType

    _LDAP_INSTALLED = True
except ImportError:  # pragma: no cover - 取决于安装方式
    _LDAP_INSTALLED = False

# Build paths inside the project like this: BASE_DIR / 'subdir'.
BASE_DIR = Path(__file__).resolve().parent.parent.parent

# ══════════════════════════════════════════════════════════════════
# 密钥
# ══════════════════════════════════════════════════════════════════
# 密钥策略：
#   1) 无明文兜底常量——生产缺失 JWT_SECRET_KEY 直接拒绝启动；非生产用内置 dev 密钥并告警；
#   2) SIMPLE_JWT 签名密钥与 Django SECRET_KEY 分离（独立 JWT_SIGNING_KEY），
#      生产必须显式配置（防"仓库常量泄漏即 JWT 全线失守"）。
_APP_ENV = os.environ.get("DJANGO_ENV", "development")
_SECRET_KEY = os.environ.get("JWT_SECRET_KEY")
if not _SECRET_KEY:
    if _APP_ENV == "production":
        from django.core.exceptions import ImproperlyConfigured

        raise ImproperlyConfigured(
            "JWT_SECRET_KEY 缺失：生产环境必须显式设置密钥，禁止使用任何默认密钥"
        )
    _SECRET_KEY = (
        "dev-only-"
        + "kPRBgy9OEqMKd_uIsrUq2r54GzAXGV7BYEZ-d88y-XP9-JOzC306KClTAfbtyzuhjkksOhXkIPbRVL4j3i8bQA"
    )
    import warnings

    warnings.warn(
        "SECRET_KEY 使用内置开发密钥（仅限非生产；生产缺失将拒绝启动）。请配置 JWT_SECRET_KEY。",
        UserWarning,
        stacklevel=2,
    )
SECRET_KEY = _SECRET_KEY

# SIMPLE_JWT 独立签名密钥：生产必须单独配置 JWT_SIGNING_KEY（与 SECRET_KEY 分离）；
# 非生产未配置时沿用 SECRET_KEY（兼容本地/测试既有 token）。
JWT_SIGNING_KEY = os.environ.get("JWT_SIGNING_KEY")
if not JWT_SIGNING_KEY:
    if _APP_ENV == "production":
        from django.core.exceptions import ImproperlyConfigured

        raise ImproperlyConfigured(
            "JWT_SIGNING_KEY 缺失：生产必须为 JWT 设置独立签名密钥（与 SECRET_KEY 分离）。"
            "首次启用后存量 access/refresh token 将一次性失效（全员重登）。"
        )
    JWT_SIGNING_KEY = SECRET_KEY

# 组织单元（部门/团队）界面默认称谓：department=部门 / team=团队。
# 只影响界面显示文案（经 /api/config/public 下发给前端）；个人偏好（UserPreference
# `org_unit_term`）存在时优先于该默认值。可用同名环境变量覆盖。
ORG_UNIT_TERM = os.environ.get("ORG_UNIT_TERM", "department")

# 业务项目通过该模块（暴露 EXTRA_SPECS）向偏好注册表追加业务键；为空则只用 platform-core 内置通用键。
USER_PREFERENCE_EXTRA_MODULE = "config.preference_specs"

CORS_ALLOW_CREDENTIALS = True  # 允许携带 Cookie
CORS_EXPOSE_HEADERS = ["Authorization"]  # 前端可读取 Authorization 头

# refresh token cookie 的 Secure 标记（开发 http 默认 False；production 强制 True）
REFRESH_COOKIE_SECURE = os.environ.get("REFRESH_COOKIE_SECURE", "false").lower() in (
    "1",
    "true",
    "yes",
)

# ══════════════════════════════════════════════════════════════════
# 应用
# ══════════════════════════════════════════════════════════════════
# demo_module 是模板自带的示例域（商品 CRUD），演示"权限码 + 菜单 + CRUD + 导入"的
# 完整接线方式；做自己的业务时复制它、换掉模型与视图，并从 INSTALLED_APPS 移除。
INSTALLED_APPS = [
    "django.contrib.admin",
    "django.contrib.auth",
    "django.contrib.contenttypes",
    "django.contrib.sessions",
    "django.contrib.messages",
    "django.contrib.staticfiles",
    "corsheaders",
    "rest_framework_simplejwt",
    "rest_framework_simplejwt.token_blacklist",
    "platform_core.core.apps.CoreConfig",
    "platform_core.auth_module.apps.AuthConfig",
    "platform_core.user_module.apps.UserConfig",
    "platform_core.rbac_module.apps.RBACConfig",
    "platform_core.tenant_module.apps.TenantModuleConfig",
    "platform_core.resource_module.apps.ResourceConfig",
    "apps.demo_module.apps.DemoConfig",
    "django_celery_results",
    "drf_spectacular",
]

MIDDLEWARE = [
    "platform_core.core.middleware.RequestLogMiddleware",
    "corsheaders.middleware.CorsMiddleware",
    "django.middleware.security.SecurityMiddleware",
    "django.contrib.sessions.middleware.SessionMiddleware",
    "django.middleware.common.CommonMiddleware",
    "django.middleware.csrf.CsrfViewMiddleware",
    "django.contrib.auth.middleware.AuthenticationMiddleware",
    "django.contrib.messages.middleware.MessageMiddleware",
    "django.middleware.clickjacking.XFrameOptionsMiddleware",
]

ROOT_URLCONF = "config.urls"

TEMPLATES = [
    {
        "BACKEND": "django.template.backends.django.DjangoTemplates",
        "DIRS": [BASE_DIR / "templates"],
        "APP_DIRS": True,
        "OPTIONS": {
            "context_processors": [
                "django.template.context_processors.request",
                "django.contrib.auth.context_processors.auth",
                "django.contrib.messages.context_processors.messages",
            ],
        },
    },
]

WSGI_APPLICATION = "config.wsgi.application"

# 慢 CPU 环境：Django 6 默认 PBKDF2 1.2M 迭代在服务器上单次验证 16s+（登录超时），
# 用低迭代 hasher 降至 10 万次（约 1.3s），旧哈希验证通过后自动重哈希（must_update 机制）
PASSWORD_HASHERS = [
    "platform_core.core.hashers.FastPBKDF2PasswordHasher",
    "django.contrib.auth.hashers.PBKDF2PasswordHasher",
    "django.contrib.auth.hashers.PBKDF2SHA1PasswordHasher",
    "django.contrib.auth.hashers.Argon2PasswordHasher",
    "django.contrib.auth.hashers.BCryptSHA256PasswordHasher",
    "django.contrib.auth.hashers.ScryptPasswordHasher",
]

AUTH_PASSWORD_VALIDATORS = [
    {
        "NAME": "django.contrib.auth.password_validation.UserAttributeSimilarityValidator",
    },
    {
        "NAME": "django.contrib.auth.password_validation.MinimumLengthValidator",
    },
    {
        "NAME": "django.contrib.auth.password_validation.CommonPasswordValidator",
    },
    {
        "NAME": "django.contrib.auth.password_validation.NumericPasswordValidator",
    },
]

# 中文：`custom_exception_handler` 会把 DRF 的字段级原文**原样**放进信封给屏上念，
# 停在 en-us 时界面就会印 `This field is required.`。
# 已量过的连带面：simplejwt 的 zh 目录没收录 `Token is blacklisted`，
# 所以 `packages/platform-core/platform_core/auth_module/services.py` 里那句按英文原文比对仍然成立（全仓只有那一处）。
LANGUAGE_CODE = "zh-hans"

TIME_ZONE = "Asia/Shanghai"

USE_I18N = True

# 全项目一律使用 naive 本地时间（金融数据以交易日/自然日为主），不要引入 aware datetime
USE_TZ = False

STATIC_ROOT = BASE_DIR / "static"
STATIC_URL = "static/"

DEFAULT_AUTO_FIELD = "django.db.models.BigAutoField"

# 缓存/会话键前缀（多项目共用一套 Redis 时用于隔离；改名脚本会替换它）
KEY_PREFIX = "service_admin"

# ══════════════════════════════════════════════════════════════════
# DRF / JWT
# ══════════════════════════════════════════════════════════════════
REST_FRAMEWORK = {
    "DEFAULT_AUTHENTICATION_CLASSES": (
        "rest_framework_simplejwt.authentication.JWTAuthentication",  # JWT 令牌
    ),
    "DEFAULT_RENDERER_CLASSES": [
        "rest_framework.renderers.JSONRenderer",
    ],
    "EXCEPTION_HANDLER": "platform_core.core.errors.exception_handler.custom_exception_handler",
    "DEFAULT_SCHEMA_CLASS": "drf_spectacular.openapi.AutoSchema",
}

SIMPLE_JWT = {
    "ACCESS_TOKEN_LIFETIME": timedelta(minutes=15),
    "REFRESH_TOKEN_LIFETIME": timedelta(days=7),
    "ROTATE_REFRESH_TOKENS": True,  # 刷新时生成新 Refresh Token
    "BLACKLIST_AFTER_ROTATION": True,  # 旧 Token 加入黑名单
    "ALGORITHM": "HS256",
    "SIGNING_KEY": JWT_SIGNING_KEY,
    "AUTH_TOKEN_CLASSES": ("platform_core.auth_module.tokens.AccessTokenWithRoles",),
}

try:
    _version = importlib.metadata.version("service-backend")
except importlib.metadata.PackageNotFoundError:
    _version = "0.0.0-dev"

SPECTACULAR_SETTINGS = {
    "TITLE": "Service Backend API",
    "VERSION": _version,
    "SERVE_INCLUDE_SCHEMA": False,
    "SCHEMA_PATH_PREFIX": "/api/",
    "CAMELIZE_NAMES": True,
}

# ══════════════════════════════════════════════════════════════════
# 外部分层配置：config/.config.json5（gitignored，模板见 .config.example.json5）
# ══════════════════════════════════════════════════════════════════
# 缺失即视为"全部走默认值"，模板零配置可启动；LDAP 段存在且依赖已安装时才启用域账号。
CONFIG_JSON5_PATH = os.environ.get("CONFIG_JSON5_PATH", str(BASE_DIR / "config" / ".config.json5"))
if Path(CONFIG_JSON5_PATH).exists():
    config = json5.load(open(CONFIG_JSON5_PATH, encoding="utf-8"))
else:
    config = {}

_SPECIAL_USER = config.get("SpecialUser", {})
LDAP_FOUNDER_ADMIN_USERS = _SPECIAL_USER.get("LDAP_FOUNDER_ADMIN_USERS", [])
LDAP_SUPER_ADMIN_USERS = _SPECIAL_USER.get("LDAP_SUPER_ADMIN_USERS", [])
LDAP_ADMIN_USERS = _SPECIAL_USER.get("LDAP_ADMIN_USERS", [])
# 服务账户列表（不用于前端登录）
LDAP_SYSTEM_USERS = _SPECIAL_USER.get("LDAP_SYSTEM_USERS", ["service"])

# 本地创世管理员（不依赖 LDAP，用于首次登录与系统初始化；格式见 init_local_admin 命令）
# 支持单个对象 {"username": "...", "password": "..."} 或对象列表
LOCAL_FOUNDER_ADMIN = _SPECIAL_USER.get("LOCAL_FOUNDER_ADMIN", None)
_LOCAL_FOUNDER_ADMIN_USERS: list[str] = []
if isinstance(LOCAL_FOUNDER_ADMIN, dict) and LOCAL_FOUNDER_ADMIN.get("username"):
    _LOCAL_FOUNDER_ADMIN_USERS = [LOCAL_FOUNDER_ADMIN["username"]]
elif isinstance(LOCAL_FOUNDER_ADMIN, list):
    _LOCAL_FOUNDER_ADMIN_USERS = [
        u["username"] for u in LOCAL_FOUNDER_ADMIN if isinstance(u, dict) and u.get("username")
    ]
# 创始管理员全集（LDAP + 本地），用于创始管理员保护逻辑
ALL_FOUNDER_ADMIN_USERS = list(
    dict.fromkeys([*LDAP_FOUNDER_ADMIN_USERS, *_LOCAL_FOUNDER_ADMIN_USERS])
)

# ══════════════════════════════════════════════════════════════════
# AD 账号联动（ADManager Plus，可选写联动，默认关闭）
# ══════════════════════════════════════════════════════════════════
# 配置段 `ADManager` 缺失或 enabled 为假 ⇒ 联动层静默禁用：建号/改资料/启停/重置密码都只写
# 平台库、不联网；配置齐全并 enabled=true 时才通过 ADManager Plus REST API 写回 AD。
# 字段说明见 config/.config.example.json5；不依赖 django-auth-ldap 可选 extra。
ADMANAGER_PLUS = config.get("ADManager") or {}

# ===== 权限/设备配置（供 utils.get_perm_code、auth 服务读取） =====
PERMISSION_CONFIG = {
    "permission_prefix": "AC_",
    "actions": {
        "menu": "00",
        "list": "01",
        "retrieve": "02",
        "create": "03",
        "update": "04",
        "partial_update": "05",
        "destroy": "06",
    },
    **config.get("Permission", {}),
}
DEVICE_CONFIG = {"max_pc_device_limit": 5, "max_mobile_device_limit": 5, **config.get("Device", {})}

# ══════════════════════════════════════════════════════════════════
# LDAP / AD（可选）
# ══════════════════════════════════════════════════════════════════
# 映射 LDAP/AD 属性到 Django 用户模型。映射表始终定义（不依赖 LDAP 是否启用），
# 方便未启用域账号的环境也能做配置自检。
# **刻意不映射 `username`**：`AUTH_LDAP_ALWAYS_UPDATE_USER=True` 时 django_auth_ldap 会把
# 映射到的属性 `setattr` 到本地 user 对象并保存，映射 username 等于允许目录的
# `sAMAccountName` 就地改写本地账户主标识。登录查找由 `AUTH_LDAP_USER_SEARCH` 的过滤器
# `(sAMAccountName=%(user)s)` 负责，与本映射无关。
LDAP_USER_ATTR_MAP = {
    "first_name": "givenName",
    "last_name": "sn",
    "email": "mail",
}
# 管理员与普通用户共用同一份映射（backends 按账号类型切换时引用）
LDAP_ADMIN_ATTR_MAP = LDAP_USER_ATTR_MAP

LDAP_ENABLED = _LDAP_INSTALLED and bool(config.get("Base", {}).get("AUTH_LDAP_SERVER_URI"))

if LDAP_ENABLED:
    _base = config["Base"]
    _ad = config["AD"]

    AUTH_LDAP_SERVER_URI = _base["AUTH_LDAP_SERVER_URI"]  # LDAP 服务器地址
    AUTH_LDAP_BIND_DN = _base["AUTH_LDAP_BIND_DN"]  # 服务账户 DN
    AUTH_LDAP_BIND_PASSWORD = _base["AUTH_LDAP_BIND_PASSWORD"]  # 服务账户密码

    AUTH_LDAP_USER_ATTR_MAP = LDAP_USER_ATTR_MAP

    AUTH_LDAP_GROUP_SEARCH = LDAPSearch(
        _ad["GROUP_SEARCH_BASE"],
        ldap.SCOPE_SUBTREE,
        "(objectClass=group)",
    )
    AUTH_LDAP_GROUP_TYPE = NestedActiveDirectoryGroupType()
    # 将 AD 组同步到 Django 组
    AUTH_LDAP_MIRROR_GROUPS = True
    AUTH_LDAP_USER_FLAGS_BY_GROUP = {
        "is_superuser": _ad["SUPER_ADMIN_GROUP_DN"],
        "is_staff": _ad["STAFF_GROUP_DN"],
        "is_active": _ad["ACTIVE_USERS_GROUP_DN"],
    }
    # noinspection PyUnresolvedReferences
    AUTH_LDAP_USER_SEARCH = LDAPSearch(
        _ad["USER_SEARCH_BASE"],
        ldap.SCOPE_SUBTREE,
        "(sAMAccountName=%(user)s)",
    )
    # 将 LDAP 组权限映射到 Django 组权限
    AUTH_LDAP_FIND_GROUP_PERMS = True
    # ===== 连接优化 =====
    # noinspection PyUnresolvedReferences
    AUTH_LDAP_CONNECTION_OPTIONS = {
        ldap.OPT_REFERRALS: 0,
        ldap.OPT_TIMEOUT: 45,  # 整体操作超时
        ldap.OPT_PROTOCOL_VERSION: 3,  # LDAPv3
    }
    AUTH_LDAP_CONNECTION_POOLING = True
    AUTH_LDAP_CACHE_TIMEOUT = 3600  # 1 小时
    # 用户同步策略
    AUTH_LDAP_ALWAYS_UPDATE_USER = True

# ===== 认证后端 =====
# LDAP 启用时域账号优先、本地账号兜底；未启用时只走本地账号
_auth_backends: list[str] = ["django.contrib.auth.backends.ModelBackend"]
if LDAP_ENABLED:
    _auth_backends.insert(0, "platform_core.auth_module.backends.CustomLDAPBackend")
AUTHENTICATION_BACKENDS = tuple(_auth_backends)

# ══════════════════════════════════════════════════════════════════
# 外部 MCP 服务注册表（可选接入层）
# ══════════════════════════════════════════════════════════════════
# 每个外部 MCP 服务一个条目，统一走 proxy（HTTP JSON-RPC，服务独立部署、独立发版）：
# 权限种子（init_mcp_permissions）、客户端调用、auth validate 均按此注册表自动覆盖。
# 模板默认不登记任何服务——按需在 configs 里登记，例如：
#     MCP_SERVICES["product"] = {
#         "prefix": "SM_",                                     # 该服务的权限码前缀
#         "url": os.environ.get("MCP_PRODUCT_URL", "http://127.0.0.1:8001"),
#     }
MCP_SERVICES: dict[str, dict[str, str]] = {}
for _svc in [s.strip() for s in os.environ.get("MCP_SERVICES", "").split(",") if s.strip()]:
    _svc_conf = {"prefix": os.environ.get(f"MCP_{_svc.upper()}_PREFIX", "")}
    if _url := os.environ.get(f"MCP_{_svc.upper()}_URL"):
        _svc_conf["url"] = _url
        MCP_SERVICES[_svc] = _svc_conf

# ══════════════════════════════════════════════════════════════════
# 文件存储（MinIO / 任意 S3 兼容实现，可选）
# ══════════════════════════════════════════════════════════════════
# .config.json5 里给出 Storage 段即启用；否则回落到本地 FileSystemStorage。
storage_config = config.get("Storage", {})
if storage_config:
    STORAGES = {
        "default": {
            "BACKEND": "storages.backends.s3.S3Storage",
            "OPTIONS": {
                "endpoint_url": f"http{'s' if storage_config.get('SECURE') else ''}://{storage_config['ENDPOINT']}",
                "access_key": storage_config["ACCESS_KEY"],
                "secret_key": storage_config["SECRET_KEY"],
                "bucket_name": storage_config["BUCKET"],
                "default_acl": "private",
                "querystring_auth": True,
                "file_overwrite": False,
            },
        },
        "staticfiles": {
            "BACKEND": "django.contrib.staticfiles.storage.StaticFilesStorage",
        },
    }

# ══════════════════════════════════════════════════════════════════
# Redis 缓存 / 会话（可选：未配 REDIS_URL 时用内存缓存 + DB 会话）
# ══════════════════════════════════════════════════════════════════
# db 0/1/2 分别用于缓存/会话/权限，db 3 给 Celery broker
_REDIS_URL = os.environ.get("REDIS_URL")
if _REDIS_URL:
    CACHES = {
        "default": {
            "BACKEND": "django_redis.cache.RedisCache",
            "LOCATION": f"{_REDIS_URL}/0",
            "KEY_PREFIX": KEY_PREFIX,
        },
        "session": {
            "BACKEND": "django_redis.cache.RedisCache",
            "LOCATION": f"{_REDIS_URL}/1",
            "KEY_PREFIX": KEY_PREFIX,
        },
        "user_permissions": {
            "BACKEND": "django_redis.cache.RedisCache",
            "LOCATION": f"{_REDIS_URL}/2",
            "KEY_PREFIX": KEY_PREFIX,
        },
    }
    SESSION_ENGINE = "django.contrib.sessions.backends.cache"
    SESSION_CACHE_ALIAS = "session"
else:
    CACHES = {
        "default": {
            "BACKEND": "django.core.cache.backends.locmem.LocMemCache",
            "LOCATION": f"{KEY_PREFIX}-default",
        },
        "session": {
            "BACKEND": "django.core.cache.backends.locmem.LocMemCache",
            "LOCATION": f"{KEY_PREFIX}-session",
        },
        "user_permissions": {
            "BACKEND": "django.core.cache.backends.locmem.LocMemCache",
            "LOCATION": f"{KEY_PREFIX}-perms",
        },
    }
    SESSION_ENGINE = "django.contrib.sessions.backends.db"

# ══════════════════════════════════════════════════════════════════
# Celery（异步任务 + 定时调度，可选：不起 worker 时业务照常同步跑）
# ══════════════════════════════════════════════════════════════════
# 队列划分约定：长耗时 IO 任务走 collect，CPU 密集走 parse，其余 default；
# 只起一个 beat 实例。业务 app 的队列路由与周期任务在自己的模块里追加，
# 合并方式见文件末尾（CELERY_* 由 base 统一收口，便于覆盖）。
CELERY_BROKER_URL = os.environ.get(
    "CELERY_BROKER_URL", f"{_REDIS_URL or 'redis://127.0.0.1:6379'}/3"
)
CELERY_RESULT_BACKEND = "django-db"  # django-celery-results，结果存 Django ORM
CELERY_TASK_TRACK_STARTED = False  # 逐条 STARTED 记录对海量子任务是纯开销（进度走 update_state）
CELERY_TIMEZONE = "Asia/Shanghai"
CELERY_TASK_ACKS_LATE = True  # 任务完成后才确认，防止 worker 崩溃时丢失任务
CELERY_WORKER_PREFETCH_MULTIPLIER = 1  # 每个线程只预取 1 个任务，防止堆积
# Redis broker 的 ack 语义由 visibility_timeout 兜底：长任务在未确认期间可能被重投双跑，
# 给 6h 冗余（≥ 单任务软上限 + 锁时长）。
CELERY_BROKER_TRANSPORT_OPTIONS = {"visibility_timeout": 21600}
# naive 本地时间显式化：timezone=Asia/Shanghai + enable_utc=False → eta/countdown 按本地时间
# 解释，避免被当作 UTC 而潜伏 8h 偏差。
CELERY_ENABLE_UTC = False
# 长任务软上限 4h：到点抛 SoftTimeLimitExceeded（任务内捕获落状态）；不设 hard time_limit
# （避免写库中途被强杀）。优雅停机窗口给收尾。
CELERY_TASK_SOFT_TIME_LIMIT = 4 * 3600
CELERY_WORKER_SOFT_SHUTDOWN_TIMEOUT = 60
CELERY_WORKER_ENABLE_SOFT_SHUTDOWN_ON_IDLE = True
CELERY_TASK_DEFAULT_QUEUE = "default"

# 队列路由：默认全部走 default；业务 app 在此按任务名追加。
CELERY_TASK_ROUTES: dict = {
    "apps.demo_module.tasks.*": {"queue": "default"},
}

# Beat 周期任务表：示例只保留一条心跳任务，演示"到点自动跑 + 结果落 django_celery_results"。
CELERY_BEAT_SCHEDULE: dict = {
    "demo-heartbeat": {
        "task": "apps.demo_module.tasks.demo_heartbeat_task",
        "schedule": timedelta(minutes=30),
        "options": {"expires": 1500},
    },
}

# ══════════════════════════════════════════════════════════════════
# 日志
# ══════════════════════════════════════════════════════════════════
LOGGING = {
    "version": 1,
    "disable_existing_loggers": False,
    "formatters": {
        "simple": {
            "format": "[{levelname}] {asctime} {name}: {message}",
            "style": "{",
        },
    },
    "handlers": {
        "console": {
            "class": "logging.StreamHandler",
            "formatter": "simple",
        },
    },
    "loggers": {
        # 请求审计日志（platform_core.core.middleware.RequestLogMiddleware 写）
        "service.request": {
            "handlers": ["console"],
            "level": "INFO",
            "propagate": False,
        },
        # 业务审计日志（各 service 层写：谁在什么时候改了什么）
        "service.audit": {
            "handlers": ["console"],
            "level": "INFO",
            "propagate": False,
        },
        "django.server": {
            "handlers": ["console"],
            "level": "WARNING",
            "propagate": False,
        },
    },
}

if LDAP_ENABLED:
    LOGGING["loggers"]["django_auth_ldap"] = {
        "handlers": ["console"],
        "level": "INFO",
        "propagate": False,
    }

# 租户可授予的权限码白名单：为空/未设置时允许角色分配全部权限码；接入业务后可按需收窄
TENANT_GRANTABLE_PERMISSION_CODES: list[str] | None = None
