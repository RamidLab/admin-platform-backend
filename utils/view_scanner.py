"""扫描 BaseViewMixin 子类的通用工具 — init_permissions / init_route_menu 共用。"""

import importlib
import inspect

from django.apps import apps

from platform_core.core.views import BaseViewMixin


def iter_base_views():
    """遍历所有 app 的 views 模块中的 BaseViewMixin 子类。

    Yields:
        (app_config, view_class) 元组。
    """
    for app_config in apps.get_app_configs():
        try:
            views_module = importlib.import_module(f"{app_config.name}.views")
        except ModuleNotFoundError:
            continue
        for name, obj in inspect.getmembers(views_module):
            if inspect.isclass(obj) and issubclass(obj, BaseViewMixin) and obj is not BaseViewMixin:
                yield app_config, obj
