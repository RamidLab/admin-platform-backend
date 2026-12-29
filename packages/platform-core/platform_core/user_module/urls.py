from django.urls import include, path

from platform_core.user_module import views
from platform_core.user_module.views.ad_views import AdConnectionView, AdUserListView
from platform_core.user_module.views.admin_views import (
    AdminLocalUserCreateView,
    AdminLocalUserPasswordView,
    AdminUserBatchView,
    AdminUserDetailView,
    AdminUserListView,
    AdminUserRoleView,
    AdminUserTenantStatsView,
)
from platform_core.user_module.views.department_views import (
    DepartmentDetailView,
    DepartmentListView,
)
from utils.routers import APIViewRouter

router = APIViewRouter()

# ── 用户端 ──
router.register(r"user/info", views.UserProfileView, name="UserProfile")
router.register(r"user/preferences", views.UserPreferenceView, name="UserPreference")
router.register(
    r"user/preferences/batch", views.UserPreferenceBatchView, name="UserPreferenceBatch"
)
router.register(
    r"user/preferences/registry", views.UserPreferenceRegistryView, name="UserPreferenceRegistry"
)
router.register(r"config/public", views.PublicConfigView, name="PublicConfig")

# ── 管理端 ──
router.register(r"user/admin/list", AdminUserListView, name="AdminUserList")
router.register(r"user/admin/tenant-stats", AdminUserTenantStatsView, name="AdminUserTenantStats")
router.register(r"user/admin/<int:pk>", AdminUserDetailView, name="AdminUserDetail")
router.register(r"user/admin/batch", AdminUserBatchView, name="AdminUserBatch")
router.register(r"user/admin/<int:pk>/roles", AdminUserRoleView, name="AdminUserRoles")
router.register(r"user/admin/local", AdminLocalUserCreateView, name="AdminLocalUserCreate")
router.register(
    r"user/admin/<int:pk>/password", AdminLocalUserPasswordView, name="AdminLocalUserPassword"
)
router.register(r"user/admin/departments", DepartmentListView, name="DepartmentList")
router.register(r"user/admin/departments/<int:pk>", DepartmentDetailView, name="DepartmentDetail")
# AD 联动（可选能力，配置未启用时诊断接口返回 enabled=False，不联网）
router.register(r"user/admin/ad/connection", AdConnectionView, name="AdConnection")
router.register(r"user/admin/ad/users", AdUserListView, name="AdUsers")

urlpatterns = [
    path("", include(router.urls)),
]
