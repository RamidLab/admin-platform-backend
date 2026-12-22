"""初始化本地创世管理员 — 不依赖 LDAP 的超级管理员账户。

数据来源：config/.config.json5 的 SpecialUser.LOCAL_FOUNDER_ADMIN
（支持单个对象或对象列表，格式：{"username": "...", "password": "..."}）。
零配置首次启动（还没有 .config.json5）时用 --username/--password 直接建号。
用法：
    uv run python manage.py init_local_admin                   # 幂等创建/修复
    uv run python manage.py init_local_admin --username admin --password '<PASSWORD>'
    uv run python manage.py init_local_admin --reset-password  # 已存在时按配置重置密码（紧急找回）
"""

from typing import cast

from django.conf import settings
from django.contrib.auth import get_user_model
from django.contrib.auth.models import AbstractUser
from django.core.management.base import BaseCommand

from platform_core.rbac_module.models import Role, UserRole
from platform_core.user_module.models import AuthSourceChoices, UserInfo

# get_user_model() 返回类型为 AbstractBaseUser（无 is_staff/is_superuser），
# 实际用户模型是 Django 默认 AbstractUser，cast 以消除类型提示告警
User: type[AbstractUser] = cast(type[AbstractUser], get_user_model())


def _iter_founders(config_value):
    """把 LOCAL_FOUNDER_ADMIN 配置（单个 dict 或 dict 列表）规整为可迭代 dict。"""
    if isinstance(config_value, dict):
        yield config_value
    elif isinstance(config_value, list):
        for item in config_value:
            if isinstance(item, dict):
                yield item


class Command(BaseCommand):
    help = "初始化本地创世管理员（不依赖 LDAP，来自 SpecialUser.LOCAL_FOUNDER_ADMIN）"

    def add_arguments(self, parser):
        parser.add_argument(
            "--reset-password",
            action="store_true",
            help="用户已存在时仍按配置重置密码（紧急找回场景）",
        )
        parser.add_argument("--username", help="直接指定账户名（零配置首次启动时不走配置文件）")
        parser.add_argument("--password", help="配合 --username 使用的初始密码")

    def handle(self, *args, **options):
        reset_password = options["reset_password"]
        if options["username"]:
            founders = [{"username": options["username"], "password": options["password"]}]
        else:
            founders = list(_iter_founders(getattr(settings, "LOCAL_FOUNDER_ADMIN", None)))
        if not founders:
            self.stdout.write(
                self.style.WARNING(
                    "未配置 SpecialUser.LOCAL_FOUNDER_ADMIN，跳过。"
                    "零配置启动可直接建号：init_local_admin --username admin --password '<PASSWORD>'"
                )
            )
            return

        # 需先有 SUPER_ADMIN 角色（信号 create_user_info 依赖），否则提前退出
        super_admin_role = Role.objects.filter(code="SUPER_ADMIN").first()
        if super_admin_role is None:
            self.stdout.write(self.style.WARNING("SUPER_ADMIN 角色不存在，请先执行 init_roles"))
            return

        created_count = 0
        for item in founders:
            username = (item.get("username") or "").strip()
            password = item.get("password") or ""
            if not username or not password:
                self.stdout.write(self.style.WARNING(f"跳过空配置: {item}"))
                continue

            user, created = User.objects.get_or_create(
                username=username,
                defaults={"is_active": True, "is_staff": True, "is_superuser": True},
            )
            if created:
                user.set_password(password)
                user.is_active = True
                user.is_staff = True
                user.is_superuser = True
                user.save()
                self.stdout.write(self.style.SUCCESS(f"创建本地创世管理员: {username}"))
            else:
                # 幂等修复标志位；密码仅在 --reset-password 时重置（不覆盖管理员改过的密码）
                changed = False
                if not user.is_superuser:
                    user.is_superuser = True
                    changed = True
                if not user.is_staff:
                    user.is_staff = True
                    changed = True
                if not user.is_active:
                    user.is_active = True
                    changed = True
                if reset_password:
                    user.set_password(password)
                    changed = True
                if changed:
                    user.save()
                self.stdout.write(self.style.SUCCESS(f"本地创世管理员已存在: {username}"))

            # UserInfo 标记 auth_source=LOCAL（新用户由信号自动创建）
            info, _ = UserInfo.objects.get_or_create(user=user)
            if info.auth_source != AuthSourceChoices.LOCAL.value:
                info.auth_source = AuthSourceChoices.LOCAL.value
                info.save()

            # 确保 SUPER_ADMIN 角色
            UserRole.objects.get_or_create(user_info=info, role=super_admin_role)

            created_count += 1

        self.stdout.write(
            self.style.SUCCESS(f"本地创世管理员初始化完成，共处理 {created_count} 个账户")
        )
