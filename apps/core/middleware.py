import logging
import time

from django.contrib.auth import get_user_model

User = get_user_model()
logger = logging.getLogger("service.request")


class RequestLogMiddleware:
    """请求日志中间件。

    记录每个 HTTP 请求的 method、path、status、user 和耗时（ms）。
    放在 MIDDLEWARE 列表最外层以覆盖所有请求。

    Attributes:
        get_response: Django 中间件协议——下一个中间件或视图的 callable。
    """

    def __init__(self, get_response):
        self.get_response = get_response

    def __call__(self, request):
        """记录请求并返回响应。

        Args:
            request: Django HttpRequest 对象。

        Returns:
            HttpResponse: 下游返回的响应对象。
        """
        start = time.perf_counter()
        response = self.get_response(request)
        elapsed_ms = int((time.perf_counter() - start) * 1000)

        path = request.path
        # 跳过高频健康检查和 token 校验日志
        if path in ("/api/auth/validate", "/api/auth/health"):
            return response

        user = getattr(request, "user", None)
        if isinstance(user, User) and user.is_authenticated:
            username = getattr(user, "username", "-")
        else:
            username = "-"

        logger.info(
            "%s %s %s %s %sms",
            request.method,
            path,
            response.status_code,
            username,
            elapsed_ms,
        )
        return response
