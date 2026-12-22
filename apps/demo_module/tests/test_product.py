"""示例域 API 测试 —— 商品 CRUD + 权限闭环。

这批用例同时是"怎么写测试"的样板：内存 SQLite、零外部服务、
用 ApiTestCase.auth_client 直接签发 JWT，跑完整 HTTP 栈。
"""

from django.core.cache import caches
from django.core.management import call_command

from apps.demo_module.models import Product
from apps.tests.base import ApiTestCase
from apps.tests.factories import StaffUserFactory, SuperUserFactory, UserFactory
from platform_core.rbac_module.models import Permission, Role, RolePermission, UserRole


class ProductApiTest(ApiTestCase):
    """商品接口的正向链路。"""

    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        # 权限码由视图声明扫描生成，"授权后可访问"这条用例依赖它
        call_command("init_permissions")

    def setUp(self):
        super().setUp()
        self.superuser = SuperUserFactory.create()
        Product.objects.create(code="SKU-EXIST", name="已存在商品", category=1, price="9.90")

    def test_anonymous_rejected(self):
        response = self.client.get("/api/demo/products")
        self.assertIn(response.status_code, (401, 403))

    def test_superuser_can_list(self):
        client = self.auth_client(self.superuser)
        response = client.get("/api/demo/products")
        self.assertEqual(response.status_code, 200)
        body = response.json()
        self.assertEqual(body["code"], 0)
        self.assertEqual(body["data"]["total"], 1)
        self.assertEqual(body["data"]["items"][0]["code"], "SKU-EXIST")
        # 枚举直接下发给前端，省掉前端映射表
        self.assertTrue(body["data"]["category_options"])

    def test_superuser_create_update_delete(self):
        client = self.auth_client(self.superuser)

        created = client.post(
            "/api/demo/products",
            {"code": "SKU-NEW", "name": "新商品", "category": 2, "price": "199.00", "stock": 5},
            format="json",
        )
        self.assertEqual(created.status_code, 200)
        self.assertEqual(Product.objects.filter(code="SKU-NEW").count(), 1)

        updated = client.put(
            "/api/demo/products/SKU-NEW",
            {"name": "改名了", "category": 2, "price": "99.00", "stock": 1, "is_active": False},
            format="json",
        )
        self.assertEqual(updated.status_code, 200)
        product = Product.objects.get(code="SKU-NEW")
        self.assertEqual(product.name, "改名了")
        self.assertFalse(product.is_active)

        deleted = client.delete("/api/demo/products/SKU-NEW")
        self.assertEqual(deleted.status_code, 200)
        self.assertFalse(Product.objects.filter(code="SKU-NEW").exists())

    def test_duplicate_code_rejected(self):
        client = self.auth_client(self.superuser)
        response = client.post(
            "/api/demo/products", {"code": "SKU-EXIST", "name": "重号"}, format="json"
        )
        self.assertIn(response.status_code, (400, 422))

    def test_detail_not_found(self):
        client = self.auth_client(self.superuser)
        response = client.get("/api/demo/products/SKU-MISSING")
        self.assertEqual(response.status_code, 404)


class ProductPermissionTest(ApiTestCase):
    """权限码 → 角色 → 可访问：RBAC 在业务模块上的实际生效方式。"""

    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        call_command("init_permissions")

    def setUp(self):
        super().setUp()
        # 普通管理员（is_staff=True）但没有商品权限码
        self.staff = StaffUserFactory.create()
        self.plain = UserFactory.create()

    def test_staff_without_permission_forbidden(self):
        client = self.auth_client(self.staff)
        response = client.get("/api/demo/products")
        self.assertEqual(response.status_code, 403)

    def test_granted_role_opens_endpoint(self):
        perm = Permission.objects.get(code="AC_202001")  # 商品列表：20+20+01(list)
        role = Role.objects.create(code="DEMO_PRODUCT", name="商品操作员")
        RolePermission.objects.create(role=role, permission=perm)
        UserRole.objects.create(user_info=self.staff.info, role=role)
        caches["user_permissions"].clear()  # 权限集带缓存，授权后要失效

        client = self.auth_client(self.staff)
        response = client.get("/api/demo/products")
        self.assertEqual(response.status_code, 200)

    def test_non_staff_rejected_before_permission_check(self):
        # 非 staff 且未声明权限码：ProductListView 的 permission_classes 已显式设为
        # ActionPermission，按 AC_* 缺失直接 403（不依赖 AdminBaseViewMixin 的 is_staff 门槛）
        client = self.auth_client(self.plain)
        response = client.get("/api/demo/products")
        self.assertEqual(response.status_code, 403)
