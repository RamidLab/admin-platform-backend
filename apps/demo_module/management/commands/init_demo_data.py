"""播种示例商品数据（幂等，可反复执行）。

uv run python manage.py init_demo_data
"""

from decimal import Decimal

from django.core.management.base import BaseCommand

from apps.demo_module.models import Product, ProductCategoryChoices

# 中文演示数据：编码/名称/品类/售价/库存/备注
DEMO_PRODUCTS = [
    (
        "SKU-1001",
        "工业级激光测距仪",
        ProductCategoryChoices.GOODS,
        Decimal("2899.00"),
        120,
        "含三年校准服务",
    ),
    ("SKU-1002", "高精度温度传感器", ProductCategoryChoices.GOODS, Decimal("458.50"), 800, ""),
    (
        "SKU-2001",
        "数据分析软件授权（年）",
        ProductCategoryChoices.VIRTUAL,
        Decimal("12000.00"),
        999,
        "按席位授权",
    ),
    (
        "SKU-3001",
        "现场标定服务",
        ProductCategoryChoices.SERVICE,
        Decimal("3600.00"),
        50,
        "按次计费",
    ),
    ("SKU-3002", "设备年度维保", ProductCategoryChoices.SERVICE, Decimal("18000.00"), 30, ""),
]


class Command(BaseCommand):
    help = "初始化示例商品数据（已存在的编码跳过）"

    def handle(self, *args, **options):
        created, skipped = 0, 0
        for code, name, category, price, stock, remark in DEMO_PRODUCTS:
            _, was_created = Product.objects.get_or_create(
                code=code,
                defaults={
                    "name": name,
                    "category": category.value,
                    "price": price,
                    "stock": stock,
                    "remark": remark,
                },
            )
            if was_created:
                created += 1
            else:
                skipped += 1
        self.stdout.write(self.style.SUCCESS(f"示例数据完成：新增 {created} 条，跳过 {skipped} 条"))
