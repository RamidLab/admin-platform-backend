"""管理端：数据范围模板 CRUD（通用系统能力）。

模板 = 一组权限 + 各自的数据范围，角色分配权限时可一键套用。
"""

from __future__ import annotations

from django.db.models import Q
from rest_framework.request import Request
from rest_framework.response import Response
from rest_framework.views import APIView

from platform_core.core.errors.codes import Errcode
from platform_core.core.response import resp
from platform_core.core.roles import tenant_grantable_permission_codes
from platform_core.core.tenant_context import current_tenant
from platform_core.core.views import AdminBaseViewMixin, TenantStaffPermission
from platform_core.rbac_module.audit import record_audit
from platform_core.rbac_module.models import AuditActionChoices, DataScopeTemplate, Permission
from platform_core.rbac_module.serializers import DataScopeTemplateSerializer

_ACTION = AuditActionChoices.PERMISSION.value


def _tenant_id() -> int:
    return int(current_tenant() or 0)


def _tenant_items_error(items) -> str | None:
    """租户模板只能包含对租户可授予的权限码，防止自造带平台治理码的模板。"""
    grantable = tenant_grantable_permission_codes()
    if _tenant_id() == 0 or grantable is None or not isinstance(items, list):
        return None
    permission_ids: list[int] = []
    explicit_codes: list[str] = []
    for item in items:
        if not isinstance(item, dict):
            continue
        pid = item.get("permission_id") or item.get("permission")
        if pid is not None and str(pid).isdigit():
            permission_ids.append(int(pid))
        code = str(item.get("permission_code") or "").strip()
        if code:
            explicit_codes.append(code)
    codes = set(explicit_codes)
    if permission_ids:
        codes.update(
            Permission.objects.filter(pk__in=permission_ids).values_list("code", flat=True)
        )
    excess = sorted(codes - grantable)
    if excess:
        return f"这些权限码不向租户开放：{'、'.join(excess[:5])}"
    return None


class DataScopeTemplateListView(AdminBaseViewMixin, APIView):
    """数据范围模板列表 / 新建。"""

    permission_classes = [TenantStaffPermission]

    module_code = "03"
    module_name = "权限管理"
    submodule_code = "32"
    submodule_name = "数据范围模板"
    category = "PERM_MGMT"
    route_name = "DataScopeTemplates"

    def get(self, request: Request, **kwargs) -> Response:
        self.view_log(request, **kwargs)
        qs = DataScopeTemplate.objects.prefetch_related("items__permission").filter(
            tenant_id=_tenant_id()
        )
        keyword = request.GET.get("keyword", "").strip()
        if keyword:
            qs = qs.filter(
                Q(name__icontains=keyword)
                | Q(code__icontains=keyword)
                | Q(description__icontains=keyword)
            )
        return resp(data=DataScopeTemplateSerializer(qs, many=True).data, code=Errcode.SUCCESS)

    def post(self, request: Request, **kwargs) -> Response:
        self.view_log(request, **kwargs)
        body = request.data if isinstance(request.data, dict) else {}
        tenant_error = _tenant_items_error(body.get("items"))
        if tenant_error:
            return resp(code=Errcode.RBAC_FORBIDDEN, msg=tenant_error, http_status=403)
        serializer = DataScopeTemplateSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        creator = request.user if getattr(request.user, "is_authenticated", False) else None
        template = serializer.save(created_by=creator, tenant_id=_tenant_id())
        record_audit(
            request,
            action=_ACTION,
            operation="create",
            target_type="DataScopeTemplate",
            target_id=template.pk,
            target_label=template.name,
            detail={"code": template.code, "items": template.items.count()},
        )
        return resp(
            data=DataScopeTemplateSerializer(template).data,
            code=Errcode.SUCCESS,
            msg="数据范围模板创建成功",
        )


class DataScopeTemplateDetailView(AdminBaseViewMixin, APIView):
    """数据范围模板详情 / 编辑 / 删除。"""

    permission_classes = [TenantStaffPermission]

    module_code = "03"
    module_name = "权限管理"
    submodule_code = "32"
    submodule_name = "数据范围模板"
    category = "PERM_MGMT"

    def get(self, request: Request, pk: int, **kwargs) -> Response:
        self.view_log(request, pk=pk, **kwargs)
        template = DataScopeTemplate.objects.prefetch_related("items__permission").get(
            pk=pk, tenant_id=_tenant_id()
        )
        return resp(data=DataScopeTemplateSerializer(template).data, code=Errcode.SUCCESS)

    def patch(self, request: Request, pk: int, **kwargs) -> Response:
        self.view_log(request, pk=pk, **kwargs)
        body = request.data if isinstance(request.data, dict) else {}
        tenant_error = _tenant_items_error(body.get("items"))
        if tenant_error:
            return resp(code=Errcode.RBAC_FORBIDDEN, msg=tenant_error, http_status=403)
        template = DataScopeTemplate.objects.get(pk=pk, tenant_id=_tenant_id())
        serializer = DataScopeTemplateSerializer(template, data=request.data, partial=True)
        serializer.is_valid(raise_exception=True)
        updated = serializer.save()
        record_audit(
            request,
            action=_ACTION,
            operation="update",
            target_type="DataScopeTemplate",
            target_id=pk,
            target_label=updated.name,
            detail={"items": updated.items.count()},
        )
        updated = DataScopeTemplate.objects.prefetch_related("items__permission").get(
            pk=pk, tenant_id=_tenant_id()
        )
        return resp(
            data=DataScopeTemplateSerializer(updated).data,
            code=Errcode.SUCCESS,
            msg="更新成功",
        )

    def delete(self, request: Request, pk: int, **kwargs) -> Response:
        self.view_log(request, pk=pk, **kwargs)
        template = DataScopeTemplate.objects.get(pk=pk, tenant_id=_tenant_id())
        name = template.name
        template.delete()
        record_audit(
            request,
            action=_ACTION,
            operation="delete",
            target_type="DataScopeTemplate",
            target_id=pk,
            target_label=name,
        )
        return resp(code=Errcode.SUCCESS, msg="删除成功")
