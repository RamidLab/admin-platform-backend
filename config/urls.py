from django.contrib import admin
from django.urls import include, path
from drf_spectacular.views import SpectacularAPIView

urlpatterns = [
    path("admin/", admin.site.urls),
    path("api/schema/", SpectacularAPIView.as_view(), name="schema"),
    path(
        "api/",
        include(
            [
                path("", include("platform_core.auth_module.urls")),
                path("", include("platform_core.user_module.urls")),
                path("", include("platform_core.resource_module.urls")),
                path("", include("platform_core.rbac_module.urls")),
                path("", include("platform_core.tenant_module.urls")),
                # 示例业务域（商品 CRUD）：做自己的业务时复制 demo_module 换掉模型与视图
                path("", include("apps.demo_module.urls")),
            ]
        ),
    ),
]
