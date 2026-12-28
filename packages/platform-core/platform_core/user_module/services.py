__all__ = ["UserService", "get_user_team_ids"]

import logging

from platform_core.core.errors.codes import Errcode
from platform_core.core.errors.exceptions import BusinessException

logger = logging.getLogger(__name__)


def get_user_team_ids(user) -> list[int]:
    """用户所属部门（团队）ID 列表（含下级部门树）。

    Args:
        user: Django User（带 info）。

    Returns:
        list[int]: 部门 ID 列表；无部门时返回空列表。
    """
    from platform_core.user_module.models import Department  # 延迟导入避免循环

    info = getattr(user, "info", None)
    dept: Department | None = getattr(info, "department", None) if info else None
    if dept is None:
        return []
    ids: list[int] = [dept.pk]
    queue: list[Department] = list(dept.children.all())
    while queue:
        node: Department = queue.pop()
        ids.append(node.pk)
        queue.extend(node.children.all())
    return ids


class UserService:
    """用户服务：状态校验与资料组装。"""

    @staticmethod
    def validate_user(user):
        """校验用户是否存在且未被禁用。

        Args:
            user: Django User 对象（可能为 None）。

        Returns:
            User: 校验通过的用户对象。

        Raises:
            BusinessException: 用户不存在（USER_NOT_FOUND）或已禁用（AUTH_ACCOUNT_DISABLED）。
        """
        if not user:
            logger.warning("用户不存在")
            raise BusinessException(Errcode.USER_NOT_FOUND)
        if not user.is_active:
            raise BusinessException(Errcode.AUTH_ACCOUNT_DISABLED)
        return user

    @staticmethod
    def build_user_profile(user, serializer_cls):
        """从 User 对象构建前端所需的 profile 字典。

        合并 User 基础字段 + UserInfo 扩展字段 + 角色列表。

        Args:
            user: Django User 对象。
            serializer_cls: UserSerializer 类。

        Returns:
            dict: {userId, username, email, realName, roles, desc, homePath, phone, avatar, gender, department}
        """
        user_data = serializer_cls(user).data
        user_info = user_data.get("user_info")

        first = user_data.get("first_name") or user.first_name or ""
        last = user_data.get("last_name") or user.last_name or ""
        if last or first:
            real_name = f"{last}{first}".strip()
        else:
            real_name = user_data.get("username", "")
        nickname = user_info.get("nickname") or real_name or user_data.get("username", "")

        dept = user.info.department
        department = None
        if dept:
            department = {
                "id": dept.id,
                "code": dept.code,
                "name": dept.name,
            }

        tenant = getattr(user.info, "tenant", None)
        tenant_id = getattr(user.info, "tenant_id", None) or 0

        return {
            "userId": user_data.get("id"),
            "username": user_data.get("username"),
            "email": user_data.get("email"),
            "realName": real_name,
            "roles": user_info.get("roles"),
            "desc": user_info.get("desc"),
            "homePath": user_info.get("home_path"),
            "mobile": user_info.get("mobile"),
            "telephone": user_info.get("telephone"),
            "avatar": user_info.get("avatar"),
            "gender": user_info.get("gender"),
            "nickname": nickname,
            "department": department,
            # 多租户：前端据此决定内部菜单与范围选项是否下发；租户 0 即平台方
            "tenantId": tenant_id,
            # 租户名称/编码：前端 Logo 与头像弹窗的租户标识直接取这里
            "tenantName": getattr(tenant, "name", "") or "",
            "tenantCode": getattr(tenant, "code", "") or "",
            "isPlatformTenant": tenant_id == 0,
        }
