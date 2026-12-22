from django.db import transaction
from rest_framework import serializers

from platform_core.rbac_module.models import (
    DataScopeTemplate,
    DataScopeTemplateItem,
    Permission,
    Role,
    RolePermission,
    RolePermissionScope,
    RouteMenu,
)


class PermissionSerializer(serializers.ModelSerializer):
    """权限码序列化器（管理端完整字段，列表与写操作共用）"""

    created_by_name = serializers.CharField(source="created_by.user.username", read_only=True)
    managed_by_name = serializers.CharField(source="managed_by.name", read_only=True)

    class Meta:
        model = Permission
        fields = [
            "id",
            "code",
            "name",
            "description",
            "perm_type",
            "category",
            "scope_type",
            "is_system",
            "is_active",
            "department",
            "managed_by",
            "created_by",
            "created_by_name",
            "managed_by_name",
            "created_at",
        ]
        read_only_fields = [
            "id",
            "created_at",
            "created_by",
            "created_by_name",
            "managed_by_name",
            "is_system",
        ]


class RolePermissionScopeSerializer(serializers.ModelSerializer):
    """角色权限范围明细（CUSTOM scope 的子表）"""

    class Meta:
        model = RolePermissionScope
        fields = ["id", "scope_type", "scope_ids"]


class RolePermissionSerializer(serializers.ModelSerializer):
    """角色-权限关联序列化器（含 scope_entries）"""

    permission = PermissionSerializer(read_only=True)
    permission_id = serializers.PrimaryKeyRelatedField(
        queryset=Permission.objects.all(),
        source="permission",
        write_only=True,
    )

    scope_entries = RolePermissionScopeSerializer(many=True, required=False)

    class Meta:
        model = RolePermission
        fields = ["id", "permission", "permission_id", "data_scope", "scope_entries", "created_at"]
        read_only_fields = ["id", "created_at"]


class DataScopeTemplateItemSerializer(serializers.ModelSerializer):
    """数据范围模板明细（权限 + 预设范围）。"""

    permission = PermissionSerializer(read_only=True)
    # 可读可写：GET 要返回权限 ID 供角色套用模板时使用
    permission_id = serializers.PrimaryKeyRelatedField(
        queryset=Permission.objects.all(),
        source="permission",
    )

    class Meta:
        model = DataScopeTemplateItem
        fields = ["id", "permission", "permission_id", "data_scope", "scope_entries"]
        read_only_fields = ["id"]


class DataScopeTemplateSerializer(serializers.ModelSerializer):
    """数据范围模板（含明细），创建/更新时整单替换 items。"""

    items = DataScopeTemplateItemSerializer(many=True, required=False)
    item_count = serializers.IntegerField(source="items.count", read_only=True)

    class Meta:
        model = DataScopeTemplate
        fields = [
            "id",
            "code",
            "name",
            "description",
            "is_active",
            "items",
            "item_count",
            "created_at",
        ]
        read_only_fields = ["id", "created_at"]

    @transaction.atomic
    def create(self, validated_data):
        items = validated_data.pop("items", [])
        template = super().create(validated_data)
        DataScopeTemplateItem.objects.bulk_create(
            [DataScopeTemplateItem(template=template, **item) for item in items]
        )
        return template

    @transaction.atomic
    def update(self, instance, validated_data):
        items = validated_data.pop("items", None)
        template = super().update(instance, validated_data)
        if items is not None:
            template.items.all().delete()
            DataScopeTemplateItem.objects.bulk_create(
                [DataScopeTemplateItem(template=template, **item) for item in items]
            )
        return template


class SimpleRoleSerializer(serializers.ModelSerializer):
    """角色简要信息（仅 id + code + name）"""

    class Meta:
        model = Role
        fields = ["id", "code", "name", "created_at"]
        read_only_fields = ["id", "created_at"]


class RoleBriefSerializer(serializers.ModelSerializer):
    """角色列表简要信息（含父子关系，不含权限详情）"""

    parents = SimpleRoleSerializer(many=True, read_only=True)
    children = SimpleRoleSerializer(many=True, read_only=True)

    class Meta:
        model = Role
        fields = [
            "id",
            "code",
            "name",
            "description",
            "created_at",
            "parents",
            "children",
        ]
        read_only_fields = ["id", "created_at"]


class RoleSerializer(serializers.ModelSerializer):
    """角色完整序列化器（含父子关系 + 权限配置），支持嵌套创建和更新"""

    parents = SimpleRoleSerializer(many=True, read_only=True)
    children = SimpleRoleSerializer(many=True, read_only=True)

    parent_ids = serializers.PrimaryKeyRelatedField(
        queryset=Role.objects.all(),
        source="parents",
        many=True,
        write_only=True,
        required=False,
        help_text="父级角色 ID 列表",
    )

    permissions = RolePermissionSerializer(many=True, required=False)

    class Meta:
        model = Role
        fields = [
            "id",
            "code",
            "name",
            "description",
            "created_at",
            "parents",
            "children",
            "parent_ids",
            "permissions",
        ]
        read_only_fields = ["id", "created_at"]

    @staticmethod
    def _create_or_update_permissions(role_instance, permissions_data):
        """创建或更新角色的权限关联（先删后建）。

        Args:
            role_instance: Role 对象。
            permissions_data: 权限列表，每项含 permission_id / data_scope / scope_entries。
        """
        getattr(role_instance, "permissions").all().delete()

        for perm_data in permissions_data:
            scope_entries_data = perm_data.get("scope_entries", [])
            role_perm = RolePermission.objects.create(role=role_instance, **perm_data)

            # 明细对每一档都可配置（与基础档位取并集），不只 CUSTOM
            if scope_entries_data:
                scope_to_create = [
                    RolePermissionScope(role_permission=role_perm, **scope_data)
                    for scope_data in scope_entries_data
                ]
                RolePermissionScope.objects.bulk_create(scope_to_create)

    @transaction.atomic
    def create(self, validated_data):
        permissions_data = validated_data.pop("permissions", None)
        parents = validated_data.pop("parents", None)

        role = Role.objects.create(**validated_data)

        if parents:
            role.parents.set(parents)  # type: ignore

        if permissions_data:
            self._create_or_update_permissions(role, permissions_data)

        return role

    @transaction.atomic
    def update(self, instance, validated_data):
        permissions_data = validated_data.pop("permissions", None)
        parents = validated_data.pop("parents", None)

        instance.code = validated_data.get("code", instance.code)
        instance.name = validated_data.get("name", instance.name)
        instance.description = validated_data.get("description", instance.description)
        instance.save()

        if parents:
            instance.parents.set(parents)  # type: ignore

        if permissions_data:
            self._create_or_update_permissions(instance, permissions_data)

        return instance


class MenuSerializer(serializers.ModelSerializer):
    """菜单序列化器（含 parent_id 和 permission_id）"""

    parent_id = serializers.PrimaryKeyRelatedField(
        queryset=RouteMenu.objects.all(), source="parent", required=False, allow_null=True
    )
    permission_id = serializers.PrimaryKeyRelatedField(
        queryset=Permission.objects.all(), source="permission", required=False, allow_null=True
    )

    class Meta:
        model = RouteMenu
        fields = [
            "id",
            "title",
            "name",
            "path",
            "component",
            "redirect",
            "icon",
            "order",
            "affix_tab",
            "no_basic_layout",
            "menu_type",
            "parent_id",
            "permission_id",
            "is_active",
        ]
        read_only_fields = ["id"]


class MenuTreeSerializer:
    """构建菜单树，非 DRF Serializer"""

    @staticmethod
    def build_tree(all_menus):
        """从扁平的菜单列表构建树形结构。

        Args:
            all_menus: RouteMenu QuerySet。

        Returns:
            list[dict]: 根节点列表，按 order 排序。
        """
        menus = [MenuTreeSerializer._to_node(m) for m in all_menus if m.parent_id is None]
        return sorted(menus, key=lambda x: x["order"])

    @staticmethod
    def _to_node(menu):
        """递归将单个 RouteMenu 转为树节点 dict。"""
        children = sorted(
            [MenuTreeSerializer._to_node(c) for c in menu.children.all()],
            key=lambda x: x["order"],
        )
        return {
            "id": menu.id,
            "title": menu.title,
            "name": menu.name,
            "path": menu.path,
            "component": menu.component,
            "redirect": menu.redirect,
            "icon": menu.icon,
            "order": menu.order,
            "affix_tab": menu.affix_tab,
            "no_basic_layout": menu.no_basic_layout,
            "menu_type": menu.menu_type,
            "children": children if children else None,
        }


class UserMenuTreeSerializer:
    """构建用户端菜单树，格式适配前端 RouteRecordStringComponent（含 meta 嵌套）。"""

    @staticmethod
    def build_tree(all_menus):
        menus = [UserMenuTreeSerializer._to_node(m) for m in all_menus if m.parent_id is None]
        return sorted(menus, key=lambda x: (x.get("meta", {}) or {}).get("order", 0))

    @staticmethod
    def _to_node(menu):
        children = sorted(
            [UserMenuTreeSerializer._to_node(c) for c in menu.children.all()],
            key=lambda x: (x.get("meta", {}) or {}).get("order", 0),
        )
        node = {
            "name": menu.name,
            "path": menu.path,
            "component": menu.component,
            "redirect": menu.redirect,
            "meta": {
                "icon": menu.icon,
                "title": menu.title,
                "order": menu.order,
                "affixTab": menu.affix_tab,
            },
        }
        if menu.no_basic_layout:
            node["meta"]["noBasicLayout"] = menu.no_basic_layout
        if children:
            node["children"] = children
        return node
