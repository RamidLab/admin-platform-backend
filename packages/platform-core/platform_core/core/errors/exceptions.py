from typing import Any

from .codes import Errcode


class BusinessException(Exception):
    """
    服务/业务层异常类型，携带 Codes 与可选 data/message。
    使用示例：
       raise BusinessException(Codes.USER_ALREADY_EXISTS, "用户名被占用", data={'username': 'a'})
    """

    def __init__(self, code: Errcode | int, msg: str | None = None, data: Any = None):
        super().__init__(msg or (code.label if isinstance(code, Errcode) else str(code)))
        self.code = code
        self.message = msg
        self.data = data
