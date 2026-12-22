"""轻量分页：管理端列表统一返回 {items, pagination} 信封。"""

from __future__ import annotations

from math import ceil

from django.db.models import QuerySet
from rest_framework.request import Request

DEFAULT_PAGE_SIZE = 20
MAX_PAGE_SIZE = 200


def paginate(qs: QuerySet, request: Request) -> tuple[list, dict]:
    """取一页数据与分页信息；非法参数收敛到默认值，不抛异常。"""
    try:
        page = max(1, int(request.GET.get("page", 1)))
    except TypeError, ValueError:
        page = 1
    try:
        size = int(request.GET.get("page_size", DEFAULT_PAGE_SIZE))
    except TypeError, ValueError:
        size = DEFAULT_PAGE_SIZE
    size = max(1, min(size, MAX_PAGE_SIZE))

    total = qs.count()
    start = (page - 1) * size
    return list(qs[start : start + size]), {
        "page": page,
        "page_size": size,
        "total": total,
        "pages": ceil(total / size) if total else 0,
    }
