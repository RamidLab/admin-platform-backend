"""数据字典模型 — 存储实体字段的自定义配置。"""

from django.db import models

from utils.models import ScopedModel


class DataDict(ScopedModel):
    """数据字典模型

    存储实体字段的自定义配置，支持平台/团队/个人三级作用域。
    UI 属性统一存储在 props JSONB 列中，便于扩展。
    """

    entity_type = models.CharField(max_length=50, db_index=True, verbose_name="实体类型")
    field_key = models.CharField(max_length=100, verbose_name="字段标识")
    field_type = models.CharField(max_length=50, verbose_name="字段类型")
    label = models.CharField(max_length=200, verbose_name="显示名称")
    description = models.TextField(null=True, blank=True, verbose_name="详细描述")
    source = models.CharField(max_length=20, default="custom", verbose_name="来源")
    domain = models.CharField(max_length=50, null=True, blank=True, verbose_name="语义域")
    unit = models.CharField(max_length=20, null=True, blank=True, verbose_name="单位")
    sensitivity = models.CharField(max_length=20, null=True, blank=True, verbose_name="敏感级别")
    bind_model = models.CharField(max_length=50, null=True, blank=True, verbose_name="绑定模型")
    bind_field = models.CharField(max_length=50, null=True, blank=True, verbose_name="绑定字段")
    props = models.JSONField(
        default=dict,
        verbose_name="UI属性",
        help_text="ui_type, multi_select, width, placeholder, sort_order, hidden, options 等",
    )
    created_at = models.DateTimeField(auto_now_add=True, verbose_name="创建时间")
    updated_at = models.DateTimeField(auto_now=True, verbose_name="更新时间")

    class Meta:
        # 身份含 label：一个 field_key 可挂多条记录（按 label 区分），同 (entity_type,
        # field_key) 多行是常态。NULLS NOT DISTINCT 是必须的
        # ——owner_id 为 NULL 的平台级行若按默认 NULLS DISTINCT 比较，唯一约束等于不存在。
        constraints = [
            models.UniqueConstraint(
                fields=["entity_type", "field_key", "label", "scope", "owner_id"],
                name="uq_datadict_identity",
                nulls_distinct=False,
            ),
        ]
        verbose_name = "数据字典"
        verbose_name_plural = "数据字典"

    def __str__(self):
        return f"[{self.scope}] {self.entity_type}.{self.field_key}: {self.label}"
