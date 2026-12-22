"""资源模块服务 — 文件校验上传 + 数据字典按归属查询。"""

from typing import cast

from django.core.files.uploadedfile import UploadedFile
from django.http import HttpRequest

from platform_core.core.errors.codes import Errcode
from platform_core.core.errors.exceptions import BusinessException
from platform_core.resource_module.config import FILE_TYPES
from platform_core.resource_module.models import DataDict
from platform_core.resource_module.serializers import DataDictSerializer
from utils import file_service
from utils.scoped_query import get_scoped_queryset


class FileService:
    @staticmethod
    def _validate(file: UploadedFile, file_type: str, request: HttpRequest) -> None:
        config = FILE_TYPES.get(file_type)
        if not config:
            raise BusinessException(
                Errcode.CLIENT_INVALID_PARAMS, msg=f"不支持的文件类型: {file_type}"
            )

        file_name = file.name or ""
        ext = file_name.rsplit(".", 1)[-1].lower() if "." in file_name else ""
        if ext not in config["extensions"]:
            allowed = ", ".join(config["extensions"])
            raise BusinessException(
                Errcode.CLIENT_INVALID_PARAMS, msg=f"{file_type} 仅支持: {allowed}"
            )

        permissions: list[str] | None = config.get("permissions")
        if permissions and hasattr(request, "user") and request.user.is_authenticated:
            user_roles = set(
                request.user.info.roles.values_list("code", flat=True)
                if hasattr(request.user, "info")
                else []
            )
            if not (user_roles & set(permissions)):
                raise BusinessException(Errcode.RBAC_FORBIDDEN, msg="无权限上传此类型文件")

    @staticmethod
    def upload(request: HttpRequest, file_type: str) -> dict:
        file = request.FILES.get("file")
        if not file:
            raise BusinessException(Errcode.CLIENT_MISSING_PARAMS, msg="未选择文件")
        FileService._validate(file, file_type, request)
        return file_service.upload_temp(cast(int, request.user.pk), file, file_type)

    @staticmethod
    def upload_batch(request: HttpRequest, file_type: str) -> list[dict]:
        files = request.FILES.getlist("files")
        if not files:
            raise BusinessException(Errcode.CLIENT_MISSING_PARAMS, msg="未选择文件")
        for f in files:
            FileService._validate(f, file_type, request)
        return file_service.upload_temp_batch(cast(int, request.user.pk), list(files), file_type)


# ===== 数据字典：按查看者归属查询 =====


def list_dict_rows(user, entity_type: str | None = None, scope: str | None = None) -> list[dict]:
    """查询当前用户可见的数据字典记录。

    归属收敛与写路径共用同一份 `utils.scoped_query.get_scoped_queryset`
    （personal 只认本人、team 只认本部门及下级、platform 无归属）。

    Args:
        user: 当前用户。
        entity_type: 实体类型过滤。
        scope: 指定作用域档位。

    Returns:
        与 DataDictSerializer 输出结构一致的 dict 列表，按 props.sort_order 排序。
    """
    rows = get_scoped_queryset(DataDict, user, scope=scope, entity_type=entity_type)
    items = [DataDictSerializer(row).data for row in rows]
    return sorted(items, key=lambda x: (x["props"].get("sort_order", 100), x["id"] or 0))
