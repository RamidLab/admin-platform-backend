import logging

from django.db import transaction
from django.db.models import Count, Q
from rest_framework.request import Request
from rest_framework.response import Response
from rest_framework.views import APIView

from config import settings
from platform_core.core.errors.codes import Errcode
from platform_core.core.pagination import paginate
from platform_core.core.response import resp
from platform_core.core.roles import tenant_grantable_permission_codes
from platform_core.core.tenant_context import (
    current_tenant,
    mark_tenant_change,
)
from platform_core.core.views import AdminBaseViewMixin, TenantStaffPermission
from platform_core.rbac_module.audit import record_audit
from platform_core.rbac_module.models import AuditActionChoices, Role, UserRole
from platform_core.rbac_module.services import RBACService
from platform_core.tenant_module.models import PLATFORM_TENANT_ID, Tenant
from platform_core.user_module import admp
from platform_core.user_module.admp_sync import (
    create_user_from_platform as ad_create_user,
)
from platform_core.user_module.admp_sync import (
    reset_password_in_ad as ad_reset_password,
)
from platform_core.user_module.admp_sync import (
    split_display_name,
)
from platform_core.user_module.admp_sync import (
    update_user_from_platform as ad_update_user,
)
from platform_core.user_module.ldap_cache import invalidate_user_dn_cache
from platform_core.user_module.models import AuthSourceChoices, Department, User, UserInfo
from platform_core.user_module.serializers import (
    AdminUserSerializer,
    LocalUserCreateSerializer,
    PasswordResetSerializer,
    UserRoleAssignSerializer,
)

logger = logging.getLogger(__name__)

#: 外部租户只允许绑定这一个平台内置角色；平台治理角色不对外发放
TENANT_ALLOWED_ROLE_CODES = frozenset({"TENANT_ADMIN"})


def _check_founder_admin(requesting_user, target_username: str):
    """非创始管理员试图操作创始管理员账户时返回 403。"""
    if target_username in settings.ALL_FOUNDER_ADMIN_USERS:
        if requesting_user.username not in settings.ALL_FOUNDER_ADMIN_USERS:
            return resp(code=Errcode.RBAC_FORBIDDEN, msg="无权限修改创始管理员账户")
    return None


def _revoke_user_tokens(user) -> None:
    """撤销该用户全部已签发令牌，强制重新登录。"""
    from rest_framework_simplejwt.token_blacklist.models import (
        BlacklistedToken,
        OutstandingToken,
    )

    for token in OutstandingToken.objects.filter(user=user):
        BlacklistedToken.objects.get_or_create(token=token)
    RBACService.clear_user_permissions_cache(user.pk)


def _resolve_write_tenant(request: Request, raw) -> tuple[Tenant | None, Response | None]:
    """解析本次写入要落的租户，返回 (tenant, 拒绝响应)。"""
    caller = current_tenant()
    text = str(raw if raw is not None else "").strip()
    if not text:
        return Tenant.objects.filter(pk=caller).first(), None
    try:
        tid = int(text)
    except TypeError, ValueError:
        return None, resp(code=Errcode.CLIENT_INVALID_PARAMS, msg="租户参数不合法")
    if caller != PLATFORM_TENANT_ID:
        if tid == PLATFORM_TENANT_ID:
            tid = caller
        elif tid != caller:
            return None, resp(
                code=Errcode.RBAC_FORBIDDEN,
                msg="只能操作本租户的账号",
                http_status=403,
            )
    tenant = Tenant.objects.filter(pk=tid).first()
    if tenant is None:
        return None, resp(code=Errcode.CLIENT_INVALID_PARAMS, msg=f"租户 {tid} 不存在")
    if tenant.status != 1:
        return None, resp(code=Errcode.CLIENT_INVALID_PARAMS, msg=f"租户「{tenant.name}」已停用")
    return tenant, None


def _tenant_role_allowed(role, tenant_id: int) -> bool:
    """校验角色是否允许绑定到目标租户账号。"""
    tid = int(tenant_id or PLATFORM_TENANT_ID)
    if tid == PLATFORM_TENANT_ID:
        return True
    role_tid = int(getattr(role, "tenant_id", 0) or 0)
    if role_tid == tid:
        return True
    return role_tid == PLATFORM_TENANT_ID and role.code in TENANT_ALLOWED_ROLE_CODES


def _platform_role_codes(user_info: UserInfo) -> list[str]:
    """用户持有的、不应随跨租户调动带入外部租户的角色码。"""
    codes = set(UserRole.objects.filter(user_info=user_info).values_list("role__code", flat=True))
    return sorted(codes - TENANT_ALLOWED_ROLE_CODES)


def _foreign_target_error(request, user) -> Response | None:
    """非平台方不得操作别租户（或平台）的账号。"""
    tid = current_tenant()
    if not tid or int(tid) == int(PLATFORM_TENANT_ID):
        return None
    target = getattr(getattr(user, "info", None), "tenant_id", None)
    target = int(target or PLATFORM_TENANT_ID)
    if target != int(tid):
        return resp(
            code=Errcode.RBAC_FORBIDDEN,
            msg="只能管理本租户的账号",
            http_status=403,
        )
    return None


def _apply_user_filters(qs, request: Request, *, scope_tenant: bool = True):
    """用户管理统一筛选口径（列表与分组统计共用）。"""
    keyword = request.GET.get("keyword", "").strip()
    active = request.GET.get("is_active", "").strip().lower()
    source = request.GET.get("auth_source", "").strip()
    role_id = request.GET.get("role_id", "").strip()
    dept_id = request.GET.get("department_id", "").strip()
    if keyword:
        qs = qs.filter(
            Q(username__icontains=keyword)
            | Q(email__icontains=keyword)
            | Q(info__nickname__icontains=keyword)
            | Q(info__mobile__icontains=keyword)
        )
    if active in ("true", "1"):
        qs = qs.filter(is_active=True)
    elif active in ("false", "0"):
        qs = qs.filter(is_active=False)
    if source.isdigit():
        qs = qs.filter(info__auth_source=int(source))
    if role_id.isdigit():
        qs = qs.filter(info__roles__pk=int(role_id))
    if dept_id.isdigit():
        qs = qs.filter(info__department_id=int(dept_id))
    tenant_raw = request.GET.get("tenant_id", "").strip() if scope_tenant else ""
    if tenant_raw.isdigit():
        if int(tenant_raw) == PLATFORM_TENANT_ID:
            qs = qs.filter(Q(info__tenant_id=0) | Q(info__tenant__isnull=True))
        else:
            qs = qs.filter(info__tenant_id=int(tenant_raw))
    elif tenant_raw == "none":
        qs = qs.filter(info__tenant__isnull=True)
    tid = int(current_tenant() or PLATFORM_TENANT_ID)
    if tid != int(PLATFORM_TENANT_ID):
        qs = qs.filter(info__tenant_id=tid)
    return qs


class TenantUserAdminMixin(AdminBaseViewMixin):
    """用户管理端点：平台管理端 + 租户管理员（仅本租户）。"""

    permission_classes = [TenantStaffPermission]


class AdminUserListView(TenantUserAdminMixin, APIView):
    """管理端：用户列表（支持筛选、租户筛选与分页）。

    兼容两种返回：请求带 `page`/`page_size` 时返回 `{items, pagination}`；
    否则保持旧的数组返回（既有调用方与测试不受影响）。
    """

    module_code = "10"
    module_name = "用户管理"
    submodule_code = "20"
    submodule_name = "用户列表"
    category = "USER_MGMT"
    route_name = "Users"

    def get(self, request: Request, **kwargs) -> Response:
        self.view_log(request, **kwargs)
        qs = (
            User.objects.select_related("info", "info__department", "info__tenant")
            .prefetch_related("info__roles")
            .all()
        )
        qs = _apply_user_filters(qs, request).distinct().order_by("id")
        if "page" in request.GET or "page_size" in request.GET:
            items, page_info = paginate(qs, request)
            return resp(
                data={"items": AdminUserSerializer(items, many=True).data, "pagination": page_info},
                code=Errcode.SUCCESS,
            )
        return resp(data=AdminUserSerializer(qs, many=True).data, code=Errcode.SUCCESS)


class AdminUserTenantStatsView(TenantUserAdminMixin, APIView):
    """管理端：按租户分组的用户计数（用户列表租户折叠面板标题使用）。

    筛选口径与用户列表共用 `_apply_user_filters`，唯一区别是不按 tenant_id 收窄——
    分的正是租户；平台侧外部租户忽略请求里的 tenant_id，恒定落在本租户。
    """

    module_code = "10"
    module_name = "用户管理"
    submodule_code = "20"
    submodule_name = "用户列表"
    category = "USER_MGMT"

    def get(self, request: Request, **kwargs) -> Response:
        self.view_log(request, **kwargs)
        qs = _apply_user_filters(User.objects.all(), request, scope_tenant=False)
        rows = (
            qs.values("info__tenant_id")
            .annotate(
                total=Count("id", distinct=True),
                active=Count("id", distinct=True, filter=Q(is_active=True)),
            )
            .order_by("info__tenant_id")
        )
        # info.tenant 为空（历史数据 / 没建 UserInfo）并入平台方 0，与列表同一口径
        buckets: dict[int, dict] = {}
        for row in rows:
            tid = row["info__tenant_id"]
            key = PLATFORM_TENANT_ID if tid is None else int(tid)
            slot = buckets.setdefault(key, {"active": 0, "total": 0})
            slot["total"] += int(row["total"] or 0)
            slot["active"] += int(row["active"] or 0)

        tenant_map = Tenant.objects.in_bulk(list(buckets.keys()))
        groups = []
        for tid in sorted(buckets.keys()):
            tenant = tenant_map.get(tid)
            stat = buckets[tid]
            groups.append(
                {
                    "tenant_id": tid,
                    "code": tenant.code if tenant else "",
                    "name": tenant.name if tenant else ("平台方" if tid == 0 else f"租户 #{tid}"),
                    "known": tenant is not None,
                    "total": stat["total"],
                    "active": stat["active"],
                    "inactive": stat["total"] - stat["active"],
                }
            )
        return resp(
            data={"groups": groups, "total": sum(g["total"] for g in groups)},
            code=Errcode.SUCCESS,
        )


class AdminUserDetailView(TenantUserAdminMixin, APIView):
    """管理端：用户详情查看、编辑与停用（is_active / is_staff / email 及扩展信息）。"""

    module_code = "10"
    module_name = "用户管理"
    submodule_code = "21"
    submodule_name = "用户详情"
    category = "USER_MGMT"

    def get(self, request: Request, pk: int, **kwargs) -> Response:
        self.view_log(request, pk=pk, **kwargs)
        user = User.objects.select_related("info").get(pk=pk)
        foreign = _foreign_target_error(request, user)
        if foreign:
            return foreign
        return resp(data=AdminUserSerializer(user).data, code=Errcode.SUCCESS)

    def put(self, request: Request, pk: int, **kwargs) -> Response:
        self.view_log(request, pk=pk, **kwargs)
        user = User.objects.select_related("info").get(pk=pk)
        foreign = _foreign_target_error(request, user)
        if foreign:
            return foreign

        forbidden = _check_founder_admin(request.user, user.username)
        if forbidden:
            return forbidden

        data = request.data
        if not isinstance(data, dict):
            return resp(code=Errcode.CLIENT_INVALID_PARAMS, msg="请求体格式错误")

        allowed = {
            "is_active",
            "is_staff",
            "email",
            "desc",
            "gender",
            "nickname",
            "department_id",
            "mobile",
            "telephone",
            "tenant_id",
        }
        unknown = {k for k, v in data.items() if k not in allowed and v not in (None, "")}
        if unknown:
            return resp(
                code=Errcode.CLIENT_INVALID_PARAMS,
                msg=f"以下字段不支持修改: {', '.join(unknown)}",
            )

        tenant_change: None | tuple[int, int, Tenant | None] = None
        resulting_staff = bool(data.get("is_staff", user.is_staff))
        raw_tenant = str(data.get("tenant_id") if data.get("tenant_id") is not None else "").strip()
        info = user.info
        if raw_tenant:
            target, tenant_error = _resolve_write_tenant(request, raw_tenant)
            if tenant_error:
                return tenant_error
            target_id = target.pk if target is not None else PLATFORM_TENANT_ID
            current_id = info.tenant_id if info.tenant_id is not None else PLATFORM_TENANT_ID
            if target_id != current_id:
                if current_tenant() != PLATFORM_TENANT_ID:
                    return resp(
                        code=Errcode.RBAC_FORBIDDEN,
                        msg="只有平台方可以调整账号归属",
                        http_status=403,
                    )
                held_codes = set(
                    UserRole.objects.filter(user_info=info).values_list("role__code", flat=True)
                )
                if user.is_superuser or "SUPER_ADMIN" in held_codes:
                    return resp(
                        code=Errcode.RBAC_FORBIDDEN,
                        msg="超级管理员账号不能调整租户归属",
                        http_status=409,
                    )
                illegal = _platform_role_codes(info)
                if illegal:
                    return resp(
                        code=Errcode.RBAC_FORBIDDEN,
                        msg=(
                            f"平台内部角色（{', '.join(illegal)}）不能随账号迁移；"
                            "请先移除后再调整归属"
                        ),
                        http_status=409,
                    )
                if target_id != PLATFORM_TENANT_ID and resulting_staff:
                    return resp(
                        code=Errcode.RBAC_FORBIDDEN,
                        msg="外部租户账号不能保留平台内部身份（is_staff）",
                        http_status=409,
                    )
                tenant_change = (current_id, target_id, target)

        user.is_active = data.get("is_active", user.is_active)
        user.is_staff = data.get("is_staff", user.is_staff)
        user.email = data.get("email", user.email)
        user.save()

        if hasattr(user, "info"):
            for field in ("desc", "gender", "mobile", "telephone"):
                if field in data:
                    setattr(user.info, field, data[field] or None)
            # 姓名这一列对 LDAP 账户是 AD 姓名的镜像（列表上显示的 real_name 由它来）。
            # 空值不清写：编辑弹窗若因为某种原因没带上姓名，一次"没改就保存"会把 AD 里的
            # 姓名改写成登录名——那是不可逆的人事信息损失。本地账户可以清空。
            nickname = str(data.get("nickname") or "").strip()
            if "nickname" in data:
                if nickname:
                    user.info.nickname = nickname
                    # `real_name` 是 last_name+first_name 拼的（只读镜像）。不同步这两列，
                    # 保存后列表/头像处仍显示旧名，要等下次 LDAP 登录才自愈——先把账对齐。
                    given, surname = split_display_name(nickname)
                    user.first_name = given
                    user.last_name = surname
                    user.save(update_fields=["first_name", "last_name"])
                elif user.info.auth_source == AuthSourceChoices.LOCAL.value:
                    user.info.nickname = None
            if "department_id" in data:
                dept_id = data["department_id"]
                target_tid = (
                    tenant_change[1]
                    if tenant_change
                    else (user.info.tenant_id if user.info.tenant_id is not None else 0)
                )
                if dept_id:
                    dept = Department.objects.filter(pk=dept_id).first()
                    if dept is None or int(dept.tenant_id or 0) != int(target_tid):
                        return resp(
                            code=Errcode.CLIENT_INVALID_PARAMS,
                            msg="部门不属于目标租户",
                        )
                user.info.department_id = dept_id
            user.info.save()

        ad_disable_result = None
        if tenant_change:
            from_id, to_id, target = tenant_change
            with transaction.atomic():
                info = user.info
                clashes = set(
                    UserRole.objects.filter(user_info=info, tenant=target).values_list(
                        "role_id", flat=True
                    )
                )
                if clashes:
                    UserRole.objects.filter(user_info=info).exclude(tenant=target).filter(
                        role_id__in=clashes
                    ).delete()
                UserRole.objects.filter(user_info=info).exclude(tenant=target).update(tenant=target)
                info.tenant = target
                dept = info.department
                if dept is not None and (dept.tenant_id or PLATFORM_TENANT_ID) != to_id:
                    info.department = None
                if to_id != PLATFORM_TENANT_ID:
                    info.auth_source = AuthSourceChoices.LOCAL.value
                info.save(update_fields=["tenant", "department", "auth_source"])
            _revoke_user_tokens(user)
            mark_tenant_change(user.pk)
            if to_id != PLATFORM_TENANT_ID:
                # 域账号必须停用，否则这个人还能拿平台域账号登录。网络调用不进事务，
                # 失败不回滚，但要在响应和审计里说清楚；改名也会让缓存的 DN 失效。
                ad_disable_result = admp.disable_user(user.username)
                invalidate_user_dn_cache(user.username)
            logger.info(
                "[tenant] user %s tenant %s -> %s by %s (ad=%s)",
                user.username,
                from_id,
                to_id,
                request.user.username,
                ad_disable_result.ok if ad_disable_result else "-",
            )

        if data.get("is_active") is False:
            _revoke_user_tokens(user)
        detail = {k: v for k, v in data.items() if k in allowed}
        if tenant_change:
            detail["tenant_from"] = tenant_change[0]
            detail["tenant_to"] = tenant_change[1]
            if ad_disable_result is not None:
                detail["ad_disabled"] = ad_disable_result.ok
        record_audit(
            request,
            action=AuditActionChoices.USER.value,
            operation="update",
            target_type="User",
            target_id=pk,
            target_label=user.username,
            detail=detail,
        )

        effective_tenant = (
            user.info.tenant_id
            if getattr(user, "info", None) is not None and user.info.tenant_id is not None
            else PLATFORM_TENANT_ID
        )
        if effective_tenant != PLATFORM_TENANT_ID:
            # 外部租户的人不该出现在平台域的目录里，改名改手机也别往 AD 写。
            if ad_disable_result is not None and not ad_disable_result.ok:
                # 归属已经改了，但域账号还活着——必须让操作员看见，不能吞在成功里。
                return resp(
                    code=Errcode.SUCCESS,
                    msg=f"归属已更新，但 AD 账号停用失败：{ad_disable_result.message}",
                    ad_sync={"ok": False, "message": ad_disable_result.message},
                )
            msg = "更新成功（外部租户账号，未写入 AD）"
            ad_msg = "外部租户账号不同步 AD"
            if ad_disable_result is not None and admp.enabled():
                msg = "更新成功，AD 账号已停用"
                ad_msg = f"AD 账号已停用：{ad_disable_result.message}"
            return resp(code=Errcode.SUCCESS, msg=msg, ad_sync={"ok": True, "message": ad_msg})

        ad_result = ad_update_user(user.username, dict(data))
        # 改名会连带改 DN（CN 是 RDN 的一部分），而 django-auth-ldap 把 DN 缓存了一小时：
        # 不失效的话，改完名字这个人下一次登录仍按旧 DN 绑定，AD 直接拒。
        if ad_result.ok and str(data.get("nickname") or "").strip():
            invalidate_user_dn_cache(user.username)
        message = "更新成功"
        if not ad_result.ok:
            message = f"平台资料已更新，但 AD 同步失败：{ad_result.message}"
            logger.warning("[admp] update_user %s failed: %s", user.username, ad_result.message)
        elif admp.enabled():
            message = "更新成功，AD 已同步"
        return resp(
            code=Errcode.SUCCESS,
            msg=message,
            ad_sync={"ok": ad_result.ok, "message": ad_result.message},
        )

    def delete(self, request: Request, pk: int, **kwargs) -> Response:
        """停用账号并撤销令牌（软停用，用户行与历史关联保留）。"""
        self.view_log(request, pk=pk, **kwargs)
        user = User.objects.select_related("info").get(pk=pk)
        foreign = _foreign_target_error(request, user)
        if foreign:
            return foreign
        forbidden = _check_founder_admin(request.user, user.username)
        if forbidden:
            return forbidden
        if request.user.pk == user.pk:
            return resp(code=Errcode.RBAC_FORBIDDEN, msg="不能停用当前登录账号")
        user.is_active = False
        user.save(update_fields=["is_active"])
        _revoke_user_tokens(user)
        record_audit(
            request,
            action=AuditActionChoices.USER.value,
            operation="deactivate",
            target_type="User",
            target_id=pk,
            target_label=user.username,
        )
        # 停用要同步到 AD，否则 LDAP 登录仍会成功、平台账户却是停用态。
        # 外部租户账号本来就不在平台目录里，不写。
        ad_result = admp.AdmpResult(True, "外部租户账号不同步 AD")
        effective_tenant = (
            user.info.tenant_id
            if getattr(user, "info", None) is not None and user.info.tenant_id is not None
            else PLATFORM_TENANT_ID
        )
        if effective_tenant == PLATFORM_TENANT_ID:
            ad_result = ad_update_user(user.username, {"is_active": False})
        message = "账号已停用"
        if not ad_result.ok:
            message = f"平台账号已停用，但 AD 停用失败：{ad_result.message}"
            logger.warning("[admp] disable %s failed: %s", user.username, ad_result.message)
        elif admp.enabled() and effective_tenant == PLATFORM_TENANT_ID:
            message = "账号已停用，AD 已同步"
        return resp(
            code=Errcode.SUCCESS,
            msg=message,
            ad_sync={"ok": ad_result.ok, "message": ad_result.message},
        )


class AdminUserBatchView(TenantUserAdminMixin, APIView):
    """批量用户操作：启用 / 停用 / 分配角色。"""

    module_code = "10"
    module_name = "用户管理"
    submodule_code = "25"
    submodule_name = "批量操作"
    category = "USER_MGMT"

    def post(self, request: Request, **kwargs) -> Response:
        self.view_log(request, **kwargs)
        data = request.data
        if not isinstance(data, dict):
            return resp(code=Errcode.CLIENT_INVALID_PARAMS, msg="请求体格式错误")
        ids = data.get("ids") or []
        operation = data.get("operation") or ""
        if not isinstance(ids, list) or not all(isinstance(i, int) for i in ids):
            return resp(code=Errcode.CLIENT_INVALID_PARAMS, msg="ids 必须是整数数组")
        if operation not in ("activate", "deactivate", "assign_role"):
            return resp(code=Errcode.CLIENT_INVALID_PARAMS, msg="不支持的批量操作")

        role = None
        if operation == "assign_role":
            role_id = data.get("role_id")
            if not isinstance(role_id, int):
                return resp(code=Errcode.CLIENT_INVALID_PARAMS, msg="分配角色需要 role_id")
            role = Role.objects.filter(pk=role_id).first()
            if role is None:
                return resp(code=Errcode.RBAC_ROLE_NOT_FOUND, msg="角色不存在")
            if (
                role.code == "SUPER_ADMIN"
                and request.user.username not in settings.ALL_FOUNDER_ADMIN_USERS
            ):
                return resp(
                    code=Errcode.RBAC_FORBIDDEN,
                    msg="仅创始管理员可分配 SUPER_ADMIN 角色",
                    http_status=403,
                )

        users = list(User.objects.filter(pk__in=ids).select_related("info", "info__tenant"))
        if current_tenant() != PLATFORM_TENANT_ID:
            users = [
                u
                for u in users
                if int(getattr(getattr(u, "info", None), "tenant_id", 0) or 0)
                == int(current_tenant())
            ]
        if role is not None:
            illegal = [
                u.username
                for u in users
                if not _tenant_role_allowed(
                    role,
                    getattr(getattr(u, "info", None), "tenant_id", 0) or 0,
                )
            ]
            if illegal:
                return resp(
                    code=Errcode.RBAC_FORBIDDEN,
                    msg="角色不适用于部分目标账号所属租户",
                    http_status=403,
                )
        founders = {u for u in users if u.username in settings.ALL_FOUNDER_ADMIN_USERS}
        if founders and request.user.username not in settings.ALL_FOUNDER_ADMIN_USERS:
            return resp(code=Errcode.RBAC_FORBIDDEN, msg="无权限批量操作创始管理员账户")
        if operation == "deactivate" and any(u.pk == request.user.pk for u in users):
            return resp(code=Errcode.RBAC_FORBIDDEN, msg="不能停用当前登录账号")

        changed = 0
        with transaction.atomic():
            for user in users:
                if operation in ("activate", "deactivate"):
                    user.is_active = operation == "activate"
                    user.save(update_fields=["is_active"])
                    if not user.is_active:
                        _revoke_user_tokens(user)
                elif role is not None:
                    info, _ = UserInfo.objects.get_or_create(user=user)
                    target_tenant_id = int(getattr(info, "tenant_id", 0) or 0)
                    UserRole.objects.filter(user_info=info).delete()
                    UserRole.objects.create(
                        user_info=info,
                        role=role,
                        tenant_id=target_tenant_id,
                        assigned_by=request.user,
                    )
                changed += 1

        record_audit(
            request,
            action=AuditActionChoices.USER.value,
            operation=f"batch_{operation}",
            target_type="User",
            target_label=f"{len(users)} 个账号",
            detail={"ids": ids, "role_id": role.pk if role is not None else None},
        )
        return resp(data={"changed": changed}, code=Errcode.SUCCESS, msg=f"已处理 {changed} 个账号")


class AdminUserRoleView(TenantUserAdminMixin, APIView):
    """管理端：查询或替换用户角色列表。"""

    module_code = "10"
    module_name = "用户管理"
    submodule_code = "22"
    submodule_name = "用户角色"
    category = "USER_MGMT"

    def get(self, request: Request, pk: int, **kwargs) -> Response:
        self.view_log(request, pk=pk, **kwargs)
        # 角色绑定按租户存：只回该用户当前租户下的那一份，别把别处租户的绑定抖出来
        info = UserInfo.objects.filter(user_id=pk).first()
        foreign = _foreign_target_error(request, type("Target", (), {"info": info})())
        if foreign:
            return foreign
        tenant_id = info.tenant_id if info is not None and info.tenant_id is not None else 0
        bindings = UserRole.objects.filter(user_info_id=pk)
        if tenant_id == PLATFORM_TENANT_ID:
            bindings = bindings.filter(Q(tenant_id=0) | Q(tenant__isnull=True))
        else:
            bindings = bindings.filter(tenant_id=tenant_id)
        role_ids = bindings.values_list("role_id", flat=True)
        roles = Role.objects.filter(pk__in=role_ids)
        return resp(
            data=[{"id": r.pk, "code": r.code, "name": r.name} for r in roles],
            code=Errcode.SUCCESS,
        )

    def post(self, request: Request, pk: int, **kwargs) -> Response:
        self.view_log(request, pk=pk, **kwargs)
        user = User.objects.select_related("info").get(pk=pk)
        foreign = _foreign_target_error(request, user)
        if foreign:
            return foreign
        forbidden = _check_founder_admin(request.user, user.username)
        if forbidden:
            return forbidden

        serializer = UserRoleAssignSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)

        user_info = UserInfo.objects.get(user_id=pk)
        target_tid = int(user_info.tenant_id or 0)
        role_ids = list(dict.fromkeys(serializer.validated_data["role_ids"]))
        roles = list(Role.objects.filter(pk__in=role_ids))
        if len(roles) != len(role_ids):
            return resp(code=Errcode.CLIENT_INVALID_PARAMS, msg="存在无效的角色 ID")
        if any(role.code == "SUPER_ADMIN" for role in roles):
            if request.user.username not in settings.ALL_FOUNDER_ADMIN_USERS:
                return resp(
                    code=Errcode.RBAC_FORBIDDEN,
                    msg="仅创始管理员可分配 SUPER_ADMIN 角色",
                    http_status=403,
                )
        illegal = [role.code for role in roles if not _tenant_role_allowed(role, target_tid)]
        if illegal:
            return resp(
                code=Errcode.RBAC_FORBIDDEN,
                msg=f"角色不适用于该账号所属租户：{', '.join(illegal)}",
                http_status=403,
            )
        grantable = tenant_grantable_permission_codes()
        if grantable is not None and target_tid != PLATFORM_TENANT_ID:
            from platform_core.rbac_module.models import Permission

            granted_codes = set(
                Permission.objects.filter(rolepermission__role__in=roles).values_list(
                    "code", flat=True
                )
            )
            excess = sorted(granted_codes - grantable)
            if excess:
                return resp(
                    code=Errcode.RBAC_FORBIDDEN,
                    msg=f"角色包含不向租户开放的权限码：{', '.join(excess[:5])}",
                    http_status=403,
                )

        with transaction.atomic():
            UserRole.objects.filter(user_info=user_info).delete()
            for role in roles:
                UserRole.objects.create(
                    user_info=user_info,
                    role=role,
                    tenant_id=target_tid,
                    assigned_by=request.user,
                )

        record_audit(
            request,
            action=AuditActionChoices.USER.value,
            operation="assign_roles",
            target_type="User",
            target_id=pk,
            target_label=user.username,
            detail={"role_ids": role_ids},
        )
        return resp(code=Errcode.SUCCESS, msg="角色分配成功")


class AdminLocalUserCreateView(TenantUserAdminMixin, APIView):
    """管理端：创建本地账户（不依赖 LDAP，用于外来人员/本地管理员）。"""

    module_code = "10"
    module_name = "用户管理"
    submodule_code = "23"
    submodule_name = "本地账户"
    category = "USER_MGMT"
    route_name = "LocalUsers"

    def post(self, request: Request, **kwargs) -> Response:
        self.view_log(request, **kwargs)
        serializer = LocalUserCreateSerializer(data=request.data)
        if not serializer.is_valid():
            # 校验失败要说出是哪一格：统一处理器只回「校验失败」，用户看不出是密码太短等
            errors = serializer.errors
            if "password" in errors:
                msg = "初始密码长度需为 6~128 位"
            elif "username" in errors:
                msg = "账号不能为空，且最多 150 个字符"
            elif "email" in errors:
                msg = "邮箱格式不正确"
            elif "tenant_id" in errors:
                msg = "租户参数不合法"
            else:
                msg = "创建信息校验失败，请检查填写内容"
            return resp(
                code=Errcode.CLIENT_VALIDATION_FAILED,
                msg=msg,
                http_status=Errcode.CLIENT_VALIDATION_FAILED.http,
            )

        data = serializer.validated_data
        username = data["username"]
        is_staff = data.get("is_staff", False)
        is_superuser = data.get("is_superuser", False)

        tenant, tenant_error = _resolve_write_tenant(request, data.get("tenant_id"))
        if tenant_error:
            return tenant_error
        tenant_id = tenant.pk if tenant is not None else PLATFORM_TENANT_ID
        into_tenant = tenant_id != PLATFORM_TENANT_ID

        dup_scope = (
            Q(tenant=tenant) | Q(tenant__isnull=True)
            if tenant_id == PLATFORM_TENANT_ID
            else Q(tenant_id=tenant_id)
        )
        if UserInfo.objects.filter(dup_scope, user__username=username).exists():
            return resp(
                code=Errcode.CLIENT_VALIDATION_FAILED,
                msg="账号已存在",
                http_status=Errcode.CLIENT_VALIDATION_FAILED.http,
            )

        if (
            is_staff or is_superuser
        ) and request.user.username not in settings.ALL_FOUNDER_ADMIN_USERS:
            return resp(
                code=Errcode.RBAC_FORBIDDEN,
                msg="仅创始管理员可创建本地管理员/超级管理员账户",
            )
        if into_tenant and (is_staff or is_superuser):
            return resp(
                code=Errcode.CLIENT_INVALID_PARAMS,
                msg="外部租户账号不能带平台内部身份（is_staff / is_superuser）",
            )

        role_ids = data.get("role_ids") or []
        roles: list[Role] = []
        if role_ids:
            roles = list(Role.objects.filter(pk__in=role_ids))
            if len(roles) != len(set(role_ids)):
                return resp(code=Errcode.CLIENT_INVALID_PARAMS, msg="存在无效的角色ID")
            if any(r.code == "SUPER_ADMIN" for r in roles):
                if request.user.username not in settings.ALL_FOUNDER_ADMIN_USERS:
                    return resp(
                        code=Errcode.RBAC_FORBIDDEN,
                        msg="仅创始管理员可分配 SUPER_ADMIN 角色",
                        http_status=403,
                    )
            illegal = sorted(r.code for r in roles if not _tenant_role_allowed(r, tenant_id))
            if illegal:
                return resp(
                    code=Errcode.RBAC_FORBIDDEN,
                    msg=f"角色不适用于目标租户：{', '.join(illegal)}",
                    http_status=403,
                )
        elif into_tenant:
            tenant_admin = Role.objects.filter(tenant_id=0, code="TENANT_ADMIN").first()
            if tenant_admin is None:
                return resp(
                    code=Errcode.RBAC_ROLE_NOT_FOUND,
                    msg="TENANT_ADMIN 角色不存在，请先执行 init_roles",
                )
            roles = [tenant_admin]

        department_id = data.get("department_id")
        if department_id:
            dept = Department.objects.filter(pk=department_id).first()
            if dept is None:
                return resp(code=Errcode.CLIENT_INVALID_PARAMS, msg="部门不存在")
            if int(dept.tenant_id or 0) != int(tenant_id):
                return resp(
                    code=Errcode.CLIENT_INVALID_PARAMS,
                    msg="部门不属于目标租户",
                )

        user = User.objects.create_user(
            username=username,
            password=data["password"],
            is_active=True,
            is_staff=is_staff,
            is_superuser=is_superuser,
            email=data.get("email") or "",
        )

        info = user.info
        info.auth_source = AuthSourceChoices.LOCAL.value
        info.tenant = tenant
        for field in ("nickname", "mobile", "telephone"):
            if data.get(field):
                setattr(info, field, data[field])
        if department_id:
            info.department_id = department_id
        info.save()

        if not roles:
            external = Role.objects.filter(tenant_id=0, code="EXTERNAL").first()
            if external is None:
                return resp(
                    code=Errcode.RBAC_ROLE_NOT_FOUND,
                    msg="EXTERNAL 角色不存在，请先执行 init_roles",
                )
            roles = [external]
        UserRole.objects.filter(user_info=info).delete()
        for role in roles:
            UserRole.objects.create(
                user_info=info,
                role=role,
                tenant_id=tenant_id,
                assigned_by=request.user,
            )

        record_audit(
            request,
            action=AuditActionChoices.USER.value,
            operation="create_local",
            target_type="User",
            target_id=user.pk,
            target_label=user.username,
            detail={"is_staff": is_staff, "role_ids": role_ids, "tenant_id": tenant_id},
        )
        serialized = AdminUserSerializer(
            User.objects.select_related("info", "info__tenant").get(pk=user.pk)
        ).data
        # 外部租户账号不碰 AD：平台账户建好即可，目录里不该出现租户公司的人。
        if into_tenant:
            return resp(
                data=serialized,
                code=Errcode.SUCCESS,
                msg="外部租户账号已创建（未同步 AD）",
                ad_sync={"ok": True, "message": "外部租户账号不同步 AD"},
            )

        # AD 联动：平台账号已建成，再尝试在 AD 建同名账号。AD 失败不回滚平台，
        # 但必须把失败原话说给操作员，不能让人以为 LDAP 登录已经可用。
        ad_result = ad_create_user(
            username,
            data["password"],
            nickname=data.get("nickname"),
            email=user.email,
            extra={
                "mobile": data.get("mobile"),
                "telephone": data.get("telephone"),
                "department_id": data.get("department_id"),
            },
        )
        message = "本地账户创建成功"
        if not ad_result.ok:
            message = f"平台账户已创建，但 AD 同步失败：{ad_result.message}"
            logger.warning("[admp] create_user %s failed: %s", username, ad_result.message)
        elif admp.enabled():
            message = "本地账户创建成功，AD 账号已同步"
        return resp(
            data=serialized,
            code=Errcode.SUCCESS,
            msg=message,
            ad_sync={"ok": ad_result.ok, "message": ad_result.message},
        )


class AdminLocalUserPasswordView(TenantUserAdminMixin, APIView):
    """管理端：重置账户密码。

    本地账户口令归平台库；LDAP 账户口令在 AD 里——只有 AD 联动启用时才允许在这里重置
    并写回 AD，未启用时沿用旧口径交给 AD 管理员处理。
    """

    module_code = "10"
    module_name = "用户管理"
    submodule_code = "24"
    submodule_name = "密码重置"
    category = "USER_MGMT"

    def post(self, request: Request, pk: int, **kwargs) -> Response:
        self.view_log(request, pk=pk, **kwargs)
        user = User.objects.select_related("info").get(pk=pk)
        foreign = _foreign_target_error(request, user)
        if foreign:
            return foreign

        info = getattr(user, "info", None)
        if info is None:
            return resp(code=Errcode.CLIENT_INVALID_PARAMS, msg="用户资料缺失，无法重置")
        is_ldap = info.auth_source == AuthSourceChoices.LDAP.value
        if not is_ldap and info.auth_source != AuthSourceChoices.LOCAL.value:
            return resp(
                code=Errcode.CLIENT_INVALID_PARAMS,
                msg="仅本地账户支持重置密码（LDAP 账户请由 AD 管理员处理）",
            )
        if is_ldap and not admp.enabled():
            return resp(
                code=Errcode.CLIENT_INVALID_PARAMS,
                msg="仅本地账户支持重置密码（LDAP 账户请由 AD 管理员处理）",
            )

        forbidden = _check_founder_admin(request.user, user.username)
        if forbidden:
            return forbidden

        serializer = PasswordResetSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)

        new_password = serializer.validated_data["new_password"]
        user.set_password(new_password)
        user.save()
        # 只有 LDAP 账户的口令在 AD 里生效——它们的登录走 AD，平台库这枚密码根本用不上，
        # 不同步就是"重置成功"却登不进去。本地账户的口令归平台库，不碰 AD。
        ad_result = admp.AdmpResult(True)
        if is_ldap:
            ad_result = ad_reset_password(user.username, new_password)

        _revoke_user_tokens(user)
        record_audit(
            request,
            action=AuditActionChoices.USER.value,
            operation="reset_password",
            target_type="User",
            target_id=pk,
            target_label=user.username,
        )
        message = "密码重置成功"
        if not ad_result.ok:
            message = f"平台侧密码已重置，但 AD 改密失败：{ad_result.message}"
            logger.warning("[admp] reset_password %s failed: %s", user.username, ad_result.message)
        elif admp.enabled() and is_ldap:
            message = "密码重置成功，AD 已同步"
        return resp(
            code=Errcode.SUCCESS,
            msg=message,
            ad_sync={"ok": ad_result.ok, "message": ad_result.message},
        )
