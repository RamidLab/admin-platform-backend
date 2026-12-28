"""用户偏好键注册表：白名单、默认值、结构与大小校验。

- 偏好键格式 `<域>.<模块或页面>.<项>`（历史键 `org_unit_term` 保留原名）。
- 内置通用项：`table.page_size` / `table.density` / `org_unit_term`；业务仓通过
  Django settings.USER_PREFERENCE_EXTRA_MODULE 指向的模块（暴露 `EXTRA_SPECS`）注册
  业务键，platform-core 保持中性。
- `storage="local"` 的键（如敏感筛选条件）禁止写云端，接口层直接拒绝；
  `sensitive=True` 的键在管理后台/偏好设置页脱敏展示。
- `version`：值结构版本；值内 `v`（缺省视为 1）必须等于当前版本，否则拒绝写入。
"""

from __future__ import annotations

import json
from dataclasses import dataclass
from typing import Any

from django.conf import settings
from django.utils.module_loading import import_module

MAX_KEYS_PER_USER = 100
DEFAULT_MAX_BYTES = 8192
STORAGE_ACCOUNT = "account"
STORAGE_LOCAL = "local"

_LIST_MAX_ITEMS = 500
_LIST_ITEM_MAX_LEN = 120


@dataclass(frozen=True)
class PreferenceSpec:
    """一条已注册的偏好键定义。"""

    key: str
    default: Any
    description: str
    group: str = "通用"
    version: int = 1
    type: str = "json_object"  # json_object | column_layout | string_list | enum | int_enum
    field: str = ""
    options: tuple[Any, ...] = ()
    max_bytes: int = DEFAULT_MAX_BYTES
    sensitive: bool = False
    storage: str = STORAGE_ACCOUNT


def _is_str_list(value: Any, *, max_items: int = _LIST_MAX_ITEMS) -> bool:
    if not isinstance(value, list) or len(value) > max_items:
        return False
    return all(isinstance(item, str) and 0 < len(item) <= _LIST_ITEM_MAX_LEN for item in value)


def validate_preference_value(spec: PreferenceSpec, value: Any) -> str | None:
    """校验偏好值；通过返回 None，否则返回中文错误说明。"""
    if not isinstance(value, dict):
        return "偏好值必须为 JSON 对象"
    version = value.get("v", 1)
    if isinstance(version, bool) or not isinstance(version, int) or version != spec.version:
        return f"偏好值版本不匹配（期望 v{spec.version}）"
    try:
        raw_size = len(json.dumps(value, ensure_ascii=False, separators=(",", ":")).encode("utf-8"))
    except (TypeError, ValueError):
        return "偏好值不是合法 JSON"
    if raw_size > spec.max_bytes:
        return f"偏好值过大（{raw_size} > {spec.max_bytes} 字节）"
    if spec.type == "json_object":
        return None
    if spec.type == "int_enum":
        field_value = value.get(spec.field)
        if isinstance(field_value, bool) or not isinstance(field_value, int) or field_value not in spec.options:
            return f"{spec.field} 必须为 {list(spec.options)} 之一"
        return None
    if spec.type == "enum":
        field_value = value.get(spec.field)
        if field_value not in spec.options:
            return f"{spec.field} 必须为 {list(spec.options)} 之一"
        return None
    if spec.type == "string_list":
        if not _is_str_list(value.get(spec.field)):
            return f"{spec.field} 必须为字符串数组"
        return None
    if spec.type == "column_layout":
        if not _is_str_list(value.get("visible")) or not _is_str_list(value.get("known"), max_items=1000):
            return "列设置必须包含字符串数组 visible 与 known"
        return None
    return f"未知的偏好类型 {spec.type}"


_BUILTIN_SPECS: tuple[PreferenceSpec, ...] = (
    PreferenceSpec(
        key="table.page_size",
        default={"v": 1, "size": 20},
        description="列表默认每页条数（10/20/50/100）",
        group="表格",
        type="int_enum",
        field="size",
        options=(10, 20, 50, 100),
        max_bytes=256,
    ),
    PreferenceSpec(
        key="table.density",
        default={"v": 1, "density": "default"},
        description="表格密度（default=宽松 / compact=紧凑）",
        group="表格",
        type="enum",
        field="density",
        options=("default", "compact"),
        max_bytes=256,
    ),
    PreferenceSpec(
        key="org_unit_term",
        default={"v": 1, "value": "department"},
        description="组织单元称谓（department=部门 / team=团队）",
        group="界面",
        type="enum",
        field="value",
        options=("department", "team"),
        max_bytes=256,
    ),
)

_BUILTIN: dict[str, PreferenceSpec] = {spec.key: spec for spec in _BUILTIN_SPECS}
_EXTRA: dict[str, PreferenceSpec] = {}
_extra_loaded = False


def _load_extra_specs() -> None:
    global _extra_loaded
    if _extra_loaded:
        return
    _extra_loaded = True
    module_path = getattr(settings, "USER_PREFERENCE_EXTRA_MODULE", "") or ""
    if not module_path:
        return
    module = import_module(module_path)
    for spec in getattr(module, "EXTRA_SPECS", ()) or ():
        if spec.key in _BUILTIN:
            continue
        _EXTRA[spec.key] = spec


def get_preference_spec(key: str) -> PreferenceSpec | None:
    _load_extra_specs()
    return _BUILTIN.get(key) or _EXTRA.get(key)


def all_preference_specs() -> list[PreferenceSpec]:
    _load_extra_specs()
    specs = list(_BUILTIN_SPECS)
    for key, spec in _EXTRA.items():
        if key not in _BUILTIN:
            specs.append(spec)
    return specs


def public_spec(spec: PreferenceSpec) -> dict[str, Any]:
    """注册表对外形态（GET /api/user/preferences/registry）。"""
    return {
        "key": spec.key,
        "version": spec.version,
        "default": spec.default,
        "description": spec.description,
        "group": spec.group,
        "max_bytes": spec.max_bytes,
        "sensitive": spec.sensitive,
        "storage": spec.storage,
        "type": spec.type,
    }


def reset_registry_cache() -> None:
    """测试/热更新用：清空扩展键缓存，下次访问重新加载。"""
    global _extra_loaded
    _EXTRA.clear()
    _extra_loaded = False
