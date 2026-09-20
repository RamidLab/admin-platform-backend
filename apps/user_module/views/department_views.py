from rest_framework.request import Request
from rest_framework.response import Response
from rest_framework.views import APIView

from apps.core.errors.codes import Errcode
from apps.core.errors.exceptions import BusinessException
from apps.core.response import resp
from apps.core.views import AdminBaseViewMixin
from apps.user_module.models import Department
from apps.user_module.serializers import DepartmentSerializer, DepartmentTreeSerializer


class DepartmentListView(AdminBaseViewMixin, APIView):
    """管理端：部门树列表 + 创建部门。"""

    module_code = "10"
    module_name = "部门管理"
    submodule_code = "30"
    submodule_name = "部门列表"
    category = "DEPT_MGMT"
    route_name = "Departments"

    def get(self, request: Request, **kwargs) -> Response:
        self.view_log(request, **kwargs)
        departments = Department.objects.prefetch_related("children").all()
        return resp(data=DepartmentTreeSerializer.build_tree(departments), code=Errcode.SUCCESS)

    def post(self, request: Request, **kwargs) -> Response:
        self.view_log(request, **kwargs)
        serializer = DepartmentSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        dept = serializer.save()
        return resp(data=DepartmentSerializer(dept).data, code=Errcode.SUCCESS, msg="创建成功")


class DepartmentDetailView(AdminBaseViewMixin, APIView):
    """管理端：部门详情 / 更新 / 删除（有子部门则拒绝删除）。"""

    module_code = "10"
    module_name = "部门管理"
    submodule_code = "31"
    submodule_name = "部门详情"
    category = "DEPT_MGMT"

    def get(self, request: Request, pk: int, **kwargs) -> Response:
        self.view_log(request, pk=pk, **kwargs)
        dept = Department.objects.prefetch_related("children").get(pk=pk)
        return resp(data=DepartmentSerializer(dept).data, code=Errcode.SUCCESS)

    def put(self, request: Request, pk: int, **kwargs) -> Response:
        self.view_log(request, pk=pk, **kwargs)
        dept = Department.objects.get(pk=pk)
        serializer = DepartmentSerializer(dept, data=request.data, partial=True)
        serializer.is_valid(raise_exception=True)
        serializer.save()
        return resp(data=DepartmentSerializer(dept).data, code=Errcode.SUCCESS, msg="更新成功")

    def delete(self, request: Request, pk: int, **kwargs) -> Response:
        self.view_log(request, pk=pk, **kwargs)
        dept = Department.objects.get(pk=pk)
        if getattr(dept, "children").exists():
            raise BusinessException(Errcode.FAIL, msg="请先删除子部门")
        dept.delete()
        return resp(code=Errcode.SUCCESS, msg="删除成功")
