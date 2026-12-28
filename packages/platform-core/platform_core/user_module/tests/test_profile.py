"""用户模块测试：个人资料"""

from apps.tests.base import ApiTestCase
from apps.tests.factories import SuperUserFactory


class TestUserProfile(ApiTestCase):
    """个人资料测试：获取 / 修改 / 未认证拒绝。"""

    def test_get_own_profile(self):
        user = SuperUserFactory()
        client = self.auth_client(user)
        resp = client.get("/api/user/info")
        assert resp.status_code == 200
        data = resp.data["data"]
        assert data["username"] == user.username
        assert "realName" in data
        assert "roles" in data

    def test_get_profile_unauthorized(self):
        resp = self.client.get("/api/user/info")
        assert resp.status_code == 401

    def test_update_profile(self):
        user = SuperUserFactory()
        client = self.auth_client(user)
        resp = client.put(
            "/api/user/info",
            {"first_name": "三", "last_name": "三", "mobile": "13800138000", "gender": 1},
            format="json",
        )
        assert resp.status_code == 200

        resp = client.get("/api/user/info")
        assert resp.data["data"]["realName"] == "三三"

    def test_update_profile_empty_body(self):
        user = SuperUserFactory()
        client = self.auth_client(user)
        resp = client.put("/api/user/info", {}, format="json")
        assert resp.status_code == 200


class TestProfileTenantFields(ApiTestCase):
    """个人资料携带租户名称/编码：前端左上角 Logo 与头像弹窗租户标识的数据来源。"""

    def test_external_tenant_fields(self):
        from platform_core.tenant_module.models import Tenant

        tenant = Tenant.objects.create(code="ACME", name="acme capital")
        user = SuperUserFactory()
        user.info.tenant = tenant
        user.info.save(update_fields=["tenant"])

        resp = self.auth_client(user).get("/api/user/info")
        assert resp.status_code == 200
        data = resp.data["data"]
        assert data["tenantId"] == tenant.pk
        assert data["tenantName"] == "acme capital"
        assert data["tenantCode"] == "ACME"
        assert data["isPlatformTenant"] is False

    def test_platform_tenant_fields(self):
        from platform_core.tenant_module.models import Tenant

        tenant = Tenant.objects.get(pk=0)
        user = SuperUserFactory()
        user.info.tenant = tenant
        user.info.save(update_fields=["tenant"])

        resp = self.auth_client(user).get("/api/user/info")
        assert resp.status_code == 200
        data = resp.data["data"]
        assert data["tenantId"] == 0
        assert data["tenantName"] == "平台方（自有）"
        assert data["tenantCode"] == "PLATFORM"
        assert data["isPlatformTenant"] is True
