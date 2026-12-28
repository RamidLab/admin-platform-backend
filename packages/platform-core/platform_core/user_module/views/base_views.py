__all__ = ["UserBaseViewMixin"]

import logging

from rest_framework_simplejwt.authentication import JWTAuthentication

from platform_core.core.permissions import ActionPermission
from platform_core.core.views import BaseViewMixin
from platform_core.user_module.models import User
from platform_core.user_module.serializers import UserSerializer

logger = logging.getLogger(__name__)


class UserBaseViewMixin(BaseViewMixin):
    """用户模块视图基类：JWT 认证 + ActionPermission，module_code=10。"""

    module_code = "10"
    module_name = "用户管理"

    route_name = "User"

    scope_type = "GLOBAL"
    category = "USER_MGMT"

    authentication_classes = [JWTAuthentication]
    permission_classes = [ActionPermission]
    serializer_class = UserSerializer

    queryset = User.objects.select_related("info", "info__tenant").all()
