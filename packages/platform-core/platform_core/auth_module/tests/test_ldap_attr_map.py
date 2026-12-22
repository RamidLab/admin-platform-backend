"""LDAP 属性映射的安全不变量。

`AUTH_LDAP_ALWAYS_UPDATE_USER=True` 时，django_auth_ldap 会把 `USER_ATTR_MAP` 里映射到的
属性 `setattr` 到本地 user 对象**并保存**。因此映射 `username` 等于把本地账户的主标识交给
目录去覆写：一旦某次登录把 A 行的 username 改成 B，之后按 B 登录就会命中 A 的 pk，签出的
JWT 里 `user_id` 与 `username` 分属两个人；而校验与刷新都按 `user_id` 解析身份，用户看到的
现象就是"登录 admin、过一会儿刷新变成另一个账号"。

登录时"用哪个账号去 AD 找 DN"由 `AUTH_LDAP_USER_SEARCH` 的过滤器
`(sAMAccountName=%(user)s)` 负责，与本映射无关——所以去掉这一项不影响登录查找，只关掉覆写。
"""

from django.conf import settings
from django.test import SimpleTestCase


class LdapAttrMapSafetyTest(SimpleTestCase):
    """AD 属性不得覆写本地账户主标识。"""

    def test_username_not_mapped_from_ldap(self):
        maps = {
            "LDAP_USER_ATTR_MAP": settings.LDAP_USER_ATTR_MAP,
            "LDAP_ADMIN_ATTR_MAP": settings.LDAP_ADMIN_ATTR_MAP,
        }
        auth_map = getattr(settings, "AUTH_LDAP_USER_ATTR_MAP", None)
        if auth_map is not None:
            maps["AUTH_LDAP_USER_ATTR_MAP"] = auth_map
        for name, mapping in maps.items():
            self.assertNotIn(
                "username",
                mapping,
                f"{name} 里映射了 username：AD 的 sAMAccountName 会就地改写本地 "
                f"auth_user.username，导致 JWT 的 user_id 与 username 分属两个人",
            )

    def test_local_identity_field_is_the_only_username_source(self):
        # 映射只该覆盖展示性字段；出现任何"标识类"字段都算越界。
        maps = {
            "LDAP_USER_ATTR_MAP": settings.LDAP_USER_ATTR_MAP,
            "LDAP_ADMIN_ATTR_MAP": settings.LDAP_ADMIN_ATTR_MAP,
        }
        auth_map = getattr(settings, "AUTH_LDAP_USER_ATTR_MAP", None)
        if auth_map is not None:
            maps["AUTH_LDAP_USER_ATTR_MAP"] = auth_map
        for name, mapping in maps.items():
            for key in mapping:
                self.assertIn(
                    key,
                    {"first_name", "last_name", "email"},
                    f"{name} 新增了映射字段 {key}——先确认它不是身份/权限类字段再放行",
                )

    def test_login_search_filter_pins_sam_account_name(self):
        # 未启用 LDAP 时整套 AUTH_LDAP_* 不装载；启用时必须由搜索过滤器定位账号
        if not getattr(settings, "LDAP_ENABLED", False):
            self.skipTest("LDAP 未启用（未配置 Base.AUTH_LDAP_SERVER_URI）")
        filterstr = getattr(settings.AUTH_LDAP_USER_SEARCH, "filterstr", None)
        self.assertIsNotNone(filterstr, "AUTH_LDAP_USER_SEARCH 未配置过滤器")
        self.assertIn("sAMAccountName=%(user)s", filterstr)
