__all__ = [
    "SimpleUserInfoSerializer",
    "UserInfoSerializer",
    "UserSerializer",
    "AdminUserSerializer",
    "UserRoleAssignSerializer",
    "LocalUserCreateSerializer",
    "PasswordResetSerializer",
    "DepartmentSerializer",
    "DepartmentTreeSerializer",
]

from django.contrib.auth.models import User
from rest_framework import serializers

from platform_core.rbac_module.models import Role

from .models import Department, UserInfo


class SimpleUserSerializer(serializers.ModelSerializer):
    """用户简要信息（仅 id + username）"""

    class Meta:
        model = User
        fields = ["id", "username"]


class SimpleUserInfoSerializer(serializers.ModelSerializer):
    """UserInfo 简要信息（含嵌套 SimpleUser）"""

    user = SimpleUserSerializer()

    class Meta:
        model = UserInfo
        fields = ["id", "user"]


class UserInfoSerializer(serializers.ModelSerializer):
    """UserInfo 扩展字段（描述/手机/头像/性别/角色/部门）"""

    roles = serializers.SlugRelatedField(many=True, slug_field="code", queryset=Role.objects.all())
    real_name = serializers.CharField(read_only=True)

    class Meta:
        model = UserInfo
        fields = [
            "desc",
            "home_path",
            "mobile",
            "telephone",
            "avatar",
            "gender",
            "roles",
            "department",
            "nickname",
            "real_name",
        ]
        extra_kwargs = {}


class UserSerializer(serializers.ModelSerializer):
    """用户完整信息（User + UserInfo 嵌套），用于 profile 接口"""

    user_info = UserInfoSerializer(source="info")

    class Meta:
        model = User
        fields = [
            "id",
            "username",
            "email",
            "first_name",
            "last_name",
            "is_active",
            "last_login",
            "date_joined",
            "user_info",
        ]
        read_only_fields = ["id", "username", "date_joined"]

    def to_representation(self, instance):
        # 预先获取关联数据（避免额外查询）
        if not hasattr(instance, "_prefetched_user_info"):
            instance.user_info = getattr(instance, "info", None)
            instance._prefetched_user_info = True

        return super().to_representation(instance)


class AdminUserInfoSerializer(serializers.ModelSerializer):
    """管理端 UserInfo（含部门名、租户归属，不含 avatar）"""

    roles = serializers.SlugRelatedField(many=True, slug_field="code", read_only=True)
    department_name = serializers.CharField(source="department.name", read_only=True)
    tenant = serializers.PrimaryKeyRelatedField(read_only=True)
    tenant_code = serializers.CharField(source="tenant.code", read_only=True)
    tenant_name = serializers.CharField(source="tenant.name", read_only=True)
    real_name = serializers.CharField(read_only=True)
    auth_source = serializers.IntegerField(read_only=True)
    auth_source_label = serializers.SerializerMethodField()

    class Meta:
        model = UserInfo
        fields = [
            "id",
            "desc",
            "mobile",
            "telephone",
            "gender",
            "department",
            "department_name",
            "tenant",
            "tenant_code",
            "tenant_name",
            "roles",
            "nickname",
            "real_name",
            "ldap_dn",
            "auth_source",
            "auth_source_label",
        ]

    @staticmethod
    def get_auth_source_label(obj):
        from .models import AuthSourceChoices

        try:
            return AuthSourceChoices(obj.auth_source).label
        except ValueError:
            return None


class AdminUserSerializer(serializers.ModelSerializer):
    """管理端用户列表（含 is_staff/is_superuser 等敏感字段）"""

    info = AdminUserInfoSerializer(read_only=True)
    roles = serializers.SerializerMethodField()
    is_founder = serializers.SerializerMethodField()

    @staticmethod
    def get_is_founder(obj):
        from config import settings

        return obj.username in settings.ALL_FOUNDER_ADMIN_USERS

    class Meta:
        model = User
        fields = [
            "id",
            "username",
            "email",
            "first_name",
            "last_name",
            "is_active",
            "is_staff",
            "is_superuser",
            "is_founder",
            "last_login",
            "date_joined",
            "info",
            "roles",
        ]

    @staticmethod
    def get_roles(obj):
        return [{"id": r.id, "code": r.code, "name": r.name} for r in obj.info.roles.all()]


class UserRoleAssignSerializer(serializers.Serializer):
    """用户角色分配输入（role_ids 列表）"""

    role_ids = serializers.ListField(child=serializers.IntegerField(), min_length=1)


class LocalUserCreateSerializer(serializers.Serializer):
    """本地账户创建输入（管理员操作，不依赖 LDAP）。"""

    username = serializers.CharField(max_length=150)
    password = serializers.CharField(min_length=6, max_length=128, write_only=True)
    nickname = serializers.CharField(
        max_length=64, required=False, allow_blank=True, allow_null=True
    )
    email = serializers.EmailField(required=False, allow_blank=True, allow_null=True)
    mobile = serializers.CharField(max_length=32, required=False, allow_blank=True, allow_null=True)
    telephone = serializers.CharField(
        max_length=32, required=False, allow_blank=True, allow_null=True
    )
    department_id = serializers.IntegerField(required=False, allow_null=True)
    #: 归属租户；不传=调用者所在租户（平台方即 0），非平台方只能填本租户
    tenant_id = serializers.IntegerField(required=False, allow_null=True)
    is_staff = serializers.BooleanField(default=False, required=False)
    is_superuser = serializers.BooleanField(default=False, required=False)
    role_ids = serializers.ListField(
        child=serializers.IntegerField(), required=False, allow_empty=True, default=list
    )


class PasswordResetSerializer(serializers.Serializer):
    """管理员重置本地账户密码输入。"""

    new_password = serializers.CharField(min_length=6, max_length=128, write_only=True)


class DepartmentSerializer(serializers.ModelSerializer):
    """部门序列化器（含 parent_id）"""

    parent_id = serializers.PrimaryKeyRelatedField(
        queryset=Department.objects.all(), source="parent", required=False, allow_null=True
    )

    class Meta:
        model = Department
        fields = ["id", "name", "code", "parent_id", "is_active", "description"]


class DepartmentTreeSerializer:
    """构建部门树形结构，非 DRF Serializer"""

    @staticmethod
    def build_tree(department_list):
        """从扁平的部门列表构建树形结构。

        Args:
            department_list: Department QuerySet。

        Returns:
            list[dict]: 根节点列表，每个节点含 children 递归子节点。
        """
        roots = [d for d in department_list if d.parent_id is None]
        return [DepartmentTreeSerializer._to_node(d) for d in roots]

    @staticmethod
    def _to_node(dept):
        """递归将单个 Department 转为树节点 dict。"""
        children = [DepartmentTreeSerializer._to_node(c) for c in dept.children.all()]
        return {
            "id": dept.id,
            "name": dept.name,
            "code": dept.code,
            "is_active": dept.is_active,
            "description": dept.description,
            "children": children if children else None,
        }
