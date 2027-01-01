---
name: ai-init
description: 首次接入工作区、用户要求“初始化/设置 AI/记住我的偏好”时使用；创建个人本地层与工具入口，采集个人偏好并写入 .ai/local/preferences.md。
owner: ai-baseline
last_verified: 2026-12-31
---

# 初始化与偏好采集

## 适用场景
- 用户明确要求初始化、设置 AI 协作环境，或要求“记住我的偏好 / 习惯”。
- 检测到 `.ai/local/preferences.md` 不存在或为空（首次接触项目）时，以轻量模式自动执行。

## 前置条件与不适用
- 先阅读根 `AGENTS.md` 与 `.ai/baseline/rules/ai-collaboration.md`。
- 不适用于修改团队共享规则；团队级约定应写入 `.ai/project/` 并经评审。

## 模式
- **标准模式**（用户主动发起）：完整初始化，并问答采集个人偏好。
- **轻量模式**（首次接触自动触发）：只创建缺失骨架并读取已有偏好，不提问、不阻塞当前任务；任务结束时提示用户补充。

## 步骤（标准模式）
1. 运行 `python .ai/baseline/scripts/ai_init.py`，完成工具入口与技能同步、个人本地层创建与资产校验，并记录输出。
2. 读取 `.ai/local/preferences.md` 现有内容，不重复询问已填写的条目。
3. 向用户提出不超过 4 个问题，均允许跳过：
   - 沟通语言、回复风格与详细程度（是否结论先行、是否附命令输出）。
   - 提交与发布习惯（是否每次推送前确认、是否偏好小步提交）。
   - 常用命令或工具偏好。
   - 本机环境说明（操作系统与 Shell、常用启动方式；不收集密钥）。
4. 将回答按模板小节写入 `.ai/local/preferences.md`，每条注明日期；未回答的条目保持空白，不编造。
5. 若偏好与项目规范、安全规则或验证门禁冲突，拒绝写入并说明冲突条款；建议改为团队规则走 `.ai/project/` 评审。
6. 重新运行 `python .ai/baseline/scripts/check_assets.py` 并报告结果。

## 步骤（轻量模式）
1. 若 `.ai/local/preferences.md` 不存在或为空：运行 `python .ai/baseline/scripts/ai_init.py`（已完整则跳过）。
2. 读取 `.ai/local/preferences.md`，应用其中已有偏好。
3. 继续处理用户当前请求，不因初始化中断任务。
4. 任务结束时若偏好文件仍为空，提示用户可执行初始化或直接说“记住……”，并给出命令。

## 门禁与验证
- `.ai/local/preferences.md` 已创建且被 `.gitignore` 忽略（`check_assets.py` 无错误）。
- 未写入密钥、账号、连接串与隐私信息。
- 未写入与项目硬约束冲突的条目。
- 标准模式下入口文件已生成：`CLAUDE.md`、`.cursor/rules/ai-assets.mdc`、`.github/copilot-instructions.md`。

## 输出要求
- 初始化结果（生成或更新的文件、校验结果）。
- 已记录偏好摘要，或说明保持为空。
- 被拒绝的冲突项与原因（如有）。

## 参考
- `.ai/baseline/rules/ai-collaboration.md`
- `.ai/baseline/rules/security.md`
