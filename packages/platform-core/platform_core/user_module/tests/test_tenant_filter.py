"""用户列表按租户分组：平台账号与外部租户用户不能混在一屏当同一批人。"""

from django.contrib.auth import get_user_model
from django.core.management import call_command
from rest_framework.test import APIClient, APITestCase

from platform_core.tenant_module.creation import create_tenant
from platform_core.tenant_module.models import Tenant


class UserTenantFilterTest(APITestCase):
    def setUp(self):
        call_command("init_roles")
        Tenant.objects.get_or_create(id=0, defaults={"code": "PLATFORM", "name": "平台"})
        self.client = APIClient()
        self.staff = get_user_model().objects.create_user(
            username="staff", password="x", is_staff=True, is_superuser=True
        )
        self.client.force_authenticate(self.staff)

    def test_list_exposes_tenant_and_filters(self):
        create_tenant(code="COMPANY_X", name="公司X", admin="x_admin", password="P@ss")
        r = self.client.get("/api/user/admin/list?page=1&page_size=50")
        self.assertEqual(r.status_code, 200)
        rows = r.data["data"]["items"]
        row = next(item for item in rows if item["username"] == "x_admin")
        self.assertEqual(row["info"]["tenant_code"], "COMPANY_X")

        r0 = self.client.get("/api/user/admin/list?tenant_id=0&page=1&page_size=50")
        names0 = {item["username"] for item in r0.data["data"]["items"]}
        self.assertIn("staff", names0)
        self.assertNotIn("x_admin", names0)

        r1 = self.client.get("/api/user/admin/list?tenant_id=1&page=1&page_size=50")
        names1 = {item["username"] for item in r1.data["data"]["items"]}
        self.assertIn("x_admin", names1)
        self.assertNotIn("staff", names1)

    def test_tenant_stats_match_list_totals(self):
        """折叠面板的组头人数必须与列表同口径，否则收起状态就在骗人。"""
        create_tenant(code="COMPANY_X", name="公司X", admin="x_admin", password="P@ss")

        r = self.client.get("/api/user/admin/tenant-stats")
        self.assertEqual(r.status_code, 200)
        data = r.data["data"]
        groups = {g["code"]: g for g in data["groups"]}
        self.assertEqual(groups["PLATFORM"]["total"], 1)  # staff（tenant 为空视同平台 0）
        self.assertEqual(groups["COMPANY_X"]["total"], 1)
        self.assertEqual(data["total"], 2)

        for group in data["groups"]:
            listed = self.client.get(
                f"/api/user/admin/list?tenant_id={group['tenant_id']}&page=1&page_size=1"
            )
            self.assertEqual(
                listed.data["data"]["pagination"]["total"],
                group["total"],
                msg=f"租户 {group['code']} 的分组人数与列表 total 不一致",
            )

    def test_tenant_stats_follow_keyword(self):
        """组头人数跟着筛选走：搜不到人的租户不该还显示旧人数。"""
        create_tenant(code="COMPANY_X", name="公司X", admin="x_admin", password="P@ss")

        r = self.client.get("/api/user/admin/tenant-stats?keyword=x_admin")
        groups = {g["code"]: g for g in r.data["data"]["groups"]}
        # 零人的组不进分组结果（前端按需补空面板）
        self.assertNotIn("PLATFORM", groups)
        self.assertEqual(groups["COMPANY_X"]["total"], 1)
        self.assertEqual(r.data["data"]["total"], 1)
