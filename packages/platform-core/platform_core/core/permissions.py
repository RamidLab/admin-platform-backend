__all__ = ["BaseActionPermission", "ActionPermission"]

from rest_framework.permissions import BasePermission

from platform_core.rbac_module.services import RBACService
from utils.get_perm_code import PermCode


class BaseActionPermission(BasePermission):
    """动作级权限：根据 view 生成的 permission_code 检查用户权限。

    通过 PermCode 动态生成当前视图的权限码，然后查询用户的 RBAC 权限集合。
    如果用户角色包含该权限码则放行，否则返回 403。

    See Also:
        ActionPermission: 扩展版本，允许超级管理员绕过检查。

    注：外部服务（见 settings.MCP_SERVICES 注册表）发现的权限码由
    init_mcp_permissions 灌进同一张权限表，走的是同一条检查路径，
    无需为每个服务单写权限类。
    """

    def has_permission(self, request, view):
        permission_code = PermCode.get(request, view)
        if permission_code is None:
            return True  # 视图未声明模块码，默认放行
        user_perms = RBACService.get_user_permissions(request.user)
        return permission_code in user_perms


class ActionPermission(BaseActionPermission):
    """BaseActionPermission 的超管扩展版。

    超级管理员（is_superuser=True）直接放行，跳过权限码查询。
    """

    def has_permission(self, request, view):
        if getattr(request.user, "is_superuser", False):
            return True
        return super().has_permission(request, view)
