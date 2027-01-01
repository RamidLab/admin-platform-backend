#!/usr/bin/env python3
"""Generate per-tool AI entry files and skill directories from .ai/.

Sources:
    .ai/baseline/skills/<name>/     generic skills
    .ai/project/skills/<name>/      project skills (overrides same-name baseline skill)

Targets (relative to project root):
    CLAUDE.md                       Claude Code entry -> @AGENTS.md
    .claude/skills/<name>/          Claude Code skills
    .workbuddy/skills/<name>/       WorkBuddy project skills
    .cursor/rules/ai-assets.mdc     Cursor rule pointing at AGENTS.md and .ai/
    .github/copilot-instructions.md Copilot pointer

Usage:
    python .ai/baseline/adapters/sync_adapters.py [--root <project-root>] [--check]
"""
from __future__ import annotations

import argparse
import shutil
import sys
from pathlib import Path

LOAD_ORDER_NOTE = (
    "读取顺序：根 AGENTS.md（入口与硬约束）→ .ai/project/（项目层）→ .ai/baseline/（通用基线）→ "
    ".ai/local/preferences.md（个人本地层，若存在）。个人偏好仅可改变个人习惯，不得覆盖硬约束与验证门禁。若 `.ai/local/preferences.md` 不存在或为空，先执行 `.ai/baseline/skills/ai-init/SKILL.md` 的轻量流程，再继续当前任务。"
)

CLAUDE_MD = """<!-- 生成文件：由 .ai/baseline/adapters/sync_adapters.py 维护，请修改 AGENTS.md 与 .ai/ -->
@AGENTS.md

""" + LOAD_ORDER_NOTE + "\n"

CURSOR_RULE = """---
description: 项目 AI 协作入口与规则
alwaysApply: true
---
项目入口为根目录 `AGENTS.md`；流程技能位于 `.ai/baseline/skills/` 与 `.ai/project/skills/`；规则位于 `.ai/baseline/rules/`。
""" + LOAD_ORDER_NOTE + """
执行任务前先阅读 `AGENTS.md` 的硬约束与任务路由，按对应技能步骤执行并运行门禁命令。
"""

COPILOT_INSTRUCTIONS = """<!-- 生成文件：由 .ai/baseline/adapters/sync_adapters.py 维护 -->
请以根目录 `AGENTS.md` 为项目入口；规范与技能位于 `.ai/`。
""" + LOAD_ORDER_NOTE + "\n"


def collect_skills(root: Path) -> dict[str, Path]:
    skills: dict[str, Path] = {}
    for layer in ("baseline", "project"):
        base = root / ".ai" / layer / "skills"
        if not base.exists():
            continue
        for d in sorted(base.iterdir()):
            if d.is_dir() and (d / "SKILL.md").exists():
                skills[d.name] = d  # project overrides baseline with same name
    return skills


def copy_skill(src: Path, dst: Path) -> None:
    if dst.exists():
        shutil.rmtree(dst)
    shutil.copytree(src, dst)


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--root", default=None)
    ap.add_argument("--check", action="store_true", help="只列出将要执行的动作")
    args = ap.parse_args()
    script = Path(__file__).resolve()
    root = Path(args.root).resolve() if args.root else script.parents[3]

    skills = collect_skills(root)
    if not skills:
        print("[warn] 未发现任何技能（.ai/baseline/skills 或 .ai/project/skills）")

    targets = [root / ".claude" / "skills", root / ".workbuddy" / "skills"]
    files = {
        root / "CLAUDE.md": CLAUDE_MD,
        root / ".cursor" / "rules" / "ai-assets.mdc": CURSOR_RULE,
        root / ".github" / "copilot-instructions.md": COPILOT_INSTRUCTIONS,
    }

    if args.check:
        print("skills:", ", ".join(skills.keys()) or "(none)")
        for t in targets:
            print("sync ->", t.relative_to(root).as_posix())
        for f in files:
            print("write ->", f.relative_to(root).as_posix())
        tpl_src = root / ".ai" / "baseline" / "templates" / "github"
        if tpl_src.exists():
            for src in sorted(tpl_src.rglob("*")):
                if src.is_file():
                    print("copy  ->", ".github/" + src.relative_to(tpl_src).as_posix())
        return 0

    for t in targets:
        t.mkdir(parents=True, exist_ok=True)
        for name, src in skills.items():
            copy_skill(src, t / name)
    for path, content in files.items():
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(content, encoding="utf-8")

    # copy repository platform templates (.github/ISSUE_TEMPLATE, PULL_REQUEST_TEMPLATE.md)
    tpl_src = root / ".ai" / "baseline" / "templates" / "github"
    copied = 0
    if tpl_src.exists():
        for src in sorted(tpl_src.rglob("*")):
            if src.is_file():
                dst = root / ".github" / src.relative_to(tpl_src)
                dst.parent.mkdir(parents=True, exist_ok=True)
                shutil.copyfile(src, dst)
                copied += 1

    # personal local layer: ensure .ai/local/preferences.md exists and .gitignore ignores it
    local_dir = root / ".ai" / "local"
    local_dir.mkdir(parents=True, exist_ok=True)
    prefs = local_dir / "preferences.md"
    if not prefs.exists():
        tpl = root / ".ai" / "baseline" / "templates" / "local" / "preferences.md"
        if tpl.exists():
            shutil.copyfile(tpl, prefs)
    task_note = local_dir / "current-task.md"
    if not task_note.exists():
        tpl_task = root / ".ai" / "baseline" / "templates" / "local" / "current-task.md"
        if tpl_task.exists():
            shutil.copyfile(tpl_task, task_note)
    task_note = local_dir / "current-task.md"
    if not task_note.exists():
        tpl_task = root / ".ai" / "baseline" / "templates" / "local" / "current-task.md"
        if tpl_task.exists():
            shutil.copyfile(tpl_task, task_note)
    gi = root / ".gitignore"
    marker = ".ai/local/"
    if gi.exists():
        gi_text = gi.read_text(encoding="utf-8")
    else:
        gi_text = ""
    if ".ai/local" not in gi_text:
        gi.write_text(gi_text + ("" if not gi_text or gi_text.endswith("\n") else "\n") + marker + "\n", encoding="utf-8")

    print(f"synced {len(skills)} skill(s) to .claude/skills and .workbuddy/skills; wrote 3 entry files; copied {copied} template(s) to .github; ensured .ai/local/")
    return 0


if __name__ == "__main__":
    sys.exit(main())
