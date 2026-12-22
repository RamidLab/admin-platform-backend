"""LDAP / AD 认证后端（可选增强）。

本模块顶层依赖 `ldap` / `django_auth_ldap`（可选 extra：`uv sync --extra ldap`）。
Django 只在 settings.LDAP_ENABLED 时把它登记进 AUTHENTICATION_BACKENDS，未安装依赖时
这条点分路径根本不会被装载——所以缺依赖不影响其它任何代码路径；本地账号走 ModelBackend。
"""

__all__ = ["CustomLDAPBackend"]

import logging

# noinspection PyPackageRequirements
import ldap  # noqa: I001
from django.core.exceptions import ObjectDoesNotExist
from django_auth_ldap.backend import LDAPBackend
from rest_framework.exceptions import AuthenticationFailed, PermissionDenied

from config import settings
from platform_core.core.errors.codes import Errcode
from platform_core.core.errors.exceptions import BusinessException
from platform_core.user_module.ldap_cache import invalidate_user_dn_cache
from platform_core.user_module.models import AuthSourceChoices, UserInfo

logger = logging.getLogger(__name__)
audit_logger = logging.getLogger("service.audit")


class CustomLDAPBackend(LDAPBackend):
    """自定义 LDAP 认证后端。

    在 django_auth_ldap 基础上添加：
    - 管理员/用户属性映射自动切换
    - 系统账户登录拦截
    - 审计日志记录（service.audit）
    """

    def populate_user(self, username):
        if username in settings.LDAP_FOUNDER_ADMIN_USERS:
            self.settings.USER_ATTR_MAP = settings.LDAP_ADMIN_ATTR_MAP
        elif username in settings.LDAP_ADMIN_USERS or username in settings.LDAP_SUPER_ADMIN_USERS:
            self.settings.USER_ATTR_MAP = settings.LDAP_ADMIN_ATTR_MAP
        elif username in settings.LDAP_SYSTEM_USERS:
            raise BusinessException(Errcode.AUTH_ACCOUNT_DISABLED, "服务账户不允许登录")
        else:
            self.settings.USER_ATTR_MAP = settings.LDAP_USER_ATTR_MAP

        user = super().populate_user(username)
        if user:
            logger.info(
                "LDAP populate_user: username=%s first_name=%r last_name=%r email=%r",
                username,
                user.first_name,
                user.last_name,
                user.email,
            )
        return user

    # AD 组成员身份驱动的层级角色；其余角色（AUDITOR/DATA_REVIEWER/DEPT_MANAGER/
    # EXTERNAL 等）由 RBAC 界面按业务授予，不随 AD 标志变动。
    _AD_TIER_ROLES = ("SUPER_ADMIN", "ADMIN", "USER")

    def _reconcile_roles(self, user):
        """LDAP 登录后按最新 is_staff/is_superuser 对齐 AD 层级角色（撤权即时生效，防降权残留）。

        角色只在用户首次创建时快照分配；AD 侧后续调整仅刷新 User 标志，
        若不同步 DB 角色，撤权后旧的 SUPER_ADMIN/ADMIN 会残留（越权访问）。
        此处在每次 LDAP 登录成功时：
        - 把层级角色收敛为标志对应的唯一档（is_superuser→SUPER_ADMIN，
          is_staff→ADMIN，否则→USER），删除不再匹配的层级角色；
        - 只动 _AD_TIER_ROLES，RBAC 界面人工授予的业务角色原样保留。
        """
        try:
            from platform_core.rbac_module.models import Role, UserRole
        except Exception:  # noqa: BLE001 —— 初始化早期/依赖异常不阻断登录
            return
        try:
            info = user.info
        except ObjectDoesNotExist:
            return
        if getattr(info, "auth_source", None) == AuthSourceChoices.LOCAL.value:
            return  # 本地账户角色由本地管理，不在此对齐
        code = "SUPER_ADMIN" if user.is_superuser else ("ADMIN" if user.is_staff else "USER")
        try:
            tier_role = Role.objects.get(code=code)
            tier_ids = list(
                Role.objects.filter(code__in=self._AD_TIER_ROLES).values_list("pk", flat=True)
            )
            UserRole.objects.filter(user_info=info, role_id__in=tier_ids).exclude(
                role=tier_role
            ).delete()
            UserRole.objects.get_or_create(user_info=info, role=tier_role)
        except ObjectDoesNotExist:
            logger.warning("角色 %s 不存在，跳过 LDAP 角色对齐", code)
        except Exception:  # noqa: BLE001 —— 对齐失败仅告警，不影响登录
            logger.exception("LDAP 角色对齐失败 user=%s", getattr(user, "username", "?"))

    def authenticate(self, request, username=None, password=None, **kwargs):
        """
        覆盖父类的认证方法，以处理认证异常并记录日志。
        此方法不包含任何自定义的业务逻辑或动态配置。
        """
        if not username or not password:
            return None

        # 本地账户（auth_source=LOCAL，如创世管理员/外来人员）不经过 LDAP：
        # 直接交回 ModelBackend 校验本地密码，LDAP 宕机也不影响其登录。
        is_local = UserInfo.objects.filter(
            user__username=username, auth_source=AuthSourceChoices.LOCAL.value
        ).exists()
        if is_local:
            logger.info("本地账户 %s 跳过 LDAP，交由 ModelBackend 认证", username)
            return None

        # noinspection PyUnresolvedReferences
        try:
            user = super().authenticate(request, username, password, **kwargs)
            if user:
                logger.info(f"用户 {username} 认证成功")
                logger.info(
                    "用户属性: first_name=%r last_name=%r email=%r is_staff=%s is_superuser=%s",
                    user.first_name,
                    user.last_name,
                    user.email,
                    user.is_staff,
                    user.is_superuser,
                )
                audit_logger.info("LOGIN_OK user=%s", username)
                self._reconcile_roles(user)
            else:
                logger.warning(f"用户 {username} 认证失败")

            return user

        except ldap.INVALID_CREDENTIALS as e:
            logger.warning(f"LDAP 认证失败，用户: {username}，原因: 无效凭证，错误：{str(e)}")
            audit_logger.warning("LOGIN_FAIL user=%s reason=invalid_credentials", username)
            # 被拒有两种可能：密码真错，或缓存的 DN 已经过期（AD 里改过名/挪过位置）。
            # 这里只清缓存、不自动重试——重试会让一次错误密码产生两次 bind，撞 AD 的锁定策略；
            # 清掉之后下一次输入就会重新搜索、拿到新 DN。
            invalidate_user_dn_cache(username)
            raise BusinessException(Errcode.AUTH_INVALID_CREDENTIALS, "用户名或密码错误")

        except ldap.SERVER_DOWN as e:
            # LDAP 服务器不可用
            logger.error(f"LDAP 服务器不可用，用户: {username}，错误: {str(e)}")
            raise BusinessException(Errcode.AUTH_LDAP_UNAVAILABLE, "认证服务暂时不可用")

        except ldap.LDAPError as e:
            # 其他 LDAP 错误
            error_type = type(e).__name__
            logger.error(f"LDAP 认证错误，用户: {username}，类型: {error_type}，原因: {str(e)}")
            raise BusinessException(Errcode.AUTH_LDAP_UNAVAILABLE, f"认证服务错误: {error_type}")

        except PermissionDenied as e:
            # 权限被拒绝
            logger.warning(f"认证被拒绝，用户: {username}，原因: {str(e)}")
            raise BusinessException(Errcode.AUTH_ACCOUNT_DISABLED, "账户已被禁用")

        except ObjectDoesNotExist:
            # 用户不存在
            logger.warning(f"用户不存在，用户名: {username}")
            raise BusinessException(Errcode.USER_NOT_FOUND, "用户不存在")

        except AuthenticationFailed as e:
            # 认证失败
            logger.warning(f"认证失败，用户: {username}，原因: {str(e)}")
            raise BusinessException(Errcode.AUTH_INTERNAL_ERROR, "认证失败")

        except BusinessException:
            # 业务异常直接抛出
            raise

        except Exception as e:
            # 捕获其他未知异常
            error_type = type(e).__name__
            logger.exception(
                f"认证发生未知错误，用户: {username}，类型: {error_type}，错误: {str(e)}"
            )
            raise BusinessException(Errcode.AUTH_INTERNAL_ERROR, "认证服务内部错误")
