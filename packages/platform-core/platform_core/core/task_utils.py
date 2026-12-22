"""Celery 任务共享工具 — 原子租约锁、后台执行身份、内部 JWT。

后台任务的身份分两类，彼此解耦：

- `get_system_user()`：任务**执行身份** = 专用服务账号（非超管、非 staff、
  无可用密码，不能交互登录）。账号与配套角色由本模块幂等创建，不设专门的初始化命令；
  唯一前提是基础角色表已由 `init_system` 建好。
- `get_cache_surrogate_user()`：**预热缓存视角**用户 = 本地创世 superuser / 创始管理员。
  按查看者隔离的缓存 key 绑定用户 pk，预热必须以「这个 key 的主人」为口径，
  不能用服务账号（它的可见范围不是任何真实用户的范围）。
"""

import logging
import time
from contextlib import contextmanager

from django.conf import settings
from django.contrib.auth import get_user_model
from django.core.cache import cache

from platform_core.auth_module.tokens import AccessTokenWithRoles

logger = logging.getLogger(__name__)

User = get_user_model()

# 后台任务服务账号：用户名 + 角色码（本模块幂等创建，见 ensure_service_account）
PLATFORM_SERVICE_USERNAME = "platform-service"
PLATFORM_SERVICE_ROLE_CODE = "PLATFORM_SERVICE"
PLATFORM_SERVICE_ROLE_NAME = "平台服务账号"


@contextmanager
def task_lock(lock_id: str, lock_expire: int, value: str = "1"):
    """基于 cache.add 的分布式原子锁。

    cache.add 是原子操作：key 不存在则创建并返回 True，已存在则返回 False。
    只在未超时时释放锁，避免释放他人持有的锁。
    value: 锁值（持有者标识，如 celery task_id），供撞锁方读回判断持有者。
    """
    timeout_at = time.monotonic() + lock_expire - 3
    status = cache.add(lock_id, value, lock_expire)
    try:
        yield status
    finally:
        if time.monotonic() < timeout_at and status:
            cache.delete(lock_id)


def renew_lock(lock_id: str, ttl: int, expected_value: str) -> bool:
    """续期租约锁：仅当锁仍由自己持有（值匹配）时重置 TTL。

    用于长任务心跳：任务存活期间周期性续期（短 TTL），任务被强杀后锁
    会在 ttl 秒内自动过期，避免静态长 TTL 锁残留（中断的任务留下无人释放的锁，
    重试一直报"已在执行中"）。值不匹配（锁已被他人接管/删除）则不续期，返回 False。
    """
    try:
        if cache.get(lock_id) != expected_value:
            return False
        return cache.touch(lock_id, ttl)  # type: ignore[attr-defined]
    except Exception as e:
        logger.warning("续期锁失败 lock=%s: %s", lock_id, e)
        return False


def ensure_service_account():
    """幂等创建/补齐后台任务服务账号，返回该 User。

    形态：本地来源、活跃、非 staff、非超管、无可用密码（不可交互登录）。
    角色只保留 PLATFORM_SERVICE（创建时信号自动分配的默认 USER 角色会被替换）。
    数据范围：按 `settings.MCP_SERVICES` 注册表逐个服务的权限码前缀，把外部服务的
    全部权限码授给该角色（data_scope=ALL）——后台任务跨用户取数，不受个人范围限制；
    注册表为空时不产生任何授权。
    """
    from platform_core.rbac_module.models import (
        DataScopeChoices,
        Permission,
        Role,
        RolePermission,
        RoleTypeChoices,
    )
    from platform_core.user_module.models import AuthSourceChoices

    role, _ = Role.objects.get_or_create(
        code=PLATFORM_SERVICE_ROLE_CODE,
        defaults={
            "name": PLATFORM_SERVICE_ROLE_NAME,
            "role_type": RoleTypeChoices.SYSTEM.value,
            "description": "后台任务执行身份：不用于前端登录，不可交互",
        },
    )

    user = User.objects.filter(username=PLATFORM_SERVICE_USERNAME).first()
    if user is None:
        # 不传密码 → 无可用密码，天生不可交互登录
        user = User.objects.create_user(username=PLATFORM_SERVICE_USERNAME)
    # 形态收口（幂等）：活跃、非 staff、非超管、无可用密码
    user.is_active = True
    user.is_staff = False
    user.is_superuser = False
    user.set_unusable_password()
    user.save(update_fields=["is_active", "is_staff", "is_superuser", "password"])

    info = user.info
    if info.auth_source != AuthSourceChoices.LOCAL.value:
        info.auth_source = AuthSourceChoices.LOCAL.value
        info.save(update_fields=["auth_source"])
    # 只挂服务账号角色：信号默认分配的 USER 角色对后台身份无意义
    info.roles.set([role])

    for svc in getattr(settings, "MCP_SERVICES", {}).values():
        prefix = svc.get("prefix")
        if not prefix:
            continue
        for perm in Permission.objects.filter(code__startswith=prefix):
            RolePermission.objects.get_or_create(
                role=role,
                permission=perm,
                defaults={"data_scope": DataScopeChoices.ALL.value},
            )

    logger.info("服务账号就绪: %s（角色 %s）", PLATFORM_SERVICE_USERNAME, role.code)
    return user


def get_system_user():
    """获取后台任务执行使用的服务账号（缺失时按需创建）。"""
    user = (
        User.objects.filter(username=PLATFORM_SERVICE_USERNAME, is_active=True)
        .order_by("id")
        .first()
    )
    return user if user is not None else ensure_service_account()


def get_cache_surrogate_user():
    """获取"预热缓存视角用户"（本地创世 superuser / 创始管理员）。

    个人范围（scope=personal）的缓存 key 绑定用户 pk：预热目标必须是真实查看者，
    优先本地创世管理员（auth_source=LOCAL），缺失时回退任一 active superuser；
    库里还没有任何超管时返回 None（调用方跳过预热，不写空缓存）。
    """
    from platform_core.user_module.models import AuthSourceChoices

    local = (
        User.objects.filter(
            is_superuser=True,
            is_active=True,
            info__auth_source=AuthSourceChoices.LOCAL.value,
        )
        .order_by("id")
        .first()
    )
    if local:
        return local
    return User.objects.filter(is_superuser=True, is_active=True).first()


def get_system_token(user) -> str:
    """为指定用户内部签发短效 access token（proxy 调用外部服务时需要）。"""
    return str(AccessTokenWithRoles.for_user(user))
