"""管理端系统接口回归：角色 / 权限 / 数据范围模板 / 操作审计。"""

from apps.tests.base import ApiTestCase
from apps.tests.factories import PermissionFactory, RoleFactory, StaffUserFactory
from platform_core.rbac_module.models import (
    AuditActionChoices,
    AuditLog,
    DataScopeTemplate,
    Permission,
    RolePermission,
)


class AdminSystemApiTest(ApiTestCase):
    def setUp(self):
        super().setUp()
        self.admin = StaffUserFactory()
        self.client = self.auth_client(self.admin)
        self.perm = PermissionFactory(code="AC_991001", name="示例权限")

    def test_audit_logs_endpoint_returns_paginated_items(self):
        # 先通过真实写接口产生一条审计
        resp = self.client.post(
            "/api/rbac/admin/roles",
            {"code": "AUDIT_ROLE", "name": "审计角色", "parent_ids": []},
            format="json",
        )
        assert resp.status_code == 200, resp.data
        logs = self.client.get("/api/rbac/admin/audit-logs")
        assert logs.status_code == 200, logs.data
        data = logs.data["data"]
        assert set(data.keys()) >= {"items", "pagination"}
        assert any(item["operation"] == "create" for item in data["items"])
        # 按类别筛选
        filtered = self.client.get(
            f"/api/rbac/admin/audit-logs?action={AuditActionChoices.ROLE.value}"
        )
        assert filtered.status_code == 200
        assert all(
            item["action"] == AuditActionChoices.ROLE.value
            for item in filtered.data["data"]["items"]
        )
        assert AuditLog.objects.filter(tenant_id=0).exists()

    def test_scope_template_crud(self):
        resp = self.client.post(
            "/api/rbac/admin/scope-templates",
            {
                "code": "TPL_READ",
                "name": "只读模板",
                "description": "模板说明",
                "items": [
                    {
                        "permission_id": self.perm.id,
                        "data_scope": 2,
                        "scope_entries": [],
                    }
                ],
            },
            format="json",
        )
        assert resp.status_code == 200, resp.data
        tpl_id = resp.data["data"]["id"]
        assert DataScopeTemplate.objects.filter(pk=tpl_id, tenant_id=0).exists()

        listed = self.client.get("/api/rbac/admin/scope-templates")
        assert listed.status_code == 200
        assert any(row["code"] == "TPL_READ" for row in listed.data["data"])

        detail = self.client.get(f"/api/rbac/admin/scope-templates/{tpl_id}")
        assert detail.status_code == 200
        assert detail.data["data"]["items"][0]["permission_id"] == self.perm.id

        updated = self.client.patch(
            f"/api/rbac/admin/scope-templates/{tpl_id}",
            {"name": "只读模板（改）", "items": []},
            format="json",
        )
        assert updated.status_code == 200, updated.data
        assert updated.data["data"]["name"] == "只读模板（改）"

        deleted = self.client.delete(f"/api/rbac/admin/scope-templates/{tpl_id}")
        assert deleted.status_code == 200
        assert not DataScopeTemplate.objects.filter(pk=tpl_id).exists()

    def test_role_permission_assign_and_read(self):
        role = RoleFactory(code="PERM_ROLE", name="权限角色")
        put_resp = self.client.put(
            f"/api/rbac/admin/roles/{role.id}/permissions",
            {
                "permissions": [
                    {
                        "permission_id": self.perm.id,
                        "data_scope": 2,
                        "scope_entries": [],
                    }
                ]
            },
            format="json",
        )
        assert put_resp.status_code == 200, put_resp.data
        assert RolePermission.objects.filter(role=role, permission=self.perm).exists()

        get_resp = self.client.get(f"/api/rbac/admin/roles/{role.id}/permissions")
        assert get_resp.status_code == 200
        rows = get_resp.data["data"]["permissions"]
        assert len(rows) == 1
        assert rows[0]["permission"]["id"] == self.perm.id

    def test_permission_code_list_update_and_delete(self):
        listed = self.client.get("/api/rbac/admin/codes")
        assert listed.status_code == 200
        assert any(row["code"] == self.perm.code for row in listed.data["data"])

        created = self.client.post(
            "/api/rbac/admin/codes",
            {"code": "AC_992001", "name": "自定义权限", "description": "说明"},
            format="json",
        )
        assert created.status_code == 200, created.data
        pid = created.data["data"]["id"]

        patched = self.client.patch(
            f"/api/rbac/admin/codes/{pid}",
            {"name": "自定义权限（改）", "is_active": False},
            format="json",
        )
        assert patched.status_code == 200, patched.data
        assert patched.data["data"]["is_active"] is False

        deleted = self.client.delete(f"/api/rbac/admin/codes/{pid}")
        assert deleted.status_code == 200
        assert not Permission.objects.filter(pk=pid).exists()

    def test_system_pages_get_endpoints_200(self):
        for url in (
            "/api/rbac/admin/roles",
            "/api/rbac/admin/codes",
            "/api/rbac/admin/scope-templates",
            "/api/rbac/admin/audit-logs",
            "/api/user/admin/list?page=1&page_size=20",
            "/api/user/admin/departments",
        ):
            resp = self.client.get(url)
            assert resp.status_code == 200, (url, getattr(resp, "data", None))

    def test_non_staff_denied_on_system_endpoints(self):
        from apps.tests.factories import UserFactory

        client = self.auth_client(UserFactory())
        for url in (
            "/api/rbac/admin/audit-logs",
            "/api/rbac/admin/scope-templates",
            "/api/user/admin/list?page=1&page_size=20",
        ):
            assert client.get(url).status_code == 403, url
