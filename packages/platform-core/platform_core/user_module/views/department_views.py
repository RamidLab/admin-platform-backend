from rest_framework.request import Request
from rest_framework.response import Response
from rest_framework.views import APIView

from platform_core.core.errors.codes import Errcode
from platform_core.core.errors.exceptions import BusinessException
from platform_core.core.response import resp
from platform_core.core.tenant_context import current_tenant
from platform_core.core.views import AdminBaseViewMixin, TenantStaffPermission
from platform_core.user_module import admp
from platform_core.user_module.admp_sync import (
    create_department_in_ad as ad_create_department,
)
from platform_core.user_module.models import Department
from platform_core.user_module.serializers import DepartmentSerializer, DepartmentTreeSerializer


class DepartmentListView(AdminBaseViewMixin, APIView):
    """管理端：部门树列表 + 创建部门。"""

    permission_classes = [TenantStaffPermission]

    module_code = "10"
    module_name = "部门管理"
    submodule_code = "30"
    submodule_name = "部门列表"
    category = "DEPT_MGMT"
    route_name = "Departments"

    def get(self, request: Request, **kwargs) -> Response:
        self.view_log(request, **kwargs)
        departments = Department.objects.prefetch_related("children").all()
        tid = int(current_tenant() or 0)
        if tid != 0:
            departments = departments.filter(tenant_id=tid)
        return resp(data=DepartmentTreeSerializer.build_tree(departments), code=Errcode.SUCCESS)

    def post(self, request: Request, **kwargs) -> Response:
        self.view_log(request, **kwargs)
        serializer = DepartmentSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        tid = int(current_tenant() or 0)
        parent = serializer.validated_data.get("parent")
        if parent is not None and int(parent.tenant_id or 0) != tid:
            return resp(code=Errcode.CLIENT_INVALID_PARAMS, msg="上级部门不属于当前租户")
        dept = serializer.save(tenant_id=tid)
        if tid != 0:
            # 外部租户的部门不进平台目录服务
            return resp(
                data=DepartmentSerializer(dept).data,
                code=Errcode.SUCCESS,
                msg="创建成功",
                ad_sync={"ok": True, "message": "外部租户部门不同步 AD"},
            )
        # 部门对应 AD OU；失败不回滚本地，但要把原话给操作员
        ad_result = ad_create_department(dept.name, dept.parent_id)
        message = "创建成功"
        if not ad_result.ok:
            message = f"部门已建，但 AD 组织单位创建失败：{ad_result.message}"
        elif admp.enabled():
            message = "创建成功，AD 组织单位已同步"
        return resp(
            data=DepartmentSerializer(dept).data,
            code=Errcode.SUCCESS,
            msg=message,
            ad_sync={"ok": ad_result.ok, "message": ad_result.message},
        )


class DepartmentDetailView(AdminBaseViewMixin, APIView):
    """管理端：部门详情 / 更新 / 删除（有子部门则拒绝删除）。"""

    permission_classes = [TenantStaffPermission]

    module_code = "10"
    module_name = "部门管理"
    submodule_code = "31"
    submodule_name = "部门详情"
    category = "DEPT_MGMT"

    @staticmethod
    def _get_visible(pk: int):
        dept = Department.objects.prefetch_related("children").get(pk=pk)
        tid = int(current_tenant() or 0)
        if tid != 0 and int(dept.tenant_id or 0) != tid:
            raise BusinessException(Errcode.RBAC_FORBIDDEN, "只能操作本租户的部门")
        return dept

    def get(self, request: Request, pk: int, **kwargs) -> Response:
        self.view_log(request, pk=pk, **kwargs)
        dept = self._get_visible(pk)
        return resp(data=DepartmentSerializer(dept).data, code=Errcode.SUCCESS)

    def put(self, request: Request, pk: int, **kwargs) -> Response:
        self.view_log(request, pk=pk, **kwargs)
        dept = self._get_visible(pk)
        old_name = dept.name
        serializer = DepartmentSerializer(dept, data=request.data, partial=True)
        serializer.is_valid(raise_exception=True)
        parent = serializer.validated_data.get("parent")
        tid = int(current_tenant() or 0)
        if parent is not None and int(parent.tenant_id or 0) != tid:
            return resp(code=Errcode.CLIENT_INVALID_PARAMS, msg="上级部门不属于当前租户")
        serializer.save()
        message = "更新成功"
        ad_sync = {"ok": True, "message": ""}
        if int(dept.tenant_id or 0) != 0:
            ad_sync = {"ok": True, "message": "外部租户部门不同步 AD"}
        else:
            renamed = dept.name != old_name
            # 上游没有"改 OU 名"的接口：本地改名照做，但必须说清 AD 里那个 OU 还是旧名，
            # 否则两边静默漂移、以后对不上账
            if admp.enabled() and renamed:
                message = (
                    f"更新成功；但 AD 里的组织单位仍叫「{old_name}」——"
                    "上游不支持改 OU 名，需到 AD 管理平台手动改名"
                )
                ad_sync = {"ok": False, "message": "上游不支持改 OU 名，AD 里仍是旧名"}
        return resp(
            data=DepartmentSerializer(dept).data,
            code=Errcode.SUCCESS,
            msg=message,
            ad_sync=ad_sync,
        )

    def delete(self, request: Request, pk: int, **kwargs) -> Response:
        self.view_log(request, pk=pk, **kwargs)
        dept = self._get_visible(pk)
        if getattr(dept, "children").exists():
            raise BusinessException(Errcode.FAIL, msg="请先删除子部门")
        name = dept.name
        platform_dept = int(dept.tenant_id or 0) == 0
        dept.delete()
        message = "删除成功"
        ad_sync = {"ok": True, "message": ""}
        if not platform_dept:
            ad_sync = {"ok": True, "message": "外部租户部门不同步 AD"}
        elif admp.enabled():
            message = (
                f"删除成功；AD 里的组织单位「{name}」不会被删（上游无该接口），"
                "需要到 AD 管理平台手动清理"
            )
            ad_sync = {"ok": False, "message": "上游不支持删除 OU，AD 里仍留着这个组织单位"}
        return resp(code=Errcode.SUCCESS, msg=message, ad_sync=ad_sync)
