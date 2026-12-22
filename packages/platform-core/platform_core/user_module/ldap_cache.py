"""django-auth-ldap 的 DN 缓存失效。

上游把「用户名 → DN」缓存在 Django cache 里（`AUTH_LDAP_CACHE_TIMEOUT`，默认 1 小时），
键是 `django_auth_ldap.user_dn.<用户名>`。改了 AD 里的 `name`（CN）会连带改 DN，
但这份缓存不会自己失效——于是下一次登录仍拿旧 DN 去 bind，AD 回「DN/password rejected」，
表现出来就是"刚改完名字，人登不进来了"。

改完名主动删这一枚键：下次登录重新搜索，拿到新 DN。只删自己这一条，不整片 flush。
"""

from __future__ import annotations

import logging
import re

from django.core.cache import cache

logger = logging.getLogger(__name__)

_USER_DN_KEY = "django_auth_ldap.user_dn.{}"


def _valid_cache_key(key: str) -> str:
    """与 django-auth-ldap 的 `valid_cache_key` 同一套规则（空白换 +、截 250）。"""
    return re.sub(r"\s+", "+", key)[:250]


def invalidate_user_dn_cache(username: str) -> None:
    """清掉某用户被缓存的 DN。上游没配缓存（TIMEOUT<=0）时这一步是空操作。"""
    if not username:
        return
    key = _valid_cache_key(_USER_DN_KEY.format(username))
    try:
        cache.delete(key)
    except Exception:  # noqa: BLE001 —— 缓存后端异常不能拦住改名本身
        logger.warning("[ldap] 清除 DN 缓存失败 user=%s", username)
        return
    logger.info("[ldap] 已清除 DN 缓存 user=%s", username)
