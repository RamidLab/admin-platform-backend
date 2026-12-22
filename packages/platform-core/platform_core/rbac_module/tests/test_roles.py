"""RBAC 模块测试：角色管理"""

from apps.tests.base import ApiTestCase
from apps.tests.factories import (
    PermissionFactory,
    RoleFactory,
    SuperUserFactory,
    UserFactory,
)
from platform_core.rbac_module.models import DataScopeChoices, Role, RoleTypeChoices, UserRole


class TestRoleCRUD(ApiTestCase):
    """角色管理测试：CRUD / 重复 / 父子关系 / 权限分配 / 非 staff 拒绝。"""

    def setUp(self):
        super().setUp()
        self.admin = SuperUserFactory()
        self.client = self.auth_client(self.admin)

    # ── 列表 ──

    def test_list_empty(self):
        # 种子角色不算，查询新创建的
        Role.objects.filter(role_type=RoleTypeChoices.BUSINESS.value).delete()
        resp = self.client.get("/api/rbac/admin/roles")
        assert resp.status_code == 200

    def test_list_with_data(self):
        RoleFactory(code="ANALYST", name="分析师")
        RoleFactory(code="TRADER", name="交易员")
        resp = self.client.get("/api/rbac/admin/roles")
        codes = [r["code"] for r in resp.data["data"]]
        assert "ANALYST" in codes
        assert "TRADER" in codes

    # ── 创建 ──

    def test_create_role(self):
        resp = self.client.post(
            "/api/rbac/admin/roles",
            {"code": "INTERN", "name": "实习生", "parent_ids": []},
            format="json",
        )
        assert resp.status_code == 200
        assert resp.data["data"]["code"] == "INTERN"

    def test_create_duplicate_code(self):
        RoleFactory(code="DUP")
        resp = self.client.post(
            "/api/rbac/admin/roles",
            {"code": "DUP", "name": "重复", "parent_ids": []},
            format="json",
        )
        assert resp.status_code != 200

    def test_create_with_parent(self):
        parent = RoleFactory(code="PARENT", name="父角色")
        resp = self.client.post(
            "/api/rbac/admin/roles",
            {"code": "CHILD", "name": "子角色", "parent_ids": [parent.id]},
            format="json",
        )
        assert resp.status_code == 200
        child = Role.objects.get(code="CHILD")
        assert parent in child.parents.all()

    def test_create_with_permissions(self):
        perm = PermissionFactory(code="AC_PERM01")
        resp = self.client.post(
            "/api/rbac/admin/roles",
            {
                "code": "WITH_PERM",
                "name": "带权限角色",
                "parent_ids": [],
                "permissions": [
                    {"permission_id": perm.id, "data_scope": DataScopeChoices.OWN.value}
                ],
            },
            format="json",
        )
        assert resp.status_code == 200

    # ── 更新 ──

    def test_update_role(self):
        role = RoleFactory(code="OLD", name="old")
        resp = self.client.put(
            f"/api/rbac/admin/roles/{role.id}",
            {"code": "NEW", "name": "new name", "parent_ids": []},
            format="json",
        )
        assert resp.status_code == 200

    # ── 删除 ──

    def test_delete_role(self):
        role = RoleFactory()
        resp = self.client.delete(f"/api/rbac/admin/roles/{role.id}")
        assert resp.status_code == 200

    def test_delete_role_with_users(self):
        role = RoleFactory()
        user = UserFactory()
        UserRole.objects.create(user_info=user.info, role=role)
        resp = self.client.delete(f"/api/rbac/admin/roles/{role.id}")
        # 应成功（CASCADE 会删除关联），或返回错误
        assert resp.status_code == 200

    # ── 非激活 ──

    def test_inactive_role_in_admin_list(self):
        RoleFactory(is_active=False)
        resp = self.client.get("/api/rbac/admin/roles")
        assert resp.status_code == 200

    # ── 权限 ──

    def test_non_staff_denied(self):
        user = UserFactory()
        client = self.auth_client(user)
        resp = client.get("/api/rbac/admin/roles")
        assert resp.status_code == 403
