"""数据字典序列化器。"""

from rest_framework import serializers

from platform_core.resource_module.models import DataDict


class DataDictSerializer(serializers.ModelSerializer):
    """数据字典序列化器"""

    class Meta:
        model = DataDict
        fields = [
            "id",
            "entity_type",
            "field_key",
            "field_type",
            "label",
            "description",
            "source",
            "scope",
            "owner_id",
            "domain",
            "unit",
            "sensitivity",
            "bind_model",
            "bind_field",
            "props",
            "created_at",
            "updated_at",
        ]
        read_only_fields = ["id", "created_at", "updated_at"]

    @classmethod
    def get_unique_together_validators(cls):
        """关掉 DRF 从 `UniqueConstraint` 自动派生的唯一校验器。

        它会把约束里的 `scope`/`owner_id` 提升成"每次写都必须显式传"的必填字段——而
        `owner_id` 本该由后端按当前用户/部门推导（个人规则的归属不能让前端回传，否则等于
        把归属伪造权交出去）。唯一性由 `DictView` 显式检查 + 数据库约束兜底，不靠这里。
        """
        return []
