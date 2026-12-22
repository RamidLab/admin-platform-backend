"""异常原文不得登上用户可见的消息（结构守卫）。

`except Exception as e` 兜住的是任何东西：`KeyError('meta')` 的 repr、psycopg 连同一整段
SQL 一起抛出的串、驱动报错、内部 URL。把 `e` 拼进 `msg=` 就是把这些直接上屏——用户看不懂、
运维拿不到有效信息，还可能把栈与连接串泄露给前端。正解统一：**原文只进日志**
（`logger.exception` 带栈），屏上给本模块自撰的可操作句。

两条判据都比上游宽一档，因为模板要的是能长期守住的口径：

- **参数形态**：`msg=` 关键字**和**位置参数都算（`BusinessException(Errcode.X, f"...{e}")`
  就是位置参数形态，只查 `msg=` 会整类漏掉）；
- **异常类型**：只要 handler 绑定了名字就查，不限 `except Exception`（经 `RuntimeError`／
  `ValueError` 转手的是同一类问题）。唯一豁免是 `ValidationError`——它是本仓"自撰的可操作句"
  的载体，且必须逐条取 `e.messages` 而不是 `str(e)`。

豁免名单**必须为空**：模板里没有"改不动的存量站点"这种历史包袱，出现新站点就直接红。
"""

import ast
import pathlib
import unittest
from datetime import timedelta
from unittest import mock

from django.utils import timezone
from rest_framework_simplejwt.exceptions import TokenError
from rest_framework_simplejwt.token_blacklist.models import BlacklistedToken, OutstandingToken
from rest_framework_simplejwt.tokens import RefreshToken

from apps.tests.base import ApiTestCase
from apps.tests.factories import UserFactory
from platform_core.auth_module.models import Device

REPO_ROOT = pathlib.Path(__file__).resolve().parents[5]

# 会把文本带给用户的调用（消息载体）
MESSAGE_CARRIERS = {"resp", "BusinessException"}
# 允许携带异常文本的调用根名（日志是唯一去处）
LOGGING_ROOTS = {"logger", "logging"}
# 自撰可操作句的载体：其异常对象的文本进消息是设计，不算泄漏
VALIDATION_EXC = {"ValidationError"}


def _refs_binder(node: ast.AST, binder: str) -> bool:
    """表达式是否引用了被捕获的异常（含 `str(e)`、f-string 插值、`.args` 等）。"""
    return any(isinstance(sub, ast.Name) and sub.id == binder for sub in ast.walk(node))


def _catches_only_validation(handler: ast.ExceptHandler) -> bool:
    if handler.type is None:
        return False
    if isinstance(handler.type, ast.Name):
        return handler.type.id in VALIDATION_EXC
    if isinstance(handler.type, ast.Tuple):
        names = {t.id for t in handler.type.elts if isinstance(t, ast.Name)}
        return bool(names) and names <= VALIDATION_EXC
    return False


def _call_root_name(func: ast.expr) -> tuple[str | None, str | None]:
    """返回 (根名, 末段名)：`logger.exception` → ("logger", "exception")。"""
    if isinstance(func, ast.Name):
        return None, func.id
    if isinstance(func, ast.Attribute):
        root: ast.expr = func
        parts: list[str] = []
        while isinstance(root, ast.Attribute):
            parts.append(root.attr)
            root = root.value
        if isinstance(root, ast.Name):
            return root.id, parts[-1]
    return None, None


def scan_exception_text_sites() -> set[tuple[str, int]]:
    """扫项目与公共包下所有非测试 py，返回"捕获的异常文本进了用户消息"的站点。"""
    found: set[tuple[str, int]] = set()
    roots = (
        REPO_ROOT / "apps",
        REPO_ROOT / "packages" / "platform-core" / "platform_core",
    )
    for base in roots:
        if not base.exists():
            continue
        for path in sorted(base.rglob("*.py")):
            rel = path.relative_to(REPO_ROOT).as_posix()
            if "tests" in path.relative_to(base).parts:
                continue
            tree = ast.parse(path.read_text(encoding="utf-8"))
            for node in ast.walk(tree):
                if not isinstance(node, ast.ExceptHandler) or node.name is None:
                    continue
                if _catches_only_validation(node):
                    continue
                binder = node.name
                for sub in ast.walk(node):
                    if not isinstance(sub, ast.Call):
                        continue
                    root, last = _call_root_name(sub.func)
                    if root in LOGGING_ROOTS:
                        continue
                    if last not in MESSAGE_CARRIERS:
                        continue
                    args = list(sub.args) + [kw.value for kw in sub.keywords]
                    if any(_refs_binder(arg, binder) for arg in args):
                        found.add((rel, sub.lineno))
    return found


class MessageHygieneTest(unittest.TestCase):
    def test_no_exception_text_reaches_user_messages(self):
        sites = scan_exception_text_sites()
        self.assertEqual(
            sites,
            set(),
            f"异常原文进了用户可见消息，改为 logger.exception 记原文 + 自撰可操作句：{sorted(sites)}",
        )

    def test_guard_itself_can_fail(self):
        """守卫必须能红：喂一段"位置参数带异常文本"的样本，它必须扫出来。

        不能红的守卫等于没有守卫——上游那版只查 `msg=` 关键字，正是这种半瞎守卫。
        """
        sample = """
from platform_core.core.errors.exceptions import BusinessException
from platform_core.core.errors.codes import Errcode


def f(request):
    try:
        do()
    except Exception as e:
        raise BusinessException(Errcode.FAIL, f"操作失败: {str(e)}")


def g(request):
    try:
        do()
    except Exception as e:
        logger.exception("带原文进日志是被允许的: %s", e)
"""
        tree = ast.parse(sample)
        hits = 0
        for node in ast.walk(tree):
            if not isinstance(node, ast.ExceptHandler) or node.name is None:
                continue
            for sub in ast.walk(node):
                if not isinstance(sub, ast.Call):
                    continue
                root, last = _call_root_name(sub.func)
                if root in LOGGING_ROOTS or last not in MESSAGE_CARRIERS:
                    continue
                if any(_refs_binder(a, node.name) for a in sub.args):
                    hits += 1
        self.assertEqual(hits, 1, "位置参数形态的泄漏必须被扫出，且日志调用不得计入")


class MessageHygieneBehaviorTest(ApiTestCase):
    """行为证明臂：结构守卫挡不住"换一种写法把原文弄上屏"，这里真跑一条臂。

    选注销失败这条：它把库的异常原文（可能是驱动报错/连接串）转成用户可见消息的路径最短，
    而且这条臂此前还踩过"模块没有 logger"的坑——结构扫查看不出来，只有真跑才会炸。
    """

    def test_logout_failure_keeps_raw_text_off_screen(self):
        marker = "MARKER-psycopg-connection-string"
        user = UserFactory()
        client = self.auth_client(user)

        refresh = RefreshToken.for_user(user)
        jti = refresh.payload["jti"]
        OutstandingToken.objects.get_or_create(
            user=user,
            jti=jti,
            defaults={"token": str(refresh), "expires_at": timezone.now() + timedelta(days=7)},
        )
        Device.objects.create(user=user, device_identifier="hygiene-dev", token_jti=jti)

        with (
            mock.patch.object(
                BlacklistedToken.objects, "get_or_create", side_effect=TokenError(marker)
            ),
            self.assertLogs("platform_core.auth_module.services", level="WARNING") as captured,
        ):
            resp = client.delete("/api/auth/logout", HTTP_X_DEVICE_IDENTIFIER="hygiene-dev")

        message = resp.data.get("message") or ""
        self.assertNotIn(marker, message, f"异常原文上了屏：{message!r}")
        self.assertTrue(
            any(marker in line for line in captured.output),
            "原文必须留在日志里，否则排障无从下手",
        )


if __name__ == "__main__":
    unittest.main()
