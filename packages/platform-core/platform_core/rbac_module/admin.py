from django.contrib import admin

from platform_core.rbac_module.models import Permission, Role, RolePermission, RouteMenu, UserRole


@admin.register(Role)
class RoleAdmin(admin.ModelAdmin):
    """Django Admin：角色管理。"""

    list_display = ["code", "name", "role_type", "is_active", "is_default"]
    search_fields = ["code", "name"]
    filter_horizontal = ["parents"]


@admin.register(Permission)
class PermissionAdmin(admin.ModelAdmin):
    """Django Admin：权限码管理。"""

    list_display = ["code", "name", "perm_type", "scope_type", "is_active"]
    search_fields = ["code", "name"]


@admin.register(RolePermission)
class RolePermissionAdmin(admin.ModelAdmin):
    """Django Admin：角色-权限关联管理。"""

    list_display = ["role", "permission", "data_scope"]


@admin.register(UserRole)
class UserRoleAdmin(admin.ModelAdmin):
    """Django Admin：用户-角色关联管理。"""

    list_display = ["user_info", "role", "assigned_at"]


@admin.register(RouteMenu)
class RouteMenuAdmin(admin.ModelAdmin):
    """Django Admin：路由菜单管理。"""

    list_display = ["title", "name", "path", "menu_type", "order", "is_active"]
    search_fields = ["title", "name"]
