from rest_framework.request import Request
from rest_framework.response import Response
from rest_framework.views import APIView

from apps.core.errors.codes import Errcode
from apps.core.response import resp
from apps.core.views import AdminBaseViewMixin
from apps.rbac_module.models import Role, UserRole
from apps.user_module.models import AuthSourceChoices, User, UserInfo
from apps.user_module.serializers import (
    AdminUserSerializer,
    LocalUserCreateSerializer,
    PasswordResetSerializer,
    UserRoleAssignSerializer,
)
from config import settings


def _check_founder_admin(requesting_user, target_username: str):
    """非创始管理员试图操作创始管理员账户时返回 403。

    Args:
        requesting_user: 当前登录用户。
        target_username: 被操作的目标用户名。

    Returns:
        403 Response 或 None（允许继续）。
    """
    if target_username in settings.ALL_FOUNDER_ADMIN_USERS:
        if requesting_user.username not in settings.ALL_FOUNDER_ADMIN_USERS:
            return resp(code=Errcode.RBAC_FORBIDDEN, msg="无权限修改创始管理员账户")
    return None


class AdminUserListView(AdminBaseViewMixin, APIView):
    """管理端：用户列表，返回所有用户及角色信息。"""

    module_code = "10"
    module_name = "用户管理"
    submodule_code = "20"
    submodule_name = "用户列表"
    category = "USER_MGMT"
    route_name = "Users"

    def get(self, request: Request, **kwargs) -> Response:
        self.view_log(request, **kwargs)
        # N+1 修复：info（select_related）+ 角色 + 部门（prefetch），列表一条查询集齐
        users = (
            User.objects.select_related("info", "info__department")
            .prefetch_related("info__roles")
            .all()
        )
        return resp(data=AdminUserSerializer(users, many=True).data, code=Errcode.SUCCESS)


class AdminUserDetailView(AdminBaseViewMixin, APIView):
    """管理端：用户详情查看与编辑（is_active / is_staff / email 及扩展信息）。"""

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
            for field in ("desc", "gender", "nickname"):
                if field in data:
                    setattr(user.info, field, data[field] or None)
            if "department_id" in data:
                user.info.department_id = data["department_id"]
            user.info.save()

        return resp(code=Errcode.SUCCESS, msg="更新成功")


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
        role_ids = serializer.validated_data["role_ids"]

        # 防提权：SUPER_ADMIN 角色仅创始管理员可分配（含给自己/他人）
        super_admin_ids = set(Role.objects.filter(code="SUPER_ADMIN").values_list("pk", flat=True))
        if super_admin_ids and super_admin_ids.intersection(role_ids):
            if request.user.username not in settings.ALL_FOUNDER_ADMIN_USERS:
                return resp(
                    code=Errcode.RBAC_FORBIDDEN,
                    msg="仅创始管理员可分配 SUPER_ADMIN 角色",
                    http_status=403,
                )

        UserRole.objects.filter(user_info=user_info).delete()
        for role_id in role_ids:
            role = Role.objects.get(pk=role_id)
            UserRole.objects.create(user_info=user_info, role=role)

        return resp(code=Errcode.SUCCESS, msg="角色分配成功")


class AdminLocalUserCreateView(AdminBaseViewMixin, APIView):
    """管理端：创建本地账户（不依赖 LDAP，用于外来人员/本地管理员）。

    请求体: {"username", "password", "nickname"?, "is_staff"?, "is_superuser"?, "role_ids"?}
    未传 role_ids 时默认赋予 EXTERNAL 角色（外部人员零权限起步，由管理员分配可查阅范围）。
    创建 is_staff / is_superuser 本地账户属提权操作，仅创始管理员可执行。
    """

    module_code = "10"
    module_name = "用户管理"
    submodule_code = "23"
    submodule_name = "本地账户"
    category = "USER_MGMT"
    route_name = "LocalUsers"

    def post(self, request: Request, **kwargs) -> Response:
        self.view_log(request, **kwargs)
        serializer = LocalUserCreateSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)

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
        )

        # 信号已自动创建 UserInfo，这里标记 auth_source=LOCAL 并写扩展信息
        info = user.info
        info.auth_source = AuthSourceChoices.LOCAL.value
        if data.get("nickname"):
            info.nickname = data["nickname"]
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

        return resp(
            data=AdminUserSerializer(User.objects.select_related("info").get(pk=user.pk)).data,
            code=Errcode.SUCCESS,
            msg="本地账户创建成功",
        )


class AdminLocalUserPasswordView(AdminBaseViewMixin, APIView):
    """管理端：重置本地账户密码（LDAP 账户密码由 AD 管理，不支持此处重置）。

    重置后撤销该用户全部已签发令牌，强制重新登录。
    """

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

        # 撤销该用户所有已签发令牌，强制重新登录
        # noinspection PyPackageRequirements
        from rest_framework_simplejwt.token_blacklist.models import (
            BlacklistedToken,
            OutstandingToken,
        )

        for token in OutstandingToken.objects.filter(user=user):
            BlacklistedToken.objects.get_or_create(token=token)

        return resp(code=Errcode.SUCCESS, msg="密码重置成功")
