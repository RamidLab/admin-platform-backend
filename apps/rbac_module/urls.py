from django.urls import include, path

from apps.rbac_module import views
from apps.rbac_module.views.menu_views import (
    MenuDetailView,
    MenuListView,
    MenuTreeView,
    MenuUserTreeView,
)
from apps.rbac_module.views.role_views import PermissionListView, RoleDetailView, RoleListView
from utils.routers import APIViewRouter

router = APIViewRouter()

# ── 用户端 ──
router.register(r"rbac/codes", views.UserPermissionsView, name="UserPermissions")

# ── 管理端 ──
router.register(r"rbac/admin/roles", RoleListView, name="AdminRoles")
router.register(r"rbac/admin/roles/<int:pk>", RoleDetailView, name="AdminRoleDetail")
router.register(r"rbac/admin/codes", PermissionListView, name="AdminPermissions")
router.register(r"rbac/admin/menus", MenuListView, name="AdminMenus")
router.register(r"rbac/admin/menus/tree", MenuTreeView, name="AdminMenuTree")
router.register(r"rbac/admin/menus/<int:pk>", MenuDetailView, name="AdminMenuDetail")
router.register(r"menu/all", MenuUserTreeView, name="UserMenuTree")

urlpatterns = [
    path("", include(router.urls)),
]
