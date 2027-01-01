#!/usr/bin/env python3
"""Read-only PostgreSQL probe MCP server (stdio, newline-delimited JSON-RPC 2.0).

Purpose: let an AI assistant verify schema facts (tables, columns, indexes) and run
read-only queries in a **development / test** database, without copying data by hand.

Safety rules:
    * Connection comes from env DEV_DB_DSN; never hardcoded.
    * The connection is switched to read-only mode (PostgreSQL default_transaction_read_only).
    * Only a single statement starting with SELECT / WITH / SHOW / EXPLAIN is accepted.
    * Write/DDL keywords are rejected; statements run with a 5s timeout and a row limit.
    * Must NOT be pointed at production. Use a dedicated read-only account.

Dependency: psycopg (v3). Start via:
    uv run --with "psycopg[binary]" python .ai/baseline/mcp/db-readonly/server.py
"""
from __future__ import annotations

import argparse
import json
import os
import re
import sys

PROTOCOL_VERSION = "2024-11-05"
SERVER_INFO = {"name": "db-readonly", "version": "0.1.0"}

ALLOWED_FIRST = {"select", "with", "show", "explain"}
FORBIDDEN = re.compile(
    r"\b(insert|update|delete|merge|drop|alter|create|truncate|grant|revoke|copy|call|do|"
    r"vacuum|analyze|set|reset|lock|listen|notify|comment|reindex|cluster|refresh|"
    r"security\s+label|import|load)\b",
    re.I,
)
IDENT_RE = re.compile(r"^[A-Za-z_][A-Za-z0-9_]*$")

TOOLS = [
    {
        "name": "list_tables",
        "description": "列出指定 schema 下的表与视图（只读）。",
        "inputSchema": {
            "type": "object",
            "properties": {"schema": {"type": "string", "default": "public"}},
        },
    },
    {
        "name": "describe_table",
        "description": "查看表的列定义与索引（只读）。",
        "inputSchema": {
            "type": "object",
            "properties": {
                "schema": {"type": "string", "default": "public"},
                "table": {"type": "string"},
            },
            "required": ["table"],
        },
    },
    {
        "name": "query_readonly",
        "description": "执行单条只读 SQL（SELECT/WITH/SHOW/EXPLAIN），默认最多返回 50 行。",
        "inputSchema": {
            "type": "object",
            "properties": {
                "sql": {"type": "string"},
                "limit": {"type": "integer", "default": 50, "description": "1-200"},
            },
            "required": ["sql"],
        },
    },
]


def validate_ident(name: str, what: str) -> str:
    if not IDENT_RE.match(name or ""):
        raise ValueError(f"非法{what}：{name!r}")
    return name


def guard_sql(sql: str, limit: int) -> str:
    """Validate a read-only statement and wrap it with a LIMIT for SELECT/WITH."""
    if not sql or not sql.strip():
        raise ValueError("SQL 不能为空")
    stmt = sql.strip().rstrip(";").strip()
    if ";" in stmt:
        raise ValueError("仅允许单条语句")
    low = stmt.lower()
    first = re.match(r"\s*([a-z]+)", low)
    if not first or first.group(1) not in ALLOWED_FIRST:
        raise ValueError("只允许 SELECT / WITH / SHOW / EXPLAIN 开头的语句")
    if FORBIDDEN.search(stmt):
        raise ValueError("语句包含被禁止的关键字（写操作或 DDL）")
    if first.group(1) in ("select", "with"):
        return f"SELECT * FROM ({stmt}) AS _readonly_q LIMIT {limit}"
    return stmt


def connect():
    dsn = os.environ.get("DEV_DB_DSN")
    if not dsn:
        raise RuntimeError("缺少环境变量 DEV_DB_DSN（指向开发/测试库的只读账号）")
    try:
        import psycopg  # type: ignore
    except ImportError as exc:  # pragma: no cover
        raise RuntimeError('缺少 psycopg，请使用 uv run --with "psycopg[binary]" 启动') from exc
    conn = psycopg.connect(dsn)
    try:
        conn.read_only = True
        with conn.cursor() as cur:
            cur.execute("SET statement_timeout = 5000")
        conn.commit()
    except Exception:
        conn.close()
        raise
    return conn


def run_tool(name: str, args: dict) -> str:
    if name not in ("list_tables", "describe_table", "query_readonly"):
        raise ValueError(f"未知工具：{name}")
    args = args or {}
    if name == "query_readonly":
        sql = guard_sql(str(args.get("sql", "")), max(1, min(int(args.get("limit", 50) or 50), 200)))
    conn = connect()
    try:
        conn.read_only = True
        with conn.cursor() as cur:
            if name == "list_tables":
                schema = validate_ident(str(args.get("schema", "public")), "schema")
                cur.execute(
                    "SELECT table_name, table_type FROM information_schema.tables "
                    "WHERE table_schema = %s ORDER BY table_name", (schema,)
                )
                cols = [d.name for d in cur.description]
                rows = cur.fetchmany(500)
            elif name == "describe_table":
                schema = validate_ident(str(args.get("schema", "public")), "schema")
                table = validate_ident(str(args.get("table", "")), "table")
                cur.execute(
                    "SELECT column_name, data_type, is_nullable, column_default FROM information_schema.columns "
                    "WHERE table_schema = %s AND table_name = %s ORDER BY ordinal_position", (schema, table)
                )
                cols = [d.name for d in cur.description]
                rows = cur.fetchall()
                cur.execute(
                    "SELECT indexname, indexdef FROM pg_indexes WHERE schemaname = %s AND tablename = %s", (schema, table)
                )
                idx_cols = [d.name for d in cur.description]
                idx_rows = cur.fetchall()
                payload = {
                    "schema": schema, "table": table,
                    "columns": [dict(zip(cols, r)) for r in rows],
                    "indexes": [dict(zip(idx_cols, r)) for r in idx_rows],
                }
                return json.dumps(payload, ensure_ascii=False, default=str, indent=2)
            else:
                cur.execute(guard_sql(str(args.get("sql", "")), max(1, min(int(args.get("limit", 50) or 50), 200))))
                cols = [d.name for d in cur.description]
                rows = cur.fetchmany(max(1, min(int(args.get("limit", 50) or 50), 200)))
        return json.dumps({"columns": cols, "row_count": len(rows),
                           "rows": [dict(zip(cols, r)) for r in rows]},
                          ensure_ascii=False, default=str, indent=2)
    finally:
        conn.close()


def handle(msg: dict) -> dict | None:
    method = msg.get("method")
    msg_id = msg.get("id")
    is_notification = "id" not in msg or msg_id is None
    if method == "initialize":
        return {"jsonrpc": "2.0", "id": msg_id, "result": {
            "protocolVersion": PROTOCOL_VERSION,
            "capabilities": {"tools": {}},
            "serverInfo": SERVER_INFO,
        }}
    if method in ("notifications/initialized", "notifications/cancelled", "ping"):
        if is_notification:
            return None
        return {"jsonrpc": "2.0", "id": msg_id, "result": {}}
    if method == "tools/list":
        return {"jsonrpc": "2.0", "id": msg_id, "result": {"tools": TOOLS}}
    if method == "tools/call":
        params = msg.get("params") or {}
        try:
            text = run_tool(params.get("name", ""), params.get("arguments") or {})
            return {"jsonrpc": "2.0", "id": msg_id,
                    "result": {"content": [{"type": "text", "text": text}], "isError": False}}
        except Exception as exc:  # noqa: BLE001 - return error to client
            return {"jsonrpc": "2.0", "id": msg_id,
                    "result": {"content": [{"type": "text", "text": f"执行失败：{exc}"}], "isError": True}}
    if is_notification:
        return None
    return {"jsonrpc": "2.0", "id": msg_id, "error": {"code": -32601, "message": f"不支持的方法：{method}"}}


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--check-guard", metavar="SQL", default=None, help="仅打印 SQL 守卫结果后退出（调试用）")
    args = ap.parse_args()
    if args.check_guard is not None:
        try:
            print(guard_sql(args.check_guard, 50))
        except ValueError as exc:
            print(f"rejected: {exc}")
        return 0
    for line in sys.stdin:
        line = line.strip()
        if not line:
            continue
        try:
            msg = json.loads(line)
        except json.JSONDecodeError:
            continue
        resp = handle(msg)
        if resp is not None:
            sys.stdout.write(json.dumps(resp, ensure_ascii=False) + "\n")
            sys.stdout.flush()
    return 0


if __name__ == "__main__":
    sys.exit(main())
