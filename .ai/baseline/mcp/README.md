# 研发用 MCP（只读）

与平台自身的产品 MCP（业务能力）不同，本目录提供开发协作阶段的只读工具，供 AI 在核对与验证环节获取事实证据。全部为只读、无网络访问（除受控的数据库连接）、凭据由环境变量注入。

## 工具清单

| 服务 | 路径 | 作用 | 依赖 | 凭据 |
|---|---|---|---|---|
| `docs-search` | `docs-search/server.py` | 检索 `.ai/index/` 中的文档分块与文档清单，返回出处（路径 + 章节） | Python 标准库 | 无 |
| `db-readonly` | `db-readonly/server.py` | 列出表、查看列与索引、执行单条只读 SQL | `psycopg`（v3），建议用 `uv run --with "psycopg[binary]"` 启动 | 环境变量 `DEV_DB_DSN` |

## 安全规则

1. `db-readonly` 仅连接开发或测试数据库，使用只读账号；禁止连接生产库。生产只读访问需单独审批，不在本工具默认范围。
2. 连接强制只读（`default_transaction_read_only`），仅接受单条以 `SELECT` / `WITH` / `SHOW` / `EXPLAIN` 开头的语句，拒绝写操作与 DDL 关键字，5 秒超时，默认最多返回 50 行。
3. 不在仓库、配置模板或命令行参数中写入连接串与账号。
4. 工具结果仅作为核对依据，涉及数值与结论时仍需引用来源与命令输出。

## 启动与注册

先构建文档索引：`python .ai/baseline/scripts/build_index.py`。

配置示例见 `mcp.example.json`（路径相对项目根目录，凭据使用环境变量）。各工具接入方式：

- **WorkBuddy**：在 `~/.workbuddy/mcp.json` 的 `mcpServers` 下加入示例中的条目（`command` 与 `args` 可改为绝对路径）。
- **Claude Code**：项目根 `.mcp.json` 或用户级配置加入同名条目。
- **Cursor**：`.cursor/mcp.json` 加入同名条目。

数据库连接示例：

```bash
uv run --with "psycopg[binary]" python .ai/baseline/mcp/db-readonly/server.py
```

环境变量：`DEV_DB_DSN=postgresql://<readonly_user>:<password>@<host>:<port>/<database>`
