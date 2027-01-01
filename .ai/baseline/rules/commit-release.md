---
title: 提交、版本与发布规范（通用）
owner: ai-baseline
last_verified: 2026-12-31
---

## 1. 提交信息

格式：`type(scope): 中文描述`

- `type`：`feat` / `fix` / `perf` / `refactor` / `style` / `docs` / `chore`。
- `scope`：业务模块名或包名；跨模块变更使用项目约定的公共 scope。
- 描述使用一句中文，说明做了什么；不写版本号、不写阶段编号或迭代代号。
- 代码注释与提交信息均不得出现版本号（`x.y.z`、`vX.Y.Z`）与阶段标识（`P1`、`Phase N`、计划编号）。

## 2. CHANGELOG

- 遵循 Keep a Changelog；分类标题用英文（`### Added / Changed / Deprecated / Removed / Fixed / Security`），条目内容用中文。
- 日常变更写入 `## [Unreleased]`；发布收口时整体升格为 `## [X.Y.Z] - YYYY-MM-DD`，并新建空的 `## [Unreleased]`。
- `chore` 不记入日志；其余每次提交必须有对应条目。
- 条目写“做了什么、对使用者有何影响”，不粘贴实现细节、文件坐标或流程记录。
- 版本号与阶段标识只出现在版本文件、CHANGELOG 版本节标题、Git tag 与 Release 中。

## 3. 版本、Tag 与 Release

- 版本号采用语义化版本 `vX.Y.Z`；默认递增 patch，minor 只用于已批准的里程碑版本。
- 多个连续提交可共用一个版本号；版本边界以收尾提交与 tag 为准。禁止为每笔提交单独造版本，也禁止只改代码不写 CHANGELOG 条目。
- 发布收口步骤：确认变更均已记入 CHANGELOG → 升格版本节 → 同步版本文件 → 提交 → 打 tag → 推送 → 创建 Release。
- **Tag 风格**：轻量或附注 tag 统一命名为 `vX.Y.Z`，落在写入该版本节的提交上；预发布使用 `vX.Y.Z-rc.N` 并标注 `prerelease`；tag 一经推送不得移动。
- **Release 标题**：`vX.Y.Z — 摘要`（摘要取该版本节首条条目主干）；正文取对应版本节的条目，去掉 `## [X.Y.Z] - YYYY-MM-DD` 标题行，从 `### Added / Fixed / Changed` 开始。
- **Release 正文**：使用户可读；注明不兼容变更与迁移方式（如有）；附完整变更链接（compare）。
- 每次发布后核对 tag 指向、Release 正文与 CHANGELOG 一致，并检查 CI 结果；失败须如实记录，不得标记为通过。
- 热修复：基于最新发布 tag 建短分支，修复后回并主干，按 patch 递增发布；不得直接改已发布 tag。

## 4. 推送的通用要求

- 推送目标与分支、tag 的分级规则属于项目约定，记录在项目层（项目入口 `AGENTS.md` 或 `.ai/project/`），不写入通用基线。
- 推送主干、tag 与创建 Release 前必须获得用户确认。
- 推送后核对目标远端的分支与 tag SHA 一致；存在 CI 时检查流水线结果，失败须如实记录。
- 不强制推送共享分支；确需整理历史时先推送备份 tag 并核对远端 SHA。

## 5. 禁止事项

- 不跳过钩子（`--no-verify`）或签名校验。
- 不在提交信息、代码注释、文档中写入密钥、令牌、账号、连接串、内部主机与本地绝对路径。
- 不使用 `git add -A` 提交未审查文件；按文件显式暂存。
- 不强制推送共享分支；确需整理历史时先推送备份 tag 并核对远端 SHA。
