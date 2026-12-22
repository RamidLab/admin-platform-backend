"""AD 联动层：字段映射、失败降级、限流识别。

不打真实 ADManager Plus：网络调用一律 mock。要钉的是三件事：

1. **不配就禁用**：`ADManager` 段缺失或 enabled=False 时，联动函数返回"成功但没做事"的
   结果，调用方照常提交平台数据——不会因为一段没填的配置把本地用户管理打挂。
2. **字段翻译对得上**：nickname 拆成 givenName/sn、部门名进 department、mobile/employeeID
   按 AD 属性名映射，新账号显式落 `user_ou_dn`（不落默认容器）。
3. **失败不伪装成功**：AD 返回 SEVERE 时 `ok=False` 且带原话，调用方能把它呈现给操作员。
"""

from unittest.mock import patch

from django.test import SimpleTestCase, TestCase, override_settings

from platform_core.user_module import admp, admp_sync

ENABLED = {
    "enabled": True,
    "url": "http://admp.test:8080",
    "login_name": "admin",
    "password": "secret",
    "domain": "example.internal",
    "user_search_base": "OU=users,DC=example,DC=internal",
    "user_ou_dn": "OU=users,DC=example,DC=internal",
    "ou_root_dn": "DC=example,DC=internal",
    "user_template": "",
}


class DisabledTests(SimpleTestCase):
    @override_settings(ADMANAGER_PLUS={})
    def test_disabled_client_reports_success_without_calling(self):
        self.assertFalse(admp.enabled())
        with patch.object(admp, "_call") as call:
            result = admp.create_user({"sAMAccountName": "x"})
        self.assertTrue(result.ok)
        call.assert_not_called()

    @override_settings(ADMANAGER_PLUS={"enabled": True})
    def test_incomplete_config_is_treated_as_disabled(self):
        # 只开 enabled 但缺 url/账号：不能算可用，否则每次写都在网络层炸
        self.assertFalse(admp.enabled())

    @override_settings(ADMANAGER_PLUS={})
    def test_sync_layer_short_circuits(self):
        result = admp_sync.create_user_from_platform("u", "p", nickname="张三")
        self.assertTrue(result.ok)
        self.assertIn("未启用", result.message)


class FieldMappingTests(SimpleTestCase):
    def test_nickname_splits_into_given_and_surname(self):
        self.assertEqual(admp_sync._nickname_to_names("张 三"), ("张", "三"))
        self.assertEqual(admp_sync._nickname_to_names("欧阳 修文"), ("欧阳", "修文"))
        # 中文单名：首字当姓、余下当名。AD 的 CN 是 givenName+sn 拼出来的，
        # 这样拼回来还是「张三」；早先填 sn='-' 会得到 CN=张三- 的脏名字。
        self.assertEqual(admp_sync._nickname_to_names("张三"), ("三", "张"))
        self.assertEqual(admp_sync._nickname_to_names("李四"), ("四", "李"))
        # 单个西文词：姓与名同填，宁可重复也不留占位符
        self.assertEqual(admp_sync._nickname_to_names("admin"), ("admin", "admin"))
        self.assertEqual(admp_sync._nickname_to_names(None), ("", ""))

    @override_settings(ADMANAGER_PLUS=ENABLED)
    def test_create_maps_platform_fields_to_ad_attributes(self):
        with patch.object(admp, "create_user", return_value=admp.AdmpResult(True)) as create:
            admp_sync.create_user_from_platform(
                "zhangsan",
                "Pw#123456",
                nickname="张 三",
                email="z@x.com",
                extra={"mobile": "13800000001", "employee_id": "E9"},
            )
        fields = create.call_args.args[0]
        self.assertEqual(fields["sAMAccountName"], "zhangsan")
        self.assertEqual(fields["givenName"], "张")
        self.assertEqual(fields["sn"], "三")
        self.assertEqual(fields["mail"], "z@x.com")
        self.assertEqual(fields["mobile"], "13800000001")
        self.assertEqual(fields["employeeID"], "E9")
        # CN 来自 `name`，不是 givenName+sn 拼的；UPN 也必须显式给（两项上游都必填）
        self.assertEqual(fields["name"], "张 三")
        self.assertEqual(fields["userPrincipalName"], "zhangsan@example.internal")
        # 落点必须显式给：不给时 AD 会放进默认容器 CN=Users，而登录按 user_search_base
        # 子树搜索，落在基外的人建得出来却登录不到
        self.assertEqual(fields["OUName"], "OU=users,DC=example,DC=internal")

    @override_settings(ADMANAGER_PLUS=ENABLED)
    def test_create_uses_modify_followup_for_password_flag(self):
        with (
            patch.object(admp, "create_user", return_value=admp.AdmpResult(True)),
            patch.object(admp, "modify_user", return_value=admp.AdmpResult(True)) as modify,
        ):
            admp_sync.create_user_from_platform(
                "zhangsan", "Pw#123456", extra={"telephone": "0755"}
            )
        modify.assert_called_once_with("zhangsan", {"pwdLastSet": "-1", "telephoneNumber": "0755"})

    @override_settings(ADMANAGER_PLUS=ENABLED)
    def test_update_only_sends_changed_fields(self):
        with patch.object(admp, "modify_user", return_value=admp.AdmpResult(True)) as modify:
            admp_sync.update_user_from_platform("zhangsan", {"email": "new@x.com"})
        fields = modify.call_args.args[1]
        self.assertEqual(fields, {"mail": "new@x.com"})
        self.assertNotIn("givenName", fields)

    @override_settings(ADMANAGER_PLUS=ENABLED)
    def test_update_name_writes_cn_and_phone(self):
        """改名要连 AD 的 `name`（CN，联系明细里的「名称」）一起写。

        只写 displayName 会得到"显示名变了、名称没变"的分裂状态——用户看到的还是旧名字。
        """
        with patch.object(admp, "modify_user", return_value=admp.AdmpResult(True)) as modify:
            admp_sync.update_user_from_platform(
                "zhangsan", {"nickname": "刘志彬", "telephone": "0755-12345678"}
            )
        fields = modify.call_args.args[1]
        self.assertEqual(fields["name"], "刘志彬")
        self.assertEqual(fields["displayName"], "刘志彬")
        self.assertEqual(fields["givenName"], "志彬")
        self.assertEqual(fields["sn"], "刘")
        self.assertEqual(fields["telephoneNumber"], "0755-12345678")

    @override_settings(ADMANAGER_PLUS=ENABLED)
    def test_blank_nickname_does_not_rename_ad_user(self):
        """姓名留空时不能拿空串去算 givenName/sn——那会退化成登录名，等于在 AD 里改人名。"""
        with patch.object(admp, "modify_user", return_value=admp.AdmpResult(True)) as modify:
            result = admp_sync.update_user_from_platform("zhangsan", {"nickname": ""})
        self.assertTrue(result.ok)
        modify.assert_not_called()

    @override_settings(ADMANAGER_PLUS=ENABLED)
    def test_toggle_active_uses_enable_disable(self):
        with (
            patch.object(admp, "enable_user", return_value=admp.AdmpResult(True)) as enable,
            patch.object(admp, "disable_user", return_value=admp.AdmpResult(True)) as disable,
        ):
            admp_sync.update_user_from_platform("u1", {"is_active": True})
            admp_sync.update_user_from_platform("u1", {"is_active": False})
        enable.assert_called_once_with("u1")
        disable.assert_called_once_with("u1")


class FailureSurfacingTests(SimpleTestCase):
    @override_settings(ADMANAGER_PLUS=ENABLED)
    def test_upstream_severe_becomes_not_ok_with_message(self):
        payload = [{"status": "SEVERE", "statusMessage": "密码不符合复杂性要求"}]
        with patch.object(admp, "_call", return_value=payload):
            result = admp.create_user({"sAMAccountName": "x"})
        self.assertFalse(result.ok)
        self.assertIn("复杂性", result.message)

    @override_settings(ADMANAGER_PLUS=ENABLED)
    def test_unreachable_becomes_not_ok(self):
        with patch.object(admp, "_call", return_value=None):
            result = admp.create_user({"sAMAccountName": "x"})
        self.assertFalse(result.ok)
        # 措辞不能再断言"不可达"：同一个 None 也可能是取票被判限流，后者只要等一会儿
        self.assertIn("未响应", result.message)

    @override_settings(ADMANAGER_PLUS=ENABLED)
    def test_partial_failure_reports_first_messages(self):
        payload = [
            {"status": "1"},
            {"status": "0", "statusMessage": "第一处失败"},
            {"status": "0", "statusMessage": "第二处失败"},
        ]
        with patch.object(admp, "_call", return_value=payload):
            result = admp.modify_user("u", {"mail": "x"})
        self.assertFalse(result.ok)
        self.assertIn("第一处失败", result.message)
        self.assertIn("第二处失败", result.message)


class ClassifyStatusTests(SimpleTestCase):
    def test_success_list(self):
        self.assertTrue(admp._check_status([{"status": "1"}]).ok)

    def test_dict_success(self):
        self.assertTrue(admp._check_status({"status": "SUCCESS"}).ok)

    def test_unknown_shape_is_failure_not_silent_ok(self):
        self.assertFalse(admp._check_status("oops").ok)

    def test_rename_and_delete_ou_explain_manual_step(self):
        rename = admp.rename_ou("旧", "新", "DC=x")
        self.assertFalse(rename.ok)
        self.assertIn("ADManager Plus", rename.message)
        delete = admp.delete_ou("旧", "DC=x")
        self.assertFalse(delete.ok)
        self.assertIn("ADManager Plus", delete.message)


class RequestProductNameTests(TestCase):
    """`_call` 的 PRODUCT_NAME 默认不再带任何机构前缀，但允许配置覆盖。"""

    @override_settings(ADMANAGER_PLUS=ENABLED)
    def test_default_product_name_is_neutral(self):
        with (
            patch.object(admp, "_get_ticket", return_value="t"),
            patch.object(admp.httpx, "post") as post,
        ):
            post.return_value.json.return_value = {"status": "SUCCESS"}
            admp._call("SearchUser", {"range": 1, "startIndex": 1})
        sent = post.call_args.kwargs["data"]
        self.assertEqual(sent["PRODUCT_NAME"], "ADManager")

    @override_settings(ADMANAGER_PLUS={**ENABLED, "product_name": "MY_PRODUCT"})
    def test_product_name_can_be_configured(self):
        with (
            patch.object(admp, "_get_ticket", return_value="t"),
            patch.object(admp.httpx, "post") as post,
        ):
            post.return_value.json.return_value = {"status": "SUCCESS"}
            admp._call("SearchUser", {"range": 1, "startIndex": 1})
        sent = post.call_args.kwargs["data"]
        self.assertEqual(sent["PRODUCT_NAME"], "MY_PRODUCT")


class DepartmentOuDnTests(TestCase):
    """部门 → OU DN 的拼装：根挂 ou_root_dn，子部门沿 parent 链拼到根。

    `CreateOU` 的 `OUName` 是**父 OU 的 DN**，不是新 OU 的完整 DN；拼错一层就会多出
    嵌套的 `OU=研发部,OU=研发部,...`。这里不真建 OU，只钉 DN 拼装。
    """

    def setUp(self):
        super().setUp()
        from platform_core.user_module.models import Department

        self.root = Department.objects.create(name="技术中心", code="TECH")
        self.child = Department.objects.create(name="研发部", code="RD", parent_id=self.root.pk)

    @override_settings(ADMANAGER_PLUS=ENABLED)
    def test_top_level_department_hangs_on_root_dn(self):
        with patch.object(admp, "create_ou", return_value=admp.AdmpResult(True)) as create:
            admp_sync.create_department_in_ad("行政部", None)
        create.assert_called_once_with("行政部", "DC=example,DC=internal")

    @override_settings(ADMANAGER_PLUS=ENABLED)
    def test_child_department_uses_parent_ou_as_parent_dn(self):
        with patch.object(admp, "create_ou", return_value=admp.AdmpResult(True)) as create:
            admp_sync.create_department_in_ad("前端组", self.child.pk)
        # 父链：技术中心 → 研发部，父 DN 必须自外向内拼
        create.assert_called_once_with("前端组", "OU=技术中心,OU=研发部,DC=example,DC=internal")

    @override_settings(ADMANAGER_PLUS={**ENABLED, "ou_root_dn": ""})
    def test_missing_root_dn_reports_failure_instead_of_guessing(self):
        with patch.object(admp, "create_ou") as create:
            result = admp_sync.create_department_in_ad("行政部", None)
        self.assertFalse(result.ok)
        self.assertIn("ou_root_dn", result.message)
        create.assert_not_called()
