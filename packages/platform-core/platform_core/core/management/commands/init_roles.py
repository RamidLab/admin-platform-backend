from django.core.management.base import BaseCommand

from platform_core.rbac_module.models import Role, RoleTypeChoices


class Command(BaseCommand):
    """初始化 8 个默认角色（SUPER_ADMIN / ADMIN / DEPT_MANAGER / USER / GUEST / AUDITOR / EXTERNAL / DATA_REVIEWER）。

    使用 get_or_create，多次运行不会重复创建。
    """

    help = "初始化默认角色"

    def handle(self, *args, **options):
        self.stdout.write("初始化角色数据")
        default_roles = [
            {
                "code": "SUPER_ADMIN",
                "name": "超級管理员",
                "role_type": RoleTypeChoices.SYSTEM.value,
                "is_default": False,
                "description": "",
            },
            {
                "code": "ADMIN",
                "name": "管理员",
                "role_type": RoleTypeChoices.SYSTEM.value,
                "is_default": False,
                "description": "",
            },
            {
                "code": "DEPT_MANAGER",
                "name": "部门经理",
                "role_type": RoleTypeChoices.CORE.value,
                "is_default": False,
                "description": "",
            },
            {
                "code": "USER",
                "name": "用户",
                "is_default": True,
                "role_type": RoleTypeChoices.BUSINESS.value,
                "description": "",
            },
            {
                "code": "GUEST",
                "name": "访客",
                "role_type": RoleTypeChoices.CUSTOM.value,
                "is_default": False,
                "description": "",
            },
            {
                "code": "AUDITOR",
                "name": "审计员",
                "role_type": RoleTypeChoices.SYSTEM.value,
                "is_default": False,
                "description": "查看所有操作日志的权限，安全审计",
            },
            {
                "code": "EXTERNAL",
                "name": "外部人员",
                "role_type": RoleTypeChoices.CUSTOM.value,
                "is_default": False,
                "description": "外来人员默认角色：默认仅本人数据，可查阅范围由管理员按需分配",
            },
            {
                "code": "TENANT_ADMIN",
                "name": "租户管理员",
                "role_type": RoleTypeChoices.BUSINESS.value,
                "is_default": False,
                "description": "外部租户管理员：管理本租户内用户与角色，不含平台治理权限",
            },
            {
                "code": "DATA_REVIEWER",
                "name": "数据审核员",
                "role_type": RoleTypeChoices.CUSTOM.value,
                "is_default": False,
                "description": "专职数据审核：审核平台数据发布（创建者本人亦可审核自己的数据）",
            },
        ]

        created_count = 0
        for role_data in default_roles:
            role, created = Role.objects.get_or_create(
                code=role_data["code"],
                defaults={
                    "name": role_data["name"],
                    "role_type": role_data["role_type"],
                    "is_default": role_data["is_default"],
                    "description": role_data["description"],
                },
            )
            if created:
                created_count += 1
                self.stdout.write(f"创建角色: {role.name}")

        self.stdout.write(f"角色初始化完成，共创建 {created_count} 个角色")
