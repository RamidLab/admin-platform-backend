"""示例域序列化器 —— 商品。

拆成"读 / 建 / 改"三个类是这里的惯例：对外编码 `code` 创建时必填、之后不可改，
用一个序列化器表达这件事会变成条件判断，拆开最直白。
"""

from rest_framework import serializers

from apps.demo_module.models import Product

_COMMON_FIELDS = [
    "id",
    "code",
    "name",
    "category",
    "category_label",
    "price",
    "stock",
    "is_active",
    "remark",
    "created_at",
    "updated_at",
]


class ProductSerializer(serializers.ModelSerializer):
    """读：列表与详情共用。"""

    class Meta:
        model = Product
        fields = _COMMON_FIELDS
        read_only_fields = _COMMON_FIELDS


class ProductCreateSerializer(serializers.ModelSerializer):
    """写：创建。`code` 必填且不可重复。"""

    class Meta:
        model = Product
        fields = [
            "code",
            "name",
            "category",
            "price",
            "stock",
            "is_active",
            "remark",
        ]

    def validate_code(self, value: str) -> str:
        if Product.objects.filter(code=value).exists():
            raise serializers.ValidationError(f"商品编码 {value} 已存在")
        return value

    def validate_price(self, value):
        if value < 0:
            raise serializers.ValidationError("售价不能为负数")
        return value


class ProductUpdateSerializer(serializers.ModelSerializer):
    """写：更新。不允许改 `code`（它是对外契约）。"""

    class Meta:
        model = Product
        fields = ["name", "category", "price", "stock", "is_active", "remark"]

    def validate_price(self, value):
        if value < 0:
            raise serializers.ValidationError("售价不能为负数")
        return value
