"""租户建档、改档与影响面统计。管理端视图与命令行共用这一份实现。"""

from __future__ import annotations

from django.contrib.auth import get_user_model
from django.db import transaction

from platform_core.tenant_module.models import (
    PLATFORM_TENANT_ID,
    TENANT_STATUS_ACTIVE,
    TENANT_STATUS_DISABLED,
    Tenant,
)


class TenantCreateError(ValueError):
    """租户建档被拒：参数不全、编码重复、角色不存在、用户名冲突等。"""


class TenantUpdateError(ValueError):
    """租户改档被拒：不存在、平台方不可改停、编码冲突等。"""


def create_tenant(
    *,
    code: str,
    name: str,
    admin: str = "",
    password: str = "",
    role_code: str = "TENANT_ADMIN",
    operator=None,
) -> dict:
    """创建租户并新建租户管理员。

    只新建管理员账号，不把平台已有账号改绑到外部租户；默认角色固定为角色表中的
    `TENANT_ADMIN`，不接受调用方指定平台治理角色。
    """
    from platform_core.rbac_module.models import Role, UserRole
    from platform_core.user_module.models import AuthSourceChoices, UserInfo

    code = str(code or "").strip().upper()
    name = str(name or "").strip()
    admin = str(admin or "").strip()
    if not code or not name:
        raise TenantCreateError("编码与名称必填")
    if not admin:
        raise TenantCreateError("需要租户管理员账号")
    if Tenant.objects.filter(code=code).exists():
        raise TenantCreateError(f"租户 {code} 已存在")

    role_code = str(role_code or "").strip().upper()
    role = Role.objects.filter(tenant_id=PLATFORM_TENANT_ID, code=role_code).first()
    if role is None:
        raise TenantCreateError(f"角色 {role_code} 不存在，请先执行 init_roles")
    if not password:
        raise TenantCreateError("新建管理员必须给初始口令")

    User = get_user_model()
    with transaction.atomic():
        tenant = Tenant.objects.create(code=code, name=name)
        if UserInfo.objects.filter(tenant=tenant, user__username=admin).exists():
            raise TenantCreateError(f"租户 {code} 下用户 {admin} 已存在")
        user = User.objects.create_user(username=admin, password=password)
        info = user.info
        info.tenant = tenant
        info.auth_source = AuthSourceChoices.LOCAL.value
        info.save(update_fields=["tenant", "auth_source"])

        UserRole.objects.filter(user_info=info, tenant__isnull=True).delete()
        UserRole.objects.filter(user_info=info, tenant_id=PLATFORM_TENANT_ID).delete()
        UserRole.objects.get_or_create(user_info=info, tenant=tenant, role=role)

    return {
        "id": tenant.pk,
        "code": tenant.code,
        "name": tenant.name,
        "admin": user.username,
        "role": role.code,
        "tenant_id": tenant.pk,
    }


def update_tenant(
    *,
    tenant_id: int,
    name: str | None = None,
    status: int | None = None,
    operator=None,
) -> dict:
    """修改租户名称 / 状态。租户编码是对外标识，创建后不可修改。

    停用不是物理删除：账号、角色绑定与业务数据全部保留，停用后账号无法登录，
    可在需要时重新启用。
    """
    try:
        tenant = Tenant.objects.get(pk=int(tenant_id))
    except Tenant.DoesNotExist, TypeError, ValueError:
        raise TenantUpdateError(f"租户 {tenant_id} 不存在")

    if tenant.pk == PLATFORM_TENANT_ID:
        raise TenantUpdateError("平台方（租户 0）不能改名或停用")

    updates: list[str] = []
    if name is not None:
        cleaned = str(name).strip()
        if not cleaned:
            raise TenantUpdateError("租户名称不能为空")
        if cleaned != tenant.name:
            tenant.name = cleaned
            updates.append("name")
    if status is not None:
        try:
            status_value = int(status)
        except TypeError, ValueError:
            raise TenantUpdateError("状态只能是 1（正常）或 2（停用）")
        if status_value not in (TENANT_STATUS_ACTIVE, TENANT_STATUS_DISABLED):
            raise TenantUpdateError("状态只能是 1（正常）或 2（停用）")
        if status_value != tenant.status:
            tenant.status = status_value
            updates.append("status")

    if updates:
        tenant.save(update_fields=[*updates, "updated_at"])

    return {
        "id": tenant.pk,
        "code": tenant.code,
        "name": tenant.name,
        "status": tenant.status,
        "changed": updates,
    }


def list_tenants() -> list[dict]:
    """租户清单：带用户数与角色绑定数，供平台端租户管理页使用。"""
    from django.db.models import Count

    rows = (
        Tenant.objects.annotate(
            user_count=Count("users", distinct=True),
            role_count=Count("user_roles", distinct=True),
        )
        .order_by("id")
        .values("id", "code", "name", "status", "created_at", "user_count", "role_count")
    )
    return [
        {
            "id": row["id"],
            "code": row["code"],
            "name": row["name"],
            "status": row["status"],
            "users": row["user_count"],
            "roles": row["role_count"],
            "created_at": row["created_at"].isoformat() if row["created_at"] else "",
        }
        for row in rows
    ]


def tenant_dependencies(tenant_id: int) -> dict[str, int]:
    """停用前的影响面统计：租户当前挂着的用户、角色绑定、部门与审计条数。"""
    from platform_core.rbac_module.models import AuditLog, UserRole
    from platform_core.user_module.models import Department, UserInfo

    try:
        tenant = Tenant.objects.get(pk=int(tenant_id))
    except Tenant.DoesNotExist, TypeError, ValueError:
        raise TenantUpdateError(f"租户 {tenant_id} 不存在")

    return {
        "id": tenant.pk,
        "users": UserInfo.objects.filter(tenant=tenant).count(),
        "roles": UserRole.objects.filter(tenant=tenant).count(),
        "departments": Department.objects.filter(tenant=tenant).count(),
        "audits": AuditLog.objects.filter(tenant=tenant).count(),
    }
