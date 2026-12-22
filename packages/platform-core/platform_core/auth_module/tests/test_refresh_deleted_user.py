"""cookie 还在、人已不在：续签必须是认证失败，不是 404"数据不存在"。

来历：修"登录页弹缺少 refresh token"时顺手在这台浏览器上量到的——验收账号被删掉后
`POST /api/auth/refresh` 回 `404 {"code":-400103,"message":"数据不存在","detail":"User matching
query does not exist."}`。两件事都不对：语义上这是"凭证不再有效"（该 401、该回登录页），
而 `detail` 把 Django 内部异常原文念给了屏上。

链路上 `TokenRefreshSerializer` 验签时会取 `token.user`，用户行没了就抛
`User.DoesNotExist`，视图只包了 `TokenError` 那一臂，这一支直接落到全局
`ObjectDoesNotExist → 404` 的映射。
"""

from rest_framework_simplejwt.tokens import RefreshToken

from apps.tests.base import ApiTestCase
from apps.tests.factories import UserFactory
from platform_core.core.errors.codes import Errcode


class TestRefreshForDeletedUser(ApiTestCase):
    def test_gone_user_refresh_is_an_auth_failure(self):
        user = UserFactory.create()
        token = str(RefreshToken.for_user(user))
        user.delete()

        self.client.cookies["refresh_token"] = token
        response = self.client.post("/api/auth/refresh")
        body = response.json()

        self.assertEqual(
            response.status_code,
            401,
            f"人已删除后的续签回的是 {response.status_code} / {body}，应当按认证失败处理",
        )
        # 枚码取 `AUTH_TOKEN_INVALID`：与上面"缺少 refresh token"那一行同码同形——
        # cookie 的签名还成立，只是属主已不在，对调用方就是"这枚凭证不再有效"；
        # 而视图对"这枚 cookie 不许再用"已有先例（身份不一致那臂会把它清掉）。
        self.assertEqual(body["code"], Errcode.AUTH_TOKEN_INVALID.value)
        # 内部异常原文不许上屏：那既读不通，也不该告诉外人库里发生过什么
        self.assertNotIn("detail", body)

    def test_the_dead_cookie_is_cleared_so_cold_tabs_stop_repeating(self):
        """属主已不存在时要把那枚 cookie 作废，否则每个冷页签都会再撞一次同样的 401。"""
        user = UserFactory.create()
        token = str(RefreshToken.for_user(user))
        user.delete()

        self.client.cookies["refresh_token"] = token
        response = self.client.post("/api/auth/refresh")

        cookie = response.cookies.get("refresh_token")
        self.assertIsNotNone(cookie, "响应没有带 refresh_token 的 Set-Cookie")
        self.assertEqual(cookie.value, "", "失效 cookie 没有被清空")
