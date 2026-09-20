"""cache_service 空值语义回归测试：loader None=失败保留旧缓存；空结果=成功空覆盖。

背景（外部数据被清空后页面长期显示旧数据）：refresh_all_caches 原空值防御把
「取数成功但结果为空」（items=[]）误判为失败而保留旧缓存 → 清空数据这类
合法操作被旧缓存卡住。修复后语义统一为：
- loader 返回 None / 抛异常 = 失败 → 保留旧缓存（SWR 兜底）
- loader 返回非 None（含 items 空的 dict / 空 list）= 成功 → 覆盖旧缓存
"""

from django.core.cache import cache
from django.test import TestCase

from utils.cache_service import (
    CACHE_REGISTRY,
    _get_entry,
    _key,
    _loads,
    _set_entry,
    get_cached,
    register_cache,
)


def _entry_value(full_key):
    entry = _get_entry(full_key)
    return entry[0] if entry is not None else None


def _raw_value(full_key):
    raw = cache.get(full_key)
    entry = _loads(raw) if raw else None
    if isinstance(entry, dict) and "v" in entry:
        return entry["v"]
    return None


class CacheEmptySemanticsTest(TestCase):
    """loader 空值语义：None=失败保留，空结构=成功覆盖。"""

    def setUp(self):
        cache.clear()
        CACHE_REGISTRY.clear()
        self.addCleanup(cache.clear)
        self.addCleanup(CACHE_REGISTRY.clear)

    def _full_key(self, prefix="catalog-list", scope="platform", params=None):
        return _key(prefix, scope, None, params or {"digest": "abc123"})

    def test_cold_loader_none_not_cached(self):
        """冷路径 loader 返回 None（外部数据源失败）→ 不写缓存、返回 None。"""
        key = self._full_key()
        result = get_cached(
            "catalog-list",
            loader=lambda: None,
            ttl=600,
            scope="platform",
            params={"digest": "abc123"},
        )
        self.assertIsNone(result)
        self.assertIsNone(_raw_value(key))

    def test_cold_loader_empty_items_cached(self):
        """冷路径 loader 返回空 items（库空）→ 作为合法空结果写入缓存。"""
        key = self._full_key()
        empty = {"items": [], "pagination": {"total": 0}}
        result = get_cached(
            "catalog-list",
            loader=lambda: empty,
            ttl=600,
            scope="platform",
            params={"digest": "abc123"},
        )
        self.assertEqual(result, empty)
        self.assertEqual(_raw_value(key), empty)

    def test_refresh_async_none_keeps_stale(self):
        """后台刷新 loader 返回 None（瞬时故障）→ 保留旧缓存不覆盖。"""
        import time

        from utils.cache_service import _refresh_async

        key = self._full_key()
        old = {"items": [{"code": "OLD"}], "pagination": {"total": 1}}
        _set_entry(key, old, 600)
        _refresh_async("catalog-list", key, lambda: None, 600, "platform", None)
        time.sleep(0.3)  # 等待后台线程完成
        self.assertEqual(_raw_value(key), old)

    def test_refresh_async_empty_overwrites(self):
        """后台刷新 loader 返回空 items（库清空）→ 覆盖旧缓存为空。"""
        import time

        from utils.cache_service import _refresh_async

        key = self._full_key()
        old = {"items": [{"code": "OLD"}], "pagination": {"total": 1}}
        _set_entry(key, old, 600)
        empty = {"items": [], "pagination": {"total": 0}}
        _refresh_async("catalog-list", key, lambda: empty, 600, "platform", None)
        time.sleep(0.3)  # 等待后台线程完成
        self.assertEqual(_raw_value(key), empty)

    def test_refresh_all_caches_none_keeps_stale(self):
        """预热 loader 返回 None（外部数据源故障）→ 保留旧缓存。"""
        from utils.cache_service import refresh_all_caches

        key = self._full_key()
        old = {"items": [{"code": "OLD"}], "pagination": {"total": 1}}
        _set_entry(key, old, 600)
        register_cache(
            prefix="catalog-list",
            loader=lambda **kw: None,
            ttl=600,
            scope="platform",
            params={"digest": "abc123"},
        )
        refresh_all_caches()
        self.assertEqual(_raw_value(key), old)

    def test_refresh_all_caches_empty_overwrites(self):
        """预热 loader 返回空 items（数据被清空）→ 覆盖旧缓存（清库被旧缓存卡住的回归）。"""
        from utils.cache_service import refresh_all_caches

        key = self._full_key()
        old = {"items": [{"code": "OLD"}], "pagination": {"total": 1}}
        _set_entry(key, old, 600)
        empty = {"items": [], "pagination": {"total": 0}}
        register_cache(
            prefix="catalog-list",
            loader=lambda **kw: empty,
            ttl=600,
            scope="platform",
            params={"digest": "abc123"},
        )
        refresh_all_caches()
        self.assertEqual(_raw_value(key), empty)

    def test_refresh_all_caches_exception_keeps_stale(self):
        """预热 loader 抛异常 → 保留旧缓存。"""
        from utils.cache_service import refresh_all_caches

        key = self._full_key()
        old = {"items": [{"code": "OLD"}], "pagination": {"total": 1}}
        _set_entry(key, old, 600)

        def boom(**kw):
            raise RuntimeError("数据源不可用")

        register_cache(
            prefix="catalog-list",
            loader=boom,
            ttl=600,
            scope="platform",
            params={"digest": "abc123"},
        )
        refresh_all_caches()
        self.assertEqual(_raw_value(key), old)


class _FakeClient:
    """最小 Redis 兼容 fake：覆盖 cache_service 用到的 set/get/add/delete/zadd/zrange。"""

    def __init__(self):
        self.store: dict = {}
        self.zsets: dict = {}

    def set(self, key, value, timeout=None):
        self.store[key] = value
        return True

    def get(self, key):
        return self.store.get(key)

    def add(self, key, value, timeout=None):
        if key in self.store or any(key in s for s in self.zsets.values()):
            return False
        self.store[key] = value
        return True

    def delete(self, key):
        self.store.pop(key, None)
        self.zsets.pop(key, None)
        return 1

    def zadd(self, key, mapping):
        z = self.zsets.setdefault(key, {})
        z.update({member: score for member, score in mapping.items()})
        return len(mapping)

    def zrange(self, key, start, end):
        members = list(self.zsets.get(key, {}).keys())
        if end == -1:
            return members[start:]
        return members[start : end + 1]


class TestAccountIndexInvalidate(TestCase):
    """数据源维度定向失效：get_cached 登记 account → invalidate_account 只清该数据源的 key。"""

    def setUp(self):
        import utils.cache_service as cache_service

        self.fake = _FakeClient()
        self.addCleanup(setattr, cache_service, "_client", cache_service._client)
        self.addCleanup(self.fake.store.clear)
        self.addCleanup(self.fake.zsets.clear)
        cache_service._client = lambda: self.fake

    def _write(self, prefix, account, user_pk, marker):
        """冷写一条该 (prefix, 数据源, 查看者) 的缓存（同时登记数据源索引）。"""
        import utils.cache_service as cache_service

        params = {"shelf": account, "page": 1, "digest": marker}
        return cache_service.get_cached(
            prefix,
            loader=lambda: {"items": [{"marker": marker}], "account": account},
            ttl=600,
            scope="personal",
            scope_id=user_pk,
            params=params,
            account=account,
        )

    def test_invalidate_account_only_clears_target_account(self):
        """两个数据源、两个查看者：清 A 只删 A 的两条 key，B 不受影响。"""
        import utils.cache_service as cache_service

        self._write("catalog-board", "数据源A", 1, "A-u1")
        self._write("catalog-board", "数据源A", 2, "A-u2")
        self._write("catalog-board", "数据源B", 1, "B-u1")
        keys_before = list(self.fake.store.keys())
        self.assertEqual(len(keys_before), 3)
        removed = cache_service.invalidate_account("catalog-board", "数据源A")
        self.assertEqual(removed, 2)
        remaining = [k for k in self.fake.store if k.startswith("catalog-board:")]
        self.assertEqual(len(remaining), 1)
        # 目标数据源索引已删，B 的索引仍在
        self.assertNotIn(
            cache_service._account_index_key("catalog-board", "数据源A"), self.fake.zsets
        )
        self.assertIn(cache_service._account_index_key("catalog-board", "数据源B"), self.fake.zsets)

    def test_invalidate_account_empty_account_is_noop(self):
        """空数据源名不动作（安全）。"""
        import utils.cache_service as cache_service

        self.assertEqual(cache_service.invalidate_account("catalog-board", ""), 0)
