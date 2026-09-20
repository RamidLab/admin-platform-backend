"""示例域模型 —— 商品（Product）。

模板自带的最小业务：一个带唯一业务编码的主数据表。做自己的业务时，
把这张表换成你的实体即可，视图/序列化/路由/权限的接线方式照抄。
"""

from decimal import Decimal

from django.db import models

from utils.models import BaseEnum, SnakeModel


class ProductCategoryChoices(BaseEnum):
    """商品品类（演示枚举 → Django choices + 前端下拉的一鱼两吃）。"""

    GOODS = 1, "实物商品"
    VIRTUAL = 2, "虚拟商品"
    SERVICE = 3, "服务"


class Product(models.Model, metaclass=SnakeModel):
    """商品主数据。

    `code` 是对外可见的唯一业务编码（不是主键）：前端/接口一律按 code 定位，
    自增 `id` 只做库内关联，避免把内部主键暴露成对外契约。
    """

    class Meta:
        verbose_name = "商品"
        verbose_name_plural = "商品"
        ordering = ["-updated_at"]

    code = models.CharField(max_length=50, unique=True, verbose_name="商品编码")
    name = models.CharField(max_length=200, verbose_name="商品名称")
    category = models.PositiveSmallIntegerField(
        choices=ProductCategoryChoices.choices(),
        default=ProductCategoryChoices.GOODS.value,
        db_index=True,
        verbose_name="品类",
    )
    price = models.DecimalField(
        max_digits=12, decimal_places=2, default=Decimal("0.00"), verbose_name="售价"
    )
    stock = models.PositiveIntegerField(default=0, verbose_name="库存")
    is_active = models.BooleanField(default=True, db_index=True, verbose_name="是否上架")
    remark = models.TextField(null=True, blank=True, verbose_name="备注")
    created_at = models.DateTimeField(auto_now_add=True, verbose_name="创建时间")
    updated_at = models.DateTimeField(auto_now=True, verbose_name="更新时间")

    def __str__(self) -> str:
        return f"{self.code} {self.name}"

    @property
    def category_label(self) -> str:
        """品类中文名，供列表直接展示（省掉前端映射表）。"""
        return ProductCategoryChoices(self.category).label
