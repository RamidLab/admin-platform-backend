import logging

from django.db.models.signals import post_save
from django.dispatch import receiver

from platform_core.rbac_module.models import Role, UserRole
from platform_core.user_module.models import User

from .models import UserInfo

logger = logging.getLogger(__name__)


@receiver(post_save, sender=User)
def create_user_info(sender, instance, created, **kwargs):
    """User 创建时自动创建 UserInfo 并分配默认角色。"""
    logger.debug(
        "signal create_user_info sender=%s user=%s kwargs=%s",
        sender.__name__,
        instance.username,
        kwargs,
    )
    if created:
        user_info = UserInfo.objects.create(user=instance)
        role = Role.objects.get(
            code="SUPER_ADMIN"
            if instance.is_superuser
            else "ADMIN"
            if instance.is_staff
            else "USER"
            if instance.is_active
            else "GUEST"
        )
        UserRole.objects.create(user_info=user_info, role=role, tenant=user_info.tenant)


@receiver(post_save, sender=User)
def save_user_info(sender, instance, **kwargs):
    """User 保存时同步保存关联的 UserInfo。

    created=True（由 create_user_info 刚建好 info）时跳过：避免紧接整行
    冗余 UPDATE（创建路径的 write amplification）；仅对既有用户做同步。
    """
    logger.debug(
        "signal save_user_info sender=%s user=%s kwargs=%s",
        sender.__name__,
        instance.username,
        kwargs,
    )
    if kwargs.get("created"):
        return
    if hasattr(instance, "info"):
        instance.info.save()
