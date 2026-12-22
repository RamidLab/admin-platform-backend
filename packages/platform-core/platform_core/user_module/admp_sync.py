"""平台用户/部门 → AD 的字段映射与联动编排。

只负责"把平台的字段翻译成 ADManager Plus REST 的入参"，网络细节在 `admp.py`。
调用方（视图）拿到 `(ok, message)` 后照常提交平台数据，失败时把 message 作为
`ad_sync` 附在响应信封里回给操作员——绝不静默假装已同步。

所有函数都在 `admp.enabled()` 为假时短路：不联网、返回成功但说明"AD 联动未启用"，
因此未配置 ADManager 的项目行为与引入本模块前完全一致。
"""

from __future__ import annotations

import logging

from django.conf import settings

from platform_core.user_module import admp
from platform_core.user_module.models import Department

logger = logging.getLogger(__name__)

# 平台 UserInfo 字段 → AD LDAP 属性。mobile/employee_id 等由视图从 data 里取后传进来。
# `employeeID` 的大小写是 AD 的属性名本身（写 `employeeId` 会被静默忽略），不是拼写随意。
_ATTR_MAP = {
    "email": "mail",
    "mobile": "mobile",
    "telephone": "telephoneNumber",
    "employee_id": "employeeID",
    "city": "l",
    "country": "c",
    "street": "streetAddress",
}


def _nickname_to_names(nickname: str | None) -> tuple[str, str]:
    """平台的 nickname 当姓名用，返回 `(givenName=名, sn=姓)`。

    `CN` 不由这两项拼——实测 ADManager 的 `CreateUser` 里 **`name`（全名）才是 CN 的来源**，
    `givenName`/`sn` 只是属性；早先靠"名+姓"倒推，中文名会在 AD 里变成「四李」。
      - `张三` 这类纯中文名：**首字为姓、余下为名** → `givenName=三, sn=张`。
      - `San Zhang` 这类西式写法：首段为名、其余为姓。
      - 单个西文词（如 `admin`）：姓与名同填，宁可重复也不留占位符。
    """
    text = (nickname or "").strip()
    if not text:
        return "", ""
    parts = text.split()
    if len(parts) > 1:
        return parts[0], " ".join(parts[1:])
    token = parts[0]
    if len(token) >= 2 and all("\u4e00" <= ch <= "\u9fff" for ch in token):
        return token[1:], token[0]
    return token, token


def split_display_name(nickname: str | None) -> tuple[str, str]:
    """把姓名拆成 `(givenName=名, sn=姓)`。平台落库与写 AD 共用这一份，避免两边算法漂移。"""
    return _nickname_to_names(nickname)


def _department_name(department_id: object) -> str:
    if not department_id:
        return ""
    dept = Department.objects.filter(pk=department_id).first()
    return dept.name if dept else ""


def create_user_from_platform(
    username: str,
    password: str,
    *,
    nickname: str | None = None,
    email: str | None = None,
    extra: dict | None = None,
) -> admp.AdmpResult:
    """建本地账户时在 AD 建同名账号。user_template 由配置指定，决定能写哪些扩展属性。"""
    if not admp.enabled():
        return admp.AdmpResult(True, "AD 联动未启用")
    given, surname = _nickname_to_names(nickname)
    # 没填姓名时用登录名兜底：AD 的 givenName/sn 都是必填，留空建不出来
    given = given or username
    surname = surname or username
    cfg = getattr(settings, "ADMANAGER_PLUS", {}) or {}
    domain = str(cfg.get("domain") or "").strip()
    fields: dict[str, str] = {
        "sAMAccountName": username,
        # `name` 是 AD 对象的 CN，也是 AD 控制台第一列显示的名字；
        # `userPrincipalName` 是登录名（这两项上游都是必填，缺一项直接 400）
        "name": nickname or username,
        "givenName": given,
        "sn": surname,
        "displayName": nickname or username,
        "password": password,
    }
    if domain:
        fields["userPrincipalName"] = f"{username}@{domain}"
    if email:
        fields["mail"] = email
    extra = extra or {}
    for key, attr in _ATTR_MAP.items():
        if extra.get(key):
            fields[attr] = str(extra[key])
    dept = _department_name(extra.get("department_id"))
    if dept:
        fields["department"] = dept
    # **必须显式指定 OU**：不传时 AD 会把人放进默认容器 `CN=Users`，而平台的 LDAP 登录
    # 按 `user_search_base` 子树搜索——落在搜索基之外的人，建得出来但登录时查不到。
    # 统一放 `user_ou_dn`（部门只作为属性写 `department`，不按部门分 OU：部门 OU 可能
    # 还没建出来，一旦指向不存在的 OU，建号直接失败，等于把登录问题换成建号问题）。
    if cfg.get("user_ou_dn"):
        fields["OUName"] = cfg["user_ou_dn"]
    template = cfg.get("user_template")
    if template:
        fields["templateName"] = template
    result = admp.create_user(fields)
    if not result.ok:
        return result

    # 建出来的账号默认带"下次登录必须改密码"，LDAP 简单绑定会被拒（data 773），
    # 所以建完立刻清标记；扩展属性里 CreateUser 不认的那几枚（employeeID 实测）也补写一次。
    followup = admp.modify_user(username, {"pwdLastSet": "-1", **extra_ad_attrs(extra)})
    if not followup.ok:
        return admp.AdmpResult(False, f"账号已建，但清改密标记/补属性失败：{followup.message}")
    return admp.AdmpResult(True)


def extra_ad_attrs(extra: dict | None) -> dict[str, str]:
    """CreateUser 常忽略的扩展属性，建完用 ModifyUser 再补一遍。"""
    extra = extra or {}
    attrs: dict[str, str] = {}
    if extra.get("employee_id"):
        attrs["employeeID"] = str(extra["employee_id"])
    if extra.get("telephone"):
        attrs["telephoneNumber"] = str(extra["telephone"])
    return attrs


def update_user_from_platform(
    username: str,
    changes: dict,
) -> admp.AdmpResult:
    """编辑用户时同步 AD 属性与启停；只发本次真改了的字段。"""
    if not admp.enabled():
        return admp.AdmpResult(True, "AD 联动未启用")
    fields: dict[str, str] = {}
    # 姓名为空时**不动** AD 的姓名：givenName/sn 在 AD 里是必填，拿空值去算会退化成登录名，
    # 等于把人在 AD 里改名。平台侧"清空姓名"的语义交给视图处理，这里只负责不误写。
    if str(changes.get("nickname") or "").strip():
        nickname = str(changes["nickname"]).strip()
        given, surname = _nickname_to_names(nickname)
        fields["givenName"] = given or username
        fields["sn"] = surname or username
        fields["displayName"] = nickname
        # `name` 才是 AD 对象的 CN（AD 控制台「联系明细」里的「名称」）。只改 displayName
        # 会得到"显示名变了、名称没变"的分裂状态——两处都得写，否则用户看到的是旧名字。
        fields["name"] = nickname
    if "email" in changes:
        fields["mail"] = changes.get("email") or ""
    for key, attr in _ATTR_MAP.items():
        if key in changes and key != "email":
            fields[attr] = str(changes[key] or "")
    dept = _department_name(changes.get("department_id"))
    if dept:
        fields["department"] = dept

    messages: list[str] = []
    if fields:
        result = admp.modify_user(username, fields)
        if not result.ok:
            messages.append(f"改属性：{result.message}")
    if "is_active" in changes:
        result = admp.enable_user(username) if changes["is_active"] else admp.disable_user(username)
        if not result.ok:
            messages.append(f"启停：{result.message}")
    if messages:
        return admp.AdmpResult(False, "；".join(messages))
    return admp.AdmpResult(True)


def reset_password_in_ad(username: str, password: str) -> admp.AdmpResult:
    if not admp.enabled():
        return admp.AdmpResult(True, "AD 联动未启用")
    return admp.reset_password(username, password)


def create_department_in_ad(name: str, parent_id: object) -> admp.AdmpResult:
    """平台部门对应 AD OU：根挂在配置的 ou_root_dn 下，子部门挂父部门同名 OU 下。"""
    if not admp.enabled():
        return admp.AdmpResult(True, "AD 联动未启用")
    cfg = getattr(settings, "ADMANAGER_PLUS", {}) or {}
    root_dn = str(cfg.get("ou_root_dn") or "").strip()
    if not root_dn:
        # 不硬编码任何机构的域后缀：根 DN 缺失时明说没同步，而不是猜一个域写进去
        return admp.AdmpResult(False, "未配置 ADManager.ou_root_dn，无法创建 AD 组织单位")
    parent_dn = root_dn
    if parent_id:
        parent = Department.objects.filter(pk=parent_id).first()
        if parent:
            # 父部门本身也可能是子 OU：沿 parent 链拼出完整 DN
            segments = [parent.name]
            cursor = parent
            while cursor.parent_id:
                cursor = Department.objects.filter(pk=cursor.parent_id).first()
                if cursor is None:
                    break
                segments.insert(0, cursor.name)
            parent_dn = "OU=" + ",OU=".join(segments) + "," + root_dn
    return admp.create_ou(name, parent_dn)
