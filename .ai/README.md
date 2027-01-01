# `.ai/` — 团队 AI 协作资产

本目录是团队共享的 AI 协作资产，随本仓库版本化管理。内容按“通用基线 / 项目层 / 个人本地层”三层组织：通用基线可供任意项目复用，项目层承载本仓库团队约定，个人本地层不入库。目标：让团队成员使用任意 AI 工具时，获得一致的规则、流程与知识来源。

## 1. 目录结构

```text
.ai/
├── README.md                     本文
├── baseline/                     组织级通用基线（可整体复制到其他项目）
│   ├── AGENTS.template.md        项目入口模板（含占位符）
│   ├── rules/                    通用规范（索引与覆盖矩阵见 rules/README.md）
│   ├── skills/                   通用流程技能（SKILL.md）
│   ├── templates/github/         PR 与 Issue 模板
│   ├── mcp/                      研发用只读 MCP
│   ├── tools/playwright/         Playwright 复用工具（登录、截图、断言）
│   ├── adapters/sync_adapters.py 多工具适配脚本
│   └── scripts/                  索引构建、资产校验、初始化、上下文锚点、自测
├── project/                      项目层（团队共享，随仓库版本化）
│   ├── rules/                    项目专属规范（如验收环境与存放约定）
│   └── skills/                   项目专属技能与技能目录
├── local/                        个人本地层（.gitignore，不入库）
└── index/                        自动生成的文档索引与检索数据
```

## 2. 三层约定（公共 / 项目 / 个人）

| 层 | 位置 | 是否入库 | 内容与边界 |
|---|---|---|---|
| 通用基线（公共） | `.ai/baseline/` | 是 | 与具体项目无关的规则、技能、模板、脚本与只读 MCP；禁止出现项目名、人员名、内部主机、本地绝对路径、账号与密钥。占位符使用 `<...>` 形式；其他项目可整体复制使用 |
| 项目层（团队共享） | 根 `AGENTS.md`、`.ai/project/` | 是 | 本项目的仓库地图、硬约束、领域口径、项目专属规则（如存放约定、验收环境补充）与专属技能；引用 baseline，不复制通用规则 |
| 个人本地层（个人定制） | `.ai/local/`（工作区根） | 否（`.gitignore` 忽略） | 个人偏好 `preferences.md`、任务检查点 `current-task.md`、本地环境说明与 Playwright 配置；由适配脚本按模板创建；只能补充个人偏好，不得放宽硬约束、安全规则与验证门禁；读取顺序与写入规则见 `.ai/baseline/rules/ai-collaboration.md` |

判断口径：规则适用于所有项目 → baseline；仅本团队/本项目共享 → project（或入口 `AGENTS.md`）；仅个人或本机使用 → `.ai/local/`，不入库。

**读取协议（所有 AI 工具共用）**：`AGENTS.md` → `.ai/project/` → `.ai/baseline/`（按路由取规则与技能）→ `.ai/local/preferences.md`（若存在）。优先级：安全红线与硬门禁 > 项目层 > 基线 > 个人偏好。各工具入口文件（`CLAUDE.md`、`.cursor/rules/ai-assets.mdc`、`.github/copilot-instructions.md`）由适配脚本写入同一提示。

## 3. 技能规范（Skill）

每个技能一个目录，包含 `SKILL.md`（必需），可附 `references/` 与 `scripts/`。

`SKILL.md` 头部：

```yaml
---
name: skill-name
description: 何时使用本技能（触发场景与边界）。
owner: <负责人>
last_verified: YYYY-MM-DD
---
```

正文固定章节：适用场景 / 前置条件与不适用 / 步骤 / 门禁与验证 / 输出要求 / 参考文档。

原则：
1. 技能写流程，不写易变事实；数量、阈值、表结构、权限码清单应引用文档或运行时查询。
2. 能由脚本、lint、测试、CI 判定的规则，以检查命令写入“门禁与验证”，不以文字代替。
3. 单篇 `SKILL.md` 控制在 150 行以内，细节链接到 `docs/` 或规则文件。

## 4. 多工具接入

运行 `python .ai/baseline/adapters/sync_adapters.py` 生成以下内容（均为派生文件，不手工修改）：

| 工具 | 生成内容 |
|---|---|
| WorkBuddy | `.workbuddy/skills/<name>/` |
| Claude Code | `CLAUDE.md`（引用 `AGENTS.md`）与 `.claude/skills/<name>/` |
| Cursor | 直接读取根 `AGENTS.md`；`.cursor/rules/ai-assets.mdc` 指向 `.ai/` |
| Codex | 直接读取根 `AGENTS.md` |
| 代码托管平台 | `.github/PULL_REQUEST_TEMPLATE.md`、`.github/ISSUE_TEMPLATE/`（由模板复制） |

## 5. 首次初始化

- 运行 `python .ai/baseline/scripts/ai_init.py`：同步工具入口与技能、创建 `.ai/local/preferences.md`、运行资产校验，并输出偏好文件状态。
- 对应技能为 `.ai/baseline/skills/ai-init/SKILL.md`，支持两种模式：
  - 标准模式：用户明确要求初始化时，问答采集偏好并写入 `.ai/local/preferences.md`（每条注明日期，可跳过，不编造）。
  - 轻量模式：AI 首次读取或修改项目且发现 `.ai/local/preferences.md` 不存在或为空时，自动创建骨架、读取已有偏好后继续任务，不追问、不阻塞。
- 所有工具入口（`AGENTS.md`、`CLAUDE.md`、`.cursor/rules/`、`.github/copilot-instructions.md`）均包含首次初始化提示，由适配脚本统一维护。
- 同时创建任务检查点 `.ai/local/current-task.md`；对话变长、上下文被压缩或续接旧任务时，先读该检查点并可运行 `python .ai/baseline/scripts/context_brief.py` 重建锚点（规则见 `ai-collaboration.md` §6）。

## 6. 研发用只读 MCP

`.ai/baseline/mcp/` 提供两个只读服务，供 AI 在验证阶段获取事实，不连接生产库：

| 服务 | 作用 | 凭据 |
|---|---|---|
| `docs-search` | 检索 `.ai/index/` 文档分块，返回路径与章节 | 无 |
| `db-readonly` | 列出表、查看列与索引、执行单条只读 SQL（仅允许 SELECT/WITH/SHOW/EXPLAIN，5 秒超时，默认最多 50 行） | 环境变量 `DEV_DB_DSN`（仅开发/测试库只读账号） |

配置示例见 `.ai/baseline/mcp/mcp.example.json`，注册方式与安全规则见 `.ai/baseline/mcp/README.md`。

## 7. 知识索引与检索（向量库预留）

- `python .ai/baseline/scripts/build_index.py` 扫描 `docs/**/*.md`，读取 frontmatter，生成：
  - `.ai/index/docs-index.md`：人工可读索引；
  - `.ai/index/docs-index.json`：文档元数据与标题路径；
  - `.ai/index/chunks.jsonl`：按标题分节的文本块，每条含 `chunk_id`、`path`、`section`、`text`、`content_hash`、`updated_at`、`embedding_model: null`、`embedding: null`。
- 当前检索接口为关键词匹配（`build_index.py --query "<词>"`）。后续接入向量库时，只替换检索实现，不改变技能与文档格式：以 `chunks.jsonl` 的字段结构作为向量库写入 schema，新增 `embedding_model` 与 `embedding` 字段即可。
- 检索结果必须包含来源路径与章节；引用前须核对当前代码与配置。

## 8. 维护规则

- 任何资产须有 `owner` 与 `last_verified`；超过 180 天未复核由校验脚本告警。
- 修改 `.ai/` 或根 `AGENTS.md` 须经评审后合入；规则变更与代码变更同一次提交。
- 每次提交前运行 `python .ai/baseline/scripts/check_assets.py`，检查 frontmatter、失效链接、敏感信息与占位符残留；完整自测运行 `python .ai/baseline/scripts/selftest.py`（校验、适配幂等、技能同步、本地层、读取协议、索引与 MCP、反向用例共 8 项）。
- 不在本目录存放任何密钥、令牌、账号、连接串、生产地址或个人信息。
