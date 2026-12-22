from rest_framework.request import Request
from rest_framework.response import Response
from rest_framework.views import APIView
from rest_framework_simplejwt.authentication import JWTAuthentication

from platform_core.core.errors.codes import Errcode
from platform_core.core.permissions import ActionPermission
from platform_core.core.response import resp
from platform_core.core.views import BaseViewMixin
from platform_core.rbac_module.services import RBACService


class UserPermissionsView(BaseViewMixin, APIView):
    """用户端：返回当前用户拥有的所有权限码及数据范围。"""

    module_code = "03"
    module_name = "权限管理"
    submodule_code = "10"
    submodule_name = "用户权限"

    scope_type = "PERSONAL"
    category = "PERM_MGMT"
    # 返回的就是"当前用户自己的"权限集 ⇒ 必须声明 OWN：
    # `init_permissions` 对 PERSONAL 视图只登记 retrieve 码（AC_031002），
    # 而 `PermCode` 在没有 view_type 时按 GET→list（AC_031001）要码 ——
    # 两边不一致时这枚码谁都拿不到，除超管外该接口永久 403。
    view_type = "OWN"

    authentication_classes = [JWTAuthentication]
    permission_classes = [ActionPermission]

    def get(self, request: Request, **kwargs) -> Response:
        self.view_log(request, **kwargs)
        perms = RBACService.get_user_permissions(request.user)
        return resp(data=perms, code=Errcode.SUCCESS)
