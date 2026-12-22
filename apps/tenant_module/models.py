"""多租户核心模型：Tenant。

租户 0（PLATFORM）保留给平台自身：存量数据与平台管理员默认归属租户 0，
外部租户从 1 开始由管理端创建。租户只承载归属与隔离边界，不包含具体业务数据。
"""

from django.db import models

PLATFORM_TENANT_ID = 0
PLATFORM_TENANT_CODE = "PLATFORM"
TENANT_STATUS_ACTIVE = 1
TENANT_STATUS_DISABLED = 2


class Tenant(models.Model):
    """租户：id=0 为平台方，其余为外部租户。"""

    code = models.CharField(max_length=64, unique=True)
    name = models.CharField(max_length=128)
    status = models.IntegerField(
        default=TENANT_STATUS_ACTIVE, help_text="1 正常 / 2 停用"
    )
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        verbose_name = "租户"
        ordering = ["id"]

    def __str__(self) -> str:
        return f"{self.id}:{self.code}"
