from django.urls import path


class APIViewRouter:
    """简易路由注册器，用于非 ViewSet 的 DRF APIView。

    替代 DefaultRouter，直接使用 path() 注册视图。
    """

    def __init__(self):
        self.urlpatterns = []

    def register(self, url, view, name=None):
        """注册 APIView 路由"""
        self.urlpatterns.append(path(url, view.as_view(), name=name))

    @property
    def urls(self):
        return self.urlpatterns
