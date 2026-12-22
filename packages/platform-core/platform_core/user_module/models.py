__all__ = ["User", "UserInfo", "Department", "UserPreference", "AuthSourceChoices"]

from django.contrib.auth import get_user_model
from django.db import models

from utils.models import BaseEnum, SnakeModel

User = get_user_model()


class GenderChoices(BaseEnum):
    MALE = 1, "男"
    FEMALE = 2, "女"
    OTHER = 3, "其他"


class AuthSourceChoices(BaseEnum):
    """账户来源：LDAP（AD 同步）或 LOCAL（本地账户，不依赖 LDAP）。"""

    LDAP = 1, "LDAP"
    LOCAL = 2, "本地"


class Department(models.Model, metaclass=SnakeModel):
    #: 多租户：部门归属于租户，租户内名称唯一
    tenant = models.ForeignKey(
        "tenant_module.Tenant",
        on_delete=models.PROTECT,
        null=True,
        blank=True,
        related_name="departments",
    )
    name = models.CharField(max_length=64)
    code = models.CharField(max_length=128, unique=True)
    parent = models.ForeignKey(
        "self", on_delete=models.CASCADE, null=True, blank=True, related_name="children"
    )
    is_active = models.BooleanField(default=True)
    description = models.TextField(blank=True, null=True)

    class Meta:
        verbose_name = "部门"
        verbose_name_plural = "部门"
        unique_together = (("tenant", "name"),)

    def __str__(self):
        return self.name


class UserInfo(models.Model, metaclass=SnakeModel):
    user = models.OneToOneField(User, on_delete=models.CASCADE, related_name="info")
    #: 多租户：一个用户归属租户 0（平台）或某个外部租户
    tenant = models.ForeignKey(
        "tenant_module.Tenant",
        on_delete=models.PROTECT,
        null=True,
        blank=True,
        related_name="users",
    )
    desc = models.TextField(max_length=200, blank=True, null=True)
    home_path = models.CharField(max_length=100, blank=True, null=True)
    mobile = models.CharField(max_length=15, blank=True, null=True)
    telephone = models.CharField(max_length=32, blank=True, null=True)
    # 头像只存取文件本体（URL 由存储后端给出），不做图片解码校验：
    # 用 ImageField 会把 Pillow 变成硬依赖（未安装时系统检查 fields.E210 直接拦启动）。
    avatar = models.FileField(upload_to="avatars/", blank=True, null=True)
    gender = models.IntegerField(choices=GenderChoices.choices(), blank=True, null=True)
    roles = models.ManyToManyField(
        "rbac_module.Role", blank=True, related_name="users", through="rbac_module.UserRole"
    )
    department = models.ForeignKey(Department, on_delete=models.SET_NULL, null=True, blank=True)
    nickname = models.CharField(max_length=64, blank=True, null=True)
    ldap_dn = models.CharField(max_length=256, blank=True, null=True)
    auth_source = models.IntegerField(
        choices=AuthSourceChoices.choices(), default=AuthSourceChoices.LDAP.value, db_index=True
    )

    def __str__(self):
        return f"{self.user.username}"

    @property
    def real_name(self):
        """中文姓名：姓+名，缺失时回退为用户名。"""
        if self.user.last_name and self.user.first_name:
            return f"{self.user.last_name}{self.user.first_name}"
        return self.user.username


class UserPreference(models.Model, metaclass=SnakeModel):
    """用户个人偏好键值对：value 为任意 JSON 对象/数组。"""

    user = models.ForeignKey(User, on_delete=models.CASCADE, related_name="preferences")
    pref_key = models.CharField(max_length=100, verbose_name="偏好键")
    pref_value = models.JSONField(default=dict, verbose_name="偏好值")
    created_at = models.DateTimeField(auto_now_add=True, verbose_name="创建时间")
    updated_at = models.DateTimeField(auto_now=True, verbose_name="更新时间")

    class Meta:
        unique_together = ("user", "pref_key")
        verbose_name = "用户偏好"
        verbose_name_plural = "用户偏好"
        ordering = ["created_at"]

    def __str__(self):
        return f"{self.user.username}:{self.pref_key}"
