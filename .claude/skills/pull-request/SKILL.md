---
name: pull-request
description: 创建、更新或响应合并请求（PR / MR）时使用；覆盖分支、描述模板、评审与合并前检查。
owner: ai-baseline
last_verified: 2026-12-31
---

# 合并请求（PR / MR）

## 适用场景
- 用户要求“提 PR / 开 MR / 发起合并请求 / 更新 PR 描述 / 处理评审意见”。
- 分支开发完成、准备合入主干。

## 前置条件与不适用
- 先阅读 `.ai/baseline/rules/branching.md`、`pull-request.md`、`commit-release.md` 与项目 `AGENTS.md`。
- 仅本地提交、尚未准备合入时不适用。

## 步骤
1. 确认分支符合命名规范，且仅包含本主题改动；与主干同步并解决冲突。
2. 本地运行验证命令（格式化、lint、类型检查、相关测试），记录实际输出。
3. 编写标题：`type(scope): 中文描述`，不含版本号与阶段标识。
4. 按 `.github/PULL_REQUEST_TEMPLATE.md` 填写描述：背景与目标（关联 issue）、改动内容与取舍、影响面、验证证据、回滚方式、检查清单。
5. 未完成时标记为 Draft；完成后请求评审。
6. 逐条回复评审意见并关闭阻断项；修改后重新运行验证并请评审者复核。
7. 合并前确认最新提交的 CI 通过、分支与主干同步；合并后删除临时分支并确认主干状态。

## 门禁与验证
- 变更说明包含真实命令输出证据。
- 无未关闭的阻断项；无敏感信息与无关改动。
- CHANGELOG、文档、迁移文件与规则同步项均已检查。

## 输出要求
- PR 链接、标题与状态（Draft / Ready）。
- 验证命令与结果摘要。
- 评审意见的处理结果。

## 参考
- `.ai/baseline/rules/pull-request.md`
- `.ai/baseline/rules/branching.md`
- `.ai/baseline/rules/commit-release.md`
- `.ai/baseline/templates/github/PULL_REQUEST_TEMPLATE.md`
