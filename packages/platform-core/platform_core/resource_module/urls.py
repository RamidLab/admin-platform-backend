from django.urls import include, path

from platform_core.resource_module import views
from platform_core.resource_module.config import FILE_TYPES
from platform_core.resource_module.views.dict_views import DictView
from utils.routers import APIViewRouter

router = APIViewRouter()
router.register(r"resource/dict", DictView, name="ResourceDict")

urlpatterns = [path("", include(router.urls))]

for file_type in FILE_TYPES:
    urlpatterns += [
        path(
            f"resource/upload/{file_type}",
            views.ResourceUploadView.as_view(),
            {"file_type": file_type},
            name=f"resource_upload_{file_type}",
        ),
        path(
            f"resource/uploads/{file_type}",
            views.ResourcesUploadView.as_view(),
            {"file_type": file_type},
            name=f"resource_uploads_{file_type}",
        ),
    ]
