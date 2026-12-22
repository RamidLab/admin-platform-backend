from django.urls import include, path

from platform_core.auth_module import views
from utils.routers import APIViewRouter

router = APIViewRouter()
router.register(r"csrf", views.CsrfView, name="CsrfToken")
router.register(r"login", views.LoginView, name="Login")
router.register(r"logout", views.LogoutView, name="Logout")
router.register(r"refresh", views.RefreshView, name="Refresh")
router.register(r"validate", views.TokenValidateView, name="TokenValidate")
router.register(r"codes", views.UserAuthCodesView, name="AuthCodes")

urlpatterns = [path("auth/", include(router.urls))]
