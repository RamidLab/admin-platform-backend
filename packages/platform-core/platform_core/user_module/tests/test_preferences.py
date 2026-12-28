"""用户模块测试：用户偏好（注册表/单条/批量/清空/越权隔离）与公共配置。"""

import json

from django.test import override_settings
from rest_framework.test import APIClient

from apps.tests.base import ApiTestCase
from apps.tests.factories import UserFactory
from platform_core.user_module.models import UserPreference
from platform_core.user_module.preference_registry import (
    PreferenceProperty,
    PreferenceSpec,
    validate_preference_value,
)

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
        self.client.post(
            "/api/user/preferences", {"key": KEY, "value": {"v": 1, "size": 50}}, format="json"
        )
        resp = self.client.get("/api/user/preferences", {"key": KEY})
        assert resp.status_code == 200
        assert resp.data["data"]["key"] == KEY
        assert resp.data["data"]["value"] == {"v": 1, "size": 50}
        assert resp.data["data"]["updated_at"]

    def test_get_all_has_updated_at_and_prefix(self):
        self.client.post(
            "/api/user/preferences", {"key": KEY, "value": {"v": 1, "size": 20}}, format="json"
        )
        self.client.post(
            "/api/user/preferences",
            {"key": DENSITY, "value": {"v": 1, "density": "compact"}},
            format="json",
        )
        resp = self.client.get("/api/user/preferences", {"prefix": "table."})
        assert resp.status_code == 200
        keys = {row["key"] for row in resp.data["data"]}
        assert keys == {KEY, DENSITY}
        assert all(row.get("updated_at") for row in resp.data["data"])

    def test_post_create(self):
        resp = self.client.post(
            "/api/user/preferences", {"key": KEY, "value": {"v": 1, "size": 50}}, format="json"
        )
        assert resp.status_code == 200
        assert UserPreference.objects.count() == 1
        pref = UserPreference.objects.get(user=self.user, pref_key=KEY)
        assert pref.pref_value == {"v": 1, "size": 50}
        assert resp.data["data"]["updated_at"]

    def test_post_update(self):
        self.client.post(
            "/api/user/preferences", {"key": KEY, "value": {"v": 1, "size": 20}}, format="json"
        )
        resp = self.client.post(
            "/api/user/preferences", {"key": KEY, "value": {"v": 1, "size": 100}}, format="json"
        )
        assert resp.status_code == 200
        assert UserPreference.objects.get(user=self.user, pref_key=KEY).pref_value == {
            "v": 1,
            "size": 100,
        }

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
        resp = self.client.post(
            "/api/user/preferences", {"key": "unknown.key", "value": {"v": 1}}, format="json"
        )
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
            resp = self.client.post(
                "/api/user/preferences", {"key": KEY, "value": value}, format="json"
            )
            assert resp.status_code == 422, value
            assert resp.data["code"] == -410006
        assert UserPreference.objects.count() == 0

    def test_post_value_size_limit(self):
        spec = PreferenceSpec(
            key="t.big", default={}, description="x", type="json_object", max_bytes=32
        )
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
        self.client.post(
            "/api/user/preferences", {"key": KEY, "value": {"v": 1, "size": 20}}, format="json"
        )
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
        self.client.post(
            "/api/user/preferences", {"key": KEY, "value": {"v": 1, "size": 20}}, format="json"
        )
        self.client.post(
            "/api/user/preferences",
            {"key": DENSITY, "value": {"v": 1, "density": "compact"}},
            format="json",
        )
        resp = self.client.delete("/api/user/preferences")
        assert resp.status_code == 200
        assert resp.data["data"]["deleted"] == 2
        assert UserPreference.objects.count() == 0

    def test_unauthorized(self):
        resp = APIClient().get("/api/user/preferences")
        assert resp.status_code == 401

    def test_user_isolation(self):
        self.client.post(
            "/api/user/preferences", {"key": KEY, "value": {"v": 1, "size": 20}}, format="json"
        )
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
        assert UserPreference.objects.filter(user=self.user, pref_key=KEY).get().pref_value == {
            "v": 1,
            "size": 50,
        }

    def test_batch_rejects_unknown_key_atomically(self):
        resp = self.client.put(
            "/api/user/preferences/batch",
            {
                "items": [
                    {"key": KEY, "value": {"v": 1, "size": 50}},
                    {"key": "no.such.key", "value": {"v": 1}},
                ]
            },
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
        self.client.post(
            "/api/user/preferences", {"key": KEY, "value": {"v": 1, "size": 20}}, format="json"
        )
        resp = self.client.put(
            "/api/user/preferences/batch",
            {
                "items": [
                    {
                        "key": KEY,
                        "value": {"v": 1, "size": 50},
                        "base_updated_at": "2000-01-01T00:00:00+00:00",
                    }
                ]
            },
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
            {
                "items": [
                    {
                        "key": KEY,
                        "value": {"v": 1, "size": 50},
                        "base_updated_at": conflict["updated_at"],
                    }
                ]
            },
            format="json",
        )
        assert retry.status_code == 200
        assert retry.data["data"]["saved"][0]["key"] == KEY
        assert UserPreference.objects.get(user=self.user, pref_key=KEY).pref_value == {
            "v": 1,
            "size": 50,
        }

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


class TestPreferencesSnapshot(ApiTestCase):
    """ui.vben.preferences：Vben 界面外壳偏好差异快照（校验/大小/迁移兼容）。"""

    KEY = "ui.vben.preferences"

    def setUp(self):
        self.user = UserFactory()
        self.client = self.auth_client(self.user)

    @staticmethod
    def _full_snapshot() -> dict:
        """覆盖全部 13 个偏好组、尽量填满字段的真实形态快照。"""
        return {
            "v": 1,
            "values": {
                "app": {
                    "colorGrayMode": True,
                    "colorWeakMode": False,
                    "compact": True,
                    "contentCompact": "compact",
                    "contentCompactWidth": 1000,
                    "watermark": True,
                    "watermarkContent": "内部资料" * 50,
                    "locale": "en-US",
                    "timezone": "Asia/Tokyo",
                    "layout": "sidebar-mixed-nav",
                    "authPageLayout": "panel-center",
                    "dynamicTitle": False,
                },
                "breadcrumb": {
                    "enable": False,
                    "hideOnlyOne": True,
                    "showHome": True,
                    "showIcon": False,
                    "styleType": "background",
                },
                "copyright": {
                    "companyName": "示例公司",
                    "companySiteLink": "https://example.com",
                    "date": "2026",
                    "enable": False,
                    "icp": "示例备案号",
                    "icpLink": "https://beian.example.com",
                    "settingShow": False,
                },
                "footer": {"enable": True, "fixed": True, "height": 40},
                "header": {
                    "enable": False,
                    "height": 60,
                    "hidden": True,
                    "menuAlign": "center",
                    "mode": "static",
                },
                "logo": {
                    "enable": False,
                    "fit": "cover",
                    "source": "/xl.svg",
                    "showText": False,
                    "logoMode": "title",
                },
                "navigation": {"accordion": False, "split": False, "styleType": "plain"},
                "shortcutKeys": {
                    "enable": False,
                    "globalEscape": True,
                    "globalLockScreen": False,
                    "globalLogout": False,
                    "globalPreferences": False,
                    "globalSearch": False,
                },
                "sidebar": {
                    "autoActivateChild": True,
                    "collapsed": True,
                    "collapsedButton": False,
                    "collapsedShowTitle": True,
                    "collapseWidth": 72,
                    "draggable": False,
                    "enable": False,
                    "expandOnHover": False,
                    "extraCollapse": True,
                    "extraCollapsedWidth": 72,
                    "fixedButton": False,
                    "hidden": True,
                    "mixedWidth": 96,
                    "width": 260,
                },
                "tabbar": {
                    "draggable": False,
                    "enable": False,
                    "height": 44,
                    "keepAlive": False,
                    "maxCount": 10,
                    "middleClickToClose": True,
                    "persist": False,
                    "showIcon": False,
                    "showMaximize": False,
                    "showMore": False,
                    "showRefresh": False,
                    "styleType": "plain",
                    "visitHistory": False,
                    "wheelable": False,
                },
                "theme": {
                    "builtinType": "violet",
                    "colorDestructive": "hsl(1 1% 1%)",
                    "colorPrimary": "hsl(2 2% 2%)",
                    "colorSuccess": "hsl(3 3% 3%)",
                    "colorWarning": "hsl(4 4% 4%)",
                    "mode": "light",
                    "radius": "0.75",
                    "fontSize": 18,
                    "semiDarkHeader": True,
                    "semiDarkSidebar": True,
                    "semiDarkSidebarSub": True,
                },
                "transition": {
                    "enable": False,
                    "loading": False,
                    "name": "fade",
                    "progress": False,
                },
                "widget": {
                    "fullscreen": False,
                    "fullscreenButtonPosition": "none",
                    "globalSearch": False,
                    "globalSearchButtonPosition": "none",
                    "languageToggle": False,
                    "languageToggleButtonPosition": "none",
                    "lockScreen": False,
                    "lockScreenButtonPosition": "none",
                    "logoutButtonPosition": "none",
                    "notification": False,
                    "notificationButtonPosition": "none",
                    "refresh": False,
                    "refreshButtonPosition": "none",
                    "sidebarToggle": False,
                    "themeToggle": False,
                    "themeToggleButtonPosition": "none",
                    "timezone": False,
                    "timezoneButtonPosition": "none",
                    "order": [
                        "logoutBtn",
                        "lockScreenBtn",
                        "notification",
                        "refresh",
                        "fullscreen",
                        "timezone",
                        "languageToggle",
                        "themeToggle",
                        "preferences",
                        "globalSearch",
                    ],
                },
            },
        }

    def test_registry_exposes_shell_preferences_spec(self):
        resp = self.client.get("/api/user/preferences/registry")
        assert resp.status_code == 200
        rows = {row["key"]: row for row in resp.data["data"]}
        assert self.KEY in rows
        spec = rows[self.KEY]
        assert spec["default"] == {"v": 1, "values": {}}
        assert spec["group"] == "界面"
        assert spec["type"] == "preferences_snapshot"
        assert spec["max_bytes"] == 16384
        assert spec["version"] == 1
        assert spec["storage"] == "account"
        assert spec["sensitive"] is False

    def test_save_full_snapshot_and_read_back(self):
        snapshot = self._full_snapshot()
        raw = json.dumps(snapshot, ensure_ascii=False, separators=(",", ":"))
        # 全量选项快照必须远小于 16KB 上限，留出后续字段扩展余量
        assert len(raw.encode("utf-8")) < 16384
        resp = self.client.post(
            "/api/user/preferences", {"key": self.KEY, "value": snapshot}, format="json"
        )
        assert resp.status_code == 200, resp.data
        got = self.client.get("/api/user/preferences", {"key": self.KEY})
        assert got.status_code == 200
        assert got.data["data"]["value"] == snapshot
        assert got.data["data"]["value"]["values"]["theme"]["mode"] == "light"

    def test_batch_save_snapshot_and_clear(self):
        snapshot = {"v": 1, "values": {"theme": {"mode": "light"}}, "custom": {"demoFlag": True}}
        resp = self.client.put(
            "/api/user/preferences/batch",
            {"items": [{"key": self.KEY, "value": snapshot}]},
            format="json",
        )
        assert resp.status_code == 200
        assert [row["key"] for row in resp.data["data"]["saved"]] == [self.KEY]
        cleared = self.client.delete(f"/api/user/preferences?key={self.KEY}")
        assert cleared.status_code == 200
        assert UserPreference.objects.filter(user=self.user, pref_key=self.KEY).count() == 0

    def test_rejects_unknown_group(self):
        resp = self.client.post(
            "/api/user/preferences",
            {"key": self.KEY, "value": {"v": 1, "values": {"evil": {"x": 1}}}},
            format="json",
        )
        assert resp.status_code == 422
        assert resp.data["code"] == -410006
        assert "未允许的偏好组" in resp.data["message"]

    def test_rejects_unknown_top_level_key(self):
        resp = self.client.post(
            "/api/user/preferences",
            {"key": self.KEY, "value": {"v": 1, "values": {}, "extra": 1}},
            format="json",
        )
        assert resp.status_code == 422
        assert resp.data["code"] == -410006

    def test_rejects_missing_or_non_object_values(self):
        for value in ({"v": 1}, {"v": 1, "values": []}, {"v": 1, "values": "x"}):
            resp = self.client.post(
                "/api/user/preferences", {"key": self.KEY, "value": value}, format="json"
            )
            assert resp.status_code == 422, value
            assert resp.data["code"] == -410006

    def test_rejects_group_not_object_and_nested_dict_fields(self):
        cases = [
            {"v": 1, "values": {"theme": "light"}},
            {"v": 1, "values": {"theme": {"mode": {"nested": "x"}}}},
            {"v": 1, "values": {"theme": {"mode": "light", "__proto__": "x"}}},
        ]
        for value in cases:
            resp = self.client.post(
                "/api/user/preferences", {"key": self.KEY, "value": value}, format="json"
            )
            assert resp.status_code == 422, value
            assert resp.data["code"] == -410006

    def test_rejects_bad_list_and_oversized_string(self):
        cases = [
            {"v": 1, "values": {"widget": {"order": [{"bad": 1}]}}},
            {"v": 1, "values": {"widget": {"order": ["x"] * 101}}},
            {"v": 1, "values": {"app": {"watermarkContent": "x" * 201}}},
            {"v": 1, "values": {"theme": {"mode": "light"}}, "custom": []},
            {
                "v": 1,
                "values": {"theme": {"mode": "light"}},
                "custom": {"x": {"nested": 1, "deep": {"n": 1}}},
            },
        ]
        for value in cases:
            resp = self.client.post(
                "/api/user/preferences", {"key": self.KEY, "value": value}, format="json"
            )
            assert resp.status_code == 422, value
            assert resp.data["code"] == -410006

    def test_rejects_over_size_bytes(self):
        big_group = {f"field{i}": "x" * 200 for i in range(120)}
        resp = self.client.post(
            "/api/user/preferences",
            {"key": self.KEY, "value": {"v": 1, "values": {"theme": big_group}}},
            format="json",
        )
        assert resp.status_code == 422
        assert resp.data["code"] == -410006
        assert "过大" in resp.data["message"]

    def test_rejects_version_mismatch(self):
        resp = self.client.post(
            "/api/user/preferences",
            {"key": self.KEY, "value": {"v": 2, "values": {"theme": {"mode": "light"}}}},
            format="json",
        )
        assert resp.status_code == 422
        assert resp.data["code"] == -410006

    def test_empty_values_accepted_and_isolated_per_user(self):
        resp = self.client.post(
            "/api/user/preferences",
            {"key": self.KEY, "value": {"v": 1, "values": {}}},
            format="json",
        )
        assert resp.status_code == 200
        other = self.auth_client(UserFactory())
        assert other.get("/api/user/preferences", {"key": self.KEY}).status_code == 404
        assert other.get("/api/user/preferences").data["data"] == []


class TestStrictObjectPreference:
    """strict_object：白名单字段 + 布尔/整数类型 + 数值区间。"""

    def setUp(self):
        self.spec = PreferenceSpec(
            key="demo.chart",
            default={"v": 1, "showAxis": True, "width": 280},
            description="演示图表配置",
            type="strict_object",
            properties=(
                ("showAxis", PreferenceProperty("bool")),
                ("width", PreferenceProperty("int", min=120, max=600)),
            ),
        )

    def test_accepts_declared_fields_and_partial(self):
        assert validate_preference_value(self.spec, {"v": 1}) is None
        assert (
            validate_preference_value(self.spec, {"v": 1, "showAxis": False, "width": 120}) is None
        )
        assert validate_preference_value(self.spec, {"v": 1, "width": 600}) is None

    def test_rejects_unknown_field_wrong_type_and_range(self):
        cases = [
            {"v": 1, "unknown": 1},
            {"v": 1, "showAxis": "true"},
            {"v": 1, "width": 119},
            {"v": 1, "width": 601},
            {"v": 1, "width": 280.5},
            {"v": 1, "width": True},
            {"v": 2, "width": 280},
        ]
        for value in cases:
            assert validate_preference_value(self.spec, value) is not None, value
