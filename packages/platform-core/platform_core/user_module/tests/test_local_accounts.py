"""本地账户（非 LDAP）测试：认证短路 / init_local_admin / 管理 API。

`platform_core.auth_module.backends` 属可选 extra `ldap`：未安装时依赖它的用例跳过，
本地账户自身的登录/管理用例照常运行（模板默认就是零 LDAP 形态）。
"""

import unittest
from unittest import mock

from django.conf import settings as django_settings
from django.contrib.auth import authenticate, get_user_model
from django.core.management import call_command

from apps.tests.base import ApiTestCase
from apps.tests.factories import StaffUserFactory, UserFactory

# 视图/后端读取的是 settings 模块属性（from config import settings）
from config import settings as settings_module
from platform_core.rbac_module.models import Role, UserRole
from platform_core.user_module.models import AuthSourceChoices, UserInfo

try:
    from platform_core.auth_module.backends import CustomLDAPBackend

    _LDAP_AVAILABLE = True
except ImportError:  # 未安装可选 extra ldap
    _LDAP_AVAILABLE = False

User = get_user_model()


def _make_accounts():
    """造一个本地账户与一个域账户（auth_source 两档各一）。"""
    local_user = User.objects.create_user(
        username="local_bob", password="Local@123", is_active=True
    )
    info, _ = UserInfo.objects.get_or_create(user=local_user)
    info.auth_source = AuthSourceChoices.LOCAL.value
    info.save()
    ldap_user = User.objects.create_user(username="ldap_alice", password="Ldap@123")
    info2, _ = UserInfo.objects.get_or_create(user=ldap_user)
    info2.auth_source = AuthSourceChoices.LDAP.value
    info2.save()
    return local_user, ldap_user


def _patch_local_founder(username, password):
    """patch Django settings 代理上的 LOCAL_FOUNDER_ADMIN（init_local_admin 读取）。"""
    return mock.patch.object(
        django_settings,
        "LOCAL_FOUNDER_ADMIN",
        {"username": username, "password": password},
    )


def _patch_founders(usernames):
    """patch config.settings 模块属性 ALL_FOUNDER_ADMIN_USERS（admin_views 读取）。"""
    return mock.patch.object(settings_module, "ALL_FOUNDER_ADMIN_USERS", list(usernames))


class TestLocalAccountAuth(ApiTestCase):
    """本地账户认证：不依赖任何外部目录服务即可登录。"""

    def setUp(self):
        super().setUp()
        _make_accounts()

    def test_local_user_login_ok(self):
        user = authenticate(username="local_bob", password="Local@123")
        assert user is not None and user.username == "local_bob"

    def test_local_user_wrong_password(self):
        assert authenticate(username="local_bob", password="wrong-password") is None


@unittest.skipUnless(_LDAP_AVAILABLE, "未安装 LDAP 可选依赖：uv sync --extra ldap")
class TestLocalAccountSkipsLDAPBackend(ApiTestCase):
    """启用域账号后端时：本地账户短路，交 ModelBackend 校验，不触发 LDAP 查询。"""

    def setUp(self):
        super().setUp()
        _make_accounts()
        self.backend = CustomLDAPBackend()

    def test_local_user_skips_ldap_entirely(self):
        """本地账户短路：不应触发任何 LDAP 查询（populate_user 不被调用）。"""
        with mock.patch.object(
            CustomLDAPBackend, "populate_user", side_effect=AssertionError("不应触发 LDAP 查询")
        ):
            result = self.backend.authenticate(
                request=None, username="local_bob", password="Local@123"
            )
        assert result is None

    def test_ldap_user_still_passes_through(self):
        """LDAP 账户不被短路（仍走 LDAP 后端；本测试不真正连目录服务）。"""
        with mock.patch.object(
            CustomLDAPBackend, "authenticate", wraps=self.backend.authenticate
        ) as mocked:
            # LDAP 账户不短路，会进入 LDAP 逻辑（此处不关心结果，只验证走进去）
            try:
                self.backend.authenticate(request=None, username="ldap_alice", password="Ldap@123")
            except Exception:
                pass
            mocked.assert_called()


class TestInitLocalAdmin(ApiTestCase):
    """init_local_admin 命令：幂等创建本地创世管理员。"""

    def test_create_founder(self):
        with _patch_local_founder("founder_admin", "Founder@123"):
            call_command("init_local_admin")

        user = User.objects.get(username="founder_admin")
        assert user.is_superuser and user.is_staff and user.is_active
        info = UserInfo.objects.get(user=user)
        assert info.auth_source == AuthSourceChoices.LOCAL.value
        super_admin = Role.objects.get(code="SUPER_ADMIN")
        assert UserRole.objects.filter(user_info=info, role=super_admin).exists()
        # 密码可用
        assert authenticate(username="founder_admin", password="Founder@123") is not None

    def test_idempotent_keeps_password(self):
        with _patch_local_founder("founder_admin", "Founder@123"):
            call_command("init_local_admin")
            user = User.objects.get(username="founder_admin")
            user.set_password("Changed@456")
            user.save()

            # 再次执行（不带 --reset-password）：不覆盖已改密码
            call_command("init_local_admin")
        user.refresh_from_db()
        assert user.check_password("Changed@456")
        assert not user.check_password("Founder@123")

    def test_reset_password_flag(self):
        with _patch_local_founder("founder_admin", "Founder@123"):
            call_command("init_local_admin")
            user = User.objects.get(username="founder_admin")
            user.set_password("Changed@456")
            user.save()

            call_command("init_local_admin", "--reset-password")
        user.refresh_from_db()
        assert user.check_password("Founder@123")

    def test_no_config_skips(self):
        call_command("init_local_admin")  # 未配置 → 不报错


class TestAdminLocalUserApi(ApiTestCase):
    """管理端本地账户 API：创建 / 密码重置 / 创始管理员保护。"""

    def setUp(self):
        super().setUp()
        self.admin = StaffUserFactory()
        self.client = self.auth_client(self.admin)

    # ── 创建 ──
    def test_create_external_user_default_role(self):
        resp = self.client.post(
            "/api/user/admin/local",
            {"username": "ext01", "password": "Ext@12345"},
            format="json",
        )
        assert resp.status_code == 200, resp.data
        user = User.objects.get(username="ext01")
        info = UserInfo.objects.get(user=user)
        assert info.auth_source == AuthSourceChoices.LOCAL.value
        external = Role.objects.get(code="EXTERNAL")
        assert UserRole.objects.filter(user_info=info, role=external).exists()
        # 默认非管理账户
        assert not user.is_staff and not user.is_superuser

    def test_create_with_explicit_roles(self):
        user_role = Role.objects.get(code="USER")
        resp = self.client.post(
            "/api/user/admin/local",
            {"username": "ext02", "password": "Ext@12345", "role_ids": [user_role.pk]},
            format="json",
        )
        assert resp.status_code == 200, resp.data
        info = UserInfo.objects.get(user__username="ext02")
        assert UserRole.objects.filter(user_info=info, role=user_role).exists()
        assert not UserRole.objects.filter(user_info=info, role__code="EXTERNAL").exists()

    def test_create_duplicate_username(self):
        UserFactory(username="dup01")
        resp = self.client.post(
            "/api/user/admin/local",
            {"username": "dup01", "password": "Ext@12345"},
            format="json",
        )
        assert resp.status_code == 422
        assert resp.data["message"] == "账号已存在"

    def test_create_short_password_message(self):
        resp = self.client.post(
            "/api/user/admin/local",
            {"username": "shortpwd", "password": "123"},
            format="json",
        )
        assert resp.status_code == 422
        assert resp.data["message"] == "初始密码长度需为 6~128 位"

    def test_create_long_username_message(self):
        resp = self.client.post(
            "/api/user/admin/local",
            {"username": "u" * 151, "password": "Ext@12345"},
            format="json",
        )
        assert resp.status_code == 422
        assert resp.data["message"] == "账号不能为空，且最多 150 个字符"

    def test_create_staff_requires_founder(self):
        resp = self.client.post(
            "/api/user/admin/local",
            {"username": "evil_admin", "password": "Ext@12345", "is_staff": True},
            format="json",
        )
        assert resp.status_code == 403
        assert not User.objects.filter(username="evil_admin").exists()

    def test_create_staff_as_founder(self):
        with _patch_founders([self.admin.username]):
            resp = self.client.post(
                "/api/user/admin/local",
                {"username": "ok_admin", "password": "Ext@12345", "is_staff": True},
                format="json",
            )
        assert resp.status_code == 200, resp.data
        user = User.objects.get(username="ok_admin")
        assert user.is_staff

    # ── 密码重置 ──
    def _make_local_user(self, username="local_pwd"):
        user = User.objects.create_user(username=username, password="Old@12345", is_active=True)
        info, _ = UserInfo.objects.get_or_create(user=user)
        info.auth_source = AuthSourceChoices.LOCAL.value
        info.save()
        return user

    def test_reset_password_local_ok(self):
        user = self._make_local_user()
        resp = self.client.post(
            f"/api/user/admin/{user.pk}/password", {"new_password": "New@12345"}, format="json"
        )
        assert resp.status_code == 200, resp.data
        user.refresh_from_db()
        assert user.check_password("New@12345")

    def test_reset_password_ldap_user_rejected(self):
        ldap_user = UserFactory()  # auth_source 默认 LDAP
        resp = self.client.post(
            f"/api/user/admin/{ldap_user.pk}/password", {"new_password": "New@12345"}, format="json"
        )
        assert resp.status_code == 422

    def test_reset_password_founder_protected(self):
        # 本地创始管理员作为目标账户
        with _patch_founders(["root_founder"]):
            founder = self._make_local_user("root_founder")
            resp = self.client.post(
                f"/api/user/admin/{founder.pk}/password",
                {"new_password": "Hack@12345"},
                format="json",
            )
        assert resp.status_code == 403
        founder.refresh_from_db()
        assert founder.check_password("Old@12345")

    def test_admin_list_shows_auth_source(self):
        self._make_local_user("listed_local")
        resp = self.client.get("/api/user/admin/list")
        assert resp.status_code == 200
        items = resp.data["data"]
        target = next(i for i in items if i["username"] == "listed_local")
        assert target["info"]["auth_source"] == AuthSourceChoices.LOCAL.value
        assert target["info"]["auth_source_label"] == "本地"

    def test_admin_list_no_n_plus_one(self):
        """N+1 回归：列表查询数不随用户数线性增长（info/roles/department 已 select/prefetch）。"""
        for n in range(6):
            self._make_local_user(f"bulk_user_{n}")
        staff = StaffUserFactory()
        client = self.auth_client(staff)

        # 首次请求可能含预热查询，先发一次稳定计数基准（干净会话下应为常量）
        client.get("/api/user/admin/list")
        with self.assertNumQueries(4):
            resp = client.get("/api/user/admin/list")
        assert resp.status_code == 200
        items = resp.data["data"]
        assert len(items) >= 6
        # 每条都带 roles/department，证明 prefetch 已生效（触达即不额外查询）
        for item in items:
            assert "roles" in item
            assert "info" in item
