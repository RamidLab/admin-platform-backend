__all__ = ["AuthBaseViewMixin"]

from platform_core.core.views import BaseViewMixin


class AuthBaseViewMixin(BaseViewMixin):
    """认证模块视图基类：module_code=01，全局范围。"""

    module_code = "01"
    module_name = "认证模块"

    scope_type = "GLOBAL"
    category = "SYSTEM_CFG"
