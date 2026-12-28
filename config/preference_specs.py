"""模板业务偏好键（示例）：演示商品列表列设置。"""

from platform_core.user_module.preference_registry import PreferenceSpec

EXTRA_SPECS = [
    PreferenceSpec(
        key="table.demo_product.columns",
        default={"v": 1, "visible": [], "known": []},
        description="示例商品列表列设置（显示列与顺序）",
        group="表格",
        type="column_layout",
        max_bytes=4096,
    ),
]
