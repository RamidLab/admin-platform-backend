from django.apps import AppConfig


class TenantModuleConfig(AppConfig):
    default_auto_field = "django.db.models.BigAutoField"
    name = "platform_core.tenant_module"
    verbose_name = "租户"
