---
name: doc-writing
description: 撰写或修订设计文档、方案、决策记录、操作手册与复盘时使用；要求正式书面语与统一元数据。
owner: ai-baseline
last_verified: 2026-12-31
---

# 文档写作

## 适用场景
- 新建设计稿、方案、ADR、操作手册、故障复盘。
- 对既有文档进行结构整理、去口语化、脱敏。

## 前置条件与不适用
- 先阅读 `.ai/baseline/rules/documentation.md` 与 `.ai/baseline/rules/security.md`。
- 简单的口头回复、聊天说明不适用本技能。

## 步骤
1. 确定文档类型与落点目录（架构 / 口径 / 决策 / 操作手册 / 设计 / 调研 / 归档）。
2. 编写 frontmatter：`id`、`title`、`owner`、`status`、`last_verified`、`tags`、`summary`。
3. 按对应结构组织正文：结论先行，给出依据、影响面、验证方式与待确认项。
4. 全文使用正式书面语；技术标识使用反引号；不写本地绝对路径、内网地址与人员信息。
5. 若文档引用了会被代码变更影响的数字、字段、清单，改为指向权威来源或注明核对方式。
6. 运行 `python .ai/baseline/scripts/check_assets.py` 检查元数据、链接与敏感项。

## 门禁与验证
- frontmatter 必填字段完整，`summary` 不超过 120 字。
- 相对链接全部可解析。
- 无敏感信息与口语化表达残留。
- 文档与代码同步：规则变化同时更新引用该规则的入口或技能。

## 输出要求
- 文档路径与用途。
- 章节结构摘要。
- 校验脚本输出。

## 参考
- `.ai/baseline/rules/documentation.md`
- `.ai/baseline/rules/security.md`
