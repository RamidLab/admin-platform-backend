"""
WSGI config for service-backend project.

It exposes the WSGI callable as a module-level variable named ``application``.

For more information on this file, see
https://docs.djangoproject.com/en/5.2/howto/deployment/wsgi/
"""

import os

from django.core.wsgi import get_wsgi_application

os.environ.setdefault("DJANGO_SETTINGS_MODULE", "config.settings.production")

application = get_wsgi_application()

# 预加载 URLConf：--preload fork 后 worker 若在首次请求才导入 config.urls
# 会触发 rest_framework.generics 循环导入；此处让 master 完成全部导入再 fork。
try:
    import config.urls  # noqa: F401, E402
except Exception as e:  # 不应阻断启动
    import logging

    logging.getLogger("wsgi").warning("URLConf 预加载失败（不影响启动）: %s", e)
