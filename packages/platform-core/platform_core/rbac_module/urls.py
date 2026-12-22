from django.urls import include, path

from platform_core.rbac_module import views
from platform_core.rbac_module.views.menu_views import (
    MenuDetailView,
    MenuListView,
    MenuTreeView,
    MenuUserTreeView,
)
from platform_core.rbac_module.views.permission_admin_views import (
    AuditLogView,
    PermissionDetailView,
    RolePermissionView,
)
from platform_core.rbac_module.views.role_views import (
    PermissionListView,
    RoleDetailView,
    RoleListView,
)
from platform_core.rbac_module.views.scope_template_views import (
    DataScopeTemplateDetailView,
    DataScopeTemplateListView,
)
from utils.routers import APIViewRouter

router = APIViewRouter()

# ── 用户端 ──
router.register(r"rbac/codes", views.UserPermissionsView, name="UserPermissions")

# ── 管理端 ──
router.register(r"rbac/admin/roles", RoleListView, name="AdminRoles")
router.register(r"rbac/admin/roles/<int:pk>", RoleDetailView, name="AdminRoleDetail")
router.register(r"rbac/admin/codes", PermissionListView, name="AdminPermissions")
router.register(r"rbac/admin/codes/<int:pk>", PermissionDetailView, name="AdminPermissionDetail")
router.register(
    r"rbac/admin/roles/<int:pk>/permissions", RolePermissionView, name="AdminRolePermissions"
)
router.register(
    r"rbac/admin/scope-templates", DataScopeTemplateListView, name="AdminScopeTemplates"
)
router.register(
    r"rbac/admin/scope-templates/<int:pk>",
    DataScopeTemplateDetailView,
    name="AdminScopeTemplateDetail",
)
router.register(r"rbac/admin/audit-logs", AuditLogView, name="AdminAuditLogs")
router.register(r"rbac/admin/menus", MenuListView, name="AdminMenus")
router.register(r"rbac/admin/menus/tree", MenuTreeView, name="AdminMenuTree")
router.register(r"rbac/admin/menus/<int:pk>", MenuDetailView, name="AdminMenuDetail")
router.register(r"menu/all", MenuUserTreeView, name="UserMenuTree")

urlpatterns = [
    path("", include(router.urls)),
]
