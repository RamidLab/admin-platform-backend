import os

from django.conf import settings
from django.core.management import call_command
from django.core.management.base import BaseCommand, CommandError
from django.db import DatabaseError

from platform_core.rbac_module.models import Permission, RouteMenu

INIT_FLAG_FILE = os.path.join(settings.BASE_DIR, ".init_done")


class Command(BaseCommand):
    """全量系统初始化：迁移 + 角色/权限/角色权限/MCP 权限/菜单种子 + Bucket + 本地创世管理员。

    执行顺序：makemigrations → migrate → init_roles → init_permissions →
    init_role_permissions → init_mcp_permissions → init_route_menu → MinIO Bucket →
    init_local_admin。后台任务的服务账号不在此创建，由 platform_core.core.task_utils 首次使用时
    幂等建好。

    通过 .init_done 文件防止重复执行。删除该文件可重新初始化。
    """

    help = "一次性初始化系统（迁移数据库 + 初始化角色与权限）"

    def handle(self, *args, **options):
        # .init_done 防止首次部署后重复执行
        if os.path.exists(INIT_FLAG_FILE):
            self.stdout.write(self.style.WARNING("系统已初始化，跳过"))
            return

        self.stdout.write(self.style.SUCCESS("开始系统初始化..."))

        # 1. 迁移数据库
        self.stdout.write("执行 makemigrations...")
        call_command("makemigrations", interactive=False)

        self.stdout.write("执行 migrate...")
        call_command("migrate", interactive=False)

        # 2. 初始化角色（get_or_create 幂等；每次都执行以补种新增角色，如 EXTERNAL）
        self.stdout.write("执行 init_roles...")
        call_command("init_roles")

        # 3. 初始化权限（init_permissions 为 get_or_create 幂等，直接执行以**增量补种**：
        #    已初始化实例新增视图/权限码时，只跑一次"全表为空才补"会漏掉新码）
        self.stdout.write("执行 init_permissions（增量补种）...")
        call_command("init_permissions")

        # 4. 初始化角色权限关联（get_or_create 幂等，直接执行补种新增权限码的默认分配）
        self.stdout.write("执行 init_role_permissions（增量补种）...")
        call_command("init_role_permissions")

        # 5. 初始化 MCP 权限（只遍历 settings.MCP_SERVICES 注册表；未登记任何外部服务时
        #    整步跳过，命令本身对空注册表也是 no-op。服务不可用时降级跳过，不阻断初始化）
        if settings.MCP_SERVICES:
            _mcp_missing = any(
                not Permission.objects.filter(code__startswith=s["prefix"]).exists()
                for s in settings.MCP_SERVICES.values()
            )
            if _mcp_missing:
                try:
                    self.stdout.write("执行 init_mcp_permissions...")
                    call_command("init_mcp_permissions")
                except CommandError, DatabaseError:
                    self.stdout.write(self.style.WARNING("MCP 权限初始化失败，跳过"))
            else:
                self.stdout.write(self.style.SUCCESS("MCP 权限已存在，跳过初始化"))
        else:
            self.stdout.write("未注册 MCP 服务，跳过 MCP 权限初始化")

        # 6. 初始化路由菜单（视图扫描生成，依赖权限码已入库）
        if not RouteMenu.objects.exists():
            self.stdout.write("未检测到菜单数据，执行 init_route_menu...")
            call_command("init_route_menu")
        else:
            self.stdout.write(self.style.SUCCESS("路由菜单数据已存在，跳过初始化"))

        # 7. 初始化 MinIO Bucket
        storage = getattr(settings, "STORAGES", {}).get("default", {})
        if storage and storage.get("BACKEND") == "storages.backends.s3.S3Storage":
            # noinspection PyPackageRequirements
            import boto3  # noqa: I001

            # noinspection PyPackageRequirements
            from botocore.exceptions import ClientError

            opts = storage["OPTIONS"]
            bucket = opts["bucket_name"]
            try:
                s3 = boto3.client(
                    "s3",
                    endpoint_url=opts["endpoint_url"],
                    aws_access_key_id=opts["access_key"],
                    aws_secret_access_key=opts["secret_key"],
                )
                s3.head_bucket(Bucket=bucket)
                self.stdout.write(self.style.SUCCESS(f"MinIO Bucket {bucket} 已存在"))
            except ClientError as e:
                if e.response["Error"]["Code"] == "404":
                    s3 = boto3.client(
                        "s3",
                        endpoint_url=opts["endpoint_url"],
                        aws_access_key_id=opts["access_key"],
                        aws_secret_access_key=opts["secret_key"],
                    )
                    s3.create_bucket(Bucket=bucket)
                    self.stdout.write(self.style.SUCCESS(f"MinIO Bucket {bucket} 创建成功"))
                else:
                    self.stderr.write(f"MinIO Bucket 检查失败: {e}")
            except Exception as e:
                self.stderr.write(f"MinIO 连接失败，跳过 Bucket 创建: {e}")

        # 8. 初始化本地创世管理员（不依赖 LDAP，幂等；未配置则跳过）
        self.stdout.write("执行 init_local_admin...")
        call_command("init_local_admin")

        # 9. 写标记文件
        with open(INIT_FLAG_FILE, "w") as f:
            f.write("initialized\n")

        self.stdout.write(self.style.SUCCESS("系统初始化完成"))
