"""示例域视图 —— 商品 CRUD。

演示一个业务模块要写的全部接线：
- 继承 AdminBaseViewMixin（JWT 认证 + is_staff）并覆写 permission_classes 走动作级权限；
- 声明 module_code / submodule_code / category / route_name，
  `init_permissions` 扫描后自动生成权限码、`init_route_menu` 自动生成前端菜单；
- 统一用 `resp()` 返回 `{code, message, data}`。
"""

from django.db.models import Q
from rest_framework.request import Request
from rest_framework.response import Response
from rest_framework.views import APIView

from apps.demo_module.models import Product, ProductCategoryChoices
from apps.demo_module.serializers import (
    ProductCreateSerializer,
    ProductSerializer,
    ProductUpdateSerializer,
)
from platform_core.core.errors.codes import Errcode
from platform_core.core.permissions import ActionPermission
from platform_core.core.response import resp
from platform_core.core.views import AdminBaseViewMixin

MODULE_CODE = "20"
MODULE_NAME = "示例商品"


def _category_options() -> list[dict[str, object]]:
    return ProductCategoryChoices.to_api()


class ProductListView(AdminBaseViewMixin, APIView):
    """商品列表 + 创建。

    GET  /api/demo/products?keyword=&category=&is_active=&only_active=
    POST /api/demo/products
    """

    module_code = MODULE_CODE
    module_name = MODULE_NAME
    submodule_code = "20"
    submodule_name = "商品列表"
    category = "BUSINESS_OPS"
    route_name = "Demo"
    sub_route_name = "Product"
    permission_classes = [ActionPermission]

    def get(self, request: Request, **kwargs) -> Response:
        self.view_log(request, **kwargs)
        qs = Product.objects.all()

        if keyword := request.GET.get("keyword"):
            qs = qs.filter(Q(code__icontains=keyword) | Q(name__icontains=keyword))
        if category := request.GET.get("category"):
            qs = qs.filter(category=category)
        if request.GET.get("only_active") == "1":
            qs = qs.filter(is_active=True)

        return resp(
            data={
                "total": qs.count(),
                "items": ProductSerializer(qs, many=True).data,
                "category_options": _category_options(),
            },
            code=Errcode.SUCCESS,
        )

    def post(self, request: Request, **kwargs) -> Response:
        self.view_log(request, **kwargs)
        serializer = ProductCreateSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        product = serializer.save()
        return resp(data=ProductSerializer(product).data, code=Errcode.SUCCESS, msg="创建成功")


class ProductDetailView(AdminBaseViewMixin, APIView):
    """商品详情 / 更新 / 上下架 / 删除。

    GET|PUT|DELETE /api/demo/products/<code>
    """

    module_code = MODULE_CODE
    module_name = MODULE_NAME
    submodule_code = "21"
    submodule_name = "商品详情"
    category = "BUSINESS_OPS"
    permission_classes = [ActionPermission]

    def _get_object(self, code: str) -> Product | None:
        return Product.objects.filter(code=code).first()

    def get(self, request: Request, code: str, **kwargs) -> Response:
        self.view_log(request, code=code, **kwargs)
        product = self._get_object(code)
        if product is None:
            return resp(code=Errcode.CLIENT_NOT_FOUND, msg=f"商品 {code} 不存在")
        return resp(data=ProductSerializer(product).data, code=Errcode.SUCCESS)

    def put(self, request: Request, code: str, **kwargs) -> Response:
        self.view_log(request, code=code, **kwargs)
        product = self._get_object(code)
        if product is None:
            return resp(code=Errcode.CLIENT_NOT_FOUND, msg=f"商品 {code} 不存在")
        serializer = ProductUpdateSerializer(product, data=request.data)
        serializer.is_valid(raise_exception=True)
        serializer.save()
        return resp(data=ProductSerializer(product).data, code=Errcode.SUCCESS, msg="更新成功")

    def delete(self, request: Request, code: str, **kwargs) -> Response:
        self.view_log(request, code=code, **kwargs)
        product = self._get_object(code)
        if product is None:
            return resp(code=Errcode.CLIENT_NOT_FOUND, msg=f"商品 {code} 不存在")
        product.delete()
        return resp(code=Errcode.SUCCESS, msg="删除成功")
