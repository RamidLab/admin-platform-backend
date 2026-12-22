from django.conf import settings
from rest_framework.request import Request
from rest_framework.response import Response
from rest_framework.views import APIView

from platform_core.core.errors.codes import Errcode
from platform_core.core.response import resp
from platform_core.core.tenant_context import current_tenant
from platform_core.core.views import AdminBaseViewMixin, TenantStaffPermission
from platform_core.user_module import admp


class AdConnectionView(AdminBaseViewMixin, APIView):
    """管理端：AD 联动诊断（真取票 + 查一页用户，不写任何东西）。"""

    permission_classes = [TenantStaffPermission]

    module_code = "10"
    module_name = "部门管理"
    submodule_code = "32"
    submodule_name = "AD 连接"
    category = "DEPT_MGMT"
    route_name = "AdConnection"

    def get(self, request: Request, **kwargs) -> Response:
        self.view_log(request, **kwargs)
        if int(current_tenant() or 0) != 0:
            # 外部租户的人不进平台目录，连"域名/连通状态"都不该探测
            return resp(
                data={
                    "enabled": False,
                    "ok": True,
                    "message": "暂不支持，若有需求可联系平台开通",
                    "domain": "",
                    "tenant": True,
                },
                code=Errcode.SUCCESS,
                msg="暂不支持，若有需求可联系平台开通",
            )
        ok, message = admp.test_connection()
        return resp(
            data={
                "enabled": admp.enabled(),
                "ok": ok,
                "message": message,
                "domain": (getattr(settings, "ADMANAGER_PLUS", {}) or {}).get("domain", ""),
            },
            code=Errcode.SUCCESS,
            msg=message,
        )


class AdUserListView(AdminBaseViewMixin, APIView):
    """管理端：AD 目录里的用户（只读展示，用于核对平台与 AD 是否一致）。"""

    permission_classes = [TenantStaffPermission]
    # 平台方专用：租户管理员不该看到平台目录服务里的账号
    platform_only = True

    module_code = "10"
    module_name = "部门管理"
    submodule_code = "33"
    submodule_name = "AD 用户"
    category = "DEPT_MGMT"
    route_name = "AdUsers"

    def get(self, request: Request, **kwargs) -> Response:
        self.view_log(request, **kwargs)
        keyword = request.GET.get("keyword", "").strip()
        rows = admp.search_users(keyword, start=1, range_size=200)
        if rows is None:
            return resp(
                code=Errcode.FAIL, msg="AD 用户读取失败（管理平台不可达或未启用）", http_status=502
            )
        return resp(data={"items": rows, "total": len(rows)}, code=Errcode.SUCCESS)
