import logging

from django.db import transaction
from django.db.models.signals import m2m_changed, post_delete, post_save
from django.dispatch import receiver

from platform_core.rbac_module.models import Role, RolePermission, UserRole
from platform_core.rbac_module.services import RBACService

logger = logging.getLogger(__name__)


def _schedule_invalidation(user_ids) -> None:
    """把缓存失效放到事务提交后执行（on_commit(robust=True)）。

    用户/角色写入常发生在同一事务里连续多次（如 admin 一次给用户加多个角色），
    事务内立刻清缓存会让"回滚后缓存已清 / 未提交就影响同事务内读"产生窗口；
    改为提交成功后统一失效一次。user_ids 在提交前收集（避免提交后跨连接查库），
    robust=True 使失效失败只记日志、不回滚业务事务。
    """
    ids = list(user_ids)
    if not ids:
        return

    def _invalidate() -> None:
        for uid in ids:
            RBACService.clear_user_permissions_cache(uid)

    transaction.on_commit(_invalidate, robust=True)


@receiver(post_save, sender=UserRole)
@receiver(post_delete, sender=UserRole)
def on_user_role_change(instance, **kwargs):
    """用户-角色关系变更时清除该用户的权限缓存。"""
    logger.debug("signal on_user_role_change user_role=%s kwargs=%s", instance.pk, kwargs)
    _schedule_invalidation([instance.user_info.user_id])


@receiver(post_save, sender=RolePermission)
@receiver(post_delete, sender=RolePermission)
def on_role_permission_change(sender, instance, **kwargs):
    """角色权限变更时清除所有拥有该角色的用户的权限缓存。"""
    logger.debug(
        "signal on_role_permission_change sender=%s perm=%s kwargs=%s",
        sender.__name__,
        instance.pk,
        kwargs,
    )
    role = instance.role
    user_ids = role.users.values_list("user_id", flat=True)
    _schedule_invalidation(user_ids)


@receiver(m2m_changed, sender=Role.parents.through)
def on_role_inherit_change(sender, instance, action, **kwargs):
    """角色继承关系变更时清除所有拥有该角色的用户的权限缓存。"""
    logger.debug(
        "signal on_role_inherit_change sender=%s role=%s action=%s kwargs=%s",
        sender.__name__,
        instance.pk,
        action,
        kwargs,
    )
    if action in ("post_add", "post_remove", "post_clear"):
        user_ids = instance.users.values_list("user_id", flat=True)
        _schedule_invalidation(user_ids)
