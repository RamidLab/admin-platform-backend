"""用户偏好键注册表：白名单、默认值、结构与大小校验。

- 偏好键格式 `<域>.<模块或页面>.<项>`（历史键 `org_unit_term` 保留原名）。
- 内置通用项：`table.page_size` / `table.density` / `org_unit_term`；业务项目通过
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

# Vben 界面外壳偏好差异快照（ui.vben.preferences）校验约束
PREFERENCES_SNAPSHOT_ALLOWED_GROUPS = frozenset(
    {
        "app",
        "breadcrumb",
        "copyright",
        "footer",
        "header",
        "logo",
        "navigation",
        "shortcutKeys",
        "sidebar",
        "tabbar",
        "theme",
        "transition",
        "widget",
    }
)
PREFERENCES_SNAPSHOT_MAX_DEPTH = 4
PREFERENCES_SNAPSHOT_MAX_STRING = 200
PREFERENCES_SNAPSHOT_MAX_LIST = 100
PREFERENCES_SNAPSHOT_MAX_KEYS_PER_GROUP = 80
_FORBIDDEN_SNAPSHOT_KEYS = frozenset({"__proto__", "constructor", "prototype"})


@dataclass(frozen=True)
class PreferenceProperty:
    """严格对象偏好（type="strict_object"）的单字段约束。"""

    kind: str  # bool | int
    min: int | None = None
    max: int | None = None


@dataclass(frozen=True)
class PreferenceSpec:
    """一条已注册的偏好键定义。"""

    key: str
    default: Any
    description: str
    group: str = "通用"
    version: int = 1
    type: str = "json_object"  # json_object | column_layout | string_list | enum | int_enum | preferences_snapshot | strict_object
    field: str = ""
    options: tuple[Any, ...] = ()
    properties: tuple[tuple[str, PreferenceProperty], ...] = ()
    max_bytes: int = DEFAULT_MAX_BYTES
    sensitive: bool = False
    storage: str = STORAGE_ACCOUNT


def _is_str_list(value: Any, *, max_items: int = _LIST_MAX_ITEMS) -> bool:
    if not isinstance(value, list) or len(value) > max_items:
        return False
    return all(isinstance(item, str) and 0 < len(item) <= _LIST_ITEM_MAX_LEN for item in value)


def _validate_snapshot_node(node: Any, depth: int, *, path: str) -> str | None:
    """递归校验快照节点：只允许基础类型与基础类型数组，限制层级/长度。"""
    if depth > PREFERENCES_SNAPSHOT_MAX_DEPTH:
        return f"{path} 嵌套层级超过 {PREFERENCES_SNAPSHOT_MAX_DEPTH} 层"
    if isinstance(node, dict):
        if len(node) > PREFERENCES_SNAPSHOT_MAX_KEYS_PER_GROUP:
            return f"{path} 字段数超过 {PREFERENCES_SNAPSHOT_MAX_KEYS_PER_GROUP}"
        for key, value in node.items():
            if not isinstance(key, str) or not key or len(key) > 80:
                return f"{path} 的键名不合法"
            if key in _FORBIDDEN_SNAPSHOT_KEYS:
                return f"{path} 含非法键 {key}"
            error = _validate_snapshot_node(value, depth + 1, path=f"{path}.{key}")
            if error:
                return error
        return None
    if isinstance(node, list):
        if len(node) > PREFERENCES_SNAPSHOT_MAX_LIST:
            return f"{path} 数组长度超过 {PREFERENCES_SNAPSHOT_MAX_LIST}"
        for item in node:
            if isinstance(item, (dict, list)) or item is None:
                return f"{path} 数组仅支持基础类型元素"
            if isinstance(item, str) and len(item) > PREFERENCES_SNAPSHOT_MAX_STRING:
                return f"{path} 字符串长度超过 {PREFERENCES_SNAPSHOT_MAX_STRING}"
            if not isinstance(item, (bool, int, float, str)):
                return f"{path} 数组元素类型不支持"
        return None
    if isinstance(node, str):
        if len(node) > PREFERENCES_SNAPSHOT_MAX_STRING:
            return f"{path} 字符串长度超过 {PREFERENCES_SNAPSHOT_MAX_STRING}"
        return None
    if isinstance(node, (bool, int, float)):
        return None
    return f"{path} 类型不支持"


def _validate_preferences_snapshot(value: dict[str, Any]) -> str | None:
    """校验 Vben 界面外壳偏好差异快照：v/values/custom，values 仅含允许的偏好组。"""
    allowed_top = {"v", "values", "custom"}
    for key in value:
        if key not in allowed_top:
            return f"偏好快照包含未允许的键 {key}"
    values = value.get("values")
    if values is None:
        return "偏好快照缺少 values"
    if not isinstance(values, dict):
        return "values 必须为 JSON 对象"
    for group, group_value in values.items():
        if group not in PREFERENCES_SNAPSHOT_ALLOWED_GROUPS:
            return f"values 含未允许的偏好组 {group}"
        if not isinstance(group_value, dict):
            return f"values.{group} 必须为 JSON 对象"
        if len(group_value) > PREFERENCES_SNAPSHOT_MAX_KEYS_PER_GROUP:
            return f"values.{group} 字段数超过 {PREFERENCES_SNAPSHOT_MAX_KEYS_PER_GROUP}"
        for field, field_value in group_value.items():
            if not isinstance(field, str) or not field or len(field) > 80:
                return f"values.{group} 的键名不合法"
            if field in _FORBIDDEN_SNAPSHOT_KEYS:
                return f"values.{group} 含非法键 {field}"
            if isinstance(field_value, dict):
                return f"values.{group}.{field} 仅支持基础类型或基础类型数组"
            error = _validate_snapshot_node(field_value, 3, path=f"values.{group}.{field}")
            if error:
                return error
    if "custom" in value:
        custom = value["custom"]
        if not isinstance(custom, dict):
            return "custom 必须为 JSON 对象"
        if len(custom) > PREFERENCES_SNAPSHOT_MAX_KEYS_PER_GROUP:
            return f"custom 字段数超过 {PREFERENCES_SNAPSHOT_MAX_KEYS_PER_GROUP}"
        for custom_key, custom_value in custom.items():
            if not isinstance(custom_key, str) or not custom_key or len(custom_key) > 80:
                return "custom 的键名不合法"
            if custom_key in _FORBIDDEN_SNAPSHOT_KEYS:
                return f"custom 含非法键 {custom_key}"
            if isinstance(custom_value, (dict, list)) or custom_value is None:
                return f"custom.{custom_key} 仅支持基础类型"
            error = _validate_snapshot_node(custom_value, 2, path=f"custom.{custom_key}")
            if error:
                return error
    return None


def _validate_strict_object(spec: PreferenceSpec, value: dict[str, Any]) -> str | None:
    """严格对象：只允许 `v` 与声明的字段，逐字段校验类型与数值区间。"""
    declared = {name for name, _ in spec.properties}
    for key in value:
        if key != "v" and key not in declared:
            return f"偏好值包含未允许的字段 {key}"
    for name, prop in spec.properties:
        if name not in value:
            continue
        field_value = value[name]
        if prop.kind == "bool":
            if not isinstance(field_value, bool):
                return f"{name} 必须为布尔值"
            continue
        if prop.kind == "int":
            if isinstance(field_value, bool) or not isinstance(field_value, int):
                return f"{name} 必须为整数"
            if prop.min is not None and field_value < prop.min:
                return f"{name} 不能小于 {prop.min}"
            if prop.max is not None and field_value > prop.max:
                return f"{name} 不能大于 {prop.max}"
            continue
        return f"{name} 的字段约束类型 {prop.kind} 不受支持"
    return None


def validate_preference_value(spec: PreferenceSpec, value: Any) -> str | None:
    """校验偏好值；通过返回 None，否则返回中文错误说明。"""
    if not isinstance(value, dict):
        return "偏好值必须为 JSON 对象"
    version = value.get("v", 1)
    if isinstance(version, bool) or not isinstance(version, int) or version != spec.version:
        return f"偏好值版本不匹配（期望 v{spec.version}）"
    try:
        raw_size = len(json.dumps(value, ensure_ascii=False, separators=(",", ":")).encode("utf-8"))
    except TypeError, ValueError:
        return "偏好值不是合法 JSON"
    if raw_size > spec.max_bytes:
        return f"偏好值过大（{raw_size} > {spec.max_bytes} 字节）"
    if spec.type == "json_object":
        return None
    if spec.type == "strict_object":
        return _validate_strict_object(spec, value)
    if spec.type == "int_enum":
        field_value = value.get(spec.field)
        if (
            isinstance(field_value, bool)
            or not isinstance(field_value, int)
            or field_value not in spec.options
        ):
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
        if not _is_str_list(value.get("visible")) or not _is_str_list(
            value.get("known"), max_items=1000
        ):
            return "列设置必须包含字符串数组 visible 与 known"
        return None
    if spec.type == "preferences_snapshot":
        return _validate_preferences_snapshot(value)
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
    PreferenceSpec(
        key="ui.vben.preferences",
        default={"v": 1, "values": {}},
        description="界面外观与布局（主题 / 布局 / 侧栏 / 页签栏 / 快捷键等，仅存差异快照）",
        group="界面",
        type="preferences_snapshot",
        max_bytes=16384,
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
