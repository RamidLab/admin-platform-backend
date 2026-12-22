"""管理端：数据范围模板 CRUD（通用系统能力）。

模板 = 一组权限 + 各自的数据范围，角色分配权限时可一键套用。
"""

from __future__ import annotations

from django.db.models import Q
from rest_framework.request import Request
from rest_framework.response import Response
from rest_framework.views import APIView

from apps.core.errors.codes import Errcode
from apps.core.response import resp
from apps.core.views import AdminBaseViewMixin
from apps.rbac_module.audit import record_audit
from apps.rbac_module.models import AuditActionChoices, DataScopeTemplate
from apps.rbac_module.serializers import DataScopeTemplateSerializer

_ACTION = AuditActionChoices.PERMISSION.value


class DataScopeTemplateListView(AdminBaseViewMixin, APIView):
    """数据范围模板列表 / 新建。"""

    module_code = "03"
    module_name = "权限管理"
    submodule_code = "32"
    submodule_name = "数据范围模板"
    category = "PERM_MGMT"
    route_name = "DataScopeTemplates"

    def get(self, request: Request, **kwargs) -> Response:
        self.view_log(request, **kwargs)
        qs = DataScopeTemplate.objects.prefetch_related("items__permission").all()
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
        serializer = DataScopeTemplateSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        creator = request.user if getattr(request.user, "is_authenticated", False) else None
        template = serializer.save(created_by=creator)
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

    module_code = "03"
    module_name = "权限管理"
    submodule_code = "32"
    submodule_name = "数据范围模板"
    category = "PERM_MGMT"

    def get(self, request: Request, pk: int, **kwargs) -> Response:
        self.view_log(request, pk=pk, **kwargs)
        template = DataScopeTemplate.objects.prefetch_related("items__permission").get(pk=pk)
        return resp(data=DataScopeTemplateSerializer(template).data, code=Errcode.SUCCESS)

    def patch(self, request: Request, pk: int, **kwargs) -> Response:
        self.view_log(request, pk=pk, **kwargs)
        template = DataScopeTemplate.objects.get(pk=pk)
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
        updated = DataScopeTemplate.objects.prefetch_related("items__permission").get(pk=pk)
        return resp(
            data=DataScopeTemplateSerializer(updated).data,
            code=Errcode.SUCCESS,
            msg="更新成功",
        )

    def delete(self, request: Request, pk: int, **kwargs) -> Response:
        self.view_log(request, pk=pk, **kwargs)
        template = DataScopeTemplate.objects.get(pk=pk)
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
