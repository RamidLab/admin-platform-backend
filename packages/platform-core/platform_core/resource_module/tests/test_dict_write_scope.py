"""数据字典**写路径**的归属收口（``DictView._resolve_rows``）回归测试。

要点：PUT/DELETE 按 ``id`` 定位 ``DataDict`` 行时，必须与读侧共用同一份
``get_scoped_queryset``——否则"读看不见、写却能改"自相矛盾（任意 staff 都能按 id
改删他人 personal、或本部门树之外的 team 记录）。

口径：
1. 他人 personal / team 行按 id 改删 → 404，且库内行未被改动；
2. 本人 personal / 平台行照常可改删；
3. 越权与"不存在"：响应三元组逐字一致（不泄漏存在性）；
4. 行定位确实调用读侧同一份 ``get_scoped_queryset``（不是另写一套归属规则）；
5. 权限门仍只认 is_staff；无 id 的二元定位路径（field_key / label）语义不变。
"""

from unittest.mock import patch

from apps.tests.base import ApiTestCase
from apps.tests.factories import DepartmentFactory, StaffUserFactory, UserFactory
from platform_core.resource_module.models import DataDict
from platform_core.resource_module.views import dict_views
from utils.scoped_query import get_scoped_queryset

_URL = "/api/resource/dict"
_ENTITY = "product"


class DictWriteScopeTestBase(ApiTestCase):
    def setUp(self):
        from django.core.cache import cache

        cache.clear()
        self.staff = StaffUserFactory()
        self.other_staff = StaffUserFactory()
        self.client = self.auth_client(self.staff)

    def _row(self, *, owner=None, scope="personal", label="记录", field_key="my_field"):
        return DataDict.objects.create(
            entity_type=_ENTITY,
            field_key=field_key,
            field_type="text",
            label=label,
            source="custom",
            scope=scope,
            owner_id=str(owner.pk) if owner is not None else None,
            props={"ui_type": "input", "sort_order": 1},
        )

    def _put(self, payload, *, client=None):
        return (client or self.client).put(_URL, payload, format="json")

    def _delete(self, payload, *, client=None):
        return (client or self.client).delete(_URL, payload, format="json")

    def _put_body(self, row, **extra):
        body = {"id": row.id, "entity_type": row.entity_type, "field_key": row.field_key}
        body.update(extra)
        return body


class UnscopedLookupEvidenceTest(DictWriteScopeTestBase):
    """对照证据：不带归属收敛的 id 定位（``objects.filter(id=...)``）能命中他人行。

    同一份数据在**读侧**本就看不见它——两个事实同屏即说明为什么写侧必须复用
    读侧那一份 ``get_scoped_queryset``（现在的 ``_resolve_rows`` = id 定位 + 归属收敛）。
    """

    @staticmethod
    def _unscoped_lookup(row_id):
        return DataDict.objects.filter(id=row_id)

    def test_unscoped_lookup_reaches_other_users_personal_row(self):
        theirs = self._row(owner=self.other_staff, label="他人关键字")
        assert self._unscoped_lookup(theirs.id).exists(), "无归属过滤的定位必须能命中（越权证据）"
        # 读侧他人 personal 记录本就不可见——与"写侧能改删"直接冲突
        visible = self.client.get(_URL, {"entity_type": _ENTITY}).json()["data"]
        assert theirs.id not in {item["id"] for item in visible}
        scoped = get_scoped_queryset(DataDict, self.staff, entity_type=_ENTITY)
        assert not scoped.filter(id=theirs.id).exists()

    def test_unscoped_lookup_reaches_other_departments_team_row(self):
        other_dept = DepartmentFactory()
        self.other_staff.info.department = other_dept
        self.other_staff.info.save(update_fields=["department"])
        theirs = self._row(owner=other_dept, scope="team", label="他人部门记录")
        assert self._unscoped_lookup(theirs.id).exists()
        scoped = get_scoped_queryset(DataDict, self.staff, entity_type=_ENTITY)
        assert not scoped.filter(id=theirs.id).exists()


class DictWriteOwnershipTest(DictWriteScopeTestBase):
    """他人 personal/team 记录不可改删；越权与"不存在"同一形态。"""

    def test_update_other_users_personal_row_is_not_found(self):
        theirs = self._row(owner=self.other_staff, label="他人关键字")
        resp = self._put(self._put_body(theirs, label="被改了"))
        assert resp.status_code == 404
        theirs.refresh_from_db()
        assert theirs.label == "他人关键字"  # 未被改动

    def test_delete_other_users_personal_row_is_not_found(self):
        theirs = self._row(owner=self.other_staff, label="他人待删")
        resp = self._delete({"id": theirs.id, "entity_type": _ENTITY, "field_key": "my_field"})
        assert resp.status_code == 404
        assert DataDict.objects.filter(id=theirs.id).exists()  # 未被删除

    def test_other_users_team_row_is_not_found(self):
        other_dept = DepartmentFactory()
        self.other_staff.info.department = other_dept
        self.other_staff.info.save(update_fields=["department"])
        theirs = self._row(owner=other_dept, scope="team", label="他人部门记录")
        put = self._put(self._put_body(theirs, label="被改了"))
        assert put.status_code == 404
        delete = self._delete({"id": theirs.id, "entity_type": _ENTITY, "field_key": "my_field"})
        assert delete.status_code == 404
        theirs.refresh_from_db()
        assert theirs.label == "他人部门记录"

    def test_invisible_and_missing_share_the_same_shape(self):
        theirs = self._row(owner=self.other_staff, label="他人关键字")
        invisible = self._put(self._put_body(theirs, label="被改了"))
        missing = self._put(
            {"id": 999999, "entity_type": _ENTITY, "field_key": "my_field", "label": "x"}
        )
        assert invisible.status_code == missing.status_code == 404
        assert invisible.json()["code"] == missing.json()["code"]
        assert invisible.json()["message"] == missing.json()["message"].replace(
            "999999", str(theirs.id)
        )

    def test_own_personal_row_still_editable_and_deletable(self):
        mine = self._row(owner=self.staff, label="我的关键字")
        put = self._put(self._put_body(mine, label="我的关键字(改)"))
        assert put.status_code == 200
        mine.refresh_from_db()
        assert mine.label == "我的关键字(改)"
        delete = self._delete({"id": mine.id, "entity_type": _ENTITY, "field_key": "my_field"})
        assert delete.status_code == 200
        assert not DataDict.objects.filter(id=mine.id).exists()

    def test_platform_row_still_editable_and_deletable(self):
        row = self._row(owner=None, scope="platform", label="平台记录")
        put = self._put(self._put_body(row, label="平台记录(改)"))
        assert put.status_code == 200
        row.refresh_from_db()
        assert row.label == "平台记录(改)"
        delete = self._delete({"id": row.id, "entity_type": _ENTITY, "field_key": "my_field"})
        assert delete.status_code == 200
        assert not DataDict.objects.filter(id=row.id).exists()

    def test_row_lookup_reuses_the_reader_side_scoped_queryset(self):
        """归属校验不新写规则：行定位调用读侧同一份 get_scoped_queryset。"""
        mine = self._row(owner=self.staff, label="我的关键字")
        real = dict_views.get_scoped_queryset
        with patch.object(dict_views, "get_scoped_queryset", wraps=real) as scoped:
            resp = self._put(self._put_body(mine, label="我的关键字(改)"))
        assert resp.status_code == 200
        assert scoped.call_args.args[:2] == (DataDict, self.staff)
        assert scoped.call_args.kwargs.get("entity_type") == _ENTITY


class DictWriteGateRegressionTest(DictWriteScopeTestBase):
    """既有语义不回归：权限门只认 is_staff；无 id 的二元定位路径不变。"""

    def test_non_staff_still_forbidden(self):
        mine = self._row(owner=self.staff, label="我的关键字")
        client = self.auth_client(UserFactory())
        assert self._put(self._put_body(mine, label="x"), client=client).status_code == 403
        assert (
            self._delete(
                {"id": mine.id, "entity_type": _ENTITY, "field_key": "my_field"}, client=client
            ).status_code
            == 403
        )
        mine.refresh_from_db()
        assert mine.label == "我的关键字"

    def test_field_key_lookup_path_still_works(self):
        row = self._row(owner=self.staff, label="单条记录")
        resp = self.client.delete(
            _URL, {"entity_type": _ENTITY, "field_key": "my_field"}, format="json"
        )
        assert resp.status_code == 200
        assert not DataDict.objects.filter(id=row.id).exists()

    def test_field_key_lookup_still_rejects_ambiguous_rows(self):
        self._row(owner=self.staff, label="记录甲")
        self._row(owner=self.staff, label="记录乙")
        resp = self.client.delete(
            _URL, {"entity_type": _ENTITY, "field_key": "my_field"}, format="json"
        )
        assert resp.status_code == 422
        assert DataDict.objects.filter(field_key="my_field").count() == 2

    def test_field_key_lookup_cannot_reach_other_users_row(self):
        self._row(owner=self.other_staff, label="他人关键字")
        resp = self.client.delete(
            _URL, {"entity_type": _ENTITY, "field_key": "my_field"}, format="json"
        )
        # 他人记录不参与定位 → 落到"不存在"（与不存在同一形态）
        assert resp.status_code == 404
        assert DataDict.objects.filter(field_key="my_field").count() == 1


class ScopedQuerysetContractTest(ApiTestCase):
    """写侧复用读侧那一份：scope 三档的归属判定与读侧逐条一致。"""

    def setUp(self):
        self.staff = StaffUserFactory()
        self.other = StaffUserFactory()

    def test_platform_always_visible_personal_only_owner(self):
        mine = DataDict.objects.create(
            entity_type=_ENTITY,
            field_key="k1",
            field_type="text",
            label="我",
            source="custom",
            scope="personal",
            owner_id=str(self.staff.pk),
        )
        theirs = DataDict.objects.create(
            entity_type=_ENTITY,
            field_key="k1",
            field_type="text",
            label="他",
            source="custom",
            scope="personal",
            owner_id=str(self.other.pk),
        )
        platform = DataDict.objects.create(
            entity_type=_ENTITY,
            field_key="k1",
            field_type="text",
            label="平台",
            source="custom",
            scope="platform",
            owner_id=None,
        )
        visible = set(
            get_scoped_queryset(DataDict, self.staff, entity_type=_ENTITY).values_list(
                "id", flat=True
            )
        )
        assert visible == {mine.id, platform.id}
        assert theirs.id not in visible
