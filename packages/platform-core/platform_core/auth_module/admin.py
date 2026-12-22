from django.contrib import admin

from platform_core.auth_module.models import Device


@admin.register(Device)
class DeviceAdmin(admin.ModelAdmin):
    """Django Admin：设备管理。"""

    list_display = ["user", "device_type", "device_identifier", "created_at"]
    search_fields = ["user__username"]
