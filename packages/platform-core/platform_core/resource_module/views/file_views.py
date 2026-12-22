from rest_framework.request import Request
from rest_framework.response import Response
from rest_framework.views import APIView
from rest_framework_simplejwt.authentication import JWTAuthentication

from platform_core.core.errors.codes import Errcode
from platform_core.core.response import resp
from platform_core.core.views import BaseViewMixin
from platform_core.resource_module.services import FileService


class ResourceUploadView(BaseViewMixin, APIView):
    """单文件上传。type 由 URL 路由注入，前端不可篡改。"""

    module_code = "02"
    module_name = "资源管理"
    submodule_code = "00"
    submodule_name = "上传"

    authentication_classes = [JWTAuthentication]

    def post(self, request: Request, file_type: str = "avatar", **kwargs) -> Response:
        self.view_log(request, **kwargs)
        result = FileService.upload(request, file_type)
        return resp(data=result, code=Errcode.SUCCESS)


class ResourcesUploadView(BaseViewMixin, APIView):
    """批量上传。type 由 URL 路由注入，前端不可篡改。"""

    module_code = "02"
    module_name = "资源管理"
    submodule_code = "01"
    submodule_name = "批量上传"

    authentication_classes = [JWTAuthentication]

    def post(self, request: Request, file_type: str = "avatar", **kwargs) -> Response:
        self.view_log(request, **kwargs)
        results = FileService.upload_batch(request, file_type)
        return resp(data=results, code=Errcode.SUCCESS)
