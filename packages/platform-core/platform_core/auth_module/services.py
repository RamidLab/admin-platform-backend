__all__ = ["AuthService"]

import logging
from typing import cast

from django.conf import settings
from django.contrib.auth import authenticate
from django.utils import timezone
from rest_framework_simplejwt.exceptions import TokenError
from rest_framework_simplejwt.token_blacklist.models import BlacklistedToken, OutstandingToken
from rest_framework_simplejwt.tokens import Token

from platform_core.auth_module.models import Device, DeviceTypeChoices
from platform_core.auth_module.tokens import RefreshTokenWithRoles as RefreshToken
from platform_core.core.errors.codes import Errcode
from platform_core.core.errors.exceptions import BusinessException
from platform_core.rbac_module.services import RBACService
from utils.get_device import get_device

logger = logging.getLogger(__name__)

device_config = settings.DEVICE_CONFIG


class AuthService:
    """认证服务：账号登录（本地 / 可选域账号）、JWT 签发、设备管理与登出。"""

    @staticmethod
    def cleanup_expired_devices(user, device_type) -> bool:
        """清理用户已过期的设备令牌。

        Args:
            user: Django User 对象。
            device_type: 设备类型（PC / Mobile）。

        Returns:
            bool: 是否清理了至少一个过期设备。
        """
        devices = Device.objects.filter(user=user, device_type=device_type)
        for device in devices:
            try:
                # 查找设备对应的 OutstandingToken
                outstanding_token = OutstandingToken.objects.get(jti=device.token_jti)

                # 如果 token 已过期，则清除该设备
                if timezone.now() > outstanding_token.expires_at:
                    BlacklistedToken.objects.get_or_create(token=outstanding_token)
                    device.delete()
                    return True

            except OutstandingToken.DoesNotExist:
                device.delete()
                return True

        return False

    @staticmethod
    def _resolve_login_user(username: str, tenant_code: str | None):
        """按 (租户编码, 账号) 定位唯一用户。

        账号名允许跨租户重复，登录时先按租户编码锁定租户，再在该租户内找账号：
        - tenant_code 为空/PLATFORM 时落在平台方租户 0；
        - 租户编码不存在或已停用统一按凭证错误处理；
        - 平台历史数据 tenant 为 NULL 时视同租户 0。
        """
        from django.db.models import Q

        from platform_core.tenant_module.models import PLATFORM_TENANT_ID, Tenant
        from platform_core.user_module.models import UserInfo

        raw = str(tenant_code or "").strip()
        if not raw or raw.upper() == "PLATFORM":
            tenant_id = PLATFORM_TENANT_ID
        else:
            tenant = Tenant.objects.filter(code=raw.upper(), status=1).first()
            if tenant is None:
                return None
            tenant_id = tenant.pk

        qs = UserInfo.objects.filter(user__username=username).select_related("user")
        if tenant_id == PLATFORM_TENANT_ID:
            qs = qs.filter(Q(tenant_id=PLATFORM_TENANT_ID) | Q(tenant__isnull=True))
        else:
            qs = qs.filter(tenant_id=tenant_id)
        infos = list(qs.order_by("user_id"))
        if len(infos) > 1:
            logger.warning(
                "登录定位到同租户多条同名账号 username=%s tenant_id=%s，取最小 id=%s",
                username,
                tenant_id,
                infos[0].user_id,
            )
        return infos[0] if infos else None

    @staticmethod
    def login(request, username: str, password: str, tenant_code: str | None = None) -> dict:
        """执行用户登录并签发 JWT。

        1. 按租户编码 + 账号定位用户并校验口令（本地账号直接校验，域账号走可选认证后端）。
        2. 检查设备指纹，处理设备限制。
        3. 清除权限缓存，签发携带 tenant_id claim 的 accessToken + refreshToken。
        """
        from platform_core.user_module.models import AuthSourceChoices

        info = AuthService._resolve_login_user(username, tenant_code)
        if info is None:
            raise BusinessException(Errcode.AUTH_INVALID_CREDENTIALS, msg="用户名或密码错误")
        user = info.user
        if info.auth_source == AuthSourceChoices.LOCAL.value:
            if not user.check_password(password):
                raise BusinessException(Errcode.AUTH_INVALID_CREDENTIALS, msg="用户名或密码错误")
        else:
            authed = authenticate(request=request, username=username, password=password)
            if authed is None or authed.pk != user.pk:
                raise BusinessException(Errcode.AUTH_INVALID_CREDENTIALS, msg="用户名或密码错误")
            user = authed

        if not user.is_active:
            raise BusinessException(Errcode.AUTH_ACCOUNT_DISABLED, msg="账户未激活，请联系管理员")

        # 同一设备重复登录时注销旧令牌
        fingerprint_raw, device_identifier, device_type = get_device(request)

        user_device = Device.objects.filter(user=user, device_identifier=device_identifier).first()

        # 设备已经存在，注销之前的令牌
        if user_device:
            try:
                outstanding_token = OutstandingToken.objects.get(jti=user_device.token_jti)
                BlacklistedToken.objects.get_or_create(token=outstanding_token)
            except OutstandingToken.DoesNotExist:
                pass

        # 防止设备指纹并发导致超限：先清理过期设备，仍超限则**自动淘汰最旧设备**
        # （新登录优先，旧的设备会话自动失效）。避免用户被设备数卡住无法登录——
        # 曾出现 Playwright/测试等反复登录累积设备到上限，导致正常用户登录报
        # "设备数量已达到上限"。
        type_name = DeviceTypeChoices(device_type).name.lower()
        exist_devices = Device.objects.filter(user=user, device_type=device_type).count()
        device_limit = device_config.get(f"max_{type_name}_device_limit", 5)
        if exist_devices >= device_limit:
            AuthService.cleanup_expired_devices(user, device_type)
            # 重新计数；仍超限 → 淘汰最旧设备（保留上限内最新的）
            exist_devices = Device.objects.filter(user=user, device_type=device_type).count()
            if exist_devices >= device_limit:
                oldest = (
                    Device.objects.filter(user=user, device_type=device_type)
                    .order_by("created_at")
                    .first()
                )
                if oldest:
                    try:
                        old_token = OutstandingToken.objects.get(jti=oldest.token_jti)
                        BlacklistedToken.objects.get_or_create(token=old_token)
                    except OutstandingToken.DoesNotExist:
                        pass
                    oldest.delete()

        # 避免登录后仍使用旧权限
        RBACService.clear_user_permissions_cache(user_id=user.pk)

        refresh = RefreshToken.for_user(user)
        tenant_id = getattr(getattr(user, "info", None), "tenant_id", None) or 0
        refresh["tenant_id"] = tenant_id
        refresh.access_token["tenant_id"] = tenant_id

        Device.objects.update_or_create(
            user=user,
            device_identifier=device_identifier,
            defaults={
                "device_type": device_type,
                "fingerprint_data": fingerprint_raw,
                "token_jti": str(refresh.payload["jti"]),
            },
        )

        return {
            "accessToken": str(refresh.access_token),
            "refreshToken": str(cast(Token, refresh)),
            "deviceIdentifier": device_identifier,
        }

    @staticmethod
    def logout(request) -> bool:
        """执行登出：黑名单当前 refreshToken，删除设备记录。

        Args:
            request: DRF Request 对象（需含 X-Device-Identifier 头）。

        Returns:
            bool: 始终为 True（成功时）。

        Raises:
            BusinessException: 设备不存在、令牌无效、或已在黑名单。
        """
        try:
            device = Device.objects.get(
                user=request.user, device_identifier=request.headers.get("X-Device-Identifier")
            )
            # 黑名单 refresh token
            outstanding_token = OutstandingToken.objects.get(jti=device.token_jti)
            BlacklistedToken.objects.get_or_create(token=outstanding_token)

            # 黑名单当前 access token（JTI 不同，需单独处理）
            access_token: Token | None = getattr(request, "auth", None)
            if access_token and hasattr(access_token, "payload"):
                access_jti = access_token.payload.get("jti")
                if access_jti:
                    from datetime import timedelta

                    access_outstanding, _ = OutstandingToken.objects.get_or_create(
                        jti=access_jti,
                        defaults={
                            "token": str(access_token),
                            "user": request.user,
                            "expires_at": timezone.now() + timedelta(minutes=15),
                        },
                    )
                    BlacklistedToken.objects.get_or_create(token=access_outstanding)

            device.delete()
            RBACService.clear_user_permissions_cache(user_id=request.user.pk)
            return True
        except Device.DoesNotExist, OutstandingToken.DoesNotExist:
            return True
        except TokenError as e:
            if str(e) == "Token is blacklisted":
                return True
            # 原文只进日志：这条 message 会直接上屏
            logger.warning("注销时令牌处理失败: %s", str(e))
            raise BusinessException(Errcode.AUTH_TOKEN_INVALID, "注销失败，请重新登录") from e
