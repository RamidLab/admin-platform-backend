"""TokenValidateView 只读校验安全测试（防"未验签载荷换有效 token"回归锚点）。

背景：旧实现用 verify=False 解析 token 后据载荷重签有效 token，攻击者可零凭证
伪造任意 user_id/过期 exp 换取有效签名 token（账户接管）。
修复后该端点只做「签名 + 类型 + 过期 + 黑名单 + 用户活跃」校验并返回权限数据，
绝不签发/续签 token；需要新 token 走 /api/auth/refresh。
"""

import base64
import json
import time
import uuid
from datetime import timedelta

from apps.tests.base import ApiTestCase
from apps.tests.factories import UserFactory
from platform_core.auth_module.tokens import AccessTokenWithRoles


def _b64url(obj) -> str:
    raw = json.dumps(obj, separators=(",", ":")).encode()
    return base64.urlsafe_b64encode(raw).rstrip(b"=").decode()


class TestTokenValidateReadOnly(ApiTestCase):
    """正常路径：校验通过返回用户数据，且绝不返回 new_access_token。"""

    def setUp(self):
        super().setUp()
        # 默认缓存存 validate 的 60s 结果，user_permissions 存权限快照，两者都按用户 pk
        # 复用；TestCase 回滚会让相邻用例撞同一个 pk，必须一起清。
        from django.core.cache import cache, caches

        cache.clear()
        caches["user_permissions"].clear()

    def _bearer(self, token_str: str):
        from rest_framework.test import APIClient

        client = APIClient()
        client.credentials(HTTP_AUTHORIZATION=f"Bearer {token_str}")
        return client

    def test_valid_token_returns_user_data_without_reissue(self):
        user = UserFactory()
        client = self.auth_client(user)  # 有效 access token（15min）
        resp = client.get("/api/auth/validate")
        assert resp.status_code == 200
        data = resp.data["data"]
        assert data["user_id"] == user.pk
        assert "permissions" in data
        assert "team_ids" in data
        assert "new_access_token" not in data

        # 二次请求走 60s 缓存，同样不得出现续签字段
        resp2 = client.get("/api/auth/validate")
        assert resp2.status_code == 200
        assert "new_access_token" not in resp2.data["data"]

    def test_near_expiry_token_still_valid_but_no_reissue(self):
        """原攻击触发条件（exp<300s）不再产生新 token。"""
        user = UserFactory()
        token = AccessTokenWithRoles()
        token["user_id"] = user.pk
        token["username"] = user.username
        token.set_exp(lifetime=timedelta(seconds=120))  # 即将过期但未过期
        token_str = str(token)

        resp = self._bearer(token_str).get("/api/auth/validate")
        assert resp.status_code == 200
        assert "new_access_token" not in resp.data["data"]

    def test_missing_authorization_rejected(self):
        resp = self.client.get("/api/auth/validate")
        assert resp.status_code == 401

    def test_garbage_token_rejected(self):
        resp = self._bearer("not.a.jwt").get("/api/auth/validate")
        assert resp.status_code == 401


class TestTokenValidateForgeryRejected(ApiTestCase):
    """攻击面回归：一切未验签载荷一律 401（原漏洞核心断言）。"""

    def setUp(self):
        super().setUp()
        # 默认缓存存 validate 的 60s 结果，user_permissions 存权限快照，两者都按用户 pk
        # 复用；TestCase 回滚会让相邻用例撞同一个 pk，必须一起清。
        from django.core.cache import cache, caches

        cache.clear()
        caches["user_permissions"].clear()

    def _bearer(self, token_str: str):
        from rest_framework.test import APIClient

        client = APIClient()
        client.credentials(HTTP_AUTHORIZATION=f"Bearer {token_str}")
        return client

    def test_forged_token_with_arbitrary_signature_rejected(self):
        """伪造 header.payload + 任意尾（无密钥签名）→ 必须 401。"""
        victim = UserFactory()
        now = int(time.time())
        forged = ".".join(
            [
                _b64url({"alg": "HS256", "typ": "JWT"}),
                _b64url(
                    {
                        "token_type": "access",
                        "exp": now + 3600,  # 攻击载荷常把 exp 放“未来”
                        "iat": now,
                        "jti": uuid.uuid4().hex,
                        "user_id": victim.pk,
                        "username": victim.username,
                        "roles": [],
                    }
                ),
                "A" * 43,  # 任意 32 字节伪签名
            ]
        )
        resp = self._bearer(forged).get("/api/auth/validate")
        assert resp.status_code == 401

    def test_forged_token_expired_claim_no_longer_triggers_reissue(self):
        """原攻击用“exp 已过期”触发续签，修复后同样 401。"""
        victim = UserFactory()
        now = int(time.time())
        forged = ".".join(
            [
                _b64url({"alg": "HS256", "typ": "JWT"}),
                _b64url(
                    {
                        "token_type": "access",
                        "exp": now - 100,
                        "iat": now - 600,
                        "jti": uuid.uuid4().hex,
                        "user_id": victim.pk,
                        "username": victim.username,
                        "roles": [],
                    }
                ),
                "A" * 43,
            ]
        )
        resp = self._bearer(forged).get("/api/auth/validate")
        assert resp.status_code == 401

    def test_tampered_signature_rejected(self):
        user = UserFactory()
        good = (
            str(AccessTokenWithRoles.for_user(user))
            if hasattr(AccessTokenWithRoles, "for_user")
            else None
        )
        if good is None:
            token = AccessTokenWithRoles()
            token["user_id"] = user.pk
            token["username"] = user.username
            good = str(token)
        header, payload, sig = good.split(".")
        bad_sig = ("B" if sig[0] != "B" else "A") + sig[1:]
        resp = self._bearer(f"{header}.{payload}.{bad_sig}").get("/api/auth/validate")
        assert resp.status_code == 401


class TestTokenValidateLifecycle(ApiTestCase):
    """用户状态与黑名单维度。"""

    def setUp(self):
        super().setUp()
        # 默认缓存存 validate 的 60s 结果，user_permissions 存权限快照，两者都按用户 pk
        # 复用；TestCase 回滚会让相邻用例撞同一个 pk，必须一起清。
        from django.core.cache import cache, caches

        cache.clear()
        caches["user_permissions"].clear()

    def _bearer(self, token_str: str):
        from rest_framework.test import APIClient

        client = APIClient()
        client.credentials(HTTP_AUTHORIZATION=f"Bearer {token_str}")
        return client

    def test_expired_token_rejected(self):
        user = UserFactory()
        token = AccessTokenWithRoles()
        token["user_id"] = user.pk
        token["username"] = user.username
        token.set_exp(lifetime=timedelta(seconds=-60))
        resp = self._bearer(str(token)).get("/api/auth/validate")
        assert resp.status_code == 401

    def test_blacklisted_token_rejected(self):
        user = UserFactory()
        token = AccessTokenWithRoles()
        token["user_id"] = user.pk
        token["username"] = user.username
        token["jti"] = uuid.uuid4().hex
        token.blacklist()
        resp = self._bearer(str(token)).get("/api/auth/validate")
        assert resp.status_code == 401

    def test_deleted_user_rejected(self):
        user = UserFactory()
        from django.contrib.auth import get_user_model

        User = get_user_model()
        token = AccessTokenWithRoles()
        token["user_id"] = user.pk
        token["username"] = user.username
        User.objects.filter(pk=user.pk).delete()
        resp = self._bearer(str(token)).get("/api/auth/validate")
        assert resp.status_code == 401

    def test_inactive_user_rejected(self):
        user = UserFactory()
        user.is_active = False
        user.save()
        token = AccessTokenWithRoles()
        token["user_id"] = user.pk
        token["username"] = user.username
        resp = self._bearer(str(token)).get("/api/auth/validate")
        assert resp.status_code == 401

    def test_refresh_token_in_access_slot_rejected(self):
        """refresh token 冒充 access → 类型不符 → 401。"""
        user = UserFactory()
        from rest_framework_simplejwt.tokens import RefreshToken

        refresh = RefreshToken.for_user(user)
        resp = self._bearer(str(refresh)).get("/api/auth/validate")
        assert resp.status_code == 401
