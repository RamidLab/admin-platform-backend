"""角色/管理层判定统一口径（平台级基建）。

角色码来自 init_roles：SUPER_ADMIN / ADMIN（平台管理员，LDAP is_staff 档）/
DEPT_MANAGER（部门经理）/ USER / GUEST / AUDITOR / EXTERNAL / DATA_REVIEWER（数据审核员）。
各模块共用本模块做身份判定，避免规则散落多处漂移；PLATFORM_SERVICE（后台任务
服务账号）不在 init_roles 的种子列表里，由 platform_core.core.task_utils 首次使用时幂等创建。
"""

from __future__ import annotations


def user_role_codes(user) -> list[str]:
    """当前租户下的有效角色码列表。"""
    from platform_core.core.tenant_context import scoped_role_codes

    return scoped_role_codes(user)


def user_dept_id(user) -> int | None:
    info = getattr(user, "info", None)
    return getattr(info, "department_id", None) if info else None


def user_team_ids(user) -> list[int]:
    """所属部门（含下级树）ID 列表；无部门返回空。"""
    if user is None:
        return []
    from platform_core.user_module.services import get_user_team_ids

    return get_user_team_ids(user)


def is_founding_admin(user) -> bool:
    """创始管理员（超管档）：is_superuser 或 SUPER_ADMIN。"""
    return bool(getattr(user, "is_superuser", False)) or "SUPER_ADMIN" in user_role_codes(user)


def is_data_reviewer(user) -> bool:
    """数据审核员档（含超管）——平台层数据审核人。"""
    return is_founding_admin(user) or "DATA_REVIEWER" in user_role_codes(user)


def is_platform_admin(user) -> bool:
    """普通（平台）管理员：ADMIN 角色（不含超管——免审判定单独走 founding）。"""
    return "ADMIN" in user_role_codes(user)


def is_dept_manager(user) -> bool:
    return "DEPT_MANAGER" in user_role_codes(user)


def tenant_grantable_permission_codes() -> set[str] | None:
    """租户角色可授予的权限码白名单；未配置时返回 None 表示不额外收窄。"""
    from django.conf import settings

    configured = getattr(settings, "TENANT_GRANTABLE_PERMISSION_CODES", None)
    if not configured:
        return None
    return {str(code) for code in configured}


def is_tenant_admin(user) -> bool:
    """是否为外部租户的管理员（租户内 TENANT_ADMIN）。"""
    if user is None or not getattr(user, "is_authenticated", False):
        return False
    from platform_core.core.tenant_context import tenant_for_user

    if int(tenant_for_user(user) or 0) == 0:
        return False
    return "TENANT_ADMIN" in user_role_codes(user)
