__all__ = ["UserBaseViewMixin"]

import logging

from rest_framework_simplejwt.authentication import JWTAuthentication

from apps.core.permissions import ActionPermission
from apps.core.views import BaseViewMixin
from apps.user_module.models import User
from apps.user_module.serializers import UserSerializer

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

    queryset = User.objects.select_related("info").all()
