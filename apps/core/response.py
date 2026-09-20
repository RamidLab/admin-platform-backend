__all__ = ["resp", "wrap"]

from typing import Any

from rest_framework.response import Response

from .errors.codes import Errcode


def _standardize(
    data: Any = None, code: Errcode = Errcode.FAIL, msg: str | None = None, **kwargs: Any
) -> dict:
    """
    构造标准的响应数据格式。

    标准格式：{code: int, message: str, data: any}，可选字段：error/prev/next/pages。

    :param data: 要返回的业务数据部分，默认为空。
    :param code: 错误代码，默认为失败。
    :param msg: 错误提示。不提供则默认为 ``code`` 的标签。
    :return: 一个字典。
    """
    body = {
        "code": code.value,
        "message": msg or code.label,
        "data": data,
        **kwargs,
    }
    if "error" in body and body["error"] is None:
        _ = body.pop("error")
    return body


def resp(
    data: Any = None,
    code: Errcode = Errcode.FAIL,
    msg: str | None = None,
    http_status: int | None = None,
    **kwargs: Any,
) -> Response:
    """
    构造标准格式的响应。

    标准响应格式为一个JSON对象，必定包含以下字段：

    - ``code`` 表示错误代码，必定为 integer（int32）。
    - ``message`` 表示错误提示，必定为 string 且不为空字符串，不应存在换行符，不建议以句号结尾。
    - ``data`` 表示业务数据，必定存在，但可以为 ``null`` 或其它任意类型。

    可能包含以下字段：

    - ``prev`` 表示上一页的单个请求 URL，可以为 string 或 ``null``，不为空字符串。
    - ``next`` 表示下一页的单个请求 URL，可以为 string 或 ``null``，不为空字符串。
    - ``pages`` 表示总页数，必定为 integer（int64）。
    - ``error`` 表示需要提供给外部的内部错误，一般为序列化器校验器产生的嵌套数组或嵌套对象，但也可以是其它任意类型。

    注意：
    当 ``code`` 为 2 时，HTTP 状态码 有两种情况：“请求成功”或者“请求被接受但未完成”
    第一种默认 200 无需设置，第二种需要手动传入http_status为 202 Accepted

    :param data: 要返回的业务数据部分，默认为空。
    :param code: 错误代码，默认为失败。
    :param msg: 错误提示，不提供则默认为 ``code`` 的标签。
    :param http_status: HTTP 状态码，根据 code 进行判断
    :return: DRF 响应对象 :class:`Response` 。
    """
    if http_status is None:
        http_status = code.http
    body = _standardize(data, code, msg, **kwargs)
    return Response(body, status=http_status)


def wrap(response: Response, code: Errcode) -> Response:
    """
    如果响应内容不符合标准格式，则封装为标准格式。

    :param response: 原始响应。
    :param code: 从 ``request`` 中推断的错误代码。
    :return: 符合标准格式的响应。
    """
    if (
        not isinstance(response.data, dict)
        or len({"code", "message", "data"} - set(response.data.keys())) > 0
    ):
        response.data = _standardize(response.data, code=code)

    return response
