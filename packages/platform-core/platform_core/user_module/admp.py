"""ADManager Plus REST 客户端：平台用户/部门写操作代管 AD。

为什么不是直接 python-ldap：域控常常只开放了管理平台（ADManager Plus）的内置管理员
账号，LDAP 绑定 DN 没有可用写凭据；管理平台登录后能换 AuthTicket 调它的 REST API，
走的仍是同一套审计与授权，所以写 AD 统一从这里走。

设计纪律：

  - 不配就禁用：配置段 `ADManager` 缺失或 `enabled=False` 时所有函数返回 None（调用方照常
    只写平台库），不会因为一段没填的配置把本地用户管理打挂。
  - AD 失败不回滚平台：这是联动，不是以 AD 为准的两阶段提交。调用方照常提交平台数据，
    但要把失败如实告诉操作员，不能静默说同步成功。
  - AuthTicket 缓存：上游 ticket 约 1 小时，缓存到 Redis 并在到期前重取；API 每日有配额，
    不能每次写都重登。
  - 凭据不进日志：异常只记工具名与状态码，不记 URL 里的 AuthToken / 密码。

配置（`config/.config.json5` 的 `ADManager` 段，见 `.config.example.json5`）：

  enabled / url / login_name / password / domain 必填；`auth_domain`（默认内置域
  "ADManager Plus Authentication"）、`product_name`、`user_ou_dn`、`ou_root_dn`、
  `user_template` 可选。
"""

from __future__ import annotations

import json
import logging
import time
from dataclasses import dataclass
from urllib.parse import urlsplit

import httpx
from django.conf import settings
from django.core.cache import cache

logger = logging.getLogger(__name__)

_CACHE_KEY_TICKET = "admp:auth_ticket"
_CACHE_TTL_SECONDS = 3000
_DEFAULT_AUTH_DOMAIN = "ADManager Plus Authentication"
_DEFAULT_PRODUCT_NAME = "ADManager"
_TIMEOUT_SECONDS = 12

# Redis 不可用时（本地开发、单机部署）退化到进程内缓存：ticket 只有几个小时，
# 单进程内复用足够；多进程下各取一次，也只是多花几次登录请求。
_fallback_ticket: tuple[str, float] | None = None


def _ticket_get():
    global _fallback_ticket
    try:
        value = cache.get(_CACHE_KEY_TICKET)
        if value:
            return str(value)
    except Exception:  # noqa: BLE001 - Redis 挂了不该挡住 AD 联动
        pass
    if _fallback_ticket and _fallback_ticket[1] > time.time():
        return _fallback_ticket[0]
    return None


def _ticket_set(ticket: str) -> None:
    global _fallback_ticket
    try:
        cache.set(_CACHE_KEY_TICKET, ticket, _CACHE_TTL_SECONDS)
    except Exception:  # noqa: BLE001
        pass
    _fallback_ticket = (ticket, time.time() + _CACHE_TTL_SECONDS)


def _ticket_clear() -> None:
    global _fallback_ticket
    try:
        cache.delete(_CACHE_KEY_TICKET)
    except Exception:  # noqa: BLE001
        pass
    _fallback_ticket = None


@dataclass(frozen=True)
class AdmpResult:
    """一次 AD 写的结果。`ok=False` 时调用方要把 `message` 呈现给操作员。"""

    ok: bool
    message: str = ""


def _settings() -> dict | None:
    raw = getattr(settings, "ADMANAGER_PLUS", None)
    if not isinstance(raw, dict) or not raw.get("enabled"):
        return None
    if not all(raw.get(key) for key in ("url", "login_name", "password", "domain")):
        logger.warning("[admp] 配置不完整，AD 联动已禁用")
        return None
    return raw


def enabled() -> bool:
    return _settings() is not None


# 最近一次取票失败的原因。诊断页会展示它，因此只保存本地生成的错误说明，
# 不透传可能回显请求数据的上游消息。
_LAST_AUTH_ERROR = ""


def _get_ticket(cfg: dict) -> str | None:
    global _LAST_AUTH_ERROR
    cached = _ticket_get()
    if cached:
        return cached
    _LAST_AUTH_ERROR = ""

    form = {
        "loginName": cfg["login_name"],
        "password": cfg["password"],
        "domainName": cfg.get("auth_domain") or _DEFAULT_AUTH_DOMAIN,
    }
    try:
        base_url = urlsplit(cfg["url"])
        if base_url.query or base_url.fragment or base_url.username is not None:
            _LAST_AUTH_ERROR = "ADManager Plus 地址不能包含查询参数、片段或凭据"
            logger.warning("[admp] 取 AuthTicket 失败: %s", _LAST_AUTH_ERROR)
            return None
        url = f"{base_url.geturl().rstrip('/')}/RestAPI/APIAuthToken"
        response = httpx.post(url, data=form, timeout=_TIMEOUT_SECONDS)
        payload = response.json()
    except (httpx.HTTPError, ValueError) as exc:
        _LAST_AUTH_ERROR = f"取票请求失败（{type(exc).__name__}）"
        logger.warning("[admp] 取 AuthTicket 失败: %s", type(exc).__name__)
        return None
    # 连续失败会被上游限流 1 分钟；只用状态字段分类，不记录上游消息。
    if payload.get("IAM_ERROR_STATUS"):
        _LAST_AUTH_ERROR = "取票被临时拦截，请稍后重试"
        logger.warning("[admp] 取票被限流")
        return None
    if str(payload.get("LoginStatus", "")).lower() != "true":
        _LAST_AUTH_ERROR = "ADManager Plus 拒绝登录"
        logger.warning("[admp] 取 AuthTicket 被拒")
        return None
    ticket = payload.get("AuthTicket")
    if not ticket:
        logger.warning("[admp] AuthTicket 响应缺少票据")
        return None
    _ticket_set(str(ticket))
    return str(ticket)


def _call(tool: str, params: dict, *, retry_on_auth: bool = True) -> object | None:
    """调一把 REST API；返回解析后的 JSON（dict/list），失败返回 None。

    AuthTicket 过期时上游会回未认证，这里重取一次再试——只重取一次，避免配额被登录吃掉。
    """
    cfg = _settings()
    if cfg is None:
        return None
    ticket = _get_ticket(cfg)
    if not ticket:
        return None
    query = {
        "AuthToken": ticket,
        "domainName": cfg["domain"],
        "PRODUCT_NAME": cfg.get("product_name") or _DEFAULT_PRODUCT_NAME,
        **params,
    }
    # 实测：部分版本的 ModifyUser / CreateOU 只认 POST（GET 返回 400 HTML 错误页），
    # 而 APIAuthToken / SearchUser 两种都行。统一走 POST，避免按工具分叉。
    url = f"{cfg['url'].rstrip('/')}/RestAPI/{tool}"
    try:
        response = httpx.post(url, data=query, timeout=_TIMEOUT_SECONDS)
        payload = response.json()
    except (httpx.HTTPError, ValueError) as exc:
        logger.warning("[admp] %s 调用失败: %s", tool, type(exc).__name__)
        return None

    # ticket 失效的几种回法都收敛成"清缓存重取一次"。写工具的答复是列表，
    # 只有 dict 才可能带 LoginStatus；列表那一路交给 `_check_status` 判业务成败。
    invalid = False
    if isinstance(payload, dict):
        invalid = (
            str(payload.get("LoginStatus", "true")).lower() == "false"
            or str(payload.get("status", "")).upper() in {"AUTHENTICATION_FAILED", "INVALID_TOKEN"}
            or "AuthTicket" in str(payload.get("statusMessage", ""))
        )
    if invalid and retry_on_auth:
        _ticket_clear()
        return _call(tool, params, retry_on_auth=False)
    return payload


_OK_STATUS = {"SUCCESS", "1", "TRUE"}


def _ok_status(value: object) -> bool:
    """上游各族的成功值不统一：CreateUser 回 "SUCCESS"，加组/建组回 "1"。"""
    return str(value).strip().upper() in _OK_STATUS


def _check_status(payload: object) -> AdmpResult:
    """上游写工具的答复是列表，逐项含 status / statusMessage。"""
    if payload is None:
        return AdmpResult(False, f"AD 管理平台未响应：{_LAST_AUTH_ERROR or '网络或凭据异常'}")
    if isinstance(payload, dict):
        if _ok_status(payload.get("status")):
            return AdmpResult(True)
        return AdmpResult(False, str(payload.get("statusMessage") or "AD 写入被拒"))
    if isinstance(payload, list):
        failed = [
            str(item.get("statusMessage") or "未知错误")
            for item in payload
            if not _ok_status(item.get("status"))
        ]
        if failed:
            return AdmpResult(False, "；".join(failed[:3]))
        return AdmpResult(True)
    return AdmpResult(False, "AD 答复格式无法识别")


def test_connection() -> tuple[bool, str]:
    """管理页诊断用：真取一次 ticket 并查一页用户，不写任何东西。"""
    cfg = _settings()
    if cfg is None:
        return False, "AD 联动未启用或配置不完整"
    # 不主动清票据：诊断按钮可能被连点，每点一次换一张票在上游看来就是爆破
    if not _get_ticket(cfg):
        return False, f"无法从 ADManager Plus 取得 AuthTicket：{_LAST_AUTH_ERROR or '原因未知'}"
    payload = _call(
        "SearchUser",
        {"range": 1, "startIndex": 1},
    )
    if not isinstance(payload, dict) or str(payload.get("status", "")).upper() != "SUCCESS":
        return False, "AuthTicket 有效，但查询 AD 用户失败"
    return True, f"连接正常，AD 用户数 {payload.get('Count', payload.get('count', '?'))}"


def search_users(keyword: str = "", start: int = 1, range_size: int = 100) -> list[dict] | None:
    payload = _call(
        "SearchUser",
        {"range": range_size, "startIndex": start, "searchText": keyword},
    )
    if not isinstance(payload, dict) or str(payload.get("status", "")).upper() != "SUCCESS":
        return None
    return list(payload.get("UsersList") or [])


def create_user(fields: dict) -> AdmpResult:
    """在 AD 建用户。`fields` 的键是 AD LDAP 属性名（由调用方映射好）。"""
    if not enabled():
        return AdmpResult(True, "AD 联动未启用")
    return _check_status(
        _call("CreateUser", {"inputFormat": json.dumps([fields], ensure_ascii=False)})
    )


def modify_user(sam_account_name: str, fields: dict) -> AdmpResult:
    if not enabled():
        return AdmpResult(True, "AD 联动未启用")
    payload = {"sAMAccountName": sam_account_name, **fields}
    return _check_status(
        _call("ModifyUser", {"inputFormat": json.dumps([payload], ensure_ascii=False)})
    )


def create_ou(name: str, parent_dn: str) -> AdmpResult:
    """在 `parent_dn` 下建 OU。

    `OUName` 是**父 OU 的 DN**，不是新 OU 的完整 DN——实测传 `OU=<name>,<父>` 会多建一层
    嵌套（`OU=<name>,OU=<name>,<父>`），所以这里必须只给父 DN。
    """
    if not enabled():
        return AdmpResult(True, "AD 联动未启用")
    return _check_status(
        _call(
            "CreateOU",
            {"inputFormat": json.dumps([{"name": name, "OUName": parent_dn}], ensure_ascii=False)},
        )
    )


def rename_ou(old_name: str, new_name: str, parent_dn: str) -> AdmpResult:
    """ADManager Plus 没有独立重命名 OU 的 REST API；改为提示操作员到管理台处理。"""
    return AdmpResult(
        False,
        f"AD 部门改名需到 ADManager Plus 手工处理（{old_name} → {new_name}），平台已改",
    )


def delete_ou(name: str, parent_dn: str) -> AdmpResult:
    return AdmpResult(
        False,
        f"AD 部门删除需到 ADManager Plus 手工处理（{name}），平台已删",
    )


def enable_user(sam_account_name: str) -> AdmpResult:
    if not enabled():
        return AdmpResult(True, "AD 联动未启用")
    return _check_status(
        _call("EnableUser", {"inputFormat": json.dumps([{"sAMAccountName": sam_account_name}])})
    )


def disable_user(sam_account_name: str) -> AdmpResult:
    if not enabled():
        return AdmpResult(True, "AD 联动未启用")
    return _check_status(
        _call("DisableUser", {"inputFormat": json.dumps([{"sAMAccountName": sam_account_name}])})
    )


def reset_password(sam_account_name: str, password: str) -> AdmpResult:
    if not enabled():
        return AdmpResult(True, "AD 联动未启用")
    return _check_status(
        _call(
            "ResetPassword",
            {
                "inputFormat": json.dumps(
                    [{"sAMAccountName": sam_account_name, "password": password}],
                    ensure_ascii=False,
                )
            },
        )
    )


def add_users_to_group(
    sam_account_name: str, groups: list[str], *, remove: bool = False
) -> AdmpResult:
    """把用户加进/移出 AD 组（组名用 CN，不加 OU 前缀）。"""
    if not enabled():
        return AdmpResult(True, "AD 联动未启用")
    tool = "RemoveUsersFromGroup" if remove else "AddUsersToGroup"
    key = "removeGroup" if remove else "addGroup"
    return _check_status(
        _call(
            tool,
            {
                "inputFormat": json.dumps(
                    [{"sAMAccountName": sam_account_name}], ensure_ascii=False
                ),
                key: json.dumps(groups, ensure_ascii=False),
            },
        )
    )


def delete_user(sam_account_name: str) -> AdmpResult:
    """从 AD 删除账号（平台侧"删除用户"只做停用，这里是运维级清理入口）。"""
    if not enabled():
        return AdmpResult(True, "AD 联动未启用")
    return _check_status(
        _call(
            "DeleteUser",
            {"inputFormat": json.dumps([{"sAMAccountName": sam_account_name}], ensure_ascii=False)},
        )
    )
