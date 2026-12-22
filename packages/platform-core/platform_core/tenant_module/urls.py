from django.urls import path

from platform_core.tenant_module.views import TenantAdminView, TenantDependencyView

urlpatterns = [
    path("tenant/admin", TenantAdminView.as_view(), name="TenantAdmin"),
    path("tenant/admin/dependency", TenantDependencyView.as_view(), name="TenantAdminDependency"),
    path(
        "tenant/admin/<int:tenant_id>",
        TenantAdminView.as_view(),
        name="TenantAdminDetail",
    ),
]
