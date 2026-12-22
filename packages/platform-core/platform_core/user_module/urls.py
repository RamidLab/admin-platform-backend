from django.urls import include, path

from platform_core.user_module import views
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

urlpatterns = [
    path("", include(router.urls)),
]
