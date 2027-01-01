# AGENTS.md — <项目名称>

> 本文件为 AI 协作入口：只提供仓库地图、硬约束与任务路由。详细规则位于 `.ai/`，仓库内部约定以各仓库根目录 `AGENTS.md` 为准。

## 1. 项目定位

<用 2–4 句话说明项目目标、用户与主要组成。>

### 分层原则

<说明仓库分层与依赖方向；例如通用层 / 专属层，谁依赖谁，哪些内容不得写入通用层。>

### 跨仓库协作规则

<说明“一处修改、全链生效”的落点判定、同步与回滚原则。>

## 2. 仓库地图

| 仓库 | 类型 | 技术栈 | 内部入口 |
|---|---|---|---|
| `<repo-a>` | <层> | <语言与框架> | `<repo-a>/AGENTS.md` |
| `<repo-b>` | <层> | <语言与框架> | `<repo-b>/AGENTS.md` |

## 3. 硬约束

1. <不可违反的业务不变量>
2. <权限与安全约束>
3. <数据一致性约束>
4. <对外契约兼容约束>
5. 提交至仓库的文件不得包含密钥、令牌、账号、连接串、本地绝对路径、内部主机地址或个人信息。

## 4. 任务路由

| 任务类型 | 先读 | 使用 Skill |
|---|---|---|
| 不确定改动落点 | 本文 §1 | `.ai/project/skills/repo-routing/SKILL.md` |
| 提交、版本、发布 | `.ai/baseline/rules/commit-release.md` | `.ai/baseline/skills/commit-release/SKILL.md` |
| 撰写设计文档或复盘 | `.ai/baseline/rules/documentation.md` | `.ai/baseline/skills/doc-writing/SKILL.md` |
| 代码评审 | `.ai/baseline/rules/code-review.md` | `.ai/baseline/skills/code-review/SKILL.md` |
| <项目专属任务> | <文档路径> | `.ai/project/skills/<name>/SKILL.md` |

## 5. 常用命令

```bash
<依赖安装>
<测试>
<静态检查>
<本地运行>
```

## 6. AI 协作资产

| 路径 | 内容 |
|---|---|
| `.ai/baseline/` | 通用规则、通用技能、适配脚本、校验脚本 |
| `.ai/project/` | 项目专属技能 |
| `.ai/index/` | 文档索引与检索数据 |

接入 AI 工具：`python .ai/baseline/adapters/sync_adapters.py`。
