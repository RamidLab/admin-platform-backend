__all__ = ["Errcode"]

from rest_framework import status

from utils.models import BaseEnum


class Errcode(BaseEnum):
    """全局 API 错误码。

    三元组：(code: int, label: str, http: int)
    格式 A BB CCC：错误级别 + 模块编号 + 错误编号
    """

    http: int

    def __init__(self, value: int, label: str, *extras):
        object.__setattr__(self, "http", extras[0] if extras else 200)

    CONTINUE = 2, "继续", status.HTTP_200_OK
    DONE = 1, "完成", status.HTTP_200_OK
    SUCCESS = 0, "成功", status.HTTP_200_OK
    FAIL = -1, "失败", status.HTTP_500_INTERNAL_SERVER_ERROR

    # 客户端/校验类（A = -4, BB = 00）
    CLIENT_ERROR = -400000, "客户端错误", status.HTTP_400_BAD_REQUEST
    CLIENT_MISSING_PARAMS = -400100, "缺少必需参数", status.HTTP_422_UNPROCESSABLE_ENTITY
    CLIENT_INVALID_PARAMS = -400101, "参数格式或值无效", status.HTTP_422_UNPROCESSABLE_ENTITY
    CLIENT_VALIDATION_FAILED = -400102, "校验失败", status.HTTP_422_UNPROCESSABLE_ENTITY
    CLIENT_NOT_FOUND = -400103, "资源不存在", status.HTTP_404_NOT_FOUND
    CLIENT_METHOD_NOT_ALLOWED = -400104, "方法不允许", status.HTTP_405_METHOD_NOT_ALLOWED
    CLIENT_PARSE_ERROR = -400105, "请求体格式错误", status.HTTP_400_BAD_REQUEST
    CLIENT_CONFLICT = -400106, "资源冲突", status.HTTP_409_CONFLICT

    # ---------- 认证模块（BB=01） ----------
    AUTH_NOT_AUTHENTICATED = -401000, "认证失败：用户未登录或缺少凭证", status.HTTP_401_UNAUTHORIZED
    AUTH_INVALID_CREDENTIALS = -401001, "认证失败：无效凭证", status.HTTP_401_UNAUTHORIZED
    AUTH_ACCOUNT_DISABLED = -401002, "认证失败：账号已被禁用", status.HTTP_403_FORBIDDEN
    AUTH_TOKEN_EXPIRED = -401003, "认证失败：令牌已过期", status.HTTP_401_UNAUTHORIZED
    AUTH_TOKEN_INVALID = -401004, "认证失败：令牌无效或解析失败", status.HTTP_401_UNAUTHORIZED
    AUTH_TOO_MANY_REQUESTS = -401005, "认证请求过多（限流）", status.HTTP_429_TOO_MANY_REQUESTS
    AUTH_DEVICE_NOT_FOUND = -401006, "设备不存在", status.HTTP_404_NOT_FOUND
    AUTH_IDENTITY_MISMATCH = (
        -401007,
        "认证失败：会话身份不一致，请重新登录",
        status.HTTP_401_UNAUTHORIZED,
    )
    AUTH_LDAP_UNAVAILABLE = -501001, "LDAP 服务不可用", status.HTTP_502_BAD_GATEWAY
    AUTH_JWT_ISSUE_FAILED = -501002, "JWT 签发失败", status.HTTP_500_INTERNAL_SERVER_ERROR
    AUTH_INTERNAL_ERROR = -501003, "认证模块内部错误", status.HTTP_500_INTERNAL_SERVER_ERROR
    AUTH_USER_SYNC_FAILED = -501004, "用户同步失败", status.HTTP_500_INTERNAL_SERVER_ERROR

    # ---------- 用户模块（BB=11） ----------
    USER_NOT_FOUND = -410001, "用户不存在", status.HTTP_404_NOT_FOUND
    USER_ALREADY_EXISTS = -410002, "用户已存在", status.HTTP_409_CONFLICT
    USER_PROFILE_INVALID = -410003, "用户资料无效或不完整", status.HTTP_422_UNPROCESSABLE_ENTITY
    USER_PREFERENCE_NOT_FOUND = -410004, "偏好不存在", status.HTTP_404_NOT_FOUND
    USER_PREFERENCE_KEY_INVALID = (
        -410005,
        "偏好键未注册或非法",
        status.HTTP_422_UNPROCESSABLE_ENTITY,
    )
    USER_PREFERENCE_VALUE_INVALID = (
        -410006,
        "偏好值不符合注册表约束",
        status.HTTP_422_UNPROCESSABLE_ENTITY,
    )
    USER_CREATE_FAILED = -510001, "创建用户失败", status.HTTP_500_INTERNAL_SERVER_ERROR
    USER_UPDATE_FAILED = -510002, "更新用户失败", status.HTTP_500_INTERNAL_SERVER_ERROR
    USER_DELETE_FAILED = -510003, "删除用户失败", status.HTTP_500_INTERNAL_SERVER_ERROR
    USER_DB_ERROR = -510004, "用户模块数据库错误", status.HTTP_500_INTERNAL_SERVER_ERROR
    USER_THIRD_PARTY_SYNC_FAILED = -910001, "第三方用户同步失败", status.HTTP_502_BAD_GATEWAY

    # ---------- RBAC 模块（BB=12） ----------
    RBAC_FORBIDDEN = -412001, "权限不足（禁止访问）", status.HTTP_403_FORBIDDEN
    RBAC_ROLE_NOT_FOUND = -412002, "角色不存在", status.HTTP_404_NOT_FOUND
    RBAC_ASSIGNMENT_INVALID = -412003, "角色分配无效或参数错误", status.HTTP_400_BAD_REQUEST
    RBAC_POLICY_LOAD_FAILED = -512001, "加载权限策略失败", status.HTTP_500_INTERNAL_SERVER_ERROR
    RBAC_DB_ERROR = -512002, "RBAC 模块数据库错误", status.HTTP_500_INTERNAL_SERVER_ERROR
    RBAC_EXTERNAL_POLICY_ERROR = -912001, "外部权限服务返回错误", status.HTTP_502_BAD_GATEWAY
    RBAC_CACHE_ERROR = -512003, "RBAC 缓存操作失败", status.HTTP_500_INTERNAL_SERVER_ERROR

    # ---------- 第三方通用（BB=00, A=-9） ----------
    THIRD_PARTY_ERROR = -900001, "第三方服务错误", status.HTTP_502_BAD_GATEWAY
    THIRD_PARTY_TIMEOUT = -900002, "第三方服务超时", status.HTTP_504_GATEWAY_TIMEOUT
    THIRD_PARTY_INVALID_RESPONSE = -900003, "第三方返回无效响应", status.HTTP_502_BAD_GATEWAY

    # 预留扩展：后续模块按需添加
