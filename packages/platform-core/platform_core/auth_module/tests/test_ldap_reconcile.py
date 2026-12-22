"""LDAP 角色对齐回归测试：撤权不留残余、业务角色不被误删、本地账户不动。

`platform_core.auth_module.backends` 依赖可选 extra `ldap`（Django 也只在 settings.LDAP_ENABLED
时才装载该后端），未安装时整套用例跳过而不是导入失败。
"""

import unittest

from django.contrib.auth import get_user_model

from apps.tests.base import ApiTestCase
from apps.tests.factories import UserFactory
from platform_core.rbac_module.models import Role, UserRole
from platform_core.user_module.models import AuthSourceChoices

try:
    from platform_core.auth_module.backends import CustomLDAPBackend

    _LDAP_AVAILABLE = True
except ImportError:  # 未安装可选 extra ldap
    _LDAP_AVAILABLE = False

User = get_user_model()


@unittest.skipUnless(_LDAP_AVAILABLE, "未安装 LDAP 可选依赖：uv sync --extra ldap")
class LdapRoleReconcileTest(ApiTestCase):
    """_reconcile_roles 语义：层级角色随 is_staff/is_superuser 收敛，业务角色保留。"""

    def setUp(self):
        super().setUp()
        self.backend = CustomLDAPBackend()
        for code in ("SUPER_ADMIN", "ADMIN", "USER", "DATA_REVIEWER"):
            Role.objects.get_or_create(code=code, defaults={"name": code})

    def _role_codes(self, user) -> set[str]:
        info = user.info
        return set(UserRole.objects.filter(user_info=info).values_list("role__code", flat=True))

    def _grant(self, user, *codes):
        info = user.info
        for code in codes:
            role = Role.objects.get(code=code)
            UserRole.objects.get_or_create(user_info=info, role=role)

    def test_demote_staff_removes_admin_keeps_business_role(self):
        """AD 撤权（is_staff False）：ADMIN 层级角色被移除并回落到 USER，DATA_REVIEWER 不受影响。"""
        user = UserFactory(is_staff=True)
        self._grant(user, "ADMIN", "DATA_REVIEWER")
        user.is_staff = False
        user.save()
        self.backend._reconcile_roles(user)
        codes = self._role_codes(user)
        assert "ADMIN" not in codes
        assert "USER" in codes  # 回落默认层级
        assert "DATA_REVIEWER" in codes  # 人工授予的业务角色保留

    def test_demote_superuser_falls_back_to_user(self):
        """AD 撤超管（is_superuser False）：SUPER_ADMIN 移除、回落 USER。"""
        user = UserFactory(is_staff=True, is_superuser=True)
        self._grant(user, "SUPER_ADMIN")
        user.is_staff = False
        user.is_superuser = False
        user.save()
        self.backend._reconcile_roles(user)
        codes = self._role_codes(user)
        assert "SUPER_ADMIN" not in codes
        assert "USER" in codes

    def test_promote_to_staff_gains_admin(self):
        """AD 授权（is_staff True）：补上 ADMIN 层级角色。"""
        user = UserFactory()
        self._grant(user, "USER")
        user.is_staff = True
        user.save()
        self.backend._reconcile_roles(user)
        codes = self._role_codes(user)
        assert "ADMIN" in codes

    def test_local_account_untouched(self):
        """本地账户（auth_source=LOCAL）不走 LDAP 对齐，角色原样保留。"""
        user = UserFactory()
        info = user.info
        info.auth_source = AuthSourceChoices.LOCAL.value
        info.save()
        self._grant(user, "ADMIN", "DATA_REVIEWER")
        user.is_staff = False
        user.save()
        self.backend._reconcile_roles(user)
        codes = self._role_codes(user)
        assert "ADMIN" in codes  # 不因 is_staff=False 被移除
        assert "DATA_REVIEWER" in codes
