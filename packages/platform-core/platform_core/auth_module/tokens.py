from __future__ import annotations

from rest_framework_simplejwt.tokens import AccessToken, BlacklistMixin
from rest_framework_simplejwt.tokens import RefreshToken as BaseRefreshToken

from platform_core.core.tenant_context import scoped_role_codes, tenant_for_user


class RefreshTokenWithRoles(BaseRefreshToken):
    """扩展 JWT claims：加入角色、用户名与所属租户。"""

    @classmethod
    def for_user(cls, user):
        token = super().for_user(user)
        if hasattr(user, "info"):
            token["roles"] = scoped_role_codes(user, tenant_id=tenant_for_user(user))
        token["username"] = user.username
        token["tenant_id"] = tenant_for_user(user)
        return token


class AccessTokenWithRoles(BlacklistMixin, AccessToken):
    """扩展 AccessToken，加入黑名单检查。"""
