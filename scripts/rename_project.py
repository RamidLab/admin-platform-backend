"""项目改名脚本 —— 把模板占位符一次性替换成你自己的项目名。

模板用中性占位命名（service-backend / service_admin / "Service Backend" /
"Service Admin" / service-platform / service.request）。本脚本遍历仓库内的文本文件
做内容替换，改完即可作为自己的项目继续开发。

用法:
    uv run python scripts/rename_project.py my_app                    # 预览（默认 dry-run）
    uv run python scripts/rename_project.py my_app --write            # 真正写入
    uv run python scripts/rename_project.py my_app --write \\
        --project my-platform --display "My Platform"                 # 分别指定各形态

参数:
    NEW_PACKAGE_NAME  必需。Python 标识符形式的项目名（如 my_app），用于
                      KEY_PREFIX / Celery 应用名 / 日志器名 / 数据库名等下划线场景
    --project         连字符形式的项目名（发行包名），默认 = 包名中 _ 转 -
    --display         人读显示名（API 文档标题等），默认 = 包名 Title Case
    --write           真正写文件；不加这个参数只打印计划
    --dry-run         显式声明只看计划（默认行为，可与 --write 互斥）

注意:
    - uv.lock 不参与替换：改完跑 `uv sync` 重新生成
    - 只改字符串，不改目录名（apps / config / utils 三个顶层包名保持稳定）
    - 改完跑一次 `uv run python manage.py test apps` 确认没改坏
"""

from __future__ import annotations

import argparse
import re
import sys
from pathlib import Path

PROJECT_ROOT = Path(__file__).resolve().parent.parent

SKIP_DIRS = {
    ".git",
    ".venv",
    "__pycache__",
    ".mypy_cache",
    ".pytest_cache",
    ".ruff_cache",
    ".idea",
    ".vscode",
    ".mimocode",
    "dist",
    "logs",
    "backups",
    "node_modules",
    "htmlcov",
}
# 不参与内容替换的文件：锁文件（重新生成）、二进制/数据文件、本脚本自身
SKIP_FILES = {"uv.lock", ".prefab_compat_version", "rename_project.py"}
SKIP_SUFFIXES = {
    ".sqlite3",
    ".png",
    ".jpg",
    ".jpeg",
    ".gif",
    ".ico",
    ".woff",
    ".woff2",
    ".zip",
    ".pdf",
}

IDENT_RE = re.compile(r"^[a-z_][a-z0-9_]*$")


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(description="替换模板占位名为项目自己的名字")
    parser.add_argument("new_package_name", help="Python 标识符形式的项目名，如 my_app")
    parser.add_argument("--project", help="连字符形式的项目名（发行包名），默认由包名推导")
    parser.add_argument("--display", help='人读显示名，如 "My Platform"，默认由包名 Title Case')
    parser.add_argument("--write", action="store_true", help="真正写入文件（缺省只打印计划）")
    parser.add_argument("--dry-run", action="store_true", help="只打印计划（默认行为）")
    args = parser.parse_args()

    if args.write and args.dry_run:
        parser.error("--write 与 --dry-run 互斥")
    if not IDENT_RE.match(args.new_package_name):
        parser.error(f"包名须为合法 Python 标识符（小写字母/数字/下划线）：{args.new_package_name}")
    return args


def build_replacements(args: argparse.Namespace) -> list[tuple[str, str]]:
    """按"长 token 优先"返回替换对，避免子串被短规则先吃掉。"""
    pkg = args.new_package_name
    project = args.project or pkg.replace("_", "-")
    display = args.display or pkg.replace("_", " ").title()
    if not re.match(r"^[a-z0-9][a-z0-9-]*$", project):
        raise SystemExit(f"--project 只能是大小写字母、数字与连字符：{project}")

    return [
        (old, new)
        for old, new in [
            ("service-backend", project),
            ("service-admin", project),
            ("service-platform", project),
            ("service_admin", pkg),
            ("Service Backend", display),
            ("Service Admin", display),
            ("service.request", f"{pkg}.request"),
            ("service.audit", f"{pkg}.audit"),
        ]
        if old != new
    ]


def iter_text_files():
    for path in sorted(PROJECT_ROOT.rglob("*")):
        if not path.is_file():
            continue
        if any(part in SKIP_DIRS for part in path.relative_to(PROJECT_ROOT).parts):
            continue
        if path.name in SKIP_FILES or path.suffix in SKIP_SUFFIXES:
            continue
        yield path


def main() -> int:
    args = parse_args()
    replacements = build_replacements(args)
    if not replacements:
        print("新名字与模板占位名一致，无需替换。")
        return 0

    print("替换规则：")
    for old, new in replacements:
        print(f"  {old}  →  {new}")
    print(f"\n模式：{'写入' if args.write else '预览（加 --write 才真正修改）'}\n")

    total_hits = 0
    touched: list[Path] = []
    for path in iter_text_files():
        try:
            text = path.read_text(encoding="utf-8")
        except UnicodeDecodeError, OSError:
            continue  # 非文本文件跳过
        new_text, hits = text, 0
        for old, new in replacements:
            new_text, n = re.subn(re.escape(old), new, new_text)
            hits += n
        if hits:
            total_hits += hits
            touched.append(path)
            print(f"  {path.relative_to(PROJECT_ROOT)}: {hits} 处")
            if args.write:
                # newline="" 保留原有 CRLF/LF 混排，避免整文件换行符被改写
                path.write_text(new_text, encoding="utf-8", newline="")

    print(f"\n影响 {len(touched)} 个文件、{total_hits} 处替换。")
    if not args.write:
        print("以上为预览，未写入。确认无误后加 --write 执行。")
        return 0

    print("\n后续步骤：")
    print("  uv sync                              # 重新生成 uv.lock 并装包")
    print("  uv run python manage.py test apps    # 确认没改坏")
    print("  rg -n 'service_admin|service-backend' .   # 自查残留（应为空）")
    return 0


if __name__ == "__main__":
    sys.exit(main())
