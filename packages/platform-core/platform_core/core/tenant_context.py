"""租户上下文与租户内角色查询。

当前租户由请求认证后的 JWT `tenant_id` claim 注入 ContextVar；任务与管理命令
默认归属租户 0（平台方）。所有按租户隔离的查询从 `current_tenant()` 取边界，
不能信任请求体里传来的租户参数。
"""

from __future__ import annotations

import time
from contextvars import ContextVar
from datetime import datetime

from django.core.cache import cache
from django.utils import timezone

from platform_core.tenant_module.models import PLATFORM_TENANT_ID

_TENANT_EPOCH_KEY = "tenant:epoch:{}"

_current_tenant: ContextVar[int] = ContextVar("current_tenant", default=PLATFORM_TENANT_ID)


def current_tenant() -> int:
    """当前请求的租户 id；未设置时为平台方 0。"""
    return _current_tenant.get()


def set_current_tenant(tenant_id: int | None) -> object:
    """设置当前租户，返回可传给 reset_current_tenant 的 token。"""
    try:
        value = int(tenant_id) if tenant_id is not None else PLATFORM_TENANT_ID
    except TypeError, ValueError:
        value = PLATFORM_TENANT_ID
    return _current_tenant.set(value)


def reset_current_tenant(token: object) -> None:
    _current_tenant.reset(token)


def mark_tenant_change(user_id: int) -> None:
    """记录用户归属变更时刻，用于拦截带着旧 tenant_id claim 的 access token。"""
    try:
        cache.set(_TENANT_EPOCH_KEY.format(user_id), int(time.time()), timeout=7 * 24 * 3600)
    except Exception:  # noqa: BLE001 - 缓存故障不阻断归属调整
        pass


def token_predates_tenant_change(user_id: int, iat) -> bool:
    """令牌签发时间早于最近一次归属变更时返回 True；异常按 False 处理。"""
    if not isinstance(iat, (int, float)):
        return False
    try:
        raw = cache.get(_TENANT_EPOCH_KEY.format(user_id))
        return raw is not None and int(iat) < int(raw)
    except Exception:  # noqa: BLE001
        return False


def tenant_for_user(user) -> int:
    """用户所属租户；历史数据没绑定时按平台方 0 处理。"""
    info = getattr(user, "info", None)
    tenant_id = getattr(info, "tenant_id", None)
    return int(tenant_id) if tenant_id is not None else PLATFORM_TENANT_ID


def scoped_role_codes(user, tenant_id: int | None = None) -> list[str]:
    """当前租户下有效的角色码列表（租户 0 同时兼容 tenant 为 NULL 的存量绑定）。"""
    from django.db.models import Q

    from platform_core.rbac_module.models import UserRole

    info = getattr(user, "info", None)
    if info is None:
        return []
    tid = current_tenant() if tenant_id is None else int(tenant_id)
    qs = UserRole.objects.filter(user_info=info)
    if tid == PLATFORM_TENANT_ID:
        qs = qs.filter(Q(tenant_id=PLATFORM_TENANT_ID) | Q(tenant__isnull=True))
    else:
        qs = qs.filter(tenant_id=tid)
    now: datetime = timezone.now()
    qs = qs.filter(valid_from__lte=now).filter(Q(valid_to__isnull=True) | Q(valid_to__gt=now))
    return list(qs.values_list("role__code", flat=True))
