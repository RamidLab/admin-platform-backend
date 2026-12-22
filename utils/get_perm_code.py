from django.conf import settings

from platform_core.core.errors.codes import Errcode
from platform_core.core.errors.exceptions import BusinessException


class PermCode:
    """权限码生成器。

    根据视图的 module_code、submodule_code 与 HTTP 方法，
    动态生成标准格式的权限码：{prefix}{module}{submodule}{action}。

    示例：GET /api/user/info 上的 UserProfileView
        → AC_ + 10 + 10 + 01 = AC_101001
    """

    permission_prefix = settings.PERMISSION_CONFIG["permission_prefix"]
    actions = settings.PERMISSION_CONFIG["actions"]

    method_map = {
        "GET": "list",
        "POST": "create",
        "PUT": "update",
        "PATCH": "partial_update",
        "DELETE": "destroy",
    }

    @classmethod
    def get(cls, request, view) -> str | None:
        """生成视图对应的权限码。

        Returns:
            权限码字符串；视图未声明 module_code/submodule_code 时返回 None（不校验）。
        """
        if not request.user or not request.user.is_authenticated:
            raise BusinessException(Errcode.AUTH_NOT_AUTHENTICATED, msg="用户未认证，请先登录")

        module_code: str | None = getattr(view, "module_code", None)
        submodule_code: str | None = getattr(view, "submodule_code", None)
        if not module_code or not submodule_code:
            return None

        action: str | None = (
            "retrieve"
            if request.method == "GET" and getattr(view, "view_type", None) == "OWN"
            else cls.method_map.get(request.method)
        )
        action_code: str | None = cls.actions.get(action)

        if not action or not action_code:
            raise BusinessException(Errcode.RBAC_POLICY_LOAD_FAILED, msg="方法动作无效")

        return f"{cls.permission_prefix}{module_code}{submodule_code}{action_code}"
