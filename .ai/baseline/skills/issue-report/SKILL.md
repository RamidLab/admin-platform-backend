---
name: issue-report
description: 编写、整理或答复议题（Issue）时使用；按类型补全必填信息与验收标准。
owner: ai-baseline
last_verified: 2026-12-31
---

# 议题（Issue）编写

## 适用场景
- 用户要求“提 issue / 记录缺陷 / 写需求单 / 整理问题清单”。
- 将聊天中的问题转为可跟踪的议题。

## 前置条件与不适用
- 先阅读 `.ai/baseline/rules/issue.md` 与项目 `AGENTS.md`。
- 一次性咨询或无需跟踪的讨论不适用。

## 步骤
1. 判定类型：Bug / Feature（需求）/ Task。
2. 撰写标题：简短描述现象或目标，避免无信息标题。
3. 按类型补全正文（套用 `.github/ISSUE_TEMPLATE/` 模板）：
   - Bug：背景、复现步骤、期望结果、实际结果、环境、频率与影响面；日志需脱敏。
   - 需求：目标、非目标、使用场景、验收标准、影响范围。
   - Task：任务描述、前置条件、完成标准、关联议题或方案文档。
4. 指定标签、优先级与承担人（按项目约定）。
5. 检查是否包含敏感信息（密钥、账号、令牌、生产数据、个人信息）；如有，删除或脱敏。

## 门禁与验证
- 必填项完整；验收标准可检验。
- 无敏感信息。
- 与既有议题不重复；重复时合并并注明引用。

## 输出要求
- 议题标题、类型与正文。
- 建议标签与优先级。
- 关联的提交、文档或重复议题。

## 参考
- `.ai/baseline/rules/issue.md`
- `.ai/baseline/templates/github/ISSUE_TEMPLATE/bug_report.md`
- `.ai/baseline/templates/github/ISSUE_TEMPLATE/feature_request.md`
