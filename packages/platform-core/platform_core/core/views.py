import logging

from rest_framework.exceptions import AuthenticationFailed, NotFound
from rest_framework.permissions import BasePermission
from rest_framework_simplejwt.authentication import JWTAuthentication

from platform_core.core.tenant_context import (
    reset_current_tenant,
    set_current_tenant,
    token_predates_tenant_change,
)

logger = logging.getLogger("service.request")


class IsStaffPermission(BasePermission):
    """管理端权限：仅允许 is_staff=True 的用户访问。"""

    def has_permission(self, request, view):
        user = request.user
        return user.is_authenticated and getattr(user, "is_staff", False)


class TenantStaffPermission(BasePermission):
    """管理端权限：平台 is_staff，或外部租户内持有 TENANT_ADMIN 角色的管理员。

    租户管理员只允许访问本租户范围内的用户/角色等管理端点，平台专用端点另有
    `platform_only` 门拦截。
    """

    def has_permission(self, request, view):
        user = request.user
        if not user.is_authenticated:
            return False
        if getattr(user, "is_staff", False):
            return True
        from platform_core.core.tenant_context import current_tenant, tenant_for_user

        tid = current_tenant() or tenant_for_user(user)
        if not tid:
            return False
        info = getattr(user, "info", None)
        if info is None:
            return False
        from platform_core.rbac_module.models import UserRole

        return UserRole.objects.filter(
            user_info=info, role__code="TENANT_ADMIN", tenant_id=int(tid)
        ).exists()


class BaseViewMixin:
    """所有视图的基类 Mixin。

    提供：
    - 模块元数据（module_code / submodule_code / submodule_name）
    - view_log() 一行消掉 IDE 参数未使用警告 + 调试日志
    - dispatch() 自动记录请求日志并在请求结束后复位租户上下文
    - perform_authentication() 根据 JWT tenant_id claim 注入当前租户
    - check_permissions() 对 platform_only 视图拒绝非平台租户
    """

    module_code = None
    submodule_code = "00"
    submodule_name = None
    #: 平台方专用端点：非租户 0 一律按不存在处理，不泄露端点存在
    platform_only = False

    def view_log(self, request, *args, **kwargs):
        """记录调试日志，同时引用所有参数以消除 IDE 未使用警告。"""
        logger.debug(
            "view %s.%s %s %s %s",
            self.__class__.__name__,
            request.method,
            request.path,
            args,
            kwargs,
        )

    def dispatch(self, request, *args, **kwargs):
        """请求入口：记录日志，并在请求结束后复位租户上下文。"""
        self.view_log(request, *args, **kwargs)
        token = set_current_tenant(0)  # 防线程复用串入上一请求
        try:
            return getattr(super(), "dispatch")(request, *args, **kwargs)
        finally:
            reset_current_tenant(token)

    def perform_authentication(self, request):
        """JWT 认证完成后注入当前租户（优先级：JWT claim > 用户归属 > 平台 0）。"""
        super().perform_authentication(request)
        auth = getattr(request, "auth", None)
        payload = getattr(auth, "payload", None)
        if isinstance(payload, dict):
            user = getattr(request, "user", None)
            if user is not None and getattr(user, "is_authenticated", False):
                if token_predates_tenant_change(user.pk, payload.get("iat")):
                    raise AuthenticationFailed("身份归属已变更，请重新登录")
            tenant_id = payload.get("tenant_id")
        else:
            tenant_id = None
            user = getattr(request, "user", None)
            if user is not None and getattr(user, "is_authenticated", False):
                from platform_core.core.tenant_context import tenant_for_user

                tenant_id = tenant_for_user(user)
        set_current_tenant(tenant_id if tenant_id is not None else 0)

    def check_permissions(self, request):
        from platform_core.core.tenant_context import current_tenant

        if getattr(self, "platform_only", False) and current_tenant() != 0:
            raise NotFound("接口不存在")
        super().check_permissions(request)


class AdminBaseViewMixin(BaseViewMixin):
    """管理端视图基类：统一 JWT 认证 + is_staff 权限检查。"""

    authentication_classes = [JWTAuthentication]
    permission_classes = [IsStaffPermission]
