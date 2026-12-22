"""管理端写操作的落库审计。

审计是副作用，不能因为写日志失败就让用户/角色/权限的合法变更回滚，
所以这里所有异常都吞掉只记日志。
"""

from __future__ import annotations

import ipaddress
import logging

from rest_framework.request import Request

from platform_core.rbac_module.models import AuditLog

logger = logging.getLogger(__name__)

#: 存量审计里的英文动作 → 中文。
#:
#: 历史数据（以及 RBAC 早期写入点）的 `operation` 是 `create`/`update` 这类英文词，
#: 界面上直接摆出来等于让人读代码。这里只翻译**已知**动作，查不到的原样返回——
#: 不猜、也不把生词硬塞进某个中文筐里，原文比错译有用。
OPERATION_LABELS: dict[str, str] = {
    "assign_permissions": "分配权限",
    "assign_roles": "分配角色",
    "batch_activate": "批量启用",
    "batch_deactivate": "批量停用",
    "create": "新建",
    "create_local": "新建本地账号",
    "deactivate": "停用",
    "activate": "启用",
    "delete": "删除",
    "reset_password": "重置口令",
    "test": "测试连接",
    "update": "修改",
    "batch_assign_role": "批量分配角色",
}


def operation_label(operation: str) -> str:
    """英文动作翻中文；新代码直接写中文，因此查不到时原样返回即正确。"""
    text = str(operation or "").strip()
    return OPERATION_LABELS.get(text.lower(), text)


# docker-proxy / 网桥的地址：链路最内侧那几跳永远不是"操作者"。X-Forwarded-For 是
# 由最外层代理逐跳追加的，形如 `真实IP, 代理1, 代理2`，所以取**从右往左第一个非代理
# 地址**才是客户端；只取第一段会把 docker 网关 172.18.0.1 记成来源。
_UNTRUSTED_NETWORKS = tuple(
    ipaddress.ip_network(net)
    for net in (
        "127.0.0.0/8",  # 回环：docker-proxy 监听 127.0.0.1 时添进来的
        "10.0.0.0/8",
        "172.16.0.0/12",  # docker 默认网桥 172.17/172.18 都落在这里
        "192.168.0.0/16",
        "169.254.0.0/16",
        "::1/128",
        "fc00::/7",
        "fe80::/10",
    )
)


def _is_untrusted(address: str) -> bool:
    try:
        parsed = ipaddress.ip_address(address)
    except ValueError:
        # 非 IP 字面量（主机名 / 畸形值）：不当作可信客户端，继续往左找
        return True
    return any(parsed in net for net in _UNTRUSTED_NETWORKS)


def client_ip(request: Request) -> str:
    """操作者 IP：XFF 链里从右往左第一个"非内网/非回环"的地址，再回退 REMOTE_ADDR。

    nginx 在 docker 里时 `$remote_addr` 就是网桥地址，从 XFF 的**左端**取只会拿到同一
    个网桥 IP；真实地址只可能出现在更靠左的某一段（由外层代理写入）。所以从右往左剥
    掉内网跳，剩下的最右一个公网/可信地址才是客户端。全链路都在内网时（例如局域网
    直接访问且没有外层代理），没有公网地址可挑，此时退回链里最左侧的内网地址——那
    才是"离操作者最近"的一跳，而不是网关自己。
    """
    forwarded = request.META.get("HTTP_X_FORWARDED_FOR") or ""
    chain = [part.strip() for part in forwarded.split(",") if part.strip()]
    remote = (request.META.get("REMOTE_ADDR") or "").strip()

    # XFF 由外层逐跳追加：`客户端, 代理1, 代理2`。从右往左剥掉网关/内网跳，
    # 第一个非跳板地址才是操作者；全内网时没有公网地址，取链里最左那一跳。
    for address in reversed(chain):
        if not _is_untrusted(address):
            return address[:64]
    if chain:
        return chain[0][:64]

    # 没有 XFF：REMOTE_ADDR 就是直连对端。nginx 改成 host 网络后这里直接是真实客户端。
    return remote[:64]


def record_audit(
    request: Request,
    *,
    action: int,
    operation: str,
    target_type: str,
    target_id: object = "",
    target_label: str = "",
    detail: dict | None = None,
) -> None:
    """记一条审计。失败只记日志，不影响主操作。

    记成功后给请求打 `_audit_recorded` 标记：视图基类的自动兜底据此跳过，
    避免"一次操作两条审计"（手写那条带字段级 detail，更值得留）。
    """
    try:
        from platform_core.core.tenant_context import current_tenant

        AuditLog.objects.create(
            actor=request.user if getattr(request.user, "is_authenticated", False) else None,
            tenant_id=current_tenant(),
            action=action,
            operation=operation[:32],
            target_type=target_type[:64],
            target_id=str(target_id or "")[:64],
            target_label=(target_label or "")[:128],
            detail=detail or {},
            ip=client_ip(request),
        )
        try:
            request._audit_recorded = True  # type: ignore[attr-defined]
        except AttributeError:
            pass  # 极少数 request 是只读桩件，标记不上也不影响已落库的记录
    except Exception as exc:  # noqa: BLE001 - 审计不得阻断业务
        logger.warning("审计写入失败 action=%s target=%s: %s", action, target_id, exc)
