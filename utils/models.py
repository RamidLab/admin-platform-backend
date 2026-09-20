__all__ = [
    "SnakeModel",
    "BaseEnum",
    "ScopedModel",
]

from enum import Enum

from django.apps import apps
from django.db import models

from utils.string import case_camel_to_snake


class BaseEnum(Enum):
    """通用枚举基类，一站式覆盖错误码和模型选择。

    每个成员由 (value: int, label: str, *extras) 定义。
    通过 .choices() 返回 Django choices 格式，.to_api() 返回前端格式。

    子类可 override __init__ 处理 extra 参数：
        class Errcode(BaseEnum):
            def __init__(self, value: int, label: str, http: int = 200):
                object.__setattr__(self, "http", http)
            SUCCESS = 0, "成功", 200
    """

    label: str

    def __new__(cls, value: int | str, label: str, *_extras):
        obj = object.__new__(cls)
        obj._value_ = value
        obj.label = label
        return obj

    @classmethod
    def choices(cls):
        """Django Model choices 格式：[(value, label), ...]"""
        return [(m.value, m.label) for m in cls]

    @classmethod
    def to_api(cls):
        """前端 API 格式：[{id: value, label: label}, ...]"""
        return [{"id": m.value, "label": m.label} for m in cls]


class SnakeModel(models.base.ModelBase):
    """
    为模型生成一个下划线分隔的小写的数据表名（即蛇形命名法）。

    - 通过 ``Meta`` 手动指定的表名不会被覆盖。
    - 只会给非抽象模型（``Meta.abstract == False``）生成表名。

    ----

    用法如下： ::

        # ./apps/mall/models.py

        from django.db import models
        from zeraora.django import SnakeModel

        class GoodsSKUInfo(models.Model, metaclass=SnakeModel):
            name = models.CharField(max_length=64)
            price = models.IntegerField()
            stock = models.IntegerField()

            class Meta:
                abstract = False
                # db_table = ""

    以上模型没有设置 ``Meta.db_table``，
    那么 Django 默认生成的是 ``mall_goodsskuinfo``，
    而使用 SnakeModel 之后会默认生成 ``mall_goods_sku_info`` 。
    """

    def __new__(cls, name, bases, attrs, **kwargs):
        module = attrs.get("__module__", "")
        app_config = apps.get_containing_app_config(module)
        if app_config is None:
            return super().__new__(cls, name, bases, attrs, **kwargs)

        app_name = app_config.label
        model_name = case_camel_to_snake(name)
        table_name = f"{app_name}_{model_name}"

        if "Meta" not in attrs:
            attrs["Meta"] = type("Meta", (), dict(db_table=table_name))

        abstract = getattr(attrs["Meta"], "abstract", False)
        if not hasattr(attrs["Meta"], "db_table") and not abstract:
            setattr(attrs["Meta"], "db_table", table_name)

        return super().__new__(cls, name, bases, attrs, **kwargs)


class ScopedModel(models.Model, metaclass=SnakeModel):
    """带作用域的模型基类，可复用于数据字典、偏好、配置等。

    scope: 作用域类型 (platform/team/personal)
    owner_id: 所有者ID (团队ID或用户ID，平台级为null)

    用法:
        class DataDict(ScopedModel):
            entity_type = models.CharField(...)
            field_key = models.CharField(...)
    """

    class ScopeChoices(BaseEnum):
        PLATFORM = "platform", "平台"
        TEAM = "team", "团队"
        PERSONAL = "personal", "个人"

    scope = models.CharField(
        max_length=20,
        choices=ScopeChoices.choices(),
        default=ScopeChoices.PLATFORM.value,
        db_index=True,
        verbose_name="作用域",
    )
    owner_id = models.CharField(
        max_length=50,
        null=True,
        blank=True,
        db_index=True,
        verbose_name="所有者ID",
        help_text="团队ID或用户ID，平台级为null",
    )

    class Meta:
        abstract = True
