#!/usr/bin/env python3
"""Print a compact context anchor for long or compacted sessions.

Reads only local files: root AGENTS.md (entry + hard constraints), project layer files,
personal preferences and the task checkpoint. Output is bounded so it is cheap to re-read
when the conversation is compacted or a task is resumed in a new session.

Usage:
    python .ai/baseline/scripts/context_brief.py [--root <project-root>] [--max-lines 140]
"""
from __future__ import annotations

import argparse
import sys
from pathlib import Path


def repo_root_from(script: Path) -> Path:
    return script.resolve().parents[3]


def read(path: Path) -> str:
    try:
        return path.read_text(encoding="utf-8", errors="replace")
    except FileNotFoundError:
        return ""


def extract_section(text: str, heading_prefix: str) -> list[str]:
    """Return lines under a level-2 heading that starts with heading_prefix."""
    lines = text.splitlines()
    out: list[str] = []
    inside = False
    for line in lines:
        if line.startswith("## "):
            inside = line[3:].strip().startswith(heading_prefix)
            continue
        if inside:
            out.append(line)
    while out and not out[0].strip():
        out.pop(0)
    while out and not out[-1].strip():
        out.pop()
    return out


def first_protocol_line(text: str) -> str:
    for line in text.splitlines():
        if "读取协议" in line or "读取顺序" in line:
            return line.strip()
    return ""


def filled_items(text: str) -> list[str]:
    items = []
    for raw in text.splitlines():
        line = raw.strip()
        if line.startswith("- ") and ":" in line.split("：", 1)[0] + ":":
            value = line.split("：", 1)[-1] if "：" in line else line.split(":", 1)[-1]
            if value.strip():
                items.append(line)
    return items


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--root", default=None)
    ap.add_argument("--max-lines", type=int, default=140)
    args = ap.parse_args()

    script = Path(__file__).resolve()
    root = Path(args.root).resolve() if args.root else repo_root_from(script)
    ai = root / ".ai"
    out: list[str] = []

    out.append("# 上下文锚点（context_brief）")
    out.append(f"root: {root.name}")
    out.append("")

    entry = read(root / "AGENTS.md")
    protocol = first_protocol_line(entry)
    out.append("## 读取协议")
    out.append(protocol or "（未在 AGENTS.md 找到读取协议）")
    out.append("")

    constraints = extract_section(entry, "3. 硬约束") or extract_section(entry, "硬约束")
    if constraints:
        out.append(f"## 硬约束（共 {sum(1 for x in constraints if x.strip() and x.strip()[0].isdigit())} 条）")
        out.extend(constraints)
        out.append("")

    route_lines = extract_section(entry, "4. 任务路由")
    if route_lines:
        out.append("## 任务路由（前 6 行，完整见 AGENTS.md）")
        out.extend([x for x in route_lines if x.strip()][:6])
        out.append("")

    out.append("## 项目层文件")
    project = ai / "project"
    if project.exists():
        for p in sorted(project.rglob("*")):
            if p.is_file() and p.suffix in {".md", ".txt"}:
                out.append(f"- {p.relative_to(root).as_posix()}")
    out.append("")

    prefs_path = ai / "local" / "preferences.md"
    out.append("## 个人偏好（.ai/local/preferences.md）")
    prefs = read(prefs_path)
    items = filled_items(prefs)
    if items:
        out.extend(items)
    elif prefs:
        out.append("（文件存在但未填写）")
    else:
        out.append("（未初始化；先按 ai-init 轻量流程创建）")
    out.append("")

    task_path = ai / "local" / "current-task.md"
    task = read(task_path)
    out.append("## 当前任务检查点（.ai/local/current-task.md）")
    if task.strip():
        task_lines = [l for l in task.splitlines()]
        # 去掉模板提示行与首行标题
        body = [
            l for l in task_lines
            if l.strip()
            and not l.lstrip().startswith(">")
            and l.strip() != "# 当前任务检查点（仅本地，不入库）"
        ]
        out.extend(body[:60])
    else:
        out.append("（无；任务里程碑或会话结束前按模板重写该文件）")
    out.append("")
    out.append("> 说明：以上为锚点摘要；动手前仍按任务路由读取对应规则与技能，事实以磁盘与查询结果为准。")

    if len(out) > args.max_lines:
        out = out[: args.max_lines]
        out.append(f"...（已截断至 {args.max_lines} 行）")
    text = "\n".join(out)
    sys.stdout.write(text + "\n")
    return 0


if __name__ == "__main__":
    sys.exit(main())
