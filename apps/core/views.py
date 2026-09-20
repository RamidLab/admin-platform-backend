import logging

from rest_framework.permissions import BasePermission
from rest_framework_simplejwt.authentication import JWTAuthentication

logger = logging.getLogger("service.request")


class IsStaffPermission(BasePermission):
    """管理端权限：仅允许 is_staff=True 的用户访问。"""

    def has_permission(self, request, view):
        user = request.user
        return user.is_authenticated and getattr(user, "is_staff", False)


class BaseViewMixin:
    """所有视图的基类 Mixin。

    提供：
    - 模块元数据（module_code / submodule_code / submodule_name）
    - view_log() 一行消掉 IDE 参数未使用警告 + 调试日志
    - dispatch() 自动记录请求日志

    Attributes:
        module_code: 模块编码，子类必须覆写。
        submodule_code: 子模块编码，默认 "00"。
        submodule_name: 子模块名称。
    """

    module_code = None
    submodule_code = "00"
    submodule_name = None

    def view_log(self, request, *args, **kwargs):
        """记录调试日志，同时引用所有参数以消除 IDE 未使用警告。

        Args:
            request: HTTP 请求对象。
            *args: 位置参数（通常为 URL 捕获的参数）。
            **kwargs: 关键字参数（通常含 version）。
        """
        logger.debug(
            "view %s.%s %s %s %s",
            self.__class__.__name__,
            request.method,
            request.path,
            args,
            kwargs,
        )

    def dispatch(self, request, *args, **kwargs):
        """请求入口，记录日志后委托给 DRF 的 dispatch。

        Args:
            request: HTTP 请求对象。
            *args: URL 位置参数。
            **kwargs: URL 关键字参数。

        Returns:
            HttpResponse: 响应对象。
        """
        self.view_log(request, *args, **kwargs)
        return getattr(super(), "dispatch")(request, *args, **kwargs)


class AdminBaseViewMixin(BaseViewMixin):
    """管理端视图基类：统一 JWT 认证 + is_staff 权限检查。

    继承此 Mixin 的视图自动获得：
    - JWTAuthentication 认证
    - IsStaffPermission 权限控制
    """

    authentication_classes = [JWTAuthentication]
    permission_classes = [IsStaffPermission]
