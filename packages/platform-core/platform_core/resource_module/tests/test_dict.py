"""数据字典测试：三档归属（platform/team/personal）的读写与查看者隔离。

注意：GET 走 SWR 缓存（Redis 或测试环境的 locmem）。Django TestCase 不自动清缓存，
同一进程内先跑的用例会把旧值留给后跑的用例（跨用例污染，与 DB 回滚无关），
故 setUp 显式清缓存。
"""

from django.core.cache import cache

from apps.tests.base import ApiTestCase
from apps.tests.factories import DepartmentFactory, StaffUserFactory, UserFactory
from platform_core.resource_module.models import DataDict

URL = "/api/resource/dict"
ENTITY = "product"


def _payload(**extra):
    body = {
        "entity_type": ENTITY,
        "field_key": "status",
        "field_type": "string",
        "label": "状态",
        "props": {"ui_type": "select", "sort_order": 1},
    }
    body.update(extra)
    return body


class TestDictCrud(ApiTestCase):
    """管理员读写：新增 / 重复拒绝 / 按 id 更新 / 删除。"""

    def setUp(self):
        cache.clear()
        self.staff = StaffUserFactory()
        self.client = self.auth_client(self.staff)

    def test_post_creates_platform_row(self):
        resp = self.client.post(URL, _payload(), format="json")
        assert resp.status_code == 200, resp.data
        row = DataDict.objects.get(entity_type=ENTITY, field_key="status")
        assert row.source == "custom"
        assert row.scope == "platform" and row.owner_id is None

    def test_post_duplicate_is_rejected(self):
        DataDict.objects.create(
            entity_type=ENTITY,
            field_key="status",
            field_type="string",
            label="状态",
            source="custom",
            props={"ui_type": "select"},
        )
        resp = self.client.post(URL, _payload(), format="json")
        assert resp.status_code == 409

    def test_post_same_field_key_with_other_label_is_allowed(self):
        DataDict.objects.create(
            entity_type=ENTITY,
            field_key="status",
            field_type="string",
            label="状态",
            source="custom",
            props={"ui_type": "select"},
        )
        resp = self.client.post(URL, _payload(label="状态（备用）"), format="json")
        assert resp.status_code == 200, resp.data
        assert DataDict.objects.filter(entity_type=ENTITY, field_key="status").count() == 2

    def test_post_derives_owner_from_request_user(self):
        """personal 档的 owner_id 由后端按当前用户推导，前端回传值不生效。"""
        resp = self.client.post(URL, _payload(scope="personal", owner_id="999999"), format="json")
        assert resp.status_code == 200, resp.data
        row = DataDict.objects.get(entity_type=ENTITY, field_key="status")
        assert row.scope == "personal"
        assert row.owner_id == str(self.staff.pk)

    def test_post_team_scope_requires_department(self):
        resp = self.client.post(URL, _payload(scope="team"), format="json")
        assert resp.status_code == 422  # 无所属部门 → 无法确定团队归属
        assert not DataDict.objects.filter(entity_type=ENTITY, field_key="status").exists()

    def test_post_team_scope_uses_department_as_owner(self):
        dept = DepartmentFactory()
        self.staff.info.department = dept
        self.staff.info.save(update_fields=["department"])
        resp = self.client.post(URL, _payload(scope="team", owner_id="999999"), format="json")
        assert resp.status_code == 200, resp.data
        row = DataDict.objects.get(entity_type=ENTITY, field_key="status")
        assert row.scope == "team"
        assert row.owner_id == str(dept.pk)

    def test_post_unknown_scope_is_rejected(self):
        resp = self.client.post(URL, _payload(scope="galaxy"), format="json")
        assert resp.status_code == 422

    def test_put_by_id_updates_label_and_props(self):
        row = DataDict.objects.create(
            entity_type=ENTITY,
            field_key="status",
            field_type="string",
            label="状态",
            source="custom",
            props={"ui_type": "select", "sort_order": 1},
        )
        resp = self.client.put(
            URL,
            {
                "id": row.id,
                "entity_type": ENTITY,
                "field_key": "status",
                "label": "在售状态",
                "props": {"ui_type": "select", "sort_order": 2},
            },
            format="json",
        )
        assert resp.status_code == 200, resp.data
        row.refresh_from_db()
        assert row.label == "在售状态"
        assert row.props["sort_order"] == 2

    def test_put_cannot_move_a_row_between_scopes(self):
        """scope / owner_id 不在写范围内：换档请删除后重建，避免造出谁都看不见的行。"""
        row = DataDict.objects.create(
            entity_type=ENTITY,
            field_key="status",
            field_type="string",
            label="状态",
            source="custom",
            scope="platform",
            owner_id=None,
            props={"ui_type": "select"},
        )
        resp = self.client.put(
            URL,
            {
                "id": row.id,
                "entity_type": ENTITY,
                "field_key": "status",
                "scope": "personal",
                "owner_id": str(row.pk),
            },
            format="json",
        )
        assert resp.status_code == 200, resp.data
        row.refresh_from_db()
        assert row.scope == "platform" and row.owner_id is None

    def test_put_missing_row_is_not_found(self):
        resp = self.client.put(
            URL, {"id": 999999, "entity_type": ENTITY, "field_key": "status"}, format="json"
        )
        assert resp.status_code == 404

    def test_delete_by_field_key(self):
        DataDict.objects.create(
            entity_type=ENTITY,
            field_key="to_delete",
            field_type="string",
            label="待删",
            source="custom",
            props={"ui_type": "input"},
        )
        resp = self.client.delete(f"{URL}?entity_type={ENTITY}&field_key=to_delete")
        assert resp.status_code == 200
        assert not DataDict.objects.filter(field_key="to_delete").exists()

    def test_delete_missing_row_is_not_found(self):
        resp = self.client.delete(f"{URL}?entity_type={ENTITY}&field_key=nope")
        assert resp.status_code == 404

    def test_writes_forbidden_for_non_staff(self):
        client = self.auth_client(UserFactory())
        assert client.post(URL, _payload(), format="json").status_code == 403
        assert client.put(URL, _payload(), format="json").status_code == 403
        assert client.delete(f"{URL}?entity_type={ENTITY}&field_key=status").status_code == 403


class TestDictReadScoping(ApiTestCase):
    """读侧按查看者收敛，且缓存不跨查看者复用。"""

    def setUp(self):
        cache.clear()
        self.user = UserFactory()
        self.other = UserFactory()
        self.client = self.auth_client(self.user)

    def _row(self, owner, scope, *, label="我的", field_key="keyword", sort_order=1):
        return DataDict.objects.create(
            entity_type=ENTITY,
            field_key=field_key,
            field_type="string",
            label=label,
            source="custom",
            scope=scope,
            owner_id=str(owner.pk) if owner is not None else None,
            props={"ui_type": "input", "sort_order": sort_order},
        )

    def _labels(self, client, **params):
        resp = client.get(URL, {"entity_type": ENTITY, **params})
        assert resp.status_code == 200
        return [item["label"] for item in resp.data["data"]]

    def test_personal_scope_hides_other_users_rows(self):
        self._row(self.user, "personal", label="我的关键字")
        self._row(self.other, "personal", label="他人关键字")
        labels = self._labels(self.client, scope="personal")
        assert "我的关键字" in labels
        assert "他人关键字" not in labels

    def test_default_view_hides_other_users_personal_rows(self):
        self._row(self.user, "personal", label="我的关键字")
        self._row(self.other, "personal", label="他人关键字")
        labels = self._labels(self.client)
        assert labels == ["我的关键字"]

    def test_team_scope_follows_department_tree(self):
        dept = DepartmentFactory()
        child = DepartmentFactory(parent=dept)
        self.user.info.department = dept
        self.user.info.save()
        self._row(dept, "team", label="本部门字典")
        self._row(child, "team", label="下级部门字典")
        self._row(DepartmentFactory(), "team", label="外部门字典")
        assert sorted(self._labels(self.client, scope="team")) == ["下级部门字典", "本部门字典"]

    def test_rows_sorted_by_props_sort_order(self):
        self._row(None, "platform", label="靠后", sort_order=9)
        self._row(None, "platform", label="靠前", field_key="brand", sort_order=1)
        assert self._labels(self.client) == ["靠前", "靠后"]

    def test_cache_does_not_leak_between_viewers(self):
        self._row(self.user, "personal", label="我的关键字")
        assert "我的关键字" in self._labels(self.client)  # 先由本人填充缓存
        # 同一 query 换人：不得命中上一位查看者的缓存条目
        assert "我的关键字" not in self._labels(self.auth_client(self.other))
