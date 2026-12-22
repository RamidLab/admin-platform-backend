"""运行期要的码，播种器必须真的登记过 —— 两边不一致时那个接口谁都进不去。

这条断言的来历：活体验收时发现 `/api/rbac/codes` 对非超管永久 403，因为
`init_permissions` 对 `scope_type="PERSONAL"` 的视图只登记 retrieve 码，
而 `PermCode` 在视图没声明 `view_type="OWN"` 时按 GET→list 要码，
那枚 list 码在权限表里**根本不存在**，也就无法授予任何人。

关键是**两边都用生产代码自己算**：
运行期用 `PermCode.get()`，播种用 `init_permissions` 真实入库的结果。
测试里重新实现一遍"GET→list / OWN→retrieve"的规则是假的覆盖 —— 那只会跟着我的误解一起错。

**判据的范围（本仓实测）**：真要 `AC_*` 码的是四个视图八个动作
（用户资料 GET+PUT、用户权限码 GET、示例商品列表 GET+POST、示例商品详情 GET+PUT+DELETE）；
用户偏好没声明 `module_code`，`PermCode.get` 对它返回 `None`、直接放行。
管理端视图装的是 `IsStaffPermission`，权限码对它们只决定前端显隐，不挡请求。
所以这条断言红 = 某个装了 `ActionPermission` 的接口对非超管永久 403，不是"整个后台进不去"。
"""

import io

from django.core.management import call_command
from django.test import TestCase
from rest_framework.test import APIRequestFactory

from apps.tests.factories import UserFactory
from platform_core.core.permissions import ActionPermission
from platform_core.rbac_module.models import Permission
from utils.get_perm_code import PermCode
from utils.view_scanner import iter_base_views

METHODS = ("get", "post", "put", "patch", "delete")


class TestPermissionCodeCoverage(TestCase):
    """每个受 `ActionPermission` 管的视图动作，其运行期所需码都必须在权限表里。"""

    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        # 与部署走同一条播种路径：这一步之后权限表的内容就是"能被授予的全集"
        out = io.StringIO()
        call_command("init_permissions", verbosity=0, stdout=out)
        # 播种真的跑过（否则下面的 existing 是空集，判据会以另一种方式红，但红得说不清）
        cls.seed_report = out.getvalue()
        assert "权限初始化/更新完成" in cls.seed_report, "播种命令没有正常收尾"

    def setUp(self):
        super().setUp()
        # PermCode.get 只看 request.user.is_authenticated ⇒ 未落库的实例即可，
        # 建真用户会踩 post_save 的默认角色分配（那要 init_roles 先播种）。
        self.user = UserFactory.build()
        self.factory = APIRequestFactory()

    def _required_codes(self, view_cls):
        """用运行期同一个函数算出该视图各 HTTP 方法要的码。"""
        out = []
        for method in METHODS:
            if not hasattr(view_cls, method):
                continue
            request = getattr(self.factory, method)("/probe")
            request.user = self.user
            code = PermCode.get(request, view_cls)
            if code:
                out.append((method, code))
        return out

    def test_every_guarded_action_has_a_grantable_code(self):
        existing = set(Permission.objects.values_list("code", flat=True))
        checked = 0
        missing = []
        for _app, view in iter_base_views():
            if ActionPermission not in getattr(view, "permission_classes", []):
                continue
            for method, code in self._required_codes(view):
                checked += 1
                if code not in existing:
                    missing.append(f"{view.__name__}.{method} 要 {code}")
        # 断言前先确认这条判据真的扫到了东西：扫到 0 个就是恒绿守卫。
        # 本仓实测 8 个动作（四个视图）；下限刻意写 3——那是"删掉示例业务域"之后剩下的数量，
        # 派生项目不必为此改这条断言。低于 3 就说明扫描面或过滤器塌了，不是"业务变简单了"。
        self.assertGreaterEqual(checked, 3, f"只扫到 {checked} 个受管动作，判据在空转")
        self.assertEqual(
            missing,
            [],
            f"这些码运行期会要，但播种器没登记过 ⇒ 该动作无法被授予：{missing}",
        )

    def test_probe_itself_can_fail(self):
        """负控：临时把某个视图的 view_type 摘掉，判据必须报出它（防这条断言只会恒真通过）。"""
        target = None
        for _app, view in iter_base_views():
            if ActionPermission not in getattr(view, "permission_classes", []):
                continue
            # 必须是"运行期真要码"的那类视图：module_code 为空的视图 PermCode.get
            # 直接返回 None，摘掉 view_type 也不会产生缺失，拿它做负控是空的。
            if not getattr(view, "module_code", None):
                continue
            if getattr(view, "view_type", None) == "OWN":
                target = view
                break
        if target is None:
            self.skipTest("当前没有 OWN 视图，改挑别的形状做负控")  # pragma: no cover
        original = target.view_type
        try:
            # 不是 del：view_type 可能来自基类，del 会 AttributeError；
            # 换成"不是 OWN 的值"，走的正是运行期那条 GET→list 分支。
            target.view_type = "NOT_OWN"
            existing = set(Permission.objects.values_list("code", flat=True))
            missing = [code for _m, code in self._required_codes(target) if code not in existing]
            self.assertNotEqual(missing, [], "摘掉 view_type 后判据仍不报缺失 ⇒ 这条覆盖断言没有牙")
        finally:
            target.view_type = original
            self.assertEqual(getattr(target, "view_type", None), original)
