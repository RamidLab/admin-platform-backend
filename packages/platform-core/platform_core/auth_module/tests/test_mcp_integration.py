"""MCP 通用接入层测试：auth validate 按注册表前缀下发 + init_mcp_permissions 降级。"""

from django.core.management import call_command
from django.test import override_settings

from apps.tests.base import ApiTestCase
from apps.tests.factories import RoleFactory, UserFactory
from platform_core.rbac_module.models import (
    DataScopeChoices,
    Permission,
    PermTypeChoices,
    RolePermission,
    UserRole,
)

# 注册表默认空（按环境变量登记），测试自行声明一个示例服务
_PRODUCT_REGISTRY = {"product": {"prefix": "SM_", "url": "http://127.0.0.1:8001"}}


class TestTokenValidateMCPPrefixes(ApiTestCase):
    """TokenValidateView 应下发命中注册表前缀的外部服务权限。"""

    def setUp(self):
        super().setUp()
        # validate 的结果有 60s 缓存，权限又走 user_permissions 别名按用户 pk 存放：
        # TestCase 回滚会让相邻用例复用同一个 pk，两个别名都要清，否则读到旧快照。
        from django.core.cache import cache, caches

        cache.clear()
        caches["user_permissions"].clear()

    @override_settings(MCP_SERVICES=_PRODUCT_REGISTRY)
    def test_validate_returns_service_prefixed_permissions(self):
        user = UserFactory()
        role = RoleFactory(code="SM_TEST_ROLE")
        perm = Permission.objects.create(
            code="SM_010101", name="商品列表", perm_type=PermTypeChoices.DATA.value, is_system=True
        )
        RolePermission.objects.create(
            role=role, permission=perm, data_scope=DataScopeChoices.OWN.value
        )
        UserRole.objects.create(user_info=user.info, role=role)

        client = self.auth_client(user)
        resp = client.get("/api/auth/validate")
        assert resp.status_code == 200
        perms = resp.data["data"]["permissions"]
        assert "SM_010101" in perms
        assert perms["SM_010101"]["data_scope"] == "OWN"

    def test_validate_returns_team_ids(self):
        """validate 应下发用户所属部门（团队）ID 列表（含下级部门树），供 MCP 服务端过滤。"""
        from apps.tests.factories import DepartmentFactory

        dept = DepartmentFactory()  # 部门 A
        child = DepartmentFactory(parent=dept)  # 部门 A-1
        user = UserFactory()
        user.info.department = dept
        user.info.save()

        client = self.auth_client(user)
        resp = client.get("/api/auth/validate")
        assert resp.status_code == 200
        team_ids = resp.data["data"]["team_ids"]
        assert set(team_ids) == {dept.pk, child.pk}

    def test_validate_team_ids_empty_without_department(self):
        user = UserFactory()  # 无部门
        client = self.auth_client(user)
        resp = client.get("/api/auth/validate")
        assert resp.status_code == 200
        assert resp.data["data"]["team_ids"] == []

    def test_validate_requires_auth(self):
        resp = self.client.get("/api/auth/validate")
        assert resp.status_code == 401


class TestInitMcpPermissions(ApiTestCase):
    """init_mcp_permissions 安全降级：注册表为空（模板默认）或服务不可达都不抛异常。"""

    def test_init_mcp_permissions_degrades(self):
        call_command("init_mcp_permissions", verbosity=0)
