"""rbac 权限缓存失效信号回归：失效调度到事务提交后执行（on_commit robust）。"""

from unittest.mock import patch

from django.core.cache import caches

from apps.tests.base import ApiTestCase
from apps.tests.factories import UserFactory
from platform_core.rbac_module.models import Role, UserRole


class RoleSignalCacheInvalidationTest(ApiTestCase):
    def _capture_on_commit(self):
        """mock 掉 transaction.on_commit，捕获回调与 robust 标志。"""
        return patch("platform_core.rbac_module.signals.transaction.on_commit")

    def test_user_role_change_schedules_robust_on_commit(self):
        """加角色 → 失效被调度到事务提交后（robust=True）；执行回调即清缓存。"""
        user = UserFactory()
        uid = user.info.user_id
        cache = caches["user_permissions"]
        key = f"user:perms:0:{uid}"
        cache.set(key, {"roles": ["USER"]})

        admin_role = Role.objects.get(code="ADMIN")
        with self._capture_on_commit() as mocked_commit:
            UserRole.objects.create(user_info=user.info, role=admin_role)

        mocked_commit.assert_called_once()
        callback, kwargs = mocked_commit.call_args.args[0], mocked_commit.call_args.kwargs
        self.assertIs(True, kwargs.get("robust"))
        self.assertIsNotNone(cache.get(key))  # 事务未提交前不清
        callback()  # 模拟提交后执行
        self.assertIsNone(cache.get(key))  # 已清

    def test_user_role_delete_schedules_robust_on_commit(self):
        user = UserFactory()
        uid = user.info.user_id
        cache = caches["user_permissions"]
        key = f"user:perms:0:{uid}"
        user_role = UserRole.objects.create(
            user_info=user.info, role=Role.objects.get(code="ADMIN")
        )
        cache.set(key, {"roles": ["USER", "ADMIN"]})

        with self._capture_on_commit() as mocked_commit:
            user_role.delete()

        mocked_commit.assert_called_once()
        callback = mocked_commit.call_args.args[0]
        callback()
        self.assertIsNone(cache.get(key))
