#!/usr/bin/env python3
"""Self-test for the .ai collaboration assets.

Verifies, without external services:
    T1  check_assets.py passes on the workspace
    T2  sync_adapters.py is idempotent and produces all tool entry files
    T3  generated skills match baseline + project skill set
    T4  personal local layer exists, is ignored, and is not tracked
    T5  entry files contain the reading protocol and ai-init hint
    T6  build_index.py + docs-search MCP handshake and search on a fixture
    T7  db-readonly MCP guard rules and handshake
    T8  negative checks: forbidden word and sensitive pattern are rejected by check_assets.py
    T9  context anchor brief + Playwright toolkit are present and usable

Usage:
    python .ai/baseline/scripts/selftest.py [--root <project-root>]

Exit code 0 when all tests pass.
"""
from __future__ import annotations

import argparse
import hashlib
import json
import os
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

PASS = "[PASS]"
FAIL = "[FAIL]"
RESULTS: list[tuple[str, bool, str]] = []


def record(name: str, ok: bool, detail: str = "") -> None:
    RESULTS.append((name, ok, detail))
    print(f"{PASS if ok else FAIL} {name}" + (f" — {detail}" if detail and not ok else ""))


def run_py(script: Path, *args: str, input_text: str | None = None, cwd: Path | None = None) -> subprocess.CompletedProcess:
    env = dict(os.environ)
    env["PYTHONIOENCODING"] = "utf-8"
    return subprocess.run(
        [sys.executable, str(script), *args],
        input=input_text, capture_output=True, text=True, encoding="utf-8", errors="replace",
        env=env, cwd=str(cwd) if cwd else None, timeout=120,
    )


def dir_hash(path: Path) -> str:
    h = hashlib.sha256()
    for f in sorted(p for p in path.rglob("*") if p.is_file()):
        h.update(f.relative_to(path).as_posix().encode())
        h.update(f.read_bytes())
    return h.hexdigest()


def collect_skills(root: Path) -> set[str]:
    names: set[str] = set()
    for layer in ("baseline", "project"):
        base = root / ".ai" / layer / "skills"
        if base.exists():
            for d in base.iterdir():
                if d.is_dir() and (d / "SKILL.md").exists():
                    names.add(d.name)
    return names


def t1_assets_check(root: Path, base: Path) -> None:
    r = run_py(base / "scripts" / "check_assets.py", "--root", str(root))
    record("T1 check_assets passes", r.returncode == 0, (r.stdout + r.stderr).strip()[-300:])


def t2_adapter_idempotent(root: Path, base: Path) -> None:
    targets = [root / "CLAUDE.md", root / ".cursor" / "rules" / "ai-assets.mdc",
               root / ".github" / "copilot-instructions.md", root / ".claude" / "skills", root / ".workbuddy" / "skills"]
    r1 = run_py(base / "adapters" / "sync_adapters.py", "--root", str(root))
    before = {str(t): (dir_hash(t) if t.is_dir() else hashlib.sha256(t.read_bytes()).hexdigest())
              for t in targets if t.exists()}
    r2 = run_py(base / "adapters" / "sync_adapters.py", "--root", str(root))
    after = {str(t): (dir_hash(t) if t.is_dir() else hashlib.sha256(t.read_bytes()).hexdigest())
             for t in targets if t.exists()}
    missing = [t.name for t in targets if not t.exists()]
    ok = r1.returncode == 0 and r2.returncode == 0 and before == after and not missing
    record("T2 adapter idempotent & entries exist", ok, f"missing={missing}")


def t3_skill_sync(root: Path, base: Path) -> None:
    src = collect_skills(root)
    ok = bool(src)
    for target in (root / ".claude" / "skills", root / ".workbuddy" / "skills"):
        got = {p.name for p in target.iterdir() if p.is_dir()} if target.exists() else set()
        if got != src:
            ok = False
    tpl_ok = all((root / ".github" / p).exists() for p in
                 ("PULL_REQUEST_TEMPLATE.md", "ISSUE_TEMPLATE/bug_report.md", "ISSUE_TEMPLATE/feature_request.md"))
    record("T3 skills & templates synced", ok and tpl_ok, f"skills={sorted(src)} templates={tpl_ok}")


def t4_local_layer(root: Path, base: Path) -> None:
    prefs = root / ".ai" / "local" / "preferences.md"
    if not prefs.exists():
        run_py(base / "adapters" / "sync_adapters.py", "--root", str(root))
    exists = prefs.exists()
    gi = root / ".gitignore"
    gi_ok = gi.exists() and ".ai/local" in gi.read_text(encoding="utf-8", errors="replace")
    tracked = ""
    if (root / ".git").exists():
        p = subprocess.run(["git", "-C", str(root), "ls-files", "--", ".ai/local"], capture_output=True, text=True)
        tracked = p.stdout.strip()
    record("T4 local layer exists, ignored, untracked", exists and gi_ok and not tracked,
           f"exists={exists} gitignore_ok={gi_ok} tracked={tracked!r}")


def t5_protocol_text(root: Path, base: Path) -> None:
    files = [root / "AGENTS.md", root / "CLAUDE.md", root / ".cursor" / "rules" / "ai-assets.mdc",
             root / ".github" / "copilot-instructions.md"]
    ok = True
    for f in files:
        text = f.read_text(encoding="utf-8", errors="replace") if f.exists() else ""
        if "读取顺序" not in text or "ai-init" not in text:
            ok = False
    record("T5 entry files carry reading protocol + ai-init hint", ok, "")


def t6_index_and_docs_mcp(root: Path, base: Path) -> None:
    tmp = Path(tempfile.mkdtemp(prefix="ai_selftest_"))
    try:
        (tmp / "docs").mkdir()
        (tmp / "docs" / "demo.md").write_text(
            "---\nid: demo\ntitle: 自测文档\nowner: test\nstatus: active\nlast_verified: 2026-12-31\n"
            "tags: [selftest, docs]\nsummary: 自测索引。\n---\n\n## 一、检索\n\n关键词 向量库 预留 字段 测试。\n",
            encoding="utf-8",
        )
        rb = run_py(base / "scripts" / "build_index.py", "--root", str(tmp), "--docs", "docs")
        idx = tmp / ".ai" / "index" / "chunks.jsonl"
        ok = rb.returncode == 0 and idx.exists()
        detail = ""
        if ok:
            lines = [
                json.dumps({"jsonrpc": "2.0", "id": 1, "method": "initialize", "params": {}}),
                json.dumps({"jsonrpc": "2.0", "id": 2, "method": "tools/list"}),
                json.dumps({"jsonrpc": "2.0", "id": 3, "method": "tools/call",
                            "params": {"name": "search_docs", "arguments": {"query": "向量库 检索"}}}),
            ]
            rm = run_py(base / "mcp" / "docs-search" / "server.py", "--index", str(idx), input_text="\n".join(lines) + "\n")
            outputs = [json.loads(l) for l in rm.stdout.splitlines() if l.strip()]
            init_ok = outputs and outputs[0].get("result", {}).get("protocolVersion")
            tools = outputs[1]["result"]["tools"] if len(outputs) > 1 else []
            call_text = outputs[2]["result"]["content"][0]["text"] if len(outputs) > 2 else ""
            ok = bool(init_ok) and any(t["name"] == "search_docs" for t in tools) and "docs/demo.md" in call_text
            detail = f"init={bool(init_ok)} tools={len(tools)}"
        record("T6 build_index + docs-search MCP", ok, detail)
    finally:
        shutil.rmtree(tmp, ignore_errors=True)


def t7_db_readonly_mcp(base: Path) -> None:
    srv = base / "mcp" / "db-readonly" / "server.py"
    expected = {
        "SELECT 1": ("ok", "LIMIT 50"),
        "UPDATE t SET a=1": ("rejected", "只允许"),
        "SELECT 1; DROP TABLE x": ("rejected", "仅允许单条"),
        "EXPLAIN ANALYZE SELECT 1": ("rejected", "禁止"),
        "WITH a AS (SELECT 1) SELECT * FROM a": ("ok", "LIMIT 50"),
        "SHOW search_path": ("ok", "SHOW search_path"),
    }
    ok = True
    detail = ""
    for sql, (kind, needle) in expected.items():
        r = run_py(srv, "--check-guard", sql)
        out = (r.stdout or "").strip()
        good = (needle in out) if kind == "ok" else (out.startswith("rejected") and needle in out)
        if not good:
            ok = False
            detail = f"sql={sql!r} out={out!r}"
    lines = [
        json.dumps({"jsonrpc": "2.0", "id": 1, "method": "initialize", "params": {}}),
        json.dumps({"jsonrpc": "2.0", "id": 2, "method": "tools/list"}),
    ]
    r = run_py(srv, input_text="\n".join(lines) + "\n")
    try:
        outs = [json.loads(l) for l in r.stdout.splitlines() if l.strip()]
        ok = ok and len(outs) == 2 and outs[0]["result"]["protocolVersion"] and len(outs[1]["result"]["tools"]) == 3
    except Exception as exc:  # noqa: BLE001
        ok = False
        detail = f"handshake parse error: {exc}"
    record("T7 db-readonly guard + handshake", ok, detail)


def t8_negative_checks(root: Path) -> None:
    tmp = Path(tempfile.mkdtemp(prefix="ai_selftest_neg_"))
    try:
        shutil.copytree(root / ".ai", tmp / ".ai", ignore=shutil.ignore_patterns("local", "index"))
        shutil.copyfile(root / "AGENTS.md", tmp / "AGENTS.md")
        if (root / ".gitignore").exists():
            shutil.copyfile(root / ".gitignore", tmp / ".gitignore")
        check = tmp / ".ai" / "baseline" / "scripts" / "check_assets.py"
        # baseline should be clean first
        r0 = run_py(check, "--root", str(tmp))
        clean = r0.returncode == 0
        # inject forbidden word into baseline rule
        rule = tmp / ".ai" / "baseline" / "rules" / "code-review.md"
        forbidden_file = root / ".ai" / "project" / "forbidden-words.txt"
        words = (
            [
                line.strip()
                for line in forbidden_file.read_text(encoding="utf-8").splitlines()
                if line.strip() and not line.strip().startswith("#")
            ]
            if forbidden_file.exists()
            else []
        )
        probe = words[0] if words else "example-project"
        if not words:
            forbidden_file.parent.mkdir(parents=True, exist_ok=True)
            forbidden_file.write_text("example-project\n", encoding="utf-8")
        rule.write_text(rule.read_text(encoding="utf-8") + f"\n{probe}\n", encoding="utf-8")
        r1 = run_py(check, "--root", str(tmp))
        # sensitive pattern into root AGENTS.md
        ag = tmp / "AGENTS.md"
        bad_ip = "192." + "168.1.10"
        ag.write_text(ag.read_text(encoding="utf-8") + f"\nhttp://{bad_ip}:8000\n", encoding="utf-8")
        r2 = run_py(check, "--root", str(tmp))
        ok = clean and r1.returncode != 0 and r2.returncode != 0
        detail = f"clean={clean} forbidden_rc={r1.returncode} sensitive_rc={r2.returncode}"
        record("T8 negative checks (forbidden word / sensitive pattern)", ok, detail)
    finally:
        shutil.rmtree(tmp, ignore_errors=True)


def t9_context_and_toolkit(root: Path, base: Path) -> None:
    brief = base / "scripts" / "context_brief.py"
    toolkit = base / "tools" / "playwright" / "session.mjs"
    example = base / "templates" / "local" / "playwright.config.example.json"
    task_tpl = base / "templates" / "local" / "current-task.md"
    r = run_py(brief, "--root", str(root))
    out = r.stdout or ""
    ok = (
        r.returncode == 0
        and "读取协议" in out
        and "硬约束" in out
        and "个人偏好" in out
        and "当前任务检查点" in out
        and toolkit.exists()
        and example.exists()
        and task_tpl.exists()
    )
    record(
        "T9 context brief + Playwright toolkit",
        ok,
        f"rc={r.returncode} toolkit={toolkit.exists()} example={example.exists()} lines={len(out.splitlines())}",
    )


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--root", default=None)
    args = ap.parse_args()
    script = Path(__file__).resolve()
    root = Path(args.root).resolve() if args.root else script.parents[3]
    base = root / ".ai" / "baseline"
    print(f"selftest root: {root}\n")
    t1_assets_check(root, base)
    t2_adapter_idempotent(root, base)
    t3_skill_sync(root, base)
    t4_local_layer(root, base)
    t5_protocol_text(root, base)
    t6_index_and_docs_mcp(root, base)
    t7_db_readonly_mcp(base)
    t8_negative_checks(root)
    t9_context_and_toolkit(root, base)
    failed = [n for n, ok, _ in RESULTS if not ok]
    print(f"\nsummary: {len(RESULTS) - len(failed)}/{len(RESULTS)} passed")
    return 1 if failed else 0


if __name__ == "__main__":
    sys.exit(main())
