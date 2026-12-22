from django.conf import settings
from django.core.management.base import BaseCommand

from platform_core.rbac_module.models import (
    PermCategoryChoices,
    Permission,
    PermScopeTypeChoices,
    PermTypeChoices,
)
from utils.view_scanner import iter_base_views


def _enum_value(choices_class, value):
    """Convert string/enum/int value to its integer value for DB storage."""
    if value is None:
        return None
    if isinstance(value, int):
        return value
    if hasattr(value, "value"):
        return value.value
    for choice in choices_class:
        if choice.name == value or choice.label == value:
            return choice.value
    return value


class Command(BaseCommand):
    """自动扫描所有 BaseViewMixin 子类，生成对应权限码。

    权限码结构：{prefix}{module_code}{submodule_code}{action_code}，如 AC_101001。
    每个视图的 GET 默认生成 list(01) 和 retrieve(02) 两个权限码。
    """

    help = "初始化权限"

    permission_prefix = settings.PERMISSION_CONFIG["permission_prefix"]
    actions = settings.PERMISSION_CONFIG["actions"]

    method_map = {
        "POST": "create",
        "PUT": "update",
        "PATCH": "partial_update",
        "DELETE": "destroy",
    }

    actions_name = {
        "menu": "菜单",
        "list": "列表",
        "retrieve": "检索/详情",
        "create": "创建",
        "update": "更新",
        "partial_update": "部分更新",
        "destroy": "删除",
    }

    created_count = 0

    def create_perm(
        self,
        module_code,
        module_name,
        submodule_code,
        submodule_name,
        action,
        perm_type,
        scope_type,
        category,
        description=None,
    ):
        action_code = self.actions[action]
        action_name = self.actions_name[action]
        perm_code = f"{self.permission_prefix}{module_code}{submodule_code}{action_code}"
        perm_name = f"{module_name}{'_' + submodule_name if submodule_name else ''}_{action_name}"

        permission, created = Permission.objects.get_or_create(
            code=perm_code,
            defaults={
                "name": perm_name,
                "perm_type": _enum_value(PermTypeChoices, perm_type),
                "scope_type": _enum_value(PermScopeTypeChoices, scope_type)
                if scope_type
                else PermScopeTypeChoices.GLOBAL.value,
                "category": _enum_value(PermCategoryChoices, category)
                if category
                else PermCategoryChoices.SYSTEM_CFG.value,
                "is_system": True,
                "description": description,
            },
        )

        if created:
            self.created_count += 1
            self.stdout.write(f"创建权限: {permission.name}")

    def create_super_perm(self, description=None):
        permission, created = Permission.objects.get_or_create(
            code="AC_000000",
            defaults={
                "name": "超级管理员",
                "perm_type": PermTypeChoices.SYSTEM.value,
                "scope_type": PermScopeTypeChoices.GLOBAL.value,
                "category": PermCategoryChoices.SYSTEM_CFG.value,
                "is_system": True,
                "description": description,
            },
        )

        if created:
            self.created_count += 1
            self.stdout.write(f"创建权限: {permission.name}")

    def handle(self, *args, **options):
        self.stdout.write("初始化/更新权限数据")
        scanned = 0
        self.create_super_perm()

        for app_config, obj in iter_base_views():
            module_code = getattr(obj, "module_code", None)
            module_name = getattr(obj, "module_name", None)
            submodule_code = getattr(obj, "submodule_code", None)
            submodule_name = getattr(obj, "submodule_name", None)
            description = getattr(obj, "description", None)
            perm_type = getattr(obj, "perm_type", "ACTION")
            scope_type = getattr(obj, "scope_type", None)
            category = getattr(obj, "category", None)
            function_list = [
                n for n, v in obj.__dict__.items() if not n.startswith("_") and callable(v)
            ]
            if not module_code:
                continue

            self.create_perm(
                module_code,
                module_name or app_config.verbose_name or app_config.name,
                submodule_code or "00",
                submodule_name,
                "menu",
                "UI",
                scope_type,
                category,
                description,
            )

            scanned += 1  # 用于最后输出统计

            for item in function_list:
                if item.upper() == "GET":
                    if scope_type == "PERSONAL":
                        self.create_perm(
                            module_code,
                            module_name or app_config.verbose_name or app_config.name,
                            submodule_code,
                            submodule_name or obj.__name__,
                            "retrieve",
                            perm_type,
                            scope_type,
                            category,
                            description,
                        )
                    else:
                        for _item in ["list", "retrieve"]:
                            self.create_perm(
                                module_code,
                                module_name or app_config.verbose_name or app_config.name,
                                submodule_code,
                                submodule_name or obj.__name__,
                                _item,
                                perm_type,
                                scope_type,
                                category,
                                description,
                            )
                elif item.upper() in self.method_map or item in self.actions:
                    self.create_perm(
                        module_code,
                        module_name or app_config.verbose_name or app_config.name,
                        submodule_code,
                        submodule_name or obj.__name__,
                        self.method_map.get(item.upper(), item),
                        perm_type,
                        scope_type,
                        category,
                        description,
                    )
                else:
                    continue

        self.stdout.write(
            f"权限初始化/更新完成，扫描 {scanned} 个视图，共创建 {self.created_count} 个权限"
        )
