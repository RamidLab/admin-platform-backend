# 组织级 AI 协作基线（Baseline）

本目录是可移植的通用基线，供任意项目复用；内容与具体项目无关，不含项目名、人员、内部主机、本地路径与凭据。

## 在新项目启用

1. 复制本目录到新项目的 `.ai/baseline/`。
2. 在项目根目录创建 `AGENTS.md`：复制 `.ai/baseline/AGENTS.template.md`，替换占位符并填写仓库地图、硬约束、任务路由。
3. 在 `.ai/project/skills/` 编写项目专属技能；通用流程（提交发布、文档写作、评审）直接引用基线技能。
4. 运行 `python .ai/baseline/scripts/ai_init.py` 完成首次初始化（生成工具入口、创建 `.ai/local/`、校验资产）；在 CI 或提交前运行 `python .ai/baseline/scripts/check_assets.py`。

## 目录说明

| 路径 | 内容 |
|---|---|
| `AGENTS.template.md` | 项目入口模板：定位、仓库地图、硬约束、任务路由、命令、协作资产 |
| `rules/` | 通用规范：代码风格与注释、测试、边界与存放、分支、提交发布、合并请求、议题、评审、文档、安全（索引见 `rules/README.md`） |
| `skills/` | 通用技能：`ai-init`、`solution-design`、`code-implementation`、`commit-release`、`pull-request`、`issue-report`、`frontend-acceptance`、`api-acceptance`、`doc-writing`、`code-review` |
| `mcp/` | 研发用只读 MCP：`docs-search`（文档检索）、`db-readonly`（只读数据库探查） |
| `tools/` | 可复用工具：`playwright/session.mjs`（浏览器会话、登录含滑块、截图与断言汇总） |
| `templates/` | `github/`（PR 与 Issue 模板，复制到 `.github/`）、`design/`（方案模板与评审清单）、`qa/`（前端灰度清单与接口验收清单模板）、`local/`（个人偏好、任务检查点、Playwright 配置模板） |
| `adapters/sync_adapters.py` | 生成多工具入口与技能目录 |
| `scripts/build_index.py` | 生成知识索引与向量检索预留数据 |
| `scripts/check_assets.py` | 校验元数据、链接、敏感信息与占位符 |
| `scripts/ai_init.py` | 一键初始化：同步入口、创建个人本地层、运行校验 |
| `scripts/context_brief.py` | 输出上下文锚点摘要（读取协议、硬约束、项目文件、个人偏好、任务检查点） |
| `scripts/selftest.py` | 资产自测：9 项回归（含索引用例、MCP 握手、上下文锚点、反向用例） |

## 约束

- 本目录内所有内容须可公开复用于任意项目；不得写入具体公司名、项目名、人员名、内网地址、账号或密钥。
- 修改本目录须同步更新 `last_verified`，并通过 `check_assets.py` 校验。
