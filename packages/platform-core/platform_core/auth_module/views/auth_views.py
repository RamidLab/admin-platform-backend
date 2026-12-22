__all__ = [
    "LoginView",
    "LogoutView",
    "RefreshView",
    "CsrfView",
    "TokenValidateView",
    "UserAuthCodesView",
]

import base64
import json
import logging

from django.conf import settings
from django.core.cache import cache
from django.core.exceptions import ObjectDoesNotExist
from django.middleware.csrf import get_token
from rest_framework.permissions import IsAuthenticated
from rest_framework.request import Request
from rest_framework.response import Response
from rest_framework.views import APIView
from rest_framework_simplejwt.authentication import JWTAuthentication
from rest_framework_simplejwt.exceptions import InvalidToken, TokenError
from rest_framework_simplejwt.serializers import TokenRefreshSerializer
from rest_framework_simplejwt.settings import api_settings

from platform_core.auth_module.models import Device
from platform_core.auth_module.services import AuthService
from platform_core.auth_module.tokens import AccessTokenWithRoles
from platform_core.core.errors.codes import Errcode
from platform_core.core.response import resp
from platform_core.rbac_module.services import RBACService
from platform_core.user_module.services import get_user_team_ids

from .base_views import AuthBaseViewMixin

logger = logging.getLogger(__name__)

_REFRESH_COOKIE = "refresh_token"
_REFRESH_PATH = "/api/auth/refresh"


def _set_refresh_cookie(response: Response, token: str):
    # **会话级**（不写 max_age / expires）：随浏览器进程结束而消失。
    # 访问令牌只存 sessionStorage（每页签一份、重启即没），新标签页要靠这枚 cookie 静默续一次
    # 会话；但若把 cookie 写成 7 天持久，"重启浏览器必须重新登录"这条既有语义就会被静默废掉。
    # 两个要求只有"会话级 cookie + 每页签一份的 access token"能同时满足。
    response.set_cookie(
        _REFRESH_COOKIE,
        token,
        httponly=True,
        secure=settings.REFRESH_COOKIE_SECURE,
        samesite="Strict",
        path=_REFRESH_PATH,
    )


def _delete_refresh_cookie(response: Response):
    response.delete_cookie(_REFRESH_COOKIE, path=_REFRESH_PATH)


def _normalize_user_key(value) -> str | None:
    """把 `user_id` 声明归一成可比较的字符串键。

    同一个声明有两种形态：simplejwt 轮换出来的 access token 给的是字符串（`'1'`），
    客户端携带的那枚给的是整数（`1`）。直接比原值会产生**假不一致**，后果是每次正常
    续签都被判成串号、把所有用户踢下线。取不到或形态非法时返回 None（=无法比对）。
    """
    if value is None or isinstance(value, bool):
        return None
    text = str(value).strip()
    return text or None


def _claimed_user_id_from_request(request) -> str | None:
    """取请求头里那枚 access token 声称的 `user_id`（pk 的字符串形态），**仅用于身份比对**。

    不验签、不校验过期：续签端点是匿名的，且此刻携带的 access token 按设计就是已经
    过期的那一枚（正因为过期才会来续签）。它只是客户端"我认为当前会话是谁"的声明，
    判断"cookie 属于谁"的依据是 serializer 完整验签过的 refresh token——两者对不上就
    说明这次续签会把标签页的执行身份换成另一个人。

    ⚠ 解出来的载荷**绝不允许**用于授予访问权限或签发 token，否则就退回"拿未验签载荷
    换有效签名"那类漏洞（见 tests/test_token_validate.py 的回归锚点）。
    """
    header = request.META.get("HTTP_AUTHORIZATION", "")
    if not header.startswith("Bearer "):
        return None
    parts = header[7:].split(".")
    if len(parts) != 3:
        return None
    try:
        payload = parts[1]
        payload += "=" * (-len(payload) % 4)
        claimed = json.loads(base64.urlsafe_b64decode(payload)).get(api_settings.USER_ID_CLAIM)
    except Exception:  # noqa: BLE001 — 解不出载荷按"无法比对"处理，不能因此拒绝合法续签
        return None
    return _normalize_user_key(claimed)


def _cookie_owner_id(access_token_str) -> str | None:
    """取这枚 cookie 的属主 pk（字符串形态，与上面同型才能比）。

    来源是 serializer 刚验签并轮换出来的 access token（本进程用自家 SIGNING_KEY 签出，
    验签必然通过），所以它是可信的"cookie 属于谁"。取不到就返回 None——宁可不做比对，
    也不能因为这道护栏把合法续签拒掉。
    """
    if not access_token_str:
        return None
    try:
        token = AccessTokenWithRoles(str(access_token_str))
    except Exception:  # noqa: BLE001
        logger.warning("续签护栏：轮换后的 access token 解不开，跳过比对")
        return None
    return _normalize_user_key(token.get(api_settings.USER_ID_CLAIM))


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
        # 租户编码：空/PLATFORM 表示平台方；账号允许跨租户重名，靠它区分身份
        tenant_code = data.get("tenantCode") or data.get("tenant_code") or ""

        if not username or not password:
            return resp(code=Errcode.CLIENT_MISSING_PARAMS)

        tokens = AuthService.login(request, username, password, tenant_code=tenant_code)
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
        except ObjectDoesNotExist as e:
            # 签名与有效期都还成立，只是属主已不在这个库里（账号被删）。
            # 对调用方这就是"这枚凭证不再有效"，不是"数据不存在"，更不能把 ORM 原文念出去；
            # 顺手把这枚 cookie 作废（同下面身份不一致那臂），否则每个冷页签都要再撞一次。
            logger.warning("Refresh token 属主已不存在，按无效令牌处理: %s", e)
            gone_resp = resp(
                code=Errcode.AUTH_TOKEN_INVALID,
                msg="会话已失效，请重新登录",
                http_status=401,
            )
            _delete_refresh_cookie(gone_resp)
            return gone_resp
        data = serializer.validated_data

        # ── 身份一致性护栏 ────────────────────────────────
        # cookie 属主取自上面刚验签轮换出来的 access token（可信），请求头里那枚只是客户端
        # "我认为当前会话是谁"的声明（按设计就是过期的一枚，不验签）。两者对不上，就说明
        # 这次续签会把整个标签页的执行身份换成另一个人：界面仍显示原来的名字，数据却全按
        # 另一个人的可见范围出——"登录 A、过一会儿变成 B"正是这么来的。这里拒绝签发并把
        # 那枚旧 cookie 作废，让这台浏览器只剩"重新登录"一条路：把一次静默换人变成一次
        # 看得见的重登。
        owner_id = _cookie_owner_id(data.get("access"))
        claimed_id = _claimed_user_id_from_request(request)
        if owner_id is not None and claimed_id is not None and claimed_id != owner_id:
            logger.warning(
                "续签身份不一致，拒绝签发：cookie 属主=%s 客户端声称=%s", owner_id, claimed_id
            )
            mismatch_resp = resp(
                code=Errcode.AUTH_IDENTITY_MISMATCH, msg="会话身份不一致，请重新登录"
            )
            _delete_refresh_cookie(mismatch_resp)
            return mismatch_resp

        # 刷新成功后更新 Device 记录的 token_jti
        device_identifier = request.headers.get("X-Device-Identifier")
        new_refresh = data.get("refresh")
        if device_identifier and new_refresh:
            from typing import cast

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
                    logger.warning(
                        "刷新后未能从新 refresh token 取到 jti/user_id，跳过 Device 更新"
                    )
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
            from platform_core.auth_module.tokens import AccessTokenWithRoles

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

        # 本视图禁用 DRF 自动认证，需按 token/用户归属手动注入租户上下文
        from platform_core.core.tenant_context import (
            scoped_role_codes,
            set_current_tenant,
            tenant_for_user,
        )

        try:
            raw_claim = token.get("tenant_id")
            claim_tenant = int(raw_claim) if raw_claim is not None else None
        except AttributeError, TypeError, ValueError:
            claim_tenant = None
        tenant_id = claim_tenant if claim_tenant is not None else tenant_for_user(user)
        set_current_tenant(tenant_id)

        # 权限/团队数据 60s 缓存，缓存键按租户隔离。
        cache_key = f"auth:validate:{tenant_id}:{user.pk}:{claim_tenant if claim_tenant is not None else 'n'}"
        cached = cache.get(cache_key)
        if cached is not None:
            return resp(data=cached, code=Errcode.SUCCESS)

        # 构建用户数据
        roles = scoped_role_codes(user, tenant_id=tenant_id) if hasattr(user, "info") else []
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
            "tenant_id": claim_tenant if claim_tenant is not None else tenant_for_user(user),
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
