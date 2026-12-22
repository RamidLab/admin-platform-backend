"""多租户后端能力回归：租户管理、租户登录、边界隔离与审计归属。"""

from rest_framework.test import APIClient

from apps.tests.base import ApiTestCase
from apps.tests.factories import StaffUserFactory, UserFactory
from platform_core.rbac_module.models import AuditLog, Role, UserRole
from platform_core.tenant_module.models import PLATFORM_TENANT_ID, Tenant
from platform_core.user_module.models import UserInfo


class TenantAdminApiTest(ApiTestCase):
    def setUp(self):
        super().setUp()
        self.admin = StaffUserFactory()
        self.client = self.auth_client(self.admin)

    def _create_tenant(self, code="ACME", admin="acme_admin"):
        resp = self.client.post(
            "/api/tenant/admin",
            {
                "code": code,
                "name": f"{code} 合作方",
                "admin": admin,
                "password": "Partner@123",
            },
            format="json",
        )
        assert resp.status_code == 200, resp.data
        return Tenant.objects.get(code=code), resp

    def _login(self, username, password, tenant_code=""):
        client = APIClient()
        resp = client.post(
            "/api/auth/login",
            {"username": username, "password": password, "tenantCode": tenant_code},
            format="json",
        )
        return client, resp

    def test_platform_tenant_seeded(self):
        platform = Tenant.objects.get(pk=PLATFORM_TENANT_ID)
        assert platform.code == "PLATFORM"

    def test_create_tenant_and_login_scoped(self):
        tenant, resp = self._create_tenant()
        assert resp.data["data"]["role"] == "TENANT_ADMIN"
        admin_user = UserInfo.objects.get(user__username="acme_admin")
        assert admin_user.tenant_id == tenant.pk
        assert UserRole.objects.filter(
            user_info=admin_user, role__code="TENANT_ADMIN", tenant=tenant
        ).exists()

        client, login_resp = self._login("acme_admin", "Partner@123", "ACME")
        assert login_resp.status_code == 200, login_resp.data
        token = login_resp.data["data"]["accessToken"]
        from platform_core.auth_module.tokens import AccessTokenWithRoles

        assert AccessTokenWithRoles(token)["tenant_id"] == tenant.pk

        client.credentials(HTTP_AUTHORIZATION=f"Bearer {token}")
        # 租户管理员只能看到本租户账号
        list_resp = client.get("/api/user/admin/list")
        assert list_resp.status_code == 200
        usernames = [row["username"] for row in list_resp.data["data"]]
        assert usernames == ["acme_admin"]

        # 平台专用端点对租户不可见（404）
        assert client.get("/api/tenant/admin").status_code == 404

        # 租户管理员可在本租户内新建账号
        create_resp = client.post(
            "/api/user/admin/local",
            {"username": "acme_member", "password": "Member@123"},
            format="json",
        )
        assert create_resp.status_code == 200, create_resp.data
        member = UserInfo.objects.get(user__username="acme_member")
        assert member.tenant_id == tenant.pk
        assert UserRole.objects.filter(
            user_info=member, role__code="TENANT_ADMIN", tenant=tenant
        ).exists()

    def test_duplicate_username_allowed_across_tenants(self):
        self._create_tenant("ACME", "admin")
        self._create_tenant("BETA", "admin")
        assert UserInfo.objects.filter(user__username="admin").count() == 2

    def test_disabled_tenant_cannot_login(self):
        tenant, _ = self._create_tenant()
        resp = self.client.delete(f"/api/tenant/admin/{tenant.pk}")
        assert resp.status_code == 200, resp.data
        tenant.refresh_from_db()
        assert tenant.status == 2
        _, login_resp = self._login("acme_admin", "Partner@123", "ACME")
        assert login_resp.status_code == 401

    def test_platform_only_endpoints_hidden_from_tenant(self):
        tenant, _ = self._create_tenant()
        client, login_resp = self._login("acme_admin", "Partner@123", "ACME")
        token = login_resp.data["data"]["accessToken"]
        client.credentials(HTTP_AUTHORIZATION=f"Bearer {token}")
        assert client.get("/api/rbac/admin/audit-logs").status_code == 200
        assert client.get("/api/tenant/admin").status_code == 404
        # 权限码写操作平台保留
        resp = client.post(
            "/api/rbac/admin/codes", {"code": "AC_999999", "name": "非法"}, format="json"
        )
        assert resp.status_code == 403

    def test_role_scope_and_audit_tenant(self):
        tenant, _ = self._create_tenant()
        client, login_resp = self._login("acme_admin", "Partner@123", "ACME")
        token = login_resp.data["data"]["accessToken"]
        client.credentials(HTTP_AUTHORIZATION=f"Bearer {token}")

        resp = client.post(
            "/api/rbac/admin/roles",
            {"code": "ANALYST", "name": "分析师", "parent_ids": []},
            format="json",
        )
        assert resp.status_code == 200, resp.data
        role = Role.objects.get(code="ANALYST")
        assert role.tenant_id == tenant.pk

        # 平台角色列表不包含租户自建角色
        platform_roles = self.client.get("/api/rbac/admin/roles").data["data"]
        assert all(item["code"] != "ANALYST" for item in platform_roles)
        # 平台不能修改租户角色
        denied = self.client.put(
            f"/api/rbac/admin/roles/{role.pk}",
            {"code": "ANALYST", "name": "被改名", "parent_ids": []},
            format="json",
        )
        assert denied.status_code in (403, 404)
        assert AuditLog.objects.filter(action=2, tenant=tenant).exists()

    def test_refresh_keeps_tenant_id_claim(self):
        tenant, _ = self._create_tenant()
        client = APIClient()
        login = client.post(
            "/api/auth/login",
            {"username": "acme_admin", "password": "Partner@123", "tenantCode": "ACME"},
            format="json",
        )
        assert login.status_code == 200, login.data
        access = login.data["data"]["accessToken"]
        client.credentials(HTTP_AUTHORIZATION=f"Bearer {access}")
        refreshed = client.post("/api/auth/refresh")
        assert refreshed.status_code == 200, refreshed.data
        from platform_core.auth_module.tokens import AccessTokenWithRoles

        token = AccessTokenWithRoles(refreshed.data["data"]["accessToken"])
        assert token["tenant_id"] == tenant.pk

    def test_platform_user_list_tenant_filter(self):
        tenant, _ = self._create_tenant()
        resp = self.client.get(f"/api/user/admin/list?tenant_id={tenant.pk}")
        assert resp.status_code == 200
        assert [row["username"] for row in resp.data["data"]] == ["acme_admin"]
        # 平台用户仍可见（无租户过滤）
        UserFactory(username="platform_user")
        all_resp = self.client.get("/api/user/admin/list")
        assert len(all_resp.data["data"]) >= 2
