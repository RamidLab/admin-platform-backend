from rest_framework.request import Request
from rest_framework.response import Response
from rest_framework.views import APIView

from apps.core.errors.codes import Errcode
from apps.core.response import resp
from apps.core.views import AdminBaseViewMixin
from apps.rbac_module.audit import record_audit
from apps.rbac_module.models import AuditActionChoices, Permission, Role
from apps.rbac_module.serializers import PermissionSerializer, RoleBriefSerializer, RoleSerializer


class RoleListView(AdminBaseViewMixin, APIView):
    """管理端：角色列表 + 创建角色。"""

    module_code = "03"
    module_name = "角色管理"
    submodule_code = "20"
    submodule_name = "角色列表"
    category = "PERM_MGMT"
    route_name = "Roles"

    def get(self, request: Request, **kwargs) -> Response:
        self.view_log(request, **kwargs)
        roles = Role.objects.prefetch_related("parents", "children").all()
        brief = request.GET.get("brief", "").lower() in ("true", "1", "yes")
        serializer_cls = RoleBriefSerializer if brief else RoleSerializer
        return resp(data=serializer_cls(roles, many=True).data, code=Errcode.SUCCESS)

    def post(self, request: Request, **kwargs) -> Response:
        self.view_log(request, **kwargs)
        serializer = RoleSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        role = serializer.save()
        record_audit(
            request,
            action=AuditActionChoices.ROLE.value,
            operation="create",
            target_type="Role",
            target_id=role.pk,
            target_label=role.name,
            detail={"code": role.code},
        )
        return resp(data=RoleSerializer(role).data, code=Errcode.SUCCESS, msg="创建成功")


class RoleDetailView(AdminBaseViewMixin, APIView):
    """管理端：角色详情 / 更新 / 删除。"""

    module_code = "03"
    module_name = "角色管理"
    submodule_code = "21"
    submodule_name = "角色详情"
    category = "PERM_MGMT"

    def get(self, request: Request, pk: int, **kwargs) -> Response:
        self.view_log(request, pk=pk, **kwargs)
        role = Role.objects.prefetch_related("parents", "children").get(pk=pk)
        return resp(data=RoleSerializer(role).data, code=Errcode.SUCCESS)

    def put(self, request: Request, pk: int, **kwargs) -> Response:
        self.view_log(request, pk=pk, **kwargs)
        role = Role.objects.get(pk=pk)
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
        role = Role.objects.get(pk=pk)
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
    """管理端：权限码列表 / 新建（系统内置码由初始化命令播种）。"""

    module_code = "03"
    module_name = "权限管理"
    submodule_code = "30"
    submodule_name = "权限列表"
    category = "PERM_MGMT"
    route_name = "Permissions"

    def get(self, request: Request, **kwargs) -> Response:
        self.view_log(request, **kwargs)
        qs = Permission.objects.select_related("department", "managed_by").all()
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
            from django.db.models import Q

            qs = qs.filter(
                Q(code__icontains=keyword)
                | Q(name__icontains=keyword)
                | Q(description__icontains=keyword)
            )
        return resp(data=PermissionSerializer(qs, many=True).data, code=Errcode.SUCCESS)

    def post(self, request: Request, **kwargs) -> Response:
        self.view_log(request, **kwargs)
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
