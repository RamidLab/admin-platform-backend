from django.core.cache import caches
from django.core.management import call_command
from rest_framework.test import APITestCase
from rest_framework_simplejwt.tokens import RefreshToken

from platform_core.rbac_module.models import Role


class ApiTestCase(APITestCase):
    """API 测试基类：自动播种角色，提供 auth_client() 简化认证。

    每个用例前清一次权限缓存：权限集按用户主键缓存，而 TestCase 用例间隔会回滚
    数据库、下一个工厂用户会复用同一个主键，不清就会带着上一个用户的权限集跑。
    """

    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        if not Role.objects.exists():
            call_command("init_roles")

    def setUp(self):
        super().setUp()
        caches["user_permissions"].clear()

    @staticmethod
    def auth_client(user):
        from rest_framework.test import APIClient

        client = APIClient()
        refresh = RefreshToken.for_user(user)
        client.credentials(HTTP_AUTHORIZATION=f"Bearer {refresh.access_token}")
        return client

    @staticmethod
    def auth_headers(user):
        refresh = RefreshToken.for_user(user)
        return {"HTTP_AUTHORIZATION": f"Bearer {refresh.access_token}"}
