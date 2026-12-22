"""通用后台任务 — 与业务无关的 Celery 任务（缓存预热刷新）。

Celery 应用本身在 `config/celery.py` 装配（`config/__init__.py` 导入即完成注册），
`autodiscover_tasks()` 自动发现各 app 的 `tasks.py`：本模块只放通用任务，业务 app
的定时任务写在自己的 `tasks.py` 里，并在 `config/settings/base.py` 的
`CELERY_TASK_ROUTES` / `CELERY_BEAT_SCHEDULE` 中登记队列与周期。

预热某份查询的做法：在应用启动路径用 `utils.cache_service.register_cache` 注册
prefix + loader + scope + params，到点由本任务遍历注册表刷新（SWR 语义：loader 返回
None 或抛异常视为失败，保留旧缓存；返回非 None 即覆盖，含合法空结果）。任务名默认为
「模块路径.函数名」，登记 beat 时写 `platform_core.core.tasks.refresh_cache_task`。
"""

import logging

from celery import shared_task

logger = logging.getLogger(__name__)


@shared_task
def refresh_cache_task() -> dict:
    """遍历 cache_service 注册表刷新活跃缓存。

    - 只刷新「已存在且未过期」的 key（有用户访问过才预热，避免空转）
    - 主 TTL 两倍以内都持续保鲜，用户任何时候回来都命中缓存
    - 刷新失败不影响（SWR 兜底：用户请求时后台再刷）
    """
    from utils.cache_service import refresh_all_caches

    try:
        refreshed = refresh_all_caches()
    except Exception as e:  # 预热异常不外抛：读路径仍可自建缓存
        logger.warning("缓存预热任务失败: %s", e)
        return {"error": str(e)}
    logger.info("缓存预热完成: %d 个 key 已刷新", refreshed)
    return {"refreshed": refreshed}
