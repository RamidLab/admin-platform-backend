from rest_framework.request import Request
from rest_framework.response import Response
from rest_framework.views import APIView
from rest_framework_simplejwt.authentication import JWTAuthentication

from platform_core.core.errors.codes import Errcode
from platform_core.core.response import resp
from platform_core.core.views import AdminBaseViewMixin, BaseViewMixin
from platform_core.rbac_module.models import RouteMenu
from platform_core.rbac_module.serializers import (
    MenuSerializer,
    MenuTreeSerializer,
    UserMenuTreeSerializer,
)


class MenuListView(AdminBaseViewMixin, APIView):
    """管理端：菜单列表 + 创建菜单。"""

    module_code = "03"
    module_name = "菜单管理"
    submodule_code = "40"
    submodule_name = "菜单列表"
    category = "PERM_MGMT"
    route_name = "Menus"

    def get(self, request: Request, **kwargs) -> Response:
        self.view_log(request, **kwargs)
        menus = RouteMenu.objects.select_related("parent", "permission").all()
        return resp(data=MenuSerializer(menus, many=True).data, code=Errcode.SUCCESS)

    def post(self, request: Request, **kwargs) -> Response:
        self.view_log(request, **kwargs)
        serializer = MenuSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        menu = serializer.save()
        return resp(data=MenuSerializer(menu).data, code=Errcode.SUCCESS, msg="创建成功")


class MenuDetailView(AdminBaseViewMixin, APIView):
    """管理端：菜单详情 / 更新 / 删除。"""

    module_code = "03"
    module_name = "菜单管理"
    submodule_code = "41"
    submodule_name = "菜单详情"
    category = "PERM_MGMT"

    def get(self, request: Request, pk: int, **kwargs) -> Response:
        self.view_log(request, pk=pk, **kwargs)
        menu = RouteMenu.objects.select_related("parent", "permission").get(pk=pk)
        return resp(data=MenuSerializer(menu).data, code=Errcode.SUCCESS)

    def put(self, request: Request, pk: int, **kwargs) -> Response:
        self.view_log(request, pk=pk, **kwargs)
        menu = RouteMenu.objects.get(pk=pk)
        serializer = MenuSerializer(menu, data=request.data)
        serializer.is_valid(raise_exception=True)
        serializer.save()
        return resp(data=MenuSerializer(menu).data, code=Errcode.SUCCESS, msg="更新成功")

    def delete(self, request: Request, pk: int, **kwargs) -> Response:
        self.view_log(request, pk=pk, **kwargs)
        menu = RouteMenu.objects.get(pk=pk)
        menu.delete()
        return resp(code=Errcode.SUCCESS, msg="删除成功")


class MenuTreeView(AdminBaseViewMixin, APIView):
    """管理端：前端路由菜单树（仅返回 is_active=True 的节点）。"""

    module_code = "03"
    module_name = "菜单管理"
    submodule_code = "42"
    submodule_name = "菜单树"
    category = "PERM_MGMT"

    def get(self, request: Request, **kwargs) -> Response:
        self.view_log(request, **kwargs)
        menus = RouteMenu.objects.filter(is_active=True).select_related("parent")
        data = MenuTreeSerializer.build_tree(menus)
        return resp(data=data, code=Errcode.SUCCESS)


class MenuUserTreeView(BaseViewMixin, APIView):
    """用户端：前端动态路由菜单树（仅返回 is_active=True 的节点）。
    格式适配前端 RouteRecordStringComponent 结构（icon/title/order 嵌套在 meta 中）。"""

    module_code = "03"
    submodule_code = "43"
    submodule_name = "用户菜单树"

    authentication_classes = [JWTAuthentication]

    def get(self, request: Request, **kwargs) -> Response:
        self.view_log(request, **kwargs)
        menus = RouteMenu.objects.filter(is_active=True).select_related("parent")
        data = UserMenuTreeSerializer.build_tree(menus)
        return resp(data=data, code=Errcode.SUCCESS)
