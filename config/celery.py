"""Celery 应用实例 — 采集/解析任务的异步执行与定时调度。"""

import os

from celery import Celery, Task

os.environ.setdefault("DJANGO_SETTINGS_MODULE", "config.settings")

app = Celery("service_admin")

# 从 Django settings 读取 CELERY_ 前缀配置
app.config_from_object("django.conf:settings", namespace="CELERY")

# 自动发现各 app 下的 tasks.py
app.autodiscover_tasks()


@app.task(bind=True, ignore_result=True)
def debug_task(self: Task) -> None:
    """调试用任务，打印请求信息。"""
    print(f"Request: {self.request!r}")
