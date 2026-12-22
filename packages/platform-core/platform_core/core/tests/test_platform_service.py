"""后台任务身份回归测试：服务账号幂等创建 + 执行身份与缓存视角解耦。

覆盖：
- ensure_service_account 幂等（重复调用不重复建用户/角色/关联）与账号形态
  （本地来源、活跃、非 staff、非超管、无可用密码、只挂 PLATFORM_SERVICE 角色）；
- 外部服务权限码按 settings.MCP_SERVICES 注册表授权（data_scope=ALL）：
  注册表为空 → 零授权；注册表有条目 → 只授该前缀下的码，且重复调用不重复授予；
- get_system_user() 返回服务账号（缺失时自建）；get_cache_surrogate_user() 以
  本地创始超管优先、回退任一 active superuser、无超管时为 None。
"""

from django.contrib.auth import get_user_model
from django.core.management import call_command
from django.test import TestCase, override_settings

from platform_core.core.task_utils import (
    PLATFORM_SERVICE_ROLE_CODE,
    PLATFORM_SERVICE_USERNAME,
    ensure_service_account,
    get_cache_surrogate_user,
    get_system_user,
)
from platform_core.rbac_module.models import (
    DataScopeChoices,
    Permission,
    PermTypeChoices,
    Role,
    RolePermission,
    UserRole,
)
from platform_core.user_module.models import AuthSourceChoices

User = get_user_model()


class ServiceAccountTest(TestCase):
    """服务账号的按需创建与幂等。"""

    def setUp(self):
        # 基础角色（User 创建信号的默认角色依赖 USER/SUPER_ADMIN 等）
        call_command("init_roles", verbosity=0)

    def test_idempotent_and_account_shape(self):
        first = ensure_service_account()
        second = ensure_service_account()
        self.assertEqual(first.pk, second.pk)
        self.assertEqual(User.objects.filter(username=PLATFORM_SERVICE_USERNAME).count(), 1)
        self.assertEqual(Role.objects.filter(code=PLATFORM_SERVICE_ROLE_CODE).count(), 1)
        self.assertEqual(UserRole.objects.filter(user_info=first.info).count(), 1)

        # 形态：本地来源、活跃、非特权、不可交互登录
        self.assertTrue(first.is_active)
        self.assertFalse(first.is_staff)
        self.assertFalse(first.is_superuser)
        self.assertFalse(first.has_usable_password())
        self.assertEqual(first.info.auth_source, AuthSourceChoices.LOCAL.value)
        # 默认 USER 角色被替换，只保留服务账号角色
        codes = set(first.info.roles.values_list("code", flat=True))
        self.assertEqual(codes, {PLATFORM_SERVICE_ROLE_CODE})

    def test_no_grants_when_registry_empty(self):
        ensure_service_account()
        self.assertEqual(RolePermission.objects.count(), 0)

    @override_settings(MCP_SERVICES={"product": {"prefix": "PD_", "url": "http://127.0.0.1:9"}})
    def test_grants_follow_registry_prefix(self):
        perm = Permission.objects.create(
            code="PD_010101",
            name="商品查询（测试）",
            is_system=True,
            perm_type=PermTypeChoices.DATA.value,
        )
        Permission.objects.create(
            code="AC_101001",
            name="本地视图权限（测试）",
            is_system=True,
            perm_type=PermTypeChoices.ACTION.value,
        )
        ensure_service_account()
        ensure_service_account()  # 幂等：不重复授权

        role = Role.objects.get(code=PLATFORM_SERVICE_ROLE_CODE)
        grants = list(RolePermission.objects.filter(role=role))
        self.assertEqual([g.permission_id for g in grants], [perm.pk])
        self.assertEqual(grants[0].data_scope, DataScopeChoices.ALL.value)


class TaskIdentityTest(TestCase):
    """get_system_user / get_cache_surrogate_user 身份解耦。"""

    def setUp(self):
        call_command("init_roles", verbosity=0)

    @staticmethod
    def _create_superuser(username: str, auth_source=None):
        """创建超管（信号自动建 UserInfo 并分配 SUPER_ADMIN 角色）。"""
        user = User.objects.create_user(
            username=username, is_active=True, is_staff=True, is_superuser=True
        )
        if auth_source is not None:
            user.info.auth_source = auth_source
            user.info.save()
        return user

    def test_get_system_user_creates_service_account_when_missing(self):
        user = get_system_user()
        self.assertIsNotNone(user)
        self.assertEqual(user.username, PLATFORM_SERVICE_USERNAME)
        self.assertFalse(user.is_superuser)

    def test_surrogate_none_without_superuser(self):
        get_system_user()  # 仅有服务账号（非超管）
        self.assertIsNone(get_cache_surrogate_user())

    def test_surrogate_returns_founder(self):
        founder = self._create_superuser("founder-admin", AuthSourceChoices.LOCAL.value)
        self.assertEqual(get_cache_surrogate_user().pk, founder.pk)

    def test_surrogate_prefers_local_founder_over_other_superusers(self):
        self._create_superuser("ldap-super")  # auth_source 默认 LDAP
        founder = self._create_superuser("founder-admin", AuthSourceChoices.LOCAL.value)
        self.assertEqual(get_cache_surrogate_user().pk, founder.pk)

    def test_surrogate_falls_back_to_any_superuser_without_local(self):
        ldap_super = self._create_superuser("ldap-super")
        self.assertEqual(get_cache_surrogate_user().pk, ldap_super.pk)

    def test_execution_and_cache_view_decoupled(self):
        founder = self._create_superuser("founder-admin", AuthSourceChoices.LOCAL.value)
        self.assertEqual(get_cache_surrogate_user().pk, founder.pk)
        self.assertEqual(get_system_user().username, PLATFORM_SERVICE_USERNAME)
