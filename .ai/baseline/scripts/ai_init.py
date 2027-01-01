#!/usr/bin/env python3
"""Initialize the AI collaboration environment for a workspace.

Steps:
    1. run sync_adapters.py  (tool entry files, skills, .github templates, .ai/local scaffolding)
    2. run check_assets.py   (frontmatter, links, sensitive content, local layer untracked)
    3. report personal preference file state

Usage:
    python .ai/baseline/scripts/ai_init.py [--root <project-root>]
"""
from __future__ import annotations

import argparse
import subprocess
import sys
from pathlib import Path


def run(script: Path, root: Path) -> int:
    print(f"$ python {script.name}")
    proc = subprocess.run([sys.executable, str(script), "--root", str(root)])
    return proc.returncode


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--root", default=None)
    args = ap.parse_args()
    script = Path(__file__).resolve()
    root = Path(args.root).resolve() if args.root else script.parents[3]
    base = root / ".ai" / "baseline"

    rc_sync = run(base / "adapters" / "sync_adapters.py", root)
    rc_check = run(base / "scripts" / "check_assets.py", root)

    prefs = root / ".ai" / "local" / "preferences.md"
    print("\n== init summary ==")
    print(f"root: {root}")
    print(f"sync_adapters exit: {rc_sync}; check_assets exit: {rc_check}")
    if prefs.exists():
        text = prefs.read_text(encoding="utf-8")
        lines = [l.strip() for l in text.splitlines()]
        sections = [l for l in lines if l.startswith("## ")]
        filled = []
        for l in lines:
            if l.startswith("- ") and ":" in l and l.split(":", 1)[1].strip():
                filled.append(l)
        print(f"preferences: {prefs.relative_to(root).as_posix()} (sections={len(sections)}, filled_items={len(filled)})")
        if not filled:
            print("next: 运行标准初始化（向用户询问偏好并写入 preferences.md），或用户说“记住……”时逐条记录")
    else:
        print("preferences: 缺失（请检查 .ai/local 是否可写）")
    return rc_sync or rc_check


if __name__ == "__main__":
    sys.exit(main())
