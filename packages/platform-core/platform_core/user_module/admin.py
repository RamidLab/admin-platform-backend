from django.contrib import admin

from platform_core.user_module.models import Department, UserInfo, UserPreference


@admin.register(Department)
class DepartmentAdmin(admin.ModelAdmin):
    """Django Admin：部门管理。"""

    list_display = ["name", "code", "parent", "is_active"]
    search_fields = ["name", "code"]


@admin.register(UserInfo)
class UserInfoAdmin(admin.ModelAdmin):
    """Django Admin：用户扩展信息管理。"""

    list_display = ["user", "mobile", "gender", "department"]
    search_fields = ["user__username"]


@admin.register(UserPreference)
class UserPreferenceAdmin(admin.ModelAdmin):
    """Django Admin：用户偏好管理。"""

    list_display = ["user", "pref_key", "updated_at"]
    search_fields = ["user__username", "pref_key"]
