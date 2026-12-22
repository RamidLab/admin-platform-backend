"""AD 联动视图行为：默认关闭零影响、启用后写联动、失败如实上屏、外部租户不碰 AD。"""

from unittest.mock import patch

from django.contrib.auth import get_user_model
from django.test import override_settings
from rest_framework.test import APIClient

from apps.tests.base import ApiTestCase
from apps.tests.factories import DepartmentFactory, StaffUserFactory, UserFactory
from platform_core.auth_module.tokens import RefreshTokenWithRoles
from platform_core.tenant_module.creation import create_tenant
from platform_core.user_module import admp
from platform_core.user_module.models import AuthSourceChoices, UserInfo

User = get_user_model()


def _tenant_client(user):
    """模拟真实登录：签发的 access token 携带 tenant_id claim（基类 auth_client 不带）。"""
    token = RefreshTokenWithRoles.for_user(user)
    client = APIClient()
    client.credentials(HTTP_AUTHORIZATION=f"Bearer {token.access_token}")
    return client


ENABLED = {
    "enabled": True,
    "url": "http://admp.test:8080",
    "login_name": "admin",
    "password": "secret",
    "domain": "example.internal",
    "user_ou_dn": "OU=users,DC=example,DC=internal",
    "ou_root_dn": "DC=example,DC=internal",
    "user_template": "",
}


class AdConnectionViewTests(ApiTestCase):
    def setUp(self):
        super().setUp()
        self.admin = StaffUserFactory()
        self.client = self.auth_client(self.admin)

    @override_settings(ADMANAGER_PLUS={})
    def test_disabled_reports_not_enabled(self):
        resp = self.client.get("/api/user/admin/ad/connection")
        self.assertEqual(resp.status_code, 200)
        self.assertFalse(resp.data["data"]["enabled"])
        self.assertFalse(resp.data["data"]["ok"])
        self.assertIn("未启用", resp.data["data"]["message"])

    def test_tenant_admin_sees_not_supported_without_probe(self):
        create_tenant(code="COMPANY_X", name="公司X", admin="x_admin", password="P@ss1234")
        tenant_admin = User.objects.get(username="x_admin")
        client = _tenant_client(tenant_admin)
        with patch.object(admp, "test_connection", return_value=(False, "未启用")) as probe:
            resp = client.get("/api/user/admin/ad/connection")
        self.assertEqual(resp.status_code, 200)
        self.assertTrue(resp.data["data"]["tenant"])
        self.assertFalse(resp.data["data"]["enabled"])
        probe.assert_not_called()

    def test_ad_users_are_platform_only(self):
        create_tenant(code="COMPANY_X", name="公司X", admin="x_admin", password="P@ss1234")
        client = _tenant_client(User.objects.get(username="x_admin"))
        resp = client.get("/api/user/admin/ad/users")
        self.assertEqual(resp.status_code, 404)


class LocalAccountAdSyncTests(ApiTestCase):
    def setUp(self):
        super().setUp()
        self.admin = StaffUserFactory()
        self.client = self.auth_client(self.admin)

    def test_create_without_ad_config_reports_not_enabled(self):
        resp = self.client.post(
            "/api/user/admin/local",
            {"username": "ad_off_1", "password": "Ext@12345"},
            format="json",
        )
        self.assertEqual(resp.status_code, 200, resp.data)
        self.assertEqual(resp.data["message"], "本地账户创建成功")
        self.assertTrue(resp.data["ad_sync"]["ok"])
        self.assertIn("未启用", resp.data["ad_sync"]["message"])

    @override_settings(ADMANAGER_PLUS=ENABLED)
    def test_create_with_ad_failure_surfaces_message(self):
        with patch(
            "platform_core.user_module.views.admin_views.ad_create_user",
            return_value=admp.AdmpResult(False, "AD 写失败"),
        ) as create:
            resp = self.client.post(
                "/api/user/admin/local",
                {"username": "ad_on_1", "password": "Ext@12345"},
                format="json",
            )
        self.assertEqual(resp.status_code, 200, resp.data)
        self.assertIn("AD 同步失败", resp.data["message"])
        self.assertEqual(resp.data["ad_sync"], {"ok": False, "message": "AD 写失败"})
        create.assert_called_once()
        self.assertTrue(User.objects.filter(username="ad_on_1").exists())

    @override_settings(ADMANAGER_PLUS=ENABLED)
    def test_create_tenant_account_does_not_write_ad(self):
        tenant_id = create_tenant(
            code="COMPANY_Y", name="公司Y", admin="y_admin", password="P@ss1234"
        )["id"]
        with patch("platform_core.user_module.views.admin_views.ad_create_user") as create:
            resp = self.client.post(
                "/api/user/admin/local",
                {"username": "y_staff", "password": "Ext@12345", "tenant_id": tenant_id},
                format="json",
            )
        self.assertEqual(resp.status_code, 200, resp.data)
        self.assertEqual(resp.data["ad_sync"]["message"], "外部租户账号不同步 AD")
        create.assert_not_called()

    @override_settings(ADMANAGER_PLUS=ENABLED)
    def test_update_user_syncs_ad_and_clears_dn_cache_on_rename(self):
        target = UserFactory(username="rename_me")
        with (
            patch(
                "platform_core.user_module.views.admin_views.ad_update_user",
                return_value=admp.AdmpResult(True),
            ) as update_ad,
            patch("platform_core.user_module.views.admin_views.invalidate_user_dn_cache") as clear,
        ):
            resp = self.client.put(
                f"/api/user/admin/{target.pk}", {"nickname": "张三"}, format="json"
            )
        self.assertEqual(resp.status_code, 200, resp.data)
        self.assertEqual(resp.data["message"], "更新成功，AD 已同步")
        self.assertTrue(resp.data["ad_sync"]["ok"])
        update_ad.assert_called_once()
        clear.assert_called_once_with("rename_me")
        target.refresh_from_db()
        self.assertEqual((target.first_name, target.last_name), ("三", "张"))

    @override_settings(ADMANAGER_PLUS=ENABLED)
    def test_update_user_ad_failure_is_reported(self):
        target = UserFactory(username="keep_email")
        with patch(
            "platform_core.user_module.views.admin_views.ad_update_user",
            return_value=admp.AdmpResult(False, "AD 拒绝"),
        ):
            resp = self.client.put(
                f"/api/user/admin/{target.pk}", {"email": "new@example.com"}, format="json"
            )
        self.assertEqual(resp.status_code, 200, resp.data)
        self.assertIn("AD 同步失败", resp.data["message"])
        self.assertFalse(resp.data["ad_sync"]["ok"])
        self.assertEqual(resp.data["ad_sync"]["message"], "AD 拒绝")

    @override_settings(ADMANAGER_PLUS=ENABLED)
    def test_deactivate_user_syncs_ad(self):
        target = UserFactory(username="stop_me")
        with patch(
            "platform_core.user_module.views.admin_views.ad_update_user",
            return_value=admp.AdmpResult(True),
        ) as update_ad:
            resp = self.client.delete(f"/api/user/admin/{target.pk}")
        self.assertEqual(resp.status_code, 200, resp.data)
        self.assertEqual(resp.data["message"], "账号已停用，AD 已同步")
        update_ad.assert_called_once_with("stop_me", {"is_active": False})

    def test_update_ad_disabled_keeps_plain_success_message(self):
        target = UserFactory(username="plain_update")
        resp = self.client.put(
            f"/api/user/admin/{target.pk}", {"email": "a@example.com"}, format="json"
        )
        self.assertEqual(resp.status_code, 200, resp.data)
        self.assertEqual(resp.data["message"], "更新成功")
        self.assertTrue(resp.data["ad_sync"]["ok"])
        self.assertIn("未启用", resp.data["ad_sync"]["message"])


class PasswordResetAdSyncTests(ApiTestCase):
    def setUp(self):
        super().setUp()
        self.admin = StaffUserFactory()
        self.client = self.auth_client(self.admin)

    @override_settings(ADMANAGER_PLUS=ENABLED)
    def test_ldap_user_password_reset_syncs_ad_when_enabled(self):
        ldap_user = UserFactory(username="ldap_pwd")
        assert ldap_user.info.auth_source == AuthSourceChoices.LDAP.value
        with patch(
            "platform_core.user_module.views.admin_views.ad_reset_password",
            return_value=admp.AdmpResult(True),
        ) as reset_ad:
            resp = self.client.post(
                f"/api/user/admin/{ldap_user.pk}/password",
                {"new_password": "New@12345"},
                format="json",
            )
        self.assertEqual(resp.status_code, 200, resp.data)
        self.assertEqual(resp.data["message"], "密码重置成功，AD 已同步")
        reset_ad.assert_called_once_with("ldap_pwd", "New@12345")
        ldap_user.refresh_from_db()
        self.assertTrue(ldap_user.check_password("New@12345"))

    @override_settings(ADMANAGER_PLUS=ENABLED)
    def test_local_user_password_reset_does_not_touch_ad(self):
        local_user = UserFactory(username="local_pwd_ad")
        info = UserInfo.objects.get(user=local_user)
        info.auth_source = AuthSourceChoices.LOCAL.value
        info.save()
        with patch("platform_core.user_module.views.admin_views.ad_reset_password") as reset_ad:
            resp = self.client.post(
                f"/api/user/admin/{local_user.pk}/password",
                {"new_password": "New@12345"},
                format="json",
            )
        self.assertEqual(resp.status_code, 200, resp.data)
        self.assertEqual(resp.data["message"], "密码重置成功")
        reset_ad.assert_not_called()


class DepartmentAdSyncTests(ApiTestCase):
    def setUp(self):
        super().setUp()
        self.admin = StaffUserFactory()
        self.client = self.auth_client(self.admin)

    @override_settings(ADMANAGER_PLUS=ENABLED)
    def test_create_department_calls_ad_ou_creation(self):
        with patch(
            "platform_core.user_module.views.department_views.ad_create_department",
            return_value=admp.AdmpResult(True),
        ) as create_ou:
            resp = self.client.post(
                "/api/user/admin/departments", {"name": "研发部", "code": "RD"}, format="json"
            )
        self.assertEqual(resp.status_code, 200, resp.data)
        self.assertEqual(resp.data["message"], "创建成功，AD 组织单位已同步")
        create_ou.assert_called_once()
        self.assertTrue(resp.data["ad_sync"]["ok"])

    @override_settings(ADMANAGER_PLUS=ENABLED)
    def test_rename_department_reports_manual_ad_step(self):
        dept = DepartmentFactory(name="旧部门", code="OLD")
        resp = self.client.put(
            f"/api/user/admin/departments/{dept.pk}", {"name": "新部门"}, format="json"
        )
        self.assertEqual(resp.status_code, 200, resp.data)
        self.assertIn("AD 管理平台", resp.data["message"])
        self.assertFalse(resp.data["ad_sync"]["ok"])

    @override_settings(ADMANAGER_PLUS=ENABLED)
    def test_delete_department_reports_manual_ad_step(self):
        dept = DepartmentFactory(name="待删部门", code="DEL")
        resp = self.client.delete(f"/api/user/admin/departments/{dept.pk}")
        self.assertEqual(resp.status_code, 200, resp.data)
        self.assertIn("AD 管理平台", resp.data["message"])
        self.assertFalse(resp.data["ad_sync"]["ok"])

    def test_disabled_department_create_is_plain_success(self):
        resp = self.client.post(
            "/api/user/admin/departments", {"name": "普通部门", "code": "PLAIN"}, format="json"
        )
        self.assertEqual(resp.status_code, 200, resp.data)
        self.assertEqual(resp.data["message"], "创建成功")
        self.assertTrue(resp.data["ad_sync"]["ok"])
