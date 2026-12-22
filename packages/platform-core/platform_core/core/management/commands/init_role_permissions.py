from django.core.management.base import BaseCommand

from platform_core.rbac_module.models import (
    DataScopeChoices,
    PermCategoryChoices,
    Permission,
    Role,
    RolePermission,
)


class Command(BaseCommand):
    """为默认角色分配预设权限码。

    通过权限的 category 和 action 后缀自动分级：
      - 所有角色：USER_MGMT 类权限（用户管理/个人信息）
      - ADMIN 额外：DEPT_MGMT + PERM_MGMT 类权限
      - 操作分级：action 00-02（菜单/列表/详情）→ 所有人；03-06 → ADMIN
    """

    help = "初始化角色默认权限"

    def handle(self, *args, **options):
        self.stdout.write("初始化角色数据")

        all_scope = DataScopeChoices.ALL.value
        own_scope = DataScopeChoices.OWN.value
        dept_scope = DataScopeChoices.DEPT.value

        def _action(code: str) -> str:
            return code[-2:] if len(code) >= 8 else ""

        all_perms = list(Permission.objects.filter(is_system=True).exclude(code="AC_000000"))
        read = [p for p in all_perms if _action(p.code) in ("00", "01", "02")]
        write = [p for p in all_perms if _action(p.code) in ("03", "04", "06")]

        # USER_MGMT → 所有角色（个人信息）
        cat_user = [p for p in read if p.category == PermCategoryChoices.USER_MGMT.value]
        # SYSTEM_CFG → 所有角色（认证/Token/CSRF 等基础设施）
        cat_sys = [p for p in read if p.category == PermCategoryChoices.SYSTEM_CFG.value]
        # ROLE_MGMT + PERM_MGMT + DEPT_MGMT → 管理角色
        cat_admin = [
            p
            for p in read
            if p.category
            in (
                PermCategoryChoices.ROLE_MGMT.value,
                PermCategoryChoices.PERM_MGMT.value,
                PermCategoryChoices.DEPT_MGMT.value,
            )
        ]
        # 所有读权限 + 写权限
        admin_all = read + write

        default_role_perm = {
            "SUPER_ADMIN": (Permission.objects.filter(code="AC_000000"), all_scope),
            "ADMIN": (admin_all, all_scope),
            "DEPT_MANAGER": (cat_user + cat_sys + cat_admin, dept_scope),
            "USER": (cat_user + cat_sys, own_scope),
            "GUEST": (cat_user + cat_sys, own_scope),
            "AUDITOR": ([p for p in cat_user + cat_sys if _action(p.code) == "02"], own_scope),
            # 外来人员：默认零业务权限，可查阅范围由管理员按需分配（data_scope 默认 OWN）
            "EXTERNAL": ([], own_scope),
            # 租户管理员：只带基础只读权限，平台治理能力由 platform_only 门与角色限制隔离
            "TENANT_ADMIN": ([], own_scope),
        }

        created_count = 0
        for role_code, (perms, data_scope) in default_role_perm.items():
            role, _ = Role.objects.get_or_create(code=role_code)
            perms_list = list(perms) if hasattr(perms, "count") else perms
            for perm in perms_list:
                _, c = RolePermission.objects.get_or_create(
                    role=role,
                    permission=perm,
                    defaults={"data_scope": data_scope},
                )
                if c:
                    created_count += 1
                    self.stdout.write(f"创建角色权限关联: {role_code} ← {perm.code} ({perm.name})")

        self.stdout.write(f"角色权限关联初始化完成，共创建 {created_count} 个关联")
