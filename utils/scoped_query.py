"""通用作用域查询工具 — 可复用于数据字典、偏好、配置等场景。"""

from django.db import models


def _owner_scope_q(user, scope):
    """档位的归属条件：platform=无附加；personal=本人；team=本部门及下级。

    无身份或无从判定（无部门）返回 None——调用方按"该档不可见"收敛（fail-closed）。
    owner_id 的口径与写入侧一致（见 resource_module 的 ``DictView._resolve_owner_id``）：
    personal 记用户 id、team 记**部门 id**、platform 为 NULL。
    """
    if scope == "platform":
        return models.Q()
    pk = getattr(user, "pk", None)
    if not pk:
        return None
    if scope == "personal":
        return models.Q(owner_id=str(pk))
    if scope == "team":
        try:
            from platform_core.core.roles import user_team_ids

            team_ids = [str(t) for t in user_team_ids(user)]
        except Exception:  # noqa: BLE001 —— 无部门/无 roles 环境只按平台+个人收敛
            team_ids = []
        return models.Q(owner_id__in=team_ids) if team_ids else None
    return models.Q()


def get_scoped_queryset(model, user, scope=None, entity_type=None):
    """通用的作用域查询

    Args:
        model: 继承 ScopedModel 的模型类
        user: 当前用户对象 (需要有 id 属性)
        scope: 指定作用域 (platform/team/personal)，None=返回所有可见
        entity_type: 可选的实体类型过滤

    Returns:
        QuerySet，已按作用域过滤
    """
    qs = model.objects.all()

    if entity_type and hasattr(model, "entity_type"):
        qs = qs.filter(entity_type=entity_type)

    if scope:
        # 指定档位只收敛"看哪一档"，**不放松归属**：personal 仍只认本人、team 仍只认本部门树。
        # 曾经只 filter(scope=...) → scope="personal" 返回所有人的个人行（owner 判定被丢掉，
        # 个人档隔离失效，与写入侧 owner_id 口径脱节）。
        qs = qs.filter(scope=scope)
        owner_q = _owner_scope_q(user, scope)
        return qs.filter(owner_q) if owner_q is not None else qs.none()

    # 默认返回: 平台 + 用户所在团队（本部门及下级）+ 个人
    conditions = models.Q(scope="platform")

    # 团队 id 的真实来源是部门树（User/UserInfo 上没有 team_id 字段——早先直接
    # getattr(user, "team_id") 会让这个分支恒不成立，团队档配置静默不可见）
    if getattr(user, "pk", None):
        try:
            from platform_core.core.roles import user_team_ids

            team_ids = [str(t) for t in user_team_ids(user)]
        except Exception:  # noqa: BLE001 —— 无部门/无 roles 环境只按平台+个人收敛
            team_ids = []
        if team_ids:
            conditions |= models.Q(scope="team", owner_id__in=team_ids)

        conditions |= models.Q(scope="personal", owner_id=str(user.pk))
    qs = qs.filter(conditions)

    return qs
