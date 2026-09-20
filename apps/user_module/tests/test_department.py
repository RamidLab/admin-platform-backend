"""用户模块测试：部门管理"""

from apps.tests.base import ApiTestCase
from apps.tests.factories import DepartmentFactory, SuperUserFactory, UserFactory


class TestDepartmentCRUD(ApiTestCase):
    """部门管理测试：CRUD / 树结构 / 重复 / 非 staff 拒绝。"""

    def setUp(self):
        super().setUp()
        self.admin = SuperUserFactory()
        self.client = self.auth_client(self.admin)

    def test_list_empty(self):
        resp = self.client.get("/api/user/admin/departments")
        assert resp.status_code == 200
        assert resp.data["data"] == []

    def test_list_with_data(self):
        DepartmentFactory(name="技术部", code="tech")
        DepartmentFactory(name="产品部", code="prod")
        resp = self.client.get("/api/user/admin/departments")
        assert resp.status_code == 200
        assert len(resp.data["data"]) == 2

    def test_create_department(self):
        resp = self.client.post(
            "/api/user/admin/departments", {"name": "财务部", "code": "finance"}, format="json"
        )
        assert resp.status_code == 200
        assert resp.data["data"]["code"] == "finance"

    def test_create_duplicate_code(self):
        DepartmentFactory(code="dup")
        resp = self.client.post(
            "/api/user/admin/departments", {"name": "重复", "code": "dup"}, format="json"
        )
        assert resp.status_code != 200

    def test_get_detail(self):
        dept = DepartmentFactory(name="安保部", code="sec")
        resp = self.client.get(f"/api/user/admin/departments/{dept.id}")
        assert resp.status_code == 200
        assert resp.data["data"]["name"] == "安保部"

    def test_update_department(self):
        dept = DepartmentFactory(name="旧名", code="old")
        resp = self.client.put(
            f"/api/user/admin/departments/{dept.id}",
            {"name": "新名", "description": "updated"},
            format="json",
        )
        assert resp.status_code == 200

    def test_delete_empty_department(self):
        dept = DepartmentFactory()
        resp = self.client.delete(f"/api/user/admin/departments/{dept.id}")
        assert resp.status_code == 200

    def test_delete_with_children_denied(self):
        parent = DepartmentFactory(name="总部", code="head")
        DepartmentFactory(name="分部", code="sub", parent=parent)
        resp = self.client.delete(f"/api/user/admin/departments/{parent.id}")
        assert resp.status_code != 200

    def test_tree_structure(self):
        parent = DepartmentFactory(name="CEO", code="ceo")
        DepartmentFactory(name="CTO", code="cto", parent=parent)
        DepartmentFactory(name="CFO", code="cfo", parent=parent)
        resp = self.client.get("/api/user/admin/departments")
        assert resp.status_code == 200
        data = resp.data["data"]
        assert len(data) == 1
        assert data[0]["children"] is not None
        assert len(data[0]["children"]) == 2

    def test_non_staff_denied(self):
        user = UserFactory()
        client = self.auth_client(user)
        resp = client.get("/api/user/admin/departments")
        assert resp.status_code == 403
