from rest_framework.request import Request
from rest_framework.response import Response
from rest_framework.views import APIView

from platform_core.core.errors.codes import Errcode
from platform_core.core.response import resp
from platform_core.user_module.services import UserService

from .base_views import UserBaseViewMixin


class UserProfileView(UserBaseViewMixin, APIView):
    """用户端：查看和修改个人资料。"""

    submodule_code = "10"
    submodule_name = "用户信息"

    view_type = "OWN"
    scope_type = "PERSONAL"

    def get(self, request: Request, *args, **kwargs) -> Response:
        self.view_log(request, **kwargs)
        user = self.queryset.filter(info__user_id=request.user.pk).first()
        user = UserService.validate_user(user)
        data = UserService.build_user_profile(user, self.serializer_class)
        return resp(data=data, code=Errcode.SUCCESS)

    def put(self, request: Request, *args, **kwargs) -> Response:
        self.view_log(request, **kwargs)
        user = request.user
        data = request.data
        if not isinstance(data, dict):
            return resp(code=Errcode.CLIENT_INVALID_PARAMS, msg="请求体格式错误")

        allowed = {
            "first_name",
            "last_name",
            "email",
            "desc",
            "gender",
            "nickname",
            "mobile",
            "avatar",
        }
        unknown = {k for k, v in data.items() if k not in allowed and v not in (None, "")}
        if unknown:
            return resp(
                code=Errcode.CLIENT_INVALID_PARAMS, msg=f"以下字段不支持修改: {', '.join(unknown)}"
            )

        for field in ("first_name", "last_name", "email"):
            if field in data:
                setattr(user, field, data[field])
        user.save()

        if hasattr(user, "info"):
            for field in ("desc", "gender", "nickname", "mobile"):
                if field in data:
                    value = data[field]
                    if isinstance(value, str) and not value.strip():
                        value = None
                    setattr(user.info, field, value)
            if "avatar" in request.FILES:
                user.info.avatar = request.FILES["avatar"]
            user.info.save()

        return resp(code=Errcode.SUCCESS, msg="更新成功")
