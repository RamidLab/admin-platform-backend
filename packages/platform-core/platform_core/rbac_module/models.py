from django.contrib.auth import get_user_model
from django.db import models
from django.utils import timezone

from platform_core.core.errors.codes import Errcode
from platform_core.core.errors.exceptions import BusinessException
from utils.models import BaseEnum, SnakeModel

User = get_user_model()


class RoleTypeChoices(BaseEnum):
    SYSTEM = 1, "系统角色"
    CORE = 2, "核心角色"
    BUSINESS = 3, "业务角色"
    CUSTOM = 4, "自定义角色"


class PermTypeChoices(BaseEnum):
    SYSTEM = 1, "系统权限"
    DATA = 2, "数据权限"
    ACTION = 3, "操作权限"
    UI = 4, "界面权限"


class PermScopeTypeChoices(BaseEnum):
    GLOBAL = 1, "全局"
    DEPARTMENT = 2, "部门"
    PERSONAL = 3, "个人"


class PermCategoryChoices(BaseEnum):
    USER_MGMT = 1, "用户管理"
    ROLE_MGMT = 2, "角色管理"
    PERM_MGMT = 3, "权限管理"
    DEPT_MGMT = 4, "部门管理"
    DATA_ACCESS = 5, "数据访问"
    SYSTEM_CFG = 6, "系统配置"
    BUSINESS_OPS = 7, "业务操作"
    REPORTING = 8, "报表管理"


class DataScopeChoices(BaseEnum):
    ALL = 1, "所有数据"
    OWN = 2, "本人数据"
    DEPT = 3, "本部门数据"
    DEPT_TREE = 4, "本部门及下级"
    CUSTOM = 5, "自定义范围"


class ScopeTypeChoices(BaseEnum):
    USER = 1, "用户"
    PROJECT = 2, "项目"
    DEPT = 3, "部门"
    TAG = 4, "标签"


class MenuTypeChoices(BaseEnum):
    SYSTEM = 1, "系统菜单"
    MODULE = 2, "模块菜单"
    CUSTOM = 3, "自定义菜单"


class Role(models.Model, metaclass=SnakeModel):
    #: 租户维：0=平台内置角色；N=该租户自定义角色（code/name 在租户内唯一）
    tenant_id = models.IntegerField(default=0, db_index=True)
    code = models.CharField(max_length=64)
    name = models.CharField(max_length=64)
    role_type = models.IntegerField(
        choices=RoleTypeChoices.choices(), default=RoleTypeChoices.BUSINESS.value
    )
    description = models.TextField(blank=True, null=True)
    parents = models.ManyToManyField("self", symmetrical=False, blank=True, related_name="children")
    is_default = models.BooleanField(default=False)
    is_inheritable = models.BooleanField(default=True)
    is_active = models.BooleanField(default=True)
    created_by = models.ForeignKey(
        User, null=True, blank=True, on_delete=models.SET_NULL, related_name="created_roles"
    )
    department = models.ForeignKey(
        "user_module.Department", on_delete=models.SET_NULL, null=True, blank=True
    )
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        verbose_name = "角色"
        ordering = ["role_type", "name"]
        unique_together = (("tenant_id", "code"), ("tenant_id", "name"))

    def __str__(self):
        return f"{self.code}: {self.name}"


class Permission(models.Model, metaclass=SnakeModel):
    code = models.CharField(max_length=64, unique=True)
    name = models.CharField(max_length=128, unique=True)
    perm_type = models.IntegerField(
        choices=PermTypeChoices.choices(), default=PermTypeChoices.ACTION.value
    )
    category = models.IntegerField(
        choices=PermCategoryChoices.choices(), default=PermCategoryChoices.BUSINESS_OPS.value
    )
    scope_type = models.IntegerField(
        choices=PermScopeTypeChoices.choices(), default=PermScopeTypeChoices.PERSONAL.value
    )
    description = models.TextField(blank=True, null=True)
    is_system = models.BooleanField(default=False)
    is_active = models.BooleanField(default=True)
    department = models.ForeignKey(
        "user_module.Department", on_delete=models.SET_NULL, null=True, blank=True
    )
    created_by = models.ForeignKey(
        "user_module.UserInfo",
        null=True,
        blank=True,
        on_delete=models.SET_NULL,
        related_name="created_roles",
    )
    managed_by = models.ForeignKey(Role, on_delete=models.SET_NULL, null=True, blank=True)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        verbose_name = "权限"

    def __str__(self):
        return f"{self.code}:{self.name}"

    def clean(self):
        if self.is_system and self.created_by:
            raise BusinessException(Errcode.CLIENT_VALIDATION_FAILED, "系统内置权限不能指定创建者")


class RolePermission(models.Model, metaclass=SnakeModel):
    role = models.ForeignKey(Role, on_delete=models.CASCADE, related_name="permissions")
    permission = models.ForeignKey(Permission, on_delete=models.CASCADE)
    data_scope = models.IntegerField(
        choices=DataScopeChoices.choices(), default=DataScopeChoices.OWN.value
    )
    created_by = models.ForeignKey(User, on_delete=models.SET_NULL, null=True, blank=True)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        unique_together = ("role", "permission")
        verbose_name = "角色权限"


class RolePermissionScope(models.Model, metaclass=SnakeModel):
    role_permission = models.ForeignKey(
        RolePermission, on_delete=models.CASCADE, related_name="scope_entries"
    )
    scope_type = models.IntegerField(choices=ScopeTypeChoices.choices())
    scope_ids = models.JSONField(default=list)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        verbose_name = "角色权限范围"

    def __str__(self):
        return f"{self.role_permission}:{self.scope_type}"


class UserRole(models.Model, metaclass=SnakeModel):
    user_info = models.ForeignKey(
        "user_module.UserInfo", on_delete=models.CASCADE, related_name="user_roles"
    )
    role = models.ForeignKey(Role, on_delete=models.CASCADE, related_name="role_users")
    #: 多租户：角色定义在租户维度，绑定也落在用户所属租户下
    tenant = models.ForeignKey(
        "tenant_module.Tenant",
        on_delete=models.PROTECT,
        null=True,
        blank=True,
        related_name="user_roles",
    )
    valid_from = models.DateTimeField(default=timezone.now)
    valid_to = models.DateTimeField(null=True, blank=True)
    assigned_by = models.ForeignKey(
        User, null=True, blank=True, on_delete=models.SET_NULL, related_name="assigned_roles"
    )
    assigned_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        unique_together = ("user_info", "tenant", "role")
        ordering = ("-assigned_at",)
        verbose_name = "用户角色"

    def __str__(self):
        return f"{self.user_info.user.username}:{self.role}"


class DataScopeTemplate(models.Model, metaclass=SnakeModel):
    """数据范围模板：一组权限 + 各自的数据范围，角色分配权限时可整单套用。

    `tenant_id` 分档：0 = 平台模板（平台角色用）；N = 该租户自己的模板。
    """

    tenant_id = models.IntegerField(default=0, db_index=True)
    code = models.CharField(max_length=64)
    name = models.CharField(max_length=64)
    description = models.TextField(blank=True, null=True)
    is_active = models.BooleanField(default=True)
    created_by = models.ForeignKey(
        User,
        null=True,
        blank=True,
        on_delete=models.SET_NULL,
        related_name="created_scope_templates",
    )
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        verbose_name = "数据范围模板"
        ordering = ["name"]
        unique_together = (("tenant_id", "code"), ("tenant_id", "name"))

    def __str__(self):
        return f"{self.code}: {self.name}"


class DataScopeTemplateItem(models.Model, metaclass=SnakeModel):
    """数据范围模板明细：权限 + 预设的数据范围与范围明细。"""

    template = models.ForeignKey(DataScopeTemplate, on_delete=models.CASCADE, related_name="items")
    permission = models.ForeignKey(Permission, on_delete=models.CASCADE)
    data_scope = models.IntegerField(
        choices=DataScopeChoices.choices(), default=DataScopeChoices.OWN.value
    )
    scope_entries = models.JSONField(default=list, blank=True)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        unique_together = ("template", "permission")
        verbose_name = "数据范围模板项"

    def __str__(self):
        return f"{self.template}:{self.permission}"


class AuditActionChoices(BaseEnum):
    """审计对象的业务分类（通用系统对象；业务域可在接入方扩展）。"""

    USER = 1, "用户"
    ROLE = 2, "角色"
    PERMISSION = 3, "权限码"
    DEPARTMENT = 4, "部门"
    MENU = 5, "菜单"
    TENANT = 6, "租户"
    OTHER = 99, "其他"


class AuditLog(models.Model, metaclass=SnakeModel):
    """管理端变更审计：谁在什么时候把什么改成了什么。"""

    actor = models.ForeignKey(User, null=True, blank=True, on_delete=models.SET_NULL)
    #: 多租户：审计按操作发生时的租户归档；NULL 视同平台方 0
    tenant = models.ForeignKey(
        "tenant_module.Tenant",
        null=True,
        blank=True,
        on_delete=models.PROTECT,
        related_name="audit_logs",
    )
    action = models.IntegerField(choices=AuditActionChoices.choices())
    operation = models.CharField(max_length=32)
    target_type = models.CharField(max_length=64)
    target_id = models.CharField(max_length=64, blank=True, default="")
    target_label = models.CharField(max_length=128, blank=True, default="")
    detail = models.JSONField(default=dict, blank=True)
    ip = models.CharField(max_length=64, blank=True, default="")
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        verbose_name = "管理审计"
        ordering = ["-created_at"]
        indexes = [
            models.Index(fields=["action", "created_at"]),
            models.Index(fields=["actor", "created_at"]),
            models.Index(fields=["tenant", "created_at"]),
        ]

    def __str__(self):
        return f"{self.get_action_display()} {self.operation} {self.target_label}"


class RouteMenu(models.Model, metaclass=SnakeModel):
    title = models.CharField(max_length=64)
    name = models.CharField(max_length=64, unique=True)
    path = models.CharField(max_length=128)
    component = models.CharField(max_length=128, blank=True, null=True)
    redirect = models.CharField(max_length=128, blank=True, null=True)
    icon = models.CharField(max_length=64, blank=True, null=True)
    order = models.IntegerField(default=0)
    affix_tab = models.BooleanField(default=False)
    no_basic_layout = models.BooleanField(default=False)
    menu_type = models.IntegerField(
        choices=MenuTypeChoices.choices(), default=MenuTypeChoices.MODULE.value
    )
    permission = models.ForeignKey(Permission, on_delete=models.SET_NULL, null=True, blank=True)
    parent = models.ForeignKey(
        "self", null=True, blank=True, on_delete=models.CASCADE, related_name="children"
    )
    is_active = models.BooleanField(default=True)

    class Meta:
        verbose_name = "系统路由菜单"
        ordering = ["order"]

    def __str__(self):
        return f"{self.title} ({self.path})"
