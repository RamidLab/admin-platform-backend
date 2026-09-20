from __future__ import annotations

from rest_framework_simplejwt.tokens import AccessToken, BlacklistMixin
from rest_framework_simplejwt.tokens import RefreshToken as BaseRefreshToken


class RefreshTokenWithRoles(BaseRefreshToken):
    """扩展 JWT claims，加入 roles 和 username。"""

    @classmethod
    def for_user(cls, user):
        token = super().for_user(user)
        if hasattr(user, "info"):
            token["roles"] = list(user.info.roles.values_list("code", flat=True))
        token["username"] = user.username
        return token


class AccessTokenWithRoles(BlacklistMixin, AccessToken):
    """扩展 AccessToken，加入黑名单检查。"""

    pass
