"""RBAC 模块测试：权限码"""

from django.core.cache import caches

from apps.tests.base import ApiTestCase
from apps.tests.factories import (
    PermissionFactory,
    RoleFactory,
    RolePermissionFactory,
    SuperUserFactory,
    UserFactory,
)
from platform_core.rbac_module.models import DataScopeChoices, UserRole


class TestUserPermissions(ApiTestCase):
    """权限查询测试：自己的权限 / 空权限 / 继承 / 禁用角色过滤。"""

    def setUp(self):
        # 权限缓存按用户 pk 存放，而 TestCase 回滚会让相邻用例复用同一个 pk：
        # 不清缓存就会读到上一位用户的权限快照（与 DB 回滚无关）。
        super().setUp()
        caches["user_permissions"].clear()

    def test_get_own_permissions(self):
        user = SuperUserFactory()
        role = RoleFactory()
        perm = PermissionFactory(code="AC_RD01")
        RolePermissionFactory(role=role, permission=perm, data_scope=DataScopeChoices.ALL.value)
        UserRole.objects.create(user_info=user.info, role=role)

        resp = self.auth_client(user).get("/api/rbac/codes")
        assert resp.status_code == 200
        assert "AC_RD01" in resp.data["data"]
        assert resp.data["data"]["AC_RD01"]["data_scope"] == "ALL"

    def test_no_permissions_empty(self):
        user = SuperUserFactory()
        resp = self.auth_client(user).get("/api/rbac/codes")
        assert resp.status_code == 200

    def test_inherited_permissions(self):
        """子角色继承父角色权限"""
        user = SuperUserFactory()
        parent = RoleFactory(code="PARENT")
        child = RoleFactory(code="CHILD")
        child.parents.add(parent)

        perm = PermissionFactory(code="AC_INHERIT")
        RolePermissionFactory(role=parent, permission=perm, data_scope=DataScopeChoices.OWN.value)
        UserRole.objects.create(user_info=user.info, role=child)

        resp = self.auth_client(user).get("/api/rbac/codes")
        assert "AC_INHERIT" in resp.data["data"]

    def test_inactive_role_no_permissions(self):
        """禁用角色不给权限"""
        user = SuperUserFactory()
        role = RoleFactory(is_active=False)
        perm = PermissionFactory(code="AC_GHOST")
        RolePermissionFactory(role=role, permission=perm)
        UserRole.objects.create(user_info=user.info, role=role)

        resp = self.auth_client(user).get("/api/rbac/codes")
        # 禁用角色不返回权限
        assert "AC_GHOST" not in resp.data["data"]


class TestAdminPermissions(ApiTestCase):
    """管理端权限码测试：全部列表 / 非 staff 拒绝。"""

    def test_list_all_permissions(self):
        PermissionFactory(code="AC_A01")
        PermissionFactory(code="AC_A02")
        admin = SuperUserFactory()
        resp = self.auth_client(admin).get("/api/rbac/admin/codes")
        assert resp.status_code == 200
        codes = [p["code"] for p in resp.data["data"]]
        assert "AC_A01" in codes
        assert "AC_A02" in codes

    def test_non_staff_denied(self):
        user = UserFactory()
        resp = self.auth_client(user).get("/api/rbac/admin/codes")
        assert resp.status_code == 403
