"""通用缓存服务 — stale-while-revalidate + 后台预热 + 三级失效。

设计目标（多服务通用）：
  1. 后台每 5 分钟自动刷新活跃缓存（beat 调度），前端永远命中缓存；
  2. 刷新进行中/缓存过期时返回上一次结果（SWR），保证用户体验；
  3. 写操作（新增/更新/删除）主动失效相关缓存，更新者立即见最新；
  4. 数据范围三级区分：platform / team / personal；
  5. 即调即用：注册 loader 即可，多服务共用。

用法示例：
    from utils.cache_service import cached, invalidate, register_cache

    # 1) 装饰器（读路径）：scope 决定缓存隔离粒度
    @cached(prefix="product-list", ttl=600, scope="personal", scope_key="user_id")
    def load_product_list(user_id, page, page_size, filters): ...

    # 2) 写路径失效（数据变更后主动更新缓存）
    invalidate("product-list", scope="platform")
    invalidate("catalog-items", scope="personal", scope_id=request.user.pk)

    # 3) 后台预热注册（beat 每 5 分钟刷新，TTL 中点提前刷，SWR 兜底）
    register_cache(prefix="product-list", loader=load_product_list, ttl=600,
                   scope="personal", scope_key="user_id", params={...})
"""

from __future__ import annotations

import hashlib
import json
import logging
import threading
import time
from collections.abc import Callable
from functools import wraps
from typing import Any

from django.core.cache import cache

logger = logging.getLogger(__name__)

# 范围常量
PLATFORM = "platform"
TEAM = "team"
PERSONAL = "personal"

# 缓存条目结构（单 key 存 JSON）
_CREATED = "c"  # created_at (unix)
_VALUE = "v"  # value（JSON 序列化后的 dict/list/标量）

# 单飞锁 TTL（秒）：并发请求同一 key 只允许一个刷新
_REFRESH_LOCK_TTL = 60

# 范围注册表 key（Redis ZSET: member=完整缓存key, score=范围标签序号）
_SCOPE_INDEX = "__scope_index__"

# 数据账户索引 key（Redis ZSET：member=完整缓存key）——按数据来源账户（如某个上游
# 账号）定向失效。适用"平台/共享数据按查看者 personal 隔离缓存、但数据变化按账户发生"
# 的前缀（如 catalog-items / document-stats）：失效只清该账户相关 key，
# 不碰其它账户与其它用户。
_ACCOUNT_INDEX = "__acct_index__"

# ── 序列化 ──────────────────────────────────────────────


def _dumps(value: Any) -> str:
    """JSON 序列化（支持 dict/list/str/int/float/bool/None）。"""
    return json.dumps(value, ensure_ascii=False, default=str)


def _loads(raw: str | None) -> Any | None:
    if raw is None:
        return None
    try:
        return json.loads(raw)
    except (TypeError, ValueError):
        return None


def _key(prefix: str, scope: str, scope_id: str | int | None, params: dict | None) -> str:
    """构造缓存 key：{prefix}:{scope}[:{scope_id}]:{params_digest}"""
    digest = ""
    if params:
        digest = hashlib.md5(
            repr(sorted((str(k), repr(v)) for k, v in params.items())).encode()
        ).hexdigest()[:16]
    parts = [prefix, scope]
    if scope_id is not None and scope != PLATFORM:
        parts.append(str(scope_id))
    if digest:
        parts.append(digest)
    return ":".join(parts)


def _scope_tag(scope: str) -> int:
    return {PLATFORM: 0, TEAM: 1, PERSONAL: 2}.get(scope, 0)


def _scope_key(prefix: str, scope: str, scope_id: str | int | None) -> str:
    """范围索引 key（供失效扫描）。"""
    return f"{prefix}:{_SCOPE_INDEX}:{scope}" + (f":{scope_id}" if scope_id is not None else "")


def _account_index_key(prefix: str, account: str) -> str:
    """账户索引 key（供按数据源账户定向失效扫描）。"""
    return f"{prefix}:{_ACCOUNT_INDEX}:{account}"


def _client():
    """底层 Redis 客户端（django cache 后端）。"""
    return cache


# ── 读路径（SWR） ───────────────────────────────────────


def _refresh_async(
    prefix: str,
    full_key: str,
    loader: Callable,
    ttl: int,
    scope: str,
    scope_id: str | int | None,
    account: str | None = None,
) -> None:
    """异步刷新单个 key（当前线程/事件循环之外）。

    loader 返回语义：None/抛异常 = 刷新失败（保留旧缓存，SWR 兜底）；
    返回非 None（含 items 空的合法空结果，如数据库被清空） = 成功，覆盖旧值。
    """
    lock_key = f"{full_key}:__lock__"

    def _do():
        # 单飞：同一 key 并发只刷一次
        try:
            if not _client().add(lock_key, "1", timeout=_REFRESH_LOCK_TTL):
                return  # 已有刷新进行中
        except Exception:
            pass
        try:
            value = loader()
            if value is None:
                # 失败（MCP 不可用等）：保留旧缓存，下次再刷
                logger.warning("cache refresh %s loader 返回 None，保留旧缓存", full_key)
                return
            _set_entry(full_key, value, ttl)
            _index_key(prefix, full_key, scope, scope_id, account=account)
            logger.info("cache refresh %s", full_key)
        except Exception as e:
            logger.warning("cache refresh %s 失败: %s", full_key, e)
        finally:
            try:
                _client().delete(lock_key)
            except Exception:
                pass

    # 后台线程刷新（不阻塞请求）；生产可用 celery 任务替代
    threading.Thread(target=_do, daemon=True).start()


def _get_entry(full_key: str) -> tuple[Any, float] | None:
    """读取缓存条目 (value, created_at)；未命中返回 None。"""
    try:
        raw = _client().get(full_key)
    except Exception:
        return None
    if not raw:
        return None
    entry = _loads(raw)
    if not isinstance(entry, dict) or _VALUE not in entry:
        return None
    return entry.get(_VALUE), float(entry.get(_CREATED) or 0)


def _set_entry(full_key: str, value: Any, ttl: int) -> None:
    try:
        _client().set(
            full_key,
            _dumps({_VALUE: value, _CREATED: time.time()}),
            timeout=ttl * 2,  # 主 TTL 两倍：过期后仍可读旧值做 SWR
        )
    except Exception:
        pass


def _index_key(
    prefix: str, full_key: str, scope: str, scope_id: str | int | None, account: str | None = None
) -> None:
    """把 key 记入范围索引（ZSET）+ 可选账户索引，供按范围/账户失效扫描。"""
    try:
        _client().zadd(_scope_key(prefix, scope, scope_id), {full_key: time.time()})
    except Exception:
        pass
    if account:
        try:
            _client().zadd(_account_index_key(prefix, str(account)), {full_key: time.time()})
        except Exception:
            pass


def _extract_param(name: str | None, func: Callable, args: tuple, kwargs: dict) -> Any:
    """从函数调用中提取指定参数名的值（支持位置/关键字）；name 为空返回 None。"""
    if not name:
        return None
    if name in kwargs:
        return kwargs[name]
    import inspect

    sig = inspect.signature(func)
    for i, pname in enumerate(sig.parameters.keys()):
        if pname == name and i < len(args):
            return args[i]
    return None


def cached(
    prefix: str,
    *,
    ttl: int = 600,
    scope: str = PLATFORM,
    scope_key: str | None = None,
    account_key: str | None = None,
):
    """读路径缓存装饰器（SWR）。

    Args:
        prefix: 缓存命名空间（如 "product-list"）。
        ttl: 主缓存 TTL（秒）。
        scope: 隔离粒度 platform / team / personal。
        scope_key: 函数参数名，取该参数值作为 scope_id
                   （personal 时通常传 user_id，team 时传 team_id）。
        account_key: 函数参数名，取该参数值作为"数据账户"登记进账户索引
                     （供 invalidate_account 按账户定向失效；如 source_account）。

    用法：
        @cached("product-list", ttl=600, scope="personal", scope_key="user_id",
                account_key="source_account")
        def load_product_list(user_id, source_account, page, page_size, filters): ...
    """

    def decorator(func: Callable) -> Callable:
        @wraps(func)
        def wrapper(*args, **kwargs):
            # 提取 scope_id（从函数参数）
            scope_id: str | int | None = _extract_param(scope_key, func, args, kwargs)
            account: str | None = _extract_param(account_key, func, args, kwargs)
            params = _build_params(func, args, kwargs)
            full_key = _key(prefix, scope, scope_id, params)

            # 1) 命中且未过期 → 直接返回
            entry = _get_entry(full_key)
            if entry is not None:
                value, created = entry
                if time.time() - created < ttl:
                    return value
                # 过期但仍有旧值 → SWR：返回旧值 + 后台刷新
                _refresh_async(
                    prefix,
                    full_key,
                    lambda: func(*args, **kwargs),
                    ttl,
                    scope,
                    scope_id,
                    account=account,
                )
                return value

            # 2) 无缓存 → 同步加载
            value = func(*args, **kwargs)
            if value is None:
                # loader 失败（None）：不写缓存，调用方走自己的兜底（如直连 MCP）
                return None
            _set_entry(full_key, value, ttl)
            _index_key(prefix, full_key, scope, scope_id, account=account)
            return value

        return wrapper

    return decorator


def _build_params(func: Callable, args: tuple, kwargs: dict) -> dict:
    """把函数参数转成缓存 key 用的 params dict（排除 loader 内部状态）。"""
    import inspect

    sig = inspect.signature(func)
    params = {}
    param_names = list(sig.parameters.keys())
    for i, name in enumerate(param_names):
        if i < len(args):
            params[name] = args[i]
        elif name in kwargs:
            params[name] = kwargs[name]
    # 去掉可能含未序列化对象的参数（如 request/user）
    clean = {}
    for k, v in params.items():
        if v is None or isinstance(v, (str, int, float, bool)):
            clean[k] = v
        elif isinstance(v, (list, dict)):
            clean[k] = v
    return clean


# ── 失效（写路径） ─────────────────────────────────────


def invalidate(prefix: str, *, scope: str = PLATFORM, scope_id: str | int | None = None) -> int:
    """按范围失效缓存。

    - platform: 删该前缀所有 key（所有用户/团队）
    - team + team_id: 删该团队所有成员 key
    - personal + user_id: 删该用户 key

    用 django-redis delete_pattern（自动处理 KEY_PREFIX/version），
    zadd 索引用于精确范围扫描，模糊删除兜底未入索引的 key。
    返回删除的 key 数。

    后端要求：ZSET 索引与 delete_pattern 都是 redis 能力——未配 REDIS_URL 时
    （locmem 兜底后端）这些调用会抛异常并被吞掉，主动失效退化为"等 TTL 过期 +
    SWR 后台刷新"，功能正确但更新者不会立即见最新。生产要主动失效就配 Redis。
    """
    client = _client()
    removed = 0
    try:
        # 1) 精确范围：该范围索引下所有 key
        index_key = _scope_key(prefix, scope, scope_id)
        keys = client.zrange(index_key, 0, -1)
        for k in keys:
            try:
                client.delete(k)
            except Exception:
                pass
        removed += len(keys)
        try:
            client.delete(index_key)
        except Exception:
            pass

        # 2) 范围模式删除（delete_pattern 自动处理前缀/version）
        if scope == PLATFORM:
            # 全前缀：数据 + 索引
            client.delete_pattern(f"{prefix}:*")
            removed += 1  # 模糊计数（实际数量不精确）
        elif scope == TEAM and scope_id is not None:
            client.delete_pattern(f"{prefix}:{TEAM}:{scope_id}:*")
            removed += 1
        elif scope == PERSONAL and scope_id is not None:
            client.delete_pattern(f"{prefix}:{PERSONAL}:{scope_id}:*")
            removed += 1
    except Exception as e:
        logger.warning("cache invalidate %s %s 失败: %s", prefix, scope, e)
    return removed


def invalidate_pattern(prefix: str, pattern: str = "*") -> int:
    """按 key 模式失效（精确控制，如按 account_name 前缀）。"""
    client = _client()
    try:
        client.delete_pattern(f"{prefix}:{pattern}")
        return 1
    except Exception as e:
        logger.warning("cache invalidate_pattern %s 失败: %s", prefix, e)
        return 0


def invalidate_account(prefix: str, account: str) -> int:
    """按数据账户定向失效：删除该 prefix 下登记到该账户的全部缓存 key（所有查看者）。

    适用"平台/共享数据按查看者 personal 隔离缓存、但数据变化按账户发生"的前缀
    （如 catalog-items / document-stats）：单个账户的数据变更只影响该账户 → 只清该
    账户相关的 key（各查看者各自的缓存），不碰其它账户页面，普通用户操作也不会全平台失效。
    前提：读路径 get_cached/@cached 写入时传了 account 参数登记账户索引。
    """
    if not account:
        return 0
    client = _client()
    removed = 0
    try:
        index_key = _account_index_key(prefix, str(account))
        keys = client.zrange(index_key, 0, -1)
        for k in keys:
            try:
                client.delete(k)
            except Exception:
                pass
        removed += len(keys)
        try:
            client.delete(index_key)
        except Exception:
            pass
    except Exception as e:
        logger.warning("cache invalidate_account %s %s 失败: %s", prefix, account, e)
    return removed


def invalidate_cache(prefix: str, *, scope: str = PLATFORM, scope_key: str | None = None):
    """写路径失效装饰器：函数成功执行后按范围失效缓存。

    用法：
        @invalidate_cache("product-list", scope="platform")
        def create_product(...): ...

        @invalidate_cache("catalog-items", scope="personal", scope_key="user_id")
        def update_catalog(user_id, ...): ...
    """

    def decorator(func: Callable) -> Callable:
        @wraps(func)
        def wrapper(*args, **kwargs):
            result = func(*args, **kwargs)
            scope_id: str | int | None = None
            if scope_key:
                if scope_key in kwargs:
                    scope_id = kwargs[scope_key]
                else:
                    import inspect

                    sig = inspect.signature(func)
                    for i, name in enumerate(sig.parameters.keys()):
                        if name == scope_key and i < len(args):
                            scope_id = args[i]
                            break
            invalidate(prefix, scope=scope, scope_id=scope_id)
            return result

        return wrapper

    return decorator


# ── 后台预热（beat 每 5 分钟） ─────────────────────────


# 缓存资源注册表：{prefix: {"loader": fn, "ttl": int, "scope": str,
#                            "scope_key": str|None, "params": dict, "active": bool}}
CACHE_REGISTRY: dict[str, dict] = {}


def register_cache(
    prefix: str,
    *,
    loader: Callable,
    ttl: int = 600,
    scope: str = PLATFORM,
    scope_key: str | None = None,
    scope_id: str | int | None = None,
    params: dict | None = None,
) -> None:
    """注册一个后台预热资源。

    Args:
        prefix: 与 @cached 的 prefix 一致。
        loader: 无参或带默认参数的加载函数（刷新时调用）。
        ttl: 缓存 TTL（秒），预热在 TTL 中点执行。
        scope: 隔离粒度。
        scope_key: 若 loader 需要 scope_id 参数，这里指定参数名（刷新时用注册的 params）。
        scope_id: 预热目标 key 的**范围值**（如 personal 的 user_id）。给了它就用它构造 key，
                   预热写入的 key 才与"该范围查看者自己请求时"的 key 一致；不给则沿用
                   scope_key 的旧行为。
        params: 预热用的固定参数（如默认页查询参数）。
    """
    CACHE_REGISTRY[prefix] = {
        "loader": loader,
        "ttl": ttl,
        "scope": scope,
        "scope_key": scope_key,
        "scope_id": scope_id,
        "params": params or {},
    }
    logger.info("cache 预热注册: %s ttl=%s scope=%s", prefix, ttl, scope)


def refresh_all_caches() -> int:
    """遍历注册表，刷新所有活跃缓存（beat 任务调用）。

    只刷新「存在且未过期」的 key（有用户访问过才预热，避免空转）；
    刷新前检查锁，保证单飞；刷新后主 key 更新，用户下次命中最新。
    """
    from django.core.cache import cache as _cache

    refreshed = 0
    for prefix, cfg in list(CACHE_REGISTRY.items()):
        if not cfg.get("active", True):
            continue
        try:
            # 只刷新「注册参数对应的 key」（= 视图 get_cached 用相同 params 生成的 key）。
            # 绝不扫描整个前缀覆盖其他参数组合的 key——固定 loader 会污染用户翻页/筛选
            # 的缓存（数据错乱）。其他参数组合的 key 由用户请求自建 + SWR 保鲜。
            # 范围值优先取显式 scope_id（预热 key 才能与目标查看者的 key 对上），
            # 未注册时沿用 scope_key 的旧行为（不改动既有注册项）。
            scope_id = cfg.get("scope_id")
            if scope_id is None:
                scope_id = cfg.get("scope_key")
            target_key = _key(prefix, cfg["scope"], scope_id, cfg["params"])
            # 存在才刷（用户访问过或 warm HTTP 请求建过）；保留期内（ttl*2）都刷新，
            # 只要访问过一次，beat 每 5 分钟持续保鲜，用户任何时候回来都命中缓存。
            entry_raw = _cache.get(target_key)
            entry = _loads(entry_raw) if entry_raw else None
            if not isinstance(entry, dict):
                continue
            created = float(entry.get(_CREATED) or 0)
            ttl = cfg["ttl"]
            if time.time() - created >= ttl * 2:
                continue
            lock_key = f"{target_key}:__lock__"
            try:
                if not _cache.add(lock_key, "1", timeout=_REFRESH_LOCK_TTL):
                    continue
            except Exception:
                continue
            try:
                value = cfg["loader"](**cfg["params"])
                # loader 返回语义：None = 刷新失败（MCP 不可用等）→ 保留旧缓存
                # （SWR 兜底，避免把好缓存冲成"暂无数据"）；返回非 None 即成功，
                # 即便结果是空（items 为空/空列表——如数据库被清空）也应覆盖旧缓存，
                # 否则"清空数据"这类合法操作会被旧缓存卡住（清库后页面长期显示旧数据）。
                if value is None:
                    logger.warning("预热 %s loader 返回 None，保留旧缓存", target_key)
                    continue
                _set_entry(target_key, value, ttl)
                refreshed += 1
            except Exception as e:
                logger.warning("预热 %s 失败: %s", target_key, e)
            finally:
                try:
                    _cache.delete(lock_key)
                except Exception:
                    pass
        except Exception as e:
            logger.warning("预热 %s 失败: %s", prefix, e)
    logger.info("缓存预热完成: %d 个 key 已刷新", refreshed)
    return refreshed


def refresh_all_caches_task():
    """Celery beat 任务入口（每 5 分钟）。"""
    return refresh_all_caches()


# ── 快捷入口 ───────────────────────────────────────────


def get_cached(
    prefix: str,
    *,
    loader: Callable,
    ttl: int = 600,
    scope: str = PLATFORM,
    scope_id: str | int | None = None,
    params: dict | None = None,
    account: str | None = None,
) -> Any:
    """无装饰器版：即调即用。

    用法：
        data = get_cached("product-list", loader=lambda: load_product_list(**p),
                          ttl=600, scope="personal", scope_id=user_id, params=p,
                          account=source_account)  # 可选：登记账户索引供定向失效
    """
    full_key = _key(prefix, scope, scope_id, params)
    entry = _get_entry(full_key)
    if entry is not None:
        value, created = entry
        if time.time() - created < ttl:
            return value
        _refresh_async(prefix, full_key, loader, ttl, scope, scope_id, account=account)
        return value
    value = loader()
    if value is None:
        # loader 失败（None）：不写缓存，调用方走自己的兜底（如直连 MCP）
        return None
    _set_entry(full_key, value, ttl)
    _index_key(prefix, full_key, scope, scope_id, account=account)
    return value
