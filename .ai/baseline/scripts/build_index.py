#!/usr/bin/env python3
"""Build the knowledge index and vector-ready chunk file from docs/.

Outputs under .ai/index/:
    docs-index.md    human readable index
    docs-index.json  document metadata, headings
    chunks.jsonl     one JSON per section chunk (embedding fields reserved)

Usage:
    python .ai/baseline/scripts/build_index.py [--root <project-root>] [--docs <docs-dir>]
    python .ai/baseline/scripts/build_index.py --query "关键词" [--top 5]
"""
from __future__ import annotations

import argparse
import hashlib
import json
import re
import sys
from datetime import datetime, timezone
from pathlib import Path

HEADING_RE = re.compile(r"^(#{1,4})\s+(.*)$", re.M)
FM_RE = re.compile(r"^---\n(.*?)\n---\n", re.S)


def parse_frontmatter(text: str) -> tuple[dict, str]:
    m = FM_RE.match(text)
    if not m:
        return {}, text
    data: dict = {}
    for line in m.group(1).splitlines():
        if ":" not in line:
            continue
        k, v = line.split(":", 1)
        k, v = k.strip(), v.strip()
        if v.startswith("[") and v.endswith("]"):
            data[k] = [x.strip().strip("'\"") for x in v[1:-1].split(",") if x.strip()]
        else:
            data[k] = v.strip("'\"")
    return data, text[m.end():]


def split_sections(body: str) -> list[tuple[str, str]]:
    """Return [(heading_path, text)] split at headings level 2-4."""
    sections: list[tuple[str, str]] = []
    matches = list(HEADING_RE.finditer(body))
    if not matches:
        return [("", body.strip())]
    # header path tracking by level
    stack: list[tuple[int, str]] = []
    for i, m in enumerate(matches):
        level, title = len(m.group(1)), m.group(2).strip()
        while stack and stack[-1][0] >= level:
            stack.pop()
        stack.append((level, title))
        start = m.end()
        end = matches[i + 1].start() if i + 1 < len(matches) else len(body)
        text = body[start:end].strip()
        if text:
            sections.append((" > ".join(t for _, t in stack), text))
    return sections


def build(root: Path, docs_dir: Path) -> int:
    out_dir = root / ".ai" / "index"
    out_dir.mkdir(parents=True, exist_ok=True)
    if not docs_dir.exists():
        print(f"[warn] docs 目录不存在，跳过：{docs_dir}")
        return 0

    docs = []
    chunks = []
    for f in sorted(docs_dir.rglob("*.md")):
        rel_parts = f.relative_to(docs_dir).parts
        if any(part.startswith(".") for part in rel_parts):
            continue  # skip hidden/tool-internal directories (e.g. .superpowers, .git)
        rel = f.relative_to(root).as_posix()
        raw = f.read_text(encoding="utf-8", errors="replace")
        fm, body = parse_frontmatter(raw)
        headings = [m.group(2).strip() for m in HEADING_RE.finditer(body)]
        updated = datetime.fromtimestamp(f.stat().st_mtime, timezone.utc).strftime("%Y-%m-%d")
        doc = {
            "id": fm.get("id") or rel.replace("/", "-").removesuffix(".md"),
            "path": rel,
            "title": fm.get("title") or (headings[0] if headings else f.stem),
            "owner": fm.get("owner", ""),
            "status": fm.get("status", "active"),
            "last_verified": fm.get("last_verified", ""),
            "tags": fm.get("tags", []) if isinstance(fm.get("tags", []), list) else [fm.get("tags")],
            "summary": fm.get("summary", ""),
            "headings": headings,
            "updated_at": updated,
        }
        docs.append(doc)
        for section, text in split_sections(body):
            digest = hashlib.sha1(f"{rel}|{section}|{text}".encode("utf-8")).hexdigest()[:16]
            chunks.append({
                "chunk_id": f"{doc['id']}#{digest}",
                "doc_id": doc["id"],
                "path": rel,
                "title": doc["title"],
                "section": section,
                "text": text,
                "content_hash": hashlib.sha256(text.encode("utf-8")).hexdigest(),
                "updated_at": updated,
                "status": doc["status"],
                "tags": doc["tags"],
                # vector-ready fields: fill after embedding model is chosen
                "embedding_model": None,
                "embedding": None,
            })

    (out_dir / "docs-index.json").write_text(
        json.dumps({"generated_at": datetime.now(timezone.utc).isoformat(timespec="seconds"),
                    "docs_dir": docs_dir.relative_to(root).as_posix(),
                    "document_count": len(docs), "chunk_count": len(chunks),
                    "documents": docs}, ensure_ascii=False, indent=2),
        encoding="utf-8",
    )
    with (out_dir / "chunks.jsonl").open("w", encoding="utf-8") as fh:
        for c in chunks:
            fh.write(json.dumps(c, ensure_ascii=False) + "\n")

    lines = ["# 文档索引", "",
             f"生成时间：{datetime.now(timezone.utc).strftime('%Y-%m-%d %H:%M UTC')}；文档 {len(docs)} 篇；分块 {len(chunks)} 个。", "",
             "| 文档 | 摘要 | 状态 | 最后确认 | 标签 |", "|---|---|---|---|---|"]
    for d in docs:
        tags = ", ".join(d["tags"]) if d["tags"] else ""
        summary = d["summary"].replace("|", "/")
        lines.append(f"| `{d['path']}` | {summary} | {d['status']} | {d['last_verified']} | {tags} |")
    (out_dir / "docs-index.md").write_text("\n".join(lines) + "\n", encoding="utf-8")

    print(f"indexed docs={len(docs)} chunks={len(chunks)} -> {out_dir}")
    return 0


def query(root: Path, q: str, top: int) -> int:
    path = root / ".ai" / "index" / "chunks.jsonl"
    if not path.exists():
        print("索引不存在，请先运行 build_index.py")
        return 1
    terms = [t.lower() for t in q.split() if t.strip()]
    scored = []
    for line in path.read_text(encoding="utf-8").splitlines():
        c = json.loads(line)
        hay = " ".join([c.get("title", ""), c.get("section", ""), " ".join(c.get("tags", [])), c.get("text", "")]).lower()
        score = sum(hay.count(t) for t in terms)
        if score:
            scored.append((score, c))
    scored.sort(key=lambda x: x[0], reverse=True)
    for score, c in scored[:top]:
        excerpt = c["text"].replace("\n", " ")[:120]
        print(f"{score:>3}  {c['path']}  [{c['section']}]\n     {excerpt}")
    if not scored:
        print("无匹配结果")
    return 0


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--root", default=None)
    ap.add_argument("--docs", default="docs")
    ap.add_argument("--query", default=None)
    ap.add_argument("--top", type=int, default=5)
    args = ap.parse_args()
    script = Path(__file__).resolve()
    root = Path(args.root).resolve() if args.root else script.parents[3]
    if args.query:
        return query(root, args.query, args.top)
    return build(root, (root / args.docs).resolve())


if __name__ == "__main__":
    sys.exit(main())
