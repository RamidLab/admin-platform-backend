"""数据字典视图 — 按平台/团队/个人三档归属的通用键值字典。

行定位口径：同一 ``field_key`` 允许挂多条记录（``label`` 参与唯一性判定，见模型约束），
故写接口一律优先认 ``id``；退化到 ``(entity_type, field_key)`` 二元定位时要求命中唯一行，
绝不 ``.first()`` 猜一行（同名多条时必踩错行）。

归属口径：读路径（GET）与写路径（PUT/DELETE 的行定位）**共用同一份**
``get_scoped_queryset``——他人 personal / 本部门树之外的 team 记录既读不到也改删不掉，
越权与"不存在"返回同一形态（不泄漏存在性）。is_staff 角色门不在此处。
"""

import hashlib
from collections.abc import Mapping
from typing import Any

from django.db import transaction
from django.db.utils import IntegrityError
from rest_framework.permissions import IsAuthenticated
from rest_framework.request import Request
from rest_framework.response import Response
from rest_framework.views import APIView
from rest_framework_simplejwt.authentication import JWTAuthentication

from platform_core.core.errors.codes import Errcode
from platform_core.core.response import resp
from platform_core.core.views import BaseViewMixin
from platform_core.resource_module.models import DataDict
from platform_core.resource_module.serializers import DataDictSerializer
from platform_core.resource_module.services import list_dict_rows
from utils.cache_service import get_cached, invalidate_cache
from utils.scoped_query import get_scoped_queryset

# 记录的归属档位（与 ScopedModel.ScopeChoices 同集合）
_SCOPES = ("platform", "team", "personal")


class DictView(BaseViewMixin, APIView):
    """数据字典统一接口

    GET: 查询（按查看者归属收敛，SWR 缓存）
    POST: 新增记录（同 field_key 可多条，靠 label 区分）
    PUT: 更新（优先按 id 精确定位）
    DELETE: 删除（优先按 id 精确定位）
    """

    module_code = "09"
    submodule_code = "01"
    submodule_name = "数据字典"
    authentication_classes = [JWTAuthentication]
    permission_classes = [IsAuthenticated]

    @staticmethod
    def _get_field_key(data: Mapping[str, Any]) -> tuple[str, str] | None:
        """从请求参数中提取 entity_type/field_key，缺失返回 None。"""
        entity_type: str | None = data.get("entity_type")
        field_key: str | None = data.get("field_key")
        if not entity_type or not field_key:
            return None
        return entity_type, field_key

    def _parse_body_key(self, request: Request) -> tuple[dict[str, Any], str, str] | Response:
        """解析请求体并提取 entity_type/field_key。

        请求体非 dict 或参数缺失时返回错误响应。
        """
        data = request.data
        if not isinstance(data, dict):
            return resp(code=Errcode.CLIENT_INVALID_PARAMS, msg="请求体格式错误")
        key = self._get_field_key(data)
        if key is None:
            return resp(code=Errcode.CLIENT_MISSING_PARAMS, msg="缺少 entity_type 或 field_key")
        entity_type, field_key = key
        return data, entity_type, field_key

    @staticmethod
    def _forbidden(request: Request) -> Response | None:
        """写操作的角色门：仅管理员可改字典（返回 None 表示放行）。"""
        if not getattr(request.user, "is_staff", False):
            return resp(code=Errcode.RBAC_FORBIDDEN, msg="仅管理员可修改数据字典", http_status=403)
        return None

    @staticmethod
    def _resolve_owner_id(scope: str, user) -> str | None:
        """按档位推导归属 owner_id：personal=本人、team=本部门、platform=无归属。

        归属只由后端按当前用户推导，**不接受前端回传 owner_id**（否则等于把伪造
        他人归属的权利交出去）；team 档要求账户挂有部门。
        """
        if scope == "platform":
            return None
        if scope == "personal":
            return str(user.pk)
        department = getattr(getattr(user, "info", None), "department", None)
        return str(department.pk) if department else None

    @staticmethod
    def _resolve_rows(data: Mapping[str, Any], entity_type: str, field_key: str, user):
        """定位待改删的行：``id`` > ``(entity_type, field_key[, label])``。

        返回 (queryset, 错误消息)；二元定位命中多行且无 label 可区分时报错，
        绝不 ``.first()`` 猜一行（同一字段多条记录场景必踩错行）。
        """
        scoped = get_scoped_queryset(DataDict, user, entity_type=entity_type)
        raw_id = data.get("id")
        if raw_id not in (None, "", 0, "0"):
            try:
                row_id = int(raw_id)
            except TypeError, ValueError:
                return None, "id 需为整数"
            qs = scoped.filter(id=row_id)
            if not qs.exists():
                return None, f"记录 {row_id} 不存在"
            return qs, ""

        qs = scoped.filter(field_key=field_key)
        label = data.get("label")
        if label:
            qs = qs.filter(label=label)
        if qs.count() > 1:
            return None, (
                f"{entity_type}.{field_key} 命中 {qs.count()} 行，请用 id 精确定位"
                "（同一 field_key 可挂多条记录，也可用 label 区分）"
            )
        return qs, ""

    def get(self, request: Request, **kwargs) -> Response:
        """获取数据字典。

        查询参数：
        - entity_type: 实体类型过滤
        - scope: 作用域档位过滤（platform/team/personal）
        """
        self.view_log(request, **kwargs)

        # 通用缓存（SWR）：字典数据低频变化。
        # 缓存口径 = **查看者**：记录按 owner / 部门树收敛，同一 query 不同用户可见行不同；
        # 平台级共享 key 会把某人的视角（含他人 personal 记录）发给所有请求者。
        _qk = hashlib.md5(
            repr(sorted((k, request.GET.get(k)) for k in ("entity_type", "scope"))).encode()
        ).hexdigest()[:16]
        _ety = request.GET.get("entity_type")
        _scp = request.GET.get("scope")
        _viewer_pk = getattr(request.user, "pk", None)

        data = get_cached(
            "resource-dict",
            loader=lambda: list_dict_rows(request.user, entity_type=_ety, scope=_scp),
            ttl=600,
            scope="personal" if _viewer_pk else "platform",
            scope_id=_viewer_pk,
            params={"digest": _qk},
        )
        return resp(data=data, code=Errcode.SUCCESS)

    @invalidate_cache("resource-dict", scope="platform")
    def post(self, request: Request, **kwargs) -> Response:
        """新增字典记录。

        同 ``(entity_type, field_key)`` 允许多条，按 label 区分；三者完全重复才拒绝。
        """
        self.view_log(request, **kwargs)
        forbidden = self._forbidden(request)
        if forbidden:
            return forbidden

        parsed = self._parse_body_key(request)
        if isinstance(parsed, Response):
            return parsed
        data, entity_type, field_key = parsed

        scope = data.get("scope") or "platform"
        if scope not in _SCOPES:
            return resp(code=Errcode.CLIENT_INVALID_PARAMS, msg=f"scope 需为 {'/'.join(_SCOPES)}")
        owner_id = self._resolve_owner_id(scope, request.user)
        if scope != "platform" and owner_id is None:
            return resp(
                code=Errcode.CLIENT_INVALID_PARAMS, msg="当前账户无法确定归属，请先绑定部门"
            )

        serializer = DataDictSerializer(data=data)
        serializer.is_valid(raise_exception=True)
        label = serializer.validated_data["label"]
        # 定制既有记录走 PUT，这里只拒完全重复的 (实体, 字段, 名称)
        if DataDict.objects.filter(
            entity_type=entity_type, field_key=field_key, label=label
        ).exists():
            return resp(code=Errcode.USER_ALREADY_EXISTS, msg=f"{field_key} / {label} 已存在")

        try:
            with transaction.atomic():  # 保存点：撞约束时只回滚这一笔，不污染外层事务
                instance = serializer.save(source="custom", owner_id=owner_id)
        except IntegrityError:  # 视图检查与写库之间的并发撞车，由 DB 约束兜底
            return resp(code=Errcode.USER_ALREADY_EXISTS, msg=f"{field_key} / {label} 已存在")

        return resp(data=DataDictSerializer(instance).data, code=Errcode.SUCCESS, msg="添加成功")

    @invalidate_cache("resource-dict", scope="platform")
    def put(self, request: Request, **kwargs) -> Response:
        """更新字典记录（按 id 精确定位，避免同 field_key 误伤兄弟记录）。

        归属档位不在更新范围内：``scope`` / ``owner_id`` 一律忽略，换档请删除后重建
        （否则可把他人可见档位改成自己的，或造出谁都看不见的孤儿行）。
        """
        self.view_log(request, **kwargs)
        forbidden = self._forbidden(request)
        if forbidden:
            return forbidden

        parsed = self._parse_body_key(request)
        if isinstance(parsed, Response):
            return parsed
        data, entity_type, field_key = parsed

        qs, err = self._resolve_rows(data, entity_type, field_key, request.user)
        if err:
            code = Errcode.CLIENT_NOT_FOUND if "不存在" in err else Errcode.CLIENT_INVALID_PARAMS
            return resp(code=code, msg=err)
        instance = qs.first()
        if not instance:
            return resp(code=Errcode.CLIENT_NOT_FOUND, msg=f"记录 {field_key} 不存在")

        payload = {k: v for k, v in data.items() if k not in ("scope", "owner_id")}
        serializer = DataDictSerializer(instance, data=payload, partial=True)
        serializer.is_valid(raise_exception=True)

        try:
            with transaction.atomic():  # 同上：约束冲突只回滚这一笔
                saved = serializer.save()
        except IntegrityError:  # 改成与兄弟记录同名 → DB 约束兜底
            return resp(code=Errcode.USER_ALREADY_EXISTS, msg="该字段下此名称已存在")

        return resp(data=DataDictSerializer(saved).data, code=Errcode.SUCCESS, msg="更新成功")

    @invalidate_cache("resource-dict", scope="platform")
    def delete(self, request: Request, **kwargs) -> Response:
        """删除字典记录（按 id，或 entity_type + field_key [+ label]）。"""
        self.view_log(request, **kwargs)
        forbidden = self._forbidden(request)
        if forbidden:
            return forbidden

        params = request.data if isinstance(request.data, Mapping) else {}
        entity_type = params.get("entity_type") or request.GET.get("entity_type")
        field_key = params.get("field_key") or request.GET.get("field_key")
        if not entity_type or (not field_key and params.get("id") in (None, "", "0")):
            return resp(
                code=Errcode.CLIENT_MISSING_PARAMS, msg="缺少 entity_type 与 field_key（或 id）"
            )

        qs, err = self._resolve_rows(params, entity_type, field_key or "", request.user)
        if err:
            code = Errcode.CLIENT_NOT_FOUND if "不存在" in err else Errcode.CLIENT_INVALID_PARAMS
            return resp(code=code, msg=err)
        instance = qs.first()
        if not instance:
            return resp(code=Errcode.CLIENT_NOT_FOUND, msg=f"记录 {field_key} 不存在")

        instance.delete()

        return resp(code=Errcode.SUCCESS, msg="删除成功")
