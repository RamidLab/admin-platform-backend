"""RBAC 模块测试：菜单管理"""

from apps.tests.base import ApiTestCase
from apps.tests.factories import RouteMenuFactory, SuperUserFactory


class TestMenuCRUD(ApiTestCase):
    """菜单管理测试：CRUD / 树 / 重复名称 / 非激活过滤。"""

    def setUp(self):
        super().setUp()
        self.admin = SuperUserFactory()
        self.client = self.auth_client(self.admin)

    # ── 列表 ──

    def test_list_empty(self):
        from platform_core.rbac_module.models import RouteMenu

        RouteMenu.objects.all().delete()
        resp = self.client.get("/api/rbac/admin/menus")
        assert resp.status_code == 200

    def test_list_with_data(self):
        RouteMenuFactory(title="首页", name="Home", path="/home")
        resp = self.client.get("/api/rbac/admin/menus")
        assert resp.status_code == 200
        assert len(resp.data["data"]) >= 1

    # ── 树 ──

    def test_menu_tree_flat(self):
        RouteMenuFactory(title="A", name="A", path="/a")
        RouteMenuFactory(title="B", name="B", path="/b")
        resp = self.client.get("/api/rbac/admin/menus/tree")
        assert resp.status_code == 200
        assert len(resp.data["data"]) == 2
        for node in resp.data["data"]:
            assert node["children"] is None

    def test_menu_tree_nested(self):
        parent = RouteMenuFactory(title="系统", name="Sys", path="/sys")
        RouteMenuFactory(title="角色", name="Roles", path="/roles", parent=parent)
        RouteMenuFactory(title="菜单", name="Menus", path="/menus", parent=parent)
        resp = self.client.get("/api/rbac/admin/menus/tree")
        assert resp.status_code == 200
        root = resp.data["data"][0]
        assert root["children"] is not None
        assert len(root["children"]) == 2

    def test_menu_tree_filters_inactive(self):
        RouteMenuFactory(title="可见", name="Vis", path="/vis", is_active=True)
        RouteMenuFactory(title="隐藏", name="Hid", path="/hid", is_active=False)
        resp = self.client.get("/api/rbac/admin/menus/tree")
        titles = [n["title"] for n in resp.data["data"]]
        assert "可见" in titles
        assert "隐藏" not in titles

    # ── 创建 ──

    def test_create_menu(self):
        resp = self.client.post(
            "/api/rbac/admin/menus",
            {"title": "新菜单", "name": "NewMenu", "path": "/new"},
            format="json",
        )
        assert resp.status_code == 200

    def test_create_duplicate_name(self):
        RouteMenuFactory(name="DupMenu", path="/a")
        resp = self.client.post(
            "/api/rbac/admin/menus",
            {"title": "重复", "name": "DupMenu", "path": "/b"},
            format="json",
        )
        assert resp.status_code != 200

    def test_create_with_parent(self):
        parent = RouteMenuFactory(title="父", name="Parent", path="/parent")
        resp = self.client.post(
            "/api/rbac/admin/menus",
            {"title": "子", "name": "Child", "path": "/child", "parent_id": parent.id},
            format="json",
        )
        assert resp.status_code == 200

    # ── 更新 ──

    def test_update_menu(self):
        menu = RouteMenuFactory(title="旧", name="Old", path="/old")
        resp = self.client.put(
            f"/api/rbac/admin/menus/{menu.id}",
            {"title": "新标题", "name": menu.name, "path": menu.path},
            format="json",
        )
        assert resp.status_code == 200

    # ── 删除 ──

    def test_delete_menu(self):
        menu = RouteMenuFactory(title="待删", name="Del", path="/del")
        resp = self.client.delete(f"/api/rbac/admin/menus/{menu.id}")
        assert resp.status_code == 200
