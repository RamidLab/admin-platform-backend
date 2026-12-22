import os

# 测试不依赖 Redis：先摘掉 REDIS_URL，让 base 走「内存缓存 + DB 会话」分支
# （CI/本地无 Redis 也能跑），避免在此重复声明一套 CACHES。
os.environ.pop("REDIS_URL", None)

# noinspection PyUnresolvedReferences
from .base import *

DEBUG = True

# 测试默认不启用 AD 写联动（需要验证联动行为的用例自行 override_settings）
ADMANAGER_PLUS: dict = {}

ALLOWED_HOSTS = []

DATABASES = {
    "default": {
        "ENGINE": "django.db.backends.sqlite3",
        "NAME": BASE_DIR / "db.sqlite3",
    }
}

# 媒体文件保存路径
MEDIA_URL = ""  # 云存储链接
MEDIA_ROOT = os.path.join(
    BASE_DIR, "packages", "platform-core", "platform_core", "user_module", "media"
)  # 文件系统上的实际路径
