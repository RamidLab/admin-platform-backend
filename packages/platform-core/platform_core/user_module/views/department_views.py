from rest_framework.request import Request
from rest_framework.response import Response
from rest_framework.views import APIView

from platform_core.core.errors.codes import Errcode
from platform_core.core.errors.exceptions import BusinessException
from platform_core.core.response import resp
from platform_core.core.tenant_context import current_tenant
from platform_core.core.views import AdminBaseViewMixin, TenantStaffPermission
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
        return resp(data=DepartmentSerializer(dept).data, code=Errcode.SUCCESS, msg="创建成功")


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
        serializer = DepartmentSerializer(dept, data=request.data, partial=True)
        serializer.is_valid(raise_exception=True)
        parent = serializer.validated_data.get("parent")
        tid = int(current_tenant() or 0)
        if parent is not None and int(parent.tenant_id or 0) != tid:
            return resp(code=Errcode.CLIENT_INVALID_PARAMS, msg="上级部门不属于当前租户")
        serializer.save()
        return resp(data=DepartmentSerializer(dept).data, code=Errcode.SUCCESS, msg="更新成功")

    def delete(self, request: Request, pk: int, **kwargs) -> Response:
        self.view_log(request, pk=pk, **kwargs)
        dept = self._get_visible(pk)
        if getattr(dept, "children").exists():
            raise BusinessException(Errcode.FAIL, msg="请先删除子部门")
        dept.delete()
        return resp(code=Errcode.SUCCESS, msg="删除成功")
