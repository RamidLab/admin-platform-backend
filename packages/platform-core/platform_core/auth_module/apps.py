from django.apps import AppConfig


class AuthConfig(AppConfig):
    """认证模块配置：本地账号 + 可选域账号（LDAP）登录、JWT 签发、设备管理。"""

    default_auto_field = "django.db.models.BigAutoField"
    name = "platform_core.auth_module"
    verbose_name = "认证模块"
