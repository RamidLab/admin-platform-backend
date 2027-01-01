---
title: 通用规则索引与覆盖矩阵
owner: ai-baseline
last_verified: 2026-12-31
---

# 通用规则索引与覆盖矩阵

`rules/` 存放语言与项目无关的规范正文；操作步骤在 `skills/`，可执行检查在 `scripts/`、`adapters/` 与项目 CI。

| 规范域 | 规则文件 | 对应技能 | 模板 / 检查 |
|---|---|---|---|
| 代码风格与注释 | `code-style.md` | `code-implementation` | 格式化与 lint 由项目配置执行 |
| 测试 | `testing.md` | `code-implementation`、`code-review` | 项目测试命令；提交前必须给出实际输出 |
| 架构边界与存放 | `boundaries-and-layout.md` | `code-implementation`、`code-review` | 评审检查清单；`check_assets.py` 检查敏感内容 |
| 分支与合并 | `branching.md` | `pull-request` | 分支保护与 CI |
| 提交与 CHANGELOG | `commit-release.md` §1–2 | `commit-release` | 提交格式检查（项目钩子/CI） |
| 版本、Tag 与 Release | `commit-release.md` §3 | `commit-release` | tag 命名与 Release 正文约定 |
| 推送通用要求 | `commit-release.md` §4 | `commit-release` | 推送前确认、推送后核对 SHA；推送目标与分级属项目层 |
| 合并请求（PR / MR） | `pull-request.md` | `pull-request` | `.github/PULL_REQUEST_TEMPLATE.md` |
| 议题（Issue） | `issue.md` | `issue-report` | `.github/ISSUE_TEMPLATE/` |
| 代码评审 | `code-review.md` | `code-review` | 评审输出格式与证据核对 |
| 文档、ADR 与复盘 | `documentation.md` | `doc-writing` | 文档 frontmatter 与链接检查（`check_assets.py`） |
| 方案设计与技术评估 | `solution-design.md` | `solution-design` | 模板 `templates/design/design-proposal.md`、评审清单 `templates/design/design-review-checklist.md` |
| 验收测试与灰度走查 | `qa-acceptance.md` | `frontend-acceptance`、`api-acceptance` | 模板 `templates/qa/*.md`；项目补充 `.ai/project/rules/qa.md` |
| 安全与脱敏 | `security.md` | 全部技能 | `check_assets.py` 敏感模式与基线中性检查 |
| 资产分层与个人偏好读取 | `ai-collaboration.md` | 全部技能（任务开始先按序加载）；初始化用 `ai-init` | 适配脚本生成入口提示；`ai_init.py` 一键初始化；`check_assets.py` 校验 `.ai/local/` 不入库 |
| 长会话与上下文压缩 | `ai-collaboration.md` §6 | 全部技能（长会话或续接任务时先重建锚点） | `context_brief.py` 输出锚点摘要；`.ai/local/current-task.md` 任务检查点模板 |

## 约束

- 每个规则文件须有 `title`、`owner`、`last_verified` frontmatter；`check_assets.py` 校验必填字段与日期。
- 规则只写稳定要求，不写易变的数值、清单与项目专属事实；这些内容放在项目入口、领域文档或运行时查询。
- 新增或修改规则时，同步检查矩阵中的技能与模板是否仍然一致。
