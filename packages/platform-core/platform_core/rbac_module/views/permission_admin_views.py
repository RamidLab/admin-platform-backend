"""管理端：权限码写操作、角色-权限分配、变更审计（通用系统能力）。"""

from __future__ import annotations

from django.db import transaction
from django.db.models import Q
from rest_framework.request import Request
from rest_framework.response import Response
from rest_framework.views import APIView

from platform_core.core.errors.codes import Errcode
from platform_core.core.pagination import paginate
from platform_core.core.response import resp
from platform_core.core.roles import tenant_grantable_permission_codes
from platform_core.core.tenant_context import current_tenant
from platform_core.core.views import AdminBaseViewMixin, TenantStaffPermission
from platform_core.rbac_module.audit import operation_label, record_audit
from platform_core.rbac_module.models import (
    AuditActionChoices,
    AuditLog,
    DataScopeChoices,
    Permission,
    Role,
    RolePermission,
    RolePermissionScope,
    ScopeTypeChoices,
)
from platform_core.rbac_module.serializers import PermissionSerializer, RolePermissionSerializer

_PERM = AuditActionChoices.PERMISSION.value
_ROLE = AuditActionChoices.ROLE.value


class PermissionDetailView(AdminBaseViewMixin, APIView):
    """权限码详情 / 编辑 / 删除。

    权限码及其分类/类型/作用域由系统初始化命令维护，页面只允许改名称/说明/状态。
    """

    module_code = "03"
    module_name = "权限管理"
    submodule_code = "31"
    submodule_name = "权限详情"
    category = "PERM_MGMT"

    EDITABLE_FIELDS = {"name", "description", "is_active"}
    platform_only = True

    def get(self, request: Request, pk: int, **kwargs) -> Response:
        self.view_log(request, pk=pk, **kwargs)
        permission = Permission.objects.select_related("department", "managed_by").get(pk=pk)
        return resp(data=PermissionSerializer(permission).data, code=Errcode.SUCCESS)

    def patch(self, request: Request, pk: int, **kwargs) -> Response:
        self.view_log(request, pk=pk, **kwargs)
        permission = Permission.objects.get(pk=pk)
        data = request.data.dict() if hasattr(request.data, "dict") else dict(request.data or {})
        forbidden = set(data) - self.EDITABLE_FIELDS
        if forbidden:
            return resp(
                code=Errcode.RBAC_FORBIDDEN,
                msg="权限码及分类/类型/作用域由系统维护，不可编辑",
            )
        serializer = PermissionSerializer(permission, data=data, partial=True)
        serializer.is_valid(raise_exception=True)
        serializer.save()
        record_audit(
            request,
            action=_PERM,
            operation="update",
            target_type="Permission",
            target_id=pk,
            target_label=permission.code,
            detail={k: v for k, v in data.items() if k in self.EDITABLE_FIELDS},
        )
        return resp(
            data=PermissionSerializer(permission).data, code=Errcode.SUCCESS, msg="更新成功"
        )

    def delete(self, request: Request, pk: int, **kwargs) -> Response:
        self.view_log(request, pk=pk, **kwargs)
        permission = Permission.objects.get(pk=pk)
        if permission.is_system:
            return resp(code=Errcode.RBAC_FORBIDDEN, msg="系统内置权限码不允许删除")
        code = permission.code
        permission.delete()
        record_audit(
            request,
            action=_PERM,
            operation="delete",
            target_type="Permission",
            target_id=pk,
            target_label=code,
        )
        return resp(code=Errcode.SUCCESS, msg="删除成功")


def _role_forbidden(role: Role, *, write: bool = False) -> bool:
    """当前租户是否不可访问/修改该角色。"""
    tid = int(current_tenant() or 0)
    if tid == 0:
        return role.tenant_id != 0
    if role.tenant_id == 0:
        return True
    if role.tenant_id != tid:
        return True
    return write and role.code == "TENANT_ADMIN"


class RolePermissionView(AdminBaseViewMixin, APIView):
    """角色-权限分配：读当前配置，整单替换写配置。"""

    permission_classes = [TenantStaffPermission]
    module_code = "03"
    module_name = "角色管理"
    submodule_code = "22"
    submodule_name = "角色权限"
    category = "PERM_MGMT"

    def get(self, request: Request, pk: int, **kwargs) -> Response:
        self.view_log(request, pk=pk, **kwargs)
        role = Role.objects.filter(pk=pk).first()
        if role is None:
            return resp(code=Errcode.RBAC_ROLE_NOT_FOUND, msg="角色不存在", http_status=404)
        if _role_forbidden(role):
            return resp(code=Errcode.RBAC_FORBIDDEN, msg="角色不可访问", http_status=403)
        role = Role.objects.prefetch_related(
            "permissions__permission", "permissions__scope_entries"
        ).get(pk=pk)
        items = RolePermissionSerializer(role.permissions.all(), many=True).data
        return resp(data={"role_id": pk, "permissions": items}, code=Errcode.SUCCESS)

    def put(self, request: Request, pk: int, **kwargs) -> Response:
        self.view_log(request, pk=pk, **kwargs)
        role = Role.objects.filter(pk=pk).first()
        if role is None:
            return resp(code=Errcode.RBAC_ROLE_NOT_FOUND, msg="角色不存在", http_status=404)
        if _role_forbidden(role, write=True):
            return resp(code=Errcode.RBAC_FORBIDDEN, msg="角色不可修改", http_status=403)
        payload = request.data
        if not isinstance(payload, dict) or not isinstance(payload.get("permissions"), list):
            return resp(code=Errcode.CLIENT_INVALID_PARAMS, msg="permissions 必须是数组")
        entries = payload["permissions"]

        permission_ids: list[int] = []
        for entry in entries:
            if not isinstance(entry, dict) or not entry.get("permission_id"):
                return resp(code=Errcode.CLIENT_INVALID_PARAMS, msg="缺少 permission_id")
            try:
                permission_ids.append(int(entry["permission_id"]))
            except TypeError, ValueError:
                return resp(code=Errcode.CLIENT_INVALID_PARAMS, msg="permission_id 无效")
        found = set(Permission.objects.filter(pk__in=permission_ids).values_list("pk", flat=True))
        if len(found) != len(set(permission_ids)):
            return resp(code=Errcode.CLIENT_INVALID_PARAMS, msg="存在无效的权限 ID")
        grantable = tenant_grantable_permission_codes()
        if grantable is not None and int(current_tenant() or 0) != 0:
            codes = set(
                Permission.objects.filter(pk__in=permission_ids).values_list("code", flat=True)
            )
            excess = sorted(codes - grantable)
            if excess:
                return resp(
                    code=Errcode.RBAC_FORBIDDEN,
                    msg=f"这些权限码不向租户开放：{', '.join(excess[:5])}",
                    http_status=403,
                )

        for entry in entries:
            try:
                scope = int(entry.get("data_scope", DataScopeChoices.OWN.value))
            except TypeError, ValueError:
                return resp(code=Errcode.CLIENT_INVALID_PARAMS, msg="data_scope 无效")
            if scope not in [c.value for c in DataScopeChoices]:
                return resp(code=Errcode.CLIENT_INVALID_PARAMS, msg="data_scope 无效")
            if scope == DataScopeChoices.CUSTOM.value and not entry.get("scope_entries"):
                return resp(code=Errcode.CLIENT_INVALID_PARAMS, msg="自定义范围必须填范围明细")
            for item in entry.get("scope_entries") or []:
                try:
                    scope_type = int(item.get("scope_type"))
                except TypeError, ValueError:
                    return resp(code=Errcode.CLIENT_INVALID_PARAMS, msg="范围类型无效")
                if scope_type not in [c.value for c in ScopeTypeChoices]:
                    return resp(code=Errcode.CLIENT_INVALID_PARAMS, msg="范围类型无效")
                ids = item.get("scope_ids")
                if not isinstance(ids, list) or not ids:
                    return resp(
                        code=Errcode.CLIENT_INVALID_PARAMS, msg="范围明细必须包含至少一个 ID"
                    )

        with transaction.atomic():
            RolePermission.objects.filter(role=role).delete()
            for entry in entries:
                rp = RolePermission.objects.create(
                    role=role,
                    permission_id=int(entry["permission_id"]),
                    data_scope=int(entry.get("data_scope", DataScopeChoices.OWN.value)),
                )
                if entry.get("scope_entries"):
                    RolePermissionScope.objects.bulk_create(
                        [
                            RolePermissionScope(role_permission=rp, **item)
                            for item in entry.get("scope_entries", [])
                        ]
                    )

        record_audit(
            request,
            action=_ROLE,
            operation="assign_permissions",
            target_type="Role",
            target_id=pk,
            target_label=role.name,
            detail={"permission_ids": permission_ids},
        )
        role = Role.objects.prefetch_related(
            "permissions__permission", "permissions__scope_entries"
        ).get(pk=pk)
        return resp(
            data=RolePermissionSerializer(role.permissions.all(), many=True).data,
            code=Errcode.SUCCESS,
            msg="权限分配成功",
        )


class AuditLogView(AdminBaseViewMixin, APIView):
    """管理端变更审计列表。只记录写操作，查询日志走 RequestLogMiddleware。"""

    permission_classes = [TenantStaffPermission]
    module_code = "03"
    module_name = "权限管理"
    submodule_code = "40"
    submodule_name = "操作审计"
    category = "PERM_MGMT"

    def get(self, request: Request, **kwargs) -> Response:
        self.view_log(request, **kwargs)
        tid = int(current_tenant() or 0)
        qs = AuditLog.objects.select_related("actor").filter(
            Q(tenant_id=0) | Q(tenant__isnull=True) if tid == 0 else Q(tenant_id=tid)
        )
        action = request.GET.get("action", "").strip()
        operation = request.GET.get("operation", "").strip()
        actor = request.GET.get("actor", "").strip()
        keyword = request.GET.get("keyword", "").strip()
        if action.isdigit():
            qs = qs.filter(action=int(action))
        if operation:
            qs = qs.filter(operation__icontains=operation)
        if actor.isdigit():
            qs = qs.filter(actor_id=int(actor))
        if keyword:
            qs = qs.filter(
                Q(target_label__icontains=keyword)
                | Q(target_id__icontains=keyword)
                | Q(actor__username__icontains=keyword)
            )
        items, page_info = paginate(qs, request)
        return resp(
            data={
                "items": [
                    {
                        "id": row.id,
                        "actor": row.actor.username if row.actor else None,
                        "action": row.action,
                        "action_label": row.get_action_display(),
                        "operation": row.operation,
                        "operation_label": operation_label(row.operation),
                        "target_type": row.target_type,
                        "target_id": row.target_id,
                        "target_label": row.target_label,
                        "detail": row.detail,
                        "ip": row.ip,
                        "created_at": row.created_at,
                    }
                    for row in items
                ],
                "pagination": page_info,
            },
            code=Errcode.SUCCESS,
        )
