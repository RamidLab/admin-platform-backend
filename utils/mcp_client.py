"""通用 MCP 客户端：注册表驱动的 proxy（HTTP）调用。

    from utils.mcp_client import call_mcp, get_mcp_permissions

    result = call_mcp("product", "add_product", token=token, product_code="001")
    result = call_mcp("product", "list_products", token=token, page=1)
    perms = get_mcp_permissions("product")

调用形态只有一种：httpx 发 JSON-RPC `tools/call` 到 `<url>/mcp`，Authorization 透传 JWT。
外部服务一律独立部署、独立发版，本进程不 import 它们的包。
"""

import importlib.metadata
import json as _json
import logging
import threading
import time
import urllib.request as _urllib

import httpx
from django.conf import settings

logger = logging.getLogger("mcp_client")

# initialize 握手上报的客户端标识：版本取发行包元数据（与 config/settings/base.py 同源），
# 不在代码里写死；源码直跑（未安装为包）时无元数据，用开发占位版本。
_CLIENT_NAME = "service-backend"
try:
    _CLIENT_VERSION = importlib.metadata.version(_CLIENT_NAME)
except importlib.metadata.PackageNotFoundError:
    _CLIENT_VERSION = "0.0.0-dev"


def _service(name: str) -> dict:
    services = getattr(settings, "MCP_SERVICES", {})
    if name not in services:
        raise ValueError(f"未注册的 MCP 服务: {name}")
    return services[name]


# ── proxy 模式 ──


_sessions = threading.local()


# ── proxy 条目化策略与解析辅助 ─────────────────────────────────────────

_DEFAULT_HTTP_TIMEOUT = 30.0
_DEFAULT_RETRY_READS = 3
_DEFAULT_RETRY_WRITES = 0
# 建会话（initialize）的独立预算上限：单次调用预算更小时以调用预算为准（见 _init_session）。
_INIT_TIMEOUT = 10.0

# 读写工具启发式前缀；可用 MCP_SERVICES[svc]["read_tool_prefixes"/"write_tool_prefixes"] 覆盖。
# 说明：写操作（add_/update_/delete_/...）绝不重试（网络重放会重复执行）；
# isError / JSON-RPC error 一律不重试（确定性业务失败），与读写分类无关。
_READ_TOOL_PREFIXES = (
    "get_",
    "list_",
    "search_",
    "query_",
    "export_",
    "read_",
    "show_",
    "count_",
    "check_",
    "ping",
    "health",
    "dict_",
)
_WRITE_TOOL_PREFIXES = (
    "add_",
    "update_",
    "delete_",
    "set_",
    "remove_",
    "move_",
    "archive_",
    "copy_",
    "send_",
    "save_",
    "create_",
    "trigger_",
    "start_",
    "stop_",
    "cancel_",
    "clear_",
    "mark_",
    "collect_",
    "crawl_",
    "login_",
    "logout_",
    "enable_",
    "disable_",
    "import_",
    "export_",
    "verify_",
)


def _svc_policy(
    svc: dict,
    *,
    http_timeout: float | None = None,
    read_retries: int | None = None,
    write_retries: int | None = None,
) -> tuple[float, int, int]:
    """读取服务条目的 http 策略：(timeout秒, 读重试, 写重试)，默认 30s/3/0。

    配置：MCP_SERVICES[svc]["retry"] = {"timeout": 30, "reads": 3, "writes": 0}
    显式入参（**单次调用**覆盖，如预检要有界超时）优先于服务条目配置：调用方对"这一次
    绝不能挂住"的场景给出自己的预算，不改服务级默认。
    """
    retry = svc.get("retry") or {}
    timeout = (
        float(http_timeout)
        if http_timeout is not None
        else float(retry.get("timeout", svc.get("timeout") or _DEFAULT_HTTP_TIMEOUT))
    )
    reads = int(retry.get("reads", _DEFAULT_RETRY_READS)) if read_retries is None else read_retries
    writes = (
        int(retry.get("writes", _DEFAULT_RETRY_WRITES)) if write_retries is None else write_retries
    )
    return timeout, max(1, reads), max(0, writes)


def _is_read_tool(svc: dict, tool: str) -> bool:
    """工具读写属性：先看显式名单（read/write_tool_prefixes），再按前缀启发式。

    **未知前缀一律按写处理（不重试）**：误判为写只损失一次重试机会，误判为读则会在
    网络抖动时把同一笔写重放多遍（`resolve_/approve_/merge_` 这类名字都不在启发式表内）。
    确实需要重试的新读工具，在服务条目里显式声明 `read_tool_prefixes`。
    """
    write_prefixes = tuple(svc.get("write_tool_prefixes") or _WRITE_TOOL_PREFIXES)
    read_prefixes = tuple(svc.get("read_tool_prefixes") or _READ_TOOL_PREFIXES)
    if tool.startswith(write_prefixes):
        return False
    if tool.startswith(read_prefixes):
        return True
    return False


def _json_response_mode(svc: dict) -> bool:
    """服务端启用 FASTMCP_JSON_RESPONSE（或按部署约定只回纯 JSON）时置 true，
    客户端只协商 application/json，避免 SSE 帧解析歧义。"""
    return bool(svc.get("json_response"))


def _content_text(result: dict) -> str | None:
    content = result.get("content")
    if isinstance(content, list) and content:
        first = content[0]
        if isinstance(first, dict):
            text = first.get("text")
            if text:
                return str(text)
    return None


def _extract_tool_payload(data: dict) -> tuple[dict | None, str | None]:
    """解单个 JSON-RPC 响应为业务结果。

    Returns:
        (payload, error_message)：payload 非 None=成功（structuredContent 或
        content[0].text 解析对象）；error_message 非 None=确定性失败
        （JSON-RPC error / result.isError / 无有效内容），调用方不得重试。
    """
    if isinstance(data.get("error"), dict):
        e = data["error"]
        return None, str(e.get("message") or e.get("data") or "MCP JSON-RPC error")
    result = data.get("result")
    if not isinstance(result, dict):
        return None, f"MCP 响应无 result: {type(result)}"
    if result.get("isError"):
        text = _content_text(result)
        return None, (text[:300] if text else "MCP 工具执行错误")
    structured = result.get("structuredContent")
    if isinstance(structured, dict):
        return structured, None
    text = _content_text(result)
    if text:
        try:
            return _json.loads(text), None
        except _json.JSONDecodeError:
            return None, f"MCP 工具返回非 JSON 文本: {text[:200]}"
    return None, "MCP 工具返回空内容"


def _parse_sse_events(raw: str) -> list[dict]:
    """把 text/event-stream 文本切成事件并解析 data（支持多事件/多行 data）。

    旧实现只取首个 data: 行：progress 通知 + 最终 result 多事件时会解析到进度帧。
    现遍历全部事件：JSON-RPC 通知（method 非空）会被 _find_rpc_result 跳过。
    """
    parsed: list[dict] = []
    for block in raw.split("\n\n"):
        data_lines: list[str] = []
        for line in block.splitlines():
            if line.startswith("data:"):
                data_lines.append(line[5:].lstrip())
        if not data_lines:
            continue
        payload = "\n".join(data_lines).strip()
        if not payload:
            continue
        try:
            obj = _json.loads(payload)
        except _json.JSONDecodeError:
            continue
        if isinstance(obj, dict):
            parsed.append(obj)
    return parsed


def _find_rpc_result(payloads: list[dict], request_id: int) -> dict | None:
    """在事件/响应列表中找 tools/call 的最终响应：优先 id 匹配且含 result/error；
    其次返回首个含 result/error 且非通知（无 method）的 dict。"""
    fallback: dict | None = None
    for p in payloads:
        if p.get("method"):
            continue
        if "result" not in p and "error" not in p:
            continue
        if p.get("id") == request_id:
            return p
        if fallback is None:
            fallback = p
    return fallback


def _mint_access_token(user) -> str:
    """为 Django user 签发新的内部 access token（proxy 无显式 token 时按调用签发）。

    token 生命周期：不落进程级长缓存；validate 已只读化，MCP 端每请求
    转发校验（签名/过期/黑名单），token 到期即 401，刷新走 /api/auth/refresh。
    """
    from platform_core.auth_module.tokens import AccessTokenWithRoles

    token = AccessTokenWithRoles()
    token["user_id"] = user.pk
    token["username"] = getattr(user, "username", "")
    if hasattr(user, "info"):
        try:
            token["roles"] = list(user.info.roles.values_list("code", flat=True))
        except Exception:  # noqa: BLE001 —— roles 属增强 claim，缺失不影响校验
            pass
    return str(token)


def _session_cache() -> dict[str, str]:
    """当前线程的 MCP session 缓存（线程本地，避免并发 tools/call 串扰）。"""
    cache = getattr(_sessions, "urls", None)
    if cache is None:
        cache = _sessions.urls = {}
    return cache


def _token_subject(token: str | None) -> str | None:
    """从 JWT 载荷取身份标识（user_id 优先、其次 username）。

    仅作会话缓存隔离键使用，**不做验签**——服务端仍按签名/黑名单校验 token；
    本函数只保证"不同用户的调用不共用同一 MCP 会话"。
    """
    if not token:
        return None
    try:
        import base64

        payload_b64 = token.split(".")[1]
        pad = "=" * (-len(payload_b64) % 4)
        payload = _json.loads(base64.urlsafe_b64decode(payload_b64 + pad))
    except Exception:  # noqa: BLE001 —— 非 JWT/畸形 token：退化为按 token 前段区分
        return f"t{hash(token) & 0xFFFFFFFF:x}"
    uid = payload.get("user_id") or payload.get("uid")
    if uid is not None:
        return f"u{uid}"
    if payload.get("username"):
        return f"n{payload['username']}"
    return f"t{hash(token) & 0xFFFFFFFF:x}"


def _session_key(url: str, token: str | None) -> str:
    """会话隔离键：URL + 调用者身份。

    必要性（实测踩坑）：streamable-http 的 MCP 服务端在 **initialize 请求**上建立
    AuthContext 并在会话内固化（后续 tools/call 的 Authorization 不再改变工具执行时
    可见的 ctx）。若后端按 URL 复用会话，多用户会串号——第一个建会话者的身份会
    决定所有人的可见性与 owner 注入（PENDING 数据对他人可见、owner_id 记错人）。
    因此缓存键必须含身份；无 token（系统/匿名）走同一 key 保持行为不变。
    """
    return f"{url}|{_token_subject(token) or 'anon'}"


def _init_session(
    cache_key: str,
    url: str,
    headers: dict,
    *,
    force: bool = False,
    timeout: float = _DEFAULT_HTTP_TIMEOUT,
) -> str | None:
    """向 MCP 发送 initialize 请求，获取 session ID（按身份键缓存）。

    ``timeout`` 是**单次调用的预算**（会话建立也在这笔预算内，故取调用预算与既有 10s 的较小者）
    ——调用方给了有界预算时，建会话不能自己另开一笔更长的等待。
    """
    if not force and cache_key in _session_cache():
        return _session_cache()[cache_key]
    _session_cache().pop(cache_key, None)
    init_body = {
        "jsonrpc": "2.0",
        "method": "initialize",
        "params": {
            "protocolVersion": "2025-03-26",
            "capabilities": {},
            "clientInfo": {"name": _CLIENT_NAME, "version": _CLIENT_VERSION},
        },
        "id": 0,
    }
    budget = min(float(timeout), _INIT_TIMEOUT)
    for attempt in range(2):
        try:
            with httpx.Client(timeout=budget) as client:
                resp = client.post(f"{url}/mcp", json=init_body, headers=headers)
            sid = resp.headers.get("mcp-session-id")
            if sid:
                _session_cache()[cache_key] = sid
                return sid
        except httpx.HTTPError:
            pass
        if attempt < 1:
            time.sleep(0.2)
    return None


def _call_proxy(
    svc: dict,
    tool: str,
    token: str | None,
    *,
    http_timeout: float | None = None,
    read_retries: int | None = None,
    write_retries: int | None = None,
    **kwargs,
) -> dict:
    """HTTP JSON-RPC tools/call（streamable-http）。

    响应解析：支持纯 JSON（服务端 FASTMCP_JSON_RESPONSE=true / Accept 协商）与
    SSE 流式（遍历全部事件取最终 result，不再只取首个 data: 行）。
    重试：读工具按条目 retry.reads 重试（仅 5xx/空响应/连接超时/解析等瞬时类）；
    写工具不重试；isError / JSON-RPC error / 业务解析失败一律直接返回，防重复执行。
    单次调用预算（``http_timeout``/``read_retries``/``write_retries``）覆盖服务条目配置：
    预检这类"必须快速失败"的调用传有界预算，不把请求挂到前端超时。
    token 生命周期：调用方负责（视图透传请求 token，或 user 场景每次新签），
    本函数不缓存、也不消费 X-New-Access-Token。
    """
    url = svc["url"]
    service = svc.get("prefix", "")
    logger.info("[mcp_client] proxy 调用: service=%s tool=%s url=%s", service, tool, url)
    skey = _session_key(url, token)
    timeout, retry_reads, retry_writes = _svc_policy(
        svc,
        http_timeout=http_timeout,
        read_retries=read_retries,
        write_retries=write_retries,
    )
    read_tool = _is_read_tool(svc, tool)
    max_attempts = max(1, retry_reads if read_tool else retry_writes)
    json_mode = _json_response_mode(svc)

    body = {
        "jsonrpc": "2.0",
        "method": "tools/call",
        "params": {"name": tool, "arguments": kwargs},
        "id": 1,
    }
    headers = {"Accept": "application/json" if json_mode else "application/json, text/event-stream"}
    if token:
        headers["Authorization"] = f"Bearer {token}"

    last_error: str | None = None
    # 会话自愈专属加位：range(max_attempts + 1) 的最后一个 slot 只在
    # 404/-32600 会话失效自愈时可达，常规路径的 continue 判定全部沿用
    # 原预算（attempt + 1 < max_attempts），不会因此多打业务请求
    session_healed = False
    for attempt in range(max_attempts + 1):
        headers.pop("mcp-session-id", None)
        try:
            sid = _init_session(skey, url, headers, force=attempt > 0, timeout=timeout)
            if sid:
                headers["mcp-session-id"] = sid
            if attempt > 0:
                time.sleep(0.5 * attempt)

            with httpx.Client(timeout=timeout) as client:
                resp = client.post(f"{url}/mcp", json=body, headers=headers)
            raw = resp.text or ""

            if not resp.is_success:
                last_error = f"MCP {resp.status_code}: {raw[:200]}"
                _session_cache().pop(skey, None)
                # 会话失效（404/-32600 "Session not found"，MCP streamable-http 规范）：
                # 请求在会话层被拒、服务端从未处理，重建会话重发一次属传输层自愈、
                # 无幂等风险——写工具同样适用（对端没收到过，不算重放）
                if (
                    not session_healed
                    and resp.status_code == 404
                    and "-32600" in raw
                    and "Session not found" in raw
                ):
                    session_healed = True
                    continue
                if resp.status_code >= 500 and read_tool and attempt + 1 < max_attempts:
                    continue
                break

            ct = resp.headers.get("content-type", "")
            payloads: list[dict] | None
            if "text/event-stream" in ct:
                payloads = _parse_sse_events(raw)
            elif json_mode or "application/json" in ct:
                try:
                    obj = _json.loads(raw)
                    payloads = [obj] if isinstance(obj, dict) else []
                except _json.JSONDecodeError as e:
                    last_error = f"MCP 响应 JSON 解析失败: {e}"
                    payloads = None
            else:
                # 未知 content-type：先按 JSON、失败再按 SSE 尝试
                try:
                    obj = _json.loads(raw)
                    payloads = [obj] if isinstance(obj, dict) else []
                except _json.JSONDecodeError:
                    payloads = _parse_sse_events(raw)

            if payloads is None:
                if read_tool and attempt + 1 < max_attempts:
                    continue
                break
            if not payloads:
                last_error = "MCP 响应无有效 JSON/SSE 事件"
                if read_tool and attempt + 1 < max_attempts:
                    continue
                break

            data = _find_rpc_result(payloads, body["id"])
            if data is None:
                last_error = "MCP 响应中未找到 tools/call 结果"
                if read_tool and attempt + 1 < max_attempts:
                    continue
                break

            payload, err = _extract_tool_payload(data)
            if err:
                # isError / JSON-RPC error / 内容不可用：确定性失败，不重试
                last_error = err
                break
            return payload
        except (httpx.ConnectError, httpx.TimeoutException, httpx.RemoteProtocolError) as e:
            last_error = f"MCP 连接/超时: {e}"
            if read_tool and attempt + 1 < max_attempts:
                _session_cache().pop(skey, None)
                continue
            break
        except _json.JSONDecodeError as e:  # 防御（上层已尝试解析）
            last_error = f"MCP 响应解析失败: {e}"
            break
        except Exception as e:  # noqa: BLE001 —— 兜底错误返回给调用方
            last_error = str(e)
            break

    return {"code": -1, "message": last_error or "未知错误", "data": None}


# ── 公共入口 ──


def call_mcp(
    service: str,
    tool: str,
    token: str | None = None,
    user=None,
    *,
    http_timeout: float | None = None,
    read_retries: int | None = None,
    write_retries: int | None = None,
    **kwargs,
) -> dict:
    """按注册表以 proxy（HTTP）调用指定 MCP 服务的工具。

    token：显式 token 优先（视图请求头透传）；否则若提供 Django user，
    每次调用新签短周期内部 token —— validate 已只读化，MCP 端每请求转发校验
    （签名/过期/黑名单），token 到期即 401，刷新走 /api/auth/refresh，本层不续签不缓存。

    ``http_timeout``/``read_retries``/``write_retries``：**单次调用**的 http 策略覆盖
    （缺省=注册表条目配置）。取名刻意不与工具参数同名，避免和业务入参混淆：需要
    "这一笔必须在有界时间内出结果"的调用方（如导入预检里的枚举获取）在这里收窄预算。
    """
    logger.info("[call_mcp] proxy 调用: service=%s tool=%s", service, tool)
    svc = _service(service)

    if not token:
        if user is not None:
            token = _mint_access_token(user)
        else:
            logger.warning(
                "[call_mcp] proxy 调用 service=%s tool=%s 缺少 token 且未提供 user", service, tool
            )
            return {"code": -1, "message": "proxy 模式需要 token 或 user 参数", "data": None}

    return _call_proxy(
        svc,
        tool,
        token,
        http_timeout=http_timeout,
        read_retries=read_retries,
        write_retries=write_retries,
        **kwargs,
    )


def mcp_health(service: str, timeout: float = 5.0) -> dict:
    """探活指定 MCP 服务：GET <url>/health（custom_route，默认不受 auth 保护）。

    返回统一信封（code=0 表示服务可达）+ 附加 service/url/status 便于监控/告警。
    """
    svc = _service(service)
    url = svc["url"]
    extra = {"service": service, "url": url}
    try:
        with httpx.Client(timeout=timeout) as client:
            resp = client.get(f"{url}/health")
        extra["status"] = resp.status_code
        if resp.is_success:
            try:
                data = resp.json()
            except ValueError:
                data = {"raw": resp.text[:500]}
            return {"code": 0, "message": "ok", "data": data, **extra}
        return {
            "code": -1,
            "message": f"HTTP {resp.status_code}: {resp.text[:200]}",
            "data": None,
            **extra,
        }
    except httpx.HTTPError as e:
        return {"code": -1, "message": f"无法连接: {e}", "data": None, **extra, "status": 0}


def get_mcp_permissions(service: str) -> list[dict]:
    """获取指定 MCP 服务的权限码清单（HTTP GET <url>/permissions）。"""
    svc = _service(service)
    try:
        resp = _urllib.urlopen(f"{svc['url']}/permissions", timeout=5)
        data = _json.loads(resp.read().decode())
        return data.get("data", [])
    except OSError, _json.JSONDecodeError:
        logger.warning("获取 %s 权限清单失败（服务未启动？）", service)
        return []
