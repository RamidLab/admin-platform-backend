"""user_module 信号回归：User 创建只建一次 UserInfo（不再整行冗余二次写）。"""

from unittest.mock import patch

from apps.tests.base import ApiTestCase
from platform_core.user_module.models import User, UserInfo


class UserInfoSignalTest(ApiTestCase):
    def test_user_creation_saves_info_once_only(self):
        """创建路径：create_user_info 的 manager create 内部 save 一次；
        save_user_info 对 created 跳过 → 不产生第二次整行 UPDATE。"""
        calls = {"n": 0}
        original_save = UserInfo.save

        def counting_save(self, *args, **kwargs):
            calls["n"] += 1
            return original_save(self, *args, **kwargs)

        with patch.object(UserInfo, "save", counting_save):
            user = User.objects.create_user(
                username="sig_once", password="Old@12345", is_active=True
            )
        # manager create 内部 obj.save() 计 1；若未跳过 created 会再多 1
        self.assertEqual(calls["n"], 1)
        info = UserInfo.objects.get(user=user)
        self.assertIsNotNone(info)

        # 既有用户再保存 → 同步 info 一次（非 created 分支）
        with patch.object(UserInfo, "save", counting_save):
            user.save()
        self.assertEqual(calls["n"], 2)
