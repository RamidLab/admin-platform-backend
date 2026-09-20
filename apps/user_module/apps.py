from django.apps import AppConfig


class UserConfig(AppConfig):
    """用户模块配置：用户扩展信息、部门管理、信号自动注册。"""

    default_auto_field = "django.db.models.BigAutoField"
    name = "apps.user_module"
    verbose_name = "用户模块"

    def ready(self):
        import apps.user_module.signals  # noqa: F401 — 信号注册（import 即生效）
