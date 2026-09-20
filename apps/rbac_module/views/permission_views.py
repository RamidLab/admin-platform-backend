from rest_framework.request import Request
from rest_framework.response import Response
from rest_framework.views import APIView
from rest_framework_simplejwt.authentication import JWTAuthentication

from apps.core.errors.codes import Errcode
from apps.core.permissions import ActionPermission
from apps.core.response import resp
from apps.core.views import BaseViewMixin
from apps.rbac_module.services import RBACService


class UserPermissionsView(BaseViewMixin, APIView):
    """用户端：返回当前用户拥有的所有权限码及数据范围。"""

    module_code = "03"
    module_name = "权限管理"
    submodule_code = "10"
    submodule_name = "用户权限"

    scope_type = "PERSONAL"
    category = "PERM_MGMT"

    authentication_classes = [JWTAuthentication]
    permission_classes = [ActionPermission]

    def get(self, request: Request, **kwargs) -> Response:
        self.view_log(request, **kwargs)
        perms = RBACService.get_user_permissions(request.user)
        return resp(data=perms, code=Errcode.SUCCESS)
