from django.db.models import Q
from rest_framework.filters import BaseFilterBackend

from platform_core.rbac_module.services import RBACService


class DataPermissionFilter(BaseFilterBackend):
    """数据权限过滤器：根据用户 RBAC 权限自动过滤 queryset。

    视图需定义属性：
    - permission_code: 本视图对应的权限码。
    - data_owner_field: 模型中标识 owner 的 FK 字段名（默认 'owner'）。

    Filter 逻辑：
    - ALL → 返回全部
    - OWN → 仅返回当前用户的数据
    - DEPT → 仅返回同部门的数据
    - CUSTOM → 按自定义范围过滤
    - 无权限 → 返回空 queryset
    """

    def filter_queryset(self, request, queryset, view):
        user = request.user
        perms = RBACService.get_user_permissions(user)

        code = getattr(view, "permission_code", None)
        if not code or code not in perms:
            return queryset.none()

        entry = perms[code]
        scope = entry["data_scope"]
        owner_field = getattr(view, "data_owner_field", "owner")

        if scope == "ALL":
            return queryset

        if scope == "OWN":
            return queryset.filter(**{f"{owner_field}_id": getattr(user, "id")})

        if scope == "DEPT":
            dept = getattr(user, "info").department_id
            return queryset.filter(**{f"{owner_field}__info__department_id": dept})

        if scope == "CUSTOM":
            q = Q()
            for item in entry["custom"]:
                if item["type"] == "USER":
                    q |= Q(**{f"{owner_field}_id": item["id"]})
                elif item["type"] == "DEPT":
                    q |= Q(**{f"{owner_field}__info__department_id": item["id"]})
                # elif item['type'] == 'TAG':
                #     q |= Q(**{f"{owner_field}__user_info__tag_id": item['id']})
            return queryset.filter(q)

        return queryset.none()
