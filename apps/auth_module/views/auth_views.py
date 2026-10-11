__all__ = [
    "LoginView",
    "LogoutView",
    "RefreshView",
    "CsrfView",
    "TokenValidateView",
    "UserAuthCodesView",
]

import logging

from django.conf import settings
from django.core.cache import cache
from django.middleware.csrf import get_token
from rest_framework.permissions import IsAuthenticated
from rest_framework.request import Request
from rest_framework.response import Response
from rest_framework.views import APIView
from rest_framework_simplejwt.authentication import JWTAuthentication
from rest_framework_simplejwt.exceptions import InvalidToken, TokenError
from rest_framework_simplejwt.serializers import TokenRefreshSerializer

from apps.auth_module.models import Device
from apps.auth_module.services import AuthService
from apps.core.errors.codes import Errcode
from apps.core.response import resp
from apps.rbac_module.services import RBACService
from apps.user_module.services import get_user_team_ids

from .base_views import AuthBaseViewMixin

logger = logging.getLogger(__name__)

_REFRESH_COOKIE = "refresh_token"
_REFRESH_MAX_AGE = 7 * 86400  # 7 days
_REFRESH_PATH = "/api/auth/refresh"


def _set_refresh_cookie(response: Response, token: str):
    response.set_cookie(
        _REFRESH_COOKIE,
        token,
        httponly=True,
        secure=settings.REFRESH_COOKIE_SECURE,
        samesite="Strict",
        max_age=_REFRESH_MAX_AGE,
        path=_REFRESH_PATH,
    )


def _delete_refresh_cookie(response: Response):
    response.delete_cookie(_REFRESH_COOKIE, path=_REFRESH_PATH)


class LoginView(AuthBaseViewMixin, APIView):
    """用户端：登录（本地账号，启用 LDAP 时含域账号）。accessToken 返回 JSON，refreshToken 写入 HttpOnly Cookie。"""

    submodule_code = "00"
    submodule_name = "登录"

    authentication_classes = []
    permission_classes = []

    def post(self, request: Request, **kwargs) -> Response:
        self.view_log(request, **kwargs)
        data = request.data
        if not isinstance(data, dict):
            return resp(code=Errcode.CLIENT_INVALID_PARAMS, msg="请求体格式错误")
        username = data.get("username", "")
        password = data.get("password", "")

        if not username or not password:
            return resp(code=Errcode.CLIENT_MISSING_PARAMS)

        tokens = AuthService.login(request, username, password)
        response = resp(
            data={
                "accessToken": tokens["accessToken"],
                "deviceIdentifier": tokens["deviceIdentifier"],
            },
            code=Errcode.SUCCESS,
            msg="登录成功",
        )
        _set_refresh_cookie(response, tokens["refreshToken"])
        return response


class LogoutView(AuthBaseViewMixin, APIView):
    """用户端：登出，黑名单当前 refreshToken。需 JWT 认证。"""

    submodule_code = "00"
    submodule_name = "登出"

    authentication_classes = [JWTAuthentication]
    permission_classes = [IsAuthenticated]

    def delete(self, request: Request, **kwargs) -> Response:
        self.view_log(request, **kwargs)
        device_identifier = request.headers.get("X-Device-Identifier")
        if not device_identifier:
            return resp(code=Errcode.CLIENT_MISSING_PARAMS, msg="缺少设备标识")

        AuthService.logout(request)
        response = resp(code=Errcode.SUCCESS, msg="成功退出登录")
        _delete_refresh_cookie(response)
        return response

    def post(self, request: Request, **kwargs) -> Response:
        """前端使用 POST 方法登出，委托给 delete 处理。"""
        return self.delete(request, **kwargs)


class RefreshView(AuthBaseViewMixin, APIView):
    """用户端：刷新 accessToken。refreshToken 从 HttpOnly Cookie 读取，新 cookie 重新写入。"""

    submodule_code = "00"
    submodule_name = "刷新令牌"

    authentication_classes = []
    permission_classes = []

    def post(self, request: Request, *args, **kwargs) -> Response:
        self.view_log(request, *args, **kwargs)

        # 从 HttpOnly Cookie 读取 refresh token
        refresh_token = request.COOKIES.get(_REFRESH_COOKIE)
        if not refresh_token:
            return resp(code=Errcode.AUTH_TOKEN_INVALID, msg="缺少 refresh token")

        # 轮换 + 旧 token 黑名单由 TokenRefreshSerializer 内部处理
        serializer = TokenRefreshSerializer(data={"refresh": refresh_token})
        try:
            serializer.is_valid(raise_exception=True)
        except TokenError as e:
            logger.warning("Refresh token 验证失败: %s (token前8位: %s)", e, refresh_token[:8])
            raise InvalidToken(e.args[0]) from e
        data = serializer.validated_data

        # 刷新成功后更新 Device 记录的 token_jti
        device_identifier = request.headers.get("X-Device-Identifier")
        new_refresh = data.get("refresh")
        if device_identifier and new_refresh:
            from typing import cast

            from rest_framework_simplejwt.settings import api_settings
            from rest_framework_simplejwt.state import token_backend
            from rest_framework_simplejwt.tokens import Token

            try:
                # 新 token 是本进程用自家 SIGNING_KEY 刚签出来的（入参那枚已由 serializer
                # 完整校验），正常验签必然通过——不需要 verify=False。万一解不开，下面
                # except 会记日志并跳过更新，好过去盲信一个未校验的载荷。
                payload = token_backend.decode(cast(Token, new_refresh))
                new_jti = payload.get("jti")
                # 本视图是**匿名**的（access token 往往已过期，不能要求带鉴权头），所以
                # "这次刷新属于谁"只能从 token 自身的 user_id 声明取。
                owner_id = payload.get(api_settings.USER_ID_CLAIM)
                if not new_jti or owner_id is None:
                    logger.warning("刷新后未能从新 refresh token 取到 jti/user_id，跳过 Device 更新")
                else:
                    updated = Device.objects.filter(
                        user_id=owner_id, device_identifier=device_identifier
                    ).update(token_jti=new_jti)
                    if not updated:
                        # 命中 0 行不是可以忽略的噪音：token_jti 停在旧值，注销链路就会
                        # 拉黑错误的令牌。静默无操作正是这个 bug 能长期潜伏的原因。
                        logger.warning(
                            "刷新后 Device token_jti 未更新：user_id=%s 无 device_identifier=%s 的设备记录",
                            owner_id,
                            device_identifier,
                        )
            except Exception as e:
                logger.exception("Device JTI 更新失败: %s", e)

        result = resp(
            data={"accessToken": data.get("access")},
            code=Errcode.SUCCESS,
        )
        if data.get("refresh"):
            _set_refresh_cookie(result, data["refresh"])
        return result


class CsrfView(AuthBaseViewMixin, APIView):
    """用户端：返回 CSRF Token。"""

    submodule_code = "00"
    submodule_name = "CsrfToken"

    authentication_classes = []
    permission_classes = []

    scope_type = "PERSONAL"

    def get(self, request: Request, **kwargs) -> Response:
        self.view_log(request, **kwargs)
        token = get_token(request)
        return resp(data={"CsrfToken": token}, code=Errcode.SUCCESS)


class TokenValidateView(AuthBaseViewMixin, APIView):
    """Token 校验接口（只读），供 MCP 服务转发校验 JWT 有效性、黑名单、权限、数据范围。

    只读校验，绝不签发/续签 token：签名无效、已过期或已入黑名单一律 401。
    需要新 access token 请走 /api/auth/refresh（HttpOnly refresh cookie 轮换），
    避免"携带任意未验签载荷即可换取有效签名 token"的伪造风险。
    """

    submodule_code = "00"
    submodule_name = "Token校验"

    # 禁用自动认证，手动解析 token（以便统一返回 401 并显式校验黑名单）
    authentication_classes = []
    permission_classes = []

    def get(self, request: Request, **kwargs) -> Response:
        self.view_log(request, **kwargs)

        auth_header = request.META.get("HTTP_AUTHORIZATION", "")
        if not auth_header.startswith("Bearer "):
            return resp(code=Errcode.AUTH_NOT_AUTHENTICATED, http_status=401)

        token_str = auth_header[7:]

        # 强制完整校验（签名 + 类型 + 过期 + 黑名单）：默认 verify=True
        try:
            from apps.auth_module.tokens import AccessTokenWithRoles

            token = AccessTokenWithRoles(token_str)
        except TokenError:
            return resp(code=Errcode.AUTH_NOT_AUTHENTICATED, http_status=401)

        user_id = token.get("user_id")
        if not user_id:
            return resp(code=Errcode.AUTH_NOT_AUTHENTICATED, http_status=401)

        # 获取用户
        from django.contrib.auth import get_user_model

        User = get_user_model()
        try:
            user = User.objects.get(pk=user_id)
        except User.DoesNotExist:
            return resp(code=Errcode.AUTH_NOT_AUTHENTICATED, http_status=401)

        # 检查用户是否活跃
        if not user.is_active:
            return resp(code=Errcode.AUTH_NOT_AUTHENTICATED, http_status=401)

        # 权限/团队数据 60s 缓存。token 的有效性/黑名单已在缓存前完成校验，
        # 因此缓存只复用"用户数据"，不会放行已失效 token。
        cache_key = f"auth:validate:{user.pk}"
        cached = cache.get(cache_key)
        if cached is not None:
            return resp(data=cached, code=Errcode.SUCCESS)

        # 构建用户数据
        roles = (
            list(user.info.roles.values_list("code", flat=True)) if hasattr(user, "info") else []
        )
        all_perms = RBACService.get_user_permissions(user=user)
        _prefixes = tuple(s["prefix"] for s in settings.MCP_SERVICES.values())
        mcp_perms = {k: v for k, v in all_perms.items() if k.startswith(_prefixes)}

        data = {
            "user_id": user.pk,
            "username": getattr(user, "username", ""),
            "is_superuser": getattr(user, "is_superuser", False),
            "is_staff": getattr(user, "is_staff", False),
            "roles": roles,
            "permissions": mcp_perms,
            # 用户所属部门（团队）ID 列表（含下级部门），供 MCP 服务端做部门数据范围过滤
            "team_ids": get_user_team_ids(user),
        }

        cache.set(cache_key, data, timeout=60)
        return resp(data=data, code=Errcode.SUCCESS)


class UserAuthCodesView(AuthBaseViewMixin, APIView):
    """返回当前用户的权限码列表（string[]），供前端 accessCodes 使用。"""

    submodule_code = "05"
    submodule_name = "用户权限码"

    authentication_classes = [JWTAuthentication]

    def get(self, request: Request, **kwargs) -> Response:
        self.view_log(request, **kwargs)
        perms = RBACService.get_user_permissions(request.user)
        codes = list(perms.keys())
        return resp(data=codes, code=Errcode.SUCCESS)
