import os

# noinspection PyUnresolvedReferences
from .base import *

DEBUG = True

ALLOWED_HOSTS = ["127.0.0.1", "localhost"]

# 允许所有来源（开发环境使用，生产环境需指定域名）
CORS_ALLOW_ALL_ORIGINS = True

# Database
# https://docs.djangoproject.com/en/6.0/ref/settings/#databases
# 开发库可切换：DB_ENGINE=sqlite（默认，零外部服务即可启动）/ postgres
# postgres 分支的值沿用原开发库配置，均可用环境变量覆盖
_db_engine = os.environ.get("DB_ENGINE", "sqlite").lower()
if _db_engine == "postgres":
    DATABASES = {
        "default": {
            "ENGINE": "django.db.backends.postgresql_psycopg2",
            "NAME": os.environ.get("DB_NAME", "dev_service_admin"),
            "USER": os.environ.get("DB_USER", "postgres"),
            "PASSWORD": os.environ.get("DB_PASSWORD", "postgres"),
            "HOST": os.environ.get("DB_HOST", "127.0.0.1"),
            "PORT": os.environ.get("DB_PORT", "5432"),
        }
    }

    # 并发测试隔离：可用 DJANGO_TEST_DB_NAME 指定独立测试库名，
    # 避免多会话共用同一个 test_dev_service_admin 互相撞库（SQLite 走内存库，不需要）
    _test_db_name = os.environ.get("DJANGO_TEST_DB_NAME")
    if _test_db_name:
        DATABASES["default"]["TEST"] = {"NAME": _test_db_name}  # type: ignore[assignment]
else:
    DATABASES = {
        "default": {
            "ENGINE": "django.db.backends.sqlite3",
            "NAME": BASE_DIR / "db.sqlite3",
        }
    }

# 开发环境关闭 AD 写联动：配置文件里的 ADManager 段即使打开，本地也不往真实目录写
# （admp.enabled() 随即为 False，所有调用方按"未启用"静默降级）
ADMANAGER_PLUS: dict = {}

# 媒体文件保存路径
MEDIA_URL = ""  # 云存储链接
MEDIA_ROOT = os.path.join(
    BASE_DIR, "packages", "platform-core", "platform_core", "user_module", "media"
)  # 文件系统上的实际路径

# ===== 日志管理 =====
# LDAP 是可选增强：未安装 extra 或未配 Base 段时 base 不注册该 logger。
# 这里只调级别（handler 由 base.LOGGING 提供），避免重复输出与被 dictConfig 覆盖。
if LDAP_ENABLED:
    LOGGING["loggers"]["django_auth_ldap"]["level"] = "DEBUG"
