import os

# noinspection PyUnresolvedReferences
from .base import *

DEBUG = False

# refresh token cookie 强制 Secure（生产仅 HTTPS）
REFRESH_COOKIE_SECURE = True

# 逗号分隔的主机列表，如 api.example.com,www.example.com（生产必填；缺失拒绝启动，禁止 '*'）
_allowed_hosts_raw = os.environ.get("DJANGO_ALLOWED_HOSTS")
if not _allowed_hosts_raw:
    from django.core.exceptions import ImproperlyConfigured

    raise ImproperlyConfigured(
        "DJANGO_ALLOWED_HOSTS 缺失：生产必须显式配置主机列表（禁止使用 '*'）"
    )
ALLOWED_HOSTS = [h.strip() for h in _allowed_hosts_raw.split(",") if h.strip()]

# 逗号分隔的前端来源，如 https://admin.example.com
CORS_ALLOWED_ORIGINS = [
    o.strip() for o in os.environ.get("CORS_ALLOWED_ORIGINS", "").split(",") if o.strip()
]

# 生产数据库（环境变量注入，见 .env.production）
DATABASES = {
    "default": {
        "ENGINE": "django.db.backends.postgresql_psycopg2",
        "NAME": os.environ.get("DB_NAME", "service_admin"),
        "USER": os.environ.get("DB_USER", ""),
        "PASSWORD": os.environ.get("DB_PASSWORD", ""),
        "HOST": os.environ.get("DB_HOST", ""),
        "PORT": os.environ.get("DB_PORT", "5432"),
    }
}

# 媒体文件保存路径（云存储链接或本地卷挂载）
MEDIA_URL = os.environ.get("MEDIA_URL", "")
MEDIA_ROOT = os.environ.get("MEDIA_ROOT", "")
