"""租户管理端点：平台方专用（platform_only + 管理员认证）。"""

from __future__ import annotations

from rest_framework.request import Request
from rest_framework.response import Response
from rest_framework.views import APIView

from platform_core.core.errors.codes import Errcode
from platform_core.core.response import resp
from platform_core.core.views import AdminBaseViewMixin
from platform_core.rbac_module.audit import record_audit
from platform_core.rbac_module.models import AuditActionChoices


class TenantAdminView(AdminBaseViewMixin, APIView):
    """平台方租户管理：列表 / 建档 / 改档 / 停用（非物理删除）。"""

    module_code = "11"
    module_name = "租户管理"
    submodule_code = "10"
    submodule_name = "租户管理"
    category = "SYSTEM_CFG"
    route_name = "Tenants"
    platform_only = True

    def get(self, request: Request, **kwargs) -> Response:
        self.view_log(request, **kwargs)
        from platform_core.tenant_module.creation import list_tenants

        return resp(data={"items": list_tenants()}, code=Errcode.SUCCESS)

    def post(self, request: Request, **kwargs) -> Response:
        self.view_log(request, **kwargs)
        from platform_core.tenant_module.creation import TenantCreateError, create_tenant

        body = request.data
        if not isinstance(body, dict):
            return resp(code=Errcode.CLIENT_INVALID_PARAMS, msg="请求体格式错误")
        try:
            row = create_tenant(
                code=str(body.get("code") or ""),
                name=str(body.get("name") or ""),
                admin=str(body.get("admin") or ""),
                password=str(body.get("password") or ""),
                operator=getattr(request, "user", None),
            )
        except TenantCreateError as exc:
            detail = str(exc.args[0]) if exc.args else "租户创建失败"
            return resp(code=Errcode.CLIENT_INVALID_PARAMS, msg=detail)
        record_audit(
            request,
            action=AuditActionChoices.TENANT.value,
            operation="create",
            target_type="Tenant",
            target_id=row["id"],
            target_label=row["name"],
            detail={"code": row["code"], "admin": row["admin"]},
        )
        return resp(data=row, code=Errcode.SUCCESS, msg="租户创建成功")

    def put(self, request: Request, **kwargs) -> Response:
        return self._update(request)

    def patch(self, request: Request, **kwargs) -> Response:
        return self._update(request)

    def _update(self, request: Request) -> Response:
        from platform_core.tenant_module.creation import TenantUpdateError, update_tenant

        body = request.data
        if not isinstance(body, dict):
            return resp(code=Errcode.CLIENT_INVALID_PARAMS, msg="请求体格式错误")
        try:
            tenant_id = int(body.get("id"))
        except TypeError, ValueError:
            return resp(code=Errcode.CLIENT_MISSING_PARAMS, msg="缺少租户 id")
        name = body.get("name") if "name" in body else None
        status = body.get("status") if "status" in body else None
        if name is None and status is None:
            return resp(code=Errcode.CLIENT_INVALID_PARAMS, msg="没有要改的字段")
        try:
            row = update_tenant(
                tenant_id=tenant_id,
                name=name,
                status=status,
                operator=getattr(request, "user", None),
            )
        except TenantUpdateError as exc:
            detail = str(exc.args[0]) if exc.args else "租户更新失败"
            return resp(code=Errcode.CLIENT_INVALID_PARAMS, msg=detail)
        record_audit(
            request,
            action=AuditActionChoices.TENANT.value,
            operation="update",
            target_type="Tenant",
            target_id=tenant_id,
            target_label=row["name"],
            detail={"changed": row["changed"]},
        )
        return resp(data=row, code=Errcode.SUCCESS, msg="租户已更新")

    def delete(self, request: Request, tenant_id: int | None = None, **kwargs) -> Response:
        from platform_core.tenant_module.creation import TenantUpdateError, update_tenant

        try:
            tid = int(tenant_id)  # type: ignore[arg-type]
        except TypeError, ValueError:
            return resp(code=Errcode.CLIENT_MISSING_PARAMS, msg="缺少租户 id")
        try:
            row = update_tenant(
                tenant_id=tid,
                status=2,
                operator=getattr(request, "user", None),
            )
        except TenantUpdateError as exc:
            detail = str(exc.args[0]) if exc.args else "租户停用失败"
            return resp(code=Errcode.CLIENT_INVALID_PARAMS, msg=detail)
        record_audit(
            request,
            action=AuditActionChoices.TENANT.value,
            operation="deactivate",
            target_type="Tenant",
            target_id=tid,
            target_label=row["name"],
        )
        return resp(data=row, code=Errcode.SUCCESS, msg="租户已停用")


class TenantDependencyView(AdminBaseViewMixin, APIView):
    """平台方：停用前的影响面统计。"""

    module_code = "11"
    module_name = "租户管理"
    submodule_code = "10"
    submodule_name = "租户影响面"
    category = "SYSTEM_CFG"
    platform_only = True

    def get(self, request: Request, **kwargs) -> Response:
        self.view_log(request, **kwargs)
        from platform_core.tenant_module.creation import TenantUpdateError, tenant_dependencies

        try:
            tenant_id = int(request.query_params.get("id"))
        except TypeError, ValueError:
            return resp(code=Errcode.CLIENT_MISSING_PARAMS, msg="缺少租户 id")
        try:
            data = tenant_dependencies(tenant_id)
        except TenantUpdateError as exc:
            detail = str(exc.args[0]) if exc.args else "租户不存在"
            return resp(code=Errcode.CLIENT_INVALID_PARAMS, msg=detail)
        return resp(data=data, code=Errcode.SUCCESS)
