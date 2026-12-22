"""认证模块测试"""

import base64
import json
from typing import cast

from rest_framework_simplejwt.tokens import RefreshToken, Token

from apps.tests.base import ApiTestCase
from apps.tests.factories import UserFactory
from platform_core.auth_module.models import Device
from platform_core.core.errors.codes import Errcode
from platform_core.user_module.models import AuthSourceChoices


def _jwt_jti(token: str) -> str | None:
    """只读 JWT 中段取 jti——测试不校验签名，也不必走 token_backend 的 verify=False。"""
    payload = token.split(".")[1]
    payload += "=" * (-len(payload) % 4)
    return json.loads(base64.urlsafe_b64decode(payload)).get("jti")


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

    def test_refresh_updates_device_token_jti(self):
        """轮换出新 refresh token 后，`Device.token_jti` 必须跟上这一枚的 jti。

        刷新接口是**匿名**的（`authentication_classes = []`——此刻 access token 往往已经
        过期，不能要求带鉴权头），所以"这次刷新属于哪个用户"只能从 token 自身的 `user_id`
        声明拿。用 `request.user` 过滤会得到 `AnonymousUser`，那次 update 永远命中 0 行、
        又不抛异常，于是 `token_jti` 自首次登录后就停在旧值上。后果不只是数字难看：登出与
        "同设备重复登录时注销旧令牌"都按这个字段去找 token，**实际拉黑的是早已作废的那一枚**。

        新 refresh token 只写进 HttpOnly cookie（不进响应体），所以断言从 cookie 解 jti。
        """
        user = UserFactory()
        ident = "dev-jti-test"
        Device.objects.create(user=user, device_identifier=ident, token_jti="stale-jti")

        refresh = RefreshToken.for_user(user)
        self.client.cookies["refresh_token"] = str(cast(Token, refresh))
        resp = self.client.post("/api/auth/refresh", HTTP_X_DEVICE_IDENTIFIER=ident)

        assert resp.status_code == 200
        cookie = resp.cookies.get("refresh_token")
        assert cookie, "轮换后的 refresh token 应写回 cookie"
        new_jti = _jwt_jti(cookie.value)
        assert new_jti

        device = Device.objects.get(user=user, device_identifier=ident)
        self.assertEqual(
            device.token_jti,
            new_jti,
            "Device.token_jti 没跟上轮换后的新 token——登出/重复登录注销会拉黑错误的令牌",
        )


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


class TestRefreshIdentityGuard(ApiTestCase):
    """续签身份一致性护栏：cookie 属主与请求头声称的属主必须同一个人。

    续签端点是匿名的，"这次续签属于谁"只能由 cookie 里那枚 refresh token 决定；而请求头
    携带的 access token 按设计就是**已过期**的那一枚（正因过期才来续签）。两者对不上，
    就意味着这次续签会把标签页的执行身份换成另一个人——界面仍显示原来的名字，数据却全按
    另一个人的可见范围出。护栏只做比对，绝不允许拿未验签的载荷去授权或签发。
    """

    def _refresh_with(self, cookie_user, *, auth_header: str = ""):
        refresh = RefreshToken.for_user(cookie_user)
        self.client.cookies["refresh_token"] = str(cast(Token, refresh))
        headers = {"HTTP_AUTHORIZATION": auth_header} if auth_header else {}
        return self.client.post("/api/auth/refresh", **headers)

    @staticmethod
    def _bearer_for(user) -> str:
        """别人那枚**未过期**的 access token：护栏只做属主比对，不验签也不看有效期。"""
        return f"Bearer {RefreshToken.for_user(user).access_token}"

    @staticmethod
    def _forged_bearer(user_id) -> str:
        """JWT 形状但没签名的载荷：模拟携带的 access token 已过期/不可验的情况。"""

        def b64(obj):
            raw = base64.urlsafe_b64encode(json.dumps(obj).encode()).decode().rstrip("=")
            return raw

        return f"Bearer {b64({'alg': 'none'})}.{b64({'user_id': user_id})}.{b64({})}"

    def test_refresh_rejects_when_access_token_belongs_to_another_user(self):
        owner = UserFactory()
        other = UserFactory()
        resp = self._refresh_with(owner, auth_header=self._bearer_for(other))

        assert resp.status_code == 401, resp.content
        assert resp.data["code"] == Errcode.AUTH_IDENTITY_MISMATCH.value
        assert not (resp.data.get("data") or {}).get("accessToken"), (
            "身份不一致时绝不能签发新 token"
        )
        # 旧 cookie 必须一并作废：否则这台浏览器每次过期都会重新撞同一次换人
        cookie = resp.cookies.get("refresh_token")
        assert cookie is not None and not cookie.value

    def test_refresh_with_same_user_access_token_still_works(self):
        user = UserFactory()
        resp = self._refresh_with(user, auth_header=self._bearer_for(user))
        assert resp.status_code == 200, resp.content
        assert resp.data["data"]["accessToken"]
        assert resp.cookies.get("refresh_token"), "轮换后的新 token 应写回 cookie"

    def test_refresh_with_unverifiable_access_token_still_works(self):
        """载荷解得出 user_id 但没签名：属主一致就放行（护栏绝不看签名）。"""
        user = UserFactory()
        resp = self._refresh_with(user, auth_header=self._forged_bearer(user.pk))
        assert resp.status_code == 200, resp.content
        assert resp.data["data"]["accessToken"]

    def test_refresh_without_authorization_still_works(self):
        resp = self._refresh_with(UserFactory())
        assert resp.status_code == 200
        assert resp.data["data"]["accessToken"]

    def test_refresh_with_unparsable_authorization_still_works(self):
        resp = self._refresh_with(UserFactory(), auth_header="Bearer not-a-jwt")
        assert resp.status_code == 200
        assert resp.data["data"]["accessToken"]
