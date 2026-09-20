"""缓存后端可用性测试：三个 cache 别名读写均可用。

Redis 是可选配置（未配 REDIS_URL 时 base.py 回落到 locmem + DB 会话），所以这里走
Django cache API 而不是 django_redis 的原生连接——两种后端下都应当通过。
"""

from django.core.cache import caches
from django.test import SimpleTestCase


class CacheAliasRoundTripTest(SimpleTestCase):
    def test_each_alias_round_trips(self):
        for alias in ("default", "session", "user_permissions"):
            client = caches[alias]
            key = f"__probe__:{alias}"
            client.delete(key)
            assert client.add(key, {"ok": True}, timeout=10) is True, alias
            assert client.get(key) == {"ok": True}, alias
            client.delete(key)
            assert client.get(key) is None, alias
