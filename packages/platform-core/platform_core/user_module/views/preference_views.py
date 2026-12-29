from django.conf import settings
from django.db import transaction
from django.utils import timezone
from django.utils.dateparse import parse_datetime
from rest_framework.request import Request
from rest_framework.response import Response
from rest_framework.views import APIView

from platform_core.core.errors.codes import Errcode
from platform_core.core.response import resp
from platform_core.user_module.models import UserPreference
from platform_core.user_module.preference_registry import (
    MAX_KEYS_PER_USER,
    STORAGE_ACCOUNT,
    all_preference_specs,
    get_preference_spec,
    public_spec,
    validate_preference_value,
)

from .base_views import UserBaseViewMixin

MAX_KEY_LENGTH = 100
MAX_BATCH_ITEMS = 50


def _pref_payload(pref: UserPreference) -> dict:
    return {
        "key": pref.pref_key,
        "value": pref.pref_value,
        "updated_at": pref.updated_at.isoformat() if pref.updated_at else None,
    }


def _check_cloud_preference(key: str, value):
    """校验一条要写云端的偏好；返回 (Errcode|None, 说明|None)。"""
    spec = get_preference_spec(key)
    if spec is None:
        return Errcode.USER_PREFERENCE_KEY_INVALID, f"偏好键 {key} 未注册"
    if spec.storage != STORAGE_ACCOUNT:
        return Errcode.USER_PREFERENCE_VALUE_INVALID, f"偏好 {key} 仅允许保存在本机"
    error = validate_preference_value(spec, value)
    if error:
        return Errcode.USER_PREFERENCE_VALUE_INVALID, error
    return None, None


def _capacity_ok(user, incoming_keys: set[str]) -> bool:
    existing = set(
        UserPreference.objects.filter(user=user, pref_key__in=incoming_keys).values_list(
            "pref_key", flat=True
        )
    )
    new_count = len(incoming_keys - existing)
    if new_count == 0:
        return True
    return UserPreference.objects.filter(user=user).count() + new_count <= MAX_KEYS_PER_USER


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
            return resp(data=_pref_payload(pref), code=Errcode.SUCCESS, msg="获取成功")
        # 无 key → 全部（无则空数组）；可选 prefix 过滤
        prefix = (request.query_params.get("prefix") or "").strip()
        prefs = UserPreference.objects.filter(user=request.user)
        if prefix:
            prefs = prefs.filter(pref_key__startswith=prefix)
        data = [_pref_payload(p) for p in prefs]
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
        code, msg = _check_cloud_preference(key, value)
        if code is not None:
            return resp(code=code, msg=msg)
        if not _capacity_ok(request.user, {key}):
            return resp(
                code=Errcode.USER_PREFERENCE_VALUE_INVALID,
                msg=f"偏好数量已达上限（{MAX_KEYS_PER_USER} 项）",
            )
        pref, _ = UserPreference.objects.update_or_create(
            user=request.user, pref_key=key, defaults={"pref_value": value}
        )
        return resp(data=_pref_payload(pref), code=Errcode.SUCCESS, msg=f"偏好 {key} 保存成功")

    def delete(self, request: Request, *args, **kwargs) -> Response:
        self.view_log(request, **kwargs)
        raw = request.query_params.get("key")
        if raw is None:
            # 无 key：清空本人全部偏好（偏好设置页「全部重置」）
            deleted, _ = UserPreference.objects.filter(user=request.user).delete()
            return resp(data={"deleted": deleted}, code=Errcode.SUCCESS, msg="已清空用户偏好")
        key = self._clean_key(raw)
        if not key:
            return resp(
                code=Errcode.CLIENT_INVALID_PARAMS, msg=f"key 不能为空且长度不超过 {MAX_KEY_LENGTH}"
            )
        deleted, _ = UserPreference.objects.filter(user=request.user, pref_key=key).delete()
        if not deleted:
            return resp(code=Errcode.USER_PREFERENCE_NOT_FOUND, msg=f"偏好 {key} 不存在")
        return resp(data=None, code=Errcode.SUCCESS, msg=f"偏好 {key} 删除成功")


class UserPreferenceBatchView(UserBaseViewMixin, APIView):
    """用户端：批量保存偏好（按 key 整值 upsert，支持乐观锁）。

    body: {"items": [{"key": "...", "value": {...}, "base_updated_at": "..."}]}
    - 先整批校验（键注册表/结构/大小/数量上限），任一失败整批拒绝、不写入；
    - 带 base_updated_at 且服务端 updated_at 更新 → 该项目进 conflicts（不覆盖），由前端回读最新值后重试。
    """

    module_code = None
    submodule_code = None
    route_name = None
    submodule_name = "用户偏好"

    view_type = "OWN"
    scope_type = "PERSONAL"

    def put(self, request: Request, *args, **kwargs) -> Response:
        self.view_log(request, **kwargs)
        body = request.data
        items = body.get("items") if isinstance(body, dict) else None
        if not isinstance(items, list) or len(items) == 0:
            return resp(code=Errcode.CLIENT_MISSING_PARAMS, msg="items 不能为空")
        if len(items) > MAX_BATCH_ITEMS:
            return resp(
                code=Errcode.CLIENT_INVALID_PARAMS, msg=f"单次最多保存 {MAX_BATCH_ITEMS} 项偏好"
            )

        merged: dict[str, tuple[object, object]] = {}
        for item in items:
            if not isinstance(item, dict):
                return resp(code=Errcode.CLIENT_INVALID_PARAMS, msg="items 的每一项必须为对象")
            key = UserPreferenceView._clean_key(item.get("key"))
            if not key:
                return resp(code=Errcode.USER_PREFERENCE_KEY_INVALID, msg="偏好键无效或超长")
            if "value" not in item:
                return resp(code=Errcode.CLIENT_MISSING_PARAMS, msg=f"偏好 {key} 缺少 value")
            value = item["value"]
            code, msg = _check_cloud_preference(key, value)
            if code is not None:
                return resp(code=code, msg=msg)
            base_raw = item.get("base_updated_at")
            base = parse_datetime(str(base_raw)) if base_raw else None
            if base is not None:
                if settings.USE_TZ:
                    if timezone.is_naive(base):
                        base = timezone.make_aware(base, timezone.get_current_timezone())
                elif timezone.is_aware(base):
                    base = timezone.make_naive(base, timezone.get_current_timezone())
            merged[key] = (value, base)

        if not _capacity_ok(request.user, set(merged)):
            return resp(
                code=Errcode.USER_PREFERENCE_VALUE_INVALID,
                msg=f"偏好数量已达上限（{MAX_KEYS_PER_USER} 项）",
            )

        saved: list[dict] = []
        conflicts: list[dict] = []
        with transaction.atomic():
            for key, (value, base) in merged.items():
                row = (
                    UserPreference.objects.select_for_update()
                    .filter(user=request.user, pref_key=key)
                    .first()
                )
                if (
                    row is not None
                    and base is not None
                    and row.updated_at
                    and row.updated_at > base
                ):
                    conflicts.append(_pref_payload(row))
                    continue
                if row is None:
                    row = UserPreference.objects.create(
                        user=request.user, pref_key=key, pref_value=value
                    )
                else:
                    row.pref_value = value
                    row.save()
                saved.append(_pref_payload(row))
        return resp(
            data={"saved": saved, "conflicts": conflicts}, code=Errcode.SUCCESS, msg="保存成功"
        )


class UserPreferenceRegistryView(UserBaseViewMixin, APIView):
    """用户端：偏好键注册表（前端偏好设置页据此渲染与校验）。"""

    module_code = None
    submodule_code = None
    route_name = None
    submodule_name = "用户偏好"

    view_type = "OWN"
    scope_type = "PERSONAL"

    def get(self, request: Request, *args, **kwargs) -> Response:
        self.view_log(request, **kwargs)
        data = [public_spec(spec) for spec in all_preference_specs()]
        return resp(data=data, code=Errcode.SUCCESS, msg="获取成功")


class PublicConfigView(APIView):
    """公共配置（登录即可）：前端读取界面默认口径。

    目前只暴露组织单元默认称谓（Django settings.ORG_UNIT_TERM：team=团队 / department=部门），
    作为个人偏好未设置时的默认值；模板默认 department，可由项目 settings 覆写。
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
            data={
                "org_unit_term": self._normalize_term(
                    getattr(settings, "ORG_UNIT_TERM", "department")
                )
            },
            code=Errcode.SUCCESS,
            msg="获取成功",
        )
