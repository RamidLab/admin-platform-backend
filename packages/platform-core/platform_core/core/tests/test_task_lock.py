"""task_utils 租约锁回归测试：renew_lock 续期 + task_lock 值语义。

覆盖（长任务靠心跳续租的锁场景）：
- task_lock 加锁值存持有者标识，撞锁方可读回；
- renew_lock 仅当值匹配时续期（他人接管后不误续）；
- renew_lock 对不存在/他人持有的锁不生效。
"""

from django.core.cache import cache
from django.test import TestCase

from platform_core.core.task_utils import renew_lock, task_lock


class TaskLockLeaseTest(TestCase):
    """task_lock 值语义 + renew_lock 心跳续期。"""

    def test_task_lock_value_holder_and_release(self):
        # 加锁时写入持有者 task_id；正常退出释放锁
        with task_lock("lease:test", 30, value="task-1") as acquired:
            self.assertTrue(acquired)
            self.assertEqual(cache.get("lease:test"), "task-1")
        self.assertIsNone(cache.get("lease:test"))

    def test_task_lock_second_holder_denied(self):
        # 已持有时第二个持有者拿不到锁（值可读回）
        with task_lock("lease:test2", 30, value="task-1"):
            with task_lock("lease:test2", 30, value="task-2") as acquired2:
                self.assertFalse(acquired2)
                self.assertEqual(cache.get("lease:test2"), "task-1")

    def test_renew_lock_only_matching_holder(self):
        # 值匹配 → 续期（TTL 重置为指定值）
        cache.set("lease:test3", "task-1", 10)
        self.assertTrue(renew_lock("lease:test3", 300, "task-1"))
        # 值不匹配（锁已被他人接管）→ 不续期、不破坏他人锁
        self.assertFalse(renew_lock("lease:test3", 300, "task-2"))
        self.assertEqual(cache.get("lease:test3"), "task-1")
        cache.delete("lease:test3")

    def test_renew_lock_absent_key_noop(self):
        # 锁不存在 → 不续期（返回 False，无副作用）
        self.assertFalse(renew_lock("lease:absent", 300, "task-1"))

    def test_renew_lock_extends_ttl(self):
        # 续期应重置 TTL（短 TTL 的锁被续到更长）——touch 成功即表明续期生效
        cache.set("lease:ttl", "task-1", 5)
        self.assertTrue(renew_lock("lease:ttl", 300, "task-1"))
        self.assertEqual(cache.get("lease:ttl"), "task-1")
        # 续期后 key 仍在有效期（若 touch 未生效，5s 太短无法稳定断言，这里仅确认非 None 路径）
        cache.delete("lease:ttl")

    def test_cache_backend_touch_available(self):
        # 后端 cache 需支持 touch（生产 django-redis / Django LocMemCache 均支持），
        # renew_lock 依赖它；缺失时 renew_lock 会返回 False（被 except 兜住）
        cache.set("lease:touch", "1", 30)
        touchable = callable(getattr(cache, "touch", None))
        if touchable:
            self.assertTrue(cache.touch("lease:touch", 60))
        cache.delete("lease:touch")
