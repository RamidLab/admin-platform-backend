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
from platform_core.rbac_module.models import AuditActionChoices, Permission, Role
from platform_core.rbac_module.serializers import (
    PermissionSerializer,
    RoleBriefSerializer,
    RoleSerializer,
)
from platform_core.tenant_module.models import PLATFORM_TENANT_ID


def _tenant_id() -> int:
    return int(current_tenant() or PLATFORM_TENANT_ID)


class RoleListView(AdminBaseViewMixin, APIView):
    """管理端：角色列表 + 创建角色（平台看平台角色，租户看本租户角色）。"""

    permission_classes = [TenantStaffPermission]
    module_code = "03"
    module_name = "角色管理"
    submodule_code = "20"
    submodule_name = "角色列表"
    category = "PERM_MGMT"
    route_name = "Roles"

    def get(self, request: Request, **kwargs) -> Response:
        self.view_log(request, **kwargs)
        roles = Role.objects.prefetch_related("parents", "children").all()
        tid = _tenant_id()
        if tid != PLATFORM_TENANT_ID:
            roles = roles.filter(Q(tenant_id=tid) | Q(tenant_id=0, code="TENANT_ADMIN"))
        else:
            roles = roles.filter(tenant_id=0)
        brief = request.GET.get("brief", "").lower() in ("true", "1", "yes")
        serializer_cls = RoleBriefSerializer if brief else RoleSerializer
        return resp(data=serializer_cls(roles, many=True).data, code=Errcode.SUCCESS)

    def post(self, request: Request, **kwargs) -> Response:
        self.view_log(request, **kwargs)
        tid = _tenant_id()
        code = str(request.data.get("code") or "").strip()
        name = str(request.data.get("name") or "").strip()
        if tid != PLATFORM_TENANT_ID:
            platform_codes = set(Role.objects.filter(tenant_id=0).values_list("code", flat=True))
            if code in platform_codes:
                return resp(
                    code=Errcode.RBAC_FORBIDDEN,
                    msg="不能使用平台内置角色码",
                    http_status=403,
                )
        if Role.objects.filter(tenant_id=tid, code=code).exists():
            return resp(code=Errcode.CLIENT_INVALID_PARAMS, msg="角色编码已存在", http_status=409)
        if name and Role.objects.filter(tenant_id=tid, name=name).exists():
            return resp(code=Errcode.CLIENT_INVALID_PARAMS, msg="角色名称已存在", http_status=409)
        serializer = RoleSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        role = serializer.save(tenant_id=tid)
        record_audit(
            request,
            action=AuditActionChoices.ROLE.value,
            operation="create",
            target_type="Role",
            target_id=role.pk,
            target_label=role.name,
            detail={"code": role.code, "tenant_id": tid},
        )
        return resp(data=RoleSerializer(role).data, code=Errcode.SUCCESS, msg="创建成功")


class RoleDetailView(AdminBaseViewMixin, APIView):
    """管理端：角色详情 / 更新 / 删除（租户只能操作自己租户内创建的角色）。"""

    permission_classes = [TenantStaffPermission]
    module_code = "03"
    module_name = "角色管理"
    submodule_code = "21"
    submodule_name = "角色详情"
    category = "PERM_MGMT"

    @staticmethod
    def _caller_role(pk: int, *, write: bool):
        role = Role.objects.filter(pk=pk).first()
        if role is None:
            return None, resp(code=Errcode.RBAC_ROLE_NOT_FOUND, msg="角色不存在", http_status=404)
        tid = _tenant_id()
        if tid == PLATFORM_TENANT_ID:
            if role.tenant_id != 0:
                return None, resp(code=Errcode.RBAC_FORBIDDEN, msg="角色不存在", http_status=404)
            return role, None
        if role.tenant_id == 0:
            return None, resp(code=Errcode.RBAC_FORBIDDEN, msg="平台内置角色只读", http_status=403)
        if role.tenant_id != tid:
            return None, resp(code=Errcode.RBAC_FORBIDDEN, msg="角色不存在", http_status=404)
        if write and role.code == "TENANT_ADMIN":
            return None, resp(
                code=Errcode.RBAC_FORBIDDEN, msg="内置管理员角色不可修改", http_status=403
            )
        return role, None

    def get(self, request: Request, pk: int, **kwargs) -> Response:
        self.view_log(request, pk=pk, **kwargs)
        role, error = self._caller_role(pk, write=False)
        if error:
            return error
        role = Role.objects.prefetch_related("parents", "children").get(pk=pk)
        return resp(data=RoleSerializer(role).data, code=Errcode.SUCCESS)

    def put(self, request: Request, pk: int, **kwargs) -> Response:
        self.view_log(request, pk=pk, **kwargs)
        role, error = self._caller_role(pk, write=True)
        if error:
            return error
        serializer = RoleSerializer(role, data=request.data)
        serializer.is_valid(raise_exception=True)
        serializer.save()
        record_audit(
            request,
            action=AuditActionChoices.ROLE.value,
            operation="update",
            target_type="Role",
            target_id=pk,
            target_label=str(request.data.get("name") or role.name),
        )
        return resp(data=RoleSerializer(role).data, code=Errcode.SUCCESS, msg="更新成功")

    def delete(self, request: Request, pk: int, **kwargs) -> Response:
        self.view_log(request, pk=pk, **kwargs)
        role, error = self._caller_role(pk, write=True)
        if error:
            return error
        name = role.name
        role.delete()
        record_audit(
            request,
            action=AuditActionChoices.ROLE.value,
            operation="delete",
            target_type="Role",
            target_id=pk,
            target_label=name,
        )
        return resp(code=Errcode.SUCCESS, msg="删除成功")


class PermissionListView(AdminBaseViewMixin, APIView):
    """管理端：权限码列表 / 新建（租户只读，系统内置码由初始化命令播种）。"""

    permission_classes = [TenantStaffPermission]
    module_code = "03"
    module_name = "权限管理"
    submodule_code = "30"
    submodule_name = "权限列表"
    category = "PERM_MGMT"
    route_name = "Permissions"

    def get(self, request: Request, **kwargs) -> Response:
        self.view_log(request, **kwargs)
        qs = Permission.objects.select_related("department", "managed_by").all()
        tid = _tenant_id()
        grantable = tenant_grantable_permission_codes()
        if tid != PLATFORM_TENANT_ID and grantable is not None:
            qs = qs.filter(code__in=grantable)
        category = request.GET.get("category", "").strip()
        perm_type = request.GET.get("perm_type", "").strip()
        scope_type = request.GET.get("scope_type", "").strip()
        is_active = request.GET.get("is_active", "").strip()
        keyword = request.GET.get("keyword", "").strip()
        if category.isdigit():
            qs = qs.filter(category=int(category))
        if perm_type.isdigit():
            qs = qs.filter(perm_type=int(perm_type))
        if scope_type.isdigit():
            qs = qs.filter(scope_type=int(scope_type))
        if is_active.lower() in {"1", "true"}:
            qs = qs.filter(is_active=True)
        elif is_active.lower() in {"0", "false"}:
            qs = qs.filter(is_active=False)
        if keyword:
            qs = qs.filter(
                Q(code__icontains=keyword)
                | Q(name__icontains=keyword)
                | Q(description__icontains=keyword)
            )
        return resp(data=PermissionSerializer(qs, many=True).data, code=Errcode.SUCCESS)

    def post(self, request: Request, **kwargs) -> Response:
        self.view_log(request, **kwargs)
        if _tenant_id() != PLATFORM_TENANT_ID:
            return resp(code=Errcode.RBAC_FORBIDDEN, msg="租户不能定义权限码", http_status=403)
        data = request.data.dict() if hasattr(request.data, "dict") else dict(request.data or {})
        data.pop("is_system", None)
        serializer = PermissionSerializer(data=data)
        serializer.is_valid(raise_exception=True)
        creator = getattr(request.user, "info", None)
        permission = serializer.save(is_system=False, created_by=creator)
        record_audit(
            request,
            action=AuditActionChoices.PERMISSION.value,
            operation="create",
            target_type="Permission",
            target_id=permission.pk,
            target_label=permission.code,
            detail={"name": permission.name, "category": permission.category},
        )
        return resp(
            data=PermissionSerializer(permission).data,
            code=Errcode.SUCCESS,
            msg="权限码创建成功",
        )
