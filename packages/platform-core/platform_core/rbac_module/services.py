__all__ = ["RBACService"]

import logging

from django.core.cache import caches
from django.db.models import Prefetch, Q

from platform_core.core.errors.codes import Errcode
from platform_core.core.errors.exceptions import BusinessException
from platform_core.rbac_module.models import (
    DataScopeChoices,
    Role,
    RolePermission,
    RolePermissionScope,
    ScopeTypeChoices,
    UserRole,
)

logger = logging.getLogger(__name__)

# 权限缓存走 Django cache API（别名 user_permissions）：Redis 与 locmem 兜底后端通用，
# 不经 django_redis.get_redis_connection——后者对非 redis 后端直接抛 NotImplementedError。
PERMS_CACHE_ALIAS = "user_permissions"
PERMS_CACHE_TTL = 3600


def _perms_cache_key(user_id: int, tenant_id: int = 0) -> str:
    return f"user:perms:{tenant_id}:{user_id}"


class RBACService:
    """RBAC 权限服务：查询、缓存、失效。

    权限获取链路：缓存（别名 user_permissions）-> DB（含角色继承）-> 回写缓存。
    角色权限变更时通过信号自动失效缓存。
    """

    @staticmethod
    def _fetch_permissions_from_db(user_id: int, tenant_id: int = 0) -> dict:
        """从数据库加载用户权限（含角色继承）。

        1. 查用户直接角色（仅 is_active=True）。
        2. 递归收集父角色 ID。
        3. 加载 RolePermission，按优先级合并 data_scope。

        Args:
            user_id: 用户 ID。

        Returns:
            {permission_code: {data_scope, custom: [...]}}
        """
        try:
            role_qs = UserRole.objects.filter(
                user_info__user_id=user_id,
                role__is_active=True,
            )
            if int(tenant_id) == 0:
                role_qs = role_qs.filter(Q(tenant_id=0) | Q(tenant__isnull=True))
            else:
                role_qs = role_qs.filter(tenant_id=int(tenant_id))
            direct_roles = role_qs.values_list("role_id", flat=True)
            all_role_ids = set(direct_roles)

            queue = list(direct_roles)
            while queue:
                rid = queue.pop()
                parents = Role.objects.filter(id=rid, is_active=True).values_list(
                    "parents__id", flat=True
                )
                for pid in parents:
                    if pid and pid not in all_role_ids:
                        all_role_ids.add(pid)
                        queue.append(pid)

            rp_qs = (
                RolePermission.objects.filter(role_id__in=all_role_ids, permission__is_active=True)
                .prefetch_related(
                    Prefetch("scope_entries", queryset=RolePermissionScope.objects.all())
                )
                .select_related("permission")
            )

            priority = {"ALL": 5, "DEPT_TREE": 4, "DEPT": 3, "OWN": 2, "CUSTOM": 1}
            perms = {}
            for rp in rp_qs:
                code = rp.permission.code
                scope_name = DataScopeChoices(rp.data_scope).name
                custom: list = []
                entry = {"data_scope": scope_name, "custom": custom}
                # 细粒度明细对每一档都生效（与基础档位取并集），不再只认 CUSTOM
                for s in getattr(rp, "scope_entries").all():
                    type_name = ScopeTypeChoices(s.scope_type).name
                    for scope_id in s.scope_ids:
                        custom.append({"type": type_name, "id": scope_id})
                if code in perms:
                    if priority[scope_name] >= priority[perms[code]["data_scope"]]:
                        perms[code] = entry
                else:
                    perms[code] = entry

            return perms
        except Exception as e:
            # 原文只进日志：BusinessException 的 message 会被全局处理器直接放上屏
            logger.exception("获取用户 %s 权限时发生数据库错误: %s", user_id, str(e))
            raise BusinessException(Errcode.FAIL, "获取用户权限失败，请稍后重试或联系管理员") from e

    @staticmethod
    def _get_permissions_from_cache(user_id: int, tenant_id: int = 0) -> dict:
        """读取用户权限缓存。

        Args:
            user_id: 用户 ID。

        Returns:
            权限字典，未命中或后端异常返回空 dict（由调用方回源数据库）。
        """
        try:
            perms = caches[PERMS_CACHE_ALIAS].get(_perms_cache_key(user_id, tenant_id))
        except Exception as e:
            logger.error("读取用户 %s 权限缓存时发生错误: %s", user_id, str(e))
            return {}
        return perms if isinstance(perms, dict) else {}

    @staticmethod
    def _set_permissions_to_cache(
        user_id: int, perms: dict, expire_time: int = PERMS_CACHE_TTL, tenant_id: int = 0
    ) -> bool:
        """写入用户权限缓存。

        Args:
            user_id: 用户 ID。
            perms: 权限字典。
            expire_time: 过期时间（秒），默认 3600。

        Returns:
            写入成功返回 True。
        """
        try:
            caches[PERMS_CACHE_ALIAS].set(
                _perms_cache_key(user_id, tenant_id), perms, timeout=expire_time
            )
            return True
        except Exception as e:
            logger.error("缓存用户 %s 权限时发生错误: %s", user_id, str(e))
            return False

    @staticmethod
    def get_user_permissions(user, tenant_id: int | None = None) -> dict:
        """获取用户完整权限。

        优先从缓存获取，未命中则查数据库并回写缓存。

        Args:
            user: Django User 对象。

        Returns:
            {permission_code: {data_scope, custom: [...]}}

        Raises:
            BusinessException: 用户对象无效时。
        """
        if not user or not hasattr(user, "id"):
            logger.error("无效的用户对象")
            raise BusinessException(Errcode.CLIENT_INVALID_PARAMS, "无效的用户对象")

        if tenant_id is None:
            from platform_core.core.tenant_context import current_tenant

            tenant_id = current_tenant()
        tenant_id = int(tenant_id or 0)
        user_id = user.id
        perms = RBACService._get_permissions_from_cache(user_id, tenant_id)
        if not perms:
            perms = RBACService._fetch_permissions_from_db(user_id, tenant_id)
            RBACService._set_permissions_to_cache(user_id, perms, tenant_id=tenant_id)
        return perms

    @staticmethod
    def clear_user_permissions_cache(user_id: int, tenant_id: int | None = None) -> bool:
        """清除用户的权限缓存（尽力而为）。

        缓存失效只是副作用：后端不可用时返回 False 并告警，不得让登录/登出/改权限
        这条链路因为缓存层而整体失败（下一次读会自然回源数据库）。

        Args:
            user_id: 用户 ID。

        Returns:
            删除动作完成返回 True，否则 False。
        """
        try:
            from platform_core.core.tenant_context import current_tenant
            from platform_core.rbac_module.models import UserRole
            from platform_core.user_module.models import UserInfo

            tenant_ids = {int(current_tenant() or 0), 0}
            if tenant_id is not None:
                tenant_ids.add(int(tenant_id))
            user_tenant = (
                UserInfo.objects.filter(user_id=user_id).values_list("tenant_id", flat=True).first()
            )
            tenant_ids.add(int(user_tenant or 0))
            # 用户可能在多个租户有角色绑定：按绑定表把全部租户键都清掉
            bound = UserRole.objects.filter(user_info__user_id=user_id).values_list(
                "tenant_id", flat=True
            )
            tenant_ids.update(int(tid or 0) for tid in bound)
            for tid in tenant_ids:
                caches[PERMS_CACHE_ALIAS].delete(_perms_cache_key(user_id, tid))
            logger.info("已清除用户 %s 的权限缓存", user_id)
            return True
        except Exception as e:
            logger.warning("清除用户 %s 权限缓存时发生错误: %s", user_id, str(e))
            return False

    @staticmethod
    def get_permission_data_scope(user, permission_code: str) -> str:
        """查询用户对指定权限码的数据范围。

        Args:
            user: Django User 对象。
            permission_code: 权限码（如 AC_101001）。

        Returns:
            ALL / OWN / DEPT / CUSTOM，无权限时返回空字符串。
        """
        try:
            perms = RBACService.get_user_permissions(user)
            if permission_code in perms:
                return perms[permission_code]["data_scope"]
            return ""
        except Exception as e:
            # 原文进日志：这条 message 会直接上屏
            logger.exception("获取用户权限数据范围失败 code=%s", permission_code)
            raise BusinessException(
                Errcode.RBAC_POLICY_LOAD_FAILED,
                "获取用户权限数据范围时发生错误，请重试或联系管理员",
            ) from e
