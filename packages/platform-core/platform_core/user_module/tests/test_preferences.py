"""用户模块测试：用户偏好（注册表/单条/批量/清空/越权隔离）与公共配置。"""

from django.test import override_settings
from rest_framework.test import APIClient

from apps.tests.base import ApiTestCase
from apps.tests.factories import UserFactory
from platform_core.user_module.models import UserPreference
from platform_core.user_module.preference_registry import PreferenceSpec, validate_preference_value

KEY = "table.page_size"
DENSITY = "table.density"


class TestUserPreference(ApiTestCase):
    """用户偏好单条接口：获取 / 设置 / 删除 / 清空 / 注册表校验 / 越权隔离 / 未认证拒绝。"""

    def setUp(self):
        self.user = UserFactory()
        self.client = self.auth_client(self.user)

    def test_get_all_empty(self):
        resp = self.client.get("/api/user/preferences")
        assert resp.status_code == 200
        assert resp.data["data"] == []

    def test_get_one_exists(self):
        self.client.post("/api/user/preferences", {"key": KEY, "value": {"v": 1, "size": 50}}, format="json")
        resp = self.client.get("/api/user/preferences", {"key": KEY})
        assert resp.status_code == 200
        assert resp.data["data"]["key"] == KEY
        assert resp.data["data"]["value"] == {"v": 1, "size": 50}
        assert resp.data["data"]["updated_at"]

    def test_get_all_has_updated_at_and_prefix(self):
        self.client.post("/api/user/preferences", {"key": KEY, "value": {"v": 1, "size": 20}}, format="json")
        self.client.post("/api/user/preferences", {"key": DENSITY, "value": {"v": 1, "density": "compact"}}, format="json")
        resp = self.client.get("/api/user/preferences", {"prefix": "table."})
        assert resp.status_code == 200
        keys = {row["key"] for row in resp.data["data"]}
        assert keys == {KEY, DENSITY}
        assert all(row.get("updated_at") for row in resp.data["data"])

    def test_post_create(self):
        resp = self.client.post("/api/user/preferences", {"key": KEY, "value": {"v": 1, "size": 50}}, format="json")
        assert resp.status_code == 200
        assert UserPreference.objects.count() == 1
        pref = UserPreference.objects.get(user=self.user, pref_key=KEY)
        assert pref.pref_value == {"v": 1, "size": 50}
        assert resp.data["data"]["updated_at"]

    def test_post_update(self):
        self.client.post("/api/user/preferences", {"key": KEY, "value": {"v": 1, "size": 20}}, format="json")
        resp = self.client.post("/api/user/preferences", {"key": KEY, "value": {"v": 1, "size": 100}}, format="json")
        assert resp.status_code == 200
        assert UserPreference.objects.get(user=self.user, pref_key=KEY).pref_value == {"v": 1, "size": 100}

    def test_post_invalid(self):
        cases = [
            ({"value": {"v": 1, "size": 20}}, 422),  # 缺 key
            ({"key": KEY}, 422),  # 缺 value
            ({"key": KEY, "value": "str"}, 422),  # value 非对象/数组
            ({"key": KEY, "value": 1}, 422),
            (["key", KEY], 422),  # body 非对象
            ({"key": "x" * 101, "value": {"v": 1}}, 422),  # key 超长
        ]
        for body, status in cases:
            resp = self.client.post("/api/user/preferences", body, format="json")
            assert resp.status_code == status, body

    def test_post_unregistered_key_rejected(self):
        resp = self.client.post("/api/user/preferences", {"key": "unknown.key", "value": {"v": 1}}, format="json")
        assert resp.status_code == 422
        assert resp.data["code"] == -410005
        assert UserPreference.objects.count() == 0

    def test_post_invalid_values_rejected(self):
        cases = [
            {"v": 1, "size": 33},  # 不在枚举 10/20/50/100
            {"size": 20, "v": 2},  # 版本不匹配
            {},  # 缺 size
        ]
        for value in cases:
            resp = self.client.post("/api/user/preferences", {"key": KEY, "value": value}, format="json")
            assert resp.status_code == 422, value
            assert resp.data["code"] == -410006
        assert UserPreference.objects.count() == 0

    def test_post_value_size_limit(self):
        spec = PreferenceSpec(key="t.big", default={}, description="x", type="json_object", max_bytes=32)
        error = validate_preference_value(spec, {"v": 1, "text": "x" * 100})
        assert error and "过大" in error

    def test_get_one_404(self):
        resp = self.client.get("/api/user/preferences", {"key": KEY})
        assert resp.status_code == 404
        assert resp.data["code"] == -410004

    def test_get_empty_key(self):
        resp = self.client.get("/api/user/preferences", {"key": ""})
        assert resp.status_code == 422

    def test_delete_success(self):
        self.client.post("/api/user/preferences", {"key": KEY, "value": {"v": 1, "size": 20}}, format="json")
        resp = self.client.delete(f"/api/user/preferences?key={KEY}")
        assert resp.status_code == 200
        assert UserPreference.objects.count() == 0

    def test_delete_404(self):
        resp = self.client.delete(f"/api/user/preferences?key={KEY}")
        assert resp.status_code == 404
        assert resp.data["code"] == -410004

    def test_delete_empty_key(self):
        resp = self.client.delete("/api/user/preferences?key=")
        assert resp.status_code == 422

    def test_clear_all(self):
        self.client.post("/api/user/preferences", {"key": KEY, "value": {"v": 1, "size": 20}}, format="json")
        self.client.post("/api/user/preferences", {"key": DENSITY, "value": {"v": 1, "density": "compact"}}, format="json")
        resp = self.client.delete("/api/user/preferences")
        assert resp.status_code == 200
        assert resp.data["data"]["deleted"] == 2
        assert UserPreference.objects.count() == 0

    def test_unauthorized(self):
        resp = APIClient().get("/api/user/preferences")
        assert resp.status_code == 401

    def test_user_isolation(self):
        self.client.post("/api/user/preferences", {"key": KEY, "value": {"v": 1, "size": 20}}, format="json")
        other_client = self.auth_client(UserFactory())
        resp = other_client.get("/api/user/preferences")
        assert resp.status_code == 200
        assert resp.data["data"] == []
        resp = other_client.get("/api/user/preferences", {"key": KEY})
        assert resp.status_code == 404


class TestUserPreferenceBatch(ApiTestCase):
    """批量保存：整批校验、按 key upsert、乐观锁冲突。"""

    def setUp(self):
        self.user = UserFactory()
        self.client = self.auth_client(self.user)

    def test_batch_saves_multiple(self):
        resp = self.client.put(
            "/api/user/preferences/batch",
            {
                "items": [
                    {"key": KEY, "value": {"v": 1, "size": 50}},
                    {"key": DENSITY, "value": {"v": 1, "density": "compact"}},
                ]
            },
            format="json",
        )
        assert resp.status_code == 200
        assert {row["key"] for row in resp.data["data"]["saved"]} == {KEY, DENSITY}
        assert resp.data["data"]["conflicts"] == []
        assert UserPreference.objects.filter(user=self.user, pref_key=KEY).get().pref_value == {"v": 1, "size": 50}

    def test_batch_rejects_unknown_key_atomically(self):
        resp = self.client.put(
            "/api/user/preferences/batch",
            {"items": [{"key": KEY, "value": {"v": 1, "size": 50}}, {"key": "no.such.key", "value": {"v": 1}}]},
            format="json",
        )
        assert resp.status_code == 422
        assert resp.data["code"] == -410005
        assert UserPreference.objects.count() == 0

    def test_batch_invalid_shape(self):
        for body in ({"items": []}, {"items": "x"}, {}):
            resp = self.client.put("/api/user/preferences/batch", body, format="json")
            assert resp.status_code == 422, body
        too_many = [{"key": KEY, "value": {"v": 1, "size": 20}}] * 51
        resp = self.client.put("/api/user/preferences/batch", {"items": too_many}, format="json")
        assert resp.status_code == 422

    def test_batch_conflict_then_retry(self):
        self.client.post("/api/user/preferences", {"key": KEY, "value": {"v": 1, "size": 20}}, format="json")
        resp = self.client.put(
            "/api/user/preferences/batch",
            {"items": [{"key": KEY, "value": {"v": 1, "size": 50}, "base_updated_at": "2000-01-01T00:00:00+00:00"}]},
            format="json",
        )
        assert resp.status_code == 200
        data = resp.data["data"]
        assert data["saved"] == []
        assert len(data["conflicts"]) == 1
        conflict = data["conflicts"][0]
        assert conflict["value"] == {"v": 1, "size": 20}
        # 用服务端最新 updated_at 作为新 base 重试成功
        retry = self.client.put(
            "/api/user/preferences/batch",
            {"items": [{"key": KEY, "value": {"v": 1, "size": 50}, "base_updated_at": conflict["updated_at"]}]},
            format="json",
        )
        assert retry.status_code == 200
        assert retry.data["data"]["saved"][0]["key"] == KEY
        assert UserPreference.objects.get(user=self.user, pref_key=KEY).pref_value == {"v": 1, "size": 50}

    def test_batch_unauthorized(self):
        resp = APIClient().put("/api/user/preferences/batch", {"items": []}, format="json")
        assert resp.status_code == 401


class TestPreferenceRegistry(ApiTestCase):
    """注册表：内置键对外可见且含默认值/版本/分组等。"""

    def setUp(self):
        self.client = self.auth_client(UserFactory())

    def test_registry_lists_builtin_specs(self):
        resp = self.client.get("/api/user/preferences/registry")
        assert resp.status_code == 200
        rows = {row["key"]: row for row in resp.data["data"]}
        assert {"table.page_size", "table.density", "org_unit_term"} <= set(rows)
        page_size = rows["table.page_size"]
        assert page_size["version"] == 1
        assert page_size["default"] == {"v": 1, "size": 20}
        assert page_size["group"] == "表格"
        assert page_size["storage"] == "account"
        assert page_size["sensitive"] is False
        assert rows["org_unit_term"]["default"]["value"] == "department"

    def test_registry_unauthorized(self):
        resp = APIClient().get("/api/user/preferences/registry")
        assert resp.status_code == 401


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
