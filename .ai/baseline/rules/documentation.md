---
title: 文档写作规范（通用）
owner: ai-baseline
last_verified: 2026-12-31
---


## 1. 语言与文风

- 使用简体中文与正式书面语；不使用口语、网络用语、情绪化表达与拟人化比喻。
- 技术名词首次出现给出中文名称与英文原文；代码标识、路径、表名、字段名使用反引号。
- 结论先行：每节首段给出结论或判断，再展开依据与推导。
- 不使用“显然”“大家都知道”“可能大概”等模糊或主观表述；不确定处标注“待确认”并说明原因。

## 2. 文档元数据

所有纳入知识库的文档顶部使用 frontmatter：

```yaml
---
id: <category>-<topic>
title: <标题>
owner: <负责人>
status: draft | active | deprecated
last_verified: YYYY-MM-DD
applies_to: <仓库或版本范围，可选>
tags: [tag1, tag2]
summary: <不超过 120 字的摘要>
---
```

## 3. 文档分类与命名

| 类型 | 目录 | 命名 |
|---|---|---|
| 架构与边界 | `docs/architecture/` | `<topic>.md` |
| 业务口径与术语 | `docs/domain/` | `<topic>.md` |
| 架构决策记录（ADR） | `docs/decisions/` | `NNNN-<title>.md` |
| 操作手册 | `docs/runbooks/` | `<action>-<target>.md` |
| 设计稿 | `docs/design/` | `<topic>-YYYY-MM-DD.md` |
| 调研记录 | `docs/research/` | `<topic>-YYYY-MM-DD.md` |
| 已失效文档 | `docs/archive/` | 保留原名并在 frontmatter 标 `status: deprecated` |

## 4. 常用文档结构

- 设计稿：背景与问题 → 目标与非目标 → 方案与备选方案 → 影响面（接口、数据、权限、兼容）→ 实施与验证 → 风险与回滚 → 待确认事项。
- 复盘：现象 → 时间线 → 根因链 → 修复内容 → 回归范围 → 验证证据 → 后续改进项。
- 操作手册：适用条件 → 前置检查 → 步骤（含命令）→ 验证方式 → 回滚方法。

## 5. 内容约束

- 文档中的数字、清单与阈值须注明来源或在引用时查询权威来源；易变内容不写入通用规则文件。
- 引用的历史结论如已被推翻，须在文首标注失效并给出替代文档。
- 不写入密钥、令牌、账号、连接串、生产主机地址、客户数据与个人信息；内部地址在共享文档中脱敏。
- 单篇文档保持单一主题；超过 300 行时拆分，并在原文档保留索引。
