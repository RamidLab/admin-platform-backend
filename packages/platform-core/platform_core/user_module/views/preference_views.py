from rest_framework.request import Request
from rest_framework.response import Response
from rest_framework.views import APIView

from platform_core.core.errors.codes import Errcode
from platform_core.core.response import resp
from platform_core.user_module.models import UserPreference

from .base_views import UserBaseViewMixin

MAX_KEY_LENGTH = 100


class UserPreferenceView(UserBaseViewMixin, APIView):
    """用户端：读写当前用户偏好。

    module_code/submodule_code/route_name 置 None → 仅登录即可，
    不生成 AC_ 权限码、不建菜单（init_permissions.py:129 / init_route_menu.py:66
    均以 module_code 为空跳过视图）；未登录仍 401（PermCode.get 对匿名用户抛错）。
    user_id 一律取 request.user，防越权。
    """

    module_code = None
    submodule_code = None
    route_name = None
    submodule_name = "用户偏好"

    view_type = "OWN"
    scope_type = "PERSONAL"

    @staticmethod
    def _clean_key(raw) -> str:
        """空白裁剪；为空或超长返回空串。"""
        if raw is None:
            return ""
        key = str(raw).strip()
        return key if 0 < len(key) <= MAX_KEY_LENGTH else ""

    def get(self, request: Request, *args, **kwargs) -> Response:
        self.view_log(request, **kwargs)
        raw = request.query_params.get("key")
        if raw is not None:  # 带 key → 单条
            key = self._clean_key(raw)
            if not key:
                return resp(
                    code=Errcode.CLIENT_INVALID_PARAMS,
                    msg=f"key 不能为空且长度不超过 {MAX_KEY_LENGTH}",
                )
            pref = UserPreference.objects.filter(user=request.user, pref_key=key).first()
            if pref is None:
                return resp(code=Errcode.USER_PREFERENCE_NOT_FOUND, msg=f"偏好 {key} 不存在")
            return resp(
                data={"key": pref.pref_key, "value": pref.pref_value},
                code=Errcode.SUCCESS,
                msg="获取成功",
            )
        # 无 key → 全部（无则空数组）
        prefs = UserPreference.objects.filter(user=request.user)
        data = [{"key": p.pref_key, "value": p.pref_value} for p in prefs]
        return resp(data=data, code=Errcode.SUCCESS, msg="获取成功")

    def post(self, request: Request, *args, **kwargs) -> Response:
        self.view_log(request, **kwargs)
        body = request.data
        if not isinstance(body, dict):
            return resp(code=Errcode.CLIENT_INVALID_PARAMS, msg="请求体格式错误，应为 JSON 对象")
        key = self._clean_key(body.get("key"))
        if not key:
            if body.get("key") in (None, ""):
                return resp(code=Errcode.CLIENT_MISSING_PARAMS, msg="缺少 key")
            return resp(
                code=Errcode.CLIENT_INVALID_PARAMS, msg=f"key 长度不能超过 {MAX_KEY_LENGTH}"
            )
        if "value" not in body:
            return resp(code=Errcode.CLIENT_MISSING_PARAMS, msg="缺少 value")
        value = body["value"]
        if not isinstance(value, (dict, list)):
            return resp(code=Errcode.CLIENT_INVALID_PARAMS, msg="value 必须为 JSON 对象或数组")
        UserPreference.objects.update_or_create(
            user=request.user, pref_key=key, defaults={"pref_value": value}
        )
        return resp(data=None, code=Errcode.SUCCESS, msg=f"偏好 {key} 保存成功")

    def delete(self, request: Request, *args, **kwargs) -> Response:
        self.view_log(request, **kwargs)
        raw = request.query_params.get("key")
        if raw is None:
            return resp(code=Errcode.CLIENT_MISSING_PARAMS, msg="缺少 key 参数")
        key = self._clean_key(raw)
        if not key:
            return resp(
                code=Errcode.CLIENT_INVALID_PARAMS, msg=f"key 不能为空且长度不超过 {MAX_KEY_LENGTH}"
            )
        deleted, _ = UserPreference.objects.filter(user=request.user, pref_key=key).delete()
        if not deleted:
            return resp(code=Errcode.USER_PREFERENCE_NOT_FOUND, msg=f"偏好 {key} 不存在")
        return resp(data=None, code=Errcode.SUCCESS, msg=f"偏好 {key} 删除成功")


class PublicConfigView(APIView):
    """公共配置（登录即可）：前端读取界面默认口径。

    目前只暴露组织单元默认称谓（Django settings.ORG_UNIT_TERM：team=团队 / department=部门），
    作为个人偏好未设置时的默认值；平台默认团队、模板默认部门在各自 settings 中配置。
    """

    module_code = None
    submodule_code = None
    route_name = None
    submodule_name = "公共配置"

    view_type = "PUBLIC"
    scope_type = "GLOBAL"

    @staticmethod
    def _normalize_term(raw) -> str:
        term = str(raw or "").strip().lower()
        if term in ("department", "team"):
            return term
        return "department"

    def get(self, request: Request, *args, **kwargs) -> Response:
        from django.conf import settings

        return resp(
            data={"org_unit_term": self._normalize_term(getattr(settings, "ORG_UNIT_TERM", "department"))},
            code=Errcode.SUCCESS,
            msg="获取成功",
        )
