"""refresh cookie 的作用域：会话级、且只发给续签那一把端点。

为什么单独钉这一处：访问令牌刻意只存 `sessionStorage`（每页签一份、重启即没），
所以"同一浏览器新标签页要续得上会话"只能靠这枚 cookie。而一旦前端去做那次静默续签，
cookie 写成 7 天持久就会连带把"重启浏览器必须重新登录"这条既有语义也废掉——
两个要求只有"会话级 cookie + 每页签一份的 access token"这一种组合同时满足。

删除那一条也钉住：`delete_cookie` 的 path 必须与签发时一致，否则登出只是把
`/api/auth/refresh` 之外那份留着，浏览器下次照样续得上。
"""

from django.test import SimpleTestCase
from rest_framework.response import Response

from platform_core.auth_module.views.auth_views import (
    _REFRESH_COOKIE,
    _REFRESH_PATH,
    _delete_refresh_cookie,
    _set_refresh_cookie,
)


class RefreshCookieScopeTest(SimpleTestCase):
    def _issued(self):
        res = Response({})
        _set_refresh_cookie(res, "a-refresh-token")
        return res.cookies[_REFRESH_COOKIE]

    def test_is_a_session_cookie(self):
        """不写 Max-Age / Expires：随浏览器进程结束而消失。"""
        morsel = self._issued()
        self.assertFalse(morsel["max-age"], f"Max-Age={morsel['max-age']!r} 会让它活过重启")
        self.assertFalse(morsel["expires"], f"Expires={morsel['expires']!r} 会让它活过重启")
        header = morsel.OutputString()
        self.assertNotIn("Max-Age", header)
        self.assertNotIn("Expires", header)

    def test_keeps_the_security_attributes(self):
        """改成会话级不许顺手把 HttpOnly / SameSite / path 一起弄丢。"""
        morsel = self._issued()
        self.assertTrue(morsel["httponly"])
        self.assertEqual(morsel["samesite"], "Strict")
        self.assertEqual(morsel["path"], _REFRESH_PATH)

    def test_delete_targets_the_same_path(self):
        """作废时用的 path 必须与签发一致，否则删不掉那枚 cookie。"""
        res = Response({})
        _delete_refresh_cookie(res)
        morsel = res.cookies[_REFRESH_COOKIE]
        self.assertEqual(morsel["path"], _REFRESH_PATH)
        self.assertFalse(morsel.value, "作废必须写空值")
