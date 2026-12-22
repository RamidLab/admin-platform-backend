"""校验失败必须说得出是哪几格 —— 信封不能只回一句"校验失败"。

来历：活体验收里超管给角色授码，PUT 回 `422 {"code":-400102,"message":"校验失败","data":null}`，
字段级错误整条丢掉（`exception_handler.py:91` 那行没把 `response.data` 交出去），
而真正的原因只是序列化器少收了一个键。屏上说不出哪一格，人就只能猜。
"""

from apps.tests.base import ApiTestCase
from apps.tests.factories import PermissionFactory, StaffUserFactory
from platform_core.core.errors.codes import Errcode
from platform_core.rbac_module.models import Role


class TestValidationEnvelope(ApiTestCase):
    """DRF 序列化器错误必须原样进信封的 data，并在 message 里点出字段名。"""

    def setUp(self):
        self.staff = StaffUserFactory.create()
        self.client = self.auth_client(self.staff)

    def test_invalid_body_names_the_offending_fields(self):
        response = self.client.post("/api/rbac/admin/roles", data={}, format="json")

        self.assertEqual(response.status_code, 422)
        body = response.json()
        self.assertEqual(body["code"], Errcode.CLIENT_VALIDATION_FAILED.value)
        # 字段级错误必须原样带出来，否则界面与命令行都只能看见一句空话
        self.assertIsInstance(body["data"], dict)
        self.assertIn("code", body["data"])
        self.assertIn("name", body["data"])
        # message 是给屏上念的那一句：要当场数得出是哪几格
        self.assertIn("code", body["message"])
        self.assertIn("name", body["message"])

    def test_field_text_is_chinese_too(self):
        """信封交出去的是 DRF 原文，所以原文得是中文——`LANGUAGE_CODE` 停在 en-us 时
        屏上就会印 `This field is required.`，那是这套界面里最后一块英文。"""
        response = self.client.post("/api/rbac/admin/roles", data={}, format="json")

        detail = str(response.json()["data"])
        self.assertIn("必填", detail)
        self.assertNotIn("This field is required", detail)


class TestRoleWriteWithoutParentIds(ApiTestCase):
    """角色写入不该逼调用方交出一个读侧永远不会回给的键。"""

    def setUp(self):
        self.staff = StaffUserFactory.create()
        self.client = self.auth_client(self.staff)
        self.role = Role.objects.create(code="ECOM_PARENTLESS", name="无父级角色")

    def test_put_without_parent_ids_is_accepted(self):
        """`parent_ids` 是 write_only：读侧不回它，却要求写侧必须带它，等于逼调用方凭空造键。"""
        response = self.client.put(
            f"/api/rbac/admin/roles/{self.role.pk}",
            data={"code": "ECOM_PARENTLESS", "description": "", "name": "无父级角色"},
            format="json",
        )

        self.assertEqual(
            response.status_code,
            200,
            f"不带 parent_ids 的 PUT 被拒：{response.json()}",
        )
        self.role.refresh_from_db()
        self.assertEqual(self.role.name, "无父级角色")

    def test_granting_a_permission_without_touching_parents(self):
        """授码这一整条动作不该扯到角色层级。"""
        perm = PermissionFactory.create(code="AC_999902", name="验收用码")

        response = self.client.put(
            f"/api/rbac/admin/roles/{self.role.pk}",
            data={
                "code": "ECOM_PARENTLESS",
                "name": "无父级角色",
                "permissions": [{"data_scope": 2, "permission_id": perm.pk}],
            },
            format="json",
        )

        self.assertEqual(response.status_code, 200, f"{response.json()}")
        granted = sorted(self.role.permissions.values_list("permission__code", flat=True))
        self.assertEqual(granted, ["AC_999902"])
