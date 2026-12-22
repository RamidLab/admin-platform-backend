"""从已注册的 MCP 服务获取权限码清单并入库（proxy：HTTP /permissions）。"""

from django.conf import settings
from django.core.management.base import BaseCommand

from platform_core.rbac_module.models import (
    DataScopeChoices,
    Permission,
    PermTypeChoices,
    Role,
    RolePermission,
)
from utils.mcp_client import get_mcp_permissions


def _parse_code(code: str) -> tuple[str, str]:
    """从外部服务权限码提取 resource 和 action。XX_01{resource}{action} → ('01', '03')"""
    return code[5:7], code[7:9]


class Command(BaseCommand):
    """初始化所有已注册外部服务的权限码并分配给默认角色。

    遍历 settings.MCP_SERVICES（服务名 → {prefix, url}），对每个服务调用
    get_mcp_permissions() 自动发现权限码；权限码统一为 8 位 `XX_01{resource}{action}`
    形状，末两位动作码决定读写分级。注册表为空时本命令是 no-op。
    """

    help = "初始化 MCP 权限码并分配角色"

    def handle(self, *args, **options):
        services = getattr(settings, "MCP_SERVICES", {})
        if not services:
            self.stdout.write(self.style.WARNING("未注册任何 MCP 服务"))
            return

        for name, svc in services.items():
            self._sync_service(name, svc["prefix"])

    def _sync_service(self, name: str, prefix: str):
        self.stdout.write(f"初始化 MCP 权限码 [{name}]（前缀 {prefix}）...")

        perms = get_mcp_permissions(name)
        if not perms:
            self.stdout.write(self.style.WARNING(f"未获取到 {name} 权限码，服务不可用？"))
            return

        result = [(p["code"], p["name"], PermTypeChoices.DATA.value) for p in perms]
        self.stdout.write(f"获取到 {len(result)} 个权限码")

        created = 0
        for code, perm_name, perm_type in result:
            # 权限名可能跨服务重名（两个服务都可能有「配置管理」），冲突时追加服务名区分
            if Permission.objects.filter(name=perm_name).exclude(code=code).exists():
                perm_name = f"{perm_name}（{name}）"
            _, c = Permission.objects.get_or_create(
                code=code,
                defaults={"name": perm_name, "perm_type": perm_type, "is_system": True},
            )
            if c:
                created += 1
                self.stdout.write(f"  创建权限: {code} ({perm_name})")

        self.stdout.write(f"权限码创建完成，新增 {created} 个")
        self.stdout.write("分配角色权限...")

        all_perms = list(Permission.objects.filter(code__startswith=prefix))
        read_perms = [p for p in all_perms if _parse_code(p.code)[1] in ("01", "02", "08")]
        readwrite_perms = [p for p in all_perms if _parse_code(p.code)[1] not in ("06", "07")]

        role_configs = {
            "SUPER_ADMIN": (all_perms, DataScopeChoices.ALL.value),
            "ADMIN": (readwrite_perms, DataScopeChoices.ALL.value),
            "USER": (read_perms, DataScopeChoices.OWN.value),
            "GUEST": (
                [p for p in read_perms if _parse_code(p.code)[0] in ("01", "02")],
                DataScopeChoices.OWN.value,
            ),
            "AUDITOR": (read_perms, DataScopeChoices.ALL.value),
        }

        assigned = 0
        for role_code, (role_perms, data_scope) in role_configs.items():
            role = Role.objects.get(code=role_code)
            for perm in role_perms:
                _, c = RolePermission.objects.get_or_create(
                    role=role,
                    permission=perm,
                    defaults={"data_scope": data_scope},
                )
                if c:
                    assigned += 1
                    self.stdout.write(f"  {role_code} ← {perm.code} ({data_scope})")

        self.stdout.write(f"[{name}] 角色权限分配完成，新增 {assigned} 个关联")
