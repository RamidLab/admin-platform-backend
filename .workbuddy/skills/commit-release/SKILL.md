---
name: commit-release
description: 执行规范化提交、CHANGELOG 更新、版本收口与发布（tag 与 Release）时使用；适用于任意项目。
owner: ai-baseline
last_verified: 2026-12-31
---

# 提交与发布

## 适用场景
- 用户要求提交代码、更新 CHANGELOG、升版本、打 tag、发布。

## 前置条件与不适用
- 先阅读项目根 `AGENTS.md` 与 `.ai/baseline/rules/commit-release.md`；远端名称与分级规则以项目入口文件为准。
- 仅文档改动可不走版本收口；纯内部变更使用 `chore` 且不写 CHANGELOG。

## 步骤
1. 检查变更范围：`git status`、`git diff --stat`；确认无未跟踪的临时文件、备份文件或敏感信息。
2. 按项目约定运行验证命令（lint、类型检查、相关测试），记录实际输出。
3. 生成提交信息：`type(scope): 中文描述`，不含版本号与阶段标识；与用户确认。
4. 更新 `CHANGELOG.md`：在 `## [Unreleased]` 下按分类补充条目；`chore` 跳过。
5. 需要发布时：将 `## [Unreleased]` 升格为 `## [X.Y.Z] - YYYY-MM-DD`，新建空的 `## [Unreleased]`，同步版本文件，提交并打 tag `vX.Y.Z`。
6. 推送前与用户确认目标远端；按项目分级规则推送主干与 tag。
7. 需要创建 Release 时，正文取对应版本节条目并去掉版本标题行；完成后清理临时令牌。

## 门禁与验证
- `git status` 干净或仅包含本次变更。
- 验证命令输出与实际结果一致；不得以推断替代命令输出。
- 推送完成后核对各远端 SHA 一致。

## 输出要求
- 提交号与提交信息。
- CHANGELOG 条目摘要。
- 验证命令与输出摘要。
- 推送/发布结果（各远端分支与 tag）。

## 参考
- `.ai/baseline/rules/commit-release.md`
- `.ai/baseline/rules/security.md`
