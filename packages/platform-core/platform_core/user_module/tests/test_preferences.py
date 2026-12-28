"""用户模块测试：用户偏好"""

from django.test import override_settings
from rest_framework.test import APIClient

from apps.tests.base import ApiTestCase
from apps.tests.factories import UserFactory
from platform_core.user_module.models import UserPreference

KEY = "product_list.column_order"


class TestUserPreference(ApiTestCase):
    """用户偏好测试：获取 / 设置 / 删除 / 越权隔离 / 未认证拒绝。"""

    def setUp(self):
        self.user = UserFactory()
        self.client = self.auth_client(self.user)

    def test_get_all_empty(self):
        resp = self.client.get("/api/user/preferences")
        assert resp.status_code == 200
        assert resp.data["data"] == []

    def test_get_one_exists(self):
        self.client.post(
            "/api/user/preferences",
            {"key": KEY, "value": ["product_name", "product_code"]},
            format="json",
        )
        resp = self.client.get("/api/user/preferences", {"key": KEY})
        assert resp.status_code == 200
        assert resp.data["data"] == {"key": KEY, "value": ["product_name", "product_code"]}

    def test_get_one_404(self):
        resp = self.client.get("/api/user/preferences", {"key": KEY})
        assert resp.status_code == 404
        assert resp.data["code"] == -410004

    def test_get_empty_key(self):
        resp = self.client.get("/api/user/preferences", {"key": ""})
        assert resp.status_code == 422

    def _assert_saved(self, expected):
        assert UserPreference.objects.count() == 1
        pref = UserPreference.objects.get(user=self.user, pref_key=KEY)
        assert pref.pref_value == expected

    def test_post_create(self):
        resp = self.client.post(
            "/api/user/preferences", {"key": KEY, "value": ["a", "b"]}, format="json"
        )
        assert resp.status_code == 200
        self._assert_saved(["a", "b"])

    def test_post_update(self):
        self.client.post("/api/user/preferences", {"key": KEY, "value": ["a"]}, format="json")
        resp = self.client.post(
            "/api/user/preferences", {"key": KEY, "value": ["a", "b"]}, format="json"
        )
        assert resp.status_code == 200
        self._assert_saved(["a", "b"])

    def test_post_invalid(self):
        cases = [
            ({"value": ["a"]}, 422),  # 缺 key
            ({"key": KEY}, 422),  # 缺 value
            ({"key": KEY, "value": "str"}, 422),  # value 非对象/数组
            ({"key": KEY, "value": 1}, 422),
            (["key", KEY], 422),  # body 非对象
            ({"key": "x" * 101, "value": []}, 422),  # key 超长
        ]
        for body, status in cases:
            resp = self.client.post("/api/user/preferences", body, format="json")
            assert resp.status_code == status, body

    def test_delete_success(self):
        self.client.post("/api/user/preferences", {"key": KEY, "value": []}, format="json")
        resp = self.client.delete(f"/api/user/preferences?key={KEY}")
        assert resp.status_code == 200
        assert UserPreference.objects.count() == 0

    def test_delete_404(self):
        resp = self.client.delete(f"/api/user/preferences?key={KEY}")
        assert resp.status_code == 404
        assert resp.data["code"] == -410004

    def test_delete_missing_key(self):
        resp = self.client.delete("/api/user/preferences")
        assert resp.status_code == 422

    def test_unauthorized(self):
        resp = APIClient().get("/api/user/preferences")
        assert resp.status_code == 401

    def test_user_isolation(self):
        self.client.post("/api/user/preferences", {"key": KEY, "value": ["x"]}, format="json")
        other_client = self.auth_client(UserFactory())
        resp = other_client.get("/api/user/preferences")
        assert resp.status_code == 200
        assert resp.data["data"] == []
        resp = other_client.get("/api/user/preferences", {"key": KEY})
        assert resp.status_code == 404


class TestPublicConfig(ApiTestCase):
    """公共配置接口：组织单元默认称谓（settings.ORG_UNIT_TERM）。"""

    @override_settings(ORG_UNIT_TERM="team")
    def test_org_unit_term_default_from_settings(self):
        resp = self.client.get("/api/config/public")
        assert resp.status_code == 200
        assert resp.data["data"]["org_unit_term"] == "team"

    @override_settings(ORG_UNIT_TERM="unknown")
    def test_org_unit_term_invalid_falls_back_department(self):
        resp = self.client.get("/api/config/public")
        assert resp.status_code == 200
        assert resp.data["data"]["org_unit_term"] == "department"
