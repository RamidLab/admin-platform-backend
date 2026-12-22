from django.db import transaction
from django.db.models import Q
from rest_framework.request import Request
from rest_framework.response import Response
from rest_framework.views import APIView

from apps.core.errors.codes import Errcode
from apps.core.pagination import paginate
from apps.core.response import resp
from apps.core.views import AdminBaseViewMixin
from apps.rbac_module.audit import record_audit
from apps.rbac_module.models import AuditActionChoices, Role, UserRole
from apps.user_module.models import AuthSourceChoices, User, UserInfo
from apps.user_module.serializers import (
    AdminUserSerializer,
    LocalUserCreateSerializer,
    PasswordResetSerializer,
    UserRoleAssignSerializer,
)
from config import settings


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


def _apply_user_filters(qs, request: Request):
    """用户管理的统一筛选口径（列表与管理端复用）。"""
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
    return qs


class AdminUserListView(AdminBaseViewMixin, APIView):
    """管理端：用户列表（支持筛选与分页）。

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
            User.objects.select_related("info", "info__department")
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


class AdminUserDetailView(AdminBaseViewMixin, APIView):
    """管理端：用户详情查看、编辑与停用（is_active / is_staff / email 及扩展信息）。"""

    module_code = "10"
    module_name = "用户管理"
    submodule_code = "21"
    submodule_name = "用户详情"
    category = "USER_MGMT"

    def get(self, request: Request, pk: int, **kwargs) -> Response:
        self.view_log(request, pk=pk, **kwargs)
        user = User.objects.select_related("info").get(pk=pk)
        return resp(data=AdminUserSerializer(user).data, code=Errcode.SUCCESS)

    def put(self, request: Request, pk: int, **kwargs) -> Response:
        self.view_log(request, pk=pk, **kwargs)
        user = User.objects.get(pk=pk)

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
        }
        unknown = {k for k, v in data.items() if k not in allowed and v not in (None, "")}
        if unknown:
            return resp(
                code=Errcode.CLIENT_INVALID_PARAMS, msg=f"以下字段不支持修改: {', '.join(unknown)}"
            )
        user.is_active = data.get("is_active", user.is_active)
        user.is_staff = data.get("is_staff", user.is_staff)
        user.email = data.get("email", user.email)
        user.save()

        if hasattr(user, "info"):
            for field in ("desc", "gender", "nickname", "mobile", "telephone"):
                if field in data:
                    setattr(user.info, field, data[field] or None)
            if "department_id" in data:
                user.info.department_id = data["department_id"]
            user.info.save()

        if data.get("is_active") is False:
            _revoke_user_tokens(user)
        record_audit(
            request,
            action=AuditActionChoices.USER.value,
            operation="update",
            target_type="User",
            target_id=pk,
            target_label=user.username,
            detail={k: v for k, v in data.items() if k in allowed},
        )
        return resp(code=Errcode.SUCCESS, msg="更新成功")

    def delete(self, request: Request, pk: int, **kwargs) -> Response:
        """停用账号并撤销令牌（软停用，用户行与历史关联保留）。"""
        self.view_log(request, pk=pk, **kwargs)
        user = User.objects.select_related("info").get(pk=pk)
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
        return resp(code=Errcode.SUCCESS, msg="账号已停用")


class AdminUserBatchView(AdminBaseViewMixin, APIView):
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

        users = list(User.objects.filter(pk__in=ids).select_related("info"))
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
                    UserInfo.objects.get_or_create(user=user)
                    info = user.info
                    UserRole.objects.filter(user_info=info).delete()
                    UserRole.objects.create(user_info=info, role=role, assigned_by=request.user)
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


class AdminUserRoleView(AdminBaseViewMixin, APIView):
    """管理端：查询或替换用户角色列表。"""

    module_code = "10"
    module_name = "用户管理"
    submodule_code = "22"
    submodule_name = "用户角色"
    category = "USER_MGMT"

    def get(self, request: Request, pk: int, **kwargs) -> Response:
        self.view_log(request, pk=pk, **kwargs)
        roles = Role.objects.filter(users__user_id=pk)
        return resp(
            data=[{"id": r.pk, "code": r.code, "name": r.name} for r in roles],
            code=Errcode.SUCCESS,
        )

    def post(self, request: Request, pk: int, **kwargs) -> Response:
        self.view_log(request, pk=pk, **kwargs)

        user = User.objects.get(pk=pk)
        forbidden = _check_founder_admin(request.user, user.username)
        if forbidden:
            return forbidden

        serializer = UserRoleAssignSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)

        user_info = UserInfo.objects.get(user_id=pk)
        role_ids = list(dict.fromkeys(serializer.validated_data["role_ids"]))
        roles = list(Role.objects.filter(pk__in=role_ids))
        if len(roles) != len(role_ids):
            return resp(code=Errcode.CLIENT_INVALID_PARAMS, msg="存在无效的角色 ID")

        # 防提权：SUPER_ADMIN 角色仅创始管理员可分配（含给自己/他人）
        if any(role.code == "SUPER_ADMIN" for role in roles):
            if request.user.username not in settings.ALL_FOUNDER_ADMIN_USERS:
                return resp(
                    code=Errcode.RBAC_FORBIDDEN,
                    msg="仅创始管理员可分配 SUPER_ADMIN 角色",
                    http_status=403,
                )

        with transaction.atomic():
            UserRole.objects.filter(user_info=user_info).delete()
            for role in roles:
                UserRole.objects.create(user_info=user_info, role=role, assigned_by=request.user)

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


class AdminLocalUserCreateView(AdminBaseViewMixin, APIView):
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
                username_errors = [str(item) for item in errors["username"]]
                msg = (
                    "账号已存在"
                    if any("已存在" in item for item in username_errors)
                    else "账号不能为空，且最多 150 个字符"
                )
            elif "email" in errors:
                msg = "邮箱格式不正确"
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

        if (
            is_staff or is_superuser
        ) and request.user.username not in settings.ALL_FOUNDER_ADMIN_USERS:
            return resp(
                code=Errcode.RBAC_FORBIDDEN,
                msg="仅创始管理员可创建本地管理员/超级管理员账户",
            )

        user = User.objects.create_user(
            username=username,
            password=data["password"],
            is_active=True,
            is_staff=is_staff,
            is_superuser=is_superuser,
            email=data.get("email") or "",
        )

        # 信号已自动创建 UserInfo，这里标记 auth_source=LOCAL 并写扩展信息
        info = user.info
        info.auth_source = AuthSourceChoices.LOCAL.value
        for field in ("nickname", "mobile", "telephone"):
            if data.get(field):
                setattr(info, field, data[field])
        if data.get("department_id"):
            info.department_id = data["department_id"]
        info.save()

        # 角色：显式 role_ids 优先，否则默认 EXTERNAL
        role_ids = data.get("role_ids") or []
        if role_ids:
            roles = list(Role.objects.filter(pk__in=role_ids))
            if len(roles) != len(set(role_ids)):
                return resp(code=Errcode.CLIENT_INVALID_PARAMS, msg="存在无效的角色ID")
            UserRole.objects.filter(user_info=info).delete()
            for role in roles:
                UserRole.objects.create(user_info=info, role=role)
        else:
            external = Role.objects.filter(code="EXTERNAL").first()
            if external is None:
                return resp(
                    code=Errcode.RBAC_ROLE_NOT_FOUND,
                    msg="EXTERNAL 角色不存在，请先执行 init_roles",
                )
            UserRole.objects.filter(user_info=info).delete()
            UserRole.objects.create(user_info=info, role=external)

        record_audit(
            request,
            action=AuditActionChoices.USER.value,
            operation="create_local",
            target_type="User",
            target_id=user.pk,
            target_label=user.username,
        )
        return resp(
            data=AdminUserSerializer(User.objects.select_related("info").get(pk=user.pk)).data,
            code=Errcode.SUCCESS,
            msg="本地账户创建成功",
        )


class AdminLocalUserPasswordView(AdminBaseViewMixin, APIView):
    """管理端：重置本地账户密码（LDAP 账户密码由 AD 管理，不支持此处重置）。"""

    module_code = "10"
    module_name = "用户管理"
    submodule_code = "24"
    submodule_name = "密码重置"
    category = "USER_MGMT"

    def post(self, request: Request, pk: int, **kwargs) -> Response:
        self.view_log(request, pk=pk, **kwargs)
        user = User.objects.select_related("info").get(pk=pk)

        info = getattr(user, "info", None)
        if info is None or info.auth_source != AuthSourceChoices.LOCAL.value:
            return resp(
                code=Errcode.CLIENT_INVALID_PARAMS,
                msg="仅本地账户支持重置密码（LDAP 账户请由 AD 管理员处理）",
            )

        forbidden = _check_founder_admin(request.user, user.username)
        if forbidden:
            return forbidden

        serializer = PasswordResetSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)

        user.set_password(serializer.validated_data["new_password"])
        user.save()
        _revoke_user_tokens(user)
        record_audit(
            request,
            action=AuditActionChoices.USER.value,
            operation="reset_password",
            target_type="User",
            target_id=pk,
            target_label=user.username,
        )
        return resp(code=Errcode.SUCCESS, msg="密码重置成功")
