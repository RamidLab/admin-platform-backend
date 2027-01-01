#!/usr/bin/env python3
"""Validate .ai assets: frontmatter, links, sensitive content, baseline neutrality.

Usage:
    python .ai/baseline/scripts/check_assets.py [--root <project-root>] [--include-docs]

Exit code 0 when no errors; 1 otherwise.
"""
from __future__ import annotations

import argparse
import datetime as dt
import re
import subprocess
import sys
from pathlib import Path

REQUIRED_FIELDS = {"name", "description"}  # for SKILL.md
RULE_FIELDS = {"owner", "last_verified"}

SENSITIVE_PATTERNS = [
    (re.compile(r"(?i)\b[a-z]:\\\\?[^\s`'\"]+"), "Windows 绝对路径"),
    (re.compile(r"(?i)(?:^|[`\s(])(?:/(?:home|users|root)/)[^\s`'\"]+"), "Unix 绝对路径"),
    (re.compile(r"\b(?:192\.168|10\.\d{1,3}|172\.(?:1[6-9]|2\d|3[01]))\.\d{1,3}\.\d{1,3}\b"), "内网地址"),
    (re.compile(r"\b(?:ghp|gho|ghu|ghs|ghr)_[A-Za-z0-9]{20,}\b"), "GitHub 令牌"),
    (re.compile(r"\bglpat-[A-Za-z0-9_-]{16,}\b"), "GitLab 令牌"),
    (re.compile(r"-----BEGIN (?:RSA |EC |OPENSSH )?PRIVATE KEY-----"), "私钥"),
    (re.compile(r"(?i)\b(?:password|passwd|secret|api[_-]?key)\s*[:=]\s*['\"]?[A-Za-z0-9_\-]{8,}"), "疑似凭据赋值"),
]

def load_forbidden_words(root: Path) -> list[str]:
    """Project-specific words that must not leak into .ai/baseline.

    Optional file: <root>/.ai/project/forbidden-words.txt (one word per line, '#' comments allowed).
    """
    path = root / ".ai" / "project" / "forbidden-words.txt"
    if not path.exists():
        return []
    words = []
    for line in path.read_text(encoding="utf-8").splitlines():
        line = line.strip()
        if line and not line.startswith("#"):
            words.append(line)
    return words


LINK_RE = re.compile(r"\[[^\]]*\]\(([^)]+)\)")


def repo_root_from(script: Path) -> Path:
    return script.resolve().parents[3]


def parse_frontmatter(text: str) -> dict[str, str] | None:
    if not text.startswith("---"):
        return None
    end = text.find("\n---", 3)
    if end == -1:
        return None
    block = text[3:end].strip("\n")
    data: dict[str, str] = {}
    for line in block.splitlines():
        if ":" not in line:
            continue
        k, v = line.split(":", 1)
        data[k.strip()] = v.strip()
    return data


def check_age(value: str) -> str | None:
    try:
        d = dt.date.fromisoformat(value.strip().strip("'\""))
    except ValueError:
        return "last_verified 不是合法日期（YYYY-MM-DD）"
    if (dt.date.today() - d).days > 180:
        return f"last_verified 超过 180 天（{d.isoformat()}）"
    return None


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--root", default=None)
    ap.add_argument("--include-docs", action="store_true", help="同时校验 docs/ 的 frontmatter")
    args = ap.parse_args()

    script = Path(__file__).resolve()
    root = Path(args.root).resolve() if args.root else repo_root_from(script)
    ai_dir = root / ".ai"
    errors: list[str] = []
    warnings: list[str] = []
    forbidden_words = load_forbidden_words(root)

    # 0. personal local layer must never be tracked / must be ignored
    gi = root / ".gitignore"
    if gi.exists() and ".ai/local" not in gi.read_text(encoding="utf-8", errors="replace"):
        errors.append(".gitignore: 缺少 `.ai/local/` 忽略规则（个人本地层不得入库）")
    if (root / ".git").exists():
        try:
            tracked = subprocess.run(
                ["git", "-C", str(root), "ls-files", "--", ".ai/local"],
                capture_output=True, text=True, timeout=10,
            ).stdout.strip()
            if tracked:
                errors.append(".ai/local/: 个人本地层被 Git 跟踪，必须移出版本管理并加入 .gitignore")
        except Exception:  # noqa: BLE001 - git is optional
            pass

    if not ai_dir.exists():
        print(f"[error] 未找到 .ai 目录：{ai_dir}")
        return 1

    # 1. frontmatter checks
    files_to_check: list[Path] = []
    files_to_check += sorted((ai_dir / "baseline" / "rules").glob("*.md"))
    files_to_check += sorted((ai_dir / "baseline" / "skills").glob("*/SKILL.md"))
    files_to_check += sorted((ai_dir / "project" / "skills").glob("*/SKILL.md"))
    if args.include_docs and (root / "docs").exists():
        files_to_check += sorted((root / "docs").rglob("*.md"))

    for f in files_to_check:
        text = f.read_text(encoding="utf-8", errors="replace")
        fm = parse_frontmatter(text)
        rel = f.relative_to(root).as_posix()
        if fm is None:
            errors.append(f"{rel}: 缺少 frontmatter")
            continue
        if f.name == "SKILL.md":
            missing = REQUIRED_FIELDS - fm.keys()
            if missing:
                errors.append(f"{rel}: frontmatter 缺少 {sorted(missing)}")
        for field in RULE_FIELDS:
            if field in fm:
                if field == "last_verified":
                    msg = check_age(fm[field])
                    if msg:
                        warnings.append(f"{rel}: {msg}")
        if f.name != "SKILL.md" and f.parent.name == "rules" and not RULE_FIELDS <= fm.keys():
            errors.append(f"{rel}: 规则文件缺少 {sorted(RULE_FIELDS - fm.keys())}")

    # 2. scanned text files for sensitive patterns & baseline neutrality
    scan_files = [root / "AGENTS.md", root / "README.md"]
    scan_files += [p for p in ai_dir.rglob("*.md") if "index" not in p.parts]
    scan_files += [p for p in ai_dir.rglob("*.py")]
    for f in scan_files:
        if not f.exists():
            continue
        rel = f.relative_to(root).as_posix()
        text = f.read_text(encoding="utf-8", errors="replace")
        for lineno, line in enumerate(text.splitlines(), 1):
            for pat, label in SENSITIVE_PATTERNS:
                if pat.search(line):
                    errors.append(f"{rel}:{lineno}: 命中敏感模式[{label}] -> {line.strip()[:80]}")
        if rel.startswith(".ai/baseline/") and f.suffix != ".py":
            for word in forbidden_words:
                if word in text:
                    errors.append(f"{rel}: 基线中出现项目/团队专属词 `{word}`")

    # 3. markdown relative link check for .ai md files and root AGENTS
    link_files = [root / "AGENTS.md"] + [p for p in ai_dir.rglob("*.md") if "index" not in p.parts]
    for f in link_files:
        if not f.exists():
            continue
        rel = f.relative_to(root).as_posix()
        text = f.read_text(encoding="utf-8", errors="replace")
        for m in LINK_RE.finditer(text):
            target = m.group(1).split("#")[0].strip()
            if not target or "://" in target or target.startswith("mailto:"):
                continue
            if target.startswith("<") or "..." in target:
                continue
            resolved = (f.parent / target).resolve()
            if not resolved.exists():
                warnings.append(f"{rel}: 链接目标不存在 `{target}`")

    for w in warnings:
        print(f"[warn ] {w}")
    for e in errors:
        print(f"[error] {e}")
    print(f"\nchecked files: {len(files_to_check)}; errors: {len(errors)}; warnings: {len(warnings)}")
    return 1 if errors else 0


if __name__ == "__main__":
    sys.exit(main())
