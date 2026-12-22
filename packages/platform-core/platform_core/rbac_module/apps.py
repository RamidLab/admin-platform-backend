from django.apps import AppConfig


class RBACConfig(AppConfig):
    """权限模块配置：角色、权限、菜单管理，信号自动注册。"""

    default_auto_field = "django.db.models.BigAutoField"
    name = "platform_core.rbac_module"
    verbose_name = "权限模块"

    def ready(self):
        import platform_core.rbac_module.signals  # noqa: F401 — 信号注册（import 即生效）
