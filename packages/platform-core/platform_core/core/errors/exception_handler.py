import logging

from django.conf import settings
from rest_framework import exceptions as drf_exceptions
from rest_framework.views import exception_handler as drf_exception_handler

from platform_core.core.errors.codes import Errcode
from platform_core.core.errors.exceptions import BusinessException
from platform_core.core.response import resp

logger = logging.getLogger(__name__)


def _parse_token_error(messages: list[dict]) -> str:
    """将 SimpleJWT 的详细错误信息转为中文。"""
    if not messages:
        return "认证失败：无效凭证"
    first = messages[0]
    detail = first.get("message", "")
    if "expired" in detail.lower():
        return "认证失败：令牌已过期，请重新登录或刷新 token"
    if "blacklisted" in detail.lower():
        return "认证失败：令牌已被注销"
    if "invalid" in detail.lower():
        return "认证失败：令牌无效或解析失败"
    return f"认证失败：{detail}"


def custom_exception_handler(exc, context):
    """DRF 全局异常处理器。

    处理链路：
    1. BusinessException → 直接使用其 code/message/data 构造标准响应。
    2. DRF 内置异常 → 映射到 Errcode 后包装为标准响应。
    3. 未识别异常 → 记录日志，返回 Errcode.FAIL（500）。

    Args:
        exc: 抛出的异常对象。
        context: DRF 上下文字典。

    Returns:
        Response | None: 标准格式的 DRF 响应，或 None（交给上层处理）。
    """
    # 1) 自定义业务异常优先处理
    if isinstance(exc, BusinessException):
        code = exc.code
        assert isinstance(code, Errcode)
        return resp(data=getattr(exc, "data", None), code=code, msg=exc.message)

    # 1.5) Django 模型不存在 → NOT_FOUND
    from django.core.exceptions import ObjectDoesNotExist

    if isinstance(exc, ObjectDoesNotExist):
        kwargs = {"detail": str(exc)} if settings.DEBUG else {}
        return resp(code=Errcode.CLIENT_NOT_FOUND, msg="数据不存在", http_status=404, **kwargs)

    # 2) 交给 DRF 默认处理
    response = drf_exception_handler(exc, context)
    if response is not None:
        msg = None
        data = None
        if isinstance(exc, drf_exceptions.NotAuthenticated):
            code = Errcode.AUTH_NOT_AUTHENTICATED
            msg = "未登录或缺少凭证"
        elif isinstance(exc, drf_exceptions.AuthenticationFailed):
            detail = getattr(exc, "detail", None)
            if isinstance(detail, dict) and detail.get("messages"):
                msg = _parse_token_error(detail["messages"])
                code = (
                    Errcode.AUTH_TOKEN_EXPIRED
                    if "expired" in str(detail).lower()
                    else Errcode.AUTH_TOKEN_INVALID
                )
            else:
                code = Errcode.AUTH_INVALID_CREDENTIALS
                msg = "认证失败：无效凭证"
        elif isinstance(exc, drf_exceptions.PermissionDenied):
            code = Errcode.RBAC_FORBIDDEN
        elif isinstance(exc, drf_exceptions.ValidationError):
            code = Errcode.CLIENT_VALIDATION_FAILED
            # DRF 已经把字段级错误算好在 response.data 里：交出去，别让屏上只剩一句"校验失败"
            data = response.data
            if isinstance(data, dict) and data:
                msg = f"校验失败：{'、'.join(str(name) for name in data)}"
        elif isinstance(exc, drf_exceptions.Throttled):
            code = Errcode.AUTH_TOO_MANY_REQUESTS
        elif isinstance(exc, drf_exceptions.NotFound):
            code = Errcode.CLIENT_NOT_FOUND
        elif isinstance(exc, drf_exceptions.MethodNotAllowed):
            code = Errcode.CLIENT_METHOD_NOT_ALLOWED
        elif isinstance(exc, drf_exceptions.ParseError):
            code = Errcode.CLIENT_PARSE_ERROR
        else:
            code = Errcode.FAIL

        return resp(code=code, msg=msg, http_status=code.http, data=data)

    # 3) 未处理异常 -> 记录并返回通用服务端错误
    logger.exception("未知错误", exc_info=exc)
    kwargs = {"detail": str(exc)} if settings.DEBUG else {}
    return resp(msg="服务器内部错误", **kwargs)
