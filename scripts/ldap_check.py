"""LDAP 诊断脚本 — 列出 AD 组成员、检查用户状态、测试认证。

前置：LDAP 是可选增强，本脚本需先 `uv sync --extra ldap`（否则 import ldap 失败），
并在 config/.config.json5 填好 Base / AD 段（服务账户、搜索基与三个组 DN）。
"""

import os
import sys

import json5
import ldap

# 确保项目根目录在 Python 路径中
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

import django

os.environ.setdefault("DJANGO_SETTINGS_MODULE", "config.settings")
django.setup()

from django.conf import settings  # noqa: E402

# 分层配置文件路径与运行时一致（可用 CONFIG_JSON5_PATH 覆盖）
config = json5.load(open(settings.CONFIG_JSON5_PATH, encoding="utf-8"))


def search_group_members(conn, group_dn):
    """列出组内所有成员 sAMAccountName"""
    try:
        result = conn.search_s(group_dn, ldap.SCOPE_BASE, "(objectClass=*)", ["member"])
        if not result or not result[0][1].get("member"):
            return []
        members = []
        for dn_bytes in result[0][1]["member"]:
            dn = dn_bytes.decode() if isinstance(dn_bytes, bytes) else dn_bytes
            user_result = conn.search_s(dn, ldap.SCOPE_BASE, "(objectClass=*)", ["sAMAccountName"])
            if user_result:
                val = user_result[0][1].get("sAMAccountName", [b""])[0]
                members.append(val.decode() if isinstance(val, bytes) else val)
        return members
    except Exception as e:
        return [f"错误: {e}"]


def check_user_groups(conn, username, user_search_base):
    """查询用户所在的所有 AD 组"""
    try:
        result = conn.search_s(
            user_search_base,
            ldap.SCOPE_SUBTREE,
            f"(sAMAccountName={username})",
            [
                "memberOf",
                "sAMAccountName",
                "distinguishedName",
                "givenName",
                "sn",
                "mail",
                "userAccountControl",
            ],
        )
        if not result:
            return None, []
        attrs = result[0][1]

        def _decode(val):
            if isinstance(val, list):
                return [v.decode() if isinstance(v, bytes) else str(v) for v in val]
            return val.decode() if isinstance(val, bytes) else str(val) if val else ""

        dn = _decode(attrs.get("distinguishedName", [b""])[0])
        groups = _decode(attrs.get("memberOf", []))
        uac_raw = attrs.get("userAccountControl", [b"0"])[0]
        uac = int(uac_raw.decode() if isinstance(uac_raw, bytes) else str(uac_raw))
        is_disabled = bool(uac & 0x2)
        return {
            "dn": dn,
            "username": _decode(attrs.get("sAMAccountName", [b""])[0]),
            "givenName": _decode(attrs.get("givenName", [b""])[0]),
            "sn": _decode(attrs.get("sn", [b""])[0]),
            "mail": _decode(attrs.get("mail", [b""])[0]),
            "userAccountControl": uac,
            "is_disabled_in_ad": is_disabled,
        }, groups
    except Exception as e:
        return {"error": str(e)}, []


def main():
    server_uri = config["Base"]["AUTH_LDAP_SERVER_URI"]
    bind_dn = config["Base"]["AUTH_LDAP_BIND_DN"]
    bind_pw = config["Base"]["AUTH_LDAP_BIND_PASSWORD"]
    user_search_base = config["AD"]["USER_SEARCH_BASE"]
    group_search_base = config["AD"]["GROUP_SEARCH_BASE"]

    print("=== LDAP 诊断 ===")
    print(f"服务器: {server_uri}")
    print(f"用户搜索: {user_search_base}")
    print(f"组搜索: {group_search_base}")
    print()

    conn = ldap.initialize(server_uri)
    conn.protocol_version = ldap.VERSION3
    conn.set_option(ldap.OPT_REFERRALS, 0)
    try:
        conn.simple_bind_s(bind_dn, bind_pw)
        print("✓ 服务账户绑定成功")
    except Exception as e:
        print(f"✗ 服务账户绑定失败: {e}")
        return

    # 列出三类关键组的成员（DN 全部取自 .config.json5 的 AD 段）
    groups = {
        "超管组": config["AD"]["SUPER_ADMIN_GROUP_DN"],
        "员工组": config["AD"]["STAFF_GROUP_DN"],
        "启用用户组": config["AD"]["ACTIVE_USERS_GROUP_DN"],
    }
    for name, dn in groups.items():
        members = search_group_members(conn, dn)
        print(f"\n组 [{name}] 成员 ({len(members)}):")
        for m in members:
            print(f"  - {m}")

    # 检查特定用户（命令行参数或交互输入）
    if len(sys.argv) > 1:
        usernames = sys.argv[1:]
    else:
        print("\n输入用户名检查（逗号分隔，回车跳过）：")
        line = input("> ").strip()
        if not line:
            conn.unbind_s()
            return
        usernames = [u.strip() for u in line.split(",")]

    # 命中配置里的关键组时打标（DN 大小写差异按小写子串比对）
    key_dns = {
        config["AD"]["SUPER_ADMIN_GROUP_DN"].lower(): "超管组",
        config["AD"]["STAFF_GROUP_DN"].lower(): "员工组",
        config["AD"]["ACTIVE_USERS_GROUP_DN"].lower(): "启用用户组",
    }

    for username in usernames:
        print(f"\n--- 用户: {username} ---")
        info, groups = check_user_groups(conn, username, user_search_base)
        if not info:
            print(f"  ✗ 用户不存在于 {user_search_base}")
            continue
        if "error" in info:
            print(f"  ✗ 查询失败: {info['error']}")
            continue
        print(f"  DN: {info['dn']}")
        print(f"  姓名: {info['sn']}{info['givenName']}")
        print(f"  邮箱: {info['mail']}")
        print(f"  AD禁用: {info['is_disabled_in_ad']}")
        print(f"  UAC: {info['userAccountControl']}")
        print(f"  AD 组 ({len(groups)}):")
        for g in groups:
            tags = [label for dn, label in key_dns.items() if dn in g.lower()]
            suffix = f" ← {'/'.join(tags)}" if tags else ""
            print(f"    - {g}{suffix}")

        # 检查 Django 数据库中的状态
        from django.contrib.auth import get_user_model

        User = get_user_model()
        try:
            user = User.objects.get(username=username)
            print(
                f"  Django: is_active={user.is_active}, "
                f"is_superuser={user.is_superuser}, is_staff={user.is_staff}"
            )
        except User.DoesNotExist:
            print("  Django: 用户不存在（首次登录时会自动创建）")

    conn.unbind_s()


if __name__ == "__main__":
    main()
