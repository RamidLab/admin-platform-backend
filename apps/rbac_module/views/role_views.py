from rest_framework.request import Request
from rest_framework.response import Response
from rest_framework.views import APIView

from apps.core.errors.codes import Errcode
from apps.core.response import resp
from apps.core.views import AdminBaseViewMixin
from apps.rbac_module.models import Permission, Role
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
        return resp(data=RoleSerializer(role).data, code=Errcode.SUCCESS, msg="更新成功")

    def delete(self, request: Request, pk: int, **kwargs) -> Response:
        self.view_log(request, pk=pk, **kwargs)
        role = Role.objects.get(pk=pk)
        role.delete()
        return resp(code=Errcode.SUCCESS, msg="删除成功")


class PermissionListView(AdminBaseViewMixin, APIView):
    """管理端：全部权限码列表。"""

    module_code = "03"
    module_name = "权限管理"
    submodule_code = "30"
    submodule_name = "权限列表"
    category = "PERM_MGMT"
    route_name = "Permissions"

    def get(self, request: Request, **kwargs) -> Response:
        self.view_log(request, **kwargs)
        permissions = Permission.objects.all()
        return resp(data=PermissionSerializer(permissions, many=True).data, code=Errcode.SUCCESS)
