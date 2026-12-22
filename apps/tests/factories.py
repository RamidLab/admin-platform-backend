import factory
from django.contrib.auth import get_user_model

from platform_core.auth_module.models import Device
from platform_core.rbac_module.models import (
    DataScopeChoices,
    MenuTypeChoices,
    PermCategoryChoices,
    Permission,
    PermScopeTypeChoices,
    PermTypeChoices,
    Role,
    RolePermission,
    RoleTypeChoices,
    RouteMenu,
    UserRole,
)
from platform_core.user_module.models import Department, UserInfo

User = get_user_model()


class UserFactory(factory.django.DjangoModelFactory):
    """测试：普通用户（is_active=True, is_staff=False）。"""

    class Meta:
        model = User

    username = factory.Sequence(lambda n: f"testuser{n}")
    email = factory.LazyAttribute(lambda o: f"{o.username}@example.com")
    first_name = factory.Faker("first_name")
    last_name = factory.Faker("last_name")
    is_active = True
    is_staff = False
    is_superuser = False

    @factory.post_generation
    def with_info(self, create, _extracted, **kwargs):
        if not create:
            return
        if not hasattr(self, "info"):
            UserInfo.objects.create(user=self, **kwargs)


class StaffUserFactory(UserFactory):
    """测试：管理员用户（is_staff=True）。"""

    is_staff = True


class SuperUserFactory(UserFactory):
    """测试：超级管理员（is_superuser=True, is_staff=True）。"""

    is_staff = True
    is_superuser = True


class DepartmentFactory(factory.django.DjangoModelFactory):
    """测试：部门数据。"""

    class Meta:
        model = Department

    name = factory.Sequence(lambda n: f"dept_{n}")
    code = factory.Sequence(lambda n: f"DEPT_{n}")
    is_active = True


class RoleFactory(factory.django.DjangoModelFactory):
    """测试：角色数据（默认 BUSINESS 类型）。"""

    class Meta:
        model = Role

    code = factory.Sequence(lambda n: f"ROLE_{n}")
    name = factory.Sequence(lambda n: f"测试角色{n}")
    role_type = RoleTypeChoices.BUSINESS.value
    is_active = True


class PermissionFactory(factory.django.DjangoModelFactory):
    """测试：权限码数据。"""

    class Meta:
        model = Permission

    code = factory.Sequence(lambda n: f"AC_99{n:04d}")
    name = factory.Sequence(lambda n: f"测试权限{n}")
    perm_type = PermTypeChoices.ACTION.value
    category = PermCategoryChoices.BUSINESS_OPS.value
    scope_type = PermScopeTypeChoices.PERSONAL.value


class RolePermissionFactory(factory.django.DjangoModelFactory):
    """测试：角色-权限关联（默认 OWN 范围）。"""

    class Meta:
        model = RolePermission

    role = factory.SubFactory(RoleFactory)
    permission = factory.SubFactory(PermissionFactory)
    data_scope = DataScopeChoices.OWN.value


class UserRoleFactory(factory.django.DjangoModelFactory):
    """测试：用户-角色关联。"""

    class Meta:
        model = UserRole

    user_info = factory.SubFactory("apps.tests.factories.UserInfoFactory")
    role = factory.SubFactory(RoleFactory)


class UserInfoFactory(factory.django.DjangoModelFactory):
    """测试：用户扩展信息。"""

    class Meta:
        model = UserInfo

    user = factory.SubFactory(UserFactory)


class RouteMenuFactory(factory.django.DjangoModelFactory):
    """测试：菜单数据（默认 MODULE 类型）。"""

    class Meta:
        model = RouteMenu

    title = factory.Sequence(lambda n: f"菜单{n}")
    name = factory.Sequence(lambda n: f"Menu{n}")
    path = factory.Sequence(lambda n: f"/menu{n}")
    menu_type = MenuTypeChoices.MODULE.value
    is_active = True


class DeviceFactory(factory.django.DjangoModelFactory):
    """测试：设备记录。"""

    class Meta:
        model = Device

    user = factory.SubFactory(UserFactory)
    device_type = "PC"
    device_identifier = factory.Faker("sha256")
