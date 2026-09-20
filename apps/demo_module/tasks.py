"""示例 Celery 任务。

心跳任务的唯一作用是证明"Celery + beat + 结果后端"这条链是通的：
起了 worker + beat 之后，`django_celery_results_taskresult` 表里会按周期多出行。
业务 app 照这个写法加自己的任务，并在 settings.CELERY_BEAT_SCHEDULE 登记周期。
"""

from celery import shared_task
from django.core.cache import cache
from django.utils import timezone


@shared_task(name="apps.demo_module.tasks.demo_heartbeat_task")
def demo_heartbeat_task() -> dict[str, str]:
    """写入一次心跳时间戳（证明 worker 能跑、缓存能写、结果能落库）。"""
    now = timezone.now().strftime("%Y-%m-%d %H:%M:%S")
    cache.set("demo:heartbeat", now, timeout=None)
    return {"beat_at": now}
