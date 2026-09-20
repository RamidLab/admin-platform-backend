from django.urls import include, path

from apps.demo_module import views
from utils.routers import APIViewRouter

router = APIViewRouter()

router.register(r"demo/products", views.ProductListView, name="ProductList")
router.register(r"demo/products/<str:code>", views.ProductDetailView, name="ProductDetail")

urlpatterns = [
    path("", include(router.urls)),
]
