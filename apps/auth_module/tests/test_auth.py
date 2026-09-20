"""认证模块测试"""

from typing import cast

from rest_framework_simplejwt.tokens import RefreshToken, Token

from apps.tests.base import ApiTestCase
from apps.tests.factories import UserFactory
from apps.user_module.models import AuthSourceChoices


class TestRefresh(ApiTestCase):
    """刷新令牌测试：正常刷新 / 无效令牌 / 黑名单令牌。"""

    def test_refresh_success(self):
        user = UserFactory()
        refresh = RefreshToken.for_user(user)
        self.client.cookies["refresh_token"] = str(cast(Token, refresh))
        resp = self.client.post("/api/auth/refresh")
        assert resp.status_code == 200
        assert "accessToken" in resp.data["data"]

    def test_refresh_invalid_token(self):
        self.client.cookies["refresh_token"] = "garbage"
        resp = self.client.post("/api/auth/refresh")
        assert resp.status_code == 401

    def test_refresh_blacklisted_token(self):
        user = UserFactory()
        refresh = RefreshToken.for_user(user)
        refresh.blacklist()
        self.client.cookies["refresh_token"] = str(cast(Token, refresh))
        resp = self.client.post("/api/auth/refresh")
        assert resp.status_code == 401


class TestLogout(ApiTestCase):
    """登出测试：缺少设备标识 / 未认证拒绝。"""

    def test_logout_without_device_id(self):
        user = UserFactory()
        client = self.auth_client(user)
        resp = client.delete("/api/auth/logout")
        assert resp.status_code == 422

    def test_logout_unauthorized(self):
        resp = self.client.delete("/api/auth/logout")
        assert resp.status_code == 401


class TestLogin(ApiTestCase):
    """登录测试：参数校验 / 本地账户登录（不依赖 LDAP）。"""

    def test_login_missing_params(self):
        resp = self.client.post("/api/auth/login", {}, format="json")
        assert resp.status_code == 422

    def test_login_missing_password(self):
        resp = self.client.post("/api/auth/login", {"username": "test"}, format="json")
        assert resp.status_code == 422

    def _local_user(self, password: str = "Local@12345"):
        user = UserFactory()
        user.set_password(password)
        user.save()
        info = user.info
        info.auth_source = AuthSourceChoices.LOCAL.value
        info.save(update_fields=["auth_source"])
        return user

    def test_local_account_login_ok(self):
        """零配置路径：本地账户经 ModelBackend 登录，签发双 token。"""
        user = self._local_user()
        resp = self.client.post(
            "/api/auth/login", {"username": user.username, "password": "Local@12345"}, format="json"
        )
        assert resp.status_code == 200, resp.data
        data = resp.data["data"]
        assert data["accessToken"]
        assert data["deviceIdentifier"]
        # refreshToken 只进 HttpOnly cookie（refresh_token），不落响应体
        assert resp.cookies.get("refresh_token")

    def test_local_account_wrong_password_rejected(self):
        user = self._local_user()
        resp = self.client.post(
            "/api/auth/login", {"username": user.username, "password": "wrong"}, format="json"
        )
        assert resp.status_code == 401
